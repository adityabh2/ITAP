"""Examination engine: taking an assessment.

Rules enforced here (never in the browser):
* deadline = min(server start + duration, instance close). Stored on the attempt at start.
* an answer is accepted only if the *server* receives it strictly before the deadline, for an attempt that is in
  progress, owned by the caller, under an assignment that is still valid, for a question of that attempt and
  options of that question. Every received answer is kept in attempt_answer_history.
* submission is idempotent; evaluation (modules.evaluation) is idempotent (one EvaluationResult per attempt).
* expired attempts are closed lazily on any access AND by the worker, so a closed browser
  never leaves an attempt in progress.

Exam sessions (docs/INTEGRITY_API_CONTRACT.md, "Exam API hardening"): start/resume issue a random session token that
is returned to the browser once and stored only as sha256 (Attempt.session_token). Every write carries it as
X-Exam-Session; a token that is not the newest answers 409 ``session_superseded`` (recorded as a server event) and a
session idle for SESSION_IDLE answers 401 ``session_expired`` (the browser resumes, which issues a new token).
Answer saves carry a client ``seq``; an older or repeated seq never overwrites a newer answer (200 ``stale``).

Transactions: the engine commits itself at each step (start, save, navigate, submit) because row locks on the
attempt must be released as soon as possible; endpoint functions here therefore never need to commit.
"""
import hashlib
import hmac
import secrets
import logging
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...core import clock
from ...core.exceptions import AppError
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, AssessmentVersion, Attempt, AttemptAnswer,
                       AttemptAnswerHistory, AttemptEvent, AttemptQuestion, AttemptQuestionOption, EvaluationResult,
                       OrganizationSettings, ProctoringSession, Question, QuestionOption, User)
from ...services.audit import audit
from ...utils import get_or_404, iso

_rng = secrets.SystemRandom()

DEFAULT_SETTINGS = {
    "duration_minutes": 30,
    "pass_percentage": 50,
    "negative_marking": True,
    "max_attempts": 1,
    "navigation": "free",  # free | sequential | locked
    "shuffle_questions": True,
    "shuffle_options": True,
    "question_ids": [],
    "blueprint": [],  # [{category_id?, skill_id?, difficulty?, qtypes?, count}] or {scope: "own_modules", difficulty?, count}
    "paper_mode": "shared",  # shared | unique (zero-overlap papers per instance; requires a blueprint)
    "lookback_days": 0,  # unique mode: exclude questions served in any attempt within the last N days
    "retakes_disjoint": True,  # unique mode: every retake gets a fresh paper disjoint from all others
    "multi_select": {"mode": "exact", "wrong_penalty": 1.0},
    "result_policy": "immediate",  # immediate | after_close | manual
    "show_correct_answers": True,
    "recording_enabled": False,
    "security": {
        "block_copy_paste": True,
        "block_right_click": True,
        "require_fullscreen": True,
        "snapshot_events": ["tab_switch", "window_blur", "fullscreen_exit", "face_not_visible",
                            "multiple_faces", "camera_obstructed", "camera_lost",
                            "multiple_people", "phone_detected", "voice_detected"],
        "snapshot_min_interval_seconds": 10,
        "policy": {
            "tab_switch": ["warn", "final_warn", "submit"],
            "window_blur": ["warn", "final_warn", "submit"],
            "fullscreen_exit": ["warn", "warn", "final_warn"],
            "camera_lost": ["warn", "final_warn", "submit"],
            "microphone_lost": ["warn", "final_warn", "submit"],
            "permission_revoked": ["warn", "final_warn"],
            "multiple_sessions": ["final_warn", "submit"],
        },
        # "submit" steps and max_tab_switches only auto-submit when auto_submit is explicitly true; otherwise the
        # strongest action is a final warning plus a review-queue item.
        "auto_submit": False,
        "max_tab_switches": None,  # e.g. 5: more tab switches than this -> submit (auto_submit) or final warning
        "grace_seconds": {"camera": 15, "microphone": 15},  # losses restored within this are not violations
        # Integrity policy (modules.integrity.policy): which devices a proctored exam needs, whether event
        # snapshots are taken, and when an attempt is routed to human review (never a penalty).
        "require_camera": True,
        "require_microphone": True,
        "snapshots_enabled": True,
        "manual_review_required": False,
        "risk_review_threshold": 60,
    },
    "reminders_minutes": [1440, 60, 15],
    "default_reviewer_id": None,  # review cases raised for this assessment are auto-assigned to this reviewer
}

log = logging.getLogger("itap.exams")


def merged_settings(s: dict | None) -> dict:
    out = {**DEFAULT_SETTINGS, **(s or {})}
    out["multi_select"] = {**DEFAULT_SETTINGS["multi_select"], **((s or {}).get("multi_select") or {})}
    sec = (s or {}).get("security") or {}
    out["security"] = {**DEFAULT_SETTINGS["security"], **sec,
                       "policy": {**DEFAULT_SETTINGS["security"]["policy"], **(sec.get("policy") or {})}}
    return out


# --------------------------------------------------------------------------- helpers

def effective_deadline(started_at, duration_minutes: int, closes_at):
    by_duration = started_at + timedelta(minutes=duration_minutes)
    closes_at = clock.aware(closes_at)
    if closes_at <= by_duration:
        return closes_at, "window_close"
    return by_duration, "duration"


def event(db: Session, attempt_id: int, event_type: str, **details) -> None:
    db.add(AttemptEvent(attempt_id=attempt_id, event_type=event_type, details=details, at=clock.now()))


def lock_attempt(db: Session, attempt_id: int) -> Attempt:
    q = select(Attempt).where(Attempt.id == attempt_id)
    if db.bind.dialect.name == "postgresql":
        q = q.with_for_update()
    attempt = db.scalar(q)
    if not attempt:
        raise HTTPException(404, "Attempt not found")
    return attempt


def select_questions(db: Session, settings: dict) -> list[Question]:
    if settings.get("question_ids"):
        qs = list(db.scalars(select(Question).where(Question.id.in_(settings["question_ids"]),
                                                    Question.status == "active")))
        place = {qid: n for n, qid in enumerate(settings["question_ids"])}  # the order they were chosen in
        qs.sort(key=lambda q: place[q.id])
        if len(qs) != len(set(settings["question_ids"])):
            raise HTTPException(409, "Some fixed questions are no longer active")
        return qs
    chosen: list[Question] = []
    used: set[int] = set()
    for rule in settings.get("blueprint") or []:
        if rule.get("scope") == "own_modules":
            raise HTTPException(409, "Own-module blueprint rules only work with unique papers (paper_mode \"unique\"): "
                                     "each person's questions come from their own work modules")
        q = select(Question).where(Question.status == "active")
        if rule.get("category_id"):
            q = q.where(Question.category_id == rule["category_id"])
        if rule.get("skill_id"):
            q = q.where(Question.skill_id == rule["skill_id"])
        if rule.get("difficulty"):
            q = q.where(Question.difficulty == rule["difficulty"])
        if rule.get("qtypes"):
            q = q.where(Question.qtype.in_(rule["qtypes"]))
        pool = [x for x in db.scalars(q) if x.id not in used]
        need = int(rule.get("count") or 0)
        if len(pool) < need:
            raise HTTPException(409, f"Question pool too small for rule {rule}: need {need}, have {len(pool)}")
        picked = _rng.sample(pool, need)
        chosen += picked
        used |= {p.id for p in picked}
    if not chosen:
        raise HTTPException(409, "Assessment has no questions configured")
    return chosen


def validate_question_pool(db: Session, settings: dict) -> int:
    """Raises if an attempt could not be generated. Returns question count."""
    s = merged_settings(settings)
    if s.get("paper_mode") == "unique" and s.get("question_ids"):
        raise HTTPException(422, "Unique papers need a blueprint; fixed question lists cannot give everyone a different paper")
    rules = [r for r in s.get("blueprint") or [] if int(r.get("count") or 0) > 0]
    if any(r.get("scope") == "own_topics" for r in rules) or (
            s.get("paper_mode") == "unique" and any(r.get("scope") == "own_modules" for r in rules)):
        # Per-person papers: the shared draw below cannot represent them; the per-person capacity check does.
        return sum(int(r["count"]) for r in rules)
    return len(select_questions(db, s))


# --------------------------------------------------------------------------- start

def instance_published(instance: AssessmentInstance, now=None) -> bool:
    """Before its publication time an instance does not exist as far as the employee is concerned."""
    from ...services.scheduler import is_published
    return is_published(instance, now)


def attempts_allowed(settings: dict, assignment: AssessmentAssignment) -> int:
    return int(settings.get("max_attempts") or 1) + assignment.extra_attempts


def start_attempt(db: Session, user: User, instance_id: int, user_agent: str | None = None) -> Attempt:
    now = clock.now()
    instance = db.get(AssessmentInstance, instance_id)
    if not instance:
        raise HTTPException(404, "Assessment not found")
    # Locked until the attempt exists, so it cannot be revoked in between.
    assignment = db.scalar(select(AssessmentAssignment).where(
        AssessmentAssignment.instance_id == instance_id, AssessmentAssignment.user_id == user.id)
        .with_for_update().execution_options(populate_existing=True))
    if assignment and instance.status == "cancelled" and instance_published(instance, now):
        # D-023: the employee was told about this session, so say what happened (not "not assigned").
        raise AppError(409, "This session was cancelled", code="session_cancelled")
    if not assignment or assignment.status == "cancelled" or not instance_published(instance, now):
        raise HTTPException(403, "This assessment is not assigned to you")
    from ...services.scheduler import answer_key_holders
    if answer_key_holders(db, {user.id}):
        raise HTTPException(403, "You can see the question bank and answer keys, so you cannot take this examination")
    if instance.status == "cancelled":
        raise HTTPException(409, "This assessment session was cancelled")
    if now < clock.aware(instance.opens_at):
        raise HTTPException(409, "This assessment is not open yet")
    if now >= clock.aware(instance.closes_at):
        raise HTTPException(409, "This assessment has closed")

    # Resume instead of creating a second concurrent attempt.
    active = db.scalar(select(Attempt).where(Attempt.instance_id == instance_id, Attempt.user_id == user.id,
                                             Attempt.status == "in_progress"))
    if active:
        if ensure_closed_if_expired(db, active):
            raise HTTPException(409, "Your attempt has already ended")
        active._resumed = True  # idempotent start: same attempt, same deadline, saved answers kept
        return active

    version = db.get(AssessmentVersion, instance.version_id)
    settings = merged_settings(version.settings)
    used = db.scalar(select(func.count()).select_from(Attempt).where(
        Attempt.instance_id == instance_id, Attempt.user_id == user.id)) or 0
    if used >= attempts_allowed(settings, assignment):
        raise HTTPException(409, "No attempts remaining")

    psession = None
    if version.mode == "proctored":
        psession = db.scalar(select(ProctoringSession).where(
            ProctoringSession.user_id == user.id, ProctoringSession.instance_id == instance_id,
            ProctoringSession.attempt_id.is_(None)).order_by(ProctoringSession.id.desc()))
        if (not psession or not psession.camera_ok or not psession.microphone_ok or not psession.consent_given
                or now - clock.aware(psession.checked_at) > timedelta(minutes=15)):
            raise HTTPException(412, "Camera, microphone and consent checks are required before a proctored exam")

    if settings.get("paper_mode") == "unique":
        from ..question_allocation.service import allocate_for_attempt
        questions = list(allocate_for_attempt(db, instance, user, used + 1))
    else:
        from ..question_allocation.service import select_for_person
        questions = select_for_person(db, settings, user.id, instance_id)
    if settings.get("shuffle_questions"):
        _rng.shuffle(questions)

    deadline, reason = effective_deadline(now, int(settings["duration_minutes"]), instance.closes_at)
    attempt = Attempt(
        instance_id=instance_id, assignment_id=assignment.id, user_id=user.id, attempt_number=used + 1,
        mode=version.mode, settings=settings, status="in_progress", started_at=now, deadline_at=deadline,
        deadline_reason=reason, session_token=None, warnings={},  # the session is issued by resume_session
        integrity_status="monitoring" if version.mode == "proctored" else "clean", risk_score=0,
    )
    db.add(attempt)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Attempt already started in another session")

    for pos, q in enumerate(questions):
        aq = AttemptQuestion(
            attempt_id=attempt.id, position=pos, question_id=q.id, qtype=q.qtype, title=q.title,
            description=q.description, scenario=q.scenario, image_url=q.image_url, explanation=q.explanation,
            skill_id=q.skill_id, category_id=q.category_id, module_id=q.module_id, difficulty=q.difficulty, marks=q.marks,
            negative_marks=q.negative_marks)
        db.add(aq)
        db.flush()
        opts = list(db.scalars(select(QuestionOption).where(QuestionOption.question_id == q.id)
                               .order_by(QuestionOption.position)))
        if settings.get("shuffle_options") and q.qtype != "true_false":
            _rng.shuffle(opts)
        for opos, o in enumerate(opts):
            db.add(AttemptQuestionOption(attempt_question_id=aq.id, position=opos, option_id=o.id,
                                         text=o.text, is_correct=o.is_correct))
        db.add(AttemptAnswer(attempt_id=attempt.id, attempt_question_id=aq.id, selected_option_ids=[],
                             visited=(pos == 0)))
    if psession:
        psession.attempt_id = attempt.id
    assignment.status = "in_progress"
    event(db, attempt.id, "started", deadline=deadline.isoformat(), deadline_reason=reason, user_agent=user_agent)
    audit(db, user.id, "exam.start", "attempt", attempt.id,
          new={"instance_id": instance_id, "deadline_at": deadline, "deadline_reason": reason})
    db.commit()
    return attempt


# --------------------------------------------------------------------------- expiry / submit

def ensure_closed_if_expired(db: Session, attempt: Attempt) -> bool:
    """If the deadline has passed, submit + evaluate now. Returns True if the attempt is closed."""
    if attempt.status != "in_progress":
        return True
    if clock.now() >= clock.aware(attempt.deadline_at):
        reason = "window_closed" if attempt.deadline_reason == "window_close" else "time_expired"
        submit_attempt(db, attempt.id, reason, actor_id=None)
        db.refresh(attempt)
        return True
    return False


def submit_attempt(db: Session, attempt_id: int, reason: str, actor_id: int | None) -> Attempt:
    """Idempotent: a second call returns the already-submitted attempt untouched."""
    from ..evaluation import service as evaluation
    attempt = lock_attempt(db, attempt_id)
    if attempt.status != "in_progress":
        db.commit()
        return attempt
    now = clock.now()
    deadline = clock.aware(attempt.deadline_at)
    if reason == "manual" and now >= deadline:
        reason = "window_closed" if attempt.deadline_reason == "window_close" else "time_expired"
    attempt.status = "submitted"
    # Automatic closures are stamped at the exact deadline, not at the moment the worker noticed.
    attempt.submitted_at = deadline if reason in ("time_expired", "window_closed") else min(now, deadline)
    attempt.submit_reason = reason
    attempt.session_token = None
    answered = sum(1 for sel in db.scalars(select(AttemptAnswer.selected_option_ids).where(
        AttemptAnswer.attempt_id == attempt.id)) if sel)
    event(db, attempt.id, "submitted", reason=reason, server_time=now.isoformat(),
          submitted_at=attempt.submitted_at.isoformat(), answered=answered)
    assignment = db.get(AssessmentAssignment, attempt.assignment_id)
    if assignment:
        assignment.status = "completed"
    audit(db, actor_id, "exam.submit", "attempt", attempt.id,
          new={"reason": reason, "submitted_at": attempt.submitted_at, "server_time": now})
    db.commit()
    try:
        evaluation.evaluate_attempt(db, attempt.id)
    except Exception:  # noqa: BLE001 - attempt stays 'submitted' (Evaluation Pending); worker retries
        db.rollback()
    _recompute_integrity(db, attempt.id)
    try:
        from ..assessment_rules import notices  # local: it imports the scheduler, which imports this module
        notices.submitted(db, attempt)
    except Exception:  # noqa: BLE001 - the submission stands whether or not its confirmation could be queued
        log.exception("confirmation of attempt %s could not be queued", attempt_id)
        db.rollback()
    db.refresh(attempt)
    return attempt


def _recompute_integrity(db: Session, attempt_id: int) -> None:
    """Integrity status / risk score after a submission (may route the attempt to review). Never blocks a submit."""
    from ..integrity.engine import recompute
    try:
        recompute(db, attempt_id)
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()


# --------------------------------------------------------------------------- answering

SESSION_SUPERSEDED = "This examination is open in another tab or session."
SESSION_EXPIRED = "Your examination session timed out. Resume the examination to continue."
SESSION_IDLE = timedelta(minutes=30)
TAKEOVER_ACTIVE_SECONDS = 20  # an answer saved this recently by the old session: likely two windows at once


def hash_session(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def session_matches(attempt: Attempt, token: str | None) -> bool:
    return bool(token and attempt.session_token
                and hmac.compare_digest(hash_session(token), attempt.session_token))


def session_live(attempt: Attempt, now=None) -> bool:
    """A session token exists and was used within SESSION_IDLE."""
    if not attempt.session_token:
        return False
    seen = clock.aware(attempt.session_seen_at) if attempt.session_seen_at else None
    return seen is None or (now or clock.now()) - seen <= SESSION_IDLE


def check_exam_session(db: Session, attempt: Attempt, token: str | None) -> None:
    """Only the newest session (start/resume issues a fresh token) may write: 409 ``session_superseded`` otherwise
    (an old token is recorded as a server event). A session idle for more than SESSION_IDLE gets 401
    ``session_expired``; the browser then resumes. Every accepted call refreshes the idle timer (caller commits)."""
    now = clock.now()
    if not session_matches(attempt, token):
        if token and attempt.status == "in_progress":
            from ..integrity.events import record_server_event
            record_server_event(db, "session_superseded", attempt=attempt,
                                details={"note": "a request with an old session token was rejected"},
                                dedupe_key=hash_session(token)[:16])
        raise AppError(409, SESSION_SUPERSEDED, code="session_superseded")
    if not session_live(attempt, now):
        db.commit()
        raise AppError(401, SESSION_EXPIRED, code="session_expired")
    attempt.session_seen_at = now


def _check_session(db: Session, attempt: Attempt, token: str | None) -> None:
    check_exam_session(db, attempt, token)


def _check_devices(db: Session, attempt: Attempt) -> None:
    """Proctored exams need the camera and microphone on for the whole attempt: while the browser has reported one
    of them lost for longer than the grace period, answers are not accepted (423, never 401). The clock keeps
    running; reconnecting the device (a *_restored event) lifts the block."""
    if attempt.mode != "proctored":
        return
    from ..proctoring.service import devices_off, left_fullscreen  # proctoring imports this module
    off = devices_off(db, attempt)
    if off:
        names = " and ".join(off)
        raise AppError(423, f"Your {names} must be on to continue this proctored examination. Reconnect it; "
                            "the clock keeps running.", code="devices_required")
    if left_fullscreen(db, attempt):
        raise AppError(423, "Return to fullscreen to continue this examination; the clock keeps running.", code="fullscreen_required")


def _check_navigation(attempt: Attempt, position: int) -> None:
    nav = merged_settings(attempt.settings)["navigation"]
    if nav == "locked" and position < attempt.current_index:
        raise HTTPException(409, "Locked navigation: previous questions cannot be reopened")
    if nav in ("sequential", "locked") and position > attempt.max_index_reached + 1:
        raise HTTPException(409, "Sequential navigation: answer questions in order")


def _check_assignment(db: Session, attempt: Attempt, user_id: int) -> None:
    """The assignment the attempt was started under must still exist, belong to the caller and not be cancelled."""
    asg = db.get(AssessmentAssignment, attempt.assignment_id)
    if asg is None or asg.user_id != user_id or asg.status == "cancelled" or asg.instance_id != attempt.instance_id:
        raise HTTPException(403, "This assessment is no longer assigned to you")


def save_answer(db: Session, attempt_id: int, user_id: int, token: str | None, attempt_question_id: int,
                selected_option_ids: list[int], seq: int | None = None) -> AttemptAnswer:
    """Saves one answer. With `seq` (the browser's monotonic save counter), a save whose seq is not newer than the
    last accepted one for that question is kept in history only and the returned answer has `_stale` set."""
    attempt = lock_attempt(db, attempt_id)
    if attempt.user_id != user_id:
        db.commit()
        _unauthorized(db, user_id, attempt_id)
        raise HTTPException(403, "Not your attempt")
    received = clock.now()
    if attempt.status != "in_progress" or received >= clock.aware(attempt.deadline_at):
        event(db, attempt.id, "answer_rejected", reason="deadline_passed", received=received.isoformat(),
              attempt_question_id=attempt_question_id)
        aq = db.get(AttemptQuestion, attempt_question_id)
        if aq is not None and aq.attempt_id == attempt.id:
            db.add(AttemptAnswerHistory(attempt_id=attempt.id, attempt_question_id=aq.id, question_id=aq.question_id,
                                        selected_option_ids=sorted(dict.fromkeys(selected_option_ids)),
                                        saved_at=received, accepted=False))
        db.commit()
        ensure_closed_if_expired(db, attempt)
        raise HTTPException(410, "The examination deadline has passed. This answer was not saved.")
    _check_assignment(db, attempt, user_id)
    _check_session(db, attempt, token)
    _check_devices(db, attempt)
    aq = db.get(AttemptQuestion, attempt_question_id)
    if not aq or aq.attempt_id != attempt.id:
        raise HTTPException(404, "Question not part of this attempt")
    _check_navigation(attempt, aq.position)
    valid = set(db.scalars(select(AttemptQuestionOption.id).where(
        AttemptQuestionOption.attempt_question_id == aq.id)))
    chosen = list(dict.fromkeys(selected_option_ids))
    if not set(chosen) <= valid:
        raise HTTPException(422, "Invalid option")
    if aq.qtype != "multiple" and len(chosen) > 1:
        raise HTTPException(422, "Only one option may be selected for this question")
    ans = db.scalar(select(AttemptAnswer).where(AttemptAnswer.attempt_question_id == aq.id))
    if seq is not None and ans.client_seq is not None and seq <= ans.client_seq:
        # Out-of-order or replayed save: never overwrite the newer answer; keep the attempt for the record.
        db.add(AttemptAnswerHistory(attempt_id=attempt.id, attempt_question_id=aq.id, question_id=aq.question_id,
                                    selected_option_ids=sorted(chosen), saved_at=received, accepted=False))
        event(db, attempt.id, "answer_stale", attempt_question_id=aq.id, seq=seq, last_seq=ans.client_seq,
              server_time=received.isoformat())
        db.commit()
        ans._stale = True
        return ans
    if seq is not None:
        ans.client_seq = seq
    ans.selected_option_ids = sorted(chosen)
    ans.visited = True
    ans.save_count += 1
    ans.saved_at = received
    db.add(AttemptAnswerHistory(attempt_id=attempt.id, attempt_question_id=aq.id, question_id=aq.question_id,
                                selected_option_ids=sorted(chosen), saved_at=received, accepted=True))
    event(db, attempt.id, "answer_saved", attempt_question_id=aq.id, selected=sorted(chosen),
          server_time=received.isoformat())
    db.commit()
    return ans


def update_navigation(db: Session, attempt_id: int, user_id: int, token: str | None, position: int,
                      marked_for_review: bool | None = None) -> Attempt:
    attempt = lock_attempt(db, attempt_id)
    if attempt.user_id != user_id:
        db.commit()
        _unauthorized(db, user_id, attempt_id)
        raise HTTPException(403, "Not your attempt")
    if attempt.status != "in_progress" or clock.now() >= clock.aware(attempt.deadline_at):
        db.commit()
        ensure_closed_if_expired(db, attempt)
        raise HTTPException(410, "The examination deadline has passed.")
    _check_session(db, attempt, token)
    aq = db.scalar(select(AttemptQuestion).where(AttemptQuestion.attempt_id == attempt.id,
                                                 AttemptQuestion.position == position))
    if not aq:
        raise HTTPException(404, "No such question")
    _check_navigation(attempt, position)
    ans = db.scalar(select(AttemptAnswer).where(AttemptAnswer.attempt_question_id == aq.id))
    ans.visited = True
    if marked_for_review is not None:
        ans.marked_for_review = marked_for_review
    attempt.current_index = position
    attempt.max_index_reached = max(attempt.max_index_reached, position)
    db.commit()
    return attempt


def resume_session(db: Session, attempt: Attempt) -> str:
    """Issue a fresh session token (returned once; only its hash is stored). Any other open tab/device is
    superseded and its saves rejected. Taking over a session that was still live during an active attempt is
    recorded as a `multiple_sessions` server event (never a warning or a sanction): medium when the old session
    saved an answer in the last TAKEOVER_ACTIVE_SECONDS (two windows at once), low otherwise (refresh, crash)."""
    now = clock.now()
    had_token = attempt.session_token is not None
    takeover = attempt.status == "in_progress" and session_live(attempt, now)
    raw = secrets.token_hex(16)
    if takeover:
        from ..integrity.events import record_server_event
        last = db.scalar(select(func.max(AttemptAnswer.saved_at)).where(AttemptAnswer.attempt_id == attempt.id))
        recent = bool(last and now - clock.aware(last) < timedelta(seconds=TAKEOVER_ACTIVE_SECONDS))
        record_server_event(db, "multiple_sessions", attempt=attempt, severity="medium" if recent else "low",
                            details={"note": "a new session took over while the previous one was active",
                                     "recent_activity": recent}, dedupe_key=hash_session(raw)[:16], commit=False)
    attempt.session_token = hash_session(raw)
    attempt.session_seen_at = now
    event(db, attempt.id, "session_resumed", superseded_previous=had_token)
    db.commit()
    return raw


# --------------------------------------------------------------------------- worker job

def expire_due_attempts(db: Session) -> int:
    ids = list(db.scalars(select(Attempt.id).where(Attempt.status == "in_progress",
                                                   Attempt.deadline_at <= clock.now())))
    for aid in ids:
        attempt = db.get(Attempt, aid)
        ensure_closed_if_expired(db, attempt)
    return len(ids)


# --------------------------------------------------------------------------- endpoint functions

def _unauthorized(db: Session, actor_id: int, attempt_id: int) -> None:
    from ..integrity.events import record_unauthorized
    record_unauthorized(db, actor_id, "attempt", attempt_id)


def own_attempt(db: Session, cu: CurrentUser, attempt_id: int) -> Attempt:
    att = get_or_404(db, Attempt, attempt_id, "Attempt")
    if att.user_id != cu.id:
        _unauthorized(db, cu.id, attempt_id)
        raise HTTPException(403, "Not your attempt")
    return att


def rate_limit(db: Session, kind: str, attempt: Attempt) -> None:
    """Per-attempt request rate (answer saves 10/s burst 30, proctoring events 5/s burst 20): 429 with Retry-After.
    Repeated refusals are recorded once a minute as a `suspicious_api_activity` server event."""
    from ...core.rate_limit import SUSPICIOUS_REFUSALS, exam_limiter, refuse_exam
    key = f"{attempt.id}:{(attempt.session_token or '')[:12]}"
    retry = exam_limiter.hit(kind, key)
    if retry is None:
        return
    if exam_limiter.refusals(kind, key) >= SUSPICIOUS_REFUSALS and attempt.status == "in_progress":
        from ..integrity.events import record_server_event
        try:
            record_server_event(db, "suspicious_api_activity", attempt=attempt, dedupe_key=kind,
                                details={"note": f"repeated rate-limit refusals ({kind})",
                                         "refusals": exam_limiter.refusals(kind, key)})
        except Exception:  # noqa: BLE001
            db.rollback()
    refuse_exam(retry)


def in_progress_info(db: Session, user_id: int, instance_id: int) -> dict | None:
    """The caller's open attempt for a session (for "Resume examination"): id, original server deadline and the
    remaining time. None when there is nothing to resume."""
    att = db.scalar(select(Attempt).where(Attempt.instance_id == instance_id, Attempt.user_id == user_id,
                                          Attempt.status == "in_progress"))
    if not att or ensure_closed_if_expired(db, att):
        return None
    deadline = clock.aware(att.deadline_at)
    return {"attempt_id": att.id, "attempt_number": att.attempt_number, "started_at": iso(att.started_at),
            "deadline_at": deadline.isoformat(), "deadline_reason": att.deadline_reason,
            "remaining_seconds": max(0, int((deadline - clock.now()).total_seconds()))}


def my_assessments(db: Session, cu: CurrentUser) -> dict:
    from ..evaluation.service import result_visible
    now = clock.now()
    out = []
    # Not published yet: invisible to the employee.
    rows = [(asg, inst) for asg, inst in db.execute(
        select(AssessmentAssignment, AssessmentInstance)
        .join(AssessmentInstance, AssessmentInstance.id == AssessmentAssignment.instance_id)
        .where(*([AssessmentInstance.id == cu.instance_id] if cu.instance_id else []), AssessmentAssignment.user_id == cu.id)
        .order_by(AssessmentInstance.opens_at.desc()).limit(300)) if instance_published(inst, now)]
    # Everything the list needs is read once for all rows (not a few statements per examination).
    asg_ids = [asg.id for asg, _ in rows] or [-1]
    assessments = {x.id: x for x in db.scalars(select(Assessment).where(
        Assessment.id.in_({inst.assessment_id for _, inst in rows} or {-1})))}
    versions = {x.id: x for x in db.scalars(select(AssessmentVersion).where(
        AssessmentVersion.id.in_({inst.version_id for _, inst in rows} or {-1})))}
    attempts_by: dict[int, list[Attempt]] = {}
    for att in db.scalars(select(Attempt).where(Attempt.assignment_id.in_(asg_ids)).order_by(Attempt.attempt_number)):
        attempts_by.setdefault(att.assignment_id, []).append(att)
    for atts in attempts_by.values():  # close anything whose deadline passed while nobody was looking
        for att in atts:
            if att.status == "in_progress":
                ensure_closed_if_expired(db, att)
    att_ids = [att.id for atts in attempts_by.values() for att in atts] or [-1]
    results = {r.attempt_id: r for r in db.scalars(select(EvaluationResult).where(EvaluationResult.attempt_id.in_(att_ids)))}
    for asg, inst in rows:
        a = assessments[inst.assessment_id]
        v = versions[inst.version_id]
        s = merged_settings(v.settings)
        attempts = attempts_by.get(asg.id, [])
        att_out = []
        for att in attempts:
            res = results.get(att.id)
            visible = res is not None and result_visible(att, inst)
            att_out.append({"id": att.id, "attempt_number": att.attempt_number, "status": att.status,
                            "submit_reason": att.submit_reason, "submitted_at": iso(att.submitted_at),
                            "deadline_at": iso(att.deadline_at),
                            "percentage": res.percentage if visible else None,
                            "passed": res.passed if visible else None, "result_visible": visible})
        opens, closes = clock.aware(inst.opens_at), clock.aware(inst.closes_at)
        if inst.status == "cancelled" or asg.status == "cancelled":
            phase = "cancelled"
        elif any(a_["status"] == "in_progress" for a_ in att_out):
            phase = "active"
        elif now < opens:
            phase = "upcoming"
        elif now < closes and len(attempts) < attempts_allowed(s, asg):
            phase = "open"
        elif attempts:
            phase = "completed"
        else:
            phase = "missed" if now >= closes else "open"
        out.append({"assignment_id": asg.id, "instance_id": inst.id, "assessment_id": a.id, "name": a.name,
                    "description": a.description, "kind": a.kind, "mode": v.mode, "opens_at": iso(opens),
                    "closes_at": iso(closes), "duration_minutes": s["duration_minutes"],
                    "pass_percentage": s["pass_percentage"], "navigation": s["navigation"],
                    "attempts_allowed": attempts_allowed(s, asg), "attempts_used": len(attempts),
                    "phase": phase, "attempts": att_out,
                    "in_progress_attempt": in_progress_info(db, cu.id, inst.id) if phase == "active" else None})
    return {"server_now": now.isoformat(), "items": out}


def briefing(db: Session, cu: CurrentUser, instance_id: int) -> dict:
    from ..evaluation.service import scoring_rules
    from ..proctoring.service import CONSENT_VERSION
    asg = db.scalar(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == instance_id,
                                                       AssessmentAssignment.user_id == cu.id))
    inst = db.get(AssessmentInstance, instance_id)
    if not asg or not instance_published(inst):
        raise HTTPException(403, "This assessment is not assigned to you")
    v = db.get(AssessmentVersion, inst.version_id)
    a = db.get(Assessment, inst.assessment_id)
    s = merged_settings(v.settings)
    org = db.scalar(select(OrganizationSettings))
    return {
        "name": a.name, "description": a.description, "mode": v.mode, "duration_minutes": s["duration_minutes"],
        "opens_at": iso(inst.opens_at), "closes_at": iso(inst.closes_at), "server_now": clock.now().isoformat(),
        "navigation": s["navigation"], "pass_percentage": s["pass_percentage"],
        "negative_marking": s["negative_marking"], "multi_select": s["multi_select"],
        "security": {**{k: s["security"][k] for k in ("block_copy_paste", "block_right_click", "require_fullscreen")},
                     # Whether the policy's "submit" step really submits (else: final warning + human review).
                     "auto_submit": bool(s["security"].get("auto_submit")),
                     "max_tab_switches": s["security"].get("max_tab_switches")}
        if v.mode == "proctored" else None,
        "violation_policy": s["security"]["policy"] if v.mode == "proctored" else None,
        "recording_enabled": bool(s.get("recording_enabled")) and v.mode == "proctored",
        "consent_version": CONSENT_VERSION,
        "scoring_rules": scoring_rules(s),
        "in_progress_attempt": in_progress_info(db, cu.id, instance_id),
        "device_check_required": v.mode == "proctored",
        "evidence_retention_days": org.evidence_retention_days if org else 90,
    }


def attempt_state(db: Session, attempt: Attempt, include_token: bool = False) -> dict:
    inst = db.get(AssessmentInstance, attempt.instance_id)
    a = db.get(Assessment, inst.assessment_id)
    s = merged_settings(attempt.settings)
    now = clock.now()
    deadline = clock.aware(attempt.deadline_at)
    aqs = list(db.scalars(select(AttemptQuestion).where(AttemptQuestion.attempt_id == attempt.id)
                          .order_by(AttemptQuestion.position)))
    answers = {x.attempt_question_id: x for x in db.scalars(select(AttemptAnswer).where(AttemptAnswer.attempt_id == attempt.id))}
    questions = []
    for aq in aqs:
        opts = db.scalars(select(AttemptQuestionOption).where(AttemptQuestionOption.attempt_question_id == aq.id)
                          .order_by(AttemptQuestionOption.position))
        ans = answers.get(aq.id)
        questions.append({
            "id": aq.id, "position": aq.position, "qtype": aq.qtype, "title": aq.title,
            "description": aq.description, "scenario": aq.scenario, "image_url": aq.image_url, "marks": aq.marks,
            "negative_marks": aq.negative_marks if s["negative_marking"] else 0,
            "options": [{"id": o.id, "text": o.text} for o in opts],  # never the answer key
            "answer": {"selected": ans.selected_option_ids if ans else [], "visited": ans.visited if ans else False,
                       "marked_for_review": ans.marked_for_review if ans else False,
                       "saved_at": iso(ans.saved_at) if ans else None},
        })
    out = {
        "attempt": {"id": attempt.id, "status": attempt.status, "mode": attempt.mode,
                    "attempt_number": attempt.attempt_number, "started_at": iso(attempt.started_at),
                    "deadline_at": deadline.isoformat(), "deadline_reason": attempt.deadline_reason,
                    "server_now": now.isoformat(), "remaining_ms": max(0, int((deadline - now).total_seconds() * 1000)),
                    "current_index": attempt.current_index, "max_index_reached": attempt.max_index_reached,
                    "submit_reason": attempt.submit_reason, "submitted_at": iso(attempt.submitted_at),
                    "warnings": attempt.warnings or {}},
        "assessment": {"name": a.name, "navigation": s["navigation"], "total_marks": sum(q["marks"] for q in questions),
                       "multi_select_mode": s["multi_select"]["mode"],
                       "security": {**{k: s["security"][k] for k in ("block_copy_paste", "block_right_click",
                                                                     "require_fullscreen", "snapshot_events")},
                                    "auto_submit": bool(s["security"].get("auto_submit")),
                                    "max_tab_switches": s["security"].get("max_tab_switches")}
                       if attempt.mode == "proctored" else None,
                       "violation_policy": s["security"]["policy"] if attempt.mode == "proctored" else None,
                       "recording_enabled": bool(s.get("recording_enabled")) and attempt.mode == "proctored"},
        "questions": questions if attempt.status == "in_progress" else [],
    }
    if include_token:
        out["session_token"] = attempt.session_token
    return out


def start(db: Session, cu: CurrentUser, instance_id: int, user_agent: str | None) -> dict:
    att = start_attempt(db, cu.user, instance_id, user_agent)
    resumed = bool(getattr(att, "_resumed", False))
    token = resume_session(db, att) if att.status == "in_progress" else None
    state = attempt_state(db, att)
    state["session_token"] = token
    state["resumed"] = resumed
    return state


def resume(db: Session, cu: CurrentUser, attempt_id: int) -> dict:
    att = own_attempt(db, cu, attempt_id)
    if ensure_closed_if_expired(db, att):
        return attempt_state(db, att)
    # A takeover of a live session is recorded by resume_session (server event; never a sanction).
    token = resume_session(db, att)
    state = attempt_state(db, att)
    state["session_token"] = token
    return state


def get_attempt(db: Session, cu: CurrentUser, attempt_id: int) -> dict:
    att = own_attempt(db, cu, attempt_id)
    ensure_closed_if_expired(db, att)
    return attempt_state(db, att)


def save(db: Session, cu: CurrentUser, attempt_id: int, token: str | None, attempt_question_id: int,
         selected_option_ids: list[int], seq: int | None = None) -> dict:
    att = own_attempt(db, cu, attempt_id)
    rate_limit(db, "answer", att)
    ans = save_answer(db, attempt_id, cu.id, token, attempt_question_id, selected_option_ids, seq)
    att = db.get(Attempt, attempt_id)
    stale = bool(getattr(ans, "_stale", False))
    return {"saved": not stale, "stale": stale, "attempt_question_id": ans.attempt_question_id,
            "selected": ans.selected_option_ids, "saved_at": iso(ans.saved_at), "server_now": clock.now().isoformat(),
            "remaining_ms": max(0, int((clock.aware(att.deadline_at) - clock.now()).total_seconds() * 1000))}


def navigate(db: Session, cu: CurrentUser, attempt_id: int, token: str | None, position: int,
             marked_for_review: bool | None) -> dict:
    att = update_navigation(db, attempt_id, cu.id, token, position, marked_for_review)
    return {"current_index": att.current_index, "max_index_reached": att.max_index_reached,
            "server_now": clock.now().isoformat()}


def submit(db: Session, cu: CurrentUser, attempt_id: int, token: str | None) -> dict:
    att = own_attempt(db, cu, attempt_id)
    if att.status == "in_progress" and clock.now() < clock.aware(att.deadline_at):
        check_exam_session(db, att, token)
        db.commit()
    att = submit_attempt(db, attempt_id, "manual", actor_id=cu.id)
    return attempt_state(db, att)

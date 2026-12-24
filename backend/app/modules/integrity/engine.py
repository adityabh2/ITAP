"""Integrity engine: per-attempt integrity status, risk score (0-100) and the signals behind it.

The score never penalises anyone on its own: it only routes an attempt to human review (risk_review_threshold),
together with the assessment's manual_review_required switch. Recomputed (``recompute``) whenever an event is
recorded, an attempt is submitted and an incident is resolved; callers commit.

Status (docs/INTEGRITY_API_CONTRACT.md):
* needs_review - any open integrity review item, or unresolved incidents with a high-severity event, an automatic
  submission, a risk score >= threshold, or (manual_review_required) any warning;
* resolved     - had incidents, all classified, no open review item;
* warning      - at least one warn / final_warn action (unresolved);
* monitoring   - proctored attempt in progress without warnings;
* clean        - otherwise.
"""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import clock
from ...models import (Attempt, AttemptEvent, AuditLog, ProctoringEvent, ReviewDecision, ReviewQueueItem, User)

LABELS: dict[str, str] = {
    "tab_switch": "Tab switch", "tab_hidden": "Tab hidden", "visibility_hidden": "Page hidden",
    "window_blur": "Window focus lost", "fullscreen_exit": "Left full screen", "camera_lost": "Camera lost",
    "microphone_lost": "Microphone lost", "network_lost": "Network lost", "permission_revoked": "Permission revoked",
    "page_reload": "Page reloaded", "page_close": "Page closed", "back_navigation": "Back navigation",
    "multiple_sessions": "Multiple sessions", "copy_attempt": "Copy attempt", "paste_attempt": "Paste attempt",
    "cut_attempt": "Cut attempt", "right_click": "Right click", "shortcut_blocked": "Blocked shortcut",
    "text_drag": "Text drag", "face_not_visible": "Face not visible", "multiple_faces": "Multiple faces",
    "camera_obstructed": "Camera obstructed", "face_visibility_changed": "Face visibility changed",
    "prolonged_absence": "Prolonged absence", "audio_event": "Audio event", "multiple_people": "Another person",
    "phone_detected": "Phone detected", "voice_detected": "Voice detected", "detector_unavailable": "Detector unavailable",
    "tab_visible": "Tab visible again", "window_focus": "Window focus back", "fullscreen_enter": "Full screen again",
    "camera_restored": "Camera restored", "microphone_restored": "Microphone restored",
    "network_restored": "Network restored", "session_superseded": "Old session rejected",
    "unauthorized_access": "Unauthorized access", "suspicious_api_activity": "Suspicious API activity",
    "heartbeat_lost": "No signal from the exam page",
}

SEVERITY_WEIGHT = {"info": 0.0, "low": 3.0, "medium": 8.0, "high": 20.0}
REPEAT_WINDOW = timedelta(minutes=5)
REPEAT_FACTOR = 0.5  # a repeat within the window adds half its weight again
CORRELATION_WINDOW = timedelta(seconds=60)
CORRELATION_WEIGHT = 15.0
FOCUS_LOSS = {"tab_switch", "tab_hidden", "visibility_hidden", "window_blur", "fullscreen_exit"}
CORRELATED = {"voice_detected", "phone_detected", "multiple_people", "multiple_faces"}
AUTO_SUBMIT_WEIGHT = 15.0

CLASSIFIED = ("false_positive", "technical_issue", "confirmed")
OPEN_STATUSES = ("pending", "escalated")
DISCOUNTED = ("false_positive", "technical_issue")  # classified as not misconduct: no longer counted in the score
INTEGRITY_ITEM_TYPES = ("proctoring_flag", "auto_termination", "ai_flag", "integrity_review")
NOT_INCIDENT_ACTIONS = ("within_grace",)
DEFAULT_THRESHOLD = 60


def label(event_type: str) -> str:
    return LABELS.get(event_type) or event_type.replace("_", " ").capitalize()


def is_incident(ev: ProctoringEvent) -> bool:
    """Anything above `info` that is not a loss restored within its grace period."""
    return (ev.severity or "low") != "info" and ev.action_taken not in NOT_INCIDENT_ACTIONS


def incident_filter():
    """SQL counterpart of `is_incident`."""
    return [ProctoringEvent.severity.isnot(None), ProctoringEvent.severity != "info",
            ProctoringEvent.action_taken.notin_(NOT_INCIDENT_ACTIONS)]


def _security(attempt: Attempt) -> dict:
    from ..examinations.service import merged_settings
    return merged_settings(attempt.settings)["security"]


def incidents_of(db: Session, attempt_id: int) -> list[ProctoringEvent]:
    return [e for e in db.scalars(select(ProctoringEvent).where(ProctoringEvent.attempt_id == attempt_id)
                                  .order_by(ProctoringEvent.at, ProctoringEvent.id)) if is_incident(e)]


def risk(attempt: Attempt, events: list[ProctoringEvent]) -> tuple[int, list[dict]]:
    """(score 0-100, signals). Events classified false_positive / technical_issue are not counted."""
    counted = [e for e in events if e.review_status not in DISCOUNTED]
    signals: list[dict] = []
    by_type: dict[str, list[ProctoringEvent]] = {}
    for e in counted:
        by_type.setdefault(e.event_type, []).append(e)
    for t, evs in sorted(by_type.items()):
        weight, repeats, last = 0.0, 0, None
        for e in evs:
            base = SEVERITY_WEIGHT.get(e.severity or "low", 3.0)
            weight += base
            at = clock.aware(e.at)
            if last is not None and at - last <= REPEAT_WINDOW:
                weight += base * REPEAT_FACTOR
                repeats += 1
            last = at
        if weight <= 0:
            continue
        sev = max((e.severity or "low" for e in evs), key=lambda s: SEVERITY_WEIGHT.get(s, 0))
        detail = f"{len(evs)} occurrence{'s' if len(evs) != 1 else ''} ({sev})"
        if repeats:
            detail += f", {repeats} repeated within {int(REPEAT_WINDOW.total_seconds() // 60)} min"
        signals.append({"key": f"type:{t}", "label": label(t), "weight": round(weight, 1), "detail": detail})
    # Cross-type correlation: a focus loss followed within 60 s by a person / phone / voice indicator.
    pairs: dict[str, int] = {}
    used: set[int] = set()
    losses = [e for e in counted if e.event_type in FOCUS_LOSS]
    for c in (e for e in counted if e.event_type in CORRELATED):
        cat = clock.aware(c.at)
        for lo in losses:
            lat = clock.aware(lo.at)
            if timedelta(0) <= cat - lat <= CORRELATION_WINDOW and c.id not in used:
                used.add(c.id)
                pairs[c.event_type] = pairs.get(c.event_type, 0) + 1
                break
    for t, n in sorted(pairs.items()):
        signals.append({"key": f"correlation:focus_loss+{t}", "label": f"Focus loss followed by {label(t).lower()}",
                        "weight": CORRELATION_WEIGHT * n,
                        "detail": f"{n} time{'s' if n != 1 else ''} within {int(CORRELATION_WINDOW.total_seconds())} s"})
    if attempt.submit_reason == "violation":
        signals.append({"key": "auto_submission", "label": "Automatically submitted", "weight": AUTO_SUBMIT_WEIGHT,
                        "detail": "Submitted under the assessment's auto-submit policy"})
    score = int(min(100, round(sum(s["weight"] for s in signals))))
    signals.sort(key=lambda s: -s["weight"])
    return score, signals


def _open_items(db: Session, attempt_id: int) -> list[ReviewQueueItem]:
    return list(db.scalars(select(ReviewQueueItem).where(
        ReviewQueueItem.attempt_id == attempt_id, ReviewQueueItem.item_type.in_(INTEGRITY_ITEM_TYPES),
        ReviewQueueItem.status.in_(("open", "escalated")))))


def evaluate(db: Session, attempt: Attempt) -> dict:
    """Compute (without storing) status, risk score, signals and why review is needed."""
    sec = _security(attempt)
    events = incidents_of(db, attempt.id)
    score, signals = risk(attempt, events)
    threshold = int(sec.get("risk_review_threshold") or DEFAULT_THRESHOLD)
    unresolved = [e for e in events if e.review_status in OPEN_STATUSES]
    warned = any(e.action_taken in ("warn", "final_warn", "submit") for e in unresolved)
    route = None  # reason to raise a review item when none is open
    if unresolved and score >= threshold:
        route = f"risk score {score} >= review threshold {threshold}"
    elif (unresolved and warned and sec.get("manual_review_required") and attempt.mode == "proctored"
          and attempt.status != "in_progress"):
        route = "the assessment requires manual review of every proctored attempt with a warning"
    open_items = _open_items(db, attempt.id)
    if open_items:
        status = "needs_review"
    elif events and not unresolved:
        status = "resolved"
    elif unresolved and (any(e.severity == "high" for e in unresolved) or attempt.submit_reason == "violation"
                         or route):
        status = "needs_review"
    elif warned:
        status = "warning"
    elif attempt.status == "in_progress" and attempt.mode == "proctored":
        status = "monitoring"
    else:
        status = "clean"
    return {"status": status, "risk_score": score, "signals": signals, "route": route if not open_items else None,
            "threshold": threshold}


def recompute(db: Session, attempt: Attempt | int, route: bool = True) -> dict:
    """Recompute and store attempt.integrity_status / risk_score. With `route`, an attempt that crossed the risk
    threshold (or needs manual review) gets an integrity review item. Never changes scores or submits. No commit."""
    if isinstance(attempt, int):
        attempt = db.get(Attempt, attempt)
    db.flush()
    out = evaluate(db, attempt)
    if route and out["route"]:
        from ..evaluation.service import queue_review
        queue_review(db, "integrity_review", attempt.id,
                     f"Integrity review: {out['route']}. Routed for human review; the score is not a penalty and "
                     "not proof of misconduct.", priority="normal")
        db.flush()
        out = evaluate(db, attempt)
    attempt.integrity_status, attempt.risk_score = out["status"], out["risk_score"]
    return out


def close_items_if_classified(db: Session, attempt: Attempt, reviewer_id: int, decision: str) -> int:
    """Once every incident of the attempt is classified, its open integrity review items are resolved too (with a
    recorded decision), so the attempt can reach `resolved`. Returns the number of items closed."""
    events = incidents_of(db, attempt.id)
    if not events or any(e.review_status in OPEN_STATUSES for e in events):
        return 0
    from ...models import EvaluationResult
    n = 0
    for it in _open_items(db, attempt.id):
        it.status = "resolved"
        db.add(ReviewDecision(queue_item_id=it.id, reviewer_id=reviewer_id, decision=decision,
                              note="All integrity incidents of the attempt were classified", at=clock.now()))
        n += 1
    if n:
        res = db.scalar(select(EvaluationResult).where(EvaluationResult.attempt_id == attempt.id))
        if res and res.review_status == "under_review":
            res.review_status = "approved"
    return n


# --------------------------------------------------------------------------- timeline

def timeline(db: Session, attempt: Attempt) -> list[dict]:
    """Events, attempt milestones, review decisions and audit entries of one attempt, oldest first."""
    names = {}

    def name(uid):
        if uid is None:
            return None
        if uid not in names:
            u = db.get(User, uid)
            names[uid] = u.full_name if u else f"#{uid}"
        return names[uid]

    out: list[dict] = []
    for e in db.scalars(select(ProctoringEvent).where(ProctoringEvent.attempt_id == attempt.id)):
        out.append({"at": clock.aware(e.at).isoformat(), "kind": "event", "type": e.event_type,
                    "label": label(e.event_type), "severity": e.severity or "low",
                    "action_taken": action_out(e), "detail": _event_detail(e)})
    for ae in db.scalars(select(AttemptEvent).where(AttemptEvent.attempt_id == attempt.id,
                                                    AttemptEvent.event_type.notin_(("answer_saved",)))):
        out.append({"at": clock.aware(ae.at).isoformat(), "kind": "attempt", "type": ae.event_type,
                    "label": ae.event_type.replace("_", " ").capitalize(), "severity": "info", "action_taken": "none",
                    "detail": _attempt_detail(ae)})
    items = {it.id: it for it in db.scalars(select(ReviewQueueItem).where(ReviewQueueItem.attempt_id == attempt.id))}
    if items:
        for d in db.scalars(select(ReviewDecision).where(ReviewDecision.queue_item_id.in_(list(items)))):
            out.append({"at": clock.aware(d.at).isoformat(), "kind": "review", "type": d.decision,
                        "label": f"Review: {d.decision.replace('_', ' ')}", "severity": "info", "action_taken": "none",
                        "detail": f"{name(d.reviewer_id)}: {d.note or ''}".strip().rstrip(":")})
        for it in items.values():
            if it.item_type in INTEGRITY_ITEM_TYPES:
                out.append({"at": clock.aware(it.created_at).isoformat() if it.created_at else None, "kind": "review",
                            "type": f"queued:{it.item_type}", "label": "Queued for review", "severity": "info",
                            "action_taken": "review", "detail": (it.summary or "")[:300]})
    for a in db.scalars(select(AuditLog).where(AuditLog.entity_type == "attempt",
                                               AuditLog.entity_id == str(attempt.id))):
        if a.action in ("exam.evaluate",):
            continue
        out.append({"at": clock.aware(a.at).isoformat(), "kind": "audit", "type": a.action, "label": a.action,
                    "severity": "info", "action_taken": "none",
                    "detail": f"by {name(a.actor_id) or 'system'}" + (f": {(a.new_values or {}).get('reason')}"
                                                                    if (a.new_values or {}).get("reason") else "")})
    out.sort(key=lambda x: x["at"] or "")
    return out


ACTION_OUT = {"logged": "log", "warn": "warn", "final_warn": "final_warn", "submit": "submit", "grace": "none",
              "within_grace": "none"}


def action_out(e: ProctoringEvent) -> str:
    """Contract action: none | log | warn | final_warn | submit | review."""
    if e.source == "ai" and (e.severity or "info") != "info":
        return "review"
    return ACTION_OUT.get(e.action_taken or "logged", "log")


def _event_detail(e: ProctoringEvent) -> str | None:
    parts = []
    if e.occurrence:
        parts.append(f"#{e.occurrence}")
    if e.duration_ms:
        parts.append(f"{round(e.duration_ms / 1000)} s")
    if e.action_taken == "grace":
        parts.append("within grace period")
    if (e.details or {}).get("grace_expired"):
        parts.append("grace period expired")
    if e.ai_confidence is not None:
        parts.append(f"confidence {e.ai_confidence}")
    if e.explanation:
        parts.append(e.explanation[:200])
    if e.source == "server" and (e.details or {}).get("note"):
        parts.append(str(e.details["note"])[:200])
    return ", ".join(parts) or None


def _attempt_detail(ae: AttemptEvent) -> str | None:
    d = ae.details or {}
    for k in ("reason", "deadline_reason", "superseded_previous"):
        if k in d:
            return f"{k.replace('_', ' ')}: {d[k]}"
    return None

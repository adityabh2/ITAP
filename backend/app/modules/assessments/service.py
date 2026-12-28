"""Assessment definitions, versions (publishing), schedules and generated sessions (instances): assignment,
cancellation, rescheduling, result release and retakes.

Transactions: endpoint functions commit. Publishing commits in steps (version, then instance re-pointing, then
schedule generation) exactly as before the restructure, so a failure late in generation never loses the version.
"""
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import scoped_user_ids
from ...core.security import CurrentUser
from ...models import (QUESTION_TYPES, Assessment, AssessmentAssignment, AssessmentInstance, AssessmentSchedule, AssessmentVersion,
                       Attempt, Department, Designation, EmployeeProfile, EvaluationResult, ExamCampaign, Notification, Organization, User,
                       CandidateApplication)
from sqlalchemy.exc import IntegrityError

from ...services import scheduler
from ...services.audit import audit
from ...utils import get_or_404, iso, row, rows
from ...utils.pagination import PageParams, envelope, fetch
from ..evaluation.service import notify_result
from ..examinations.service import merged_settings, validate_question_pool
from ..notifications.service import instance_emails, notify, queue_email
from ..question_allocation import service as allocation
from .schemas import AssessmentIn, PublishNowIn, RescheduleIn, RetakeIn, ScheduleIn

KINDS = ["daily", "weekly", "monthly", "technical", "department", "individual", "onboarding", "skill", "training",
         "custom", "one_time"]
# Derived lifecycle (spec §6): never stored, always computed from status, validation, publication and the clock.
LIFECYCLE = ["draft", "validation", "scheduled", "published", "active", "completed", "cancelled", "archived"]
INSTANCE_LIST_CAP = 1000  # unpaged /instances never returns more than this (as before)
ASSESSMENT_LIST_CAP = 500  # unpaged /assessments never returns more than this
ASSIGNMENT_LIST_CAP = 1000


# ---------------------------------------------------------------- definitions

def validate_assessment(body: AssessmentIn) -> dict:
    if body.kind not in KINDS:
        raise HTTPException(422, "Unknown assessment type")
    if body.mode not in ("normal", "proctored"):
        raise HTTPException(422, "Mode must be normal or proctored")
    s = merged_settings(body.settings)
    if not 1 <= int(s["duration_minutes"]) <= 600:
        raise HTTPException(422, "Duration must be between 1 and 600 minutes")
    if not 0 <= float(s["pass_percentage"]) <= 100:
        raise HTTPException(422, "Pass percentage must be 0–100")
    if not 1 <= int(s["max_attempts"]) <= 20:
        raise HTTPException(422, "Max attempts must be 1–20")
    if s["navigation"] not in ("free", "sequential", "locked"):
        raise HTTPException(422, "Navigation must be free, sequential or locked")
    if s["result_policy"] not in ("immediate", "after_close", "manual"):
        raise HTTPException(422, "Invalid result publication policy")
    if s["multi_select"]["mode"] not in ("exact", "partial"):
        raise HTTPException(422, "Multiple-select scoring must be exact or partial")
    for k, steps in s["security"]["policy"].items():
        if any(x not in ("log", "logged", "warn", "final_warn", "submit") for x in steps):
            raise HTTPException(422, f"Invalid violation policy for {k}")
    if s["paper_mode"] not in ("shared", "unique"):
        raise HTTPException(422, "Paper mode must be shared or unique")
    if not 0 <= int(s["lookback_days"] or 0) <= 3650:
        raise HTTPException(422, "Lookback must be 0–3650 days")
    if s["paper_mode"] == "unique" and s.get("question_ids"):
        raise HTTPException(422, "Unique papers need a blueprint; fixed question lists cannot give everyone a different paper")
    for rule in s.get("blueprint") or []:
        if not isinstance(rule, dict):
            raise HTTPException(422, "Blueprint rules must be objects")
        if rule.get("scope") not in (None, "own_modules", "own_topics"):
            raise HTTPException(422, "Unknown blueprint rule scope")
        if rule.get("qtypes") is not None and (not isinstance(rule["qtypes"], list)
                                               or any(t not in QUESTION_TYPES for t in rule["qtypes"])):
            raise HTTPException(422, f"Blueprint question types must be a list of: {', '.join(QUESTION_TYPES)}")
        if rule.get("scope") == "own_modules" and s["paper_mode"] != "unique":
            raise HTTPException(422, "Own-module rules need unique papers (paper_mode \"unique\")")
        if rule.get("scope") == "own_topics" and s.get("question_ids"):
            raise HTTPException(422, "Choose either hand-picked questions or each person's own topics, not both")
    s["recording_enabled"] = False  # no continuous audio/video recording: events and event snapshots only
    sec = s["security"]
    if not isinstance(sec.get("auto_submit"), bool):
        raise HTTPException(422, "security.auto_submit must be true or false")
    if sec.get("max_tab_switches") is not None and not (isinstance(sec["max_tab_switches"], int)
                                                         and 1 <= sec["max_tab_switches"] <= 100):
        raise HTTPException(422, "security.max_tab_switches must be 1-100 or empty")
    grace = sec.get("grace_seconds") or {}
    if not isinstance(grace, dict) or any(k not in ("camera", "microphone") or not isinstance(v, int) or not 0 <= v <= 600
                                          for k, v in grace.items()):
        raise HTTPException(422, "security.grace_seconds takes camera/microphone seconds between 0 and 600")
    tz = s.get("timezone")
    if tz:
        try:
            ZoneInfo(tz)
        except Exception:
            raise HTTPException(422, "Unknown time zone")
    return s


def _validation_failing(a: Assessment) -> bool:
    return bool(a.validation and not a.validation.get("ok"))


def assessment_lifecycle(db: Session, a: Assessment) -> str:
    """draft | validation | scheduled | published | active | completed | cancelled | archived."""
    if a.status == "archived":
        return "archived"
    failing = _validation_failing(a)
    if a.status != "published":
        return "validation" if failing else "draft"
    now = clock.now()
    insts = db.execute(select(AssessmentInstance.status, AssessmentInstance.opens_at, AssessmentInstance.closes_at,
                              AssessmentInstance.publish_at, AssessmentInstance.published_at)
                       .where(AssessmentInstance.assessment_id == a.id)).all()
    live = [i for i in insts if i.status == "scheduled" and clock.aware(i.closes_at) > now]
    if any(clock.aware(i.opens_at) <= now for i in live):
        return "active"
    if failing:
        return "validation"
    if any(i.published_at is not None or i.publish_at is None or clock.aware(i.publish_at) <= now for i in live):
        return "published"
    if live:
        return "scheduled"
    if insts and all(i.status == "cancelled" for i in insts):
        return "cancelled"
    return "completed" if insts else "published"


def instance_lifecycle(db: Session, inst: AssessmentInstance, a: Assessment | None = None,
                       settings: dict | None = None) -> str:
    now = clock.now()
    a = a or db.get(Assessment, inst.assessment_id)
    if inst.status == "cancelled":
        return "cancelled"
    ended = inst.status == "closed" or clock.aware(inst.closes_at) <= now
    if ended:
        return "archived" if a.status == "archived" else "completed"
    if clock.aware(inst.opens_at) <= now:
        return "active"
    if settings is None:
        v = db.get(AssessmentVersion, inst.version_id)
        settings = merged_settings(v.settings if v else {})
    if settings.get("paper_mode") == "unique" and allocation.missing_papers(db, inst):
        return "validation"
    return "published" if scheduler.is_published(inst, now) else "scheduled"


def _record_validation(a: Assessment, ok: bool, message: str | None) -> None:
    a.validation = {"ok": ok, "message": message, "checked_at": clock.now().isoformat()}


def a_out(db: Session, a: Assessment) -> dict:
    out = row(a)
    out["lifecycle"] = assessment_lifecycle(db, a)
    out["exam_campaign"] = db.get(ExamCampaign, a.exam_campaign_id).name if a.exam_campaign_id else None
    out["settings"] = merged_settings(a.settings)
    out["department"] = db.get(Department, a.department_id).name if a.department_id else None
    out["schedule_count"] = db.scalar(select(func.count()).select_from(AssessmentSchedule).where(
        AssessmentSchedule.assessment_id == a.id, AssessmentSchedule.is_active.is_(True)))
    out["instance_count"] = db.scalar(select(func.count()).select_from(AssessmentInstance).where(
        AssessmentInstance.assessment_id == a.id))
    v = db.get(AssessmentVersion, a.current_version_id) if a.current_version_id else None
    out["published_version"] = v.version if v else None
    out["has_unpublished_changes"] = bool(v and (v.settings != merged_settings(a.settings) or v.targets != a.targets or v.mode != a.mode))
    return out


# ---------------------------------------------------------------- data scope (department isolation)

def results_scope(db: Session, cu: CurrentUser) -> set[int] | None:
    """User ids whose assessments/results the caller may see; None = organization-wide. Org-wide for
    assessments.manage holders and for roles that grant assessments.results organization-wide; a Department Head
    or Manager is limited to their departments and reports."""
    if cu.has("assessments.manage") or cu.org_wide_for("assessments.results"):
        return None
    return scoped_user_ids(db, cu, "assessments.results")


def visible_assessment_ids(db: Session, cu: CurrentUser, scope: set[int] | None) -> set[int] | None:
    """Assessments a scoped caller may see: those that target, or were assigned to, at least one in-scope user,
    and those the caller created. None = all."""
    if scope is None:
        return None
    ids = set(db.scalars(select(AssessmentInstance.assessment_id).join(
        AssessmentAssignment, AssessmentAssignment.instance_id == AssessmentInstance.id).where(
        AssessmentAssignment.user_id.in_(scope)).distinct()))
    for a in db.scalars(select(Assessment).where(Assessment.id.not_in(ids) if ids else Assessment.id.isnot(None))):
        if a.created_by == cu.id or (a.targets and scheduler.eligible_user_ids(db, a.targets) & scope):
            ids.add(a.id)
    return ids


def visible_instance_filter(scope: set[int] | None):
    """WHERE clause limiting sessions to those with at least one in-scope assignment (None = no limit)."""
    if scope is None:
        return None
    return AssessmentInstance.id.in_(select(AssessmentAssignment.instance_id).where(AssessmentAssignment.user_id.in_(scope)))


def ensure_assessment_visible(db: Session, cu: CurrentUser, aid: int) -> None:
    ids = visible_assessment_ids(db, cu, results_scope(db, cu))
    if ids is not None and aid not in ids:
        raise HTTPException(403, "This assessment is outside your authorised scope")


def ensure_instance_visible(db: Session, cu: CurrentUser, inst: AssessmentInstance) -> set[int] | None:
    scope = results_scope(db, cu)
    if scope is not None and not db.scalar(select(AssessmentAssignment.id).where(
            AssessmentAssignment.instance_id == inst.id, AssessmentAssignment.user_id.in_(scope)).limit(1)):
        raise HTTPException(403, "This session is outside your authorised scope")
    return scope


def recruitment_ids():
    """Assessments that external candidates were invited to (a subquery)."""
    return (select(AssessmentInstance.assessment_id)
            .where(AssessmentInstance.id.in_(select(CandidateApplication.instance_id).where(CandidateApplication.instance_id.is_not(None)))))


def list_assessments(db: Session, status: str | None, templates: bool | None, q: str | None = None,
                     kind: str | None = None, department_id: int | None = None, mode: str | None = None,
                     sort: str | None = None, page: int | None = None, page_size: int | None = None,
                     cu: CurrentUser | None = None, internal: bool = False, exam_campaign_id: int | None = None) -> list[dict] | dict:
    """Without `page`: the newest ASSESSMENT_LIST_CAP definitions. With `page`: the standard page envelope.
    A scoped caller (Department Head, Manager) only sees assessments relevant to their people. `internal` leaves out
    recruitment assessments."""
    stmt = select(Assessment)
    if internal:
        stmt = stmt.where(Assessment.id.notin_(recruitment_ids()))
    if cu is not None:
        ids = visible_assessment_ids(db, cu, results_scope(db, cu))
        if ids is not None:
            stmt = stmt.where(Assessment.id.in_(ids or {-1}))
    if status:
        stmt = stmt.where(Assessment.status.in_(status.split(",")))
    else:
        stmt = stmt.where(Assessment.status != "deleted")  # deleted exams never appear in lists
    if templates is not None:
        stmt = stmt.where(Assessment.is_template.is_(templates))
    if kind:
        stmt = stmt.where(Assessment.kind.in_(kind.split(",")))
    if department_id:
        stmt = stmt.where(Assessment.department_id == department_id)
    if mode:
        stmt = stmt.where(Assessment.mode == mode)
    if exam_campaign_id:
        stmt = stmt.where(Assessment.exam_campaign_id == exam_campaign_id)
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(Assessment.name).like(term), func.lower(Assessment.description).like(term)))
    key, desc = (sort or "-updated").lstrip("-"), (sort or "-updated").startswith("-")
    sorts = {"name": Assessment.name, "kind": Assessment.kind, "status": Assessment.status,
             "created": Assessment.created_at, "updated": Assessment.updated_at}
    col = sorts.get(key)
    if col is None:
        col, desc = Assessment.updated_at, True
    p = PageParams(page, page_size, cap=ASSESSMENT_LIST_CAP)
    items, total = fetch(db, stmt.order_by((col.desc() if desc else col.asc()).nulls_last(),
                                           Assessment.id.desc() if desc else Assessment.id.asc()), p)
    out = [a_out(db, a) for a in items]
    return envelope(out, total, p) if p.paged else out


def get_assessment(db: Session, aid: int, cu: CurrentUser | None = None) -> dict:
    a = get_or_404(db, Assessment, aid, "Assessment")
    if cu is not None:
        ensure_assessment_visible(db, cu, aid)
    out = a_out(db, a)
    out["versions"] = rows(db.scalars(select(AssessmentVersion).where(AssessmentVersion.assessment_id == a.id)
                                      .order_by(AssessmentVersion.version.desc())))
    out["schedules"] = rows(db.scalars(select(AssessmentSchedule).where(AssessmentSchedule.assessment_id == a.id)))
    return out


def create_assessment(db: Session, cu: CurrentUser, body: AssessmentIn, audit_extra: dict | None = None) -> dict:
    s = validate_assessment(body)
    a = Assessment(**body.model_dump(exclude={"settings"}), settings=s, created_by=cu.id)
    db.add(a)
    db.flush()
    audit(db, cu.id, "assessment.create", "assessment", a.id, new={**body.model_dump(), **(audit_extra or {})})
    db.commit()
    return a_out(db, a)


def update_assessment(db: Session, cu: CurrentUser, aid: int, body: AssessmentIn) -> dict:
    a = get_or_404(db, Assessment, aid, "Assessment")
    if a.status == "archived":
        raise HTTPException(409, "Archived assessments cannot be edited")
    s = validate_assessment(body)
    old = {"name": a.name, "mode": a.mode, "settings": a.settings, "targets": a.targets}
    for k, v in body.model_dump(exclude={"settings"}).items():
        setattr(a, k, v)
    a.settings = s
    a.validation = None  # the definition changed: the last validation no longer applies
    audit(db, cu.id, "assessment.update", "assessment", a.id, old,
          {"name": a.name, "mode": a.mode, "settings": a.settings, "targets": a.targets})
    db.commit()
    return a_out(db, a)


def _detail_message(detail) -> str:
    return detail.get("message", str(detail)) if isinstance(detail, dict) else str(detail)


def validate_pool(db: Session, aid: int) -> dict:
    """Checks the pool (and unique-paper capacity) and records the outcome: a failing check puts the assessment in
    the "validation" lifecycle state until it passes again or the definition is edited."""
    a = get_or_404(db, Assessment, aid, "Assessment")
    try:
        count = validate_question_pool(db, a.settings)
    except HTTPException as e:
        _record_validation(a, False, _detail_message(e.detail))
        db.commit()
        raise
    targets = scheduler.eligible_user_ids(db, a.targets or {})
    out = {"question_count": count, "eligible_employees": len(targets)}
    ok, message = True, None
    if merged_settings(a.settings)["paper_mode"] == "unique":
        out["capacity"] = allocation.capacity_for_settings(db, a.settings, len(targets), sorted(targets))
        if not out["capacity"]["ok"]:
            ok, message = False, allocation.shortage_message(out["capacity"])
    _record_validation(a, ok, message)
    db.commit()
    out["ok"], out["message"], out["lifecycle"] = ok, message, assessment_lifecycle(db, a)
    return out


def _check_unique_capacity(db: Session, a: Assessment) -> None:
    """Unique papers: refuse to publish when the pool cannot give every targeted employee a disjoint paper."""
    s = merged_settings(a.settings)
    personal = any(r.get("scope") == "own_topics" for r in s.get("blueprint") or [])
    if s["paper_mode"] != "unique" and not personal:
        return
    targets = scheduler.eligible_user_ids(db, a.targets or {})
    targets -= scheduler.answer_key_holders(db, targets)  # they are never assigned, so they need no paper
    cap = allocation.capacity_for_settings(db, a.settings, len(targets), sorted(targets))
    if not cap["ok"]:
        raise HTTPException(409, {"message": allocation.shortage_message(cap), "capacity": cap})


def discard_unscheduled(db: Session, aid: int) -> bool:
    """Undo a creation that failed half-way: remove the assessment and its versions, unless a session already exists.
    The caller commits."""
    a = db.get(Assessment, aid)
    if a is None or db.scalar(select(AssessmentInstance.id).where(AssessmentInstance.assessment_id == aid).limit(1)):
        return False
    for v in db.scalars(select(AssessmentVersion).where(AssessmentVersion.assessment_id == aid)):
        db.delete(v)
    db.delete(a)
    return True


def audience_preview(db: Session, targets: dict) -> dict:
    from ..question_allocation import profile
    ids = scheduler.eligible_user_ids(db, targets)
    holders = scheduler.answer_key_holders(db, ids)  # they can see the answers, so they never sit the examination
    return {**profile.audience_preview(db, ids - holders), "excluded_answer_key_holders": len(holders)}


def publish(db: Session, cu: CurrentUser, aid: int) -> dict:
    get_or_404(db, Assessment, aid, "Assessment")
    # Two people publishing at the same moment take turns (PostgreSQL row lock); the second then finds it published
    # and unchanged, and nothing is created twice.
    a = db.get(Assessment, aid, with_for_update=True, populate_existing=True)
    if a.is_template:
        raise HTTPException(409, "Templates cannot be published; create an assessment from the template")
    if a.status == "archived":
        raise HTTPException(409, "Archived assessments cannot be published; duplicate it to reuse it")
    try:
        validate_question_pool(db, a.settings)
        _check_unique_capacity(db, a)
    except HTTPException as e:
        _record_validation(a, False, _detail_message(e.detail))
        db.commit()
        raise
    _record_validation(a, True, None)
    # Publishing again with nothing changed (a double click, a request sent twice) is the same publication: no new
    # version, and the sessions below are only generated where they do not exist yet.
    current = db.get(AssessmentVersion, a.current_version_id) if a.status == "published" and a.current_version_id else None
    if current is not None and (current.mode, current.settings, current.targets or {}) == (
            a.mode, merged_settings(a.settings), a.targets or {}):
        v = current
        db.commit()
    else:
        n = (db.scalar(select(func.max(AssessmentVersion.version)).where(AssessmentVersion.assessment_id == a.id)) or 0) + 1
        v = AssessmentVersion(assessment_id=a.id, version=n, mode=a.mode, settings=merged_settings(a.settings),
                              targets=a.targets or {}, published_by=cu.id, published_at=clock.now())
        db.add(v)
        try:
            db.flush()
        except IntegrityError:  # two administrators published at the same moment: one wins
            db.rollback()
            raise HTTPException(409, "This examination is being published by someone else. Reload and check it.") from None
        a.current_version_id, a.status = v.id, "published"
        audit(db, cu.id, "assessment.publish", "assessment", a.id, new={"version": n, "mode": a.mode})
        db.commit()
    # Future, not-yet-open instances pick up the new version; open/closed ones keep theirs.
    for inst in db.scalars(select(AssessmentInstance).where(AssessmentInstance.assessment_id == a.id,
                                                            AssessmentInstance.opens_at > clock.now(),
                                                            AssessmentInstance.status == "scheduled")):
        if not db.scalar(select(Attempt.id).where(Attempt.instance_id == inst.id)):
            inst.version_id = v.id
    db.commit()
    for sched in db.scalars(select(AssessmentSchedule).where(AssessmentSchedule.assessment_id == a.id,
                                                             AssessmentSchedule.is_active.is_(True))):
        scheduler.generate_for_schedule(db, sched)
    return a_out(db, a)


def archive(db: Session, cu: CurrentUser, aid: int) -> dict:
    a = get_or_404(db, Assessment, aid, "Assessment")
    for sched in db.scalars(select(AssessmentSchedule).where(AssessmentSchedule.assessment_id == a.id)):
        sched.is_active = False
        scheduler.cancel_future_instances(db, sched)
    a.status = "archived"
    audit(db, cu.id, "assessment.archive", "assessment", a.id)
    db.commit()
    return a_out(db, a)


def delete_preview(db: Session, aid: int) -> dict:
    """What deleting this exam would do: {mode: "remove"|"retire", attempts, in_progress, sessions, open_sessions}."""
    a = get_or_404(db, Assessment, aid, "Assessment")
    inst_ids = list(db.scalars(select(AssessmentInstance.id).where(AssessmentInstance.assessment_id == a.id)))
    attempts = db.scalar(select(func.count()).select_from(Attempt).where(Attempt.instance_id.in_(inst_ids or [-1]))) or 0
    running = db.scalar(select(func.count()).select_from(Attempt).where(
        Attempt.instance_id.in_(inst_ids or [-1]), Attempt.status == "in_progress")) or 0
    now = clock.now()
    open_sessions = sum(1 for i in db.scalars(select(AssessmentInstance).where(AssessmentInstance.id.in_(inst_ids or [-1])))
                        if i.status == "scheduled" and clock.aware(i.closes_at) > now)
    return {"assessment_id": a.id, "name": a.name, "mode": "retire" if attempts else "remove", "attempts": attempts,
            "in_progress": running, "sessions": len(inst_ids), "open_sessions": open_sessions}


def delete_assessment(db: Session, cu: CurrentUser, aid: int, confirm_name: str) -> dict:
    """Delete an exam.
    - Nobody has attempted it: the exam, its versions, schedules, sessions, assignments and paper allocations are
      removed for good.
    - People have attempts: it is retired as status "deleted" — hidden from every list, schedules stopped, open and
      future sessions cancelled — while past attempts, results and evidence are kept for history and audit.
    - Someone is taking it right now: refused (409) until they finish or are force-submitted.
    The caller must type the exam's name to confirm."""
    from ...models import DevelopmentActivity, ProctoringSession, QuestionAllocation
    a = get_or_404(db, Assessment, aid, "Assessment")
    if a.status == "deleted":
        raise HTTPException(404, "Assessment not found")
    if (confirm_name or "").strip().casefold() != a.name.strip().casefold():
        raise HTTPException(422, "Type the exam name exactly to confirm deletion")
    p = delete_preview(db, aid)
    if p["in_progress"]:
        raise HTTPException(409, f"{p['in_progress']} person(s) are taking this exam right now. Wait for them to finish "
                                 "or force-submit their attempts first.")
    inst_ids = list(db.scalars(select(AssessmentInstance.id).where(AssessmentInstance.assessment_id == a.id)))
    if p["mode"] == "remove":
        for act in db.scalars(select(DevelopmentActivity).where(DevelopmentActivity.linked_assessment_id == a.id)):
            act.linked_assessment_id = None
        if inst_ids:
            for model, col in ((QuestionAllocation, QuestionAllocation.instance_id),
                               (AssessmentAssignment, AssessmentAssignment.instance_id),
                               (ProctoringSession, ProctoringSession.instance_id)):
                for obj in db.scalars(select(model).where(col.in_(inst_ids))):
                    db.delete(obj)
            db.flush()
            for obj in db.scalars(select(AssessmentInstance).where(AssessmentInstance.id.in_(inst_ids))):
                db.delete(obj)
            db.flush()
        for model in (AssessmentSchedule, AssessmentVersion):
            for obj in db.scalars(select(model).where(model.assessment_id == a.id)):
                db.delete(obj)
        db.flush()
        audit(db, cu.id, "assessment.delete", "assessment", a.id, {"name": a.name, "status": a.status},
              {"mode": "remove", "sessions": p["sessions"]})
        db.delete(a)
    else:
        now = clock.now()
        for sched in db.scalars(select(AssessmentSchedule).where(AssessmentSchedule.assessment_id == a.id)):
            sched.is_active = False
        for inst in db.scalars(select(AssessmentInstance).where(AssessmentInstance.id.in_(inst_ids or [-1]))):
            if inst.status == "scheduled" and clock.aware(inst.closes_at) > now:
                inst.status = "cancelled"
        audit(db, cu.id, "assessment.delete", "assessment", a.id, {"name": a.name, "status": a.status},
              {"mode": "retire", "attempts": p["attempts"], "cancelled_sessions": p["open_sessions"]})
        a.status = "deleted"
    db.commit()
    return {**p, "deleted": True}


def duplicate(db: Session, cu: CurrentUser, aid: int, as_template: bool) -> dict:
    src = get_or_404(db, Assessment, aid, "Assessment")
    a = Assessment(name=f"{src.name} (copy)" if not as_template else f"{src.name} template", description=src.description,
                   kind=src.kind, department_id=src.department_id, mode=src.mode, settings=dict(src.settings),
                   targets=dict(src.targets or {}), is_template=as_template, created_by=cu.id,
                   exam_campaign_id=None if as_template else src.exam_campaign_id)
    db.add(a)
    db.flush()
    audit(db, cu.id, "assessment.duplicate", "assessment", a.id, new={"from": src.id, "template": as_template})
    db.commit()
    return a_out(db, a)


# ---------------------------------------------------------------- schedules

def validate_schedule(body: ScheduleIn) -> None:
    if body.frequency not in ("once", "daily", "weekly", "monthly", "custom"):
        raise HTTPException(422, "Unknown frequency")
    r = body.rule
    wm = int(r.get("window_minutes") or 0)
    if wm < 1 or wm > 60 * 24 * 31:
        raise HTTPException(422, "Window length (minutes) is required")
    if r.get("publish_lead_minutes") not in (None, ""):
        try:
            lead = int(r["publish_lead_minutes"])
        except (TypeError, ValueError):
            raise HTTPException(422, "publish_lead_minutes must be a whole number of minutes")
        if not 0 <= lead <= 60 * 24 * 60:
            raise HTTPException(422, "Publish lead must be between 0 minutes and 60 days before opening")
    if body.frequency == "once":
        try:
            once = datetime.fromisoformat(r["once_at"])
        except (KeyError, ValueError):
            raise HTTPException(422, "once_at must be a date-time")
        if r.get("publish_at"):
            try:
                pub = datetime.fromisoformat(str(r["publish_at"]))
            except ValueError:
                raise HTTPException(422, "publish_at must be a date-time")
            if (pub.tzinfo is None) != (once.tzinfo is None):
                raise HTTPException(422, "publish_at and once_at must both be local times (or both carry an offset)")
            if pub > once:
                raise HTTPException(422, "The publication time must be on or before the opening time")
        return
    if r.get("publish_at"):
        raise HTTPException(422, "Recurring schedules publish each session a number of minutes before it opens "
                                 "(publish_lead_minutes), not at one fixed time")
    if not r.get("start_date"):
        raise HTTPException(422, "start_date is required for recurring schedules")
    for t in r.get("times") or []:
        try:
            hh, mm = (int(x) for x in t.split(":"))
            assert 0 <= hh < 24 and 0 <= mm < 60
        except Exception:
            raise HTTPException(422, f"Invalid time '{t}'")
    if body.frequency == "weekly" and not r.get("weekdays"):
        raise HTTPException(422, "Choose at least one weekday")
    if body.frequency == "monthly" and not (r.get("month_days") or r.get("nth_weekdays")):
        raise HTTPException(422, "Choose month days or nth weekdays")
    if r.get("max_occurrences") not in (None, ""):
        n = r["max_occurrences"]
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 1000:
            raise HTTPException(422, "max_occurrences must be a whole number between 1 and 1000")
    if body.timezone:
        try:
            ZoneInfo(body.timezone)
        except Exception:
            raise HTTPException(422, "Unknown time zone")


def create_schedule(db: Session, cu: CurrentUser, aid: int, body: ScheduleIn) -> dict:
    a = get_or_404(db, Assessment, aid, "Assessment")
    if a.status == "archived":
        raise HTTPException(409, "Archived assessments cannot be scheduled")
    validate_schedule(body)
    tz = body.timezone or merged_settings(a.settings).get("timezone") or db.scalar(select(Organization)).timezone
    s = AssessmentSchedule(assessment_id=a.id, frequency=body.frequency, rule=body.rule, timezone=tz, created_by=cu.id)
    db.add(s)
    db.flush()
    audit(db, cu.id, "schedule.create", "assessment_schedule", s.id, new=body.model_dump())
    db.commit()
    created = scheduler.generate_for_schedule(db, s)
    return {**row(s), "instances_created": created}


def update_schedule(db: Session, cu: CurrentUser, sid: int, body: ScheduleIn) -> dict:
    s = get_or_404(db, AssessmentSchedule, sid, "Schedule")
    validate_schedule(body)
    old = {"frequency": s.frequency, "rule": s.rule, "timezone": s.timezone}
    withdrawn: list[int] = []
    cancelled = scheduler.cancel_future_instances(db, s, notify_users=False, cancelled_ids=withdrawn)
    s.frequency, s.rule = body.frequency, body.rule
    if body.timezone:
        s.timezone = body.timezone
    audit(db, cu.id, "schedule.update", "assessment_schedule", s.id, old, body.model_dump())
    db.commit()
    # Occurrences the edited rule still contains come back with the new times; the others stay cancelled.
    created = scheduler.generate_for_schedule(db, s, revive=set(withdrawn))
    for iid in withdrawn:
        inst = db.get(AssessmentInstance, iid)
        if inst.status == "cancelled":
            scheduler.withdraw_emails(db, iid, "Session removed by a schedule change")
    db.commit()
    return {**row(s), "future_instances_replaced": cancelled, "instances_created": created}


def deactivate_schedule(db: Session, cu: CurrentUser, sid: int) -> dict:
    s = get_or_404(db, AssessmentSchedule, sid, "Schedule")
    s.is_active = False
    n = scheduler.cancel_future_instances(db, s)
    audit(db, cu.id, "schedule.deactivate", "assessment_schedule", s.id, new={"cancelled_instances": n})
    db.commit()
    return {"cancelled_instances": n}


# ---------------------------------------------------------------- instances / calendar

def inst_out(db: Session, inst: AssessmentInstance, a: Assessment | None = None, scope: set[int] | None = None) -> dict:
    a = a or db.get(Assessment, inst.assessment_id)
    v = db.get(AssessmentVersion, inst.version_id)
    cq = select(AssessmentAssignment.status, func.count()).where(AssessmentAssignment.instance_id == inst.id)
    if scope is not None:  # a scoped caller's counts only include their own people
        cq = cq.where(AssessmentAssignment.user_id.in_(scope))
    counts = dict(db.execute(cq.group_by(AssessmentAssignment.status)).all())
    out = row(inst)
    out.update({"assessment_name": a.name, "kind": a.kind, "mode": v.mode, "version": v.version,
                "duration_minutes": merged_settings(v.settings)["duration_minutes"],
                "result_policy": merged_settings(v.settings)["result_policy"],
                "paper_mode": merged_settings(v.settings)["paper_mode"],
                "assigned": sum(n for s, n in counts.items() if s != "cancelled" or inst.status == "cancelled"), "status_counts": counts,
                "open_now": inst.status == "scheduled" and clock.aware(inst.opens_at) <= clock.now() < clock.aware(inst.closes_at),
                "publish_at": iso(inst.publish_at) if inst.publish_at else iso(inst.created_at),
                "published_at": iso(inst.published_at),
                "is_published": scheduler.is_published(inst),
                "lifecycle": instance_lifecycle(db, inst, a, merged_settings(v.settings))})
    return out


def list_instances(db: Session, start: datetime | None, end: datetime | None, assessment_id: int | None,
                   page: int | None, page_size: int | None, q: str | None = None, status: str | None = None,
                   kind: str | None = None, department_id: int | None = None, sort: str | None = None,
                   cu: CurrentUser | None = None) -> list[dict] | dict:
    stmt = select(AssessmentInstance)
    scope = results_scope(db, cu) if cu is not None else None
    if scope is not None:
        stmt = stmt.where(visible_instance_filter(scope))
    if start:
        stmt = stmt.where(AssessmentInstance.closes_at >= start)
    if end:
        stmt = stmt.where(AssessmentInstance.opens_at <= end)
    if assessment_id:
        stmt = stmt.where(AssessmentInstance.assessment_id == assessment_id)
    if status:
        stmt = stmt.where(AssessmentInstance.status.in_(status.split(",")))
    a_filter = []
    if q and q.strip():
        a_filter.append(func.lower(Assessment.name).like(f"%{q.strip().lower()}%"))
    if kind:
        a_filter.append(Assessment.kind.in_(kind.split(",")))
    if department_id:
        a_filter.append(Assessment.department_id == department_id)
    if a_filter:
        stmt = stmt.where(AssessmentInstance.assessment_id.in_(select(Assessment.id).where(*a_filter)))
    key, desc = (sort or "opens_at").lstrip("-"), (sort or "").startswith("-")
    sorts = {"opens_at": AssessmentInstance.opens_at, "closes_at": AssessmentInstance.closes_at,
             "publish_at": AssessmentInstance.publish_at, "status": AssessmentInstance.status,
             "assessment": select(Assessment.name).where(Assessment.id == AssessmentInstance.assessment_id).scalar_subquery()}
    col = sorts.get(key, AssessmentInstance.opens_at)
    p = PageParams(page, page_size, cap=INSTANCE_LIST_CAP)
    items, total = fetch(db, stmt.order_by((col.desc() if desc else col.asc()).nulls_last(),
                                           AssessmentInstance.id.desc() if desc else AssessmentInstance.id.asc()), p)
    out = [inst_out(db, i, scope=scope) for i in items]
    return envelope(out, total, p) if p.paged else out


def _attempt_rows(db: Session, assignment_ids: list[int]) -> dict[int, list[dict]]:
    by_asg: dict[int, list[dict]] = {}
    if not assignment_ids:
        return by_asg
    for att, res in db.execute(select(Attempt, EvaluationResult).outerjoin(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
                               .where(Attempt.assignment_id.in_(assignment_ids)).order_by(Attempt.attempt_number, Attempt.id)):
        by_asg.setdefault(att.assignment_id, []).append({
            "id": att.id, "attempt_number": att.attempt_number, "status": att.status,
            "started_at": clock.aware(att.started_at).isoformat(),
            "submitted_at": clock.aware(att.submitted_at).isoformat() if att.submitted_at else None,
            "submit_reason": att.submit_reason, "percentage": res.percentage if res else None,
            "passed": res.passed if res else None, "review_status": res.review_status if res else None})
    return by_asg


def list_assignments(db: Session, cu: CurrentUser, iid: int, q: str | None, status: str | None,
                     department_id: int | None, sort: str | None, page: int | None, page_size: int | None,
                     designation_id: int | None = None) -> list[dict] | dict:
    """People assigned to one session with their attempts and results. Scope applied before counting."""
    ensure_instance_visible(db, cu, get_or_404(db, AssessmentInstance, iid, "Instance"))
    stmt = select(AssessmentAssignment).join(User, User.id == AssessmentAssignment.user_id).where(
        AssessmentAssignment.instance_id == iid)
    scope = results_scope(db, cu)
    if scope is not None:
        stmt = stmt.where(AssessmentAssignment.user_id.in_(scope))
    if status:
        stmt = stmt.where(AssessmentAssignment.status.in_(status.split(",")))
    if q and q.strip():
        stmt = stmt.where(func.lower(User.full_name).like(f"%{q.strip().lower()}%"))
    # As recorded on the assignment; rows from before that was recorded use the person's profile now.
    unrecorded = and_(AssessmentAssignment.department_id.is_(None), AssessmentAssignment.designation_id.is_(None))
    if department_id:
        stmt = stmt.where(or_(AssessmentAssignment.department_id == department_id, and_(unrecorded, AssessmentAssignment.user_id.in_(
            select(EmployeeProfile.user_id).where(EmployeeProfile.department_id == department_id)))))
    if designation_id:
        stmt = stmt.where(or_(AssessmentAssignment.designation_id == designation_id, and_(unrecorded, AssessmentAssignment.user_id.in_(
            select(EmployeeProfile.user_id).where(EmployeeProfile.designation_id == designation_id)))))
    key, desc = (sort or "employee").lstrip("-"), (sort or "").startswith("-")
    sorts = {"employee": User.full_name, "status": AssessmentAssignment.status,
             "percentage": select(func.max(EvaluationResult.percentage)).join(Attempt, Attempt.id == EvaluationResult.attempt_id)
             .where(Attempt.assignment_id == AssessmentAssignment.id).scalar_subquery()}
    col = sorts.get(key, User.full_name)
    p = PageParams(page, page_size, cap=ASSIGNMENT_LIST_CAP)
    items, total = fetch(db, stmt.order_by((col.desc() if desc else col.asc()).nulls_last(), AssessmentAssignment.id), p)
    users = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_([a.user_id for a in items])))} if items else {}
    attempts = _attempt_rows(db, [a.id for a in items])
    # Department and designation as recorded on the assignment; older rows fall back to the person's profile now.
    from ..question_allocation import profile
    place = profile.placements(db, [a.user_id for a in items if a.department_id is None and a.designation_id is None])
    dept_names = dict(db.execute(select(Department.id, Department.name)).all()) if items else {}
    desig_names = dict(db.execute(select(Designation.id, Designation.name)).all()) if items else {}

    def placed(a: AssessmentAssignment) -> tuple:
        dep, des = (a.department_id, a.designation_id) if (a.department_id or a.designation_id) else place.get(a.user_id, (None, None))
        return dept_names.get(dep), desig_names.get(des)
    out = [{"assignment_id": a.id, "user_id": a.user_id, "full_name": users.get(a.user_id), "status": a.status, "revoked": a.revoked_at is not None,
            "department": placed(a)[0], "designation": placed(a)[1],
            "extra_attempts": a.extra_attempts, "attempts": attempts.get(a.id, [])} for a in items]
    return envelope(out, total, p) if p.paged else out


def export_rows(db: Session, cu: CurrentUser, iid: int) -> tuple[str, list[str], list[list]]:
    """(session name, header, one line per attempt, or per person without one) for the CSV of the monitoring page."""
    first = list_assignments(db, cu, iid, None, None, None, None, 1, ASSIGNMENT_LIST_CAP)
    people = list(first["items"])
    for page in range(2, first["total_pages"] + 1):
        people += list_assignments(db, cu, iid, None, None, None, None, page, ASSIGNMENT_LIST_CAP)["items"]
    mail = {j.user_id: j.status for j in instance_emails(db, iid, ("assign", "candidate"))}  # the latest one wins
    inst = db.get(AssessmentInstance, iid)
    head = ["Name", "Department", "Designation", "Status", "E-mail", "Attempt", "Started (UTC)", "Submitted (UTC)", "Score %", "Result"]
    out = []
    for p in people:
        who = [p["full_name"], p["department"], p["designation"], p["status"], mail.get(p["user_id"], "not sent")]
        for a in p["attempts"] or [None]:
            out.append(who + ([None] * 5 if a is None else [
                a["attempt_number"], a["started_at"], a["submitted_at"], a["percentage"],
                None if a["passed"] is None else "Pass" if a["passed"] else "Fail"]))
    return db.get(Assessment, inst.assessment_id).name, head, out


def remind(db: Session, cu: CurrentUser, iid: int) -> dict:
    """Remind everyone who has not finished a published, still-running session: one in-app notice and one e-mail
    each. Pressing it again within the hour tells nobody twice. An e-mail that cannot be sent stays queued and is
    retried by the worker; it never changes the assignments."""
    inst = get_or_404(db, AssessmentInstance, iid, "Instance")
    if inst.status != "scheduled":
        raise HTTPException(409, "This session is closed or cancelled, so there is nobody to remind")
    if not scheduler.is_published(inst):
        raise HTTPException(409, "This session is not published yet: people have not been told about it")
    stamp = clock.now().strftime("%Y%m%d%H")
    sent = already = 0
    for uid in db.scalars(select(AssessmentAssignment.user_id).where(
            AssessmentAssignment.instance_id == iid, AssessmentAssignment.status.in_(("assigned", "in_progress")))):
        user = db.get(User, uid)
        if user is None or user.status != "active":
            continue
        key = f"nudge:{iid}:{uid}:{stamp}"
        if db.scalar(select(Notification.id).where(Notification.dedupe_key == key)):
            already += 1
            continue
        ctx, _ = scheduler.message_context(db, inst, user)
        notify(db, uid, "assessment", f"Reminder: {ctx['assessment']}", f"Closes {ctx['closes_at']}",
               link="/my/assessments", dedupe_key=key)
        queue_email(db, "assessment_reminder", user, ctx, dedupe_key=f"email:{key}")
        sent += 1
    audit(db, cu.id, "instance.remind", "assessment_instance", iid, new={"reminded": sent})
    db.commit()
    return {"reminded": sent, "already_reminded": already}


def retry_emails(db: Session, cu: CurrentUser, iid: int) -> dict:
    """Send this session's failed messages again. Assignments and attempts are not touched."""
    get_or_404(db, AssessmentInstance, iid, "Instance")
    if not cu.has("assessments.manage") and db.scalar(
            select(CandidateApplication.id).where(CandidateApplication.instance_id == iid).limit(1)) is None:
        raise HTTPException(403, "This is not a recruitment assessment")
    failed = [j for j in instance_emails(db, iid) if j.status == "failed"]
    for j in failed:
        j.status, j.send_after, j.max_attempts = "queued", clock.now(), j.attempts + 3
    if failed:
        audit(db, cu.id, "instance.retry_emails", "assessment_instance", iid, new={"retried": len(failed)})
    db.commit()
    return {"retried": len(failed)}


def instance_detail(db: Session, cu: CurrentUser, iid: int) -> dict:
    inst = get_or_404(db, AssessmentInstance, iid, "Instance")
    scope = ensure_instance_visible(db, cu, inst)
    out = inst_out(db, inst, scope=scope)
    marks = select(func.count(EvaluationResult.id), func.avg(EvaluationResult.percentage)).join(
        Attempt, Attempt.id == EvaluationResult.attempt_id).where(Attempt.instance_id == iid)
    if scope is not None:
        marks = marks.where(Attempt.user_id.in_(scope))
    out["emails"] = dict(Counter(j.status for j in instance_emails(db, iid) if scope is None or j.user_id in scope))
    n, avg = db.execute(marks).one()
    out["evaluated"], out["average_percent"] = n or 0, round(float(avg), 1) if avg is not None else None
    people = []
    for asg, u in db.execute(select(AssessmentAssignment, User).join(User, User.id == AssessmentAssignment.user_id)
                             .where(AssessmentAssignment.instance_id == iid).order_by(User.full_name)):
        if scope is not None and u.id not in scope:
            continue
        attempts = []
        for att in db.scalars(select(Attempt).where(Attempt.assignment_id == asg.id).order_by(Attempt.attempt_number)):
            res = db.scalar(select(EvaluationResult).where(EvaluationResult.attempt_id == att.id))
            attempts.append({"id": att.id, "attempt_number": att.attempt_number, "status": att.status,
                             "started_at": clock.aware(att.started_at).isoformat(),
                             "submitted_at": clock.aware(att.submitted_at).isoformat() if att.submitted_at else None,
                             "submit_reason": att.submit_reason, "percentage": res.percentage if res else None,
                             "passed": res.passed if res else None, "review_status": res.review_status if res else None})
        people.append({"assignment_id": asg.id, "user_id": u.id, "full_name": u.full_name, "status": asg.status, "revoked": asg.revoked_at is not None,
                       "extra_attempts": asg.extra_attempts, "attempts": attempts})
    out["assignments"] = people
    out["recruitment"] = db.scalar(select(CandidateApplication.id).where(CandidateApplication.instance_id == iid).limit(1)) is not None
    return out


def add_people(db: Session, cu: CurrentUser, iid: int, user_ids: list[int]) -> dict:
    inst = get_or_404(db, AssessmentInstance, iid, "Instance")
    if inst.status != "scheduled" or clock.aware(inst.closes_at) <= clock.now():
        raise HTTPException(409, "This session is closed")
    wanted = set(user_ids)
    # Same eligibility as scheduled targets: active accounts with an employee profile (deactivated and
    # pending-invitation accounts are never assigned).
    ok = set(db.scalars(select(User.id).join(EmployeeProfile, EmployeeProfile.user_id == User.id)
                        .where(User.id.in_(wanted), User.status == "active"))) if wanted else set()
    if wanted - ok:
        raise HTTPException(422, {"message": "Only active employees can be assigned; deactivated, pending-invitation "
                                             "or unknown accounts were refused and nobody was assigned",
                                  "user_ids": sorted(wanted - ok)})
    n = _give_back(db, inst, wanted) + scheduler.assign_instance(db, inst, wanted)
    audit(db, cu.id, "instance.assign", "assessment_instance", iid, new={"user_ids": user_ids})
    db.commit()
    return {"assigned": n}


def _give_back(db: Session, inst: AssessmentInstance, user_ids: set[int]) -> int:
    """People this session was taken back from get it again, and are told again."""
    back = list(db.scalars(select(AssessmentAssignment).where(
        AssessmentAssignment.instance_id == inst.id, AssessmentAssignment.revoked_at.is_not(None),
        AssessmentAssignment.user_id.in_(user_ids - scheduler.answer_key_holders(db, user_ids)))))
    for asg in back:
        asg.status, asg.revoked_at = "assigned", None
        if scheduler.is_published(inst):
            scheduler.announce(db, inst, asg.user_id, again=int(clock.now().timestamp()))
    db.flush()
    return len(back)


def revoke_people(db: Session, cu: CurrentUser, iid: int, assignment_ids: list[int] | None) -> dict:
    """Take one session back from the chosen people, or from everybody who has not started (None). Somebody who has started
    or finished keeps their attempt and result and is counted as skipped."""
    inst = get_or_404(db, AssessmentInstance, iid, "Instance")
    _ensure_not_finished(inst, "changed")
    if db.scalar(select(CandidateApplication.id).where(CandidateApplication.instance_id == iid).limit(1)):
        raise HTTPException(409, "This is a recruitment assessment. Revoke the candidates' sign-ins under Invitations.")
    q = select(AssessmentAssignment).where(AssessmentAssignment.instance_id == iid, AssessmentAssignment.status != "cancelled")
    if assignment_ids is not None:
        q = q.where(AssessmentAssignment.id.in_(assignment_ids))
    # Locked, like the start of an attempt: whoever comes second sees what the first one did.
    found = list(db.scalars(q.order_by(AssessmentAssignment.id).with_for_update().execution_options(populate_existing=True)))
    began = set(db.scalars(select(Attempt.assignment_id).where(Attempt.instance_id == iid)))
    chosen = [a for a in found if a.status == "assigned" and a.id not in began]
    now, users = clock.now(), {a.user_id for a in chosen}
    scheduler.withdraw_emails_of(db, iid, users, "Examination revoked")
    name, published, stamp = db.get(Assessment, inst.assessment_id).name, scheduler.is_published(inst), int(now.timestamp())
    for asg in chosen:
        asg.status, asg.revoked_at = "cancelled", now
        scheduler.release_paper(db, iid, asg.user_id)
        if published:  # nobody was told about an unpublished session
            notify(db, asg.user_id, "assessment", f"You no longer need to take: {name}", dedupe_key=f"revoke:{iid}:{asg.user_id}:{stamp}")
            scheduler.announce_cancellation(db, inst, asg.user_id, again=stamp)
    if chosen:
        audit(db, cu.id, "instance.revoke", "assessment_instance", iid, new={"user_ids": sorted(users)})
    db.commit()
    return {"revoked": len(chosen), "skipped": len(found) - len(chosen) if assignment_ids is None else len(set(assignment_ids)) - len(chosen)}


def _ensure_not_finished(inst: AssessmentInstance, action: str) -> None:
    """Cancelled and completed sessions are history: they cannot be cancelled (again) or rescheduled."""
    if inst.status == "cancelled":
        raise HTTPException(409, "This session is already cancelled" if action != "rescheduled"
                            else "Cancelled sessions cannot be rescheduled; schedule a new session")
    if inst.status == "closed" or clock.aware(inst.closes_at) <= clock.now():
        raise HTTPException(409, f"This session has completed; completed sessions cannot be {action}")


def cancel_instance(db: Session, cu: CurrentUser, iid: int) -> dict:
    inst = get_or_404(db, AssessmentInstance, iid, "Instance")
    _ensure_not_finished(inst, "cancelled")
    if db.scalar(select(Attempt.id).where(Attempt.instance_id == iid)):
        raise HTTPException(409, "Attempts have already started; this session cannot be cancelled")
    inst.status = "cancelled"
    a = db.get(Assessment, inst.assessment_id)
    published = scheduler.is_published(inst)
    scheduler.withdraw_emails(db, iid)  # queued reminders / announcements of a cancelled session are never sent
    for asg in db.scalars(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == iid, AssessmentAssignment.status != "cancelled")):
        asg.status = "cancelled"
        if published:  # nobody was told about an unpublished session, so nobody is told it was cancelled
            notify(db, asg.user_id, "assessment", f"Assessment cancelled: {a.name}",
                   dedupe_key=f"cancel:{iid}:{asg.user_id}")
            scheduler.announce_cancellation(db, inst, asg.user_id)
    audit(db, cu.id, "instance.cancel", "assessment_instance", iid)
    db.commit()
    return inst_out(db, inst)


def reschedule_instance(db: Session, cu: CurrentUser, iid: int, body: RescheduleIn) -> dict:
    inst = get_or_404(db, AssessmentInstance, iid, "Instance")
    _ensure_not_finished(inst, "rescheduled")
    if db.scalar(select(Attempt.id).where(Attempt.instance_id == iid)):
        raise HTTPException(409, "Attempts have already started; reschedule is not possible")
    o, c = clock.aware(body.opens_at), clock.aware(body.closes_at)
    if c <= o or c <= clock.now():
        raise HTTPException(422, "Closing time must be after opening time and in the future")
    now = clock.now()
    was_published = inst.published_at is not None or scheduler.is_published(inst, now)
    p = clock.aware(body.publish_at) if body.publish_at else None
    if p is not None:
        if p > o:
            raise HTTPException(422, "The publication time must be on or before the opening time")
        if was_published and p > now:
            raise HTTPException(409, "This session is already published; it cannot be hidden from employees again")
    elif not was_published and inst.publish_at is not None and clock.aware(inst.publish_at) > o:
        p = o  # keep publish_at <= opens_at
    old = {"opens_at": inst.opens_at, "closes_at": inst.closes_at, "publish_at": inst.publish_at}
    moved = clock.aware(inst.opens_at) != o or clock.aware(inst.closes_at) != c
    inst.opens_at, inst.closes_at = o, c
    if p is not None and not was_published:
        inst.publish_at = p
    a = db.get(Assessment, inst.assessment_id)
    if was_published:
        for asg in db.scalars(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == iid, AssessmentAssignment.status != "cancelled")):
            notify(db, asg.user_id, "assessment", f"Assessment rescheduled: {a.name}",
                   dedupe_key=f"resched:{iid}:{asg.user_id}:{int(o.timestamp())}")
        if moved:  # reminders at the new times (old ones cancelled), new times in unsent e-mails, reschedule e-mail
            db.flush()
            scheduler.announce_move(db, inst)
    audit(db, cu.id, "instance.reschedule", "assessment_instance", iid, old,
          {"opens_at": o, "closes_at": c, "publish_at": inst.publish_at})
    db.commit()
    if not was_published and scheduler.is_published(inst):
        scheduler.publish_due_instances(db)  # publication moved to now or earlier: announce immediately
    return inst_out(db, inst)


def publish_now(db: Session, cu: CurrentUser, iid: int, body: PublishNowIn | None = None) -> dict:
    """Publish a scheduled session immediately (employees see it and are notified now)."""
    inst = get_or_404(db, AssessmentInstance, iid, "Instance")
    if inst.status != "scheduled" or clock.aware(inst.closes_at) <= clock.now():
        raise HTTPException(409, "Only scheduled sessions that have not closed can be published")
    if inst.published_at is not None:
        raise HTTPException(409, "This session is already published")
    old = inst.publish_at
    inst.publish_at = clock.now()
    audit(db, cu.id, "instance.publish_now", "assessment_instance", iid, {"publish_at": old},
          {"publish_at": inst.publish_at, "note": body.note if body else None})
    db.commit()
    scheduler.publish_due_instances(db)
    db.refresh(inst)
    return inst_out(db, inst)


def release_results(db: Session, cu: CurrentUser, iid: int) -> dict:
    inst = get_or_404(db, AssessmentInstance, iid, "Instance")
    if inst.results_released_at:
        raise HTTPException(409, "Results already released")
    inst.results_released_at = clock.now()
    for att, res in db.execute(select(Attempt, EvaluationResult).join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
                               .where(Attempt.instance_id == iid)):
        notify_result(db, att, res)
    audit(db, cu.id, "instance.release_results", "assessment_instance", iid)
    db.commit()
    return {"ok": True}


def grant_retake(db: Session, cu: CurrentUser, asg_id: int, body: RetakeIn) -> dict:
    asg = get_or_404(db, AssessmentAssignment, asg_id, "Assignment")
    inst = db.get(AssessmentInstance, asg.instance_id)
    if clock.aware(inst.closes_at) <= clock.now():
        raise HTTPException(409, "The assessment window has closed. Schedule a new session for a retake.")
    asg.extra_attempts += body.extra_attempts
    if asg.status in ("completed", "missed"):
        asg.status = "assigned"
    notify(db, asg.user_id, "assessment", "Retake granted", body.reason, link="/my/assessments",
           dedupe_key=f"retake:{asg.id}:{asg.extra_attempts}")
    audit(db, cu.id, "assessment.retake", "assessment_assignment", asg.id, new=body.model_dump())
    db.commit()
    return {"extra_attempts": asg.extra_attempts}

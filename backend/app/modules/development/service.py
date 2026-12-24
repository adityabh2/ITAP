"""Development plans, activities and milestones, rule-based suggestions from skill gaps, and the recommended
(draft) plan created automatically when a monthly review is approved.

Transactions: endpoint functions commit; ``recommend_from_review`` only flushes (the review approval commits).
"""
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ... import models as _models
from ...core import clock
from ...core.permissions import can_manage_user, ensure_can_manage_user, ensure_can_view_user, scoped_user_ids
from ...core.security import CurrentUser
from ...models import (AssessmentAssignment, AssessmentInstance, DevelopmentActivity, DevelopmentMilestone,
                       DevelopmentPlan, Skill, SkillEvidence, User, WorkModule)
from ...services.audit import audit
from ...utils import get_or_404, row
from ...utils.pagination import PageParams, envelope, fetch
from ..notifications.service import notify, queue_email
from ..skills.service import skill_matrix
from .schemas import ActivityIn, ActivityProgressIn, PlanEdit, PlanIn

ACTIVITY_TYPES = ["learning", "documentation", "mentoring", "practice", "session", "assessment", "supervised_work"]
SUGGESTIONS = {
    1: ("learning", "Structured fundamentals course with guided practice"),
    2: ("practice", "Guided practice on real tasks with a mentor reviewing the output"),
    3: ("supervised_work", "Own a supervised piece of work that exercises this skill end-to-end"),
}
PLAN_STATUSES = ("recommended", "active", "completed", "cancelled")
PLAN_LIST_CAP = 500  # unpaged /development/plans never returns more than this
PLAN_SORTS = {"updated": DevelopmentPlan.updated_at, "title": DevelopmentPlan.title, "status": DevelopmentPlan.status,
              "target_date": DevelopmentPlan.target_date, "employee": User.full_name}


def _lookups(db: Session) -> dict:
    return {"users": {u.id: u.full_name for u in db.scalars(select(User))},
            "skills": {s.id: s.name for s in db.scalars(select(Skill))},
            "modules": {m.id: m.name for m in db.scalars(select(WorkModule))}}


def plan_out(db: Session, p: DevelopmentPlan, lk: dict | None = None) -> dict:
    lk = lk or _lookups(db)
    users, skills = lk["users"], lk["skills"]
    out = row(p)
    out["employee"] = users.get(p.user_id)
    out["approved_by_name"] = users.get(p.approved_by)
    acts = []
    for a in db.scalars(select(DevelopmentActivity).where(DevelopmentActivity.plan_id == p.id).order_by(DevelopmentActivity.due_date)):
        ao = row(a)
        ao["skill"] = skills.get(a.skill_id)
        ao["module"] = lk["modules"].get(a.module_id)
        ao["mentor"] = users.get(a.mentor_id)
        ao["milestones"] = [row(m) for m in db.scalars(select(DevelopmentMilestone).where(DevelopmentMilestone.activity_id == a.id))]
        ao["overdue"] = bool(a.due_date and a.due_date < clock.now().date() and a.status not in ("completed", "cancelled"))
        acts.append(ao)
    out["activities"] = acts
    out["progress"] = round(sum(a["progress"] for a in acts) / len(acts)) if acts else 0
    return out


def _status_counts(db: Session, base) -> dict:
    sub = base.order_by(None).with_only_columns(DevelopmentPlan.status).subquery()
    return {st: n for st, n in db.execute(select(sub.c.status, func.count()).group_by(sub.c.status))}


def list_plans(db: Session, cu: CurrentUser, user_id: int | None, status: str | None = None, source: str | None = None,
               search: str | None = None, sort: str | None = None, page: int | None = None,
               page_size: int | None = None) -> list[dict] | dict:
    """Without `page`: a plain list (capped at PLAN_LIST_CAP). With `page`:
    {items, total, page, page_size, status_counts}. `sort` is a key of PLAN_SORTS, prefixed with "-" for descending."""
    q = select(DevelopmentPlan).join(User, User.id == DevelopmentPlan.user_id)
    scope = scoped_user_ids(db, cu, "development.manage")
    if scope is not None:
        q = q.where(DevelopmentPlan.user_id.in_(scope))
    if user_id:
        q = q.where(DevelopmentPlan.user_id == user_id)
    if search and search.strip():
        term = f"%{search.strip().lower()}%"
        q = q.where(or_(func.lower(DevelopmentPlan.title).like(term), func.lower(User.full_name).like(term)))
    if source:
        q = q.where(DevelopmentPlan.source == source)
    base = q
    if status:
        q = q.where(DevelopmentPlan.status.in_(status.split(",")))
    sort = sort or "-updated"
    col = PLAN_SORTS.get(sort.lstrip("-"), DevelopmentPlan.updated_at)
    q = q.order_by((col.desc() if sort.startswith("-") else col.asc()).nulls_last(), DevelopmentPlan.id.desc())
    p = PageParams(page, page_size, cap=PLAN_LIST_CAP)
    items, total = fetch(db, q, p)
    lk = _lookups(db)
    out = [plan_out(db, x, lk) for x in items]
    return envelope(out, total, p, status_counts=_status_counts(db, base)) if p.paged else out


def my_plans(db: Session, cu: CurrentUser) -> list[dict]:
    """The employee's plans. A recommended plan stays hidden until a manager approves it."""
    lk = _lookups(db)
    return [plan_out(db, p, lk) for p in db.scalars(select(DevelopmentPlan).where(
        DevelopmentPlan.user_id == cu.id, DevelopmentPlan.status != "recommended").order_by(DevelopmentPlan.updated_at.desc()))]


def suggestions(db: Session, cu: CurrentUser, user_id: int) -> list[dict]:
    ensure_can_view_user(db, cu, user_id)
    out = []
    for r in skill_matrix(db, user_id):
        if r["gap"] <= 0:
            continue
        kind, text = SUGGESTIONS.get(min(r["gap"], 3))
        if r["current_level"] is None:
            kind, text = "assessment", "Take a skill assessment to establish a baseline before planning further"
        mods = modules_for_skill(db, r["skill_id"], user_id)
        out.append({"skill_id": r["skill_id"], "skill": r["skill"], "current_level": r["current_level"],
                    "required_level": r["required_level"], "gap": r["gap"], "weight": r["weight"],
                    "suggested_type": kind, "suggestion": text,
                    "modules": [{"id": m.id, "name": m.name} for m in mods]})
    return sorted(out, key=lambda x: (-x["gap"] * x["weight"], x["skill"]))


def create_plan(db: Session, cu: CurrentUser, body: PlanIn) -> dict:
    ensure_can_manage_user(db, cu, body.user_id, "development.manage")
    p = DevelopmentPlan(**body.model_dump(), created_by=cu.id)
    db.add(p)
    db.flush()
    audit(db, cu.id, "development.plan_create", "development_plan", p.id, new=body.model_dump())
    db.commit()
    return plan_out(db, p)


def edit_plan(db: Session, cu: CurrentUser, pid: int, body: PlanEdit) -> dict:
    p = get_or_404(db, DevelopmentPlan, pid, "Plan")
    ensure_can_manage_user(db, cu, p.user_id, "development.manage")
    if body.status and body.status not in ("active", "completed", "cancelled"):
        raise HTTPException(422, "Invalid status")
    if body.status in ("active", "completed") and p.status == "recommended":
        raise HTTPException(409, "Approve the recommended plan first")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    audit(db, cu.id, "development.plan_update", "development_plan", p.id, new=body.model_dump(mode="json"))
    db.commit()
    return plan_out(db, p)


def add_activity(db: Session, cu: CurrentUser, pid: int, body: ActivityIn) -> dict:
    p = get_or_404(db, DevelopmentPlan, pid, "Plan")
    ensure_can_manage_user(db, cu, p.user_id, "development.manage")
    if body.activity_type not in ACTIVITY_TYPES:
        raise HTTPException(422, "Unknown activity type")
    a = DevelopmentActivity(plan_id=p.id, **body.model_dump(exclude={"milestones"}))
    db.add(a)
    db.flush()
    for m in body.milestones:
        if m.strip():
            db.add(DevelopmentMilestone(activity_id=a.id, title=m.strip()))
    u = db.get(User, p.user_id)
    if p.status != "recommended":  # a draft plan is not visible to the employee yet
        notify(db, u.id, "development", f"New development activity: {a.title}", link="/my/development",
               dedupe_key=f"devact:{a.id}")
        queue_email(db, "development_updated", u, {"title": a.title}, dedupe_key=f"email:devact:{a.id}")
    if a.mentor_id:
        notify(db, a.mentor_id, "development", f"You are mentoring {u.full_name}: {a.title}", dedupe_key=f"mentor:{a.id}")
    audit(db, cu.id, "development.activity_add", "development_activity", a.id, new=body.model_dump(mode="json"))
    db.commit()
    return plan_out(db, p)


def activity_progress(db: Session, cu: CurrentUser, aid: int, body: ActivityProgressIn) -> dict:
    """Completing an activity is tracked as development evidence only. It never raises the official
    proficiency level: that requires an assessment or verified work and an authorised rater."""
    a = get_or_404(db, DevelopmentActivity, aid, "Activity")
    p = db.get(DevelopmentPlan, a.plan_id)
    is_owner = p.user_id == cu.id and p.status != "recommended"
    is_mgr = cu.has("development.manage") and can_manage_user(db, cu, p.user_id, "development.manage")
    is_mentor = a.mentor_id == cu.id
    if not (is_owner or is_mgr or is_mentor):
        raise HTTPException(403, "You cannot update this activity")
    if body.status and body.status not in ("planned", "in_progress", "completed", "cancelled"):
        raise HTTPException(422, "Invalid status")
    if body.status == "cancelled" and not is_mgr:
        raise HTTPException(403, "Only a manager can cancel an activity")
    if body.milestone_id is not None:
        m = get_or_404(db, DevelopmentMilestone, body.milestone_id, "Milestone")
        if m.activity_id != a.id:
            raise HTTPException(404, "Milestone not in this activity")
        m.done = bool(body.milestone_done)
        m.done_at = clock.now() if m.done else None
    if body.progress is not None:
        a.progress = body.progress
    if body.outcome_note is not None:
        a.outcome_note = body.outcome_note
    if body.status:
        old = a.status
        a.status = body.status
        if body.status == "completed" and old != "completed":
            a.completed_at, a.progress = clock.now(), 100
            if a.skill_id:
                db.add(SkillEvidence(user_id=p.user_id, skill_id=a.skill_id, source_type="development", source_id=a.id,
                                     recorded_by=cu.id, note=f"Completed development activity: {a.title}", at=clock.now()))
    audit(db, cu.id, "development.activity_progress", "development_activity", a.id, new=body.model_dump())
    db.commit()
    return plan_out(db, p)


# ---------------------------------------------------------------- recommended plans (after a monthly review)

# Optional skill-mapping tables the learning-modules feature may provide; looked up by name so this module keeps
# working (falling back to work_modules.skill_id) whether or not they exist.
MODULE_MAPPING_MODELS = ("WorkModuleSkill", "ModuleSkill", "LearningModuleSkill", "ModuleSkillMapping")
COMPONENT_ACTIONS = {
    "assessments": ("assessment", "prepare for the next scheduled assessment",
                    "Review last month's incorrect answers by skill before the next assessment."),
    "work": ("supervised_work", "weekly check-ins on assigned work",
             "Agree priorities each week and aim for on-time, verified delivery at the expected quality."),
    "goals": ("practice", "break goals into weekly targets",
              "Split each goal into weekly targets and record progress every week."),
    "skills": ("assessment", "establish skill baselines",
               "Take a skill assessment so every required skill has an evidence-backed level."),
    "learning": ("learning", "complete the planned learning activities", "Finish the open development activities."),
}


def modules_for_skill(db: Session, skill_id: int, user_id: int | None = None, limit: int = 3) -> list[WorkModule]:
    """Active modules mapped to a skill (the module's own skill_id plus any optional mapping table). The employee's
    own modules come first."""
    ids = set(db.scalars(select(WorkModule.id).where(WorkModule.skill_id == skill_id)))
    for name in MODULE_MAPPING_MODELS:
        m = getattr(_models, name, None)
        if m is not None and hasattr(m, "module_id") and hasattr(m, "skill_id"):
            try:
                ids |= set(db.scalars(select(m.module_id).where(m.skill_id == skill_id)))
            except Exception:  # noqa: BLE001 - an unexpected mapping shape must not break approvals
                pass
    if not ids:
        return []
    mods = [m for m in db.scalars(select(WorkModule).where(WorkModule.id.in_(ids))) if m.status == "active"]
    mods.sort(key=lambda m: (m.user_id != user_id, m.name))
    return mods[:limit]


def next_assessment(db: Session, user_id: int) -> tuple[date | None, int | None]:
    """(opening date, assessment id) of the employee's next scheduled assessment, if any."""
    r = db.execute(select(AssessmentInstance.opens_at, AssessmentInstance.assessment_id)
                   .join(AssessmentAssignment, AssessmentAssignment.instance_id == AssessmentInstance.id)
                   .where(AssessmentAssignment.user_id == user_id, AssessmentAssignment.status == "assigned",
                          AssessmentInstance.status == "scheduled", AssessmentInstance.opens_at > clock.now())
                   .order_by(AssessmentInstance.opens_at).limit(1)).first()
    return (clock.aware(r[0]).date(), r[1]) if r else (None, None)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def recommend_from_review(db: Session, review, period: str, areas: list[dict], actor_id: int | None) -> DevelopmentPlan | None:
    """Create the recommended (draft) plan for a review's development areas. Idempotent per review; returns None
    when nothing is below target. The plan stays hidden from the employee until a manager approves it.

    Per skill below its required level: target = required level, suggested completion 30 days per level of gap
    (max 90), reassessment at the next scheduled assessment if it falls after that date (else completion + 7 days),
    the best mapped learning module, and three milestones. Per component below target without a skill: one
    component-specific activity due in 30 days."""
    existing = db.scalar(select(DevelopmentPlan).where(DevelopmentPlan.review_id == review.id,
                                                       DevelopmentPlan.source == "review_recommendation"))
    if existing or not areas:
        return existing
    today = clock.now().date()
    next_date, next_assessment_id = next_assessment(db, review.user_id)
    plan = DevelopmentPlan(user_id=review.user_id, title=f"Development plan — {period} review", created_by=actor_id,
                           review_id=review.id, status="recommended", source="review_recommendation",
                           next_assessment_date=next_date,
                           recommendation={"period": period, "areas": areas, "generated_at": clock.now().isoformat()})
    db.add(plan)
    db.flush()
    due_dates = []
    skill_areas = [a for a in areas if a["kind"] == "skill"][:5]
    for a in skill_areas:
        gap = max(1, min(int(a.get("gap") or 1), 3))
        due = today + timedelta(days=30 * gap)
        reassess = next_date if next_date and next_date >= due else due + timedelta(days=7)
        mods = modules_for_skill(db, a["skill_id"], review.user_id)
        if mods:
            kind, title = "learning", f"{a['label']}: complete the module “{mods[0].name}”"
            desc = "Recommended modules: " + ", ".join(m.name for m in mods)
        else:
            kind, desc = SUGGESTIONS[gap]
            title = f"{a['label']}: {kind.replace('_', ' ')}"
        act = DevelopmentActivity(plan_id=plan.id, skill_id=a["skill_id"], activity_type=kind, title=title[:200],
                                  description=desc, current_level=a.get("current_level"),
                                  target_level=a.get("target_level"), due_date=due, reassessment_date=reassess,
                                  module_id=mods[0].id if mods else None, linked_assessment_id=next_assessment_id)
        db.add(act)
        db.flush()
        steps = ([f"Complete the module “{mods[0].name}”"] if mods else []) + [
            "Apply the skill on a real task and record the evidence", f"Reassessment by {reassess.isoformat()}"]
        for m in steps:
            db.add(DevelopmentMilestone(activity_id=act.id, title=m[:200]))
        due_dates.append(due)
    for a in areas:
        if a["kind"] != "component" or (a["component"] == "skills" and skill_areas):
            continue
        kind, what, desc = COMPONENT_ACTIONS.get(a["component"], COMPONENT_ACTIONS["learning"])
        due = today + timedelta(days=30)
        act = DevelopmentActivity(plan_id=plan.id, activity_type=kind, title=f"{a['label']}: {what}"[:200],
                                  description=f"{desc} Last month: {a['score']:g} (target {a['target']:g}).",
                                  due_date=due, reassessment_date=next_date,
                                  linked_assessment_id=next_assessment_id if kind == "assessment" else None)
        db.add(act)
        db.flush()
        for m in ("Agree the approach with your manager", "Mid-month check-in", "Review at the next monthly review"):
            db.add(DevelopmentMilestone(activity_id=act.id, title=m))
        due_dates.append(due)
    plan.target_date = max(due_dates) if due_dates else None
    notify_to = review.reviewer_id or actor_id
    if notify_to:
        notify(db, notify_to, "development", "Recommended development plan ready for approval",
               _cap(f"{period}: {len(due_dates)} activities"), link="/admin/development?status=recommended",
               dedupe_key=f"devrec:{plan.id}")
    audit(db, actor_id, "development.plan_recommend", "development_plan", plan.id,
          new={"review_id": review.id, "areas": len(areas)})
    return plan


def approve_plan(db: Session, cu: CurrentUser, pid: int) -> dict:
    p = get_or_404(db, DevelopmentPlan, pid, "Plan")
    if p.user_id == cu.id:
        raise HTTPException(403, "You cannot approve your own development plan")
    ensure_can_manage_user(db, cu, p.user_id, "development.manage")
    if p.status != "recommended":
        raise HTTPException(409, "Only a recommended plan can be approved")
    p.status, p.approved_by, p.approved_at = "active", cu.id, clock.now()
    u = db.get(User, p.user_id)
    notify(db, u.id, "development", f"New development plan: {p.title}", link="/my/development", dedupe_key=f"devplan:{p.id}")
    queue_email(db, "development_updated", u, {"title": p.title}, dedupe_key=f"email:devplan:{p.id}")
    audit(db, cu.id, "development.plan_approve", "development_plan", p.id, {"status": "recommended"}, {"status": "active"})
    db.commit()
    return plan_out(db, p)

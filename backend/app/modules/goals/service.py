"""Employee and department goals: assignment, progress updates and manager verification.

Transactions: endpoint functions commit.
"""
from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import can_manage_user, ensure_can_manage_user, ensure_can_view_user, scoped_user_ids
from ...core.security import CurrentUser
from ...models import EmployeeGoal, EmployeeProfile, GoalUpdate, User
from ...services.audit import audit
from ...utils import get_or_404, row
from ...utils.pagination import PageParams, envelope, fetch
from ..notifications.service import notify
from ..work.service import lookups
from .schemas import GoalIn, GoalProgressIn, GoalVerifyIn

GOAL_LIST_CAP = 1000  # unpaged /goals never returns more than this


def goal_out(g: EmployeeGoal, lk: dict) -> dict:
    out = row(g)
    out["employee"] = lk["users"].get(g.user_id)
    out["skill"] = lk["skills"].get(g.skill_id)
    out["department"] = lk["depts"].get(g.department_id)
    out["progress_pct"] = round(min(g.current_value / g.target_value * 100, 100), 1) if g.target_value else 0
    return out


def list_goals(db: Session, cu: CurrentUser, user_id: int | None, department_id: int | None, mine: bool,
               status: str | None, page: int | None, page_size: int | None, search: str | None = None,
               sort: str | None = None) -> list[dict] | dict:
    q = select(EmployeeGoal)
    if mine or not cu.has("goals.manage"):
        my_dept = db.scalar(select(EmployeeProfile.department_id).where(EmployeeProfile.user_id == cu.id))
        q = q.where(or_(EmployeeGoal.user_id == cu.id, and_(EmployeeGoal.user_id.is_(None), EmployeeGoal.department_id == my_dept)))
    else:
        scope = scoped_user_ids(db, cu, "goals.manage")
        if scope is not None:
            q = q.where(or_(EmployeeGoal.user_id.in_(scope), EmployeeGoal.assigned_by == cu.id))
        if user_id:
            q = q.where(EmployeeGoal.user_id == user_id)
        if department_id:
            q = q.where(EmployeeGoal.department_id == department_id)
    if status:
        q = q.where(EmployeeGoal.status.in_(status.split(",")))
    if search and search.strip():
        term = f"%{search.strip().lower()}%"
        q = q.where(or_(func.lower(EmployeeGoal.title).like(term),
                        EmployeeGoal.user_id.in_(select(User.id).where(func.lower(User.full_name).like(term)))))
    key, desc = (sort or "due_date").lstrip("-"), (sort or "").startswith("-")
    sorts = {"title": EmployeeGoal.title, "status": EmployeeGoal.status, "updated": EmployeeGoal.updated_at,
             "due_date": EmployeeGoal.due_date,
             "employee": select(User.full_name).where(User.id == EmployeeGoal.user_id).scalar_subquery()}
    col = sorts.get(key, EmployeeGoal.due_date)
    p = PageParams(page, page_size, cap=GOAL_LIST_CAP)
    items, total = fetch(db, q.order_by((col.desc() if desc else col.asc()).nulls_last(), EmployeeGoal.id), p)
    lk = lookups(db)
    out = [goal_out(g, lk) for g in items]
    return envelope(out, total, p) if p.paged else out


def create_goal(db: Session, cu: CurrentUser, body: GoalIn) -> dict:
    if not body.user_id and not body.department_id:
        raise HTTPException(422, "Choose an employee or a department")
    if body.due_date < body.start_date:
        raise HTTPException(422, "Due date must be after the start date")
    if body.user_id:
        ensure_can_manage_user(db, cu, body.user_id, "goals.manage")
    g = EmployeeGoal(**body.model_dump(), assigned_by=cu.id)
    db.add(g)
    db.flush()
    if g.user_id:
        notify(db, g.user_id, "task", f"New goal: {g.title}", f"Due {g.due_date}", link="/my/goals", dedupe_key=f"goal:{g.id}")
    audit(db, cu.id, "goal.create", "goal", g.id, new=body.model_dump(mode="json"))
    db.commit()
    return goal_out(g, lookups(db))


def edit_goal(db: Session, cu: CurrentUser, gid: int, body: GoalIn) -> dict:
    g = get_or_404(db, EmployeeGoal, gid, "Goal")
    if g.user_id:
        ensure_can_manage_user(db, cu, g.user_id, "goals.manage")
    if g.status == "verified":
        raise HTTPException(409, "Verified goals are locked")
    old = {k: getattr(g, k) for k in body.model_dump()}
    for k, v in body.model_dump().items():
        setattr(g, k, v)
    audit(db, cu.id, "goal.update", "goal", g.id, old, body.model_dump(mode="json"))
    db.commit()
    return goal_out(g, lookups(db))


def goal_progress(db: Session, cu: CurrentUser, gid: int, body: GoalProgressIn) -> dict:
    g = get_or_404(db, EmployeeGoal, gid, "Goal")
    is_owner = g.user_id == cu.id
    if not is_owner and not (cu.has("goals.manage") and g.user_id and can_manage_user(db, cu, g.user_id, "goals.manage")):
        raise HTTPException(403, "You cannot update this goal")
    if g.status in ("verified", "cancelled"):
        raise HTTPException(409, "Goal is closed")
    if body.evidence_url and not body.evidence_url.startswith(("http://", "https://")):
        raise HTTPException(422, "Evidence must be an http(s) link")
    if body.value is not None:
        g.current_value = body.value
    if body.submit and is_owner:
        g.status = "submitted"
    db.add(GoalUpdate(goal_id=g.id, author_id=cu.id, value=body.value, comment=body.comment,
                      evidence_url=body.evidence_url, at=clock.now()))
    db.commit()
    return goal_out(g, lookups(db))


def goal_detail(db: Session, cu: CurrentUser, gid: int) -> dict:
    g = get_or_404(db, EmployeeGoal, gid, "Goal")
    if g.user_id:
        ensure_can_view_user(db, cu, g.user_id)
    lk = lookups(db)
    out = goal_out(g, lk)
    out["updates"] = [{**row(u), "author": lk["users"].get(u.author_id)} for u in db.scalars(
        select(GoalUpdate).where(GoalUpdate.goal_id == g.id).order_by(GoalUpdate.at.desc()))]
    return out


def verify_goal(db: Session, cu: CurrentUser, gid: int, body: GoalVerifyIn) -> dict:
    g = get_or_404(db, EmployeeGoal, gid, "Goal")
    if g.user_id:
        ensure_can_manage_user(db, cu, g.user_id, "goals.manage")
        if g.user_id == cu.id:
            raise HTTPException(403, "You cannot verify your own goal")
    if body.status not in ("verified", "missed", "cancelled"):
        raise HTTPException(422, "Invalid status")
    old = {"status": g.status, "verified_achievement": g.verified_achievement}
    g.status = body.status
    g.verified_achievement = body.achievement_pct if body.status != "cancelled" else None
    g.verified_by, g.verified_at = cu.id, clock.now()
    db.add(GoalUpdate(goal_id=g.id, author_id=cu.id, comment=f"[{body.status}] {body.comment or ''}", at=clock.now()))
    if g.user_id:
        notify(db, g.user_id, "task", f"Goal {body.status}: {g.title}", body.comment, link="/my/goals",
               dedupe_key=f"goalv:{g.id}:{int(clock.now().timestamp())}")
    audit(db, cu.id, "goal.verify", "goal", g.id, old, {"status": g.status, "verified_achievement": g.verified_achievement})
    db.commit()
    return goal_out(g, lookups(db))

"""One employee's performance for an admin or manager (design 2026-12-07 dashboards): the same builders as the
employee dashboard, but over every evaluated result (released or not), plus modules, recent activity, published
feedback and — only for viewers with integrity rights — the flagged events they may see (no evidence)."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.permissions import CurrentUser, ensure_can_manage_user
from ...models import (LearningProgress, MonthlyPerformanceReview, PerformanceReviewCycle, User, WorkModule)
from ...utils import iso
from . import activity, personal

ACTIVITY_LIMIT = 20


def _modules(db: Session, user_id: int) -> list[dict]:
    from ..learning_modules.learning import assigned_module_ids
    mids = assigned_module_ids(db, user_id)
    if not mids:
        return []
    names = dict(db.execute(select(WorkModule.id, WorkModule.name).where(WorkModule.id.in_(mids))).all())
    prog = {p.module_id: p for p in db.scalars(select(LearningProgress).where(
        LearningProgress.user_id == user_id, LearningProgress.module_id.in_(mids)))}
    out = []
    for mid in mids:
        if mid not in names:
            continue
        p = prog.get(mid)
        status = p.status if p else "not_started"
        out.append({"module_id": mid, "name": names[mid], "status": status,
                    "percent": 100 if status == "completed" else (p.percent if p and p.percent is not None else 0),
                    "passed": bool(p and p.passed_at)})
    return sorted(out, key=lambda m: m["name"])


def _feedback(db: Session, user_id: int) -> list[dict]:
    rows = db.execute(select(MonthlyPerformanceReview, PerformanceReviewCycle)
                      .join(PerformanceReviewCycle, PerformanceReviewCycle.id == MonthlyPerformanceReview.cycle_id)
                      .where(MonthlyPerformanceReview.user_id == user_id,
                             MonthlyPerformanceReview.published_at.is_not(None))
                      .order_by(MonthlyPerformanceReview.published_at.desc()).limit(12)).all()
    by = {r.reviewer_id for r, _ in rows if r.reviewer_id}
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(by or [-1]))).all())
    out = []
    for r, cy in rows:
        rating = r.final_rating if r.final_rating is not None else r.calculated_rating
        text = r.summary_text if r.summary_status == "approved" and r.summary_text else (
            f"Monthly review for {cy.period_month}" + (f": rating {rating}" if rating is not None else ""))
        out.append({"at": iso(r.published_at), "by": names.get(r.reviewer_id), "text": text,
                    "source": "monthly_review", "review_id": r.id})
    return out


def _flags(db: Session, cu: CurrentUser, user_id: int) -> list[dict] | None:
    """Flagged events of this person that the viewer may see; None when the viewer has no integrity rights."""
    if not cu.has("integrity.view"):
        return None
    from ..integrity.service import list_incidents
    page = list_incidents(db, cu, 1, 100, None, None, None, None, None, user_id, None, None, None, None)
    return [{k: v for k, v in row.items() if k != "evidence"} for row in page["items"]]


def employee_performance(db: Session, cu: CurrentUser, user_id: int) -> dict:
    if cu.has("reports.view"):
        perm = "reports.view"
    elif cu.has("employees.view"):
        perm = "employees.view"
    else:
        raise HTTPException(403, "This employee is outside your authorised scope")
    ensure_can_manage_user(db, cu, user_id, perm)
    u = db.get(User, user_id)
    if not u or u.organization_id != cu.user.organization_id:
        raise HTTPException(404, "Employee not found")
    c = activity.Ctx(db, cu, False, {user_id}, None, None, None, None, ACTIVITY_LIMIT, False)
    feed = activity._run(c, activity._kinds(None, None, None), 1, ACTIVITY_LIMIT)["items"]
    return {"user": {"id": u.id, "name": u.full_name, "email": u.email},
            "summary": personal.summary(db, user_id, for_employee=False),
            "marks": personal.marks(db, user_id, for_employee=False),
            "skills": personal.skills(db, user_id, for_employee=False),
            "monthly": personal.monthly(db, user_id, 6, for_employee=False),
            "modules": _modules(db, user_id), "activity": feed,
            "flags": _flags(db, cu, user_id), "feedback": _feedback(db, user_id)}

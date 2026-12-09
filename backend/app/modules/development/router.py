"""Development plans. Services commit."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from . import service
from .schemas import ActivityIn, ActivityProgressIn, PlanEdit, PlanIn

router = APIRouter(tags=["development"])


@router.get("/development/plans")
def list_plans(user_id: int | None = None, status: str | None = None, source: str | None = None, q: str | None = None,
               sort: str | None = None, page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1, le=200),
               cu: CurrentUser = Depends(require("development.manage")), db: Session = Depends(get_db)):
    """Without `page`: the plan list (capped at 500). With `page`: {items, total, page, page_size, status_counts}.
    `status` is comma-separated (recommended, active, completed, cancelled); `q` searches plan title and employee
    name; `sort` is updated | title | status | target_date | employee, prefixed with - for descending."""
    return service.list_plans(db, cu, user_id, status, source, q, sort, page, page_size)


@router.post("/development/plans/{pid}/approve")
def approve_plan(pid: int, cu: CurrentUser = Depends(require("development.manage")), db: Session = Depends(get_db)):
    """Approve a recommended (system-drafted) plan: it becomes active and visible to the employee."""
    return service.approve_plan(db, cu, pid)


@router.get("/my/development")
def my_plans(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.my_plans(db, cu)


@router.get("/development/suggestions/{user_id}")
def suggestions(user_id: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Rule-based recommendations from current skill gaps (largest, most heavily weighted gaps first)."""
    return service.suggestions(db, cu, user_id)


@router.post("/development/plans", status_code=201)
def create_plan(body: PlanIn, cu: CurrentUser = Depends(require("development.manage")), db: Session = Depends(get_db)):
    return service.create_plan(db, cu, body)


@router.put("/development/plans/{pid}")
def edit_plan(pid: int, body: PlanEdit, cu: CurrentUser = Depends(require("development.manage")), db: Session = Depends(get_db)):
    return service.edit_plan(db, cu, pid, body)


@router.post("/development/plans/{pid}/activities", status_code=201)
def add_activity(pid: int, body: ActivityIn, cu: CurrentUser = Depends(require("development.manage")), db: Session = Depends(get_db)):
    return service.add_activity(db, cu, pid, body)


@router.post("/development/activities/{aid}/progress")
def activity_progress(aid: int, body: ActivityProgressIn, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Completing an activity is tracked as development evidence only. It never raises the official
    proficiency level: that requires an assessment or verified work and an authorised rater."""
    return service.activity_progress(db, cu, aid, body)

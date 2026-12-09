"""Goals. Services commit."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from . import service
from .schemas import GoalIn, GoalProgressIn, GoalVerifyIn

router = APIRouter(tags=["work"])


@router.get("/goals")
def list_goals(user_id: int | None = None, department_id: int | None = None, mine: bool = False, status: str | None = None,
               q: str | None = None, sort: str | None = None,
               page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1, le=200),
               cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Without `page`: the full list (capped at 1000). With `page`: {items, total, page, page_size}.
    `status` may be comma-separated; `q` searches title and employee name; `sort` is due_date | title | status |
    employee | updated, prefixed with - for descending."""
    return service.list_goals(db, cu, user_id, department_id, mine, status, page, page_size, q, sort)


@router.post("/goals", status_code=201)
def create_goal(body: GoalIn, cu: CurrentUser = Depends(require("goals.manage")), db: Session = Depends(get_db)):
    return service.create_goal(db, cu, body)


@router.put("/goals/{gid}")
def edit_goal(gid: int, body: GoalIn, cu: CurrentUser = Depends(require("goals.manage")), db: Session = Depends(get_db)):
    return service.edit_goal(db, cu, gid, body)


@router.post("/goals/{gid}/updates")
def goal_progress(gid: int, body: GoalProgressIn, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.goal_progress(db, cu, gid, body)


@router.get("/goals/{gid}")
def goal_detail(gid: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.goal_detail(db, cu, gid)


@router.post("/goals/{gid}/verify")
def verify_goal(gid: int, body: GoalVerifyIn, cu: CurrentUser = Depends(require("goals.manage")), db: Session = Depends(get_db)):
    return service.verify_goal(db, cu, gid, body)

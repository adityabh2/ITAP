"""Projects and work items. Services commit."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from . import service
from .schemas import EvidenceIn, ProgressIn, ProjectIn, ReviewIn, SubmitIn, WorkEdit, WorkIn

router = APIRouter(tags=["work"])


@router.get("/projects")
def list_projects(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.list_projects(db)


@router.post("/projects", status_code=201)
def create_project(body: ProjectIn, cu: CurrentUser = Depends(require("work.manage")), db: Session = Depends(get_db)):
    return service.create_project(db, cu, body)


@router.put("/projects/{pid}")
def update_project(pid: int, body: ProjectIn, cu: CurrentUser = Depends(require("work.manage")), db: Session = Depends(get_db)):
    return service.update_project(db, cu, pid, body)


@router.get("/work-items")
def list_work(assignee_id: int | None = None, status: str | None = None, project_id: int | None = None,
              department_id: int | None = None, month: str | None = None, mine: bool = False,
              q: str | None = None, sort: str | None = None,
              page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1, le=200),
              cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Without `page`: the full list (capped at 1000). With `page`: {items, total, page, page_size}.
    `q` searches title and assignee name; `sort` is due_date | title | status | priority | assignee | updated,
    prefixed with - for descending (default due date ascending)."""
    return service.list_work(db, cu, assignee_id, status, project_id, department_id, month, mine, page, page_size,
                             q, sort)


@router.post("/work-items", status_code=201)
def create_work(body: WorkIn, cu: CurrentUser = Depends(require("work.manage")), db: Session = Depends(get_db)):
    return service.create_work(db, cu, body)


@router.get("/work-items/{wid}")
def get_work(wid: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.get_work(db, cu, wid)


@router.put("/work-items/{wid}")
def edit_work(wid: int, body: WorkEdit, cu: CurrentUser = Depends(require("work.manage")), db: Session = Depends(get_db)):
    return service.edit_work(db, cu, wid, body)


@router.post("/work-items/{wid}/progress")
def update_progress(wid: int, body: ProgressIn, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.update_progress(db, cu, wid, body)


@router.post("/work-items/{wid}/evidence", status_code=201)
def add_evidence(wid: int, body: EvidenceIn, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.add_evidence(db, cu, wid, body)


@router.post("/work-items/{wid}/submit")
def submit_work(wid: int, body: SubmitIn, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.submit_work(db, cu, wid, body)


@router.post("/work-items/{wid}/review")
def review_work(wid: int, body: ReviewIn, cu: CurrentUser = Depends(require("work.verify")), db: Session = Depends(get_db)):
    return service.review_work(db, cu, wid, body)


@router.get("/work-summary")
def work_summary(user_id: int | None = None, month: str | None = None, cu: CurrentUser = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    return service.work_summary(db, cu, user_id, month)

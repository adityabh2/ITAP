"""Unique (zero-overlap) paper allocation for an assessment session. Endpoint functions commit."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_db, require
from . import service
from .schemas import ReplaceIn

router = APIRouter(tags=["assessments"])


@router.get("/instances/{iid}/allocation")
def allocation_report(iid: int, q: str | None = None, page: int | None = Query(None, ge=1),
                      page_size: int | None = Query(None, ge=1, le=200),
                      cu: CurrentUser = Depends(require("assessments.manage", "assessments.results")),
                      db: Session = Depends(get_db)):
    """Capacity, zero-overlap verification, papers and replacements. With `page`, `papers` is one page (filtered by
    employee name `q`) and `papers_page` carries {total, page, page_size, total_pages}."""
    return service.allocation_report(db, cu, iid, page, page_size, q)


@router.post("/instances/{iid}/allocation")
def allocation_allocate(iid: int, cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    return service.allocate_endpoint(db, cu, iid)


@router.post("/instances/{iid}/allocation/replace")
def allocation_replace(iid: int, body: ReplaceIn, cu: CurrentUser = Depends(require("assessments.manage")),
                       db: Session = Depends(get_db)):
    return service.replace_endpoint(db, cu, iid, body.question_id, body.reason)


@router.delete("/instances/{iid}/allocation")
def allocation_release(iid: int, cu: CurrentUser = Depends(require("assessments.manage")), db: Session = Depends(get_db)):
    return service.release_endpoint(db, cu, iid)


@router.get("/instances/{iid}/allocation/papers/{user_id}")
def allocation_paper(iid: int, user_id: int, attempt_no: int = 1,
                     cu: CurrentUser = Depends(require("assessments.manage", "assessments.results")),
                     db: Session = Depends(get_db)):
    """Question stems and metadata only: never options, answer keys or correctness."""
    return service.paper_endpoint(db, cu, iid, user_id, attempt_no)

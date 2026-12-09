"""Results, disputes and the examination review queue. Services commit."""
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ...schemas.common import IdResponse, Page
from ...utils import client_ip
from . import service
from .schemas import AssignReviewerIn, BulkAssignIn, AttemptReviewOut, DecisionIn, DisputeIn, FlagIn, MyResultOut, ResultDetailOut

router = APIRouter(tags=["review"])


@router.get("/my/results", response_model=Page[MyResultOut] | list[MyResultOut])
def my_results(q: str | None = None, kind: str | None = None, start: datetime | None = None, end: datetime | None = None,
               sort: str | None = None, page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1, le=200),
               cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """The caller's submitted attempts (newest first). Without `page`: up to 500. With `page`: the page envelope.
    `sort`: -submitted_at (default) | submitted_at | assessment | -assessment."""
    return service.my_results(db, cu, q, kind, start, end, sort, page, page_size)


@router.get("/results")
def admin_results(q: str | None = None, department_id: int | None = None, designation_id: int | None = None,
                  user_id: int | None = None, assessment_id: int | None = None, instance_id: int | None = None,
                  status: str | None = None, passed: bool | None = None, start: datetime | None = None,
                  end: datetime | None = None, sort: str | None = None, page: int | None = Query(None, ge=1),
                  page_size: int | None = Query(None, ge=1, le=200),
                  cu: CurrentUser = Depends(require("assessments.results", "exams.review")), db: Session = Depends(get_db)):
    """Examination attempts and results (scoped to the caller). `sort`: -submitted_at (default) | employee |
    assessment | percentage | status, `-` prefix for descending. Without `page`: up to 1000 rows."""
    return service.admin_results(db, cu, q, department_id, designation_id, user_id, assessment_id, instance_id, status,
                                 passed, start, end, sort, page, page_size)


@router.get("/my/results/{attempt_id}", response_model=ResultDetailOut)
def my_result(attempt_id: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.my_result(db, cu, attempt_id)


@router.post("/my/results/{attempt_id}/disputes", status_code=201, response_model=IdResponse)
def dispute_question(attempt_id: int, body: DisputeIn, cu: CurrentUser = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    return service.dispute_question(db, cu, attempt_id, body.attempt_question_id, body.reason)


@router.post("/my/results/{attempt_id}/flags", status_code=201)
def flag_question(attempt_id: int, body: FlagIn, cu: CurrentUser = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    """Flag a question of one's own submitted attempt (wrong answer, unclear, outdated, typo, other). One flag per
    question per attempt; it is added to the review queue and to the question-quality view."""
    return service.flag_question(db, cu, attempt_id, body.attempt_question_id, body.category, body.reason)


@router.get("/review-queue")
def queue(status: str = "open", item_type: str | None = None, q: str | None = None, priority: str | None = None,
          assessment_id: int | None = None, sort: str | None = None, page: int | None = Query(None, ge=1),
          page_size: int | None = Query(None, ge=1, le=200),
          cu: CurrentUser = Depends(require("exams.review")), db: Session = Depends(get_db)):
    """Without `page`: up to 500 items. With `page`: {items, total, page, page_size, total_pages}. `status`,
    `item_type` and `priority` accept comma lists; `sort`: priority (default) | created | -created."""
    return service.review_queue(db, cu, status, item_type, page, page_size, q, priority, sort, assessment_id)


@router.get("/attempts/{attempt_id}/review", response_model=AttemptReviewOut)
def attempt_review(attempt_id: int, request: Request, cu: CurrentUser = Depends(require("exams.review", "assessments.results")),
                   db: Session = Depends(get_db)):
    return service.attempt_review(db, cu, attempt_id, client_ip(request))


@router.post("/review-queue/{item_id}/decision")
def decide(item_id: int, body: DecisionIn, cu: CurrentUser = Depends(require("exams.review")), db: Session = Depends(get_db)):
    """Scores are only ever changed here, with the original preserved; employee answers are never edited."""
    return service.decide(db, cu, item_id, body.decision, body.note, body.adjusted_score)


@router.get("/review-queue/workload")
def reviewer_workload(overdue_days: int = Query(service.OVERDUE_DAYS, ge=1, le=365),
                      cu: CurrentUser = Depends(require("exams.review")), db: Session = Depends(get_db)):
    """[{reviewer_id, reviewer, unassigned, pending, completed, overdue}]. Organization-wide reviewers only."""
    return service.reviewer_workload(db, cu, overdue_days)


@router.get("/review-queue/{item_id}/history")
def case_history(item_id: int, cu: CurrentUser = Depends(require("exams.review")), db: Session = Depends(get_db)):
    """Assignment / reassignment / unassignment and decision history of one case (audit log)."""
    return service.case_history(db, cu, item_id)


@router.post("/review-queue/assign")
def assign_bulk(body: BulkAssignIn, cu: CurrentUser = Depends(require("exams.review")), db: Session = Depends(get_db)):
    """Assign or reassign several cases (and so their proctoring incidents and evidence) to one reviewer, or
    unassign with user_id null. Organization-wide reviewers only; audited per item."""
    return service.assign_bulk(db, cu, body.item_ids, body.user_id)


@router.post("/review-queue/{item_id}/assign")
def assign_reviewer(item_id: int, body: AssignReviewerIn, cu: CurrentUser = Depends(require("exams.review")),
                    db: Session = Depends(get_db)):
    return service.assign_reviewer(db, cu, item_id, body.user_id)

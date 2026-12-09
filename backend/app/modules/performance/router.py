"""Monthly performance reviews: weights, criteria, cycles, reviews, disputes. Services commit."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ...schemas.common import OkResponse, Page
from . import service
from .schemas import (ApproveIn, CommentIn, CriteriaIn, CycleIn, DisputeIn, ManagerReviewIn, MyReviewOut, ResolveIn,
                      ReviewDetailOut, ReviewSummaryOut, SelfReviewIn, SummaryIn, WeightsIn)

router = APIRouter(tags=["performance"])


@router.get("/performance/weights")
def list_weights(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.list_weights(db)


@router.put("/performance/weights")
def set_weights(body: WeightsIn, cu: CurrentUser = Depends(require("performance.cycles")), db: Session = Depends(get_db)):
    return service.set_weights(db, cu, body)


@router.get("/performance/weights/recommended")
def recommended_weights(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """{weights, organization_default, matches_recommended}: the recommended defaults (assessments 35, skills 25,
    work 25, goals 15, learning 0) next to what the organization currently stores."""
    return service.recommended_weights(db)


@router.post("/performance/weights/reset-defaults")
def reset_default_weights(cu: CurrentUser = Depends(require("performance.cycles")), db: Session = Depends(get_db)):
    """Explicitly replace the organization default with the recommended weights. Overrides are untouched."""
    return service.reset_default_weights(db, cu)


@router.delete("/performance/weights/{wid}", response_model=OkResponse)
def delete_weights(wid: int, cu: CurrentUser = Depends(require("performance.cycles")), db: Session = Depends(get_db)):
    return service.delete_weights(db, cu, wid)


@router.get("/performance/criteria")
def criteria(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.list_criteria(db)


@router.put("/performance/criteria", response_model=OkResponse)
def set_criteria(body: list[CriteriaIn], cu: CurrentUser = Depends(require("performance.cycles")), db: Session = Depends(get_db)):
    return service.set_criteria(db, cu, body)


@router.get("/performance/cycles")
def list_cycles(cu: CurrentUser = Depends(require("performance.cycles", "performance.review", "performance.approve")),
                db: Session = Depends(get_db)):
    return service.list_cycles(db, cu)


@router.post("/performance/cycles", status_code=201)
def create_cycle(body: CycleIn, cu: CurrentUser = Depends(require("performance.cycles")), db: Session = Depends(get_db)):
    return service.create_cycle(db, cu, body)


@router.post("/performance/cycles/{cid}/generate")
def regenerate(cid: int, cu: CurrentUser = Depends(require("performance.cycles")), db: Session = Depends(get_db)):
    return service.regenerate(db, cu, cid)


@router.post("/performance/cycles/{cid}/close")
def close_cycle(cid: int, cu: CurrentUser = Depends(require("performance.cycles")), db: Session = Depends(get_db)):
    return service.close_cycle(db, cu, cid)


@router.get("/performance/cycles/{cid}/reviews", response_model=Page[ReviewSummaryOut] | list[ReviewSummaryOut])
def cycle_reviews(cid: int, q: str | None = None, department_id: int | None = None, designation_id: int | None = None,
                  status: str | None = None, sort: str | None = None, page: int | None = Query(None, ge=1),
                  page_size: int | None = Query(None, ge=1, le=200),
                  cu: CurrentUser = Depends(require("performance.review", "performance.approve", "performance.cycles")),
                  db: Session = Depends(get_db)):
    """Without `page`: every visible review (capped at 2000), sorted by employee. With `page`: the page envelope.
    `sort`: employee | status | score | rating | department, `-` prefix for descending."""
    return service.cycle_reviews(db, cu, cid, q, department_id, designation_id, status, sort, page, page_size)


@router.get("/performance/reviews/{rid}", response_model=ReviewDetailOut)
def get_review(rid: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.get_review(db, cu, rid)


@router.post("/performance/reviews/{rid}/refresh")
def refresh(rid: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.refresh(db, cu, rid)


@router.put("/performance/reviews/{rid}/self")
def self_review(rid: int, body: SelfReviewIn, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.self_review(db, cu, rid, body)


@router.put("/performance/reviews/{rid}/manager")
def manager_review(rid: int, body: ManagerReviewIn, cu: CurrentUser = Depends(require("performance.review", "performance.approve")),
                   db: Session = Depends(get_db)):
    return service.manager_review(db, cu, rid, body)


@router.post("/performance/reviews/{rid}/summary/draft")
def draft_summary(rid: int, cu: CurrentUser = Depends(require("performance.review", "performance.approve")),
                  db: Session = Depends(get_db)):
    """Draft the monthly summary (Claude when ANTHROPIC_API_KEY is set, else a deterministic template). The draft
    is never shown to the employee; a manager edits and approves it."""
    return service.draft_summary(db, cu, rid)


@router.put("/performance/reviews/{rid}/summary")
def save_summary(rid: int, body: SummaryIn, cu: CurrentUser = Depends(require("performance.review", "performance.approve")),
                 db: Session = Depends(get_db)):
    return service.save_summary(db, cu, rid, body)


@router.post("/performance/reviews/{rid}/approve")
def approve(rid: int, body: ApproveIn, cu: CurrentUser = Depends(require("performance.approve")), db: Session = Depends(get_db)):
    return service.approve(db, cu, rid, body)


@router.post("/performance/reviews/{rid}/publish")
def publish(rid: int, cu: CurrentUser = Depends(require("performance.approve")), db: Session = Depends(get_db)):
    return service.publish(db, cu, rid)


@router.post("/performance/reviews/{rid}/acknowledge")
def acknowledge(rid: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.acknowledge(db, cu, rid)


@router.post("/performance/reviews/{rid}/comments", status_code=201)
def comment(rid: int, body: CommentIn, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.comment(db, cu, rid, body.body)


@router.post("/performance/reviews/{rid}/disputes", status_code=201)
def raise_dispute(rid: int, body: DisputeIn, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.raise_dispute(db, cu, rid, body.reason)


@router.post("/performance/disputes/{did}/resolve")
def resolve_dispute(did: int, body: ResolveIn, cu: CurrentUser = Depends(require("performance.approve")),
                    db: Session = Depends(get_db)):
    """The original published rating is preserved; an upheld dispute records the revised rating separately
    in the dispute and in the rating history."""
    return service.resolve_dispute(db, cu, did, body)


@router.get("/my/performance", response_model=list[MyReviewOut])
def my_performance(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.my_performance(db, cu)

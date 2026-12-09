"""Review stages shown in the flagged-activity centre, derived from what is stored (design 2026-12-07):

New          pending, and neither the event nor its attempt's review case is assigned
Under review pending and assigned (event or case), or escalated
Reviewed     classified (false_positive / technical_issue / confirmed), not closed
Resolved     closed after review (closed_at)

A recorded event is never called cheating: only the reviewer decision "confirmed" reads "Confirmed violation"."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import ProctoringEvent, ReviewQueueItem
from .engine import CLASSIFIED

STAGES = ("new", "under_review", "reviewed", "resolved")
OUTCOME = {"false_positive": "No issue", "technical_issue": "Technical problem", "confirmed": "Confirmed violation"}


def stage_of(ev: ProctoringEvent, queue_assigned: bool) -> str:
    status = ev.review_status or "pending"
    if ev.closed_at is not None and status in CLASSIFIED:
        return "resolved"
    if status in CLASSIFIED:
        return "reviewed"
    if status == "escalated" or ev.assigned_to is not None or queue_assigned:
        return "under_review"
    return "new"


def outcome_of(ev: ProctoringEvent) -> str | None:
    return OUTCOME.get(ev.review_status or "")


def queue_assigned_attempts(db: Session, attempt_ids) -> set[int]:
    """Attempts whose review case (any queue item) is assigned to someone."""
    ids = {a for a in attempt_ids if a}
    if not ids:
        return set()
    return set(db.scalars(select(ReviewQueueItem.attempt_id).where(ReviewQueueItem.attempt_id.in_(ids),
                                                                  ReviewQueueItem.assigned_to.is_not(None))))

from pydantic import BaseModel, Field

from ...schemas.common import ApiModel


class DisputeIn(BaseModel):
    attempt_question_id: int
    reason: str = Field(min_length=5, max_length=2000)


class FlagIn(BaseModel):
    attempt_question_id: int
    category: str = "other"  # wrong_answer | unclear | outdated | typo | other
    reason: str = Field(min_length=5, max_length=2000)


class DecisionIn(BaseModel):
    decision: str  # false_positive | technical_issue | confirmed | approved | adjusted | escalated | note
    note: str = Field(min_length=3)
    adjusted_score: float | None = None


class AssignReviewerIn(BaseModel):
    user_id: int | None


class BulkAssignIn(BaseModel):
    item_ids: list[int] = Field(min_length=1, max_length=500)
    user_id: int | None


# ---------------------------------------------------------------- responses

class MyResultOut(ApiModel):
    attempt_id: int
    assessment: str
    kind: str
    mode: str
    attempt_number: int
    submitted_at: str | None
    submit_reason: str | None
    status: str
    display_status: str
    percentage: float | None
    score: float | None
    max_score: float | None
    passed: bool | None


class ResultDetailOut(ApiModel):
    """Score fields and `questions` are present only when the result is visible to the caller."""
    attempt_id: int
    assessment: str
    mode: str
    status: str
    started_at: str | None
    deadline_at: str | None
    submitted_at: str | None
    submit_reason: str | None
    result_visible: bool
    display_status: str


class AttemptReviewOut(ResultDetailOut):
    employee: str
    employee_id: int
    timeline: list[dict]
    review_items: list[dict]
    answer_history: list[dict]

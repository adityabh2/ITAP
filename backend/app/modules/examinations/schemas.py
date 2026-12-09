from pydantic import BaseModel, Field

from ...schemas.common import ApiModel


class AnswerIn(BaseModel):
    attempt_question_id: int
    selected_option_ids: list[int] = Field(default_factory=list, max_length=10)
    # Browser's monotonic save counter for this attempt. A save not newer than the last accepted one for the same
    # question is ignored (200 with stale=true). Optional for older clients (treated as newest).
    seq: int | None = Field(None, ge=0, le=2_000_000_000)


class NavIn(BaseModel):
    position: int
    marked_for_review: bool | None = None


# ---------------------------------------------------------------- responses

class MyAttemptOut(ApiModel):
    id: int
    attempt_number: int
    status: str
    submit_reason: str | None
    submitted_at: str | None
    deadline_at: str | None
    percentage: float | None
    passed: bool | None
    result_visible: bool


class MyAssessmentOut(ApiModel):
    assignment_id: int
    instance_id: int
    assessment_id: int
    name: str
    description: str | None
    kind: str
    mode: str
    opens_at: str | None
    closes_at: str | None
    duration_minutes: int
    pass_percentage: float
    navigation: str
    attempts_allowed: int
    attempts_used: int
    phase: str
    attempts: list[MyAttemptOut]


class MyAssessmentsOut(ApiModel):
    server_now: str
    items: list[MyAssessmentOut]


class SaveAnswerOut(ApiModel):
    saved: bool
    stale: bool = False
    attempt_question_id: int
    selected: list[int]
    saved_at: str | None
    server_now: str
    remaining_ms: int

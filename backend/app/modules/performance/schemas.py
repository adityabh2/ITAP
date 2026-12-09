from datetime import date

from pydantic import BaseModel, Field

from ...schemas.common import ApiModel


class WeightsIn(BaseModel):
    department_id: int | None = None
    designation_id: int | None = None
    weights: dict[str, float]


class CriteriaIn(BaseModel):
    level: int = Field(ge=1, le=5)
    label: str
    description: str


class CycleIn(BaseModel):
    name: str
    period_month: str
    scope: str = "organization"
    department_id: int | None = None
    user_ids: list[int] = []
    start_date: date
    end_date: date
    self_review_enabled: bool = True
    self_review_deadline: date | None = None
    manager_review_deadline: date | None = None
    publication_date: date | None = None


class SelfReviewIn(BaseModel):
    skill_ratings: dict[str, int] = {}
    achievements: str | None = None
    improvement_areas: str | None = None
    comments: str | None = None
    submit: bool = False


class ManagerReviewIn(BaseModel):
    component_scores: dict[str, float | None] = {}
    component_notes: dict[str, str] = {}
    skill_ratings: dict[str, int] = {}
    proposed_rating: int | None = Field(None, ge=1, le=5)
    rating_justification: str | None = None
    feedback: str | None = None
    development_recommendations: str | None = None
    submit: bool = False


class ApproveIn(BaseModel):
    final_rating: int = Field(ge=1, le=5)
    justification: str | None = None


class SummaryIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    approve: bool = False


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class DisputeIn(BaseModel):
    reason: str = Field(min_length=10, max_length=4000)


class ResolveIn(BaseModel):
    status: str  # upheld | rejected
    resolution_note: str = Field(min_length=5)
    revised_rating: int | None = Field(None, ge=1, le=5)


# ---------------------------------------------------------------- responses

class ReviewSummaryOut(ApiModel):
    id: int
    cycle_id: int
    user_id: int
    reviewer_id: int | None
    department_id: int | None
    designation_id: int | None
    status: str
    calculated_score: float | None
    calculated_rating: int | None
    final_rating: int | None
    final_score: float | None
    employee: str | None
    reviewer: str | None
    final_rating_label: str | None
    calculated_rating_label: str | None


class ReviewDetailOut(ReviewSummaryOut):
    cycle: dict
    components: dict | None
    component_labels: dict[str, str]
    self_review: dict | None
    manager_review: dict | None
    breakdown: list[dict]
    skills: list[dict]
    comments: list[dict]
    history: list[dict]
    disputes: list[dict]
    can_review: bool
    can_approve: bool
    is_self: bool
    criteria: list[dict]


class MyReviewOut(ApiModel):
    review_id: int
    period_month: str
    cycle: str
    status: str
    final_rating: int | None
    final_rating_label: str | None
    final_score: float | None
    revised_rating: int | None
    self_review_deadline: str | None
    acknowledged_at: str | None

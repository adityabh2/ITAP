from datetime import date

from pydantic import BaseModel, Field


class PlanIn(BaseModel):
    user_id: int
    title: str = Field(min_length=1)
    review_id: int | None = None


class PlanEdit(BaseModel):
    title: str | None = None
    status: str | None = None
    target_date: date | None = None


class ActivityIn(BaseModel):
    skill_id: int | None = None
    activity_type: str
    title: str = Field(min_length=1)
    description: str | None = None
    current_level: int | None = Field(None, ge=1, le=5)
    target_level: int | None = Field(None, ge=1, le=5)
    mentor_id: int | None = None
    due_date: date | None = None
    reassessment_date: date | None = None
    linked_assessment_id: int | None = None
    module_id: int | None = None
    milestones: list[str] = []


class ActivityProgressIn(BaseModel):
    progress: int | None = Field(None, ge=0, le=100)
    status: str | None = None
    outcome_note: str | None = None
    milestone_id: int | None = None
    milestone_done: bool | None = None

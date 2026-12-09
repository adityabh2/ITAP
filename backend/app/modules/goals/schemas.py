from datetime import date

from pydantic import BaseModel, Field


class GoalIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    goal_type: str = "monthly"
    user_id: int | None = None
    department_id: int | None = None
    skill_id: int | None = None
    measurement: str | None = None
    target_value: float = Field(100, gt=0)
    unit: str | None = None
    start_date: date
    due_date: date


class GoalProgressIn(BaseModel):
    value: float | None = Field(None, ge=0)
    comment: str | None = None
    evidence_url: str | None = None
    submit: bool = False


class GoalVerifyIn(BaseModel):
    achievement_pct: float = Field(ge=0, le=150)
    comment: str | None = None
    status: str = "verified"  # verified | missed | cancelled

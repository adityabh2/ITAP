from pydantic import BaseModel, Field, field_validator, model_validator

from ..assessments.audience import AudienceIn


class RuleIn(AudienceIn):
    """A standing instruction. People are chosen the same way as for any examination."""
    name: str = Field(min_length=1, max_length=150)
    trigger: str = Field(pattern="^(joining|weekly|monthly)$")
    template: str = Field("custom", max_length=64)
    skill_ids: list[int] = Field(default_factory=list, max_length=20)  # empty: each person's own required and approved skills
    questions: int | None = Field(None, ge=1, le=100)
    duration_minutes: int | None = Field(None, ge=5, le=480)
    mode: str = Field("proctored", pattern="^(normal|proctored)$")
    result_policy: str | None = Field(None, pattern="^(immediate|after_close|manual)$")
    unique_papers: bool = False
    allow_repeats: bool = False
    weekday: int = Field(0, ge=0, le=6)            # weekly: Monday is 0
    month_day: int = Field(1, ge=1, le=31)         # monthly: a month without this day uses its last one
    open_after_days: int = Field(2, ge=0, le=60)   # joining: days between preparing and opening
    prepare_days: int = Field(3, ge=0, le=14)      # weekly and monthly: how long before opening it is prepared
    time: str = Field("10:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    window_hours: int = Field(48, ge=1, le=24 * 14)
    reminders_minutes: list[int] = Field(default_factory=lambda: [1440, 60], max_length=5)
    needs_approval: bool = True

    @field_validator("reminders_minutes")
    @classmethod
    def _minutes(cls, v):
        if any(not 1 <= m <= 7 * 24 * 60 for m in v):
            raise ValueError("Reminders must be between 1 minute and 7 days before the exam")
        return sorted(set(v), reverse=True)

    @model_validator(mode="after")
    def _someone(self):
        if not self.chosen():
            raise ValueError("Choose who this is for: the entire organisation, departments, designations or people")
        return self


class ActiveIn(BaseModel):
    is_active: bool


class PeopleIn(BaseModel):
    user_ids: list[int] = Field(min_length=1, max_length=2000)
    included: bool


class NoticesIn(BaseModel):
    notify_open: bool | None = None
    closing_soon_hours: int | None = Field(None, ge=0, le=72)  # 0 = no such notice
    joiners_into_open: bool | None = None

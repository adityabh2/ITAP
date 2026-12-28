from datetime import date

from pydantic import BaseModel, Field, field_validator, model_validator

from ..assessments.audience import AudienceIn


class WhenIn(BaseModel):
    """The occasions of a rule."""
    trigger: str = Field(pattern="^(joining|weekly|fortnightly|monthly)$")
    weekday: int = Field(0, ge=0, le=6)            # weekly: Monday is 0
    month_day: int = Field(1, ge=1, le=31)         # monthly: a month without this day uses its last one
    time: str = Field("10:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    starts_on: date | None = None                  # not before this day; every two weeks counts its 14 days from here
    ends_on: date | None = None                    # not after this day

    @model_validator(mode="after")
    def _dates(self):
        if self.trigger == "fortnightly" and self.starts_on is None:
            raise ValueError("Choose the first date: every two weeks is counted from it")
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValueError("The last date is before the first one")
        return self


class RuleIn(WhenIn, AudienceIn):
    """A standing instruction. People are chosen the same way as for any examination."""
    name: str = Field(min_length=1, max_length=150)
    template: str = Field("custom", max_length=64)
    skill_ids: list[int] = Field(default_factory=list, max_length=20)  # empty: each person's own required and approved skills
    questions: int | None = Field(None, ge=1, le=100)
    duration_minutes: int | None = Field(None, ge=5, le=480)
    mode: str = Field("proctored", pattern="^(normal|proctored)$")
    result_policy: str | None = Field(None, pattern="^(immediate|after_close|manual)$")
    unique_papers: bool = False
    allow_repeats: bool = False
    open_after_days: int = Field(2, ge=0, le=60)   # joining: days between preparing and opening
    prepare_days: int = Field(3, ge=0, le=14)      # repeating rules: how long before opening it is prepared
    window_hours: int = Field(48, ge=1, le=24 * 14)
    exam_campaign_id: int | None = None            # the campaign its examinations belong to
    reminders_minutes: list[int] = Field(default_factory=lambda: [1440, 60], max_length=5)
    needs_approval: bool = True
    is_active: bool = True                         # when it is created: False saves it switched off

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


class SkipIn(BaseModel):
    day: date       # the local date of the occasion
    skipped: bool = True


class PeopleIn(BaseModel):
    user_ids: list[int] = Field(min_length=1, max_length=2000)
    included: bool


class NoticesIn(BaseModel):
    notify_open: bool | None = None
    closing_soon_hours: int | None = Field(None, ge=0, le=72)  # 0 = no such notice
    joiners_into_open: bool | None = None

from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from ...schemas.common import ApiModel, Page


class AssessmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    kind: str = "weekly"
    department_id: int | None = None
    mode: str = "normal"
    is_template: bool = False
    settings: dict = {}
    targets: dict = {}


class ScheduleIn(BaseModel):
    frequency: str  # once | daily | weekly | monthly | custom
    rule: dict
    timezone: str | None = None


class AssignIn(BaseModel):
    user_ids: list[int]


class RevokeIn(BaseModel):
    """Either the chosen people or everybody who has not started."""
    assignment_ids: list[int] | None = Field(None, min_length=1, max_length=5000)
    everyone: bool = False

    @model_validator(mode="after")
    def _one(self):
        if self.everyone == (self.assignment_ids is not None):
            raise ValueError("Choose the people, or everyone who has not started")
        return self


class RescheduleIn(BaseModel):
    opens_at: datetime
    closes_at: datetime
    publish_at: datetime | None = None  # when employees may see it; must be <= opens_at


class PublishNowIn(BaseModel):
    note: str | None = None


class AdaptiveApplyIn(BaseModel):
    """The reviewed recommendation. `based_on_version_id` guards against applying a plan computed for an older
    definition."""
    blueprint: list[dict]
    based_on_blueprint: list[dict] | None = None
    note: str | None = Field(None, max_length=1000)


class RetakeIn(BaseModel):
    extra_attempts: int = Field(1, ge=1, le=5)
    reason: str = Field(min_length=3)


# ---------------------------------------------------------------- responses

class AssessmentOut(ApiModel):
    id: int
    name: str
    description: str | None
    kind: str
    department_id: int | None
    department: str | None
    mode: str
    status: str
    is_template: bool
    settings: dict
    targets: dict | None
    current_version_id: int | None
    created_by: int | None
    schedule_count: int
    instance_count: int
    published_version: int | None
    has_unpublished_changes: bool
    lifecycle: str
    validation: dict | None = None


class AssessmentDetail(AssessmentOut):
    versions: list[dict]
    schedules: list[dict]


class InstanceOut(ApiModel):
    id: int
    assessment_id: int
    version_id: int
    schedule_id: int | None
    occurrence_key: str
    opens_at: str
    closes_at: str
    status: str
    results_released_at: str | None
    assessment_name: str
    kind: str
    mode: str
    version: int
    duration_minutes: int
    result_policy: str
    paper_mode: str
    assigned: int
    status_counts: dict[str, int]
    open_now: bool
    publish_at: str | None
    published_at: str | None
    is_published: bool
    lifecycle: str


class InstanceDetail(InstanceOut):
    assignments: list[dict]


InstancePage = Page[InstanceOut]
AssessmentPage = Page[AssessmentOut]

"""Request bodies of the recruitment endpoints."""
from datetime import date, datetime

from pydantic import BaseModel, Field, model_validator

from ...schemas.common import Email


class JobSkillIn(BaseModel):
    skill_id: int
    importance: str = Field("required", pattern="^(required|preferred)$")
    weight: float = Field(1.0, gt=0, le=100)


class JobIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    department_id: int | None = None
    designation_id: int | None = None
    description: str | None = None
    location: str | None = Field(None, max_length=150)
    experience: str | None = Field(None, max_length=100)
    employment_type: str | None = Field(None, max_length=40)
    openings: int = Field(1, ge=1, le=1000)
    closes_on: str | None = None  # YYYY-MM-DD
    hiring_manager_id: int | None = None
    status: str = Field("open", pattern="^(draft|open|closed)$")
    skills: list[JobSkillIn] = Field(default_factory=list, max_length=100)


class CandidateIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=255)
    phone: str | None = Field(None, max_length=40)
    experience: str | None = Field(None, max_length=200)


class CandidatesIn(BaseModel):
    candidates: list[CandidateIn] = Field(min_length=1, max_length=500)


class JobStatusIn(BaseModel):
    status: str = Field(pattern="^(open|closed|archived)$")


class StageIn(BaseModel):
    stage: str
    note: str | None = Field(None, max_length=2000)


class ReviewIn(BaseModel):
    recommendation: str | None = Field(None, pattern="^(hire|hold|reject)$")
    comment: str | None = Field(None, max_length=4000)
    about: str | None = Field(None, pattern="^(exam|interview)$")  # empty: the application as a whole
    interview_id: int | None = None  # which interview, for about=interview


class RatingIn(BaseModel):
    skill_id: int
    rating: int | None = Field(None, ge=1, le=5)  # None takes the rating back
    comment: str | None = Field(None, max_length=2000)
    evidence: str | None = Field(None, max_length=2000)


class ScorecardIn(BaseModel):
    ratings: list[RatingIn] = Field(max_length=100)


class InterviewIn(BaseModel):
    """Used for both creating and changing: on a change, only what is sent is changed."""
    title: str | None = Field(None, max_length=120)
    scheduled_at: datetime | None = None  # local time in the organisation's time zone
    location: str | None = Field(None, max_length=300)
    status: str | None = Field(None, pattern="^(scheduled|completed|cancelled|no_show)$")
    outcome: str | None = Field(None, pattern="^(passed|on_hold|failed)$")
    notes: str | None = Field(None, max_length=4000)


class RowIn(BaseModel):
    """A row of a file being checked: anything goes in, the answer says what is wrong with it."""
    full_name: str = Field("", max_length=500)
    email: str = Field("", max_length=500)


class CheckIn(BaseModel):
    candidates: list[RowIn] = Field(max_length=5000)


class RemindIn(BaseModel):
    application_ids: list[int] | None = Field(None, min_length=1, max_length=5000)  # default: everyone who has not started


class RecruitmentAssessmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    question_count: int = Field(20, ge=1, le=100)
    duration_minutes: int = Field(30, ge=1, le=600)
    window_hours: int = Field(48, ge=1, le=24 * 60)
    opens_at: datetime | None = None  # local time in the organisation's time zone; default: now
    mode: str = Field("proctored", pattern="^(normal|proctored)$")
    pass_percentage: float = Field(60, ge=0, le=100)
    unique_papers: bool | None = None  # no question is given to two candidates (default: the organisation's rule, on)
    release_results: bool = False  # the candidate sees their own percentage once it is marked; never the answers
    include_preferred: bool = False  # also test the skills the job only prefers
    extra_skill_ids: list[int] = Field(default_factory=list, max_length=20)  # chosen from the resumes: tested with weight 1, for everyone
    request_key: str | None = Field(None, max_length=100)  # one per click: the same key never creates a second one
    application_ids: list[int] | None = Field(None, min_length=1, max_length=5000)  # default: everyone eligible


class RevokeManyIn(BaseModel):
    application_ids: list[int] = Field(min_length=1, max_length=1000)


class CandidateLoginIn(BaseModel):
    email: str = Field("", max_length=255)
    username: str = Field("", max_length=40)  # a personal link carries this instead of the address
    password: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _one(self):
        if not (self.email or self.username).strip():
            raise ValueError("Enter your e-mail address")
        return self


class HireIn(BaseModel):
    """A hired candidate becomes an onboarding record. HR gives the work e-mail and code there, or here."""
    email: Email | None = None
    employee_code: str | None = Field(None, max_length=64)
    joining_date: date | None = None

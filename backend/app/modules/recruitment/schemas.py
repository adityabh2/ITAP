"""Request bodies of the recruitment endpoints."""
from datetime import datetime

from pydantic import BaseModel, Field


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


class StageIn(BaseModel):
    stage: str
    note: str | None = Field(None, max_length=2000)


class ReviewIn(BaseModel):
    recommendation: str | None = Field(None, pattern="^(hire|hold|reject)$")
    comment: str | None = Field(None, max_length=4000)


class RecruitmentAssessmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    question_count: int = Field(20, ge=1, le=100)
    duration_minutes: int = Field(30, ge=1, le=600)
    window_hours: int = Field(48, ge=1, le=24 * 60)
    opens_at: datetime | None = None  # local time in the organisation's time zone; default: now
    mode: str = Field("normal", pattern="^(normal|proctored)$")
    pass_percentage: float = Field(60, ge=0, le=100)
    unique_papers: bool = True  # no question is given to two candidates; False shares the bank between them
    include_preferred: bool = False  # also test the skills the job only prefers
    request_key: str | None = Field(None, max_length=100)  # one per click: the same key never creates a second one
    application_ids: list[int] | None = Field(None, min_length=1, max_length=5000)  # default: everyone eligible


class CandidateLoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=200)

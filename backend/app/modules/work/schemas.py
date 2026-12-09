from datetime import date

from pydantic import BaseModel, Field


class ProjectIn(BaseModel):
    name: str = Field(min_length=1)
    department_id: int | None = None
    description: str | None = None
    is_active: bool = True


class WorkIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    department_id: int | None = None
    project_id: int | None = None
    work_category: str | None = None
    assignee_id: int
    skill_id: int | None = None
    priority: str = "medium"
    difficulty: int = Field(2, ge=1, le=3)
    due_date: date | None = None
    expected_outcome: str | None = None
    acceptance_criteria: str | None = None
    force: bool = False  # create even if a likely duplicate exists


class WorkEdit(BaseModel):
    title: str | None = None
    description: str | None = None
    project_id: int | None = None
    work_category: str | None = None
    skill_id: int | None = None
    priority: str | None = None
    difficulty: int | None = Field(None, ge=1, le=3)
    due_date: date | None = None
    expected_outcome: str | None = None
    acceptance_criteria: str | None = None
    status: str | None = None  # managers may cancel / put on hold


class ProgressIn(BaseModel):
    status: str | None = None
    progress: int | None = Field(None, ge=0, le=100)
    blocker: str | None = None
    comment: str | None = None


class EvidenceIn(BaseModel):
    url: str = Field(min_length=4, max_length=1000)
    note: str | None = None


class SubmitIn(BaseModel):
    comment: str | None = None


class ReviewIn(BaseModel):
    decision: str  # verified | rejected
    quality_rating: int | None = Field(None, ge=1, le=5)
    comment: str | None = None

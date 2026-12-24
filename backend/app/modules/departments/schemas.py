from pydantic import BaseModel, Field

from ...schemas.common import ApiModel


class DepartmentIn(BaseModel):
    """`code` and `parent_id` are only changed on update when they are sent (older clients omit them)."""
    name: str = Field(min_length=1, max_length=150)
    code: str | None = Field(None, max_length=32)
    parent_id: int | None = None
    description: str | None = None
    head_user_id: int | None = None
    manager_user_id: int | None = None
    work_categories: list[str] = []
    assessment_categories: list[str] = []
    targets: str | None = None


class CompetencyIn(BaseModel):
    skill_id: int
    required_level: int = Field(ge=1, le=5)
    weight: float = Field(1.0, gt=0, le=100)


class LeadershipIn(BaseModel):
    """Department head and department manager only (the rest of the department is untouched)."""
    head_user_id: int | None = None
    manager_user_id: int | None = None


class DeptDesignationIn(BaseModel):
    """Create a designation for a department by name only, or link the organisation's existing one."""
    name: str = Field(min_length=1, max_length=150)


class DesignationIn(BaseModel):
    """`code` is only changed on update when it is sent."""
    name: str = Field(min_length=1, max_length=150)
    code: str | None = Field(None, max_length=32)
    description: str | None = None
    responsibilities: list[str] = []
    assessment_categories: list[str] = []
    evaluation_criteria: str | None = None
    department_ids: list[int] = []


# ---------------------------------------------------------------- responses

class DepartmentOut(ApiModel):
    id: int
    organization_id: int
    name: str
    code: str | None = None
    parent_id: int | None = None
    parent_name: str | None = None
    description: str | None
    head_user_id: int | None
    manager_user_id: int | None
    is_active: bool
    work_categories: list | None
    assessment_categories: list | None
    targets: str | None
    member_count: int
    skill_count: int = 0
    head_name: str | None
    manager_name: str | None


class CompetencyOut(ApiModel):
    skill_id: int
    skill: str
    required_level: int
    weight: float


class DepartmentDetail(DepartmentOut):
    members: list[dict]
    competencies: list[CompetencyOut]
    designations: list[dict]
    history: list[dict]


class DesignationOut(ApiModel):
    id: int
    organization_id: int
    name: str
    code: str | None = None
    description: str | None
    responsibilities: list | None
    assessment_categories: list | None
    evaluation_criteria: str | None
    is_active: bool
    department_ids: list[int]
    competencies: list[CompetencyOut]
    employee_count: int
    skill_count: int = 0

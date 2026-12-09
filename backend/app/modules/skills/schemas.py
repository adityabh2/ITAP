from typing import Literal

from pydantic import BaseModel, Field

from ...schemas.common import ApiModel


class LevelIn(BaseModel):
    level: int = Field(ge=1, le=5)
    name: str
    description: str


class CategoryIn(BaseModel):
    name: str = Field(min_length=1)
    description: str | None = None


class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    category_id: int | None = None
    description: str | None = None
    evaluation_criteria: str | None = None
    default_weight: float = Field(1.0, gt=0)
    default_required_level: int = Field(3, ge=1, le=5)
    is_active: bool = True
    target_proficiency: int | None = Field(None, ge=1, le=5)
    difficulty: Literal["easy", "medium", "hard"] | None = None
    reassessment_days: int | None = Field(None, ge=7, le=730)  # null = 90 days
    department_requirements: list[dict] | None = None  # [{department_id, required_level, weight}]
    designation_requirements: list[dict] | None = None  # [{designation_id, required_level, weight}]


class RatingIn(BaseModel):
    rating_type: str  # self | manager | official
    level: int = Field(ge=1, le=5)
    reason: str | None = None
    evidence_ids: list[int] = []


class RequirementIn(BaseModel):
    required_level: int | None = Field(None, ge=1, le=5)


class EvidenceIn(BaseModel):
    source_type: str = "review"  # review | development | work | manager
    score: float | None = Field(None, ge=0, le=100)
    note: str


# ---------------------------------------------------------------- responses

class SkillOut(ApiModel):
    id: int
    name: str
    category_id: int | None
    category: str | None
    description: str | None
    evaluation_criteria: str | None
    default_weight: float
    default_required_level: int
    is_active: bool
    target_proficiency: int | None = None
    difficulty: str | None = None
    reassessment_days: int | None = None
    departments: list[dict]
    designations: list[dict]
    question_count: int
    modules: list[dict] = []  # active learning modules mapped to the skill [{id, name}]

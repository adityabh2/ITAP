from typing import Literal

from pydantic import BaseModel, Field, field_validator

from ...schemas.common import ApiModel

QType = Literal["single", "multiple", "true_false", "scenario"]


class DifficultyMix(BaseModel):
    easy: int = Field(0, ge=0, le=50)
    medium: int = Field(0, ge=0, le=50)
    hard: int = Field(0, ge=0, le=50)


class GenerateIn(BaseModel):
    """Inputs for a generation run. On /modules/{mid}/generate the module is given by the path; on
    /question-generator/generate either `module_id` or `skill_id` is required."""
    count: int = Field(ge=1, le=50)
    difficulty_mix: DifficultyMix | None = None
    publish: bool = False
    module_id: int | None = None
    skill_id: int | None = None  # overrides the module's skill for the generated questions
    department_id: int | None = None
    designation_id: int | None = None
    topic: str | None = Field(None, max_length=80)  # narrow the run to one topic
    topics: list[str] | None = None  # or to several
    question_types: list[QType] | None = None
    scenario_complexity: Literal["low", "medium", "high"] | None = None
    use_material: bool = False  # generate only from the module's uploaded learning material

    @field_validator("question_types")
    @classmethod
    def _types(cls, v):
        if v is not None and not v:
            raise ValueError("Choose at least one question type")
        return None if v is None else list(dict.fromkeys(v))

    @field_validator("topics")
    @classmethod
    def _topics(cls, v):
        if v is None:
            return None
        out = list(dict.fromkeys(t.strip()[:80] for t in v if t and t.strip()))
        return out or None


class GeneratorStatus(ApiModel):
    ai_available: bool
    provider: str | None = None  # "anthropic" | "gemini" | None
    model: str | None

from pydantic import BaseModel, Field

from ...schemas.common import ApiModel


class QCatIn(BaseModel):
    name: str = Field(min_length=1)
    parent_id: int | None = None
    department_id: int | None = None


class OptionIn(BaseModel):
    text: str = Field(min_length=1)
    is_correct: bool = False


class QuestionIn(BaseModel):
    qtype: str
    title: str = Field(min_length=1)
    description: str | None = None
    scenario: str | None = None
    category_id: int | None = None
    subcategory_id: int | None = None
    skill_id: int | None = None
    difficulty: str = "medium"
    marks: float = Field(1, gt=0)
    negative_marks: float = Field(0, ge=0)
    explanation: str | None = None
    image_url: str | None = None
    tags: list[str] = []
    options: list[OptionIn]
    allow_duplicate: bool = False


class QualityActionIn(BaseModel):
    action: str  # approve | block | archive
    note: str | None = Field(None, max_length=1000)


# ---------------------------------------------------------------- responses

class OptionOut(ApiModel):
    id: int
    text: str
    is_correct: bool
    position: int


class QuestionOut(ApiModel):
    id: int
    root_id: int | None
    version: int
    qtype: str
    title: str
    description: str | None
    scenario: str | None
    category_id: int | None
    subcategory_id: int | None
    skill_id: int | None
    difficulty: str
    marks: float
    negative_marks: float
    explanation: str | None
    image_url: str | None
    tags: list | None
    status: str
    module_id: int | None
    module_name: str | None = None
    source: str | None
    options: list[OptionOut]
    usage_count: int
    last_used_at: str | None = None
    reviewed_at: str | None = None


class QuestionList(ApiModel):
    items: list[QuestionOut]
    total: int
    page: int = 1
    page_size: int = 50
    total_pages: int = 1

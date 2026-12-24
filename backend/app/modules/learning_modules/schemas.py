from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator

from ...schemas.common import ApiModel, Page


def clean_topics(v: list[str], minimum: int = 0) -> list[str]:
    out, seen = [], set()
    for t in v:
        t = (t or "").strip()
        if not t:
            continue
        if len(t) > 80:
            raise ValueError("Each topic must be at most 80 characters")
        if t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    if len(out) > 20:
        raise ValueError("At most 20 topics")
    if len(out) < minimum:
        raise ValueError(f"Provide at least {minimum} topic")
    return out


def clean_subtopics(v: dict[str, list[str]] | None) -> dict[str, list[str]] | None:
    """{topic: [subtopic, ...]}; empty lists are dropped, at most 20 subtopics of 120 characters per topic."""
    if v is None:
        return None
    out: dict[str, list[str]] = {}
    for topic, subs in v.items():
        topic = (topic or "").strip()
        clean, seen = [], set()
        for s in subs or []:
            s = (s or "").strip()
            if not s:
                continue
            if len(s) > 120:
                raise ValueError("Each subtopic must be at most 120 characters")
            if s.lower() not in seen:
                seen.add(s.lower())
                clean.append(s)
        if len(clean) > 20:
            raise ValueError("At most 20 subtopics per topic")
        if topic and clean:
            out[topic] = clean
    return out


class ModuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(None, max_length=5000)
    objectives: str | None = Field(None, max_length=5000)
    skill_id: int | None = None
    skill_ids: list[int] | None = None  # extra skills the module teaches
    skill_names: list[str] | None = None  # pick existing skills by name or create new ones inline (managers)
    topics: list[str] = Field(default_factory=list)  # optional: suggested later from the files' headings
    subtopics: dict[str, list[str]] | None = None
    user_id: int | None = None
    auto_generate: int = Field(0, ge=0, le=50)

    _topics = field_validator("topics")(clean_topics)
    _subtopics = field_validator("subtopics")(clean_subtopics)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name is required")
        return v


class ModuleUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=5000)
    objectives: str | None = Field(None, max_length=5000)
    skill_id: int | None = None
    skill_ids: list[int] | None = None
    skill_names: list[str] | None = None
    topics: list[str] | None = None
    subtopics: dict[str, list[str]] | None = None
    auto_generate: int | None = Field(None, ge=0, le=50)
    topic_skills: dict[str, list[int]] | None = None  # {topic: [skill id]}
    objectives_list: list[str] | None = Field(None, max_length=20)

    @field_validator("objectives_list")
    @classmethod
    def _objectives(cls, v):
        if v is None:
            return None
        out = [o.strip() for o in v if o and o.strip()]
        if any(len(o) > 200 for o in out):
            raise ValueError("Each objective must be at most 200 characters")
        return out

    @field_validator("topics")
    @classmethod
    def _topics(cls, v):
        return None if v is None else clean_topics(v)

    _subtopics = field_validator("subtopics")(clean_subtopics)


class ModuleAssessmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    user_ids: list[int] | None = None
    department_id: int | None = None
    per_person: int = Field(ge=1, le=100)
    duration_minutes: int = Field(ge=1, le=600)
    opens_at: datetime
    window_minutes: int = Field(ge=1, le=60 * 24 * 31)
    mode: str = "proctored"
    difficulty: str | None = None


class ApproveQuestionsIn(BaseModel):
    question_ids: list[int] | None = None


class UrlMaterialIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=8, max_length=1000)


class MaterialUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    url: str | None = Field(None, min_length=8, max_length=1000)


class AssignIn(BaseModel):
    target_type: str  # department | designation | user
    target_ids: list[int] = Field(min_length=1, max_length=500)
    due_date: date | None = None


class ProgressIn(BaseModel):
    status: str | None = None  # not_started | in_progress | completed
    percent: int | None = Field(None, ge=0, le=100)
    note: str | None = Field(None, max_length=2000)


class SectionReachedIn(BaseModel):
    material_id: int
    index: int = Field(ge=0, le=100_000)


class TopicIn(BaseModel):
    topic: str = Field(min_length=1, max_length=80)


class VerifyIn(BaseModel):
    approve: bool = True
    note: str | None = Field(None, max_length=2000)


# ---------------------------------------------------------------- responses

class QuestionCounts(ApiModel):
    draft: int
    active: int
    total: int


class ModuleOut(ApiModel):
    id: int
    user_id: int
    owner_name: str | None
    department: str | None
    name: str
    description: str | None
    objectives: str | None
    skill_id: int | None
    skill: str | None
    skills: list[dict]  # [{id, name}] primary first, then extra mapped skills
    topics: list[str]
    topic_tree: list[dict]  # [{name, subtopics: [..]}]
    topic_skills: dict[str, list[int]] | None = None
    objectives_list: list[str] | None = None
    files_ready: int = 0
    files_total: int = 0
    people_count: int = 0
    status: str
    auto_generate: int
    generation_requested: int
    question_counts: QuestionCounts
    material_count: int
    assignment_count: int
    created_at: str | None
    approved_at: str | None


ModulePage = Page[ModuleOut]

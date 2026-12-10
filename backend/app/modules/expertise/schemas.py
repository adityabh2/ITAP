from pydantic import BaseModel, Field

MAX_TOPICS = 50
MAX_NAME = 60


class TopicsIn(BaseModel):
    topics: list[str] = Field(default_factory=list, max_length=MAX_TOPICS)


class AssignIn(BaseModel):
    topics: list[str] = Field(min_length=1, max_length=MAX_TOPICS)
    user_ids: list[int] = Field(default_factory=list, max_length=2000)
    department_id: int | None = None


class TopicIn(BaseModel):
    name: str = Field(min_length=1, max_length=MAX_NAME)


class TopicPatch(BaseModel):
    suggested: bool

from typing import Annotated

from pydantic import BaseModel, Field

MAX_TOPICS = 50
MAX_NAME = 60


Levels = dict[str, Annotated[int, Field(ge=1, le=3)] | None]  # {topic name: 1 basic, 2 good, 3 strong}


class Detail(BaseModel):
    years: float | None = Field(None, ge=0, le=60)
    note: str | None = Field(None, max_length=300)


Details = dict[str, Detail]  # {topic name: years of experience and what they did with it}


class TopicsIn(BaseModel):
    topics: list[str] = Field(default_factory=list, max_length=MAX_TOPICS)
    levels: Levels = Field(default_factory=dict, max_length=MAX_TOPICS)  # a topic not named here keeps its level
    details: Details = Field(default_factory=dict, max_length=MAX_TOPICS)  # and its details


class AssignIn(BaseModel):
    topics: list[str] = Field(min_length=1, max_length=MAX_TOPICS)
    user_ids: list[int] = Field(default_factory=list, max_length=2000)
    department_id: int | None = None


class TopicIn(BaseModel):
    name: str = Field(min_length=1, max_length=MAX_NAME)


class TopicPatch(BaseModel):
    suggested: bool


class CatalogueIn(BaseModel):
    skill_id: int | None = None  # the catalogue skill this really is; empty: add it as a new one

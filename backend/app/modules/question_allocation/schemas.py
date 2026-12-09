from pydantic import BaseModel, Field


class ReplaceIn(BaseModel):
    question_id: int
    reason: str = Field(min_length=3, max_length=1000)

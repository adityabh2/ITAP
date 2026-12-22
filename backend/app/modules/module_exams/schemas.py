from pydantic import BaseModel, Field, field_validator


class SettingsIn(BaseModel):
    enabled: bool = False
    questions_per_exam: int = Field(10, ge=1, le=50)
    time: str = Field("10:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    window_minutes: int | None = Field(None, ge=15, le=1440)  # None = from the opening time to the end of the day
    duration_minutes: int = Field(20, ge=5, le=180)
    ai_auto_approve: bool = False


class OptionIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    is_correct: bool = False


class ManualQuestionIn(BaseModel):
    """A hand-written objective question for a module (single / multiple choice, true-false or scenario)."""
    qtype: str = "single"
    title: str = Field(min_length=1, max_length=2000)
    scenario: str | None = Field(None, max_length=5000)
    difficulty: str = "medium"
    explanation: str | None = Field(None, max_length=2000)
    options: list[OptionIn]
    approve: bool = False  # approve at once (otherwise it is saved as a draft)
    allow_duplicate: bool = False  # keep it although a nearly identical question exists

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Question text is required")
        return v

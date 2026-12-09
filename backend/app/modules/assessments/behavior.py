"""The standard ITAP examination, read from `behavior.json` next to this file: the single source of truth for the
default exam template and for the rules the exam engine always applies.

* `template` + `defaults` become the system exam template "Standard Examination" (see templates.SYSTEM), which the
  Create Exam flow starts from. An administrator may change the defaults per exam, within the limits below.
* `rules` are not options: they describe what the engine does for every exam (server-side timer, automatic
  submission at the deadline, no late-submission grace, autosave confirmed by the server). They are pinned by the
  schema so the file cannot promise behaviour the engine does not have.

The file is validated when this module is imported: an invalid file stops the application from starting rather than
producing exams with unintended settings."""
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PATH = Path(__file__).with_name("behavior.json")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TemplateInfo(_Strict):
    key: Literal["itap_standard"]
    name: str = Field(min_length=1, max_length=120)
    category: Literal["knowledge", "skills", "technical", "modules", "onboarding", "compliance", "general"]
    icon: str = Field(min_length=1, max_length=32)
    description: str = Field(min_length=1, max_length=500)
    best_for: str = Field(min_length=1, max_length=120)


class Defaults(_Strict):
    questions: int = Field(ge=1, le=100)
    duration_minutes: int = Field(ge=5, le=480)
    pass_percentage: int = Field(ge=1, le=100)
    mode: Literal["normal", "proctored"]
    level: Literal["foundation", "intermediate", "advanced", "expert"]
    max_attempts: int = Field(ge=1, le=10)
    navigation: Literal["free", "sequential", "locked"]
    unique_papers: Literal[True]
    shuffle_questions: bool
    shuffle_options: bool
    negative_marking: bool
    result_policy: Literal["immediate", "after_close", "manual"]
    show_correct_answers: bool
    window_hours: int = Field(ge=1, le=24 * 30)


class Rules(_Strict):
    timer: Literal["server"]
    auto_submit_on_expiry: Literal[True]
    late_submission_grace_seconds: Literal[0]
    autosave: Literal["server_confirmed"]


class Behavior(_Strict):
    schema_version: Literal[1]
    template: TemplateInfo
    defaults: Defaults
    rules: Rules


def parse(raw: dict) -> Behavior:
    return Behavior.model_validate(raw)


def load(path: Path = PATH) -> Behavior:
    return parse(json.loads(path.read_text(encoding="utf-8")))


STANDARD: Behavior = load()

"""TALVO brief §10: one standard exam template, defined in `assessments/behavior.json` (the single source of truth),
schema-validated when the application loads. Defaults: 45 minutes, Normal mode, a unique paper per employee,
no late-submission grace, automatic submission when time runs out."""
import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.models import Assessment
from app.modules.assessments import behavior

from .test_exam_questions import _bank, _setup

FILE = Path(behavior.__file__).with_name("behavior.json")


def test_the_shipped_file_is_valid_and_has_the_agreed_defaults():
    raw = json.loads(FILE.read_text(encoding="utf-8"))
    b = behavior.parse(raw)
    assert b.template.key == "itap_standard" and b.template.name == "Standard Examination"
    d = b.defaults
    assert (d.duration_minutes, d.mode, d.navigation, d.max_attempts) == (45, "proctored", "free", 1)
    assert d.unique_papers is True   # nobody shares a question unless an administrator chooses that
    assert b.rules.late_submission_grace_seconds == 0 and b.rules.auto_submit_on_expiry is True
    assert b.rules.timer == "server"
    assert behavior.STANDARD == b  # loaded once at import


@pytest.mark.parametrize("path,value", [
    (("defaults", "duration_minutes"), 2),          # below the 5-minute floor
    (("defaults", "mode"), "open_book"),            # unknown mode
    (("defaults", "navigation"), "random"),
    (("defaults", "unique_papers"), "sometimes"),         # yes or no only
    (("rules", "late_submission_grace_seconds"), 60),
    (("rules", "auto_submit_on_expiry"), False),
    (("rules", "timer"), "browser"),
    (("defaults", "surprise"), 1),                  # unknown keys are refused, not ignored
])
def test_an_invalid_file_is_refused(path, value):
    raw = copy.deepcopy(json.loads(FILE.read_text(encoding="utf-8")))
    raw[path[0]][path[1]] = value
    with pytest.raises(ValidationError):
        behavior.parse(raw)


def test_standard_template_is_listed_first_and_marked(f, admin, db):
    _setup(f, admin, db)
    items = f.api("GET", "/assessment-templates", admin, 200).json()
    first = items[0]
    assert first["key"] == "itap_standard" and first["standard"] is True and first["builtin"] is True
    assert first["duration_minutes"] == 45 and first["mode"] == "proctored"
    assert [t["key"] for t in items if t.get("standard")] == ["itap_standard"]


def test_behavior_endpoint_is_for_exam_managers_only(f, admin, db):
    o = _setup(f, admin, db)
    out = f.api("GET", "/assessment-templates/behavior", admin, 200).json()
    assert out["defaults"]["duration_minutes"] == 45 and out["rules"]["late_submission_grace_seconds"] == 0
    f.api("GET", "/assessment-templates/behavior", o["emp"], 403)


def test_an_exam_from_the_standard_template_takes_its_settings(f, admin, db):
    o = _setup(f, admin, db)
    _bank(f, admin, o["linux"]["id"], easy=12, medium=16, hard=8)
    out = f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": "itap_standard", "name": "Linux basics", "skill_ids": [o["linux"]["id"]],
        "user_ids": [o["emp"].id], "publish_mode": "draft"}).json()
    a = db.get(Assessment, out["assessment_id"])
    assert a.mode == "proctored", a.settings
    assert a.settings["duration_minutes"] == 45, a.settings
    assert a.settings["template"]["key"] == "itap_standard", a.settings

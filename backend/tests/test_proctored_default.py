"""New examinations are proctored, with every check on and "warn twice, then end the exam", and give nobody the same
question, unless the administrator chooses otherwise. Normal is a choice and never asks for a device. Stored built-in
templates that still hold the earlier shipped settings are moved once; one an administrator changed is left alone."""
from sqlalchemy import select

from app.models import ExamTemplate, SystemSetting
from app.modules.assessments import exam_creation, templates

ALL_ON = ("require_camera", "require_microphone", "require_fullscreen", "block_copy_paste", "block_right_click",
          "snapshots", "manual_review")


def _list(f, admin):
    return {t["key"]: t for t in f.api("GET", "/assessment-templates", admin, 200).json() if t["builtin"]}


def test_every_built_in_template_is_proctored_with_unique_papers(f, admin):
    rows = _list(f, admin)
    assert len(rows) == len(templates.SYSTEM)
    for t in rows.values():
        assert t["mode"] == "proctored" and t["unique_papers"] is True, t["key"]
        assert t["security"]["require_camera"] and t["security"]["require_microphone"] and t["security"]["tab_switch"] == "end_third", t["key"]


def test_normal_is_a_choice_and_never_asks_for_a_device(f, admin, db):
    _list(f, admin)
    cfg = templates._apply(db, dict(templates.SYSTEM_BY_KEY["weekly_knowledge"]["config"]), templates.ConfigFields(mode="normal"))
    assert cfg["mode"] == "normal" and not (cfg["security"]["require_camera"] or cfg["security"]["require_microphone"] or cfg["security"]["snapshots"])


def test_choosing_proctored_switches_every_check_on_and_warns_twice_then_ends(f, admin, db):
    _list(f, admin)
    cfg = templates._apply(db, {**templates.SYSTEM_BY_KEY["weekly_knowledge"]["config"], "mode": "normal", "security": dict(templates.NORMAL_SECURITY)},
                           templates.ConfigFields(mode="proctored"))
    assert all(cfg["security"][k] is True for k in ALL_ON) and cfg["security"]["tab_switch"] == "end_third"
    sec = exam_creation.security_settings(cfg["security"])
    assert sec["auto_submit"] is True and sec["policy"]["tab_switch"] == ["warn", "final_warn", "submit"]


def test_stored_templates_move_once_and_choices_are_kept(f, admin, db):
    _list(f, admin)
    old = {"mode": "normal", "security": dict(templates.NORMAL_SECURITY)}
    chosen = {"security": {**templates.NORMAL_SECURITY, "require_fullscreen": True}}
    for key, extra in (("weekly_knowledge", {}), ("technical", chosen)):
        row = db.scalar(select(ExamTemplate).where(ExamTemplate.key == key))
        row.config = {**row.config, **old, **extra}
    db.delete(db.scalar(select(SystemSetting).where(SystemSetting.key == templates.PROCTORED_DEFAULT_KEY)))
    db.commit()
    t = _list(f, admin)
    assert t["weekly_knowledge"]["mode"] == "proctored" and t["weekly_knowledge"]["security"]["require_camera"] is True
    assert t["technical"]["mode"] == "normal" and t["technical"]["security"]["require_fullscreen"] is True  # somebody chose this
    db.expire_all()
    row = db.scalar(select(ExamTemplate).where(ExamTemplate.key == "weekly_knowledge"))
    row.config = {**row.config, **old}
    db.commit()
    assert _list(f, admin)["weekly_knowledge"]["mode"] == "normal"  # chosen after the move: stays


def test_the_organisation_decides_whether_papers_are_unique_by_default(f, admin, db):
    assert f.api("GET", "/organization", admin, 200).json()["settings"]["unique_papers_default"] is True
    f.api("PUT", "/organization/settings", admin, 200, json={"unique_papers_default": False})
    assert {t["unique_papers"] for t in _list(f, admin).values()} == {False}
    f.api("PUT", "/organization/settings", admin, 200, json={"unique_papers_default": True})
    assert {t["unique_papers"] for t in _list(f, admin).values()} == {True}

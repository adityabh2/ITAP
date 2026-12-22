"""New examinations are proctored unless the administrator chooses otherwise: every built-in template ships with
proctored mode, every check switched on, and "warn twice, then end the exam automatically" for leaving the exam.
Templates already stored with the earlier defaults are moved once; a template an administrator then sets back to
normal stays normal."""
from sqlalchemy import select

from app.models import ExamTemplate, SystemSetting
from app.modules.assessments import exam_creation, templates

ALL_ON = ("require_camera", "require_microphone", "require_fullscreen", "block_copy_paste", "block_right_click",
          "snapshots", "manual_review")


def test_every_built_in_template_is_proctored_with_every_check_on(f, admin):
    rows = f.api("GET", "/assessment-templates", admin, 200).json()
    built_in = [t for t in rows if t["builtin"]]
    assert len(built_in) == len(templates.SYSTEM)
    for t in built_in:
        assert t["mode"] == "proctored", t["key"]
        assert all(t["security"][k] is True for k in ALL_ON), (t["key"], t["security"])
        assert t["security"]["tab_switch"] == "end_third", t["key"]   # warn, final warning, then the exam ends


def test_an_exam_made_from_a_template_warns_twice_then_ends(f, admin, db):
    sec = exam_creation.security_settings(templates.SYSTEM_BY_KEY["weekly_knowledge"]["config"]["security"])
    assert sec["auto_submit"] is True
    assert sec["policy"]["tab_switch"] == ["warn", "final_warn", "submit"]
    assert sec["require_camera"] and sec["require_microphone"] and sec["require_fullscreen"] and sec["snapshots_enabled"]


def test_stored_templates_on_the_earlier_defaults_move_once_and_later_choices_are_kept(f, admin, db):
    f.api("GET", "/assessment-templates", admin, 200)  # seeds the built-in rows
    row = db.scalar(select(ExamTemplate).where(ExamTemplate.key == "weekly_knowledge"))
    row.config = {**row.config, "mode": "normal", "security": dict(templates.NORMAL_SECURITY)}   # as shipped before
    marker = db.scalar(select(SystemSetting).where(SystemSetting.key == templates.PROCTORED_DEFAULT_KEY))
    if marker:
        db.delete(marker)
    db.commit()
    t = next(x for x in f.api("GET", "/assessment-templates", admin, 200).json() if x["key"] == "weekly_knowledge")
    assert t["mode"] == "proctored" and t["security"]["require_camera"] is True and t["security"]["tab_switch"] == "end_third"
    # The administrator now deliberately makes this template a normal one: it stays that way.
    db.expire_all()
    row = db.scalar(select(ExamTemplate).where(ExamTemplate.key == "weekly_knowledge"))
    row.config = {**row.config, "mode": "normal", "security": dict(templates.NORMAL_SECURITY)}
    db.commit()
    t = next(x for x in f.api("GET", "/assessment-templates", admin, 200).json() if x["key"] == "weekly_knowledge")
    assert t["mode"] == "normal" and t["security"]["require_camera"] is False

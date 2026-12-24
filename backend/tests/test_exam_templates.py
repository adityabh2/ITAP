"""Built-in exam templates: list, skill pool, one-step create (questions chosen by skill), shortage handling, and
starting a scheduled session now."""
from sqlalchemy import func, select

from app.core import clock
from app.models import Assessment, AssessmentInstance

from .conftest import ist
from .test_dashboards_v2 import _setup


def _bank(f, admin, skill_id, n=12):
    diffs = ["easy", "medium", "hard"]
    return [f.question(admin, f"Skill question {i}", ["Right", "Wrong"], [0], skill_id=skill_id, difficulty=diffs[i % 3])["id"]
            for i in range(n)]


def test_templates_and_skill_pool(f, admin, db):
    o = _setup(f, admin, db)
    out = f.api("GET", "/assessment-templates", admin, 200).json()
    keys = {t["key"] for t in out}
    assert {"weekly_knowledge", "monthly_skill", "technical", "module_completion", "onboarding", "department_knowledge",
            "scenario", "security_compliance", "custom"} <= keys
    assert all(t["questions"] > 0 and t["duration_minutes"] > 0 for t in out)
    f.api("GET", "/assessment-templates", o["emp"], 403)
    _bank(f, admin, o["linux"]["id"], 6)
    pool = f.api("GET", f"/assessment-templates/skill-pool?skill_ids={o['linux']['id']}", admin, 200).json()
    assert pool[0]["total"] == 6 and sum(pool[0]["by_difficulty"].values()) == 6


def test_quick_create_publishes_and_chooses_questions_by_skill(f, admin, db):
    o = _setup(f, admin, db)
    _bank(f, admin, o["linux"]["id"], 12)
    body = {"template": "quick_check", "name": "Linux pulse", "skill_ids": [o["linux"]["id"]],
            "user_ids": [o["emp"].id], "window_hours": 24, "mode": "normal", "unique_papers": True}
    out = f.api("POST", "/assessments/quick-create", admin, 201, json=body).json()
    assert out["questions"] == 10 and out["instance_id"]
    assert sum(r["count"] for r in out["blueprint"]) == 10
    assert all(r["skill_id"] == o["linux"]["id"] for r in out["blueprint"])
    a = db.get(Assessment, out["assessment_id"])
    assert a.status == "published" and a.settings["paper_mode"] == "unique"
    # The employee can sit it once it opens, and gets 10 questions of that skill.
    clock.set_now(ist(2026, 12, 7, 10, 5))
    st = f.api("POST", f"/exams/{out['instance_id']}/start", o["emp"], 200).json()
    assert len(st["questions"]) == 10


def test_quick_create_blocks_when_questions_are_short_and_keeps_nothing(f, admin, db):
    o = _setup(f, admin, db)
    _bank(f, admin, o["linux"]["id"], 12)
    before = db.scalar(select(func.count()).select_from(Assessment))
    body = {"template": "quick_check", "name": "Too big", "skill_ids": [o["linux"]["id"]],
            "user_ids": [o["emp"].id, o["tester"].id], "unique_papers": True}
    r = f.api("POST", "/assessments/quick-create", admin, 409, json=body)
    assert r.json()["detail"].startswith("Questions needed")
    assert db.scalar(select(func.count()).select_from(Assessment)) == before
    # Without different papers per person, 12 questions are enough for a 10-question exam.
    f.api("POST", "/assessments/quick-create", admin, 201, json={**body, "unique_papers": False})
    f.api("POST", "/assessments/quick-create", admin, 422, json={**body, "user_ids": []})
    f.api("POST", "/assessments/quick-create", admin, 422, json={**body, "template": "nope"})
    f.api("POST", "/assessments/quick-create", o["emp"], 403, json=body)


def test_start_now_moves_a_future_session_to_open_now(f, admin, db):
    o = _setup(f, admin, db)
    q = _bank(f, admin, o["linux"]["id"], 3)
    a = f.assessment(admin, q[:2], [o["emp"].id])
    inst = f.schedule_once(admin, a["id"], "2026-12-14T10:00", 120)  # next week
    f.api("POST", f"/exams/{inst['id']}/start", o["emp"], 409)  # not open yet
    out = f.api("POST", f"/instances/{inst['id']}/start-now", admin, 200).json()
    db.expire_all()
    row = db.get(AssessmentInstance, inst["id"])
    assert clock.aware(row.opens_at) <= clock.now()
    assert (clock.aware(row.closes_at) - clock.aware(row.opens_at)).total_seconds() == 120 * 60
    assert out["id"] == inst["id"]
    f.api("POST", f"/instances/{inst['id']}/start-now", admin, 409)  # already open
    f.api("POST", f"/instances/{inst['id']}/start-now", o["emp"], 403)
    f.api("POST", f"/exams/{inst['id']}/start", o["emp"], 200)


def test_edit_and_reset_template_and_security_toggles(f, admin, db):
    o = _setup(f, admin, db)
    _bank(f, admin, o["linux"]["id"], 12)
    f.api("PUT", "/assessment-templates/quick_check", o["emp"], 403, json={"questions": 5})
    f.api("PUT", "/assessment-templates/nope", admin, 404, json={"questions": 5})
    f.api("PUT", "/assessment-templates/quick_check", admin, 422, json={"mix": {"easy": 0, "medium": 0, "hard": 0}})
    t = f.api("PUT", "/assessment-templates/quick_check", admin, 200, json={
        "questions": 5, "duration_minutes": 12, "mode": "proctored", "mix": {"easy": 1, "medium": 1, "hard": 0},
        "security": {"require_camera": True, "require_microphone": True, "tab_switch": "end_now", "snapshots": True}}).json()
    assert t["customised"] and t["questions"] == 5 and t["mode"] == "proctored" and t["security"]["tab_switch"] == "end_now"
    listed = {x["key"]: x for x in f.api("GET", "/assessment-templates", admin, 200).json()}
    assert listed["weekly_knowledge"]["duration_minutes"] == 12 and not listed["monthly_skill"]["customised"]

    out = f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": "quick_check", "name": "Edited template exam", "skill_ids": [o["linux"]["id"]],
        "user_ids": [o["emp"].id]}).json()
    a = db.get(Assessment, out["assessment_id"])
    sec = a.settings["security"]
    assert out["questions"] == 5 and a.mode == "proctored" and a.settings["duration_minutes"] == 12
    assert sec["require_camera"] and sec["require_microphone"] and sec["auto_submit"] is True
    assert sec["policy"]["tab_switch"] == ["submit"]

    # Per-exam override: warn only, no copy/paste block.
    out2 = f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": "quick_check", "name": "Override", "skill_ids": [o["linux"]["id"]], "user_ids": [o["tester"].id],
        "security": {"tab_switch": "warn_only", "block_copy_paste": False}}).json()
    s2 = db.get(Assessment, out2["assessment_id"]).settings["security"]
    assert s2["auto_submit"] is False and s2["block_copy_paste"] is False and s2["require_camera"] is True
    # Proctored with no devices is refused; normal mode never asks for devices.
    f.api("POST", "/assessments/quick-create", admin, 422, json={
        "template": "quick_check", "name": "No devices", "skill_ids": [o["linux"]["id"]], "user_ids": [o["emp"].id],
        "security": {"require_camera": False, "require_microphone": False}})
    out3 = f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": "quick_check", "name": "Normal", "skill_ids": [o["linux"]["id"]], "user_ids": [o["lead"].id],
        "mode": "normal", "unique_papers": False}).json()
    a3 = db.get(Assessment, out3["assessment_id"])
    assert a3.mode == "normal" and a3.settings["security"]["require_camera"] is False

    back = f.api("DELETE", "/assessment-templates/quick_check/customisation", admin, 200).json()
    assert not back["customised"] and back["questions"] == 10 and back["mode"] == "proctored"


def test_quick_create_never_counts_answer_key_holders(f, admin, db):
    o = _setup(f, admin, db)
    _bank(f, admin, o["linux"]["id"], 12)
    r = f.api("POST", "/assessments/quick-create", admin, 422, json={
        "template": "quick_check", "name": "Admins only", "skill_ids": [o["linux"]["id"]], "user_ids": [admin.id]})
    assert "answer keys" in r.json()["detail"]
    out = f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": "quick_check", "name": "Mixed", "skill_ids": [o["linux"]["id"]], "user_ids": [admin.id, o["emp"].id]}).json()
    assert out["people"] == 1 and out["excluded_answer_key_holders"] == 1


def test_custom_templates_create_select_edit_delete(f, admin, db):
    o = _setup(f, admin, db)
    _bank(f, admin, o["linux"]["id"], 12)
    f.api("POST", "/assessment-templates", o["emp"], 403, json={"name": "Mine"})
    f.api("POST", "/assessment-templates", admin, 404, json={"name": "Mine", "copy_from": "nope"})
    f.api("POST", "/assessment-templates", admin, 409, json={"name": "Weekly Knowledge Test"})  # name taken
    f.api("POST", "/assessment-templates", admin, 422, json={"name": "Bad skills", "skill_ids": [999999]})
    t = f.api("POST", "/assessment-templates", admin, 201, json={
        "name": "Linux weekly", "copy_from": "proctored_cert", "questions": 6, "skill_ids": [o["linux"]["id"]]}).json()
    assert t["key"].startswith("t") and not t["builtin"] and t["mode"] == "proctored"
    assert t["questions"] == 6 and t["skill_ids"] == [o["linux"]["id"]] and t["unique_papers"]
    listed = {x["key"]: x for x in f.api("GET", "/assessment-templates", admin, 200).json()}
    assert t["key"] in listed and listed["monthly_skill"]["builtin"]

    # Edit it: normal mode, 5 questions, 10 minutes.
    e = f.api("PUT", f"/assessment-templates/{t['key']}", admin, 200, json={
        "questions": 5, "duration_minutes": 10, "mode": "normal"}).json()
    assert e["questions"] == 5 and e["mode"] == "normal" and e["security"]["require_camera"] is False
    f.api("PUT", f"/assessment-templates/{t['key']}", admin, 409, json={"name": "Monthly Skill Assessment"})

    # Pick it with no skills: its default skills are used.
    out = f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": t["key"], "name": "From my template", "user_ids": [o["emp"].id]}).json()
    assert out["questions"] == 5 and all(r["skill_id"] == o["linux"]["id"] for r in out["blueprint"])
    a = db.get(Assessment, out["assessment_id"])
    assert a.mode == "normal" and a.settings["duration_minutes"] == 10
    # A template without default skills still needs skills.
    f.api("POST", "/assessments/quick-create", admin, 422, json={
        "template": "standard", "name": "No skills", "user_ids": [o["emp"].id]})

    # Built-in templates cannot be deleted; custom ones can, and cannot be "reset".
    f.api("DELETE", "/assessment-templates/standard", admin, 409)
    f.api("DELETE", f"/assessment-templates/{t['key']}/customisation", admin, 409)
    f.api("DELETE", f"/assessment-templates/{t['key']}", o["emp"], 403)
    # It was used, so deleting archives it (history kept); an unused copy is deleted outright.
    assert f.api("DELETE", f"/assessment-templates/{t['key']}", admin, 200).json()["result"] == "archived"
    archived = f.api("GET", "/assessment-templates?archived=true", admin, 200).json()
    assert [x["key"] for x in archived] == [t["key"]]
    f.api("POST", "/assessments/quick-create", admin, 409, json={
        "template": t["key"], "name": "From archived", "user_ids": [o["emp"].id]})
    c = f.api("POST", "/assessment-templates", admin, 201, json={"name": "Unused"}).json()
    assert f.api("DELETE", f"/assessment-templates/{c['key']}", admin, 200).json()["result"] == "deleted"
    f.api("GET", f"/assessment-templates/{c['key']}", admin, 404)
    assert t["key"] not in {x["key"] for x in f.api("GET", "/assessment-templates", admin, 200).json()}
    assert db.get(Assessment, out["assessment_id"]) is not None  # existing exams are unaffected


def test_versions_duplicate_personal_scope_and_exam_snapshot(f, admin, db):
    o = _setup(f, admin, db)
    _bank(f, admin, o["linux"]["id"], 12)
    mgr = f.user("am@test.local", "Exam Manager", roles=("assessment_manager",))
    t = f.api("POST", "/assessment-templates", admin, 201, json={"name": "Mine only", "scope": "personal", "questions": 4}).json()
    assert t["scope"] == "personal" and t["mine"] and t["version"] == 1
    f.api("PUT", f"/assessment-templates/{t['key']}", admin, 200, json={"questions": 5, "note": "five"})
    f.api("PUT", f"/assessment-templates/{t['key']}", admin, 200, json={"duration_minutes": 9})
    vs = f.api("GET", f"/assessment-templates/{t['key']}/versions", admin, 200).json()
    assert [v["version"] for v in vs] == [3, 2, 1] and vs[1]["note"] == "five"
    # An unchanged save does not add a version.
    assert f.api("PUT", f"/assessment-templates/{t['key']}", admin, 200, json={"duration_minutes": 9}).json()["version"] == 3

    out = f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": t["key"], "name": "Snap", "skill_ids": [o["linux"]["id"]], "user_ids": [o["emp"].id]}).json()
    a = db.get(Assessment, out["assessment_id"])
    assert a.settings["template"] == {"key": t["key"], "name": "Mine only", "version": 3, "scope": "personal"}
    # Editing the template later never changes the exam.
    f.api("PUT", f"/assessment-templates/{t['key']}", admin, 200, json={"duration_minutes": 50, "questions": 7})
    db.expire_all()
    a = db.get(Assessment, out["assessment_id"])
    assert a.settings["duration_minutes"] == 9 and sum(r["count"] for r in a.settings["blueprint"]) == 5
    use = f.api("GET", f"/assessment-templates/{t['key']}/usage", admin, 200).json()
    assert use[0]["assessment_id"] == a.id and use[0]["template_version"] == 3
    assert f.api("GET", f"/assessment-templates/{t['key']}", admin, 200).json()["usage_count"] == 1

    d = f.api("POST", "/assessment-templates/technical/duplicate", admin, 201, json={"scope": "organization"}).json()
    assert d["name"] == "Technical Assessment (copy)" and d["mode"] == "proctored" and d["scope"] == "organization"
    d2 = f.api("POST", "/assessment-templates/technical/duplicate", admin, 201, json={}).json()
    assert d2["name"] == "Technical Assessment (copy 2)" and d2["scope"] == "personal"
    assert {x["key"] for x in f.api("GET", "/assessment-templates?scope=organization", admin, 200).json()} == {d["key"]}
    assert {x["category"] for x in f.api("GET", "/assessment-templates?category=compliance", admin, 200).json()} == {"compliance"}
    assert [x["key"] for x in f.api("GET", "/assessment-templates?q=onboard", admin, 200).json()] == ["onboarding"]
    # Personal templates are invisible to other managers; organisation ones are shared.
    seen = {x["key"] for x in f.api("GET", "/assessment-templates", mgr, 200).json()}
    assert t["key"] not in seen and d2["key"] not in seen and d["key"] in seen
    f.api("GET", f"/assessment-templates/{t['key']}", mgr, 404)
    f.api("PUT", f"/assessment-templates/{t['key']}", mgr, 404, json={"questions": 2})
    f.api("DELETE", f"/assessment-templates/{t['key']}", mgr, 404)
    f.api("PUT", f"/assessment-templates/{d['key']}", mgr, 200, json={"questions": 6})


def test_question_types_and_recurring_schedules(f, admin, db):
    from app.models import AssessmentSchedule  # noqa: PLC0415
    o = _setup(f, admin, db)
    _bank(f, admin, o["linux"]["id"], 12)  # all "single"
    for i in range(4):
        f.question(admin, f"Scenario {i}", ["Do A", "Do B"], [0], skill_id=o["linux"]["id"], qtype="scenario")
    pool = f.api("GET", f"/assessment-templates/skill-pool?skill_ids={o['linux']['id']}&qtypes=scenario,situation", admin, 200).json()
    assert pool[0]["total"] == 4 and pool[0]["by_type"]["single"] == 12
    qs = f.api("GET", f"/assessment-templates/pool-questions?skill_ids={o['linux']['id']}&qtypes=scenario", admin, 200).json()
    assert len(qs) == 4 and all(q["qtype"] == "scenario" and "options" not in q for q in qs)
    # Scenario template (12 questions of scenario/situation type) with only 4 available: Questions needed.
    r = f.api("POST", "/assessments/quick-create", admin, 409, json={
        "template": "scenario", "name": "Scen", "skill_ids": [o["linux"]["id"]], "user_ids": [o["emp"].id]})
    assert "scenario" in r.json()["detail"]
    out = f.api("POST", "/assessments/quick-create", admin, 201, json={"mode": "normal", 
        "template": "scenario", "name": "Scen", "skill_ids": [o["linux"]["id"]], "user_ids": [o["emp"].id],
        "question_count": 3}).json()
    assert all(r["qtypes"] == ["scenario", "situation"] for r in out["blueprint"])
    clock.set_now(ist(2026, 12, 7, 10, 5))
    st = f.api("POST", f"/exams/{out['instance_id']}/start", o["emp"], 200).json()
    assert len(st["questions"]) == 3

    # Save as draft: nothing published or scheduled.
    d = f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": "weekly_knowledge", "name": "Draft one", "skill_ids": [o["linux"]["id"]], "user_ids": [o["tester"].id],
        "publish_mode": "draft"}).json()
    assert d["status"] == "draft" and d["instance_id"] is None and db.get(Assessment, d["assessment_id"]).status == "draft"
    # Schedule needs a date; closing must be after opening and long enough for the exam.
    base = {"template": "weekly_knowledge", "name": "Sched", "skill_ids": [o["linux"]["id"]], "user_ids": [o["tester"].id],
            "unique_papers": False}
    f.api("POST", "/assessments/quick-create", admin, 422, json={**base, "publish_mode": "schedule"})
    f.api("POST", "/assessments/quick-create", admin, 422, json={**base, "publish_mode": "schedule",
                                                                 "opens_at": "2027-01-10T10:00", "closes_at": "2027-01-10T09:00"})
    f.api("POST", "/assessments/quick-create", admin, 422, json={**base, "publish_mode": "schedule",
                                                                 "opens_at": "2027-01-10T10:00", "closes_at": "2027-01-10T10:05"})
    m = f.api("POST", "/assessments/quick-create", admin, 201, json={
        **base, "name": "Twice monthly", "publish_mode": "schedule", "opens_at": "2027-01-15T10:00",
        "closes_at": "2027-01-15T12:00", "recurrence": "monthly_15_30", "reminders_minutes": [60]}).json()
    sch = db.scalar(select(AssessmentSchedule).where(AssessmentSchedule.assessment_id == m["assessment_id"]))
    assert sch.frequency == "monthly" and sch.rule["month_days"] == [15, 30] and sch.rule["window_minutes"] == 120
    from app.services.scheduler import occurrence_dates  # noqa: PLC0415
    from datetime import date  # noqa: PLC0415
    feb = occurrence_dates("monthly", sch.rule, date(2027, 2, 1), date(2027, 2, 28))
    assert feb == [date(2027, 2, 15), date(2027, 2, 28)]  # the 30th falls on 28 February
    assert db.get(Assessment, m["assessment_id"]).settings["reminders_minutes"] == [60]
    w = f.api("POST", "/assessments/quick-create", admin, 201, json={
        **base, "name": "Weekly", "publish_mode": "schedule", "opens_at": "2027-01-11T09:30", "recurrence": "weekly",
        "window_hours": 24}).json()
    sw = db.scalar(select(AssessmentSchedule).where(AssessmentSchedule.assessment_id == w["assessment_id"]))
    assert sw.frequency == "weekly" and sw.rule["weekdays"] == [0] and sw.rule["times"] == ["09:30"]


def test_audience_count_leaves_out_answer_key_holders(f, admin, db):
    o = _setup(f, admin, db)
    out = f.api("GET", f"/assessment-templates/audience?department_ids={o['devops']['id']}", admin, 200).json()
    assert out["people"] == 2 and out["excluded_answer_key_holders"] == 0  # lead + emp
    out = f.api("GET", f"/assessment-templates/audience?user_ids={admin.id},{o['tester'].id}", admin, 200).json()
    assert out == {"people": 1, "excluded_answer_key_holders": 1}
    assert f.api("GET", "/assessment-templates/audience", admin, 200).json()["people"] == 0
    f.api("GET", "/assessment-templates/audience?user_ids=1", o["emp"], 403)


def test_two_first_visits_at_once_do_not_show_a_conflict(f, admin, db, monkeypatch):
    """The one-time setup writes marker rows. A second request doing the same at that moment used to answer 409."""
    from sqlalchemy.exc import IntegrityError
    from app.modules.assessments import templates
    real = templates._upgrade_normal_default
    calls = []

    def beaten(session):
        calls.append(1)
        if len(calls) == 1:   # the other request committed its marker first
            raise IntegrityError("INSERT INTO system_settings", {}, Exception("duplicate key"))
        return real(session)
    monkeypatch.setattr(templates, "_upgrade_normal_default", beaten)
    out = f.api("GET", "/assessment-templates", admin, 200).json()
    assert {t["key"] for t in out} >= {"custom", "technical"} and len(calls) == 2

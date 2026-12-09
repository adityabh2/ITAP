"""Publication time, derived lifecycle states, module-wise results and adaptive planning (spec §6, §10, §16, §17)."""
import pytest
from sqlalchemy import select

from app.core import clock
from app.models import (AssessmentInstance, EmailNotificationJob, EmailTemplate, Notification, Question, Skill,
                        WorkModule)
from app.modules.notifications.service import render
from app.workers import worker

from .conftest import ist


@pytest.fixture()
def setup(f, admin):
    emp = f.user("emp@test.local", "Employee One")
    q1 = f.question(admin, "Secret question about invoices", ["A", "B", "C"], [0], marks=2)
    q2 = f.question(admin, "Hidden question about refunds", ["W", "X"], [1], marks=1)
    return {"emp": emp, "qids": [q1["id"], q2["id"]]}


def _assessment(f, admin, setup, **settings):
    s = {"duration_minutes": 15, "question_ids": setup["qids"], "shuffle_questions": False, "shuffle_options": False,
         "reminders_minutes": [60], **settings}
    a = f.api("POST", "/assessments", admin, 201, json={"name": "Weekly check", "kind": "onboarding", "settings": s,
                                                        "targets": {"user_ids": [setup["emp"].id]}}).json()
    assert a["lifecycle"] == "draft"
    f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
    return a


def _schedule(f, admin, aid, once_at="2026-12-07T18:00", publish_at="2026-12-07T16:00", window=60):
    rule = {"once_at": once_at, "window_minutes": window}
    if publish_at:
        rule["publish_at"] = publish_at
    f.api("POST", f"/assessments/{aid}/schedules", admin, 201,
          json={"frequency": "once", "rule": rule, "timezone": "Asia/Kolkata"})
    return f.api("GET", f"/instances?assessment_id={aid}", admin, 200).json()[-1]


def _emp_messages(db, uid):
    db.expire_all()
    return (list(db.scalars(select(Notification).where(Notification.user_id == uid))),
            list(db.scalars(select(EmailNotificationJob).where(EmailNotificationJob.user_id == uid))))


def test_instance_invisible_until_published_then_announced(f, admin, setup, db):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    a = _assessment(f, admin, setup)
    inst = _schedule(f, admin, a["id"])
    emp = setup["emp"]
    assert inst["publish_at"] == ist(2026, 12, 7, 16, 0).isoformat()
    assert inst["is_published"] is False and inst["published_at"] is None and inst["lifecycle"] == "scheduled"
    assert inst["assigned"] == 1  # assignments exist for planning, but nobody is told
    assert f.api("GET", f"/assessments/{a['id']}", admin, 200).json()["lifecycle"] == "scheduled"

    # Before publication: not listed, no briefing, no start, no notification or e-mail.
    clock.set_now(ist(2026, 12, 7, 15, 59, 59))
    worker.tick(db, slow=True)
    assert f.api("GET", "/my/assessments", emp, 200).json()["items"] == []
    f.api("GET", f"/exams/{inst['id']}/briefing", emp, 403)
    f.api("POST", f"/exams/{inst['id']}/start", emp, 403)
    notes, mails = _emp_messages(db, emp.id)
    assert notes == [] and mails == []

    # At the publish time the worker publishes and announces it.
    clock.set_now(ist(2026, 12, 7, 16, 0))
    out = worker.tick(db, slow=False)
    assert out["publish_instances"] == 1
    db.expire_all()
    row = db.get(AssessmentInstance, inst["id"])
    assert clock.aware(row.published_at) == ist(2026, 12, 7, 16, 0)
    notes, mails = _emp_messages(db, emp.id)
    assert [n.title for n in notes] == ["Assessment published: Weekly check"]
    published = [m for m in mails if m.template_code == "assessment_published"]
    assert len(published) == 1
    assert sorted(m.template_code for m in mails) == ["assessment_published", "assessment_reminder"]
    tpl = db.scalar(select(EmailTemplate).where(EmailTemplate.code == "assessment_published"))
    body = render(tpl.subject, published[0].context) + "\n" + render(tpl.body, published[0].context)
    for expected in ("Weekly check", "Employee One", "07 Dec 2026, 06:00 PM", "07 Dec 2026, 07:00 PM", "15 minutes",
                     "Normal", "/my/exams"):
        assert expected in body
    for secret in ("Secret question", "Hidden question", "invoices", "refunds"):
        assert secret not in body and secret not in str(published[0].context)
    # Idempotent: another tick sends nothing new.
    worker.tick(db, slow=True)
    assert len(_emp_messages(db, emp.id)[1]) == 2

    items = f.api("GET", "/my/assessments", emp, 200).json()["items"]
    assert [i["instance_id"] for i in items] == [inst["id"]] and items[0]["phase"] == "upcoming"
    f.api("GET", f"/exams/{inst['id']}/briefing", emp, 200)
    assert f.api("GET", f"/instances/{inst['id']}", admin, 200).json()["lifecycle"] == "published"
    assert f.api("GET", f"/assessments/{a['id']}", admin, 200).json()["lifecycle"] == "published"

    clock.set_now(ist(2026, 12, 7, 18, 0))
    assert f.api("GET", f"/instances/{inst['id']}", admin, 200).json()["lifecycle"] == "active"
    assert f.api("GET", f"/assessments/{a['id']}", admin, 200).json()["lifecycle"] == "active"
    f.api("POST", f"/exams/{inst['id']}/start", emp, 200)

    clock.set_now(ist(2026, 12, 7, 19, 1))
    worker.tick(db, slow=False)
    assert f.api("GET", f"/instances/{inst['id']}", admin, 200).json()["lifecycle"] == "completed"
    assert f.api("GET", f"/assessments/{a['id']}", admin, 200).json()["lifecycle"] == "completed"
    f.api("POST", f"/assessments/{a['id']}/archive", admin, 200)
    assert f.api("GET", f"/instances/{inst['id']}", admin, 200).json()["lifecycle"] == "archived"
    assert f.api("GET", f"/assessments/{a['id']}", admin, 200).json()["lifecycle"] == "archived"


def test_default_publish_is_immediate_and_publish_now(f, admin, setup, db):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    a = _assessment(f, admin, setup)
    inst = _schedule(f, admin, a["id"], publish_at=None)
    assert inst["is_published"] is True and inst["publish_at"] == ist(2026, 12, 7, 10, 0).isoformat()
    assert len(f.api("GET", "/my/assessments", setup["emp"], 200).json()["items"]) == 1

    b = _assessment(f, admin, setup)
    inst2 = _schedule(f, admin, b["id"], once_at="2026-12-08T18:00", publish_at="2026-12-08T09:00")
    assert inst2["lifecycle"] == "scheduled"
    out = f.api("POST", f"/instances/{inst2['id']}/publish-now", admin, 200).json()
    assert out["is_published"] and out["lifecycle"] == "published"
    assert db.scalar(select(EmailNotificationJob).where(EmailNotificationJob.dedupe_key == f"email:assign:{inst2['id']}:{setup['emp'].id}"))
    f.api("POST", f"/instances/{inst2['id']}/publish-now", admin, 409)


def test_publish_time_validation_and_reschedule(f, admin, setup):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    a = _assessment(f, admin, setup)
    r = f.api("POST", f"/assessments/{a['id']}/schedules", admin, 422,
              json={"frequency": "once", "rule": {"once_at": "2026-12-07T18:00", "publish_at": "2026-12-07T18:01",
                                                  "window_minutes": 60}})
    assert "on or before the opening" in r.text
    f.api("POST", f"/assessments/{a['id']}/schedules", admin, 422,
          json={"frequency": "daily", "rule": {"start_date": "2026-12-08", "times": ["10:00"], "window_minutes": 60,
                                               "publish_at": "2026-12-08T09:00"}})
    f.api("POST", f"/assessments/{a['id']}/schedules", admin, 422,
          json={"frequency": "daily", "rule": {"start_date": "2026-12-08", "times": ["10:00"], "window_minutes": 60,
                                               "publish_lead_minutes": -5}})
    # Recurring: published a fixed lead before each opening.
    f.api("POST", f"/assessments/{a['id']}/schedules", admin, 201,
          json={"frequency": "daily", "rule": {"start_date": "2026-12-08", "end_date": "2026-12-09", "times": ["10:00"],
                                               "window_minutes": 60, "publish_lead_minutes": 120},
                "timezone": "Asia/Kolkata"})
    insts = [i for i in f.api("GET", f"/instances?assessment_id={a['id']}", admin, 200).json()]
    assert [i["publish_at"] for i in insts] == [ist(2026, 12, 8, 8, 0).isoformat(), ist(2026, 12, 9, 8, 0).isoformat()]
    assert all(i["lifecycle"] == "scheduled" for i in insts)
    # Reschedule: publish time must not be after opening; publishing later than now is fine while unpublished.
    body = {"opens_at": ist(2026, 12, 8, 12, 0).isoformat(), "closes_at": ist(2026, 12, 8, 13, 0).isoformat()}
    f.api("POST", f"/instances/{insts[0]['id']}/reschedule", admin, 422,
          json={**body, "publish_at": ist(2026, 12, 8, 12, 30).isoformat()})
    out = f.api("POST", f"/instances/{insts[0]['id']}/reschedule", admin, 200,
                json={**body, "publish_at": ist(2026, 12, 8, 11, 0).isoformat()}).json()
    assert out["publish_at"] == ist(2026, 12, 8, 11, 0).isoformat() and not out["is_published"]


def test_kinds_and_validation_and_cancelled_states(f, admin, setup, db):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    for kind in ("daily", "weekly", "monthly", "technical", "department", "individual", "onboarding", "skill",
                 "training", "custom", "one_time"):
        f.api("POST", "/assessments", admin, 201, json={"name": f"K {kind}", "kind": kind,
                                                        "settings": {"question_ids": setup["qids"]}})
    f.api("POST", "/assessments", admin, 422, json={"name": "Bad", "kind": "quarterly"})
    # A blueprint the pool cannot fill: validation fails and is recorded.
    a = f.api("POST", "/assessments", admin, 201, json={"name": "Too big", "settings": {"blueprint": [{"count": 9}]},
                                                        "targets": {"user_ids": [setup["emp"].id]}}).json()
    f.api("POST", f"/assessments/{a['id']}/validate", admin, 409)
    got = f.api("GET", f"/assessments/{a['id']}", admin, 200).json()
    assert got["lifecycle"] == "validation" and got["validation"]["ok"] is False
    f.api("POST", f"/assessments/{a['id']}/publish", admin, 409)
    f.api("PUT", f"/assessments/{a['id']}", admin, 200, json={"name": "Too big", "settings": {"blueprint": [{"count": 2}]},
                                                             "targets": {"user_ids": [setup["emp"].id]}})
    assert f.api("GET", f"/assessments/{a['id']}", admin, 200).json()["lifecycle"] == "draft"
    ok = f.api("POST", f"/assessments/{a['id']}/validate", admin, 200).json()
    assert ok["ok"] is True and ok["lifecycle"] == "draft"
    # Cancelled.
    b = _assessment(f, admin, setup)
    inst = _schedule(f, admin, b["id"])
    f.api("POST", f"/instances/{inst['id']}/cancel", admin, 200)
    assert f.api("GET", f"/instances/{inst['id']}", admin, 200).json()["lifecycle"] == "cancelled"
    assert f.api("GET", f"/assessments/{b['id']}", admin, 200).json()["lifecycle"] == "cancelled"
    # Nobody was told about the unpublished session, so nobody is told it was cancelled.
    assert _emp_messages(db, setup["emp"].id) == ([], [])


# ---------------------------------------------------------------- module-wise results (spec §16)

def test_module_wise_percentages_use_marks_not_counts(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 17, 0))
    emp = f.user("mod@test.local", "Module Person")
    billing = WorkModule(user_id=emp.id, name="Billing", status="active")
    search = WorkModule(user_id=emp.id, name="Search", status="active")
    db.add_all([billing, search])
    db.commit()
    q1 = f.question(admin, "Big billing question", ["A", "B"], [0], marks=3)
    q2 = f.question(admin, "Small billing question", ["A", "B"], [0], marks=1)
    q3 = f.question(admin, "Search question", ["A", "B"], [0], marks=2)
    for q, m in ((q1, billing), (q2, billing), (q3, search)):
        db.get(Question, q["id"]).module_id = m.id
    db.commit()
    a = f.assessment(admin, [q1["id"], q2["id"], q3["id"]], [emp.id])
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    st = f.api("POST", f"/exams/{inst['id']}/start", emp, 200).json()
    hdr = {"X-Exam-Session": st["session_token"]}
    picks = {0: 0, 1: 1, 2: 1}  # q1 right (3 marks), q2 wrong, q3 wrong
    for pos, idx in picks.items():
        q = st["questions"][pos]
        f.api("PUT", f"/attempts/{st['attempt']['id']}/answers", emp, 200, headers=hdr,
              json={"attempt_question_id": q["id"], "selected_option_ids": [q["options"][idx]["id"]]})
    f.api("POST", f"/attempts/{st['attempt']['id']}/submit", emp, 200, headers=hdr)
    res = f.api("GET", f"/my/results/{st['attempt']['id']}", emp, 200).json()
    assert res["score"] == 3 and res["max_score"] == 6
    assert res["percentage"] == 50.0  # 3/6 marks, not 1/3 questions
    mods = {m["name"]: m for m in res["module_breakdown"]}
    assert mods["Billing"]["percentage"] == 75.0 and mods["Billing"]["earned"] == 3 and mods["Billing"]["max"] == 4
    assert mods["Search"]["percentage"] == 0.0 and mods["Search"]["questions"] == 1
    review = f.api("GET", f"/attempts/{st['attempt']['id']}/review", admin, 200).json()
    assert {m["name"]: m["percentage"] for m in review["module_breakdown"]} == {"Billing": 75.0, "Search": 0.0}


# ---------------------------------------------------------------- adaptive planning (spec §17)

def test_adaptive_plan_shifts_toward_weak_skill_and_keeps_totals(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 17, 0))
    emps = [f.user(f"ad{i}@test.local", f"Adaptive {i}") for i in range(2)]
    strong, weak = Skill(name="Strong skill"), Skill(name="Weak skill")
    db.add_all([strong, weak])
    db.commit()
    s_ids = [f.question(admin, f"strong topic {i} alpha{i}", ["A", "B"], [0], skill_id=strong.id, difficulty="easy")["id"]
             for i in range(6)]
    w_ids = [f.question(admin, f"weak topic {i} beta{i}", ["A", "B"], [0], skill_id=weak.id, difficulty="easy")["id"]
             for i in range(6)]
    # History: both employees ace the strong skill and fail the weak one.
    hist = f.assessment(admin, s_ids[:3] + w_ids[:3], [e.id for e in emps])
    inst = f.schedule_once(admin, hist["id"], "2026-12-07T18:00", 60)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    for e in emps:
        st = f.api("POST", f"/exams/{inst['id']}/start", e, 200).json()
        for q in st["questions"]:
            right = q["title"].startswith("strong")
            f.api("PUT", f"/attempts/{st['attempt']['id']}/answers", e, 200, headers={"X-Exam-Session": st["session_token"]},
                  json={"attempt_question_id": q["id"], "selected_option_ids": [q["options"][0 if right else 1]["id"]]})
        f.api("POST", f"/attempts/{st['attempt']['id']}/submit", e, 200, headers={"X-Exam-Session": st["session_token"]})

    blueprint = [{"skill_id": strong.id, "difficulty": "easy", "count": 4},
                 {"skill_id": weak.id, "difficulty": "easy", "count": 1}]
    a = f.api("POST", "/assessments", admin, 201, json={
        "name": "Adaptive", "settings": {"blueprint": blueprint, "reminders_minutes": []},
        "targets": {"user_ids": [e.id for e in emps]}}).json()
    f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
    plan = f.api("GET", f"/assessments/{a['id']}/adaptive-plan?max_shift=2", admin, 200).json()
    prof = plan["profile"]
    assert [x["name"] for x in prof["skills"]["weak"]] == ["Weak skill"]
    assert prof["skills"]["weak"][0]["questions"] == 6 and prof["skills"]["weak"][0]["employees"] == 2
    assert [x["name"] for x in prof["skills"]["strong"]] == ["Strong skill"]
    rec = {r["skill_id"]: r["count"] for r in plan["recommended_blueprint"]}
    assert rec == {strong.id: 2, weak.id: 3} and len(plan["shifts"]) == 2
    c = plan["checks"]
    assert c["total_questions"] == {"before": 5, "after": 5}
    assert c["difficulty_mix"]["before"] == c["difficulty_mix"]["after"] == {"easy": 5}
    assert c["marks_per_paper"] == {"before": 5.0, "after": 5.0} and c["equal_for_all_employees"] and c["ok"]
    assert plan["applicable"] is True
    # Read-only until applied.
    assert f.api("GET", f"/assessments/{a['id']}", admin, 200).json()["settings"]["blueprint"] == blueprint
    # Changing totals is refused; the reviewed plan applies as a new version.
    f.api("POST", f"/assessments/{a['id']}/adaptive-plan/apply", admin, 422,
          json={"blueprint": [{**plan["recommended_blueprint"][0], "count": 9}]})
    f.api("POST", f"/assessments/{a['id']}/adaptive-plan/apply", admin, 409,
          json={"blueprint": plan["recommended_blueprint"], "based_on_blueprint": []})
    out = f.api("POST", f"/assessments/{a['id']}/adaptive-plan/apply", admin, 200,
                json={"blueprint": plan["recommended_blueprint"], "based_on_blueprint": plan["current_blueprint"]}).json()
    assert out["published"] is True and out["assessment"]["published_version"] == 2
    one = f.api("GET", f"/adaptive/employees/{emps[0].id}", admin, 200).json()
    assert one["skills"]["weak"][0]["name"] == "Weak skill" and one["attempts"] == 1
    f.api("GET", f"/adaptive/employees/{emps[0].id}", emps[1], 403)

"""Fortnightly module exam: 15th/30th schedule, settings, enrolment, skills, per-person never-repeat, AI / no-AI supply."""
import itertools
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.core.config import settings as app_settings
from app.integrations.ai import question_ai
from app.models import (Assessment, AssessmentAssignment, AssessmentInstance, AssessmentSchedule, AssessmentVersion,
                        Department, EmployeeSkillProfile, ModuleAssignment, Notification, Organization, Question,
                        QuestionOption, Skill, User)
from app.modules.module_exams import service as mx
from app.modules.skills import service as skill_svc
from app.services import scheduler

from .conftest import ist


@pytest.fixture(autouse=True)
def no_ai(monkeypatch):
    monkeypatch.setattr(app_settings, "anthropic_api_key", "")


@pytest.fixture()
def org(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 17, 0))
    org_id = db.scalar(select(Organization.id))
    dept = Department(organization_id=org_id, name="Billing")
    skill = Skill(name="Billing systems")
    db.add_all([dept, skill])
    db.commit()
    emps = [f.user(f"{n.split()[0].lower()}@test.local", n, department_id=dept.id)
            for n in ("Priya Raman", "Raj Kumar", "Sara Iyer")]
    return SimpleNamespace(dept=dept, skill=skill, emps=emps, admin=admin)


_seq = itertools.count(1)


def _module(f, actor, user, name, topics=("Invoices",), expect=201, **kw):
    return f.api("POST", "/modules", actor, expect, json={"name": name, "topics": list(topics), "user_id": user.id,
                                                          **kw}).json()


def _write(f, actor, mid, n=1, approve=True, expect=201):
    out = []
    for _ in range(n):
        i = next(_seq)
        out.append(f.api("POST", f"/module-exams/modules/{mid}/questions", actor, expect, json={
            "qtype": "single", "title": f"Module question number {i} about item{i}?", "difficulty": "medium",
            "options": [{"text": f"answer {i} {k}", "is_correct": k == 0} for k in range(4)],
            "approve": approve}).json())
    return out


def _enable(f, admin, expect=200, **kw):
    body = {"enabled": True, "questions_per_exam": 3, "time": "10:00", "duration_minutes": 20, **kw}
    return f.api("PUT", "/module-exams/settings", admin, expect, json=body).json()


def _instances(db, sched_id):
    db.expire_all()
    return list(db.scalars(select(AssessmentInstance).where(AssessmentInstance.schedule_id == sched_id,
                                                            AssessmentInstance.status != "cancelled")
                           .order_by(AssessmentInstance.opens_at)))


def _assigned(db, inst_id):
    db.expire_all()
    return set(db.scalars(select(AssessmentAssignment.user_id).where(AssessmentAssignment.instance_id == inst_id,
                                                                     AssessmentAssignment.status != "cancelled")))


# ---------------------------------------------------------------- 15th and 30th

@pytest.mark.parametrize("year,month,expected", [
    (2027, 1, [15, 30]), (2027, 2, [15, 28]), (2028, 2, [15, 29]), (2027, 4, [15, 30]),
    (2027, 3, [15, 30]), (2027, 5, [15, 30]), (2027, 12, [15, 30])])
def test_twice_monthly_dates(year, month, expected):
    last = 29 if (year, month) == (2028, 2) else 28 if month == 2 else 30 if month in (4, 6, 9, 11) else 31
    d = scheduler.occurrence_dates("monthly", {"month_days": [15, 30], "start_date": f"{year}-01-01"},
                                   date(year, month, 1), date(year, month, last))
    assert d == [date(year, month, x) for x in expected]


def test_month_days_beyond_length_never_duplicate():
    year = scheduler.occurrence_dates("monthly", {"month_days": [15, 30], "start_date": "2027-01-01"},
                                      date(2027, 1, 1), date(2027, 12, 31))
    assert len(year) == 24 and len(set(year)) == 24
    assert scheduler.occurrence_dates("monthly", {"month_days": [28, 30], "start_date": "2027-02-01"},
                                      date(2027, 2, 1), date(2027, 2, 28)) == [date(2027, 2, 28)]
    assert scheduler.occurrence_dates("monthly", {"month_days": [31], "start_date": "2027-04-01"},
                                      date(2027, 4, 1), date(2027, 4, 30)) == [date(2027, 4, 30)]


# ---------------------------------------------------------------- settings + idempotent creation

def test_settings_permissions_and_idempotent_creation(f, org, db):
    admin, emp = org.admin, org.emps[0]
    s = f.api("GET", "/module-exams/settings", admin, 200).json()
    assert s["enabled"] is False and s["questions_per_exam"] == 10 and s["time"] == "10:00"
    assert s["duration_minutes"] == 20 and s["effective_window_minutes"] == 14 * 60 and s["ai_available"] is False
    assert [x["date"] for x in s["next_exams"]] == ["2026-12-15", "2026-12-30"]
    for method, path in (("GET", "/module-exams/settings"), ("PUT", "/module-exams/settings"),
                         ("GET", "/module-exams/overview"), ("POST", "/module-exams/supply")):
        f.api(method, path, emp, 403, json={} if method == "PUT" else None)
    f.api("PUT", "/module-exams/settings", admin, 422, json={"enabled": True, "time": "25:00"})
    f.api("PUT", "/module-exams/settings", admin, 422, json={"enabled": True, "window_minutes": 15,
                                                             "duration_minutes": 20})

    out = _enable(f, admin)
    a = db.get(Assessment, out["assessment_id"])
    assert a.name == "Fortnightly module exam" and a.status == "published" and a.targets == {"module_owners": True}
    assert a.settings["paper_mode"] == "unique" and a.settings["never_repeat"] is True
    assert a.settings["blueprint"] == [{"scope": "own_modules", "count": 3}]
    sched = db.get(AssessmentSchedule, out["schedule_id"])
    assert sched.frequency == "monthly" and sched.rule["month_days"] == [15, 30] and sched.rule["times"] == ["10:00"]
    assert sched.rule["window_minutes"] == 14 * 60
    counts = lambda: (db.scalar(select(func.count()).select_from(Assessment)),  # noqa: E731
                      db.scalar(select(func.count()).select_from(AssessmentSchedule)),
                      db.scalar(select(func.count()).select_from(AssessmentVersion)),
                      db.scalar(select(func.count()).select_from(AssessmentInstance)))
    before = counts()
    again = _enable(f, admin)
    assert (again["assessment_id"], again["schedule_id"]) == (out["assessment_id"], out["schedule_id"])
    assert counts() == before
    insts = _instances(db, sched.id)
    assert [clock.aware(i.opens_at) for i in insts] == [ist(2026, 12, 15, 10, 0)]

    # A new question count is a new version; a new time moves the coming sessions.
    _enable(f, admin, questions_per_exam=4, time="11:30")
    db.expire_all()
    assert db.get(Assessment, out["assessment_id"]).settings["blueprint"][0]["count"] == 4
    assert [clock.aware(i.opens_at) for i in _instances(db, sched.id)] == [ist(2026, 12, 15, 11, 30)]
    # Pausing cancels the coming sessions.
    f.api("PUT", "/module-exams/settings", admin, 200, json={"enabled": False})
    db.expire_all()
    assert db.get(AssessmentSchedule, sched.id).is_active is False and _instances(db, sched.id) == []


# ---------------------------------------------------------------- enrolment, assignment, skills, pause

def test_enrolment_assignment_skills_and_idempotency(f, org, db):
    admin, (priya, raj, sara) = org.admin, org.emps
    out = _enable(f, admin)
    m = _module(f, admin, priya, "Billing API", skill_names=["billing systems", "Refund rules"])
    assert {s["name"] for s in m["skills"]} == {"Billing systems", "Refund rules"}
    assert db.scalar(select(func.count()).select_from(Skill)) == 2  # matched case-insensitively, one created
    inst = _instances(db, out["schedule_id"])[0]
    assert _assigned(db, inst.id) == {priya.id}

    body = {"target_type": "user", "target_ids": [raj.id]}
    f.api("POST", f"/modules/{m['id']}/assignments", admin, 201, json=body)
    f.api("POST", f"/modules/{m['id']}/assignments", admin, 201, json=body)  # again: nothing duplicated
    assert db.scalar(select(func.count()).select_from(ModuleAssignment)) == 1
    assert _assigned(db, inst.id) == {priya.id, raj.id}
    assert db.scalar(select(func.count()).select_from(AssessmentAssignment)
                     .where(AssessmentAssignment.instance_id == inst.id)) == 2

    rows = {r["skill"]: r for r in skill_svc.skill_matrix(db, raj.id, recommend=False)}
    assert set(rows) == {"Billing systems", "Refund rules"}
    for r in rows.values():  # assigned, never a proficiency
        assert r["assigned"] and r["assigned_via"] == ["Billing API"]
        assert r["current_level"] is None and r["assessment_average"] is None and r["required_level"] is None
    assert db.scalar(select(func.count()).select_from(EmployeeSkillProfile)) == 0
    assert skill_svc.skill_matrix(db, sara.id, recommend=False) == []

    # Paused module: no exam for people enrolled only through it; resuming brings them back.
    f.api("POST", f"/modules/{m['id']}/pause", priya, 403)
    f.api("POST", f"/modules/{m['id']}/pause", admin, 200)
    assert _assigned(db, inst.id) == set()
    assert skill_svc.skill_matrix(db, raj.id, recommend=False) == []
    f.api("POST", f"/modules/{m['id']}/resume", admin, 200)
    assert _assigned(db, inst.id) == {priya.id, raj.id}

    # A deactivated employee leaves the sessions that have not started.
    db.get(User, raj.id).status = "inactive"
    db.commit()
    scheduler.run_scheduler(db)
    assert _assigned(db, inst.id) == {priya.id}


# ---------------------------------------------------------------- unique, never repeated, resume after approval

def _papers(f, admin, inst_id, users):
    return {u.id: {x["question_id"] for x in f.api("GET", f"/instances/{inst_id}/allocation/papers/{u.id}",
                                                       admin, 200).json()} for u in users}


def test_three_people_three_sessions_unique_and_never_repeated(f, org, db):
    admin, emps = org.admin, org.emps
    priya, raj, sara = emps
    shared = _module(f, admin, priya, "Billing API")
    _write(f, admin, shared["id"], 12)
    f.api("POST", f"/modules/{shared['id']}/assignments", admin, 201, json={"target_type": "user",
                                                                            "target_ids": [raj.id]})
    sara_mod = _module(f, admin, sara, "Reports")
    _write(f, admin, sara_mod["id"], 6)  # enough for two sessions only
    out = _enable(f, admin)

    received: dict[int, set[int]] = {u.id: set() for u in emps}
    days = [(2026, 12, 15), (2026, 12, 30), (2027, 1, 15)]
    for n, day in enumerate(days):
        when = ist(*day, 10, 5)
        clock.set_now(ist(*day, 9, 0))
        scheduler.run_scheduler(db)
        inst = next(i for i in _instances(db, out["schedule_id"]) if clock.aware(i.opens_at) == ist(*day, 10, 0))
        papers = _papers(f, admin, inst.id, emps)
        if n == 2:  # Sara's module is used up: no paper, never a reused question, people are told
            assert papers[sara.id] == set()
            assert mx.supply_job(db) == 1 and mx.supply_job(db) == 0  # once per day
            ov = f.api("GET", "/module-exams/overview", admin, 200).json()
            row = next(p for p in ov["people"] if p["user_id"] == sara.id)
            assert row["status"] == "short" and ov["short_label"] == "Questions needed — AI is not configured."
            assert db.scalar(select(Notification.id).where(Notification.user_id == sara.id,
                                                           Notification.title.like("Questions needed%")))
            # Approving more questions resumes scheduling on the next run.
            _write(f, admin, sara_mod["id"], 3)
            scheduler.run_scheduler(db)
            papers = _papers(f, admin, inst.id, emps)
        all_ids = [q for p in papers.values() for q in p]
        assert all(len(p) == 3 for p in papers.values())
        assert len(all_ids) == len(set(all_ids)) == 9  # Q(A) ∩ Q(B) = ∅ within the session
        db.expire_all()
        for uid, p in papers.items():
            assert not (p & received[uid])  # never a question this person already received
            mods = {db.get(Question, q).module_id for q in p}
            assert mods == ({sara_mod["id"]} if uid == sara.id else {shared["id"]})
            received[uid] |= p
        clock.set_now(when)
        for u in emps:
            f.api("POST", f"/exams/{inst.id}/device-check", u, 200, json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
            st = f.api("POST", f"/exams/{inst.id}/start", u, 200).json()
            assert len(st["questions"]) == 3


def test_reordered_options_are_not_a_new_question(f, org, db):
    admin, priya = org.admin, org.emps[0]
    m = _module(f, admin, priya, "Billing API")
    q = _write(f, admin, m["id"], 1)[0]
    opts = [o["text"] for o in q["options"]]
    body = {"qtype": "single", "title": q["title"], "difficulty": "medium", "approve": True,
            "options": [{"text": t, "is_correct": t == opts[0]} for t in reversed(opts)]}
    r = f.api("POST", f"/module-exams/modules/{m['id']}/questions", admin, 409, json=body).json()
    assert "already exists" in r["detail"]


# ---------------------------------------------------------------- AI and no-AI supply

def _ai_items(n, start):
    return [{"qtype": "single", "difficulty": "medium", "title": f"AI question {start + i} on invoices?",
             "scenario": "", "explanation": "Because.", "source_material": "", "source_excerpt": "",
             "options": [{"text": f"ai {start + i} opt {k}", "is_correct": k == 1} for k in range(4)]}
            for i in range(n)]


def test_ai_supply_generates_reviews_and_approves(f, org, db, monkeypatch):
    admin, priya = org.admin, org.emps[0]
    calls = {"gen": 0, "review": []}

    def gen(ctx, difficulties):
        calls["gen"] += 1
        return _ai_items(len(difficulties), 100 * calls["gen"])

    def review(context, questions):
        calls["review"].append(len(questions))
        return [{"index": i, "passed": i % 3 != 0, "reason": "ok" if i % 3 else "Two options are correct"}
                for i in range(len(questions))]

    monkeypatch.setattr(question_ai, "ai_available", lambda: True)
    monkeypatch.setattr(question_ai, "generate_items", gen)
    monkeypatch.setattr(question_ai, "ai_review", review)
    _enable(f, admin, ai_auto_approve=True)
    m = _module(f, admin, priya, "Billing API", skill_id=org.skill.id)
    db.expire_all()
    qs = list(db.scalars(select(Question).where(Question.module_id == m["id"])))
    assert len(qs) == 6 and {q.source for q in qs} == {"ai"} and calls["review"] == [6]
    assert {q.skill_id for q in qs} == {org.skill.id}  # questions carry the module's skill
    active = [q for q in qs if q.status == "active"]
    drafts = [q for q in qs if q.status == "draft"]
    assert len(active) == 4 and len(drafts) == 2
    assert all(q.source_ref["ai_review"]["passed"] is False for q in drafts)
    assert db.scalar(select(Notification.id).where(Notification.title == "Approve questions for Billing API"))

    # Idempotent: the waiting AI drafts count, so a second run generates nothing new.
    f.api("POST", "/module-exams/supply", admin, 200)
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Question).where(Question.module_id == m["id"])) == 6

    # A failed review call leaves new drafts as drafts.
    monkeypatch.setattr(question_ai, "ai_review", lambda *a: None)
    m2 = _module(f, admin, org.emps[1], "Ledger")
    db.expire_all()
    assert {q.status for q in db.scalars(select(Question).where(Question.module_id == m2["id"]))} == {"draft"}


def test_ai_without_auto_approve_leaves_drafts(f, org, db, monkeypatch):
    monkeypatch.setattr(question_ai, "ai_available", lambda: True)
    monkeypatch.setattr(question_ai, "generate_items", lambda ctx, d: _ai_items(len(d), 500))
    reviewed = []
    monkeypatch.setattr(question_ai, "ai_review", lambda *a: reviewed.append(1))
    _enable(f, org.admin)
    m = _module(f, org.admin, org.emps[0], "Billing API")
    db.expire_all()
    assert {q.status for q in db.scalars(select(Question).where(Question.module_id == m["id"]))} == {"draft"}
    assert reviewed == []


def test_no_ai_never_generates_silently(f, org, db):
    admin, priya = org.admin, org.emps[0]
    _enable(f, admin)
    m = _module(f, admin, priya, "Billing API")
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Question)) == 0
    owner_note = db.scalar(select(Notification).where(Notification.user_id == priya.id,
                                                      Notification.title == "Questions needed for Billing API"))
    assert owner_note and "6 more approved questions" in owner_note.body
    admin_note = db.scalar(select(Notification).where(Notification.user_id == admin.id,
                                                      Notification.title.like("Questions needed — AI is not configured.%")))
    assert admin_note and "Add or approve 6 questions for Billing API before 2026-12-15" in admin_note.body
    ov = f.api("GET", "/module-exams/overview", admin, 200).json()
    assert ov["short_label"] == "Questions needed — AI is not configured."
    row = ov["people"][0]
    assert row["status"] == "short" and row["needed"] == 6 and row["available"] == 0
    assert row["modules"][0]["status"] == "needs_questions"
    # Built-in templates are labelled as templates and arrive as drafts.
    gen = f.api("POST", f"/modules/{m['id']}/generate", admin, 200, json={"count": 3}).json()
    assert gen["generator"] == "template" and {q["status"] for q in gen["questions"]} == {"draft"}
    # Supply again: same notifications, not duplicated.
    n = db.scalar(select(func.count()).select_from(Notification))
    f.api("POST", "/module-exams/supply", admin, 200)
    assert db.scalar(select(func.count()).select_from(Notification)) == n
    f.api("POST", f"/modules/{m['id']}/questions/approve", admin, 200, json={})
    _write(f, admin, m["id"], 3)
    ov = f.api("GET", "/module-exams/overview", admin, 200).json()
    assert ov["people"][0]["status"] == "ok"


def test_employee_view_and_question_permissions(f, org, db):
    admin, priya = org.admin, org.emps[0]
    _enable(f, admin)
    m = _module(f, admin, priya, "Billing API")
    _write(f, admin, m["id"], 2)
    _write(f, priya, m["id"], 1, expect=403)  # never writes (or sees) questions of their own exam
    f.api("PUT", f"/module-exams/questions/{_write(f, admin, m['id'], 1, approve=False)[0]['id']}", priya, 403,
          json={"qtype": "single", "title": "x", "options": []})
    mine = f.api("GET", "/module-exams/mine", priya, 200)
    body = mine.json()
    assert body["sits_exam"] and [x["date"] for x in body["next_exams"]] == ["2026-12-15", "2026-12-30"]
    assert body["status"] == "short" and body["modules"][0]["unused"] == 2 and "drafts" not in body["modules"][0]
    assert "Module question" not in mine.text
    # Editing a draft, then approving it.
    d = _write(f, admin, m["id"], 1, approve=False)[0]
    e = f.api("PUT", f"/module-exams/questions/{d['id']}", admin, 200, json={
        "qtype": "true_false", "title": "Refunds are idempotent?", "difficulty": "easy", "approve": True,
        "options": [{"text": "True", "is_correct": True}, {"text": "False", "is_correct": False}]}).json()
    assert e["status"] == "active" and e["qtype"] == "true_false"
    db.expire_all()
    assert len(list(db.scalars(select(QuestionOption).where(QuestionOption.question_id == d["id"])))) == 2

"""Work modules -> generated questions -> per-person zero-overlap assessments."""
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.core.config import settings as app_settings
from app.models import (Assessment, AttemptQuestion, Department, Notification, Organization, Question,
                        QuestionOption, Skill, WorkModule)
from app.integrations.ai import question_ai
from app.modules.examinations.service import select_questions
from app.modules.question_allocation import service as allocation
from app.workers import worker

from .conftest import ist, legacy_proposal

MODULE_KEYS = {"id", "user_id", "owner_name", "department", "name", "description", "skill_id", "skill", "topics",
               "status", "auto_generate", "generation_requested", "question_counts", "created_at", "approved_at",
               # learning-module fields (0006a)
               "objectives", "skills", "topic_tree", "material_count", "assignment_count", "topic_skills",
               "objectives_list", "files_ready", "files_total", "people_count"}


@pytest.fixture()
def org(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 17, 0))
    org_id = db.scalar(select(Organization.id))
    lead = f.user("lead@test.local", "Lena Lead", roles=("department_head",))
    billing = Department(organization_id=org_id, name="Billing", head_user_id=lead.id)
    other = Department(organization_id=org_id, name="Platform")
    skill = Skill(name="Billing systems")
    db.add_all([billing, other, skill])
    db.commit()
    emps = [f.user(f"{n.split()[0].lower()}@test.local", n, department_id=billing.id)
            for n in ("Priya Raman", "Raj Kumar", "Sara Iyer")]
    outsider = f.user("omar@test.local", "Omar Out", department_id=other.id)
    qm = f.user("qm@test.local", "Quinn Manager", roles=("assessment_manager",))
    return SimpleNamespace(lead=lead, billing=billing, skill=skill, emps=emps, outsider=outsider, qm=qm)


def _module(f, actor, name, topics, user=None, expect=201, **kw):
    body = {"name": name, "topics": topics, **kw}
    if user is not None:
        body["user_id"] = user.id
    return f.api("POST", "/modules", actor, expect, json=body).json()


def _gen(f, actor, mid, count, expect=200, **kw):
    return f.api("POST", f"/modules/{mid}/generate", actor, expect, json={"count": count, **kw}).json()


def _bank_question(db, qid) -> tuple[Question, list[QuestionOption]]:
    db.expire_all()
    q = db.get(Question, qid)
    return q, list(db.scalars(select(QuestionOption).where(QuestionOption.question_id == qid)
                              .order_by(QuestionOption.position)))


# ---------------------------------------------------------------- modules + RBAC

def test_earlier_employee_proposal_is_approved_by_a_manager(f, org, db, admin):
    """An employee's own proposal waits for a manager; an employee cannot add a module for someone else."""
    priya, raj = org.emps[0], org.emps[1]
    _module(f, priya, "Not mine to add", ["Invoices"], user=raj, expect=403)
    m = legacy_proposal(db, priya, "Billing API", ["Invoices", "Refunds"], description="Public billing endpoints")
    assert set(m) == MODULE_KEYS
    assert m["status"] == "pending" and m["user_id"] == priya.id and m["owner_name"] == "Priya Raman"
    assert m["department"] == "Billing" and m["question_counts"] == {"draft": 0, "active": 0, "total": 0}
    assert m["approved_at"] is None
    legacy_proposal(db, raj, "Ledger", ["Double entry"])
    # Employees only ever see their own modules, and cannot act as managers.
    assert [x["id"] for x in f.api("GET", "/modules", priya, 200).json()] == [m["id"]]
    assert [x["id"] for x in f.api("GET", f"/modules?user_id={raj.id}", priya, 200).json()] == []
    _module(f, priya, "Not mine", ["x"], user=raj, expect=403)
    f.api("POST", f"/modules/{m['id']}/approve", priya, 403)
    f.api("POST", f"/modules/{m['id']}/archive", priya, 403)
    f.api("POST", f"/modules/{m['id']}/generate", priya, 403, json={"count": 3})
    f.api("GET", f"/modules/{m['id']}/questions", priya, 403)
    f.api("POST", f"/modules/{m['id']}/questions/approve", priya, 403, json={})
    # The owner can no longer edit, even while pending; a manager can, and validation applies.
    f.api("PUT", f"/modules/{m['id']}", priya, 403, json={"topics": []})
    assert f.api("PUT", f"/modules/{m['id']}", org.lead, 200, json={"topics": []}).json()["topics"] == []  # optional
    f.api("PUT", f"/modules/{m['id']}", org.lead, 422, json={"topics": ["x" * 81]})
    _module(f, org.lead, "Too many", [f"t{i}" for i in range(21)], user=priya, expect=422)
    assert f.api("PUT", f"/modules/{m['id']}", org.lead, 200, json={"topics": ["Invoices", "Refunds", "Taxes"]}
                 ).json()["topics"] == ["Invoices", "Refunds", "Taxes"]
    # Department head sees the department's modules; an out-of-scope head cannot approve.
    assert {x["user_id"] for x in f.api("GET", "/modules", org.lead, 200).json()} == {priya.id, raj.id}
    assert [x["user_id"] for x in f.api("GET", "/modules?mine=true", org.lead, 200).json()] == []
    om = legacy_proposal(db, org.outsider, "Ingress", ["TLS"])
    f.api("POST", f"/modules/{om['id']}/approve", org.lead, 403)
    approved = f.api("POST", f"/modules/{m['id']}/approve", org.lead, 200).json()
    assert approved["status"] == "active" and approved["approved_at"]
    f.api("POST", f"/modules/{m['id']}/approve", org.lead, 409)
    note = db.scalar(select(Notification).where(Notification.user_id == priya.id,
                                                Notification.title == "Work module approved: Billing API"))
    assert note is not None
    # Once approved, only a manager changes it.
    f.api("PUT", f"/modules/{m['id']}", priya, 403, json={"name": "Renamed"})
    assert f.api("PUT", f"/modules/{m['id']}", org.lead, 200, json={"name": "Billing API v2"}).json()["name"] == "Billing API v2"
    # A manager creates active modules for people in scope, but not for people outside it.
    mm = _module(f, org.lead, "Payments", ["Cards"], user=raj)
    assert mm["status"] == "active" and mm["approved_at"]
    _module(f, org.lead, "Nope", ["x"], user=org.outsider, expect=403)
    f.api("POST", f"/modules/{mm['id']}/archive", org.lead, 403)  # deleting is for the Super Administrator
    assert f.api("POST", f"/modules/{mm['id']}/archive", admin, 200).json()["status"] == "archived"
    assert [x["id"] for x in f.api("GET", "/modules?status=archived", org.lead, 200).json()] == [mm["id"]]


def test_question_generator_status_without_key(f, org, monkeypatch):
    monkeypatch.setattr(app_settings, "anthropic_api_key", "")
    assert f.api("GET", "/question-generator", org.emps[0], 200).json() == {"ai_available": False, "model": None, "provider": None}


# ---------------------------------------------------------------- template generation

def _check_question(q: Question, opts: list[QuestionOption]) -> None:
    correct = sum(1 for o in opts if o.is_correct)
    assert q.title.strip() and len({o.text.strip().lower() for o in opts}) == len(opts)
    if q.qtype == "true_false":
        assert [o.text for o in opts] == ["True", "False"] and correct == 1
    elif q.qtype == "multiple":
        assert len(opts) == 4 and 2 <= correct < 4
    else:
        assert q.qtype in ("single", "scenario") and len(opts) == 4 and correct == 1
    if q.qtype == "scenario":
        assert q.scenario


def test_template_generation_is_valid_and_never_duplicates(f, org, db, monkeypatch):
    monkeypatch.setattr(app_settings, "anthropic_api_key", "")
    priya = org.emps[0]
    m = _module(f, org.lead, "Billing API", ["Invoices"], user=priya, skill_id=org.skill.id)
    out = _gen(f, org.lead, m["id"], 12, difficulty_mix={"easy": 1, "medium": 2, "hard": 1})
    assert out["generator"] == "template" and out["created"] == 12 and len(out["questions"]) == 12
    assert set(out["questions"][0]) == {"id", "title", "qtype", "difficulty", "status", "source_ref"}
    assert out["ai_configured"] is False and "not configured" in out["notice"]
    assert {x["status"] for x in out["questions"]} == {"draft"}
    assert sorted(x["difficulty"] for x in out["questions"]).count("medium") == 6
    assert {x["qtype"] for x in out["questions"]} == {"single", "multiple", "true_false", "scenario"}
    positions = []
    for x in out["questions"]:
        q, opts = _bank_question(db, x["id"])
        _check_question(q, opts)
        assert q.module_id == m["id"] and q.source == "template" and q.skill_id == org.skill.id
        assert "Billing API" in q.tags and q.status == "draft"
        if q.qtype in ("single", "scenario"):
            positions.append(next(i for i, o in enumerate(opts) if o.is_correct))
    assert len(set(positions)) > 1  # the right answer moves around

    # Manager sees questions with answer keys; employee sees only counts.
    qs = f.api("GET", f"/modules/{m['id']}/questions", org.lead, 200).json()
    assert len(qs) == 12 and all("is_correct" in o for x in qs for o in x["options"])
    mine = f.api("GET", "/modules", priya, 200)
    assert mine.json()[0]["question_counts"] == {"draft": 12, "active": 0, "total": 12}
    assert "is_correct" not in mine.text and qs[0]["title"] not in mine.text

    # One topic gives 60 template candidates: a 50-question run after the first 12 only finds 48 new ones,
    # and a third run finds nothing new. Nothing is ever duplicated.
    second = _gen(f, org.lead, m["id"], 50)
    assert second["created"] == 48 and second["skipped_duplicates"] == 12
    third = _gen(f, org.lead, m["id"], 5)
    assert third["created"] == 0 and third["skipped_duplicates"] == 60
    db.expire_all()
    rows = list(db.scalars(select(Question).where(Question.module_id == m["id"])))
    assert len(rows) == 60
    assert len({q.fingerprint for q in rows}) == 60 and len({allocation.q_hash(q) for q in rows}) == 60


def test_publish_flag_and_draft_approval(f, org, admin, db, monkeypatch):
    monkeypatch.setattr(app_settings, "anthropic_api_key", "")
    m = _module(f, org.lead, "Ledger", ["Journals", "Reconciliation"], user=org.emps[1])
    f.api("POST", f"/modules/{m['id']}/generate", org.lead, 403, json={"count": 2, "publish": True})
    pub = _gen(f, org.qm, m["id"], 3, publish=True)
    assert {x["status"] for x in pub["questions"]} == {"active"}
    drafts = _gen(f, org.lead, m["id"], 4)["questions"]
    pending = f.api("GET", f"/modules/{m['id']}/questions?status=draft", org.qm, 200).json()
    assert {x["id"] for x in pending} == {x["id"] for x in drafts}
    r = f.api("POST", f"/modules/{m['id']}/questions/approve", org.lead, 200,
              json={"question_ids": [drafts[0]["id"], pub["questions"][0]["id"]]}).json()
    assert r == {"approved": 1}  # already-active questions are not counted
    assert f.api("POST", f"/modules/{m['id']}/questions/approve", admin, 200).json() == {"approved": 3}
    counts = f.api("GET", f"/modules?user_id={org.emps[1].id}", org.lead, 200).json()[0]["question_counts"]
    assert counts == {"draft": 0, "active": 7, "total": 7}
    # Pending modules cannot generate.
    p = legacy_proposal(db, org.emps[2], "Pending", ["x"])
    f.api("POST", f"/modules/{p['id']}/generate", org.lead, 409, json={"count": 1})


def test_auto_generate_runs_in_worker(f, org, db, monkeypatch):
    monkeypatch.setattr(app_settings, "anthropic_api_key", "")
    m = legacy_proposal(db, org.emps[0], "Billing API", ["Invoices", "Refunds"], auto_generate=5)
    assert m["generation_requested"] == 0  # nothing happens before approval
    a = f.api("POST", f"/modules/{m['id']}/approve", org.lead, 200).json()
    assert a["generation_requested"] == 5
    worker.tick(db, slow=False)
    db.expire_all()
    mod = db.get(WorkModule, m["id"])
    assert mod.generation_requested == 0 and mod.last_generated_at is not None
    qs = list(db.scalars(select(Question).where(Question.module_id == m["id"])))
    assert len(qs) == 5 and {q.status for q in qs} == {"draft"}
    assert db.scalar(select(Notification).where(Notification.user_id == org.lead.id,
                                                Notification.title.like("5 draft questions waiting%")))
    assert not db.scalar(select(Notification).where(Notification.user_id == org.emps[0].id,
                                                    Notification.title.like("%draft questions%")))
    worker.tick(db, slow=False)  # idempotent: nothing more is generated
    assert db.scalar(select(func.count()).select_from(Question).where(Question.module_id == m["id"])) == 5


# ---------------------------------------------------------------- AI path (Anthropic client mocked)

def _item(qtype, title, options, difficulty="medium", scenario=""):
    return {"qtype": qtype, "difficulty": difficulty, "title": title, "scenario": scenario,
            "explanation": "Because.", "options": [{"text": t, "is_correct": c} for t, c in options]}


AI_ITEMS = [
    _item("single", "Which HTTP status means an invoice was created?", [("201", True), ("200", False), ("404", False), ("500", False)]),
    _item("multiple", "Which fields identify a refund?", [("Refund id", True), ("Invoice id", True), ("Colour", False), ("Font", False)], "hard"),
    _item("true_false", "Refunds can exceed the original charge.", [("True", False), ("False", True)], "easy"),
    _item("scenario", "What do you do first?", [("Roll back", True), ("Delete logs", False), ("Ignore", False), ("Reboot laptop", False)],
          scenario="A deploy broke invoice totals."),
    # invalid: two correct for single, one correct for multiple, duplicate options, empty title, 4-option T/F,
    # scenario without scenario text, unknown type
    _item("single", "Bad single", [("a", True), ("b", True), ("c", False), ("d", False)]),
    _item("multiple", "Bad multiple", [("a", True), ("b", False), ("c", False), ("d", False)]),
    _item("single", "Dup options", [("a", True), ("A ", False), ("c", False), ("d", False)]),
    _item("single", "   ", [("a", True), ("b", False), ("c", False), ("d", False)]),
    _item("true_false", "Bad tf", [("True", True), ("False", False), ("Maybe", False), ("Never", False)]),
    _item("scenario", "No scenario", [("a", True), ("b", False), ("c", False), ("d", False)]),
    _item("essay", "Unknown type", [("a", True), ("b", False), ("c", False), ("d", False)]),
]


class FakeMessages:
    def __init__(self, result):
        self.result, self.calls = result, []

    def create(self, **kw):
        self.calls.append(kw)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _fake_client(monkeypatch, result):
    msgs = FakeMessages(result)
    monkeypatch.setattr(app_settings, "anthropic_api_key", "sk-test-not-a-real-key")
    monkeypatch.setattr(question_ai, "_client", lambda: SimpleNamespace(messages=msgs))
    return msgs


def _response(items, stop_reason="end_turn"):
    return SimpleNamespace(stop_reason=stop_reason,
                           content=[SimpleNamespace(type="text", text=json.dumps({"questions": items}))])


def test_ai_generation_validates_and_drops_invalid(f, org, db, monkeypatch):
    msgs = _fake_client(monkeypatch, _response(AI_ITEMS))
    status = f.api("GET", "/question-generator", org.lead, 200)
    assert status.json() == {"ai_available": True, "model": "claude-sonnet-5-5", "provider": "anthropic"}
    assert "sk-test" not in status.text
    m = _module(f, org.lead, "Billing API", ["Invoices", "Refunds"], user=org.emps[0], skill_id=org.skill.id)
    out = _gen(f, org.lead, m["id"], 8)
    assert out["generator"] == "ai" and out["created"] == 4
    assert sorted(x["qtype"] for x in out["questions"]) == ["multiple", "scenario", "single", "true_false"]
    call = msgs.calls[0]
    assert call["model"] == "claude-sonnet-5-5" and call["output_config"]["format"]["type"] == "json_schema"
    assert "Billing API" in call["messages"][0]["content"] and "Refunds" in call["messages"][0]["content"]
    for x in out["questions"]:
        q, opts = _bank_question(db, x["id"])
        _check_question(q, opts)
        assert q.source == "ai" and q.module_id == m["id"] and q.skill_id == org.skill.id
    # The same response again creates nothing: everything is a duplicate.
    again = _gen(f, org.lead, m["id"], 8)
    assert again["generator"] == "ai" and again["created"] == 0 and again["skipped_duplicates"] == 4


@pytest.mark.parametrize("failure", ["connection", "status", "refusal", "garbage", "all_invalid"])
def test_ai_failures_fall_back_to_templates(f, org, db, monkeypatch, failure):
    import anthropic
    import httpx2
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    result = {
        "connection": anthropic.APITimeoutError(request=req),
        "status": anthropic.InternalServerError("boom", response=httpx2.Response(500, request=req), body=None),
        "refusal": _response(AI_ITEMS[:2], stop_reason="refusal"),
        "garbage": SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="not json")]),
        "all_invalid": _response(AI_ITEMS[4:]),
    }[failure]
    msgs = _fake_client(monkeypatch, result)
    m = _module(f, org.lead, "Billing API", ["Invoices"], user=org.emps[0])
    out = _gen(f, org.lead, m["id"], 3)
    assert len(msgs.calls) == 1
    assert out["generator"] == "template" and out["created"] == 3
    assert {_bank_question(db, x["id"])[0].source for x in out["questions"]} == {"template"}


# ---------------------------------------------------------------- own_modules allocation

def _active_module(f, actor, user, name, topic, n):
    m = _module(f, actor, name, [topic], user=user)
    if n:
        _gen(f, actor, m["id"], n, publish=True)
    return m


def test_own_modules_capacity_per_person(f, org, admin, db, monkeypatch):
    monkeypatch.setattr(app_settings, "anthropic_api_key", "")
    priya, raj, sara = org.emps
    _active_module(f, admin, priya, "Billing API", "Invoices", 3)
    _active_module(f, admin, raj, "Ledger", "Journals", 1)
    s = {"paper_mode": "unique", "blueprint": [{"scope": "own_modules", "count": 2}], "reminders_minutes": []}
    f.api("POST", "/assessments", admin, 422, json={"name": "X", "settings": {**s, "paper_mode": "shared"}, "targets": {}})
    f.api("POST", "/assessments", admin, 422, json={
        "name": "X", "settings": {**s, "blueprint": [{"scope": "everyone", "count": 1}]}, "targets": {}})
    with pytest.raises(Exception) as e:
        select_questions(db, {"blueprint": [{"scope": "own_modules", "count": 1}]})
    assert e.value.status_code == 409 and "unique papers" in e.value.detail

    a = f.api("POST", "/assessments", admin, 201, json={"name": "Own", "settings": s,
                                                         "targets": {"user_ids": [priya.id, raj.id, sara.id]}}).json()
    cap = f.api("POST", f"/assessments/{a['id']}/validate", admin, 200).json()["capacity"]
    assert cap["ok"] is False and cap["employees"] == 3 and cap["required"] == 6 and cap["eligible"] == 4
    assert cap["rows"] == [
        {"label": "Own modules · Priya Raman", "need": 2, "have": 3, "user_id": priya.id},
        {"label": "Own modules · Raj Kumar", "need": 2, "have": 1, "user_id": raj.id},
        {"label": "Own modules · Sara Iyer", "need": 2, "have": 0, "user_id": sara.id},
    ]
    assert cap["max_employees"] == 1
    assert "Sara Iyer has no active work modules: add and approve one" in cap["suggestions"]
    assert "Generate 1 more questions for Raj Kumar's modules" in cap["suggestions"]
    assert "Generate 2 more questions for Sara Iyer's modules" in cap["suggestions"]
    r = f.api("POST", f"/assessments/{a['id']}/publish", admin, 409).json()["detail"]
    assert r["capacity"]["ok"] is False

    # Pending modules do not count; once approved and generated, everyone is covered.
    pend = legacy_proposal(db, sara, "Reports", ["Exports"])
    f.api("POST", f"/modules/{pend['id']}/approve", admin, 200)
    _gen(f, admin, pend["id"], 2, publish=True)
    raj_mod = f.api("GET", f"/modules?user_id={raj.id}", admin, 200).json()[0]
    _gen(f, admin, raj_mod["id"], 1, publish=True)
    cap = f.api("POST", f"/assessments/{a['id']}/validate", admin, 200).json()["capacity"]
    assert cap["ok"] and cap["suggestions"] == [] and cap["max_employees"] == 3
    assert [x["have"] for x in cap["rows"]] == [3, 2, 2]
    # Archiving a module takes its questions out of that person's pool.
    f.api("POST", f"/modules/{pend['id']}/archive", admin, 200)
    cap = f.api("POST", f"/assessments/{a['id']}/validate", admin, 200).json()["capacity"]
    assert not cap["ok"] and cap["rows"][2]["have"] == 0


def test_module_assessment_end_to_end(f, org, admin, db, monkeypatch):
    monkeypatch.setattr(app_settings, "anthropic_api_key", "")
    emps = org.emps
    mods = {}
    for u, (name, topic) in zip(emps, [("Billing API", "Invoices"), ("Ledger", "Journals"), ("Reports", "Exports")]):
        mods[u.id] = _active_module(f, admin, u, name, topic, 4)["id"]
    # Other active questions in the bank must never be drawn by own_modules rules.
    for i in range(10):
        f.question(admin, f"General question number {i} alpha{i}", ["A", "B"], [0])
    body = {"name": "Module check", "user_ids": [u.id for u in emps], "per_person": 3, "duration_minutes": 20,
            "opens_at": "2026-12-07T18:00:00+05:30", "window_minutes": 60}
    f.api("POST", "/modules/assessment", org.lead, 403, json=body)
    before = db.scalar(select(func.count()).select_from(Assessment))
    short = f.api("POST", "/modules/assessment", admin, 409, json={**body, "per_person": 5}).json()["detail"]
    assert short["capacity"]["ok"] is False and len(short["capacity"]["rows"]) == 3
    assert "Generate 1 more questions for Priya Raman's modules" in short["message"]
    assert db.scalar(select(func.count()).select_from(Assessment)) == before  # nothing was created

    out = f.api("POST", "/modules/assessment", admin, 201, json=body).json()
    assert set(out) == {"assessment_id", "instance_id", "report"}
    rep = out["report"]
    assert rep["verification"]["ok"] and len(rep["papers"]) == 3
    assert all(c["ok"] for c in rep["verification"]["checks"])
    assert rep["capacity"]["ok"] and rep["capacity"]["papers_needed"] == 0
    a = f.api("GET", f"/assessments/{out['assessment_id']}", admin, 200).json()
    assert a["status"] == "published" and a["kind"] == "one_time"
    assert a["settings"]["paper_mode"] == "unique"
    assert a["settings"]["blueprint"] == [{"scope": "own_modules", "count": 3}]
    inst = f.api("GET", f"/instances/{out['instance_id']}", admin, 200).json()
    assert inst["paper_mode"] == "unique" and inst["assigned"] == 3

    papers = {u.id: f.api("GET", f"/instances/{out['instance_id']}/allocation/papers/{u.id}", admin, 200).json()
              for u in emps}
    all_ids = [x["question_id"] for p in papers.values() for x in p]
    assert len(all_ids) == 9 and len(set(all_ids)) == 9  # zero overlap
    db.expire_all()
    for uid, p in papers.items():
        assert {db.get(Question, x["question_id"]).module_id for x in p} == {mods[uid]}

    # Replacing a question pulls the spare from the same person's module.
    old = papers[emps[0].id][0]["question_id"]
    rep = f.api("POST", f"/instances/{out['instance_id']}/allocation/replace", admin, 200,
                json={"question_id": old, "reason": "Typo in the stem"}).json()
    new = rep["replacements"][0]["new_question_id"]
    db.expire_all()
    assert db.get(Question, new).module_id == mods[emps[0].id] and new not in all_ids
    assert rep["verification"]["ok"]

    # The employee starts the exam and is served exactly their allocated paper.
    clock.set_now(ist(2026, 12, 7, 18, 5))
    emp = emps[1]
    f.api("POST", f"/exams/{out['instance_id']}/device-check", emp, 200, json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
    st = f.api("POST", f"/exams/{out['instance_id']}/start", emp, 200).json()
    served = set(db.scalars(select(AttemptQuestion.question_id).where(AttemptQuestion.attempt_id == st["attempt"]["id"])))
    assert served == {x["question_id"] for x in papers[emp.id]}
    assert all("is_correct" not in o for q in st["questions"] for o in q["options"])

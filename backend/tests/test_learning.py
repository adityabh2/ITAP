"""Learning modules (materials, assignments, progress, my learning), source-based generation, reject/regenerate,
and the skill-intelligence fields of the skill matrix."""
import io
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.core import clock
from app.core.config import settings as app_settings
from app.integrations.ai import question_ai
from app.models import (Department, DepartmentCompetency, Designation, EmployeeSkillProfile, LearningMaterial,
                        Organization, Question, QuestionOption, Skill, SkillEvidence)
from app.modules.skills.service import set_rating

from .conftest import ist, legacy_proposal

MATERIAL = (
    "Refund Policy Handbook\n\n"
    "Customers may request a refund within thirty days of the original invoice date. "
    "Every refund must reference the original invoice identifier before approval. "
    "Partial refunds are calculated proportionally against the remaining subscription period. "
    "Refunds above the escalation threshold require approval from a finance supervisor. "
    "Chargebacks are handled separately by the disputes team and never processed as refunds. "
    "The reconciliation report is generated nightly and compares refunds with ledger entries. "
    "Duplicate refund requests are rejected automatically using the idempotency identifier. "
    "Refund confirmations are emailed to the customer after the settlement completes.\n")


@pytest.fixture()
def org(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    org_id = db.scalar(select(Organization.id))
    lead = f.user("lead@test.local", "Lena Lead", roles=("department_head",))
    billing = Department(organization_id=org_id, name="Billing", head_user_id=lead.id)
    platform = Department(organization_id=org_id, name="Platform")
    analyst = Designation(organization_id=org_id, name="Billing Analyst")
    skill = Skill(name="Refund handling", default_required_level=3)
    other_skill = Skill(name="Ledgers")
    db.add_all([billing, platform, analyst, skill, other_skill])
    db.commit()
    db.add(DepartmentCompetency(department_id=billing.id, skill_id=skill.id, required_level=4))
    db.commit()
    priya = f.user("priya@test.local", "Priya Raman", department_id=billing.id, designation_id=analyst.id)
    raj = f.user("raj@test.local", "Raj Kumar", department_id=billing.id)
    omar = f.user("omar@test.local", "Omar Out", department_id=platform.id, designation_id=analyst.id)
    qm = f.user("qm@test.local", "Quinn Manager", roles=("assessment_manager",))
    return SimpleNamespace(lead=lead, billing=billing, platform=platform, analyst=analyst, skill=skill,
                           other_skill=other_skill, priya=priya, raj=raj, omar=omar, qm=qm)


def _module(f, actor, user, name="Refunds", topics=("Refund rules", "Chargebacks"), expect=201, **kw):
    body = {"name": name, "topics": list(topics), "user_id": user.id, **kw}
    return f.api("POST", "/modules", actor, expect, json=body).json()


def _upload(f, actor, mid, filename, data, expect=201, title=None):
    files = {"file": (filename, data, "application/octet-stream")}
    out = f.api("POST", f"/modules/{mid}/materials", actor, expect, files=files,
                data={"title": title} if title else {}).json()
    return _processed(f, out) if expect == 201 else out


def _processed(f, out: dict) -> dict:
    """Uploads are read by the worker now: run its job and return the material as it is afterwards."""
    from app.models import LearningMaterial
    from app.modules.learning_modules.learning import material_out
    from app.modules.learning_modules.processing import process_queue
    process_queue(f.db)
    f.db.expire_all()
    return material_out(f.db.get(LearningMaterial, out["id"]))


def _pdf(text: str) -> bytes:
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 800
    for line in text.split(". "):
        c.drawString(40, y, line[:110])
        y -= 16
    c.save()
    return buf.getvalue()


def _docx(text: str) -> bytes:
    import docx
    d = docx.Document()
    for para in text.split("\n"):
        d.add_paragraph(para)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- module fields

def test_module_objectives_subtopics_and_skills(f, org, admin):
    m = _module(f, org.lead, org.lead, objectives="Handle refunds end to end", skill_id=org.skill.id,
                skill_ids=[org.skill.id, org.other_skill.id], subtopics={"Refund rules": ["Partial refunds", " "]})
    assert m["objectives"] == "Handle refunds end to end"
    assert m["skills"] == [{"id": org.skill.id, "name": "Refund handling"}, {"id": org.other_skill.id, "name": "Ledgers"}]
    assert m["topic_tree"] == [{"name": "Refund rules", "subtopics": ["Partial refunds"]},
                               {"name": "Chargebacks", "subtopics": []}]
    assert m["material_count"] == 0 and m["assignment_count"] == 0
    _module(f, org.lead, org.lead, name="Bad", subtopics={"Unknown": ["x"]}, expect=422)
    # Removing a topic drops its subtopics; skill mapping can be replaced.
    f.api("PUT", f"/modules/{m['id']}", org.lead, 403, json={"topics": ["Chargebacks"]})  # the owner sits its exams
    u = f.api("PUT", f"/modules/{m['id']}", admin, 200, json={"topics": ["Chargebacks"], "skill_ids": []}).json()
    assert u["topic_tree"] == [{"name": "Chargebacks", "subtopics": []}]
    assert u["skills"] == [{"id": org.skill.id, "name": "Refund handling"}]


# ---------------------------------------------------------------- materials

def test_material_upload_extraction_and_validation(f, org, db):
    m = _module(f, org.lead, org.priya)
    txt = _upload(f, org.lead, m["id"], "policy.txt", MATERIAL.encode())
    assert txt["kind"] == "file" and txt["has_text"] and txt["text_chars"] > 300 and txt["title"] == "policy.txt"
    assert "storage_key" not in txt and "extracted_text" not in txt
    md = _upload(f, org.lead, m["id"], "notes.md", b"# Notes\n\nChargebacks are handled by the disputes team.",
                 title="Team notes")
    assert md["title"] == "Team notes" and md["content_type"] == "text/markdown"
    dx = _upload(f, org.lead, m["id"], "guide.docx", _docx(MATERIAL))
    pdf = _upload(f, org.lead, m["id"], "guide.pdf", _pdf(MATERIAL))
    db.expire_all()
    assert "thirty days" in db.get(LearningMaterial, dx["id"]).extracted_text
    assert "original invoice" in db.get(LearningMaterial, pdf["id"]).extracted_text
    assert db.get(LearningMaterial, txt["id"]).storage_key  # stored, encrypted, never returned

    # Type, content and size validation.
    _upload(f, org.lead, m["id"], "run.exe", b"MZ....", expect=422)
    _upload(f, org.lead, m["id"], "fake.pdf", b"not a pdf at all", expect=422)
    _upload(f, org.lead, m["id"], "fake.docx", b"PK not a zip", expect=422)
    _upload(f, org.lead, m["id"], "empty.txt", b"", expect=422)
    _upload(f, org.lead, m["id"], "big.txt", b"a" * (20 * 1024 * 1024 + 1), expect=413)

    # Reference URLs, rename, delete.
    link = f.api("POST", f"/modules/{m['id']}/materials/url", org.lead, 201,
                 json={"title": "Refund API docs", "url": "https://docs.example.com/refunds"}).json()
    assert link["kind"] == "url" and link["url"] == "https://docs.example.com/refunds"
    f.api("POST", f"/modules/{m['id']}/materials/url", org.lead, 422, json={"title": "x", "url": "javascript:alert(1)"})
    assert f.api("PUT", f"/modules/{m['id']}/materials/{link['id']}", org.lead, 200,
                 json={"title": "Refund API"}).json()["title"] == "Refund API"
    f.api("PUT", f"/modules/{m['id']}/materials/{txt['id']}", org.lead, 422, json={"url": "https://x.example.com"})
    f.api("GET", f"/modules/{m['id']}/materials/{link['id']}/download", org.lead, 404)
    r = f.api("GET", f"/modules/{m['id']}/materials/{txt['id']}/download", org.lead, 200)
    assert r.content == MATERIAL.encode() and "attachment" in r.headers["content-disposition"]
    f.api("DELETE", f"/modules/{m['id']}/materials/{md['id']}", org.lead, 200)
    listed = f.api("GET", f"/modules/{m['id']}/materials", org.lead, 200).json()
    assert [x["id"] for x in listed] == [txt["id"], dx["id"], pdf["id"], link["id"]]
    assert f.api("GET", f"/modules?user_id={org.priya.id}", org.lead, 200).json()[0]["material_count"] == 4


def test_material_access_control(f, org, admin, db):
    m = _module(f, org.lead, org.raj)
    mat = _upload(f, org.lead, m["id"], "policy.txt", MATERIAL.encode())
    # Not assigned: no access. Out-of-scope managers cannot write.
    for u in (org.priya, org.omar):
        f.api("GET", f"/modules/{m['id']}", u, 403)
        f.api("GET", f"/modules/{m['id']}/materials", u, 403)
        f.api("GET", f"/modules/{m['id']}/materials/{mat['id']}/download", u, 403)
    f.api("POST", f"/modules/{m['id']}/assignments", org.lead, 201, json={"target_type": "user", "target_ids": [org.priya.id]})
    # Assigned employee reads and downloads, but never writes, and never sees questions.
    assert f.api("GET", f"/modules/{m['id']}", org.priya, 200).json()["can_manage"] is False
    assert len(f.api("GET", f"/modules/{m['id']}/materials", org.priya, 200).json()) == 1
    assert f.api("GET", f"/modules/{m['id']}/materials/{mat['id']}/download", org.priya, 200).content == MATERIAL.encode()
    _upload(f, org.priya, m["id"], "mine.txt", b"Some text that is long enough", expect=403)
    f.api("DELETE", f"/modules/{m['id']}/materials/{mat['id']}", org.priya, 403)
    f.api("GET", f"/modules/{m['id']}/questions", org.priya, 403)
    f.api("GET", f"/modules/{m['id']}/materials", org.omar, 403)
    # The owner of a module sees it too, but only administrators attach material — even to an earlier proposal.
    assert f.api("GET", f"/modules/{m['id']}/materials", org.raj, 200).status_code == 200
    f.api("POST", "/modules", org.raj, 403, json={"name": "Ledger", "topics": ["Journals"], "user_id": org.priya.id})
    own = legacy_proposal(db, org.raj, "Ledger", ["Journals"])
    _upload(f, org.raj, own["id"], "journal.md", b"Journals record every ledger movement in order.", expect=403)
    f.api("POST", f"/modules/{own['id']}/approve", org.lead, 200)
    _upload(f, org.raj, own["id"], "later.md", b"Approved modules are changed by managers only.", expect=403)
    # Archived modules are read-only.
    f.api("POST", f"/modules/{m['id']}/archive", admin, 200)
    _upload(f, org.lead, m["id"], "x.txt", b"Archived modules cannot take more material.", expect=409)


# ---------------------------------------------------------------- assignments + progress

def test_assignments_by_department_designation_and_person(f, org, admin, db):
    m = _module(f, org.lead, org.raj, name="Refund basics")
    f.api("POST", f"/modules/{m['id']}/assignments", org.priya, 403, json={"target_type": "user", "target_ids": [org.raj.id]})
    f.api("POST", f"/modules/{m['id']}/assignments", org.lead, 422, json={"target_type": "team", "target_ids": [1]})
    f.api("POST", f"/modules/{m['id']}/assignments", org.lead, 422, json={"target_type": "department", "target_ids": [9999]})
    # Lena heads Billing: she may assign Billing and its people, not Platform or Omar.
    f.api("POST", f"/modules/{m['id']}/assignments", org.lead, 403, json={"target_type": "user", "target_ids": [org.omar.id]})
    f.api("POST", f"/modules/{m['id']}/assignments", org.lead, 403,
          json={"target_type": "department", "target_ids": [org.platform.id]})
    f.api("POST", f"/modules/{m['id']}/assignments", org.lead, 403,  # the designation includes Omar
          json={"target_type": "designation", "target_ids": [org.analyst.id]})
    dept = f.api("POST", f"/modules/{m['id']}/assignments", org.lead, 201,
                 json={"target_type": "department", "target_ids": [org.billing.id], "due_date": "2026-12-20"}).json()
    assert dept[0]["target_name"] == "Billing" and dept[0]["people"] == 2 and dept[0]["due_date"] == "2026-12-20"
    # Re-assigning the same target creates nothing new.
    assert f.api("POST", f"/modules/{m['id']}/assignments", org.lead, 201,
                 json={"target_type": "department", "target_ids": [org.billing.id]}).json() == []
    desig = f.api("POST", f"/modules/{m['id']}/assignments", admin, 201,
                  json={"target_type": "designation", "target_ids": [org.analyst.id]}).json()
    person = f.api("POST", f"/modules/{m['id']}/assignments", admin, 201,
                   json={"target_type": "user", "target_ids": [org.qm.id]}).json()
    rows = f.api("GET", f"/modules/{m['id']}/assignments", admin, 200).json()
    assert [(r["target_type"], r["target_name"]) for r in rows] == [
        ("department", "Billing"), ("designation", "Billing Analyst"), ("user", "Quinn Manager")]
    # Everyone covered appears in "my learning" exactly once.
    for u in (org.priya, org.raj, org.omar, org.qm):
        items = f.api("GET", "/my/learning", u, 200).json()["items"]
        assert [i["module"]["id"] for i in items] == [m["id"]], u.email
    via = f.api("GET", "/my/learning", org.priya, 200).json()["items"][0]["assigned_via"]
    assert {v["type"] for v in via} == {"department", "designation"}
    overview = f.api("GET", f"/modules/{m['id']}/learners", admin, 200).json()
    assert [r["full_name"] for r in overview["learners"]] == ["Omar Out", "Priya Raman", "Quinn Manager", "Raj Kumar"]
    assert overview["summary"] == {"learners": 4, "completed": 0, "verified": 0, "in_progress": 0, "not_started": 4,
                                   "completion_pct": 0.0}
    assert m["id"] in [x["id"] for x in f.api("GET", "/modules", admin, 200).json()
                       if x["assignment_count"] == 3]
    # Unassigning removes the module from the person's learning.
    f.api("DELETE", f"/modules/{m['id']}/assignments/{person[0]['id']}", admin, 200)
    f.api("DELETE", f"/modules/{m['id']}/assignments/{desig[0]['id']}", admin, 200)
    assert f.api("GET", "/my/learning", org.qm, 200).json()["items"] == []
    assert f.api("GET", "/my/learning", org.omar, 200).json()["items"] == []
    # Pending modules cannot be assigned.
    p = legacy_proposal(db, org.raj, "Proposal", ["x"])
    f.api("POST", f"/modules/{p['id']}/assignments", org.lead, 409, json={"target_type": "user", "target_ids": [org.priya.id]})


def test_my_learning_progress_verification_and_recommendations(f, org, admin, db, monkeypatch):
    monkeypatch.setattr(app_settings, "anthropic_api_key", "")
    m = _module(f, org.lead, org.raj, name="Refund basics", skill_id=org.skill.id)
    other = _module(f, org.lead, org.raj, name="Refund deep dive", skill_id=org.skill.id)
    doc = _upload(f, org.lead, m["id"], "policy.txt", MATERIAL.encode())
    f.api("POST", f"/modules/{m['id']}/assignments", org.lead, 201,
          json={"target_type": "user", "target_ids": [org.priya.id], "due_date": "2026-12-01"})
    # A related assessment: a fixed question on the module's skill, assigned to Priya.
    q = f.question(admin, "Within how many days can a refund be requested?", ["30", "60"], [0], skill_id=org.skill.id)
    a = f.assessment(admin, [q["id"]], [org.priya.id])
    f.schedule_once(admin, a["id"], "2026-12-08T10:00", 60)

    out = f.api("GET", "/my/learning", org.priya, 200)
    data = out.json()
    assert "is_correct" not in out.text and "storage_key" not in out.text
    assert data["summary"] == {"assigned": 1, "completed": 0, "in_progress": 0, "not_started": 1, "pending": 1,
                               "overdue": 1, "progress_pct": 0.0}
    item = data["items"][0]
    assert item["overdue"] and item["due_date"] == "2026-12-01" and len(item["materials"]) == 1
    assert item["module"]["skills"] == [{"id": org.skill.id, "name": "Refund handling"}]
    assert [r["name"] for r in item["related_assessments"]] == ["Weekly check"]
    # Priya has a gap of 4 on Refund handling: both modules mapped to it are recommended, the assigned one first.
    assert [(r["module_id"], r["assigned"]) for r in data["recommended"]] == [(m["id"], True), (other["id"], False)]

    # Progress: not assigned -> 403; bad status -> 422; a self-reported percent starts it but does not count.
    f.api("PUT", f"/my/learning/{other['id']}/progress", org.priya, 403, json={"status": "in_progress"})
    f.api("PUT", f"/my/learning/{m['id']}/progress", org.priya, 422, json={"status": "done"})
    p = f.api("PUT", f"/my/learning/{m['id']}/progress", org.priya, 200, json={"percent": 40}).json()
    assert p["status"] == "in_progress" and p["percent"] == 0 and p["started_at"]
    assert f.api("GET", "/my/learning", org.priya, 200).json()["summary"]["progress_pct"] == 0.0
    # Manager cannot verify an incomplete module; it cannot be marked complete before it is read.
    f.api("POST", f"/modules/{m['id']}/learners/{org.priya.id}/verify", org.lead, 409, json={})
    f.api("PUT", f"/my/learning/{m['id']}/progress", org.priya, 409, json={"status": "completed"})
    f.api("POST", f"/my/learning/{m['id']}/sections/reached", org.priya, 200,
          json={"material_id": doc["id"], "index": 0})
    p = f.api("PUT", f"/my/learning/{m['id']}/progress", org.priya, 200, json={"status": "completed"}).json()
    assert p["status"] == "completed" and p["percent"] == 100 and p["completed_at"]
    f.api("POST", f"/modules/{m['id']}/learners/{org.priya.id}/verify", org.priya, 403, json={})
    f.api("POST", f"/modules/{m['id']}/learners/{org.priya.id}/verify", org.omar, 403, json={})
    # Returned for more work, then completed again and verified.
    back = f.api("POST", f"/modules/{m['id']}/learners/{org.priya.id}/verify", org.lead, 200,
                 json={"approve": False, "note": "Please read the chargeback section"}).json()
    assert back["status"] == "in_progress" and back["completed_at"] is None and back["note"].startswith("Please")
    f.api("PUT", f"/my/learning/{m['id']}/progress", org.priya, 200, json={"status": "completed"})
    ok = f.api("POST", f"/modules/{m['id']}/learners/{org.priya.id}/verify", org.lead, 200, json={}).json()
    assert ok["verified_at"] and ok["verified_by_name"] == "Lena Lead"
    overview = f.api("GET", f"/modules/{m['id']}/learners", org.lead, 200).json()
    assert overview["summary"]["completed"] == 1 and overview["summary"]["verified"] == 1
    data = f.api("GET", "/my/learning", org.priya, 200).json()
    assert data["summary"]["completed"] == 1 and data["summary"]["progress_pct"] == 100.0 and data["summary"]["overdue"] == 0
    # Completed modules are no longer recommended; completion never changes the official level.
    assert [r["module_id"] for r in data["recommended"]] == [other["id"]]
    db.expire_all()
    prof = db.scalar(select(EmployeeSkillProfile).where(EmployeeSkillProfile.user_id == org.priya.id))
    assert prof is None or prof.current_level is None
    # Changing progress after verification clears the verification.
    again = f.api("PUT", f"/my/learning/{m['id']}/progress", org.priya, 200, json={"status": "in_progress"}).json()
    assert again["verified_at"] is None


# ---------------------------------------------------------------- source-based generation

class FakeMessages:
    def __init__(self, result):
        self.result, self.calls = result, []

    def create(self, **kw):
        self.calls.append(kw)
        return self.result


def _fake_client(monkeypatch, items):
    resp = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps({"questions": items}))])
    msgs = FakeMessages(resp)
    monkeypatch.setattr(app_settings, "anthropic_api_key", "sk-test-not-a-real-key")
    monkeypatch.setattr(question_ai, "_client", lambda: SimpleNamespace(messages=msgs))
    return msgs


def _item(qtype, title, options, difficulty="medium", scenario=""):
    return {"qtype": qtype, "difficulty": difficulty, "title": title, "scenario": scenario,
            "explanation": "The material says so.", "options": [{"text": t, "is_correct": c} for t, c in options]}


SOURCE_ITEMS = [
    _item("single", "Within how many days may a customer request a refund?",
          [("Thirty days", True), ("Seven days", False), ("Ninety days", False), ("One year", False)]),
    _item("true_false", "Chargebacks are processed as refunds.", [("True", False), ("False", True)], "easy"),
    _item("multiple", "Which statements match the refund policy?",
          [("Refunds reference the invoice", True), ("Duplicates are rejected", True), ("Refunds are unlimited", False),
           ("Chargebacks are refunds", False)], "hard"),
]


def test_use_material_without_material_is_refused(f, org, monkeypatch):
    msgs = _fake_client(monkeypatch, SOURCE_ITEMS)
    m = _module(f, org.lead, org.priya)
    f.api("POST", f"/modules/{m['id']}/materials/url", org.lead, 201, json={"title": "Docs", "url": "https://docs.example.com"})
    r = f.api("POST", f"/modules/{m['id']}/generate", org.lead, 422, json={"count": 3, "use_material": True}).json()
    assert "no learning material" in r["detail"] and r["code"] == "validation_error"
    assert msgs.calls == []  # nothing was sent to the model


def test_source_based_generation_with_claude(f, org, db, monkeypatch):
    msgs = _fake_client(monkeypatch, SOURCE_ITEMS)
    m = _module(f, org.lead, org.priya, skill_id=org.skill.id, objectives="Apply the refund policy")
    _upload(f, org.lead, m["id"], "policy.txt", MATERIAL.encode())
    out = f.api("POST", f"/modules/{m['id']}/generate", org.lead, 200, json={
        "count": 3, "use_material": True, "department_id": org.billing.id, "designation_id": org.analyst.id,
        "topic": "Refund rules", "question_types": ["single", "true_false", "multiple"], "scenario_complexity": "high",
        "difficulty_mix": {"easy": 1, "medium": 1, "hard": 1}}).json()
    assert out["generator"] == "ai" and out["created"] == 3 and out["material_used"] is True
    call = msgs.calls[0]
    prompt = call["messages"][0]["content"]
    assert "only use facts" in call["system"].lower() or "must be stated in the source" in call["system"]
    assert "Customers may request a refund within thirty days" in prompt and "<material>" in prompt
    assert "Billing" in prompt and "Billing Analyst" in prompt and "Refund rules" in prompt
    assert "Apply the refund policy" in prompt and "Refund handling" in prompt
    assert "- scenario:" not in prompt and "Use only these question types" in prompt
    db.expire_all()
    for x in out["questions"]:
        q = db.get(Question, x["id"])
        assert q.module_id == m["id"] and q.skill_id == org.skill.id and "from-material" in q.tags and q.status == "draft"
    # A requested type list filters what the model returns.
    msgs2 = _fake_client(monkeypatch, SOURCE_ITEMS + [_item("single", "Who handles chargebacks?",
                                                            [("Disputes team", True), ("Finance", False), ("Sales", False), ("Support", False)])])
    only_tf = f.api("POST", f"/modules/{m['id']}/generate", org.lead, 200,
                    json={"count": 2, "use_material": True, "question_types": ["single"]}).json()
    assert [x["qtype"] for x in only_tf["questions"]] == ["single"] and len(msgs2.calls) == 1


def test_material_truncation():
    text, cut = question_ai.truncate_material([("A", "word. " * 20000), ("B", "short text")], limit=10_000)
    assert cut and len(text) <= 10_000 + 40 and "### B\nshort text" in text
    assert question_ai.truncate_material([("A", "  ")]) == ("", False)


def test_material_generation_without_ai_uses_only_material(f, org, db, monkeypatch):
    monkeypatch.setattr(app_settings, "anthropic_api_key", "")
    m = _module(f, org.lead, org.priya, skill_id=org.skill.id)
    _upload(f, org.lead, m["id"], "policy.txt", MATERIAL.encode())
    out = f.api("POST", f"/modules/{m['id']}/generate", org.lead, 200, json={"count": 6, "use_material": True}).json()
    assert out["generator"] == "template" and out["material_used"] and out["created"] >= 4 and out["notice"]
    db.expire_all()
    vocab = MATERIAL.lower()
    for x in out["questions"]:
        q = db.get(Question, x["id"])
        assert q.qtype in ("single", "true_false") and "from-material" in q.tags
        opts = list(db.scalars(select(QuestionOption).where(QuestionOption.question_id == q.id)))
        right = next(o for o in opts if o.is_correct)
        if q.qtype == "single":
            assert right.text.lower() in vocab and all(o.text.lower() in vocab for o in opts)
        assert q.explanation.startswith("The material states:") and q.explanation[23:-1].lower() in vocab
    f.api("POST", f"/modules/{m['id']}/generate", org.lead, 422,
          json={"count": 2, "use_material": True, "question_types": ["scenario"]})


def test_skill_based_generation_without_module(f, org, admin, db, monkeypatch):
    monkeypatch.setattr(app_settings, "anthropic_api_key", "")
    body = {"count": 4, "skill_id": org.skill.id, "topic": "Partial refunds", "question_types": ["single", "true_false"]}
    f.api("POST", "/question-generator/generate", org.lead, 403, json=body)  # no question bank permission
    f.api("POST", "/question-generator/generate", org.priya, 403, json=body)
    f.api("POST", "/question-generator/generate", org.qm, 422, json={"count": 2})
    f.api("POST", "/question-generator/generate", org.qm, 422, json={**body, "use_material": True})
    out = f.api("POST", "/question-generator/generate", org.qm, 200, json=body).json()
    assert out["created"] == 4 and {x["qtype"] for x in out["questions"]} <= {"single", "true_false"}
    db.expire_all()
    for x in out["questions"]:
        q = db.get(Question, x["id"])
        assert q.module_id is None and q.skill_id == org.skill.id and "Partial refunds" in q.title
    drafts = f.api("GET", f"/question-generator/drafts?skill_id={org.skill.id}", org.qm, 200).json()
    assert {d["id"] for d in drafts} == {x["id"] for x in out["questions"]}
    assert all("is_correct" in o for d in drafts for o in d["options"])
    # Via module_id the generic endpoint behaves like the module endpoint.
    m = _module(f, org.lead, org.priya)
    via = f.api("POST", "/question-generator/generate", org.lead, 200, json={"count": 2, "module_id": m["id"]}).json()
    assert via["created"] == 2


def test_reject_and_regenerate_drafts(f, org, admin, db, monkeypatch):
    monkeypatch.setattr(app_settings, "anthropic_api_key", "")
    m = _module(f, org.lead, org.priya, skill_id=org.skill.id)
    drafts = f.api("POST", f"/modules/{m['id']}/generate", org.lead, 200, json={"count": 4}).json()["questions"]
    d0, d1 = drafts[0], drafts[1]
    f.api("POST", f"/question-generator/drafts/{d0['id']}/reject", org.priya, 403)
    f.api("POST", f"/question-generator/drafts/{d0['id']}/reject", org.omar, 403)
    assert f.api("POST", f"/question-generator/drafts/{d0['id']}/reject", org.lead, 200,
                 json={"reason": "Too vague"}).json() == {"id": d0["id"], "status": "rejected"}
    f.api("POST", f"/question-generator/drafts/{d0['id']}/reject", org.lead, 409)
    # Approving "all drafts" never revives a rejected question.
    f.api("POST", f"/modules/{m['id']}/questions/approve", org.lead, 200, json={"question_ids": [d0["id"]]})
    db.expire_all()
    assert db.get(Question, d0["id"]).status == "rejected"
    # Regenerate replaces one draft with a new one of the same type and difficulty.
    r = f.api("POST", f"/question-generator/drafts/{d1['id']}/regenerate", org.lead, 200).json()
    assert r["replaced_id"] == d1["id"] and r["question"]["id"] not in {d["id"] for d in drafts}
    assert r["question"]["qtype"] == d1["qtype"] and r["question"]["difficulty"] == d1["difficulty"]
    assert r["question"]["status"] == "draft" and r["question"]["module_id"] == m["id"]
    db.expire_all()
    assert db.get(Question, d1["id"]).status == "rejected"
    counts = f.api("GET", f"/modules?user_id={org.priya.id}", org.lead, 200).json()[0]["question_counts"]
    assert counts["draft"] == 3
    # Rejected questions are never allocatable (only active questions are), even after "approve all".
    f.api("POST", f"/modules/{m['id']}/questions/approve", org.lead, 200, json={})
    db.expire_all()
    statuses = {q.id: q.status for q in db.scalars(select(Question).where(Question.module_id == m["id"]))}
    assert statuses[d0["id"]] == statuses[d1["id"]] == "rejected"
    assert sorted(statuses.values()).count("active") == 3
    f.api("POST", f"/question-generator/drafts/{drafts[2]['id']}/regenerate", org.lead, 409)  # now active


# ---------------------------------------------------------------- skill intelligence

def test_skill_fields_and_matrix_intelligence(f, org, admin, db):
    s = f.api("PUT", f"/skills/{org.skill.id}", admin, 200, json={
        "name": "Refund handling", "default_required_level": 3, "target_proficiency": 4, "difficulty": "hard",
        "reassessment_days": 30}).json()
    assert (s["target_proficiency"], s["difficulty"], s["reassessment_days"]) == (4, "hard", 30)
    f.api("PUT", f"/skills/{org.skill.id}", admin, 422, json={"name": "Refund handling", "difficulty": "extreme"})
    m = _module(f, org.lead, org.raj, name="Refund basics", skill_id=org.skill.id)
    assert f.api("GET", "/skills", admin, 200).json()[[x["id"] for x in f.api("GET", "/skills", admin, 200).json()]
                                                       .index(org.skill.id)]["modules"] == [{"id": m["id"], "name": "Refund basics"}]

    uid = org.priya.id
    # Nothing assessed yet.
    row = f.api("GET", f"/employees/{uid}/skills", org.priya, 200).json()[0]
    assert row["previous_level"] is None and row["improvement_pct"] is None and row["last_assessment_date"] is None
    assert row["next_reassessment_date"] is None and row["recommended_modules"][0]["module_id"] == m["id"]

    clock.set_now(ist(2026, 9, 1, 10))
    set_rating(db, admin.id, uid, org.skill.id, "official", 2, "Baseline")
    db.add(SkillEvidence(user_id=uid, skill_id=org.skill.id, source_type="assessment", score=45, at=clock.now()))
    db.commit()
    clock.set_now(ist(2026, 11, 20, 10))
    db.add(SkillEvidence(user_id=uid, skill_id=org.skill.id, source_type="assessment", score=72, at=clock.now()))
    set_rating(db, admin.id, uid, org.skill.id, "official", 3, "Improved")
    db.commit()
    clock.set_now(ist(2026, 12, 7, 10))
    row = f.api("GET", f"/employees/{uid}/skills", org.priya, 200).json()[0]
    assert row["current_level"] == 3 and row["previous_level"] == 2 and row["improvement_pct"] == 50.0
    assert row["last_assessment_date"].startswith("2026-11-20")
    assert row["next_reassessment_date"] == "2026-12-20" and row["reassessment_due"] is False
    assert row["target_proficiency"] == 4 and row["difficulty"] == "hard"
    assert [r["module_id"] for r in row["recommended_modules"]] == [m["id"]]  # gap 1 to the required level 4
    # Default interval: 90 days.
    f.api("PUT", f"/skills/{org.skill.id}", admin, 200, json={"name": "Refund handling", "reassessment_days": None})
    row = f.api("GET", f"/employees/{uid}/skills", org.priya, 200).json()[0]
    assert row["next_reassessment_date"] == (ist(2026, 11, 20, 10) + timedelta(days=90)).date().isoformat()
    # Team matrix still works (without recommendations).
    assert f.api("GET", f"/skills/matrix?department_id={org.billing.id}", org.lead, 200).json()["employees"]


def test_skill_history_and_strongest_weakest(f, org, admin, db):
    uid = org.priya.id
    db.add(DepartmentCompetency(department_id=org.billing.id, skill_id=org.other_skill.id, required_level=2))
    db.commit()
    clock.set_now(ist(2026, 10, 1, 10))
    set_rating(db, admin.id, uid, org.skill.id, "official", 2, "Start")
    set_rating(db, admin.id, uid, org.other_skill.id, "official", 4, "Strong")
    db.add(SkillEvidence(user_id=uid, skill_id=org.skill.id, source_type="assessment", score=40, at=clock.now()))
    db.commit()
    clock.set_now(ist(2026, 11, 1, 10))
    set_rating(db, admin.id, uid, org.skill.id, "official", 3, "Better")
    db.add(SkillEvidence(user_id=uid, skill_id=org.skill.id, source_type="assessment", score=65, at=clock.now()))
    db.commit()
    clock.set_now(ist(2026, 12, 7, 10))

    h = f.api("GET", f"/employees/{uid}/skills/history", org.priya, 200).json()
    by = {s["skill"]: s for s in h["skills"]}
    pts = by["Refund handling"]["points"]
    assert [p["kind"] for p in pts] == ["official", "assessment", "official", "assessment"]
    assert [p["level"] for p in pts if p["kind"] == "official"] == [2, 3]
    assert [p["score"] for p in pts if p["kind"] == "assessment"] == [40, 65]
    assert by["Refund handling"]["previous_level"] == 2 and by["Refund handling"]["improvement_pct"] == 50.0
    assert h["strongest"][0]["skill"] == "Ledgers" and h["strongest"][0]["margin"] == 2
    assert h["weakest"][0]["skill"] == "Refund handling" and h["weakest"][0]["margin"] == -1
    one = f.api("GET", f"/employees/{uid}/skills/history?skill_id={org.skill.id}", org.priya, 200).json()
    assert [s["skill_id"] for s in one["skills"]] == [org.skill.id]
    # Access: the employee, managers in scope; not colleagues or out-of-scope people.
    f.api("GET", f"/employees/{uid}/skills/history", org.lead, 200)
    f.api("GET", f"/employees/{uid}/skills/history", org.raj, 403)
    f.api("GET", f"/employees/{uid}/skills/history", org.omar, 403)

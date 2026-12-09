"""AI question generation inputs and source-based generation: the extracted text of the module's material is
really sent, every generated question carries a source reference, questions the material does not support are
dropped by the relevance check, and the template fallback says plainly that AI is not configured."""
import json
from types import SimpleNamespace

from sqlalchemy import select

from app.core.config import settings as app_settings
from app.integrations.ai import question_ai
from app.models import Question

from .test_learning import MATERIAL, _module, _upload, org  # noqa: F401  (org is a fixture)
from .test_modules import _fake_client, _item


def _resp(items):
    return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps({"questions": items}))])


def _sourced(item, material, excerpt):
    return {**item, "source_material": material, "source_excerpt": excerpt}


def test_material_text_reaches_prompt_and_relevance_filters(f, org, db, monkeypatch):  # noqa: F811
    m = _module(f, org.lead, org.priya)
    doc = _upload(f, org.lead, m["id"], "refunds.txt", MATERIAL.encode(), title="Refund handbook")
    header = f"Refund handbook (material #{doc['id']})"
    good = _sourced(_item("single", "Within how many days of the original invoice date may customers request a refund?",
                          [("Thirty days", True), ("Seven days", False), ("Ninety days", False), ("One year", False)]),
                    header, "Customers may request a refund within thirty days of the original invoice date.")
    invented = _sourced(_item("single", "Which cryptocurrency wallet does treasury use for quarterly payroll bonuses?",
                              [("Bitcoin vault", True), ("Ethereum hub", False), ("Solana pool", False), ("Dogecoin", False)]),
                        header, "Treasury pays quarterly bonuses from the Bitcoin vault.")
    msgs = _fake_client(monkeypatch, _resp([good, invented]))
    out = f.api("POST", f"/modules/{m['id']}/generate", org.lead, 200, json={
        "count": 2, "use_material": True, "question_types": ["single"], "department_id": org.billing.id,
        "designation_id": org.analyst.id, "skill_id": org.skill.id, "topic": "Refund rules",
        "difficulty_mix": {"easy": 0, "medium": 2, "hard": 0}}).json()
    prompt = msgs.calls[0]["messages"][0]["content"]
    assert "within thirty days of the original invoice date" in prompt and f"### {header}" in prompt
    assert "Billing" in prompt and "Billing Analyst" in prompt and "Refund handling" in prompt and "Refund rules" in prompt
    assert msgs.calls[0]["system"] == question_ai.SOURCE_SYSTEM_PROMPT
    assert out["generator"] == "ai" and out["created"] == 1 and out["dropped_irrelevant"] == 1
    assert out["sources"] == [{"material_id": doc["id"], "title": "Refund handbook"}]
    assert "not supported by the material" in out["notice"]
    q = db.get(Question, out["questions"][0]["id"])
    assert q.status == "draft" and q.source == "ai" and q.skill_id == org.skill.id
    assert q.source_ref["material_id"] == doc["id"] and q.source_ref["material"] == "Refund handbook"
    assert "thirty days" in q.source_ref["excerpt"] and q.source_ref["relevance"] >= 0.5
    assert not db.scalar(select(Question).where(Question.title.like("%cryptocurrency%")))


def test_template_fallback_says_ai_not_configured(f, org, db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(app_settings, "anthropic_api_key", "")
    m = _module(f, org.lead, org.priya)
    doc = _upload(f, org.lead, m["id"], "refunds.txt", MATERIAL.encode(), title="Refund handbook")
    out = f.api("POST", f"/modules/{m['id']}/generate", org.lead, 200, json={
        "count": 3, "use_material": True, "question_types": ["single", "true_false"]}).json()
    assert out["generator"] == "template" and out["ai_configured"] is False
    assert "AI generation is not configured" in out["notice"] and out["created"] == 3
    for x in out["questions"]:
        q = db.get(Question, x["id"])
        assert q.source == "template" and q.status == "draft"
        assert q.source_ref["material_id"] == doc["id"] and q.source_ref["excerpt"] in " ".join(MATERIAL.split())
    # Topic-only generation without a key: no material, still no claim of AI.
    plain = f.api("POST", f"/modules/{m['id']}/generate", org.lead, 200, json={"count": 2}).json()
    assert plain["generator"] == "template" and "not configured" in plain["notice"]
    assert {db.get(Question, x["id"]).source_ref["generator"] for x in plain["questions"]} == {"template"}


def test_material_needs_text_and_active_module(f, org, monkeypatch):  # noqa: F811
    monkeypatch.setattr(app_settings, "anthropic_api_key", "")
    m = _module(f, org.lead, org.priya)
    r = f.api("POST", f"/modules/{m['id']}/generate", org.lead, 422, json={"count": 2, "use_material": True})
    assert "no learning material" in r.text

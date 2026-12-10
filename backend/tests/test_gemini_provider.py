"""Gemini as the AI provider: chosen by configuration, called over REST (Interactions API), never breaks a flow."""
import json
from types import SimpleNamespace

import pytest

from app.core.config import settings
from app.integrations.ai import gemini, provider, question_ai, review_summary
from app.modules.question_generation.service import generator_status

CTX = SimpleNamespace(name="Deployments", description="Release process", topics=["Rollbacks"])
ITEM = {"qtype": "single", "difficulty": "easy", "title": "What is a rollback?", "scenario": "", "explanation": "x",
        "options": [{"text": "Undo a release", "is_correct": True}, {"text": "A new feature", "is_correct": False}],
        "source_material": "", "source_excerpt": ""}


def _interaction(text, status="completed"):
    return {"id": "v1_x", "status": status, "steps": [{"type": "thought", "content": []},
                                                       {"type": "model_output", "content": [{"type": "text", "text": text}]}]}


class _Resp:
    def __init__(self, body, code=200):
        self._body, self.status_code = body, code

    def json(self):
        return self._body


@pytest.fixture()
def keys(monkeypatch):
    def set_keys(anthropic="", gemini_key="", prefer=""):
        monkeypatch.setattr(settings, "anthropic_api_key", anthropic)
        monkeypatch.setattr(settings, "gemini_api_key", gemini_key)
        monkeypatch.setattr(settings, "ai_provider", prefer)
    return set_keys


@pytest.fixture()
def calls(monkeypatch):
    """Replaces the HTTP call; `calls.reply` is what the next request gets back."""
    box = SimpleNamespace(sent=[], reply=_Resp(_interaction("ok")))

    def post(url, **kw):
        box.sent.append({"url": url, **kw})
        if isinstance(box.reply, Exception):
            raise box.reply
        return box.reply
    monkeypatch.setattr(gemini, "_post", post)
    return box


def test_no_key_means_no_ai(keys):
    keys()
    assert provider.active() is None
    assert question_ai.ai_available() is False
    assert generator_status() == {"ai_available": False, "model": None, "provider": None}


def test_a_gemini_key_alone_selects_gemini(keys):
    keys(gemini_key="g-test")
    assert provider.active() == "gemini"
    assert question_ai.ai_available() is True and review_summary.ai_available() is True
    assert generator_status() == {"ai_available": True, "model": settings.gemini_model, "provider": "gemini"}


def test_with_both_keys_the_setting_decides(keys):
    keys(anthropic="a-test", gemini_key="g-test")
    assert provider.active() == "anthropic"
    keys(anthropic="a-test", gemini_key="g-test", prefer="gemini")
    assert provider.active() == "gemini"
    keys(anthropic="a-test", prefer="gemini")  # the preferred provider has no key: use the one that does
    assert provider.active() == "anthropic"


def test_the_request_follows_the_interactions_api(keys, calls):
    keys(gemini_key="g-test")
    schema = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}
    assert gemini.complete("be brief", "hello", schema=schema, max_tokens=123, timeout=9) == "ok"
    sent = calls.sent[0]
    assert sent["url"] == "https://generativelanguage.googleapis.com/v1beta/interactions"
    assert sent["headers"]["x-goog-api-key"] == "g-test"
    assert sent["timeout"] == 9
    body = sent["json"]
    assert body["model"] == settings.gemini_model
    assert body["system_instruction"] == "be brief" and body["input"] == "hello"
    assert body["store"] is False  # prompts carry internal material: not kept on the provider's side
    assert body["generation_config"] == {"max_output_tokens": 123}
    assert body["response_format"] == {"type": "text", "mime_type": "application/json", "schema": schema}
    assert "g-test" not in json.dumps(body) and "g-test" not in sent["url"]


def test_plain_text_requests_send_no_response_format(keys, calls):
    keys(gemini_key="g-test")
    gemini.complete("s", "p", max_tokens=10, timeout=5)
    assert "response_format" not in calls.sent[0]["json"]


@pytest.mark.parametrize("reply", [
    _Resp(_interaction("x", status="failed")),
    _Resp({"error": {"message": "quota"}}, code=429),
    _Resp({"status": "completed", "steps": []}),
    RuntimeError("network down"),
])
def test_any_failure_returns_none(keys, calls, reply):
    keys(gemini_key="g-test")
    calls.reply = reply
    assert gemini.complete("s", "p", max_tokens=10, timeout=5) is None


def test_questions_are_generated_through_gemini(keys, calls):
    keys(gemini_key="g-test")
    calls.reply = _Resp(_interaction(json.dumps({"questions": [ITEM]})))
    assert question_ai.generate_items(CTX, ["easy"]) == [ITEM]
    body = calls.sent[0]["json"]
    assert body["system_instruction"] == question_ai.SYSTEM_PROMPT
    assert "Deployments" in body["input"]
    assert body["response_format"]["schema"]["required"] == ["questions"]


def test_unusable_gemini_output_falls_back_to_templates(keys, calls):
    keys(gemini_key="g-test")
    calls.reply = _Resp(_interaction("not json"))
    assert question_ai.generate_items(CTX, ["easy"]) is None


def test_questions_are_reviewed_through_gemini(keys, calls):
    keys(gemini_key="g-test")
    calls.reply = _Resp(_interaction(json.dumps({"reviews": [{"index": 0, "passed": True, "reason": "fine"}]})))
    out = question_ai.ai_review("Deployments", [ITEM, ITEM])
    assert out == [{"index": 0, "passed": True, "reason": "fine"}, {"index": 1, "passed": False, "reason": "Not reviewed"}]


def test_the_monthly_summary_is_drafted_through_gemini(keys, calls):
    keys(gemini_key="g-test")
    calls.reply = _Resp(_interaction("  Went well.  "))
    assert review_summary.draft_summary({"score": 80}) == "Went well."
    assert calls.sent[0]["json"]["system_instruction"] == review_summary.SYSTEM_PROMPT
    calls.reply = RuntimeError("down")
    assert review_summary.draft_summary({"score": 80}) is None

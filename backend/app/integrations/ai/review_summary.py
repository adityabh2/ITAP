"""Claude as a drafting aid for the monthly performance summary.

`draft_summary` returns plain text, or None whenever the AI path cannot be used (no key, SDK missing, API error,
refusal, empty output); the caller then falls back to the deterministic template in
``modules.performance.service``. The draft is never shown to the employee until a manager edits/approves it, and it
never influences the rating.
"""
import json
import logging

from ...core.config import settings
from . import gemini, provider, usage

log = logging.getLogger("itap.review_summary")

SYSTEM_PROMPT = (
    "You draft short, factual monthly performance summaries for a manager to edit. Use only the evidence given. "
    "Do not invent achievements, numbers or names. Do not state or suggest an overall rating. Be specific, neutral "
    "and constructive. Write 3 short paragraphs in plain text (no markdown): what went well, what needs "
    "development, and the focus for next month.")


def ai_available() -> bool:
    return provider.active() is not None


def draft_summary(facts: dict) -> str | None:
    """Plain-text summary drafted from `facts` (component scores, comparison, development areas), or None."""
    if not ai_available():
        return None
    prompt = "Evidence for this month (JSON):\n" + json.dumps(facts, default=str)
    if provider.active() == "gemini":
        return (gemini.complete(SYSTEM_PROMPT, prompt, max_tokens=800, timeout=30, purpose="review_summary") or "").strip() or None
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=30, max_retries=1)
        with usage.track("review_summary", "anthropic", settings.question_gen_model) as call:
            response = client.messages.create(
                model=settings.question_gen_model,
                max_tokens=800,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": prompt}],
            )
            call.answered(response)
    except Exception as e:  # noqa: BLE001 - the AI path must never break the review
        log.warning("Review summary: Claude call failed (%s); using the template", type(e).__name__)
        return None
    if response.stop_reason not in ("end_turn", "stop_sequence"):
        return None
    text = "".join(getattr(b, "text", "") for b in response.content if getattr(b, "type", None) == "text").strip()
    return text or None

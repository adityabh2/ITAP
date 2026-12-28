"""Gemini over REST (Interactions API): one call in, text out.

`complete` returns the model's text, or None whenever the call cannot be used (HTTP error, network error, an
interaction that did not complete, no text). Callers treat None exactly like "no AI": they fall back to the built-in
behaviour. The API key travels only in the `x-goog-api-key` header; it is never logged and never put in a URL.
`store` is false so prompts (which can carry internal learning material) are not kept on the provider's side.
"""
import logging
import time

import httpx

from ...core.config import settings
from . import saved_key, usage

log = logging.getLogger("itap.gemini")

AGAIN = (429, 500, 502, 503, 504)  # busy for a moment: tried once more
PAUSE = 1.0  # seconds before that
URL = "https://generativelanguage.googleapis.com/v1beta/interactions"


def _post(url: str, **kw):
    return httpx.post(url, **kw)


def credentials() -> tuple[str, str]:
    """(key, model): what an administrator saved, else the server's configuration."""
    s = saved_key.current()
    return (s.key, s.model or settings.gemini_model) if s else (settings.gemini_api_key, settings.gemini_model)


def check(key: str, model: str) -> tuple[str, str]:
    """Try a key with one tiny request: ("ok" | "refused" | "unknown", a sentence for the administrator)."""
    body = {"model": model, "input": "Reply with OK", "store": False, "generation_config": {"max_output_tokens": 16}}
    try:
        r = _post(URL, json=body, timeout=15, headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    except Exception as e:  # noqa: BLE001
        log.warning("Gemini could not be reached (%s)", type(e).__name__)
        return "unknown", "Google could not be reached, so the key was not tried."
    if r.status_code == 200:
        return "ok", "Google accepted the key."
    try:
        text = str(r.json()).lower()
    except Exception:  # noqa: BLE001
        text = ""
    if r.status_code in (401, 403) or "api key" in text or "api_key" in text:
        return "refused", "Google did not accept this key."
    if r.status_code == 404:
        return "refused", f"Google does not know the model “{model}”."
    if r.status_code == 429:
        return "unknown", "Google knows the key, but its limit is used up for now."
    return "unknown", f"Google answered with an error ({r.status_code}), so the key could not be confirmed."


def complete(system: str, prompt: str, *, max_tokens: int, timeout: float, schema: dict | None = None, purpose: str = "questions") -> str | None:
    """`schema` (JSON Schema) asks for a JSON reply that follows it; without it the reply is plain text."""
    key, model = credentials()
    body: dict = {"model": model, "system_instruction": system, "input": prompt, "store": False,
                  "generation_config": {"max_output_tokens": max_tokens}}
    if schema is not None:
        body["response_format"] = {"type": "text", "mime_type": "application/json", "schema": schema}
    with usage.track(purpose, "gemini", model) as call:
        try:
            r = _send(call, body, timeout, key)
            if r.status_code != 200:
                log.warning("Gemini returned HTTP %s", r.status_code)
                call.fail(f"HTTP {r.status_code}")
                return None
            data = r.json()
        except Exception as e:  # noqa: BLE001 - the AI path must never break the caller
            log.warning("Gemini call failed (%s)", type(e).__name__)
            call.fail(type(e).__name__)
            return None
        call.tokens(data.get("usage"))
        if data.get("status") != "completed":
            log.warning("Gemini interaction ended as %s", data.get("status"))
            call.fail("Answer not completed")
            return None
        outputs = [s for s in data.get("steps") or [] if isinstance(s, dict) and s.get("type") == "model_output"]
        text = "".join(c.get("text") or "" for c in (outputs[-1].get("content") or [] if outputs else [])
                       if isinstance(c, dict) and c.get("type") == "text")
        if not text:
            call.fail("Empty answer")
        return text or None


def _send(call: usage.Call, body: dict, timeout: float, key: str):
    """One request, and one more when Google is busy or could not be reached. A call that timed out is not repeated."""
    headers = {"x-goog-api-key": key, "Content-Type": "application/json"}
    try:
        r = _post(URL, json=body, timeout=timeout, headers=headers)
        if r.status_code not in AGAIN:
            return r
    except httpx.ConnectError:
        pass
    call.tries = 2
    time.sleep(PAUSE)
    return _post(URL, json=body, timeout=timeout, headers=headers)

"""Gemini over REST (Interactions API): one call in, text out.

`complete` returns the model's text, or None whenever the call cannot be used (HTTP error, network error, an
interaction that did not complete, no text). Callers treat None exactly like "no AI": they fall back to the built-in
behaviour. The API key travels only in the `x-goog-api-key` header; it is never logged and never put in a URL.
`store` is false so prompts (which can carry internal learning material) are not kept on the provider's side.
"""
import logging

import httpx

from ...core.config import settings

log = logging.getLogger("itap.gemini")

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"


def _post(url: str, **kw):
    return httpx.post(url, **kw)


def complete(system: str, prompt: str, *, max_tokens: int, timeout: float, schema: dict | None = None) -> str | None:
    """`schema` (JSON Schema) asks for a JSON reply that follows it; without it the reply is plain text."""
    body: dict = {"model": settings.gemini_model, "system_instruction": system, "input": prompt, "store": False,
                  "generation_config": {"max_output_tokens": max_tokens}}
    if schema is not None:
        body["response_format"] = {"type": "text", "mime_type": "application/json", "schema": schema}
    try:
        r = _post(URL, json=body, timeout=timeout,
                  headers={"x-goog-api-key": settings.gemini_api_key, "Content-Type": "application/json"})
        if r.status_code != 200:
            log.warning("Gemini returned HTTP %s", r.status_code)
            return None
        data = r.json()
    except Exception as e:  # noqa: BLE001 - the AI path must never break the caller
        log.warning("Gemini call failed (%s)", type(e).__name__)
        return None
    if data.get("status") != "completed":
        log.warning("Gemini interaction ended as %s", data.get("status"))
        return None
    outputs = [s for s in data.get("steps") or [] if isinstance(s, dict) and s.get("type") == "model_output"]
    if not outputs:
        return None
    text = "".join(c.get("text") or "" for c in outputs[-1].get("content") or []
                   if isinstance(c, dict) and c.get("type") == "text")
    return text or None

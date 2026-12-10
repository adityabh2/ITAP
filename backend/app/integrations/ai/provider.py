"""Which AI provider the installation uses. Two are supported: Claude (ANTHROPIC_API_KEY) and Gemini (GEMINI_API_KEY).

With one key set, that provider is used. With both, AI_PROVIDER ("anthropic" or "gemini") decides and Claude is the
default. With none, every AI feature falls back to its built-in, non-AI behaviour.
"""
from ...core.config import settings

PROVIDERS = ("anthropic", "gemini")


def _usable(name: str) -> bool:
    if name == "gemini":
        return bool(settings.gemini_api_key)
    if not settings.anthropic_api_key:
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def active() -> str | None:
    """"anthropic", "gemini" or None when no key is configured."""
    prefer = (settings.ai_provider or "").strip().lower()
    order = [prefer] + [p for p in PROVIDERS if p != prefer] if prefer in PROVIDERS else list(PROVIDERS)
    return next((p for p in order if _usable(p)), None)


def model() -> str | None:
    p = active()
    return settings.gemini_model if p == "gemini" else settings.question_gen_model if p == "anthropic" else None

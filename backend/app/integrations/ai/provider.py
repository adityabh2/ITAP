"""Which AI provider the installation uses. Two are supported: Claude (ANTHROPIC_API_KEY) and Gemini (GEMINI_API_KEY).

A Gemini key that an administrator saved in the settings (saved_key.py) comes before all of this. Otherwise:
with one key set, that provider is used. With both, AI_PROVIDER ("anthropic" or "gemini") decides and Claude is the
default. With none, every AI feature falls back to its built-in, non-AI behaviour.
"""
from ...core.config import settings
from . import saved_key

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
    if saved_key.current():
        return "gemini"
    prefer = (settings.ai_provider or "").strip().lower()
    order = [prefer] + [p for p in PROVIDERS if p != prefer] if prefer in PROVIDERS else list(PROVIDERS)
    return next((p for p in order if _usable(p)), None)


def model() -> str | None:
    p = active()
    if p == "gemini":
        from .gemini import credentials
        return credentials()[1]
    return settings.question_gen_model if p == "anthropic" else None

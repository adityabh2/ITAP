"""The Gemini key an administrator saved in the settings. It is used instead of the server's own configuration.

It is kept encrypted in system_settings and never leaves the server. The API and the worker are separate processes, so each
looks again after a few seconds; a replaced key works everywhere without a restart."""
import logging
import time
from dataclasses import dataclass

from sqlalchemy import select

from ...core.crypto import decrypt_str
from ...database import session as db_session

log = logging.getLogger("itap.ai")

SETTING = "ai.gemini"
LOOK_AGAIN = 15.0  # seconds


@dataclass(frozen=True)
class SavedKey:
    key: str
    model: str | None

    def __repr__(self) -> str:  # never in a log or a traceback
        return "SavedKey(…)"


_seen: tuple[float, SavedKey | None] | None = None


def forget() -> None:
    global _seen
    _seen = None


def current() -> SavedKey | None:
    global _seen
    if _seen is not None and time.monotonic() < _seen[0]:
        return _seen[1]
    found = None
    try:
        from ...models import SystemSetting
        with db_session.SessionLocal() as db:
            v = db.scalar(select(SystemSetting.value).where(SystemSetting.key == SETTING))
        if v:
            found = SavedKey(decrypt_str(v["key_encrypted"]), v.get("model"))
    except Exception as e:  # noqa: BLE001 - the AI path must never break the caller
        log.warning("The saved AI key could not be read (%s)", type(e).__name__)
    _seen = (time.monotonic() + LOOK_AGAIN, found)
    return found

"""The Gemini key administrators enter, replace and remove themselves. The key goes in and is never shown again."""
import re

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.config import settings
from ...core.crypto import encrypt_str
from ...core.security import CurrentUser
from ...integrations.ai import gemini, provider, saved_key
from ...models import SystemSetting, User
from ...services.audit import audit

MODEL = re.compile(r"^[a-z0-9][a-z0-9.\-]{2,63}$")
KEY = re.compile(r"^[\x21-\x7e]{20,300}$")


class AiKeyIn(BaseModel):
    # Checked in `save`, not here: a validation error would repeat what was typed.
    key: str | None = None   # empty: keep the saved key and change only the model
    model: str | None = None


def _row(db: Session) -> SystemSetting | None:
    return db.scalar(select(SystemSetting).where(SystemSetting.key == saved_key.SETTING))


def get(db: Session) -> dict:
    v = (r.value if (r := _row(db)) else None) or {}
    by = db.get(User, v["saved_by"]) if v.get("saved_by") else None
    return {"provider": provider.active(), "model": provider.model(), "saved": bool(v), "ending": v.get("ending"),
            "saved_at": v.get("saved_at"), "saved_by": by.full_name if by else None,
            "server_key": bool(settings.gemini_api_key or settings.anthropic_api_key), "default_model": settings.gemini_model}


def save(db: Session, cu: CurrentUser, body: AiKeyIn) -> dict:
    """The new key is tried first. One that Google refuses is not saved, so the key in use keeps working."""
    row, key, model = _row(db), (body.key or "").strip(), (body.model or "").strip() or None
    if key and not KEY.match(key):
        raise HTTPException(422, "This does not look like an API key. Copy the whole key, without spaces.")
    if model and not MODEL.match(model):
        raise HTTPException(422, "The model name may only have small letters, digits, dots and dashes, such as gemini-3.8-flash")
    if not key:
        saved_key.forget()
        now = saved_key.current()
        if row is None or now is None:
            raise HTTPException(422, "Enter the Gemini API key")
        key = now.key
    verdict, message = gemini.check(key, model or settings.gemini_model)
    if verdict == "refused":
        raise HTTPException(422, f"{message} Nothing was changed.")
    old = dict(row.value) if row else {}
    new = {"key_encrypted": encrypt_str(key), "model": model, "ending": key[-4:], "saved_at": clock.now().isoformat(), "saved_by": cu.id}
    if row:
        row.value = new
    else:
        db.add(SystemSetting(key=saved_key.SETTING, value=new))
    audit(db, cu.id, "ai.key_save", "system_setting", saved_key.SETTING, None,
          {"replaced": bool(old), "key_changed": bool((body.key or "").strip()), "model": model or settings.gemini_model})
    db.commit()
    saved_key.forget()
    return {**get(db), "check": {"ok": verdict == "ok", "message": message}}


def test(db: Session) -> dict:
    saved_key.forget()
    if provider.active() != "gemini":
        raise HTTPException(409, "Enter a Gemini API key first")
    key, model = gemini.credentials()
    verdict, message = gemini.check(key, model)
    return {"ok": verdict == "ok", "message": message}


def remove(db: Session, cu: CurrentUser) -> dict:
    row = _row(db)
    if row is None:
        raise HTTPException(409, "No key is saved here")
    db.delete(row)
    audit(db, cu.id, "ai.key_remove", "system_setting", saved_key.SETTING)
    db.commit()
    saved_key.forget()
    return get(db)

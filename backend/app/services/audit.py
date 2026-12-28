from contextvars import ContextVar
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session
from fastapi import Request

from ..core import clock
from ..models import AuditLog

SENSITIVE = {"password", "password_hash", "password_encrypted", "key_encrypted", "api_key", "token_hash", "session_token"}

# Request context for audit rows (user agent, client IP), set by `audit_request_context` on routers that use it.
# Rows written outside such a request simply leave these empty.
_request_ctx: ContextVar[dict | None] = ContextVar("audit_request_ctx", default=None)


async def audit_request_context(request: Request) -> None:
    """Router dependency (async, so the value is visible to the sync endpoint that runs after it): remember the
    caller's user agent and IP for every audit row written while handling this request."""
    _request_ctx.set({"user_agent": (request.headers.get("user-agent") or "")[:300] or None,
                      "ip": request.client.host if request.client else None})


def _request_id() -> str | None:
    try:
        from ..core.logging import request_id_var
        rid = request_id_var.get()
    except Exception:  # noqa: BLE001
        return None
    return None if not rid or rid == "-" else rid[:64]


def _clean(values: dict | None) -> dict | None:
    if values is None:
        return None
    out = {}
    for k, v in values.items():
        if k in SENSITIVE:
            out[k] = "***"
        elif isinstance(v, (datetime, date)):
            out[k] = v.isoformat()
        elif isinstance(v, (str, int, float, bool, list, dict)) or v is None:
            out[k] = v
        else:
            out[k] = str(v)
    return out


def snapshot(obj: Any, fields: list[str]) -> dict:
    return {f: getattr(obj, f) for f in fields}


def audit(db: Session, actor_id: int | None, action: str, entity_type: str, entity_id: Any = None,
          old: dict | None = None, new: dict | None = None, ip: str | None = None,
          user_agent: str | None = None, request_id: str | None = None) -> None:
    """Adds an audit row to the current transaction (committed with the change it describes). `user_agent`, `ip`
    and `request_id` default to the current request's (when known)."""
    ctx = _request_ctx.get() or {}
    ip = ip or ctx.get("ip")
    user_agent = (user_agent or ctx.get("user_agent") or None)
    request_id = request_id or _request_id()
    if old and new:
        changed = {k for k in set(old) | set(new) if old.get(k) != new.get(k)}
        old = {k: old.get(k) for k in changed}
        new = {k: new.get(k) for k in changed}
    db.add(AuditLog(
        actor_id=actor_id, action=action, entity_type=entity_type,
        entity_id=None if entity_id is None else str(entity_id),
        old_values=_clean(old), new_values=_clean(new), ip_address=ip, at=clock.now(),
        user_agent=user_agent[:300] if user_agent else None, request_id=request_id,
    ))

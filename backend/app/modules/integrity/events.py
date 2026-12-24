"""Server-recorded security events (ProctoringEvent with source "server").

They are facts the server observed (an old exam session rejected, a takeover, someone probing another person's
attempt, an API flood). They are shown to reviewers and feed the risk score, but they NEVER count towards the
warning policy and never auto-submit an attempt.

`record_server_event` commits on its own (callers usually raise an error right after it, which would otherwise roll
the event back) and de-duplicates: the same event for the same attempt (or actor) and key is stored at most once per
THROTTLE_SECONDS.
"""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...models import Attempt, ProctoringEvent

SERVER_EVENTS: dict[str, str] = {
    "session_superseded": "medium",
    "unauthorized_access": "high",
    "multiple_sessions": "high",
    "suspicious_api_activity": "medium",
    "heartbeat_lost": "medium",  # a proctored exam page stopped saying that its devices are on
}
THROTTLE_SECONDS = 60


def record_server_event(db: Session, event_type: str, *, attempt: Attempt | None = None, user_id: int | None = None,
                        details: dict | None = None, severity: str | None = None, dedupe_key: str | None = None,
                        commit: bool = True) -> ProctoringEvent | None:
    """Store one server event. `attempt` links it to an attempt (user = the attempt owner); without an attempt the
    event belongs to `user_id` (the actor, e.g. for unauthorized_access). Returns None when throttled."""
    if event_type not in SERVER_EVENTS:
        raise ValueError(f"unknown server event {event_type}")
    now = clock.now()
    details = dict(details or {})
    key = dedupe_key or ""
    q = select(ProctoringEvent).where(ProctoringEvent.event_type == event_type, ProctoringEvent.source == "server",
                                      ProctoringEvent.at > now - timedelta(seconds=THROTTLE_SECONDS))
    if attempt is not None:
        q = q.where(ProctoringEvent.attempt_id == attempt.id)
    else:
        q = q.where(ProctoringEvent.attempt_id.is_(None), ProctoringEvent.user_id == user_id)
    if any((e.details or {}).get("dedupe") == key for e in db.scalars(q.limit(50))):
        if commit:
            db.commit()
        return None
    details["dedupe"] = key
    if attempt is not None:
        n = (db.scalar(select(func.count()).select_from(ProctoringEvent).where(
            ProctoringEvent.attempt_id == attempt.id, ProctoringEvent.event_type == event_type)) or 0) + 1
    else:
        n = (db.scalar(select(func.count()).select_from(ProctoringEvent).where(
            ProctoringEvent.attempt_id.is_(None), ProctoringEvent.user_id == user_id,
            ProctoringEvent.event_type == event_type)) or 0) + 1
    ev = ProctoringEvent(attempt_id=attempt.id if attempt is not None else None,
                         user_id=attempt.user_id if attempt is not None else user_id,
                         instance_id=attempt.instance_id if attempt is not None else None,
                         event_type=event_type, occurrence=n, action_taken="logged", source="server",
                         severity=severity or SERVER_EVENTS[event_type], details=details, at=now)
    db.add(ev)
    db.flush()
    if attempt is not None:
        from .engine import recompute
        recompute(db, attempt)
    if commit:
        db.commit()
    return ev


def record_unauthorized(db: Session, actor_id: int, target: str, target_id) -> None:
    """Someone asked for another person's attempt / result / evidence / incident (403 or 404 answered)."""
    try:
        record_server_event(db, "unauthorized_access", user_id=actor_id,
                            details={"target": target, "target_id": target_id},
                            dedupe_key=f"{target}:{target_id}")
    except Exception:  # noqa: BLE001 - recording must never turn a 403/404 into a 500
        db.rollback()

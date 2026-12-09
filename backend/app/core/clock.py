"""Single authoritative server clock. Every deadline decision goes through now().

Tests replace `_override` to simulate exact instants; production never does.
"""
from datetime import datetime, timezone

_override: datetime | None = None


def now() -> datetime:
    if _override is not None:
        return _override
    return datetime.now(timezone.utc)


def set_now(value: datetime | None) -> None:
    global _override
    _override = value


def aware(dt: datetime | None) -> datetime | None:
    """SQLite drops tzinfo; normalise everything to aware UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)

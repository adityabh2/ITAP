"""Small helpers shared by the people / organisation / skills / learning list endpoints.

Pagination itself lives in `app/utils/pagination.py` (see docs/PAGINATION_STANDARD.md); this only turns a
`sort` parameter (`key` or `-key`) into a deterministic ORDER BY that always ends in the primary key.
"""
from datetime import date, datetime, time, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func


def order_by(sort: str | None, columns: dict, default: str, pk) -> list:
    """`columns` maps sort keys to column expressions. Unknown keys fall back to `default` (which may itself
    start with "-"). Text columns are compared case-insensitively.
    Rows without a value come last both ways, on every database (PostgreSQL would put them first when descending)."""
    raw = (sort or "").strip()
    key, desc = raw.lstrip("-"), raw.startswith("-")
    if key not in columns:
        key, desc = default.lstrip("-"), default.startswith("-")
    col = columns[key]
    try:
        is_text = col.type.python_type is str
    except (AttributeError, NotImplementedError):
        is_text = False
    if is_text:
        col = func.lower(col)
    return [(col.desc() if desc else col.asc()).nulls_last(), pk.desc() if desc else pk.asc()]


def like(term: str | None) -> str | None:
    t = (term or "").strip().lower()
    if not t:
        return None
    t = t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{t}%"


def parse_day(value: str | None, end: bool = False) -> datetime | None:
    """`YYYY-MM-DD` → start of that day (or start of the next day when `end`, for an exclusive upper bound)."""
    if not value:
        return None
    try:
        d = date.fromisoformat(value[:10])
    except ValueError:
        raise HTTPException(422, f"Invalid date: {value}") from None
    return datetime.combine(d + timedelta(days=1) if end else d, time.min, tzinfo=timezone.utc)

"""Small helpers shared by routers and services: ORM row serialisation, 404 lookups, field updates, client IP."""
from datetime import date, datetime
from typing import Any, Iterable

from fastapi import HTTPException
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from ..core import clock


def row(obj: Any, exclude: Iterable[str] = ()) -> dict | None:
    if obj is None:
        return None
    ex = set(exclude)
    out = {}
    for attr in inspect(obj).mapper.column_attrs:
        k = attr.key
        if k in ex:
            continue
        v = getattr(obj, k)
        if isinstance(v, datetime):
            v = clock.aware(v).isoformat()
        elif isinstance(v, date):
            v = v.isoformat()
        out[k] = v
    return out


def rows(objs: Iterable[Any], exclude: Iterable[str] = ()) -> list[dict]:
    return [row(o, exclude) for o in objs]


def get_or_404(db: Session, model, obj_id: int, label: str | None = None):
    obj = db.get(model, obj_id)
    if obj is None:
        raise HTTPException(404, f"{label or model.__name__} not found")
    return obj


def apply(obj: Any, data: dict, fields: Iterable[str]) -> tuple[dict, dict]:
    """Set fields present in data; return (old, new) for auditing."""
    old, new = {}, {}
    for f in fields:
        if f in data:
            old[f] = getattr(obj, f)
            setattr(obj, f, data[f])
            new[f] = data[f]
    return old, new


def client_ip(request) -> str | None:
    return request.client.host if request and request.client else None


def iso(dt) -> str | None:
    return clock.aware(dt).isoformat() if dt else None

"""Do something once per request key: a double click, a retry after a lost connection or a refreshed page gets the
first result back instead of creating a second one.

The key is reserved before the work starts, so two copies arriving together cannot both run. A refused or failed
request frees its key. A key left reserved by a crashed server can be taken over after TAKE_OVER."""
from collections.abc import Callable
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core import clock
from ..models import IdempotencyKey

TAKE_OVER = timedelta(minutes=10)


def once(db: Session, user_id: int, action: str, key: str | None, work: Callable[[], dict],
         secret: str | None = None) -> dict:
    """`secret`: the answer must not be kept (it holds passwords). A later copy is refused with this text instead."""
    if not key:
        return work()
    full = f"{action}:{user_id}:{key}"
    row = db.scalar(select(IdempotencyKey).where(IdempotencyKey.key == full))
    if row is not None:
        if row.response is not None:
            if row.response.get("not_kept"):
                raise HTTPException(409, row.response["not_kept"])
            return row.response
        if clock.now() - clock.aware(row.started_at) < TAKE_OVER:
            raise HTTPException(409, "This is already being created. Wait a moment, then reload the page.")
        row.started_at = clock.now()
        db.commit()
    else:
        db.add(IdempotencyKey(key=full, started_at=clock.now()))
        try:
            db.commit()
        except IntegrityError:  # the other copy got here first
            db.rollback()
            raise HTTPException(409, "This is already being created. Wait a moment, then reload the page.") from None
    try:
        result = work()
    except Exception:
        db.rollback()
        db.query(IdempotencyKey).filter(IdempotencyKey.key == full).delete()
        db.commit()
        raise
    db.query(IdempotencyKey).filter(IdempotencyKey.key == full).update({"response": {"not_kept": secret} if secret else result})
    db.commit()
    return result

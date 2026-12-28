"""What the AI provider was asked and whether it answered: purpose, time, size and the kind of error. Never what was sent or received.

Callers are often inside a database transaction of their own, so a call is only noted in memory here and written by `flush`: from the
worker after each turn, and from the API when somebody opens the AI settings or the service stops."""
import logging
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import timedelta

from sqlalchemy import Integer, delete, func, select
from sqlalchemy.orm import Session

from ...core import clock

log = logging.getLogger("itap.ai")
KEEP_DAYS = 90
_waiting: deque[dict] = deque(maxlen=1000)
_lock = threading.Lock()
PURPOSES = {"questions": "Writing questions", "question_review": "Checking questions", "resume": "Reading resumes", "review_summary": "Performance summaries"}


class Call:
    """Succeeds unless `fail` is called."""
    def __init__(self):
        self.error: str | None = None
        self.tokens_in = self.tokens_out = None
        self.tries = 1

    def fail(self, kind: str) -> None:
        self.error = kind[:60]

    def answered(self, response) -> None:
        """A reply from Claude: its size, and whether it was cut off or refused."""
        self.tokens(getattr(response, "usage", None))
        why = getattr(response, "stop_reason", None)
        if why and why not in ("end_turn", "stop_sequence"):
            self.fail(f"Answer ended: {why}")

    def tokens(self, usage) -> None:
        """From either provider's `usage`; anything unexpected is left out."""
        get = usage.get if isinstance(usage, dict) else lambda k: getattr(usage, k, None)
        for name, keys in (("tokens_in", ("input_tokens", "total_input_tokens")), ("tokens_out", ("output_tokens", "total_output_tokens"))):
            v = next((x for k in keys if isinstance(x := get(k), int)), None)
            setattr(self, name, v)


@contextmanager
def track(purpose: str, provider: str, model: str | None):
    call, began = Call(), time.monotonic()
    try:
        yield call
    except Exception as e:
        call.fail(type(e).__name__)
        raise
    finally:
        with _lock:
            _waiting.append({"at": clock.now(), "purpose": purpose, "provider": provider, "model": (model or "")[:80], "ok": call.error is None, "error": call.error,
                             "duration_ms": int((time.monotonic() - began) * 1000), "tries": call.tries, "tokens_in": call.tokens_in, "tokens_out": call.tokens_out})


def flush(db: Session) -> int:
    from ...models import AiCall
    with _lock:
        rows = list(_waiting)
        _waiting.clear()
    if not rows:
        return 0
    try:
        db.add_all(AiCall(**r) for r in rows)
        db.execute(delete(AiCall).where(AiCall.at < clock.now() - timedelta(days=KEEP_DAYS)))
        db.commit()
    except Exception as e:  # noqa: BLE001 - counting must never stop the work
        db.rollback()
        log.warning("AI usage could not be written (%s)", type(e).__name__)
        with _lock:
            _waiting.extendleft(reversed(rows))
        return 0
    return len(rows)


def report(db: Session, days: int = 30) -> dict:
    from ...models import AiCall as C
    flush(db)
    since = clock.now() - timedelta(days=days)
    by = {r[0]: r for r in db.execute(select(C.purpose, func.count(), func.sum(C.ok.cast(Integer)), func.avg(C.duration_ms), func.coalesce(func.sum(C.tokens_in), 0),
                                             func.coalesce(func.sum(C.tokens_out), 0)).where(C.at >= since).group_by(C.purpose))}
    last = db.scalar(select(C).order_by(C.at.desc(), C.id.desc()).limit(1))
    bad = db.scalar(select(C).where(C.ok.is_(False)).order_by(C.at.desc(), C.id.desc()).limit(1))
    out = lambda c: c and {"at": clock.aware(c.at).isoformat(), "purpose": PURPOSES.get(c.purpose, c.purpose), "ok": c.ok, "error": c.error}  # noqa: E731
    return {"days": days, "last": out(last), "last_error": out(bad), "purposes": [
        {"purpose": k, "label": label, "calls": int(by[k][1]) if k in by else 0, "failed": int(by[k][1] - (by[k][2] or 0)) if k in by else 0,
         "average_ms": int(by[k][3]) if k in by else None, "tokens": int(by[k][4] + by[k][5]) if k in by else 0} for k, label in PURPOSES.items()]}

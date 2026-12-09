"""Rate limiting and brute-force protection for the unauthenticated auth endpoints.

Counters live in the database table ``auth_throttle`` so every API process / replica shares them (a restart does not
reset them either). Three protections:

* request rate per client IP + e-mail (or IP + endpoint when there is no e-mail): AUTH_LIMIT per AUTH_WINDOW_SECONDS;
* failed sign-ins per client IP across all accounts (password spraying): IP_FAIL_LIMIT per IP_FAIL_WINDOW_SECONDS;
* failed sign-ins per account from anywhere: after ACCOUNT_FAIL_LIMIT failures within ACCOUNT_FAIL_WINDOW_SECONDS the
  account is cooled down for ACCOUNT_LOCK_SECONDS. Never permanent; a successful sign-in or an administrator
  (POST /auth/lockouts/clear) clears it.

Every refusal is the same 429 ``rate_limited`` response with a Retry-After header, whatever the reason, so the
response does not reveal whether an account exists.

Windows are fixed (a counter and its start time per key), updated with a row lock where the database supports it
(PostgreSQL ``SELECT ... FOR UPDATE``); a concurrent first insert of the same key is retried once.
"""
import random
from datetime import datetime, timedelta

from fastapi import Request
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import clock
from .exceptions import AppError

AUTH_LIMIT = 10  # requests ...
AUTH_WINDOW_SECONDS = 60.0  # ... per minute, per client IP + e-mail (or IP + endpoint when there is no e-mail)
IP_FAIL_LIMIT = 30  # failed sign-ins ...
IP_FAIL_WINDOW_SECONDS = 300.0  # ... per 5 minutes, per client IP (all accounts)
ACCOUNT_FAIL_LIMIT = 10  # failed sign-ins ...
ACCOUNT_FAIL_WINDOW_SECONDS = 900.0  # ... within 15 minutes, per account (all clients) ...
ACCOUNT_LOCK_SECONDS = 900.0  # ... cool the account down for 15 minutes
PURGE_AFTER = timedelta(days=1)


def _model():
    from ..models import AuthThrottle  # models import core modules; import lazily
    return AuthThrottle


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _norm(email: str | None) -> str:
    return (email or "").strip().lower()[:200]


def _refuse(retry: float) -> None:
    raise AppError(429, "Too many attempts. Please wait and try again.", code="rate_limited",
                   headers={"Retry-After": str(max(1, int(retry) + 1))})


def _row(db: Session, key: str):
    M = _model()
    return db.scalar(select(M).where(M.key == key).with_for_update())


def _bump(db: Session, key: str, limit: int, window: float, now: datetime) -> float | None:
    """Count one event for `key`. Returns None when within the limit, else the seconds until the window resets.
    The caller commits."""
    M = _model()
    for attempt in range(2):
        r = _row(db, key)
        if r is None:
            try:
                with db.begin_nested():
                    db.add(M(key=key, window_start=now, count=1))
                return None if limit >= 1 else window
            except IntegrityError:
                if attempt:
                    raise
                continue  # another process inserted it first: lock and count it
        start = clock.aware(r.window_start)
        if now - start >= timedelta(seconds=window):
            r.window_start, r.count = now, 1
            return None
        if r.count >= limit:
            return (start + timedelta(seconds=window) - now).total_seconds()
        r.count += 1
        return None
    return None


def _maybe_purge(db: Session, now: datetime) -> None:
    if random.random() < 0.02:
        M = _model()
        db.execute(delete(M).where(M.window_start < now - PURGE_AFTER,
                                   (M.locked_until.is_(None)) | (M.locked_until < now))
                   .execution_options(synchronize_session=False))


def check_auth_rate(request: Request, action: str, email: str | None = None, db: Session | None = None) -> None:
    """Raise 429 (code ``rate_limited``) when this client exceeded the request limit for `action`. For sign-in also
    refuse while the client IP or the account is cooling down after repeated failures."""
    from ..database import session as db_session
    own = db is None
    s = db_session.SessionLocal() if own else db
    try:
        now = clock.now()
        ip, em = _ip(request), _norm(email)
        retry = _bump(s, f"req:{action}:{ip}:{em}", AUTH_LIMIT, AUTH_WINDOW_SECONDS, now)
        if retry is None and action == "login":
            retry = _blocked(s, ip, em, now)
        _maybe_purge(s, now)
        s.commit()
        if retry is not None:
            _refuse(retry)
    finally:
        if own:
            s.close()


def _blocked(db: Session, ip: str, email: str, now: datetime) -> float | None:
    M = _model()
    rows = {r.key: r for r in db.scalars(select(M).where(M.key.in_([f"ipfail:{ip}", f"acct:{email}"])))}
    waits = []
    ipr = rows.get(f"ipfail:{ip}")
    if ipr and ipr.count >= IP_FAIL_LIMIT and now - clock.aware(ipr.window_start) < timedelta(seconds=IP_FAIL_WINDOW_SECONDS):
        waits.append((clock.aware(ipr.window_start) + timedelta(seconds=IP_FAIL_WINDOW_SECONDS) - now).total_seconds())
    acct = rows.get(f"acct:{email}")
    if acct and acct.locked_until and clock.aware(acct.locked_until) > now:
        waits.append((clock.aware(acct.locked_until) - now).total_seconds())
    return max(waits) if waits else None


def record_login_failure(db: Session, request: Request, email: str | None) -> None:
    """Count a failed sign-in against the client IP and the account (adds to the caller's transaction)."""
    now = clock.now()
    ip, em = _ip(request), _norm(email)
    _bump(db, f"ipfail:{ip}", IP_FAIL_LIMIT + 1, IP_FAIL_WINDOW_SECONDS, now)
    if em:
        key = f"acct:{em}"
        _bump(db, key, ACCOUNT_FAIL_LIMIT + 1, ACCOUNT_FAIL_WINDOW_SECONDS, now)
        r = _row(db, key)
        if r is not None and r.count >= ACCOUNT_FAIL_LIMIT:
            r.locked_until = now + timedelta(seconds=ACCOUNT_LOCK_SECONDS)


def clear_account(db: Session, email: str) -> bool:
    """Remove an account's failure counter / cool-down (successful sign-in or an administrator). Caller commits."""
    M = _model()
    return bool(db.execute(delete(M).where(M.key == f"acct:{_norm(email)}")
                           .execution_options(synchronize_session="fetch")).rowcount)


def account_locked_until(db: Session, email: str) -> datetime | None:
    M = _model()
    r = db.scalar(select(M).where(M.key == f"acct:{_norm(email)}"))
    if r and r.locked_until and clock.aware(r.locked_until) > clock.now():
        return clock.aware(r.locked_until)
    return None


class _CompatLimiter:
    """Kept for callers/tests that reset the old in-memory limiter; counters now live in the database."""

    def reset(self) -> None:
        return None


auth_limiter = _CompatLimiter()


# --------------------------------------------------------------------------- exam API limiter

class ExamLimiter:
    """Per-attempt token buckets for the examination API (answer saves, proctoring events).

    In-process: each API process keeps its own buckets, so with N replicas the effective limit is at most N times the
    configured one, which is still far below anything that could flood the database. Buckets follow the authoritative
    server clock (core.clock, real time in production), and idle buckets are dropped.

    ``hit`` returns None when allowed, else the seconds to wait. Refusals are counted per bucket so callers can record
    repeated 429s as suspicious activity (``refusals``)."""

    LIMITS = {"answer": (10.0, 30), "event": (5.0, 20)}  # kind -> (tokens per second, burst)
    REFUSAL_WINDOW = 60.0
    MAX_BUCKETS = 50_000

    def __init__(self):
        import threading
        self._lock = threading.Lock()
        self._buckets: dict[str, list[float]] = {}  # key -> [tokens, last_ts, refusals, refusal_window_start]
        self.now_fn = lambda: clock.now().timestamp()

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

    def hit(self, kind: str, key: str) -> float | None:
        rate, burst = self.LIMITS[kind]
        now = self.now_fn()
        k = f"{kind}:{key}"
        with self._lock:
            b = self._buckets.get(k)
            if b is None:
                if len(self._buckets) >= self.MAX_BUCKETS:
                    self._gc(now)
                b = self._buckets[k] = [float(burst), now, 0.0, now]
            b[0] = min(float(burst), b[0] + max(0.0, now - b[1]) * rate)
            b[1] = max(now, b[1])
            if b[0] >= 1.0:
                b[0] -= 1.0
                return None
            if abs(now - b[3]) > self.REFUSAL_WINDOW:
                b[2], b[3] = 0.0, now
            b[2] += 1
            return (1.0 - b[0]) / rate

    def refusals(self, kind: str, key: str) -> int:
        with self._lock:
            b = self._buckets.get(f"{kind}:{key}")
            return int(b[2]) if b else 0

    def _gc(self, now: float) -> None:
        for k in [k for k, b in self._buckets.items() if abs(now - b[1]) > 300]:
            del self._buckets[k]


exam_limiter = ExamLimiter()
SUSPICIOUS_REFUSALS = 5  # this many 429s for one attempt within a minute -> a suspicious_api_activity event


def refuse_exam(retry: float) -> None:
    raise AppError(429, "Too many requests for this examination. Please slow down.", code="rate_limited",
                   headers={"Retry-After": str(max(1, int(retry) + 1))})

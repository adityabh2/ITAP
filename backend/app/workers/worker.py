"""Background worker. A single loop runs every time-based job (see ``workers.jobs``).

* On PostgreSQL a session-level advisory lock ensures only one worker runs the loop at a time, so scaling the
  service to several replicas is safe.
* Each job runs in isolation: a failing job is rolled back and recorded, the other jobs of the tick still run.
* Every job that processed something, and every failure, is recorded in ``job_runs`` (successful no-op runs are
  not, to avoid flooding the table).
* After every tick the worker records its heartbeat in ``system_state`` (read by GET /api/system/attention) and
  touches a heartbeat file (used by the container health check), plus the last run of every job (key
  ``worker.jobs``, read by the Automation Center).
* Automation Center controls live in ``system_state`` too: ``automation.disabled`` (list of job names the schedule
  skips) and ``automation.run_request.<job>`` (a manual "run now" request). Manual runs are executed here, by the
  one worker that holds the advisory lock, never inside an API request, so a job never runs twice concurrently.
  Every manual run is logged in ``job_runs`` with trigger "manual", even when it processed nothing.
"""
import logging
import os
import socket
import tempfile
import time
import traceback
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..core import clock
from ..core.config import settings
from ..core.logging import configure_logging
from ..database import session as db_session
from ..integrations.ai import usage as ai_usage
from ..models import JobRun, SystemState
from . import jobs

log = logging.getLogger("itap.worker")
LOCK_ID = 727_001
HEARTBEAT = Path(tempfile.gettempdir()) / "worker-heartbeat"
HEARTBEAT_KEY = "worker.heartbeat"
JOBS_KEY = "worker.jobs"
DISABLED_KEY = "automation.disabled"
RUN_REQUEST_PREFIX = "automation.run_request."
SLOW_EVERY_SECONDS = 60


def run_job(db: Session, name: str, fn, trigger: str = "schedule", requested_by: int | None = None) -> int | None:
    """Run one job; record it in job_runs when it did something, failed, or was run manually.
    Returns items processed (None on failure)."""
    started = clock.now()
    try:
        processed = int(fn(db) or 0)
    except Exception as exc:  # noqa: BLE001 - one failing job must not stop the others
        db.rollback()
        log.exception("Job %s failed", name)
        _record(db, name, started, "failed", 0, f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"[-4000:],
                trigger, requested_by)
        return None
    if processed or trigger == "manual":
        _record(db, name, started, "ok", processed, None, trigger, requested_by)
    return processed


def _record(db: Session, name: str, started, status: str, processed: int, error: str | None,
            trigger: str = "schedule", requested_by: int | None = None) -> None:
    try:
        db.add(JobRun(job=name, started_at=started, finished_at=clock.now(), status=status, processed=processed,
                      error=error, trigger=trigger, requested_by=requested_by))
        db.commit()
    except Exception:  # noqa: BLE001 - the job log must never take the worker down
        db.rollback()
        log.exception("Could not record job run for %s", name)


def disabled_jobs(db: Session) -> set[str]:
    try:
        state = db.get(SystemState, DISABLED_KEY)
        return set(state.value or []) if state else set()
    except Exception:  # noqa: BLE001 - a broken control row must not stop the worker
        db.rollback()
        return set()


def _run_requests(db: Session) -> list[tuple[str, int | None]]:
    try:
        reqs = list(db.scalars(select(SystemState).where(SystemState.key.like(RUN_REQUEST_PREFIX + "%"))
                               .order_by(SystemState.updated_at)))
        out = [(r.key[len(RUN_REQUEST_PREFIX):], (r.value or {}).get("requested_by")) for r in reqs]
        for r in reqs:
            db.delete(r)
        db.commit()
        return out
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("Could not read manual run requests")
        return []


def _record_job_states(db: Session, results: dict[str, int | None], now) -> None:
    if not results:
        return
    try:
        state = db.get(SystemState, JOBS_KEY)
        value = dict(state.value or {}) if state else {}
        for name, processed in results.items():
            entry = dict(value.get(name) or {})
            entry["last_run"] = now.isoformat()
            entry["status"] = "failed" if processed is None else "ok"
            entry["processed"] = processed or 0
            if processed is not None:
                entry["last_success"] = now.isoformat()
            value[name] = entry
        if state is None:
            db.add(SystemState(key=JOBS_KEY, value=value, updated_at=now))
        else:
            state.value, state.updated_at = value, now
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("Could not record job states")


def heartbeat(db: Session, slow: bool, results: dict[str, int | None] | None = None) -> None:
    now = clock.now()
    _record_job_states(db, results or {}, now)
    try:
        state = db.get(SystemState, HEARTBEAT_KEY)
        value = {"host": socket.gethostname(), "pid": os.getpid(), "last_tick": now.isoformat(),
                 "last_slow_tick": (state.value or {}).get("last_slow_tick") if state else None}
        if slow:
            value["last_slow_tick"] = now.isoformat()
        if state is None:
            db.add(SystemState(key=HEARTBEAT_KEY, value=value, updated_at=now))
        else:
            state.value, state.updated_at = value, now
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("Could not record the worker heartbeat")
    HEARTBEAT.touch()


def tick(db: Session, slow: bool) -> dict[str, int | None]:
    """Run the fast jobs, and the slow ones when `slow` (skipping jobs disabled in the Automation Center), then any
    manual run requests. Returns {job: processed or None if it failed}."""
    out = {}
    off = disabled_jobs(db)
    registry = dict(jobs.FAST_JOBS + jobs.SLOW_JOBS)
    for name, fn in jobs.FAST_JOBS + (jobs.SLOW_JOBS if slow else []):
        if name in off:
            continue
        out[name] = run_job(db, name, fn)
    for name, requested_by in _run_requests(db):
        fn = registry.get(name)
        if fn is not None:
            out[name] = run_job(db, name, fn, trigger="manual", requested_by=requested_by)
    ai_usage.flush(db)
    heartbeat(db, slow, out)
    return out


def main() -> None:
    configure_logging()
    log.info("TALVO worker started (interval %ss)", settings.worker_interval_seconds)
    last_slow = 0.0
    lock_conn = None
    while True:
        try:
            with db_session.SessionLocal() as db:
                if db.bind.dialect.name == "postgresql" and lock_conn is None:
                    lock_conn = db.bind.connect()
                    if not lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_ID}).scalar():
                        lock_conn.close()
                        lock_conn = None
                        log.info("Another worker holds the lock; standing by")
                        HEARTBEAT.touch()
                        time.sleep(settings.worker_interval_seconds * 2)
                        continue
                slow = time.monotonic() - last_slow >= SLOW_EVERY_SECONDS
                tick(db, slow)
                if slow:
                    last_slow = time.monotonic()
        except Exception:  # noqa: BLE001 - keep the loop alive; each job is retried on the next tick
            log.exception("Worker tick failed")
            if lock_conn is not None:
                try:
                    lock_conn.close()
                except Exception:
                    pass
                lock_conn = None
        time.sleep(settings.worker_interval_seconds)


if __name__ == "__main__":
    main()

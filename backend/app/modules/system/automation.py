"""Automation Center (spec §11): every automated job with its state, history, manual runs and retries.

Manual "run now" is QUEUED, not executed in the API request: the request is stored in ``system_state``
(``automation.run_request.<job>``) and the single worker that holds the PostgreSQL advisory lock runs it on its next
tick (within WORKER_INTERVAL_SECONDS), logging it in ``job_runs`` with trigger "manual". Running jobs inside the API
process could execute a job concurrently with the worker; queueing keeps the one-runner guarantee. When the worker is
down the request waits and the Center shows it as pending.

Retries ("where meaningful"):
* send_emails - failed e-mails are re-queued (attempt budget extended by 3) and a run is queued;
* generate_module_questions - pending generation requests stay pending after a failure; a run is queued;
* run_schedules - unique-paper allocation shortages are re-allocated immediately (row-locked per instance, the same
  call the scheduler makes), reporting which sessions are still short.

Transactions: endpoint functions commit.
"""
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.config import settings
from ...core.security import CurrentUser
from ...models import (AssessmentInstance, AssessmentRun, EmailNotificationJob, JobRun, OnboardingRecord, Resume, SystemState, User,
                       WorkModule)
from ...services.audit import audit
from ...utils import iso, rows
from ...utils.pagination import PageParams, envelope, fetch

DISABLED_KEY = "automation.disabled"
RUN_REQUEST_PREFIX = "automation.run_request."
JOBS_KEY = "worker.jobs"
HEARTBEAT_KEY = "worker.heartbeat"
SLOW_EVERY_SECONDS = 60
RETRYABLE = {"send_emails": "Failed e-mails", "generate_module_questions": "Pending question generation requests",
             "run_schedules": "Unique-paper allocation shortages", "read_resumes": "Resumes that could not be read",
             "create_accounts": "Accounts that could not be created", "prepare_assessments": "Examinations that could not be published"}
WHEN = {
    "read_resumes": "A resume is uploaded", "create_accounts": "A person is approved", "send_emails": "A message is waiting",
    "prepare_assessments": "A rule is due, or an examination is approved", "exam_notices": "An examination opens or is about to close",
    "publish_instances": "The publication time arrives", "close_instances": "The closing time passes", "run_schedules": "A repeating schedule needs its next session",
    "expire_attempts": "Someone's time is up", "evaluate_submitted": "An attempt is waiting for its result", "build_campaigns": "An examination is made for many people",
    "generate_module_questions": "A module asks for questions", "process_materials": "Learning material is uploaded", "module_exam_supply": "A module examination is coming up",
    "sweep_device_grace": "A camera or microphone stops during a proctored examination", "sweep_heartbeats": "A proctored examination page goes silent", "learning_snapshots": "Once a month",
    "task_and_review_reminders": "Once a day", "purge_evidence": "Evidence passes its retention date", "purge_enrollments": "An enrollment is left unfinished for a day", "refresh_reviews": "A monthly review is open",
}
LABELS = {
    "expire_attempts": "Expire attempts", "sweep_device_grace": "Apply device grace periods", "sweep_heartbeats": "Notice silent examination pages",
    "evaluate_submitted": "Evaluate submissions",
    "publish_instances": "Publish assessments", "close_instances": "Close sessions", "send_emails": "Send e-mails",
    "generate_module_questions": "Generate module questions", "run_schedules": "Generate scheduled sessions",
    "module_exam_supply": "Module exam question supply",
    "task_and_review_reminders": "Task and review reminders", "purge_evidence": "Purge expired evidence", "purge_enrollments": "Forget unfinished enrollments",
    "read_resumes": "Read resumes", "create_accounts": "Create approved accounts", "process_materials": "Read learning material",
    "prepare_assessments": "Prepare assessments", "exam_notices": "Send examination notices", "learning_snapshots": "Monthly learning snapshots",
    "refresh_reviews": "Refresh monthly reviews", "build_campaigns": "Build large examinations",
}


# Jobs whose failed items are simply put back in the queue: (model, which ones failed, what puts one back).
SIMPLE = {
    "read_resumes": (Resume, (Resume.status == "failed",), {"status": "queued", "error": None, "tries": 0, "started_at": None}),
    "create_accounts": (OnboardingRecord, (OnboardingRecord.status == "approved", OnboardingRecord.error.is_not(None)), {"error": None}),
    "prepare_assessments": (AssessmentRun, (AssessmentRun.status == "failed", AssessmentRun.decided_at.is_not(None)), {"tries": 0}),
}


def _registry() -> list[tuple[str, object, str]]:
    from ...workers import jobs
    return [(n, fn, "fast") for n, fn in jobs.FAST_JOBS] + [(n, fn, "slow") for n, fn in jobs.SLOW_JOBS]


def _job_names() -> set[str]:
    return {n for n, _f, _g in _registry()}


def _state(db: Session, key: str):
    st = db.get(SystemState, key)
    return st.value if st else None


def _disabled(db: Session) -> set[str]:
    return set(_state(db, DISABLED_KEY) or [])


def _parse(ts: str | None):
    from datetime import datetime
    return clock.aware(datetime.fromisoformat(ts)) if ts else None


def list_jobs(db: Session) -> dict:
    from .service import worker_status
    now = clock.now()
    worker = worker_status(db)
    hb = (worker.get("details") or {}) if worker.get("last_seen") else {}
    last_tick, last_slow = _parse(hb.get("last_tick")), _parse(hb.get("last_slow_tick"))
    states = _state(db, JOBS_KEY) or {}
    disabled = _disabled(db)
    day = now - timedelta(hours=24)
    agg = _aggregate(db, day)
    out = []
    for name, fn, group in _registry():
        interval = settings.worker_interval_seconds if group == "fast" else SLOW_EVERY_SECONDS
        st = states.get(name) or {}
        last_db = db.scalar(select(JobRun).where(JobRun.job == name).order_by(JobRun.started_at.desc(), JobRun.id.desc()))
        last_run = max(filter(None, [_parse(st.get("last_run")), clock.aware(last_db.started_at) if last_db else None]),
                       default=None)
        if last_db and (last_run is None or clock.aware(last_db.started_at) >= last_run):
            last_status, last_processed = last_db.status, last_db.processed
        else:
            last_status, last_processed = st.get("status"), st.get("processed")
        base = last_tick if group == "fast" else (last_slow or last_tick)
        next_run = None
        if name not in disabled and worker["healthy"] and base:
            next_run = max(base + timedelta(seconds=interval), now)
        req = _state(db, RUN_REQUEST_PREFIX + name)
        failures = rows(db.scalars(select(JobRun).where(JobRun.job == name, JobRun.status == "failed")
                                   .order_by(JobRun.started_at.desc(), JobRun.id.desc()).limit(5)))
        runs, fails, processed = agg.get(name, (0, 0, 0))
        doc = (fn.__doc__ or "").strip().splitlines()
        out.append({
            "name": name, "label": LABELS.get(name, name.replace("_", " ").capitalize()),
            "description": doc[0] if doc else "", "trigger": WHEN.get(name, "On a timer"), "group": group, "enabled": name not in disabled,
            "interval_seconds": interval, "last_run_at": iso(last_run), "last_status": last_status,
            "last_processed": last_processed, "last_error": last_db.error if last_db and last_db.status == "failed"
            and last_status == "failed" else None,
            "last_success_at": st.get("last_success"), "next_expected_run": iso(next_run),
            "overdue": bool(name not in disabled and (not worker["healthy"])),
            "runs_24h": runs, "failures_24h": fails, "processed_24h": processed,
            "recent_failures": failures,
            "pending_request": req, "retry": {"supported": name in RETRYABLE, "label": RETRYABLE.get(name),
                                              "pending": _retry_pending(db, name)},
        })
    return {"server_now": now.isoformat(), "worker": worker, "jobs": out,
            "run_mode": "queued: manual runs are executed by the worker on its next tick"}


def _aggregate(db: Session, since) -> dict[str, tuple[int, int, int]]:
    out: dict[str, list[int]] = {}
    for job, status, n, processed in db.execute(select(JobRun.job, JobRun.status, func.count(),
                                                       func.coalesce(func.sum(JobRun.processed), 0))
                                                .where(JobRun.started_at >= since).group_by(JobRun.job, JobRun.status)):
        a = out.setdefault(job, [0, 0, 0])
        a[0] += n
        a[1] += n if status == "failed" else 0
        a[2] += int(processed or 0)
    return {k: tuple(v) for k, v in out.items()}


def _retry_pending(db: Session, name: str) -> int | None:
    if name == "send_emails":
        return db.scalar(select(func.count()).select_from(EmailNotificationJob)
                         .where(EmailNotificationJob.status == "failed")) or 0
    if name == "generate_module_questions":
        return db.scalar(select(func.count()).select_from(WorkModule).where(
            WorkModule.generation_requested > 0, WorkModule.status == "active")) or 0
    if name in SIMPLE:
        return db.scalar(select(func.count()).select_from(SIMPLE[name][0]).where(*SIMPLE[name][1])) or 0
    if name == "run_schedules":
        from .service import allocation_shortages
        return len(allocation_shortages(db))
    return None


def history(db: Session, job: str | None, status: str | None, trigger: str | None, page: int | None,
            page_size: int | None, start: str | None = None, end: str | None = None) -> dict:
    from ..organization.listing import parse_day
    q = select(JobRun).order_by(JobRun.started_at.desc(), JobRun.id.desc())
    if s := parse_day(start):
        q = q.where(JobRun.started_at >= s)
    if e := parse_day(end, end=True):
        q = q.where(JobRun.started_at < e)
    if job:
        q = q.where(JobRun.job == job)
    if status:
        q = q.where(JobRun.status == status)
    if trigger == "manual":
        q = q.where(JobRun.trigger == "manual")
    elif trigger == "schedule":
        q = q.where((JobRun.trigger.is_(None)) | (JobRun.trigger == "schedule"))
    p = PageParams(page or 1, page_size or 50, cap=500)
    items, total = fetch(db, q, p)
    return envelope(_history_rows(db, items), total, p)


def _history_rows(db: Session, items) -> list[dict]:
    items = list(items)
    names = {u.id: u.full_name for u in db.scalars(select(User).where(
        User.id.in_({r.requested_by for r in items if r.requested_by} | {-1})))}
    return [{**r, "label": LABELS.get(r["job"], r["job"]), "trigger": r["trigger"] or "schedule",
             "requested_by_name": names.get(r["requested_by"]),
             "duration_ms": int((_parse(r["finished_at"]) - _parse(r["started_at"])).total_seconds() * 1000)
             if r["finished_at"] else None} for r in rows(items)]


def automation_history(db: Session, start=None, end=None, job: str | None = None, status: str | None = None,
                       limit: int = 5000) -> list[dict]:
    """Report data (automation execution history), newest first: one row per logged run with job, label, trigger,
    status, processed, started_at, finished_at, duration_ms, requested_by_name and error. For the reports module."""
    q = select(JobRun).order_by(JobRun.started_at.desc(), JobRun.id.desc()).limit(limit)
    if start:
        q = q.where(JobRun.started_at >= start)
    if end:
        q = q.where(JobRun.started_at <= end)
    if job:
        q = q.where(JobRun.job == job)
    if status:
        q = q.where(JobRun.status == status)
    return _history_rows(db, db.scalars(q))


def _check_job(name: str) -> None:
    if name not in _job_names():
        raise HTTPException(404, "Unknown job")


def request_run(db: Session, cu: CurrentUser, name: str) -> dict:
    _check_job(name)
    now = clock.now()
    key = RUN_REQUEST_PREFIX + name
    st = db.get(SystemState, key)
    value = {"requested_by": cu.id, "requested_at": now.isoformat(), "requested_by_name": cu.user.full_name}
    if st is None:
        db.add(SystemState(key=key, value=value, updated_at=now))
    else:  # already queued: keep one request
        st.value, st.updated_at = value, now
    audit(db, cu.id, "automation.run_now", "job", None, new={"job": name})
    db.commit()
    return {"job": name, "queued": True, "requested_at": now.isoformat(),
            "message": "Queued. The worker runs it on its next cycle."}


def set_enabled(db: Session, cu: CurrentUser, name: str, enabled: bool) -> dict:
    _check_job(name)
    now = clock.now()
    st = db.get(SystemState, DISABLED_KEY)
    current = set(st.value or []) if st else set()
    new = (current - {name}) if enabled else (current | {name})
    if st is None:
        db.add(SystemState(key=DISABLED_KEY, value=sorted(new), updated_at=now))
    else:
        st.value, st.updated_at = sorted(new), now
    audit(db, cu.id, "automation.enable" if enabled else "automation.disable", "job", None, new={"job": name})
    db.commit()
    return {"job": name, "enabled": enabled}


def retry(db: Session, cu: CurrentUser, name: str, ids: list[int] | None = None) -> dict:
    _check_job(name)
    if name not in RETRYABLE:
        raise HTTPException(409, "This job has no failed items to retry; use Run now instead")
    if name == "send_emails":
        q = select(EmailNotificationJob).where(EmailNotificationJob.status == "failed")
        if ids:
            q = q.where(EmailNotificationJob.id.in_(ids))
        n = 0
        for j in db.scalars(q):
            j.status, j.send_after, j.max_attempts = "queued", clock.now(), j.attempts + 3
            n += 1
        audit(db, cu.id, "automation.retry", "job", None, new={"job": name, "emails": n})
        db.commit()
        request_run(db, cu, name)
        return {"job": name, "retried": n, "queued_run": True}
    if name == "generate_module_questions":
        n = _retry_pending(db, name) or 0
        audit(db, cu.id, "automation.retry", "job", None, new={"job": name, "pending_requests": n})
        db.commit()
        request_run(db, cu, name)
        return {"job": name, "retried": n, "queued_run": True}
    if name in SIMPLE:
        model, failed, values = SIMPLE[name]
        q = select(model).where(*failed)
        items = list(db.scalars(q.where(model.id.in_(ids)) if ids else q))
        for x in items:
            for k, v in values.items():
                setattr(x, k, v)
            if name == "read_resumes" and x.record_id:
                rec = db.get(OnboardingRecord, x.record_id)
                if rec.status == "failed":
                    rec.status, rec.error = "uploaded", None
        audit(db, cu.id, "automation.retry", "job", None, new={"job": name, "items": [x.id for x in items]})
        db.commit()
        request_run(db, cu, name)
        return {"job": name, "retried": len(items), "queued_run": True}
    # run_schedules: re-allocate unique-paper shortages now
    from ..question_allocation.service import auto_allocate, missing_papers
    from .service import allocation_shortages
    targets = [s["instance_id"] for s in allocation_shortages(db)]
    if ids:
        targets = [i for i in targets if i in set(ids)]
    fixed, still = [], []
    for iid in targets:
        inst = db.get(AssessmentInstance, iid)
        auto_allocate(db, inst)
        db.commit()
        (still if missing_papers(db, inst) else fixed).append(iid)
    audit(db, cu.id, "automation.retry", "job", None, new={"job": name, "fixed": fixed, "still_short": still})
    db.commit()
    return {"job": name, "retried": len(targets), "fixed": fixed, "still_short": still, "queued_run": False}

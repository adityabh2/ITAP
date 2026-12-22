"""SMTP configuration, e-mail templates and outbox, the audit log viewer, and the operations "attention" summary.

Transactions: endpoint functions commit their own changes.
"""
import re
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.config import settings
from ...core.crypto import encrypt_str, key_status
from ...core.security import CurrentUser
from ...integrations.email import smtp
from ...models import (Assessment, AssessmentInstance, AssessmentVersion, Attempt, AuditLog, EmailDeliveryLog,
                       EmailNotificationJob, EmailProviderSettings, EmailTemplate, JobRun, PerformanceDispute, Question,
                       ReviewQueueItem, SystemState, User, WorkModule)
from ...services.audit import audit
from ...utils import get_or_404, iso, row, rows
from ...utils.pagination import PageParams, envelope, fetch
from ..notifications import service as notifications
from ..organization.listing import like, order_by, parse_day
from .schemas import SmtpIn, TemplateIn

WORKER_HEARTBEAT_KEY = "worker.heartbeat"
EMAIL_JOBS_CAP = 500


# ---------------------------------------------------------------- e-mail

def smtp_out(s: EmailProviderSettings | None) -> dict | None:
    if not s:
        return None
    out = row(s, exclude=["password_encrypted"])
    out["has_password"] = bool(s.password_encrypted)
    return out


def _latest_smtp(db: Session) -> EmailProviderSettings | None:
    return db.scalar(select(EmailProviderSettings).order_by(EmailProviderSettings.id.desc()))


def get_smtp(db: Session) -> dict | None:
    return smtp_out(_latest_smtp(db))


def put_smtp(db: Session, cu: CurrentUser, body: SmtpIn) -> dict:
    if body.encryption not in ("none", "starttls", "ssl"):
        raise HTTPException(422, "Encryption must be none, starttls or ssl")
    s = _latest_smtp(db)
    old = smtp_out(s)
    if not s:
        s = EmailProviderSettings(host=body.host, sender_email=body.sender_email)
        db.add(s)
    for k in ("host", "port", "username", "sender_email", "sender_name", "encryption", "is_enabled"):
        setattr(s, k, getattr(body, k))
    if body.password:
        s.password_encrypted = encrypt_str(body.password)
    db.flush()
    audit(db, cu.id, "email.settings", "email_provider_settings", s.id, old,
          {**smtp_out(s), "password_changed": bool(body.password)})
    db.commit()
    return smtp_out(s)


def test_connection(db: Session) -> dict:
    s = _latest_smtp(db)
    if not s:
        raise HTTPException(409, "Save SMTP settings first")
    try:
        smtp.test_connection(s)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)[:500]}
    return {"ok": True}


def test_send(db: Session, cu: CurrentUser, to: str) -> dict:
    try:
        notifications.send_direct(db, to, "TALVO test e-mail",
                                  "This is a test message from TALVO. SMTP is working.")
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)[:500]}
    audit(db, cu.id, "email.test_send", "email", None, new={"to": to})
    db.commit()
    return {"ok": True}


def list_templates(db: Session) -> list[dict]:
    return rows(db.scalars(select(EmailTemplate).order_by(EmailTemplate.name)))


def update_template(db: Session, cu: CurrentUser, tid: int, body: TemplateIn) -> dict:
    t = get_or_404(db, EmailTemplate, tid, "Template")
    unknown = set(re.findall(r"{{\s*(\w+)\s*}}", body.subject + body.body)) - set(t.variables) - {"name"}
    if unknown:
        raise HTTPException(422, f"Unknown variables: {', '.join(sorted(unknown))}. Allowed: {', '.join(t.variables)}")
    old = {"subject": t.subject, "body": t.body}
    t.subject, t.body = body.subject, body.body
    audit(db, cu.id, "email.template", "email_template", t.id, old, body.model_dump())
    db.commit()
    return row(t)


EMAIL_JOB_SORTS = {"created": EmailNotificationJob.created_at, "send_after": EmailNotificationJob.send_after,
                   "sent": EmailNotificationJob.sent_at, "to": EmailNotificationJob.to_email,
                   "template": EmailNotificationJob.template_code, "status": EmailNotificationJob.status,
                   "attempts": EmailNotificationJob.attempts}


def list_jobs(db: Session, status: str | None, limit: int, page: int | None, page_size: int | None,
              search: str | None = None, template: str | None = None, start: str | None = None,
              end: str | None = None, sort: str | None = None) -> dict:
    """`search` matches the recipient address; `start`/`end` (YYYY-MM-DD, inclusive) filter on creation date;
    `sort` = created | send_after | sent | to | template | status | attempts (default newest first)."""
    q = select(EmailNotificationJob)
    if status:
        q = q.where(EmailNotificationJob.status == status)
    if template:
        q = q.where(EmailNotificationJob.template_code == template)
    if term := like(search):
        q = q.where(func.lower(EmailNotificationJob.to_email).like(term, escape="\\"))
    if s := parse_day(start):
        q = q.where(EmailNotificationJob.created_at >= s)
    if e := parse_day(end, end=True):
        q = q.where(EmailNotificationJob.created_at < e)
    q = q.order_by(*order_by(sort, EMAIL_JOB_SORTS, "-created", EmailNotificationJob.id))
    counts = dict(db.execute(select(EmailNotificationJob.status, func.count()).group_by(EmailNotificationJob.status)).all())
    p = PageParams(page, page_size, cap=min(limit, EMAIL_JOBS_CAP))
    items, total = fetch(db, q, p)
    out = rows(items, exclude=["context"])
    if p.paged:
        return envelope(out, total, p, counts=counts)
    return {"counts": counts, "items": out}


def job_logs(db: Session, jid: int, page: int | None = None, page_size: int | None = None) -> list[dict] | dict:
    """Delivery attempts of one e-mail, oldest first. Without `page` capped at 500; with `page` the envelope."""
    get_or_404(db, EmailNotificationJob, jid, "Job")
    p = PageParams(page, page_size, cap=500)
    items, total = fetch(db, select(EmailDeliveryLog).where(EmailDeliveryLog.job_id == jid)
                         .order_by(EmailDeliveryLog.at, EmailDeliveryLog.id), p)
    return envelope(rows(items), total, p) if p.paged else rows(items)


def retry_job(db: Session, cu: CurrentUser, jid: int) -> dict:
    j = get_or_404(db, EmailNotificationJob, jid, "Job")
    if j.status != "failed":
        raise HTTPException(409, "Only failed jobs can be retried")
    j.status, j.send_after, j.max_attempts = "queued", clock.now(), j.attempts + 3
    audit(db, cu.id, "email.retry", "email_job", j.id)
    db.commit()
    return row(j, exclude=["context"])


# ---------------------------------------------------------------- audit log

AUDIT_SORTS = {"at": AuditLog.at, "action": AuditLog.action, "entity": AuditLog.entity_type,
               "actor": select(User.full_name).where(User.id == AuditLog.actor_id).scalar_subquery()}


def audit_logs(db: Session, action: str | None, entity_type: str | None, actor_id: int | None, start: datetime | None,
               end: datetime | None, page: int, page_size: int, search: str | None = None,
               sort: str | None = None) -> dict:
    """`search` matches action, entity type/id, IP or actor name. `sort` = at | action | entity | actor."""
    q = select(AuditLog)
    if action:
        q = q.where(AuditLog.action.like(f"{action}%"))
    if term := like(search):
        q = q.where(or_(func.lower(AuditLog.action).like(term, escape="\\"),
                        func.lower(AuditLog.entity_type).like(term, escape="\\"),
                        func.lower(func.coalesce(AuditLog.entity_id, "")).like(term, escape="\\"),
                        func.lower(func.coalesce(AuditLog.ip_address, "")).like(term, escape="\\"),
                        AuditLog.actor_id.in_(select(User.id).where(func.lower(User.full_name).like(term, escape="\\")))))
    if entity_type:
        q = q.where(AuditLog.entity_type == entity_type)
    if actor_id:
        q = q.where(AuditLog.actor_id == actor_id)
    if start:
        q = q.where(AuditLog.at >= start)
    if end:
        q = q.where(AuditLog.at <= end)
    p = PageParams(page, page_size, cap=200)
    logs, total = fetch(db, q.order_by(*order_by(sort, AUDIT_SORTS, "-at", AuditLog.id)), p)
    users = {u.id: u.full_name for u in db.scalars(select(User).where(
        User.id.in_({a.actor_id for a in logs if a.actor_id} | {-1})))}
    items = [{**row(a), "actor": users.get(a.actor_id) or ("System" if a.actor_id is None else f"#{a.actor_id}")}
             for a in logs]
    return envelope(items, total, p)


# ---------------------------------------------------------------- worker heartbeat & attention

def worker_status(db: Session) -> dict:
    state = db.get(SystemState, WORKER_HEARTBEAT_KEY)
    if state is None:
        return {"last_seen": None, "healthy": False}
    seen = clock.aware(state.updated_at)
    # Healthy if the worker finished a tick recently (the slow tick runs once a minute and can take a while).
    healthy = clock.now() - seen <= timedelta(seconds=max(120, settings.worker_interval_seconds * 6))
    return {"last_seen": seen.isoformat(), "healthy": healthy, "details": state.value}


def allocation_shortages(db: Session, days: int = 7) -> list[dict]:
    """Unique-paper sessions that are open or open within `days` and still lack a paper for some assignee."""
    from ..examinations.service import merged_settings
    from ..question_allocation.service import missing_papers
    now = clock.now()
    out = []
    for inst in db.scalars(select(AssessmentInstance).where(
            AssessmentInstance.status == "scheduled", AssessmentInstance.opens_at <= now + timedelta(days=days),
            AssessmentInstance.closes_at > now).order_by(AssessmentInstance.opens_at)):
        v = db.get(AssessmentVersion, inst.version_id)
        if merged_settings(v.settings if v else {}).get("paper_mode") != "unique":
            continue
        missing = missing_papers(db, inst)
        if missing:
            a = db.get(Assessment, inst.assessment_id)
            out.append({"instance_id": inst.id, "assessment_id": inst.assessment_id,
                        "assessment": a.name if a else None, "opens_at": iso(inst.opens_at),
                        "closes_at": iso(inst.closes_at), "missing_papers": len(missing), "user_ids": missing})
    return out


def attention(db: Session) -> dict:
    now = clock.now()

    def n(model, *where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    failed = db.scalars(select(JobRun).where(JobRun.status == "failed")
                        .order_by(JobRun.started_at.desc(), JobRun.id.desc()).limit(20))
    return {
        "worker": worker_status(db),
        "failed_jobs": rows(failed),
        "email": {"failed": n(EmailNotificationJob, EmailNotificationJob.status == "failed"),
                  "queued_over_15min": n(EmailNotificationJob, EmailNotificationJob.status == "queued",
                                         EmailNotificationJob.send_after <= now - timedelta(minutes=15))},
        "modules_pending": n(WorkModule, WorkModule.status == "pending"),
        "draft_questions": n(Question, Question.status == "draft"),
        "allocation_shortages": allocation_shortages(db),
        "evaluation_pending": n(Attempt, Attempt.status == "submitted"),
        "review_queue_open": n(ReviewQueueItem, ReviewQueueItem.status == "open"),
        "disputes_open": n(PerformanceDispute, PerformanceDispute.status == "open"),
        "encryption": key_status(db),
    }

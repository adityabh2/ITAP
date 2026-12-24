"""In-app notifications and the queued e-mail outbox. Both are de-duplicated by key so retries of the scheduler or
worker never send the same message twice. SMTP delivery itself is in ``integrations.email.smtp``.

Transactions: helper functions used by other features (notify, queue_email) only add rows to the caller's
transaction; the endpoint functions and the worker job (process_email_queue) commit their own work.
"""
import hashlib
import re
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...core import clock
from ...core.config import settings
from ...core.security import CurrentUser
from ...integrations.email import smtp
from ...models import EmailDeliveryLog, EmailNotificationJob, EmailProviderSettings, EmailTemplate, Notification, User
from ...utils import get_or_404, rows
from ...utils.pagination import PageParams, envelope, fetch

DEFAULT_TEMPLATES: dict[str, tuple[str, str, str, list[str]]] = {
    # code: (name, subject, body, variables)
    "invitation": ("Account invitation", "You're invited to TALVO",
                   "Hello {{name}},\n\nAn account has been created for you on TALVO. Set your password here (valid for 72 hours):\n{{link}}\n",
                   ["name", "link"]),
    "temp_password": ("Account with a temporary password", "Your TALVO account",
                      "Hello {{name}},\n\nAn account has been created for you on TALVO.\n\nSign in here: {{link}}\n"
                      "E-mail: {{email}}\nTemporary password: {{password}}\n\n"
                      "You will be asked to choose your own password the first time you sign in.\n",
                      ["name", "link", "email", "password"]),
    "verify_email": ("Verify e-mail", "Verify your TALVO e-mail",
                     "Hello {{name}},\n\nConfirm your e-mail address:\n{{link}}\n", ["name", "link"]),
    "password_reset": ("Password reset", "Reset your TALVO password",
                       "Hello {{name}},\n\nReset your password using this single-use link (valid for 2 hours):\n{{link}}\n",
                       ["name", "link"]),
    "registration_received": ("Registration received", "Your TALVO registration is awaiting approval",
                              "Hello {{name}},\n\nYour registration was received and is awaiting approval.\n", ["name"]),
    "access_more_info": ("More information needed", "Your TALVO access request needs one more detail",
                         "Hello {{name}},\n\nBefore your access can be approved, HR asks:\n\n{{note}}\n\n"
                         "Send your request again with the same e-mail address: {{link}}\n", ["name", "note", "link"]),
    "account_approved": ("Account approved", "Your TALVO account is active",
                         "Hello {{name}},\n\nYour account has been approved. Sign in at {{link}}\n", ["name", "link"]),
    "assessment_assigned": ("Assessment assigned", "New assessment: {{assessment}}",
                            "Hello {{name}},\n\n{{assessment}} has been assigned to you.\nOpens: {{opens_at}}\nCloses: {{closes_at}}\nDuration: {{duration}} minutes\nMode: {{mode}}\n",
                            ["name", "assessment", "opens_at", "closes_at", "duration", "mode"]),
    "assessment_reminder": ("Assessment reminder", "Reminder: {{assessment}} opens {{opens_at}}",
                            "Hello {{name}},\n\nThis is a reminder that {{assessment}} opens at {{opens_at}} and closes at {{closes_at}}.\n",
                            ["name", "assessment", "opens_at", "closes_at"]),
    "assessment_cancelled": ("Assessment cancelled", "Cancelled: {{assessment}}",
                             "Hello {{name}},\n\nThe session of {{assessment}} scheduled for {{opens_at}} was cancelled.\n",
                             ["name", "assessment", "opens_at"]),
    "assessment_rescheduled": ("Assessment rescheduled", "Rescheduled: {{assessment}}",
                               "Hello {{name}},\n\n{{assessment}} now opens at {{opens_at}} and closes at {{closes_at}}.\n",
                               ["name", "assessment", "opens_at", "closes_at"]),
    "exam_submitted": ("Examination submitted", "Submitted: {{assessment}}",
                       "Hello {{name}},\n\nYour attempt for {{assessment}} was submitted at {{submitted_at}} ({{reason}}).\n",
                       ["name", "assessment", "submitted_at", "reason"]),
    "result_published": ("Result published", "Result available: {{assessment}}",
                         "Hello {{name}},\n\nYour result for {{assessment}} is available: {{percentage}}% ({{outcome}}).\n",
                         ["name", "assessment", "percentage", "outcome"]),
    "task_assigned": ("Task assigned", "New task: {{task}}",
                      "Hello {{name}},\n\n{{task}} was assigned to you. Due: {{due_date}}. Priority: {{priority}}.\n",
                      ["name", "task", "due_date", "priority"]),
    "task_due": ("Task deadline", "Task due soon: {{task}}",
                 "Hello {{name}},\n\n{{task}} is due on {{due_date}}.\n", ["name", "task", "due_date"]),
    "task_reviewed": ("Work verification", "Work {{decision}}: {{task}}",
                      "Hello {{name}},\n\nYour work on {{task}} was {{decision}}.\n{{comment}}\n",
                      ["name", "task", "decision", "comment"]),
    "review_opened": ("Monthly review open", "Monthly review open: {{month}}",
                      "Hello {{name}},\n\nThe monthly performance review for {{month}} is open. Self-review deadline: {{deadline}}.\n",
                      ["name", "month", "deadline"]),
    "self_review_reminder": ("Self-review reminder", "Reminder: self-review for {{month}}",
                             "Hello {{name}},\n\nPlease complete your self-review for {{month}} by {{deadline}}.\n",
                             ["name", "month", "deadline"]),
    "manager_review_reminder": ("Manager review reminder", "Pending manager reviews for {{month}}",
                                "Hello {{name}},\n\nYou have {{count}} pending monthly reviews for {{month}}.\n",
                                ["name", "month", "count"]),
    "rating_published": ("Monthly rating published", "Your {{month}} performance review is published",
                         "Hello {{name}},\n\nYour monthly review for {{month}} has been published. Rating: {{rating}}.\n",
                         ["name", "month", "rating"]),
    "enrollment_code": ("Employee enrollment code", "Your TALVO code: {{code}}",
                        "Hello,\n\nYour code to confirm this work e-mail is {{code}}. It works for {{minutes}} minutes.\n\n"
                        "If you did not start an employee enrollment, ignore this message. Nobody will ask you for this code.\n", ["code", "minutes"]),
    "candidate_access": ("Recruitment assessment access", "Your TALVO Recruitment Assessment Access",
                         "Hello {{name}},\n\nYou are invited to take an assessment for the position: {{job}}.\n\n"
                         "Assessment: {{assessment}}\nOpens: {{opens_at}}\nCloses: {{closes_at}}\nTime allowed: {{duration}} minutes\n"
                         "Mode: {{mode}}\n\nSign in here: {{link}}\n{{access}}\n\n"
                         "Please note:\n- This sign-in works ONCE and until {{expires_at}}. Use it on the computer you will take the assessment on.\n"
                         "- It is yours alone: do not share or forward it.\n"
                         "- Start at any time while the assessment is open. The timer starts when you start.\n"
                         "- Your answers are saved as you go. If the page or your connection drops, open the same browser again and carry on.\n"
                         "- If you cannot get back in, reply to the recruiter and ask for a new sign-in. Your answers are kept.\n",
                         ["name", "job", "assessment", "opens_at", "closes_at", "duration", "mode", "link", "access", "expires_at", "username", "password"]),
    "candidate_reminder": ("Recruitment assessment reminder", "Reminder: your TALVO assessment for {{job}}",
                           "Hello {{name}},\n\nYou have not started your assessment for the position: {{job}}.\n\n"
                           "Assessment: {{assessment}}\nOpens: {{opens_at}}\nCloses: {{closes_at}}\nTime allowed: {{duration}} minutes\n\n"
                           "Your one-time sign-in is in the message you received earlier. If you cannot find it, reply to the recruiter and ask "
                           "for a new one.\n",
                           ["name", "job", "assessment", "opens_at", "closes_at", "duration", "link", "username"]),
    "development_updated": ("Development plan updated", "Development plan update: {{title}}",
                            "Hello {{name}},\n\nYour development plan was updated: {{title}}.\n", ["name", "title"]),
}

ONE_TIME_SECRETS = {"candidate_access", "enrollment_code"}  # messages whose encrypted password is removed as soon as they are sent

# Earlier wordings of our own, recognised by their fingerprint: replaced only where nobody edited them.
OLD_BODIES = {"candidate_access": "685afaee68d5434a", "candidate_reminder": "e90573c218e49cee"}
OLD_NAMES = ("ITAP", "Merit", "SkillOrbit")  # earlier product names, still found in stored templates
_VAR = re.compile(r"{{\s*(\w+)\s*}}")


def send_context(ctx: dict | None) -> dict:
    """The values a template is filled with. A queued value stored encrypted under `<name>_enc` (a temporary
    password) is decrypted here, at the moment of sending, and offered to the template as `<name>`."""
    from ...core.crypto import decrypt_str
    out = dict(ctx or {})
    for k, v in (ctx or {}).items():
        if k.endswith("_enc") and v:
            out[k[:-4]] = decrypt_str(v)
            del out[k]
    return out


def render(text: str, ctx: dict) -> str:
    return _VAR.sub(lambda m: str(ctx.get(m.group(1), "")), text)


def ensure_templates(db: Session) -> None:
    existing = {t.code: t for t in db.scalars(select(EmailTemplate))}
    for code, (name, subject, body, variables) in DEFAULT_TEMPLATES.items():
        t = existing.get(code)
        if t is None:
            db.add(EmailTemplate(code=code, name=name, subject=subject, body=body, variables=variables))
        elif hashlib.sha256((t.body or "").encode()).hexdigest()[:16] == OLD_BODIES.get(code):
            t.body, t.variables = body, variables
        elif (t.subject, t.body) != (subject, body) and any(
                (t.subject, t.body) == (subject.replace("TALVO", old), body.replace("TALVO", old)) for old in OLD_NAMES):
            # Product renamed (SkillOrbit -> Merit -> ITAP -> TALVO): refresh templates nobody has edited; customised ones are kept.
            t.subject, t.body = subject, body
    for s in db.scalars(select(EmailProviderSettings).where(EmailProviderSettings.sender_name.in_(OLD_NAMES))):
        s.sender_name = "TALVO"


def notify(db: Session, user_id: int, category: str, title: str, body: str | None = None,
           link: str | None = None, dedupe_key: str | None = None) -> None:
    if dedupe_key and db.scalar(select(Notification.id).where(Notification.dedupe_key == dedupe_key)):
        return
    db.add(Notification(user_id=user_id, category=category, title=title, body=body, link=link,
                        dedupe_key=dedupe_key, at=clock.now()))


def queue_email(db: Session, template_code: str, user: User, ctx: dict, dedupe_key: str,
                send_after: datetime | None = None) -> bool:
    """Returns False if an identical job (same dedupe key) already exists."""
    if db.scalar(select(EmailNotificationJob.id).where(EmailNotificationJob.dedupe_key == dedupe_key)):
        return False
    ctx = {"name": user.full_name, **ctx}
    try:
        with db.begin_nested():
            db.add(EmailNotificationJob(
                dedupe_key=dedupe_key, template_code=template_code, to_email=user.email, user_id=user.id,
                context=ctx, send_after=send_after or clock.now()))
    except IntegrityError:
        return False
    return True


def frontend_link(path: str) -> str:
    return settings.frontend_url.rstrip("/") + path


def can_send_email(db: Session) -> bool:
    """True when an enabled mail server is configured, so a queued e-mail can actually leave."""
    return db.scalar(select(EmailProviderSettings.id).where(EmailProviderSettings.is_enabled.is_(True)).limit(1)) is not None


def send_direct(db: Session, to: str, subject: str, body: str) -> None:
    cfg = db.scalar(select(EmailProviderSettings).order_by(EmailProviderSettings.id.desc()))
    if not cfg:
        raise RuntimeError("SMTP is not configured")
    smtp.send(cfg, to, subject, body)


def process_email_queue(db: Session, limit: int = 50) -> int:
    """Send due jobs. Failures back off exponentially up to max_attempts. Returns jobs processed."""
    cfg = db.scalar(select(EmailProviderSettings).where(EmailProviderSettings.is_enabled.is_(True))
                    .order_by(EmailProviderSettings.id.desc()))
    if not cfg:
        return 0
    q = (select(EmailNotificationJob)
         .where(EmailNotificationJob.status == "queued", EmailNotificationJob.send_after <= clock.now())
         .order_by(EmailNotificationJob.send_after).limit(limit))
    if db.bind.dialect.name == "postgresql":
        q = q.with_for_update(skip_locked=True)
    jobs = list(db.scalars(q))
    templates = {t.code: t for t in db.scalars(select(EmailTemplate))}
    for job in jobs:
        tpl = templates.get(job.template_code)
        job.attempts += 1
        try:
            if not tpl:
                raise RuntimeError(f"Template {job.template_code} missing")
            values = send_context(job.context)
            smtp.send(cfg, job.to_email, render(tpl.subject, values), render(tpl.body, values))
            job.status = "sent"
            job.sent_at = clock.now()
            job.last_error = None
            if job.template_code in ONE_TIME_SECRETS:  # the password has left: nothing readable or decryptable stays
                job.context = {k: v for k, v in job.context.items() if not k.endswith("_enc")}
            db.add(EmailDeliveryLog(job_id=job.id, attempt_no=job.attempts, success=True, at=clock.now()))
        except Exception as exc:  # noqa: BLE001 - every failure is logged and retried
            job.last_error = smtp.reason(exc)[:1000]
            db.add(EmailDeliveryLog(job_id=job.id, attempt_no=job.attempts, success=False,
                                    error=job.last_error, at=clock.now()))
            if job.attempts >= job.max_attempts:
                job.status = "failed"
            else:
                job.send_after = clock.now() + timedelta(minutes=2 ** job.attempts)
    db.commit()
    return len(jobs)


# Messages about one session carry the key email:<kind>:<instance>:<user>…; other kinds hold other ids there.
INSTANCE_MAILS = ("assign", "candidate", "remind", "nudge", "resched", "cancel")


def instance_emails(db: Session, instance_id: int, kinds: tuple[str, ...] = INSTANCE_MAILS) -> list[EmailNotificationJob]:
    """Every message about one session, oldest first."""
    return list(db.scalars(select(EmailNotificationJob).where(or_(
        *[EmailNotificationJob.dedupe_key.like(f"email:{k}:{instance_id}:%") for k in kinds])).order_by(EmailNotificationJob.id)))


# --------------------------------------------------------------------------- the user's notification inbox

NOTIFICATION_CAP = 200  # unpaged requests never return more than this (the `limit` parameter is capped too)


def list_notifications(db: Session, cu: CurrentUser, unread_only: bool, limit: int, page: int | None,
                       page_size: int | None, search: str | None = None, category: str | None = None,
                       start: str | None = None, end: str | None = None) -> dict:
    """The caller's own notifications only. `search` matches title/body; `category` filters; `start`/`end` are
    inclusive dates (YYYY-MM-DD)."""
    from ..organization.listing import like, parse_day
    q = select(Notification).where(Notification.user_id == cu.id)
    if unread_only:
        q = q.where(Notification.read_at.is_(None))
    if category:
        q = q.where(Notification.category == category)
    if term := like(search):
        q = q.where(func.lower(Notification.title).like(term, escape="\\")
                    | func.lower(func.coalesce(Notification.body, "")).like(term, escape="\\"))
    if s := parse_day(start):
        q = q.where(Notification.at >= s)
    if e := parse_day(end, end=True):
        q = q.where(Notification.at < e)
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == cu.id,
                                                                           Notification.read_at.is_(None)))
    p = PageParams(page, page_size, cap=min(limit, NOTIFICATION_CAP))
    items, total = fetch(db, q.order_by(Notification.at.desc(), Notification.id.desc()), p)
    out = rows(items, exclude=["dedupe_key"])
    if p.paged:
        return envelope(out, total, p, unread=unread)
    return {"unread": unread, "items": out}


def mark_read(db: Session, cu: CurrentUser, nid: int) -> dict:
    n = get_or_404(db, Notification, nid, "Notification")
    if n.user_id != cu.id:
        raise HTTPException(404, "Notification not found")
    n.read_at = n.read_at or clock.now()
    db.commit()
    return {"ok": True}


def read_all(db: Session, cu: CurrentUser) -> dict:
    db.query(Notification).filter(Notification.user_id == cu.id, Notification.read_at.is_(None)).update(
        {"read_at": clock.now()})
    db.commit()
    return {"ok": True}

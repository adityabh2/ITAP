"""Examination notices while a session runs: it has opened, it is about to close, and an attempt was received.

Assignment, reminders before the opening, changes and results are announced where they happen (scheduler, evaluation).
Every message has a key of its own, so a second worker turn or a restart never sends it twice."""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import clock
from ...models import AssessmentAssignment, AssessmentInstance, AssessmentVersion, Attempt, User
from ...services import scheduler
from ..notifications.service import EmailTemplate, notify, queue_email
from .service import notices

LATE = timedelta(minutes=30)       # an opening noticed later than this is old news
JUST_TOLD = timedelta(minutes=10)  # published this close to the opening: the publication message already said so
TEMPLATES = {
    "assessment_open": ("Assessment open", "Open now: {{assessment}}",
                        "Hello {{name}},\n\n{{assessment}} is open until {{closes_at}}.\nDuration: {{duration}} minutes\nMode: {{mode}}\n\n"
                        "Start it here: {{link}}\n"),
    "assessment_closing": ("Assessment closing soon", "Closing soon: {{assessment}}",
                           "Hello {{name}},\n\n{{assessment}} closes at {{closes_at}} and you have not started it yet.\n"
                           "Leave enough time: it is submitted by itself when it closes.\n\nStart it here: {{link}}\n"),
}


def _template(db: Session, code: str) -> None:
    """Created on first use, so an existing installation gets it without a seed; an edited one is kept."""
    if db.scalar(select(EmailTemplate.id).where(EmailTemplate.code == code)) is None:
        name, subject, body = TEMPLATES[code]
        db.add(EmailTemplate(code=code, name=name, subject=subject, body=body, variables=["name", "assessment", "closes_at", "duration", "mode", "link"]))
        db.flush()


def _waiting(db: Session, inst: AssessmentInstance) -> list[User]:
    return list(db.scalars(select(User).join(AssessmentAssignment, AssessmentAssignment.user_id == User.id).where(
        AssessmentAssignment.instance_id == inst.id, AssessmentAssignment.status == "assigned", User.status == "active")))


def _tell(db: Session, inst: AssessmentInstance, code: str, key: str, title: str) -> int:
    _template(db, code)
    n = 0
    for user in _waiting(db, inst):
        ctx, _ = scheduler.message_context(db, inst, user)
        if queue_email(db, code, user, ctx, dedupe_key=f"email:{key}:{user.id}"):
            notify(db, user.id, "assessment", title.format(ctx["assessment"]), f"Closes {ctx['closes_at']} · {ctx['duration']} minutes",
                   link="/my/assessments", dedupe_key=f"{key}:{user.id}")
            n += 1
    db.commit()
    return n


def run(db: Session) -> int:
    """Worker job: tell people their examination has opened, and those who have not started that it is about to close."""
    now, rule, n = clock.now(), notices(db), 0
    live = select(AssessmentInstance).where(AssessmentInstance.status == "scheduled", AssessmentInstance.opens_at <= now, AssessmentInstance.closes_at > now)
    if rule["notify_open"]:
        for inst in list(db.scalars(live.where(AssessmentInstance.opens_at > now - LATE))):
            told = inst.published_at or inst.created_at
            if scheduler.is_published(inst, now) and clock.aware(told) <= clock.aware(inst.opens_at) - JUST_TOLD:
                n += _tell(db, inst, "assessment_open", f"open:{inst.id}", "Open now: {}")
    if hours := rule["closing_soon_hours"]:
        for inst in list(db.scalars(live.where(AssessmentInstance.closes_at <= now + timedelta(hours=hours)))):
            # A session shorter than the notice period would be "closing soon" from its first minute.
            if scheduler.is_published(inst, now) and clock.aware(inst.closes_at) - clock.aware(inst.opens_at) > timedelta(hours=hours):
                n += _tell(db, inst, "assessment_closing", f"closing:{inst.id}:{int(clock.aware(inst.closes_at).timestamp())}", "Closing soon: {}")
    return n


REASONS = {"manual": "you submitted it", "time_expired": "the time was up", "window_closed": "the examination closed"}


def submitted(db: Session, attempt: Attempt) -> None:
    """Confirm to an employee that an attempt was received. Candidates see it on their own page."""
    user = db.get(User, attempt.user_id)
    if user is None or user.status != "active":
        return
    inst = db.get(AssessmentInstance, attempt.instance_id)
    if inst is None or db.get(AssessmentVersion, inst.version_id) is None:
        return
    ctx, settings = scheduler.message_context(db, inst, user)
    at = scheduler._fmt(attempt.submitted_at, settings.get("timezone") or "Asia/Kolkata")
    why = REASONS.get(attempt.submit_reason, "it was closed by the system")
    if queue_email(db, "exam_submitted", user, {"assessment": ctx["assessment"], "submitted_at": at, "reason": why}, dedupe_key=f"email:submitted:{attempt.id}"):
        notify(db, user.id, "assessment", f"Received: {ctx['assessment']}", f"Submitted {at}: {why}.", link="/my/assessments?view=completed",
               dedupe_key=f"submitted:{attempt.id}")
    db.commit()

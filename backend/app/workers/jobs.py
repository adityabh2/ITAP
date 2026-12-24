"""Every scheduled background job as a plain function ``job(db) -> int`` (items processed).

Each job is idempotent, so a crash or restart in the middle never duplicates results, instances or e-mails, and
each job commits its own work.
"""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import clock
from ..models import EmployeeGoal, MonthlyPerformanceReview, PerformanceReviewCycle, User, WorkItem
from ..modules.auth import enrollment
from ..modules.assessment_rules import notices as exam_notices, service as assessment_rules
from ..modules.campaigns import service as campaigns
from ..modules.evaluation.service import evaluate_pending
from ..modules.module_exams.service import supply_job
from ..modules.examinations.service import expire_due_attempts
from ..modules.learning_modules.outcomes import monthly_snapshots
from ..modules.learning_modules.processing import process_queue as process_materials
from ..modules.notifications import service as notifications
from ..modules.onboarding import resumes, service as onboarding
from ..modules.performance.service import refresh_open_reviews
from ..modules.proctoring.service import purge_expired_evidence, sweep_device_grace, sweep_heartbeats
from ..modules.question_generation.service import process_generation_requests
from ..services import scheduler


def expire_attempts(db: Session) -> int:
    """Close attempts whose deadline has passed (submit + evaluate)."""
    return expire_due_attempts(db)


def device_grace(db: Session) -> int:
    """Apply the frozen proctoring policy to camera/microphone losses never restored within their grace period."""
    return sweep_device_grace(db)


def evaluate_submitted(db: Session) -> int:
    """Retry evaluation of attempts that are submitted but not evaluated."""
    return evaluate_pending(db)


def publish_instances(db: Session) -> int:
    """Publish assessment sessions whose publication time has come and notify the assignees."""
    return scheduler.publish_due_instances(db)


def close_instances(db: Session) -> int:
    """Mark finished sessions closed, missed assignments missed, and release after-close results."""
    return scheduler.close_finished_instances(db)


def send_emails(db: Session) -> int:
    """Send queued e-mails that are due (with exponential back-off on failure)."""
    return notifications.process_email_queue(db)


def generate_module_questions(db: Session) -> int:
    """Generate draft questions for approved modules that requested them."""
    return process_generation_requests(db)


def read_resumes(db: Session) -> int:
    """Read uploaded resumes: details and skills, ready for a person to review."""
    return resumes.process_queue(db)


def create_accounts(db: Session) -> int:
    """Create the accounts of approved new employees and queue the e-mail with their sign-in details."""
    return onboarding.make_accounts(db)


def prepare_assessments(db: Session) -> int:
    """Prepare the examinations the active rules ask for, and publish the approved ones."""
    return assessment_rules.prepare_due(db)


def send_exam_notices(db: Session) -> int:
    """Tell people when an examination opens and, if chosen, before it closes."""
    return exam_notices.run(db)


def build_campaigns(db: Session) -> int:
    """Carry on making examinations for many people, a few seconds at a time."""
    return campaigns.run_due(db)


def run_schedules(db: Session) -> int:
    """Generate upcoming assessment sessions for every active schedule."""
    return scheduler.run_scheduler(db)


def module_exam_supply(db: Session) -> int:
    """A few days before each fortnightly module exam, make sure everyone has enough fresh approved questions."""
    return supply_job(db)


def task_and_review_reminders(db: Session) -> int:
    """Task-due, overdue-goal and monthly-review reminders (de-duplicated per day)."""
    now = clock.now()
    today = now.date()
    n = 0
    for w in db.scalars(select(WorkItem).where(WorkItem.due_date == today + timedelta(days=1),
                                               WorkItem.status.in_(["not_started", "in_progress", "blocked", "on_hold"]))):
        u = db.get(User, w.assignee_id)
        notifications.notify(db, u.id, "task", f"Task due tomorrow: {w.title}", link=f"/my/work/{w.id}",
                             dedupe_key=f"due:{w.id}:{today}")
        if notifications.queue_email(db, "task_due", u, {"task": w.title, "due_date": str(w.due_date)},
                                     dedupe_key=f"email:due:{w.id}:{today}"):
            n += 1
    for g in db.scalars(select(EmployeeGoal).where(EmployeeGoal.due_date < today, EmployeeGoal.status == "active",
                                                   EmployeeGoal.user_id.is_not(None))):
        notifications.notify(db, g.user_id, "task", f"Goal past due: {g.title}", link="/my/goals",
                             dedupe_key=f"goaldue:{g.id}")
    for c in db.scalars(select(PerformanceReviewCycle).where(PerformanceReviewCycle.status == "open")):
        if c.self_review_deadline and 0 <= (c.self_review_deadline - today).days <= 2:
            for r in db.scalars(select(MonthlyPerformanceReview).where(MonthlyPerformanceReview.cycle_id == c.id,
                                                                       MonthlyPerformanceReview.status == "pending_self")):
                u = db.get(User, r.user_id)
                if notifications.queue_email(db, "self_review_reminder", u,
                                             {"month": c.period_month, "deadline": str(c.self_review_deadline)},
                                             dedupe_key=f"email:selfrem:{r.id}:{today}"):
                    n += 1
        if c.manager_review_deadline and 0 <= (c.manager_review_deadline - today).days <= 2:
            pending: dict[int, int] = {}
            for r in db.scalars(select(MonthlyPerformanceReview).where(MonthlyPerformanceReview.cycle_id == c.id,
                                                                       MonthlyPerformanceReview.status == "pending_manager",
                                                                       MonthlyPerformanceReview.reviewer_id.is_not(None))):
                pending[r.reviewer_id] = pending.get(r.reviewer_id, 0) + 1
            for rid, count in pending.items():
                if notifications.queue_email(db, "manager_review_reminder", db.get(User, rid),
                                             {"month": c.period_month, "count": count},
                                             dedupe_key=f"email:mgrrem:{c.id}:{rid}:{today}"):
                    n += 1
    db.commit()
    return n


def purge_evidence(db: Session) -> int:
    """Delete proctoring evidence past its retention date."""
    return purge_expired_evidence(db)


def purge_enrollments(db: Session) -> int:
    """Forget enrollments nobody finished."""
    return enrollment.purge(db)


def refresh_reviews(db: Session) -> int:
    """Recompute evidence for monthly reviews still being written."""
    return refresh_open_reviews(db)


# (name, function) in execution order. FAST jobs run every tick; SLOW jobs about once a minute.
FAST_JOBS = [
    ("expire_attempts", expire_attempts),
    ("sweep_device_grace", device_grace),
    ("sweep_heartbeats", sweep_heartbeats),
    ("evaluate_submitted", evaluate_submitted),
    ("publish_instances", publish_instances),
    ("close_instances", close_instances),
    ("send_emails", send_emails),
    ("generate_module_questions", generate_module_questions),
    ("process_materials", process_materials),
    ("read_resumes", read_resumes),
    ("create_accounts", create_accounts),
    ("build_campaigns", build_campaigns),
]
SLOW_JOBS = [
    ("run_schedules", run_schedules),
    ("prepare_assessments", prepare_assessments),
    ("exam_notices", send_exam_notices),
    ("learning_snapshots", monthly_snapshots),
    ("module_exam_supply", module_exam_supply),
    ("task_and_review_reminders", task_and_review_reminders),
    ("purge_evidence", purge_evidence),
    ("purge_enrollments", purge_enrollments),
    ("refresh_reviews", refresh_reviews),
]

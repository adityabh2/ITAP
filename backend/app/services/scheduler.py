"""Recurring assessment scheduling. Every write is keyed so re-running is harmless:
instances are unique per (schedule_id, occurrence_key), assignments per (instance, user), and
notifications/e-mails per dedupe key."""
import calendar
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core import clock
from ..models import (Assessment, AssessmentAssignment, AssessmentInstance, AssessmentSchedule, AssessmentVersion,
                      Attempt, EmailNotificationJob, EmailTemplate, EmployeeProfile, EvaluationResult, User)
from ..modules.evaluation.service import notify_result
from ..modules.examinations.service import merged_settings
from ..modules.notifications.service import frontend_link, notify, queue_email

HORIZON_DAYS = 21


def _parse_date(v) -> date | None:
    if not v:
        return None
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date | None:
    days = [d for d in range(1, calendar.monthrange(year, month)[1] + 1) if date(year, month, d).weekday() == weekday]
    if n == -1:
        return date(year, month, days[-1])
    return date(year, month, days[n - 1]) if 1 <= n <= len(days) else None


def occurrence_dates(frequency: str, rule: dict, start: date, end: date) -> list[date]:
    """Dates in [start, end] matching the rule, without excluded dates. ``max_occurrences`` (optional) limits the
    series to its first N matching dates counted from ``start_date`` (excluded dates do not count); every date
    produces one session per entry in ``times``.

    Monthly ``month_days``: a day beyond the month's length falls on that month's last day (31 in April -> 30 April,
    ``[15, 30]`` -> 15 and 28/29 February), so a twice-monthly rule always gives two sessions a month; ``-1`` means
    the last day of every month. Days that land on the same date give one session, never two."""
    rs = _parse_date(rule.get("start_date")) or start
    re_ = _parse_date(rule.get("end_date"))
    limit = int(rule["max_occurrences"]) if rule.get("max_occurrences") not in (None, "") else None
    lo, hi = max(start, rs), min(end, re_) if re_ else end
    if limit is not None:  # count from the first date of the series, not from the generation window
        found = occurrence_dates(frequency, {k: v for k, v in rule.items() if k != "max_occurrences"}, rs, hi)
        return [x for x in found[:limit] if x >= lo]
    out: list[date] = []
    d = lo
    while d <= hi:
        ok = False
        if frequency == "daily":
            ok = (d - rs).days % int(rule.get("interval_days") or 1) == 0
        elif frequency == "custom":
            ok = (d - rs).days % max(1, int(rule.get("interval_days") or 1)) == 0
            if rule.get("weekdays"):
                ok = ok and d.weekday() in rule["weekdays"]
        elif frequency == "weekly":
            weeks = int(rule.get("interval_weeks") or 1)
            ok = d.weekday() in (rule.get("weekdays") or [rs.weekday()]) and ((d - rs).days // 7) % weeks == 0
        elif frequency == "monthly":
            last = calendar.monthrange(d.year, d.month)[1]
            for md in rule.get("month_days") or []:
                md = int(md)
                if md == d.day or (d.day == last and (md == -1 or md > last)):
                    ok = True
            for nw in rule.get("nth_weekdays") or []:
                if _nth_weekday(d.year, d.month, int(nw["weekday"]), int(nw["n"])) == d:
                    ok = True
        if ok:
            out.append(d)
        d += timedelta(days=1)
    excluded = {_parse_date(x) for x in rule.get("excluded_dates") or []}
    return [x for x in out if x not in excluded]


def schedule_windows(sched: AssessmentSchedule, start_utc: datetime, end_utc: datetime) -> list[tuple[str, datetime, datetime]]:
    """[(occurrence_key, opens_at_utc, closes_at_utc)] for this schedule overlapping the period."""
    tz = ZoneInfo(sched.timezone or "Asia/Kolkata")
    rule = sched.rule or {}
    window = int(rule.get("window_minutes") or 60)
    if sched.frequency == "once":
        opens_local = datetime.fromisoformat(rule["once_at"])
        opens = (opens_local.replace(tzinfo=tz) if opens_local.tzinfo is None else opens_local).astimezone(ZoneInfo("UTC"))
        closes = opens + timedelta(minutes=window)
        return [("once", opens, closes)]
    times = rule.get("times") or ["10:00"]
    dates = occurrence_dates(sched.frequency, rule, start_utc.astimezone(tz).date(), end_utc.astimezone(tz).date())
    out = []
    for d in dates:
        for t in times:
            hh, mm = (int(x) for x in t.split(":"))
            opens = datetime.combine(d, time(hh, mm), tzinfo=tz).astimezone(ZoneInfo("UTC"))
            out.append((f"{d.isoformat()}T{t}", opens, opens + timedelta(minutes=window)))
    return out


def module_owner_ids(db: Session) -> set[int]:
    """Active users who own or are assigned at least one active work module (the module exam's audience)."""
    from ..modules.learning_modules.learning import module_audience
    return set().union(*module_audience(db).values())


# These roles run TALVO. People who hold one sit an examination only when somebody names them or HR marks them as a participant.
STAFF_ROLES = ("super_admin", "org_admin", "hr_manager", "recruiter", "assessment_manager", "exam_reviewer")


def participants(db: Session, user_ids: set[int]) -> set[int]:
    """Those of `user_ids` who take part in examinations by default."""
    if not user_ids:
        return set()
    from ..models import Role, UserRole
    said = dict(db.execute(select(EmployeeProfile.user_id, EmployeeProfile.participates).where(
        EmployeeProfile.user_id.in_(user_ids), EmployeeProfile.participates.is_not(None))).all())
    staff = set(db.scalars(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id).where(UserRole.user_id.in_(user_ids), Role.code.in_(STAFF_ROLES))))
    return {u for u in user_ids if said.get(u, u not in staff)}


def takes_part(db: Session, user_id: int) -> bool:
    """Should this person see the pages of an employee who is assessed? Also true while an examination is assigned to them by name."""
    if participants(db, {user_id}):
        return True
    return db.scalar(select(AssessmentAssignment.id).join(AssessmentInstance, AssessmentInstance.id == AssessmentAssignment.instance_id).where(
        AssessmentAssignment.user_id == user_id, AssessmentInstance.status == "scheduled", AssessmentInstance.closes_at > clock.now()).limit(1)) is not None


def eligible_user_ids(db: Session, targets: dict) -> set[int]:
    """People matching the targets. ``module_owners: true`` adds everyone who owns or is assigned an active work
    module; it is re-evaluated on every run, so adding or assigning a module enrols people in the next sessions and
    pausing a module (or deactivating a person) drops them from sessions that have not started."""
    if targets.get("module_owners"):
        rest = {k: v for k, v in targets.items() if k != "module_owners"}
        return module_owner_ids(db) | (eligible_user_ids(db, rest) if rest else set())
    cands = targets.get("candidate_user_ids")
    if cands:  # a recruitment assessment: external candidates (restricted accounts), never employees
        rest = {k: v for k, v in targets.items() if k != "candidate_user_ids"}
        found = set(db.scalars(select(User.id).where(User.id.in_(cands), User.status == "candidate")))
        return found | (eligible_user_ids(db, rest) if any(rest.values()) else set())
    excluded = {int(u) for u in targets.get("exclude_user_ids") or []}
    if excluded:
        return eligible_user_ids(db, {k: v for k, v in targets.items() if k != "exclude_user_ids"}) - excluded
    if targets.get("all_employees"):  # the whole organisation: everyone who can sit an exam
        return participants(db, set(db.scalars(select(User.id).join(EmployeeProfile, EmployeeProfile.user_id == User.id)
                                               .where(User.status == "active"))))
    dept = targets.get("department_ids") or []
    desig = targets.get("designation_ids") or []
    users = targets.get("user_ids") or []
    conds = []
    if dept:
        conds.append(EmployeeProfile.department_id.in_(dept))
    if desig:
        conds.append(EmployeeProfile.designation_id.in_(desig))
    if users:
        conds.append(EmployeeProfile.user_id.in_(users))
    if not conds:
        return set()
    q = (select(User.id).join(EmployeeProfile, EmployeeProfile.user_id == User.id)
         .where(User.status == "active", or_(*conds)))
    ids = set(db.scalars(q))
    # If both department and designation filters are given, require the designation within the departments.
    if dept and desig:
        both = set(db.scalars(select(EmployeeProfile.user_id).where(
            EmployeeProfile.department_id.in_(dept), EmployeeProfile.designation_id.in_(desig))))
        ids = both | (ids & set(users))
    named = ids & set(users)  # chosen by name: that is somebody's decision
    return named | participants(db, ids - named)


def _fmt(dt: datetime, tz: str) -> str:
    return clock.aware(dt).astimezone(ZoneInfo(tz)).strftime("%d %b %Y, %I:%M %p %Z")


def is_published(instance: AssessmentInstance, now: datetime | None = None) -> bool:
    """Employees may see, start and be told about an instance only once it is published: the worker stamps
    `published_at` at `publish_at`; an instance whose publish time has passed counts as published even if the
    worker has not run yet (it then only owes the notifications)."""
    if instance.published_at is not None or instance.publish_at is None:
        return True
    return clock.aware(instance.publish_at) <= (now or clock.now())


def publish_time(sched: AssessmentSchedule, opens: datetime, now: datetime) -> datetime:
    """When an occurrence of the schedule becomes visible to employees: `rule.publish_at` (once; local time in the
    schedule's zone), `rule.publish_lead_minutes` before opening (recurring), else immediately. Never after opening."""
    rule = sched.rule or {}
    at = None
    if sched.frequency == "once" and rule.get("publish_at"):
        local = datetime.fromisoformat(str(rule["publish_at"]))
        tz = ZoneInfo(sched.timezone or "Asia/Kolkata")
        at = (local.replace(tzinfo=tz) if local.tzinfo is None else local).astimezone(ZoneInfo("UTC"))
    elif rule.get("publish_lead_minutes") not in (None, ""):
        at = opens - timedelta(minutes=int(rule["publish_lead_minutes"]))
    if at is None or at < now:
        at = now
    return min(at, opens)


def message_context(db: Session, instance: AssessmentInstance, user: User) -> tuple[dict, dict]:
    version = db.get(AssessmentVersion, instance.version_id)
    assessment = db.get(Assessment, instance.assessment_id)
    settings = merged_settings(version.settings)
    tz = settings.get("timezone") or "Asia/Kolkata"
    # Never any question content: title, times, duration, mode and the portal link only.
    ctx = {"assessment": assessment.name, "employee": user.full_name, "opens_at": _fmt(instance.opens_at, tz),
           "closes_at": _fmt(instance.closes_at, tz), "duration": settings["duration_minutes"],
           "mode": "Proctored (camera and microphone required)" if version.mode == "proctored" else "Normal",
           "link": frontend_link("/my/exams")}
    return ctx, settings


def announce(db: Session, instance: AssessmentInstance, uid: int, template: str = "assessment_assigned", again: int = 0) -> None:
    """Tell one assignee about a published instance (in-app + e-mail + reminders). De-duplicated per key; `again` (a time
    stamp) tells somebody who gets it back after it was revoked."""
    more = f":{again}" if again else ""
    user = db.get(User, uid)
    ctx, settings = message_context(db, instance, user)
    if template == "assessment_published":
        ensure_published_template(db)
        title = f"Assessment published: {ctx['assessment']}"
    else:
        title = f"Assessment scheduled: {ctx['assessment']}"
    if user.status == "candidate":
        return  # external candidates get their own invitation with a personal access link (recruitment.assessment)
    notify(db, uid, "assessment", title, f"Opens {ctx['opens_at']}, closes {ctx['closes_at']}",
           link="/my/assessments", dedupe_key=f"assign:{instance.id}:{uid}{more}")
    queue_email(db, template, user, ctx, dedupe_key=f"email:assign:{instance.id}:{uid}{more}")
    _queue_reminders(db, instance, user, ctx, settings, again)


def _queue_reminders(db: Session, instance: AssessmentInstance, user: User, ctx: dict, settings: dict,
                     generation: int = 0) -> None:
    """Reminder e-mails before the opening. ``generation`` > 0 after a time change: the keys of the reminders it
    replaces (now cancelled) stay unique."""
    suffix = f":g{generation}" if generation else ""
    for minutes in settings.get("reminders_minutes") or []:
        when = clock.aware(instance.opens_at) - timedelta(minutes=int(minutes))
        if when >= clock.now():
            queue_email(db, "assessment_reminder", user, ctx,
                        dedupe_key=f"email:remind:{instance.id}:{user.id}:{minutes}{suffix}", send_after=when)


def _instance_jobs(db: Session, instance_id: int, kinds: tuple[str, ...]) -> list[EmailNotificationJob]:
    """Still-queued e-mail jobs of one instance (keys email:<kind>:<instance>:<user>...)."""
    return list(db.scalars(select(EmailNotificationJob).where(
        EmailNotificationJob.status == "queued",
        or_(*[EmailNotificationJob.dedupe_key.like(f"email:{k}:{instance_id}:%") for k in kinds]))))


def withdraw_emails(db: Session, instance_id: int, reason: str = "Session cancelled") -> int:
    """A cancelled session: unsent announcement, reminder and reschedule e-mails are cancelled (never sent)."""
    jobs = _instance_jobs(db, instance_id, ("assign", "remind", "resched", "open", "closing"))
    for job in jobs:
        job.status, job.last_error = "cancelled", reason
    return len(jobs)


def withdraw_emails_of(db: Session, instance_id: int, user_ids: set[int], reason: str) -> None:
    """The same for some people of a session, reminders sent by hand included."""
    for job in _instance_jobs(db, instance_id, ("assign", "remind", "resched", "open", "closing", "nudge")):
        if job.user_id in user_ids:
            job.status, job.last_error = "cancelled", reason


def announce_cancellation(db: Session, instance: AssessmentInstance, uid: int, again: int = 0) -> None:
    """E-mail one assignee that a session they were told about was cancelled (in-app notice is sent separately)."""
    user = db.get(User, uid)
    ctx, _ = message_context(db, instance, user)
    queue_email(db, "assessment_cancelled", user, ctx, dedupe_key=f"email:cancel:{instance.id}:{uid}" + (f":{again}" if again else ""))


def announce_move(db: Session, instance: AssessmentInstance) -> None:
    """The times of a PUBLISHED session changed: refresh the unsent announcement e-mails with the new times, replace
    the reminders (old ones cancelled, new ones at the new times) and e-mail every assignee the new times."""
    for job in _instance_jobs(db, instance.id, ("assign",)):
        user = db.get(User, job.user_id)
        ctx, _ = message_context(db, instance, user)
        job.context = {**(job.context or {}), **ctx}
    old = _instance_jobs(db, instance.id, ("remind",))
    for job in old:
        job.status, job.last_error = "cancelled", "Session rescheduled; replaced by reminders for the new time"
    db.flush()
    generation = 1 + db.scalar(select(func.count()).select_from(EmailNotificationJob).where(
        EmailNotificationJob.dedupe_key.like(f"email:remind:{instance.id}:%"),
        EmailNotificationJob.status == "cancelled"))
    stamp = int(clock.aware(instance.opens_at).timestamp())
    for asg in db.scalars(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == instance.id,
                                                             AssessmentAssignment.status != "cancelled")):
        user = db.get(User, asg.user_id)
        ctx, settings = message_context(db, instance, user)
        _queue_reminders(db, instance, user, ctx, settings, generation)
        queue_email(db, "assessment_rescheduled", user, ctx, dedupe_key=f"email:resched:{instance.id}:{user.id}:{stamp}")


PUBLISHED_TEMPLATE = (
    "Assessment published", "Assessment published: {{assessment}}",
    "Hello {{employee}},\n\n{{assessment}} has been published for you.\nOpens: {{opens_at}}\n"
    "Closes: {{closes_at}}\nDuration: {{duration}} minutes\nMode: {{mode}}\n\n"
    "Open the assessment portal: {{link}}\n",
    ["name", "employee", "assessment", "opens_at", "closes_at", "duration", "mode", "link"])


def ensure_published_template(db: Session) -> None:
    """The publication e-mail template (created on first use so existing installations get it without a seed)."""
    if not db.scalar(select(EmailTemplate.id).where(EmailTemplate.code == "assessment_published")):
        name, subject, body, variables = PUBLISHED_TEMPLATE
        db.add(EmailTemplate(code="assessment_published", name=name, subject=subject, body=body, variables=variables))
        db.flush()


KEY_PERMISSIONS = ("questions.manage", "assessments.manage")


def answer_key_holders(db: Session, user_ids: set[int]) -> set[int]:
    """Users who can see the question bank and answer keys (question bank / assessment managers, super admins).
    They are never assigned an exam and cannot start one (S-012)."""
    if not user_ids:
        return set()
    from ..models import Permission, Role, RolePermission, UserRole
    by_perm = set(db.scalars(select(UserRole.user_id).join(RolePermission, RolePermission.role_id == UserRole.role_id)
                             .join(Permission, Permission.id == RolePermission.permission_id)
                             .where(UserRole.user_id.in_(user_ids), Permission.code.in_(KEY_PERMISSIONS))))
    supers = set(db.scalars(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
                            .where(UserRole.user_id.in_(user_ids), Role.code == "super_admin")))
    return by_perm | supers


def assign_instance(db: Session, instance: AssessmentInstance, extra_user_ids: set[int] | None = None) -> int:
    version = db.get(AssessmentVersion, instance.version_id)
    settings = merged_settings(version.settings)
    targets = eligible_user_ids(db, version.targets or {}) | (extra_user_ids or set())
    targets -= answer_key_holders(db, targets)  # people who can see the answer keys never sit the exam
    module_exam = bool((version.targets or {}).get("module_owners"))
    existing_q = select(AssessmentAssignment.user_id).where(AssessmentAssignment.instance_id == instance.id)
    if module_exam:
        _drop_unenrolled(db, instance, targets)
        if clock.aware(instance.opens_at) > clock.now():  # people dropped before the start can come back
            existing_q = existing_q.where(or_(AssessmentAssignment.status != "cancelled", AssessmentAssignment.revoked_at.is_not(None)))
    existing = set(db.scalars(existing_q))
    published = is_published(instance)
    created = 0
    from ..modules.question_allocation import profile  # local: question_allocation imports this module's users
    fresh = sorted(targets - existing)
    if fresh and existing and not module_exam:
        fresh = _without_newcomers(db, instance, fresh, extra_user_ids or set())
    place = profile.placements(db, fresh)
    topics = profile.topic_skills(db, fresh, place) if fresh else {}
    for uid in fresh:
        asg = db.scalar(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == instance.id,
                                                           AssessmentAssignment.user_id == uid))
        if asg is not None:  # re-enrolled before the session started (module resumed, person re-activated)
            asg.status = "assigned"
        else:
            dep, des = place.get(uid, (None, None))
            db.add(AssessmentAssignment(instance_id=instance.id, user_id=uid, department_id=dep, designation_id=des,
                                        topic_skill_ids=sorted(topics.get(uid, ()))))
        created += 1
        if published:  # before publication nobody is told anything; publish_due_instances announces later
            announce(db, instance, uid)
    db.flush()
    if settings.get("paper_mode") == "unique" and instance.status == "scheduled":
        from ..modules.question_allocation.service import auto_allocate
        auto_allocate(db, instance)  # on shortage: managers are notified, generation carries on
    return created


def _without_newcomers(db: Session, instance: AssessmentInstance, fresh: list[int], asked_for: set[int]) -> list[int]:
    """When the organisation says so, people whose account is newer than a prepared session are not added to it. Somebody a
    manager adds by name always is."""
    from ..modules.assessment_rules.service import notices  # local: that module imports this one
    if notices(db)["joiners_into_open"]:
        return fresh
    made = clock.aware(instance.created_at)
    late = {u for u, at in db.execute(select(User.id, User.created_at).where(User.id.in_(fresh))) if clock.aware(at) > made}
    return [u for u in fresh if u not in late or u in asked_for]


def _drop_unenrolled(db: Session, instance: AssessmentInstance, targets: set[int]) -> None:
    """Module exams: before a session opens, people who no longer qualify (module paused or unassigned, person
    deactivated) are taken off it and their unstarted paper is released. Started attempts are never touched."""
    if instance.status != "scheduled" or clock.aware(instance.opens_at) <= clock.now():
        return
    for asg in db.scalars(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == instance.id,
                                                             AssessmentAssignment.status == "assigned")):
        if asg.user_id in targets or db.scalar(select(Attempt.id).where(Attempt.assignment_id == asg.id).limit(1)):
            continue
        asg.status = "cancelled"
        release_paper(db, instance.id, asg.user_id)
    db.flush()


def release_paper(db: Session, instance_id: int, user_id: int) -> None:
    """The questions reserved for somebody who has not started are free again."""
    from ..models import QuestionAllocation
    for r in db.scalars(select(QuestionAllocation).where(QuestionAllocation.instance_id == instance_id, QuestionAllocation.user_id == user_id)):
        db.delete(r)


def publish_due_instances(db: Session) -> int:
    """Worker job: publish instances whose publish time has come. Stamps `published_at` and tells every active
    assignee (assessment-published notification + e-mail with title, times, duration, mode and portal link)."""
    now = clock.now()
    insts = list(db.scalars(select(AssessmentInstance).where(
        AssessmentInstance.published_at.is_(None), AssessmentInstance.publish_at.is_not(None),
        AssessmentInstance.publish_at <= now, AssessmentInstance.status == "scheduled")
        .order_by(AssessmentInstance.publish_at, AssessmentInstance.id)))
    for inst in insts:
        inst.published_at = now
        if clock.aware(inst.closes_at) > now:
            for asg in db.scalars(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == inst.id,
                                                                     AssessmentAssignment.status != "cancelled")):
                announce(db, inst, asg.user_id, template="assessment_published")
        db.commit()
    return len(insts)


def generate_for_schedule(db: Session, sched: AssessmentSchedule, horizon_days: int = HORIZON_DAYS,
                          revive: set[int] | None = None) -> int:
    """Create the schedule's missing occurrences inside the horizon (idempotent: one instance per occurrence key).

    A cancelled occurrence is never brought back by an ordinary run (a session an administrator cancelled must stay
    cancelled). Only ``revive`` - the instances a schedule edit has just withdrawn (``update_schedule``) - are
    re-activated, with the edited times."""
    assessment = db.get(Assessment, sched.assessment_id)
    if not sched.is_active or assessment.status != "published" or not assessment.current_version_id:
        return 0
    now = clock.now()
    end = now + timedelta(days=horizon_days)
    created = 0
    for key, opens, closes in schedule_windows(sched, now - timedelta(days=1), end):
        if closes <= now:
            continue
        inst = db.scalar(select(AssessmentInstance).where(AssessmentInstance.schedule_id == sched.id,
                                                          AssessmentInstance.occurrence_key == key))
        if inst is None:
            pub = publish_time(sched, opens, now)
            inst = AssessmentInstance(assessment_id=assessment.id, version_id=assessment.current_version_id,
                                      schedule_id=sched.id, occurrence_key=key, opens_at=opens, closes_at=closes,
                                      publish_at=pub, published_at=now if pub <= now else None)
            db.add(inst)
            db.flush()
            created += 1
        elif inst.status == "cancelled" and inst.id in (revive or ()) and clock.aware(inst.opens_at) > now:
            moved = clock.aware(inst.opens_at) != opens or clock.aware(inst.closes_at) != closes
            inst.status, inst.opens_at, inst.closes_at = "scheduled", opens, closes
            inst.version_id = assessment.current_version_id
            if inst.published_at is None:
                pub = publish_time(sched, opens, now)
                inst.publish_at, inst.published_at = pub, (now if pub <= now else None)
            for a in db.scalars(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == inst.id,
                                                                   AssessmentAssignment.revoked_at.is_(None))):
                a.status = "assigned"
            if moved and inst.published_at is not None:
                db.flush()
                announce_move(db, inst)
        if inst.status == "scheduled":
            assign_instance(db, inst)
    sched.generated_until = end
    db.commit()
    return created


def cancel_future_instances(db: Session, sched: AssessmentSchedule, notify_users: bool = True,
                            cancelled_ids: list[int] | None = None) -> int:
    """Used when a schedule changes or is deactivated: only future, unstarted instances are touched.
    ``notify_users`` False = a schedule edit (the caller re-activates what the edited rule still contains and
    withdraws the rest); ids of the instances cancelled here are appended to ``cancelled_ids``."""
    now = clock.now()
    count = 0
    assessment = db.get(Assessment, sched.assessment_id)
    for inst in db.scalars(select(AssessmentInstance).where(
            AssessmentInstance.schedule_id == sched.id, AssessmentInstance.opens_at > now,
            AssessmentInstance.status == "scheduled")):
        if db.scalar(select(Attempt.id).where(Attempt.instance_id == inst.id)):
            continue
        inst.status = "cancelled"
        count += 1
        if cancelled_ids is not None:
            cancelled_ids.append(inst.id)
        if notify_users:
            withdraw_emails(db, inst.id)
        for a in db.scalars(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == inst.id,
                                                               AssessmentAssignment.revoked_at.is_(None))):
            a.status = "cancelled"
            if notify_users and is_published(inst, now):
                notify(db, a.user_id, "assessment", f"Assessment session cancelled: {assessment.name}",
                       dedupe_key=f"cancel:{inst.id}:{a.user_id}:{int(now.timestamp())}")
                announce_cancellation(db, inst, a.user_id)
    return count


def close_finished_instances(db: Session) -> int:
    now = clock.now()
    insts = list(db.scalars(select(AssessmentInstance).where(
        AssessmentInstance.closes_at <= now, AssessmentInstance.closed_processed.is_(False))))
    for inst in insts:
        # Attempts can't outlive the window, but make sure the engine has closed them first.
        if db.scalar(select(Attempt.id).where(Attempt.instance_id == inst.id, Attempt.status == "in_progress")):
            continue
        assessment = db.get(Assessment, inst.assessment_id)
        for a in db.scalars(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == inst.id,
                                                               AssessmentAssignment.status == "assigned")):
            if db.scalar(select(Attempt.id).where(Attempt.assignment_id == a.id).limit(1)):
                a.status = "completed"  # unused retake; the earlier attempt stands
                continue
            a.status = "missed"
            if inst.status != "cancelled":
                notify(db, a.user_id, "assessment", f"Missed assessment: {assessment.name}",
                       dedupe_key=f"missed:{inst.id}:{a.user_id}")
        # Results with the after_close policy become visible now.
        for att, res in db.execute(select(Attempt, EvaluationResult).join(
                EvaluationResult, EvaluationResult.attempt_id == Attempt.id).where(Attempt.instance_id == inst.id)):
            if merged_settings(att.settings)["result_policy"] == "after_close":
                notify_result(db, att, res)
        if inst.status == "scheduled":
            inst.status = "closed"
        inst.closed_processed = True
    db.commit()
    return len(insts)


def run_scheduler(db: Session) -> int:
    """Generate upcoming instances for every active schedule, publish due ones and close finished ones.
    Returns instances created."""
    created = 0
    for sched in list(db.scalars(select(AssessmentSchedule).where(AssessmentSchedule.is_active.is_(True)))):
        created += generate_for_schedule(db, sched)
    publish_due_instances(db)
    close_finished_instances(db)
    return created

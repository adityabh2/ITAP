"""Assessment automation: standing rules that prepare examinations.

A rule never opens an examination by itself unless an administrator switched its approval off. The worker prepares a run
(who, which questions, when), checks the question bank for it and asks for a decision. Approving makes one examination
through the same code as the builder, under a key of its own, so pressing twice or a restart never makes a second one.
People who join later belong to a later run: an examination that is finished, or already prepared, never gains anyone."""
import calendar
import logging
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser, current_user_for
from ...models import (Assessment, AssessmentRule, AssessmentRun, AssessmentRunPerson, Campaign, Department, Designation, ExamTemplate, Organization, Question,
                       RegistrationRequest, Skill, SystemSetting, User)
from ...services.audit import audit
from ...utils import get_or_404, iso
from ..assessments.audience import sitters
from ..assessments.exam_creation import PrecheckIn, QuickCreateIn, quick_create, run_precheck
from ..assessments.templates import ensure_system
from ..exam_campaigns.service import ensure_exists
from ..notifications.service import notify
from ..question_allocation import profile
from ..question_allocation.service import _manager_ids as manager_ids
from .schemas import NoticesIn, RuleIn, SkipIn, WhenIn

log = logging.getLogger("itap.rules")
MANAGE, ADMIN = "assessments.manage", "settings.manage"
WAITING = ("needs_approval", "short", "failed")
CHECK_AGAIN = timedelta(hours=1)
MAX_TRIES = 5
AUDIENCE = ("department_ids", "designation_ids", "user_ids", "all_employees", "exclude_user_ids")
SETTING = "assessment_automation"
# joiners_into_open keeps what TALVO always did: someone who joins a department gets its sessions that are still to come.
DEFAULTS = {"notify_open": True, "closing_soon_hours": 0, "joiners_into_open": True}


def notices(db: Session) -> dict:
    saved = db.scalar(select(SystemSetting.value).where(SystemSetting.key == SETTING)) or {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}


def set_notices(db: Session, cu: CurrentUser, body: NoticesIn) -> dict:
    old, new = notices(db), {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == SETTING))
    if row is None:
        db.add(SystemSetting(key=SETTING, value={**old, **new}))
    else:
        row.value = {**old, **new}
    audit(db, cu.id, "assessment_automation.settings", "system_setting", SETTING, {k: old[k] for k in new}, new)
    db.commit()
    return notices(db)


def _tz(db: Session) -> ZoneInfo:
    return ZoneInfo(getattr(db.scalar(select(Organization)), "timezone", None) or "UTC")


# ------------------------------------------------------------------------------------- rules

def _check_rule(db: Session, cu: CurrentUser, body: RuleIn) -> None:
    ensure_system(db)
    if db.scalar(select(ExamTemplate.id).where(ExamTemplate.key == body.template, ExamTemplate.is_archived.is_(False), ExamTemplate.scope != "personal")) is None:
        raise HTTPException(422, "Choose a shared examination template")
    if len(set(db.scalars(select(Skill.id).where(Skill.id.in_(body.skill_ids or [-1]), Skill.is_active.is_(True))))) != len(set(body.skill_ids)):
        raise HTTPException(422, "Unknown skill")
    ensure_exists(db, body.exam_campaign_id)
    if not body.needs_approval and not cu.has(ADMIN):
        raise HTTPException(403, "Only an administrator can let a rule publish without approval")


def _store(rule: AssessmentRule, body: RuleIn) -> None:
    rule.name, rule.trigger, rule.needs_approval, rule.targets = body.name.strip(), body.trigger, body.needs_approval, body.targets()
    skip = (rule.config or {}).get("skip") or []  # occasions somebody skipped stay skipped when the rule is edited
    rule.config = {**body.model_dump(mode="json", exclude={"name", "trigger", "needs_approval", "is_active", *AUDIENCE}), "skip": skip}


def create_rule(db: Session, cu: CurrentUser, body: RuleIn) -> dict:
    _check_rule(db, cu, body)
    rule = AssessmentRule(organization_id=cu.user.organization_id, active_from=clock.now(), created_by=cu.id, is_active=body.is_active)
    _store(rule, body)
    db.add(rule)
    db.flush()
    audit(db, cu.id, "assessment_rule.create", "assessment_rule", rule.id, new=body.model_dump(mode="json"))
    db.commit()
    return rule_out(db, [rule])[0]


def edit_rule(db: Session, cu: CurrentUser, rule_id: int, body: RuleIn) -> dict:
    """Applies to what is prepared from now on; a run that is already waiting keeps what it was prepared with."""
    rule = get_or_404(db, AssessmentRule, rule_id, "Rule")
    _check_rule(db, cu, body)
    if rule.trigger != body.trigger and db.scalar(select(AssessmentRun.id).where(AssessmentRun.rule_id == rule.id).limit(1)):
        raise HTTPException(409, "This rule has already prepared examinations, so its occasion cannot change. Make a new rule instead.")
    old = {"name": rule.name, "needs_approval": rule.needs_approval, "targets": rule.targets, "config": rule.config}
    _store(rule, body)
    audit(db, cu.id, "assessment_rule.edit", "assessment_rule", rule.id, old, body.model_dump(mode="json"))
    db.commit()
    return rule_out(db, [rule])[0]


def set_active(db: Session, cu: CurrentUser, rule_id: int, active: bool) -> dict:
    rule = get_or_404(db, AssessmentRule, rule_id, "Rule")
    if active and not rule.needs_approval and not cu.has(ADMIN):
        raise HTTPException(403, "Only an administrator can switch on a rule that publishes without approval")
    if active and not rule.is_active:
        rule.active_from = clock.now()  # nothing is caught up for the time it was off
    rule.is_active = active
    audit(db, cu.id, "assessment_rule.on" if active else "assessment_rule.off", "assessment_rule", rule.id)
    db.commit()
    return rule_out(db, [rule])[0]


def delete_rule(db: Session, cu: CurrentUser, rule_id: int) -> dict:
    """Remove a rule. Examinations it already made stay as they are."""
    rule = get_or_404(db, AssessmentRule, rule_id, "Rule")
    for run in list(db.scalars(select(AssessmentRun).where(AssessmentRun.rule_id == rule.id))):
        db.query(AssessmentRunPerson).filter(AssessmentRunPerson.run_id == run.id).delete()
        db.delete(run)
    db.flush()
    audit(db, cu.id, "assessment_rule.delete", "assessment_rule", rule.id, {"name": rule.name})
    db.delete(rule)
    db.commit()
    return {"ok": True}


PERIOD = {"weekly": "week", "fortnightly": "fortnight", "monthly": "month"}
UPCOMING = 6


def occasions(trigger: str, c: dict, tz: ZoneInfo, now: datetime, n: int = UPCOMING) -> list[datetime]:
    """The next `n` local opening times, skipped ones included. Every two weeks is exactly 14 days, counted from the first date, so an
    edit, a pause or a month with 31 days never shifts it. The clock time stays the same when summer time starts or ends."""
    if trigger not in PERIOD or n < 1:
        return []
    h, m = map(int, c["time"].split(":"))
    first = date.fromisoformat(c["starts_on"]) if c.get("starts_on") else None
    last = date.fromisoformat(c["ends_on"]) if c.get("ends_on") else None
    today = now.astimezone(tz).date()
    from_day = max(first, today) if first else today

    def days():
        if trigger == "monthly":
            y, mo = from_day.year, from_day.month
            while True:
                yield date(y, mo, min(c["month_day"], calendar.monthrange(y, mo)[1]))
                y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
        step = 14 if trigger == "fortnightly" else 7
        day = first + timedelta(days=-(-(from_day - first).days // 14) * 14) if trigger == "fortnightly" else from_day + timedelta(days=(c["weekday"] - from_day.weekday()) % 7)
        while True:
            yield day
            day += timedelta(days=step)
    out: list[datetime] = []
    for day in days():
        if last and day > last:
            break
        opens = datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
        if day >= from_day and opens > now:
            out.append(opens)
        if len(out) == n or day.year > from_day.year + 5:
            break
    return out


def _next(rule: AssessmentRule, tz: ZoneInfo, now: datetime) -> tuple[datetime, str] | None:
    """(local opening time, period) of the next examination that is not skipped, or None when the rule has come to its end."""
    skip = set(rule.config.get("skip") or [])
    opens = next((o for o in occasions(rule.trigger, rule.config, tz, now, UPCOMING + len(skip)) if o.date().isoformat() not in skip), None)
    return (opens, PERIOD[rule.trigger]) if opens else None


def _upcoming(rule: AssessmentRule, tz: ZoneInfo, now: datetime, runs: dict[str, AssessmentRun]) -> list[dict]:
    skip = set(rule.config.get("skip") or [])
    out = []
    for o in occasions(rule.trigger, rule.config, tz, now):
        day = o.date().isoformat()
        run = runs.get(f"{PERIOD[rule.trigger]}-{day}")
        out.append({"day": day, "opens_at": o.isoformat(), "skipped": day in skip, "run_id": run.id if run else None, "status": run.status if run else None})
    return out


def preview(db: Session, body: WhenIn) -> dict:
    """The next occasions of a rule that is being written. Saves nothing."""
    tz = _tz(db)
    return {"timezone": str(tz), "upcoming": [{"day": o.date().isoformat(), "opens_at": o.isoformat()} for o in occasions(
        body.trigger, body.model_dump(mode="json"), tz, clock.now())]}


def skip(db: Session, cu: CurrentUser, rule_id: int, body: SkipIn) -> dict:
    """Leave out one occasion, or take it back in. The rhythm of the rule does not move."""
    rule, tz, day = get_or_404(db, AssessmentRule, rule_id, "Rule"), _tz(db), body.day.isoformat()
    if day not in {o.date().isoformat() for o in occasions(rule.trigger, rule.config, tz, clock.now(), 60)}:
        raise HTTPException(422, "This rule has no examination on that day")
    run = db.scalar(select(AssessmentRun).where(AssessmentRun.rule_id == rule.id, AssessmentRun.period_key == f"{PERIOD[rule.trigger]}-{day}").with_for_update())
    if run is not None and run.status in ("approved", "published"):
        raise HTTPException(409, "This examination is already published. Cancel it in the calendar instead.")
    was = [d for d in rule.config.get("skip") or [] if d >= clock.now().astimezone(tz).date().isoformat() and d != day]
    rule.config = {**rule.config, "skip": sorted([*was, day] if body.skipped else was)}
    if run is not None and body.skipped and run.status in WAITING:
        run.status, run.decided_by, run.decided_at = "dismissed", cu.id, clock.now()
    elif run is not None and not body.skipped and run.status == "dismissed":  # prepared, then skipped: look at it again
        run.decided_by = run.decided_at = None
        _verify(db, rule, run, cu)
    audit(db, cu.id, "assessment_rule.skip" if body.skipped else "assessment_rule.unskip", "assessment_rule", rule.id, new={"day": day})
    db.commit()
    return rule_out(db, [rule])[0]


def rule_out(db: Session, rules: list[AssessmentRule]) -> list[dict]:
    tz, now = _tz(db), clock.now()
    names = {k: dict(db.execute(select(m.id, m.name)).all()) for k, m in (("d", Department), ("g", Designation), ("s", Skill))}
    templates = dict(db.execute(select(ExamTemplate.key, ExamTemplate.name)).all())
    last, by_period = {}, {}
    for run in db.scalars(select(AssessmentRun).where(AssessmentRun.rule_id.in_([r.id for r in rules] or [-1])).order_by(AssessmentRun.id)):
        last[run.rule_id] = run
        by_period.setdefault(run.rule_id, {})[run.period_key] = run
    who = dict(db.execute(select(User.id, User.full_name).where(User.id.in_({r.created_by for r in rules if r.created_by} | {-1}))).all())
    out = []
    for r in rules:
        t = r.targets
        people = sitters(db, t)[0]
        coming = _next(r, tz, now) if r.trigger != "joining" else None
        opens = coming[0] if coming else None
        waiting = len(_joiners(db, r, people)[1]) if r.trigger == "joining" and r.is_active else 0
        run = last.get(r.id)
        out.append({"id": r.id, "name": r.name, "trigger": r.trigger, "is_active": r.is_active, "needs_approval": r.needs_approval, "targets": t,
                    "config": r.config, "template_name": templates.get(r.config["template"]), "people": len(people),
                    "audience": ("Entire organisation" if t.get("all_employees") else ", ".join(
                        [names["d"].get(i, "?") for i in t.get("department_ids") or []] + [names["g"].get(i, "?") for i in t.get("designation_ids") or []]
                        + ([f"{len(t['user_ids'])} chosen"] if t.get("user_ids") else []))),
                    "skills": [names["s"].get(i, "?") for i in r.config["skill_ids"]], "created_by": who.get(r.created_by),
                    "next_opens_at": opens.isoformat() if opens and r.is_active else None,
                    "next_prepared_at": (opens - timedelta(days=r.config["prepare_days"])).isoformat() if opens and r.is_active else None,
                    "upcoming": _upcoming(r, tz, now, by_period.get(r.id, {})), "finished": r.trigger != "joining" and opens is None,
                    "waiting_for_profile": waiting, "last_run": {"id": run.id, "status": run.status, "opens_at": iso(run.opens_at)} if run else None})
    return out


def list_rules(db: Session) -> list[dict]:
    return rule_out(db, list(db.scalars(select(AssessmentRule).order_by(AssessmentRule.is_active.desc(), AssessmentRule.name))))


# ------------------------------------------------------------------------------------- preparing

def _joiners(db: Session, rule: AssessmentRule, people: list[int]) -> tuple[list[int], list[int]]:
    """(new people ready for this rule, new people whose profile has nothing to ask about yet). Nobody is taken twice."""
    if not people:
        return [], []
    done = set(db.scalars(select(AssessmentRunPerson.user_id).join(AssessmentRun, AssessmentRun.id == AssessmentRunPerson.run_id)
                          .where(AssessmentRun.rule_id == rule.id)))
    let_in = dict(db.execute(select(RegistrationRequest.user_id, RegistrationRequest.decided_at).where(
        RegistrationRequest.user_id.in_(people), RegistrationRequest.decided_at.is_not(None))).all())  # registered earlier, approved now
    new = [u for u, at in db.execute(select(User.id, User.created_at).where(User.id.in_(people)))
           if clock.aware(let_in.get(u) or at) >= clock.aware(rule.active_from) and u not in done]
    if rule.config["skill_ids"]:
        return sorted(new), []
    topics = profile.topic_skills(db, new)
    return sorted(u for u in new if topics[u]), [u for u in new if not topics[u]]


def _included(db: Session, run: AssessmentRun) -> list[int]:
    return list(db.scalars(select(AssessmentRunPerson.user_id).where(AssessmentRunPerson.run_id == run.id, AssessmentRunPerson.included.is_(True))
                           .order_by(AssessmentRunPerson.user_id)))


def _fields(rule: AssessmentRule) -> dict:
    c = rule.config
    out = {k: c[k] for k in ("questions", "duration_minutes", "mode", "result_policy", "unique_papers", "allow_repeats", "window_hours", "exam_campaign_id") if c.get(k) is not None}
    return {**out, "template": c["template"], "skill_ids": c["skill_ids"], "personal_topics": not c["skill_ids"]}


def _actor(db: Session, user_id: int | None) -> CurrentUser:
    u = db.get(User, user_id) if user_id else None
    cu = current_user_for(db, u) if u is not None and u.status == "active" else None
    if cu is None or not cu.has(MANAGE):
        raise HTTPException(409, "The person who made this rule can no longer create examinations. Open the rule and save it again.")
    return cu


def _verify(db: Session, rule: AssessmentRule, run: AssessmentRun, cu: CurrentUser) -> None:
    """Can everybody get a full paper? Sets needs_approval or short, with the numbers. The caller commits."""
    people = _included(db, run)
    run.checked_at = clock.now()
    if not people:
        run.status, run.message, run.check = "short", "Nobody is left on this examination.", None
        return
    res = run_precheck(db, cu, PrecheckIn(**_fields(rule), user_ids=people))
    run.check = {k: res.get(k) for k in ("ok", "needed", "eligible", "message", "shortage", "without_topics", "advice", "people_count")}
    run.status, run.message = ("needs_approval", None) if res["ok"] else ("short", res["message"])


def _tell(db: Session, run: AssessmentRun, title: str, body: str, key: str) -> None:
    for uid in manager_ids(db):
        notify(db, uid, "assessment", title, body, link="/admin/exams/automation?view=prepared", dedupe_key=f"rule-run:{run.id}:{key}:{uid}")


def _prepare(db: Session, rule: AssessmentRule, key: str, opens: datetime, people: list[int]) -> AssessmentRun:
    opens = opens.astimezone(timezone.utc)
    run = AssessmentRun(rule_id=rule.id, period_key=key, status="short", opens_at=opens, closes_at=opens + timedelta(hours=rule.config["window_hours"]))
    db.add(run)
    db.flush()
    db.add_all(AssessmentRunPerson(run_id=run.id, user_id=u) for u in people)
    db.flush()
    _verify(db, rule, run, _actor(db, rule.created_by))
    audit(db, None, "assessment_run.prepare", "assessment_run", run.id, new={"rule": rule.name, "people": len(people), "status": run.status})
    if run.status == "short":
        _tell(db, run, f"{rule.name}: questions needed", run.message or "", "short")
    elif rule.needs_approval:
        _tell(db, run, f"{rule.name} is ready for approval", f"{len(people)} {'person' if len(people) == 1 else 'people'}.", "ready")
    db.commit()
    return run


def _due(db: Session, rule: AssessmentRule, tz: ZoneInfo, now: datetime) -> tuple[str, datetime, list[int]] | None:
    people = sitters(db, rule.targets)[0]
    if rule.trigger == "joining":
        key = f"join-{now.astimezone(tz).date().isoformat()}"
        ready = _joiners(db, rule, people)[0]
        h, m = map(int, rule.config["time"].split(":"))
        day = now.astimezone(tz).date() + timedelta(days=rule.config["open_after_days"])
        opens = datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
        opens = opens if opens > now else opens + timedelta(days=1)
    else:
        coming = _next(rule, tz, now)
        if coming is None:
            return None
        opens, kind = coming
        key, ready = f"{kind}-{opens.date().isoformat()}", people
        if now < opens - timedelta(days=rule.config["prepare_days"]) and (opens - now) > timedelta(hours=1):
            return None
    if not ready or db.scalar(select(AssessmentRun.id).where(AssessmentRun.rule_id == rule.id, AssessmentRun.period_key == key)):
        return None
    return key, opens, ready


def prepare_due(db: Session) -> int:
    """Worker job: prepare what the active rules ask for, look again at examinations short of questions, publish the ones an
    administrator allowed to go out without approval, and let go of what was never decided in time."""
    n, now, tz = 0, clock.now(), _tz(db)
    for rid in list(db.scalars(select(AssessmentRule.id).where(AssessmentRule.is_active.is_(True)).order_by(AssessmentRule.id))):
        rule = db.get(AssessmentRule, rid)
        try:
            due = _due(db, rule, tz, now)
            if due is not None:
                _prepare(db, rule, *due)
                n += 1
        except HTTPException as e:
            db.rollback()
            rule = db.get(AssessmentRule, rid)
            for uid in manager_ids(db):
                notify(db, uid, "assessment", f"The rule “{rule.name}” could not run", str(e.detail), link="/admin/exams/automation?view=rules",
                       dedupe_key=f"rule-stuck:{rid}:{now.date()}:{uid}")
            db.commit()
    for run_id in list(db.scalars(select(AssessmentRun.id).where(AssessmentRun.status.in_(WAITING + ("approved",))).order_by(AssessmentRun.id))):
        run = db.get(AssessmentRun, run_id)
        rule = db.get(AssessmentRule, run.rule_id)
        if clock.aware(run.closes_at) <= now:
            run.status, run.message = "expired", "Nobody decided before its closing time, so it was not published."
            db.commit()
            n += 1
            continue
        if run.status == "short" and clock.aware(run.checked_at) <= now - CHECK_AGAIN:
            try:
                _verify(db, rule, run, _actor(db, rule.created_by))
                if run.status == "needs_approval" and rule.needs_approval:
                    _tell(db, run, f"{rule.name} is ready for approval", "There are enough questions now.", "ready")
            except HTTPException as e:
                run.message = str(e.detail)
            db.commit()
        by_itself = run.status == "needs_approval" and not rule.needs_approval and rule.is_active
        if by_itself or run.status == "approved" or (run.status == "failed" and run.decided_at and run.tries < MAX_TRIES):
            n += _publish(db, run.id, run.decided_by or rule.created_by)
    return n


def _publish(db: Session, run_id: int, actor_id: int | None) -> bool:
    """Make the examination of a run, once. The key makes a repeated or interrupted attempt return the same one."""
    run = db.scalar(select(AssessmentRun).where(AssessmentRun.id == run_id).with_for_update().execution_options(populate_existing=True))
    if run is None or run.status not in ("needs_approval", "approved", "failed"):
        db.rollback()
        return False
    rule, tz, now = db.get(AssessmentRule, run.rule_id), _tz(db), clock.now()
    run.status, run.tries = "approved", run.tries + 1
    run.decided_at = run.decided_at or now
    db.commit()
    try:
        cu = _actor(db, actor_id)
        opens, closes = clock.aware(run.opens_at).astimezone(tz), clock.aware(run.closes_at).astimezone(tz)
        if opens <= now:  # decided after the planned opening: opens now and still closes as planned
            opens = now.astimezone(tz) + timedelta(minutes=1)
        out = quick_create(db, cu, QuickCreateIn(
            **_fields(rule), name=f"{rule.name} · {clock.aware(run.opens_at).astimezone(tz):%d %b %Y}", user_ids=_included(db, run), publish_mode="schedule",
            opens_at=opens.replace(tzinfo=None), closes_at=closes.replace(tzinfo=None), reminders_minutes=rule.config["reminders_minutes"],
            request_key=f"rule-run-{run.id}"))
        run = db.get(AssessmentRun, run_id)
        run.status, run.message, run.published_at = "published", None, clock.now()
        run.assessment_id, run.campaign_id = out.get("assessment_id"), out.get("campaign_id")
        audit(db, actor_id, "assessment_run.publish", "assessment_run", run.id, new={"assessment_id": run.assessment_id, "campaign_id": run.campaign_id})
        db.commit()
        return True
    except HTTPException as e:
        message, status = str(e.detail), "short" if e.status_code == 409 and "uestions" in str(e.detail) else "failed"
    except Exception:  # noqa: BLE001 - recorded on the run and tried again
        log.exception("Assessment run %s could not be published", run_id)
        message, status = "Something went wrong and it could not be published. It is tried again by itself.", "failed"
    db.rollback()
    run = db.get(AssessmentRun, run_id)
    run.status, run.message = status, message
    if status == "short":
        run.decided_at, run.checked_at = None, clock.now()  # the numbers changed: a person decides again
    _tell(db, run, f"{rule.name} was not published", message, f"failed:{run.tries}")
    db.commit()
    return False


# ------------------------------------------------------------------------------------- decisions

def _run(db: Session, run_id: int, *states: str) -> tuple[AssessmentRun, AssessmentRule]:
    run = get_or_404(db, AssessmentRun, run_id, "Prepared examination")
    if states and run.status not in states:
        raise HTTPException(409, "Someone has already decided about this examination" if run.status in ("approved", "published", "dismissed")
                            else "This examination can no longer be changed" if run.status == "expired" else run.message or "This is not possible now")
    return run, db.get(AssessmentRule, run.rule_id)


def approve(db: Session, cu: CurrentUser, run_id: int) -> dict:
    run, _ = _run(db, run_id, "needs_approval", "failed")
    if clock.aware(run.closes_at) <= clock.now():
        raise HTTPException(409, "Its closing time has passed, so it can no longer be published")
    run.decided_by, run.decided_at, run.tries = cu.id, clock.now(), 0
    audit(db, cu.id, "assessment_run.approve", "assessment_run", run.id)
    db.commit()
    _publish(db, run_id, cu.id)
    db.expire_all()
    return one(db, run_id)


def dismiss(db: Session, cu: CurrentUser, run_id: int) -> dict:
    run, _ = _run(db, run_id, *WAITING)
    run.status, run.decided_by, run.decided_at = "dismissed", cu.id, clock.now()
    audit(db, cu.id, "assessment_run.dismiss", "assessment_run", run.id)
    db.commit()
    return one(db, run_id)


def recheck(db: Session, cu: CurrentUser, run_id: int) -> dict:
    run, rule = _run(db, run_id, *WAITING)
    _verify(db, rule, run, cu)
    db.commit()
    return one(db, run_id)


def set_people(db: Session, cu: CurrentUser, run_id: int, user_ids: list[int], included: bool) -> dict:
    """Leave people out, or take them back in, before the decision."""
    run, rule = _run(db, run_id, *WAITING)
    rows = list(db.scalars(select(AssessmentRunPerson).where(AssessmentRunPerson.run_id == run.id, AssessmentRunPerson.user_id.in_(user_ids))))
    for p in rows:
        p.included = included
    db.flush()
    _verify(db, rule, run, cu)
    audit(db, cu.id, "assessment_run.people", "assessment_run", run.id, new={"users": sorted(p.user_id for p in rows), "included": included})
    db.commit()
    return one(db, run_id)


def _share(db: Session, skill_ids: list[int], needed: int) -> list[dict]:
    """The missing questions of a rule with fixed skills, given one by one to the skill that has the fewest."""
    have = dict.fromkeys(skill_ids, 0)
    have.update(db.execute(select(Question.skill_id, func.count()).where(Question.skill_id.in_(skill_ids or [-1]), Question.status == "active")
                           .group_by(Question.skill_id)).all())
    give = dict.fromkeys(skill_ids, 0)
    for _ in range(needed if skill_ids else 0):
        give[min(skill_ids, key=lambda i: (have[i] + give[i], i))] += 1
    return [{"skill_id": i, "missing": n} for i, n in give.items() if n]


def draft_questions(db: Session, cu: CurrentUser, run_id: int) -> dict:
    """Write the missing questions as drafts for review. A draft is never used until a person approves it."""
    from ..question_generation import service as generator
    run, rule = _run(db, run_id, "short")
    gaps = (run.check or {}).get("shortage") or _share(db, rule.config["skill_ids"], (run.check or {}).get("needed") or 0)
    if not gaps:
        raise HTTPException(409, "No questions are missing. Complete the people's profiles instead.")
    made, notice = 0, None
    for g in gaps[:10]:
        out = generator.run(db, generator.for_skill(db, g["skill_id"]), min(50, g["missing"]), g.get("mix") or None, publish=False, actor_id=cu.id)
        made, notice = made + out["created"], out["notice"] or notice
    audit(db, cu.id, "assessment_run.draft_questions", "assessment_run", run.id, new={"created": made, "rule": rule.name})
    db.commit()
    return {"created": made, "missing": sum(g["missing"] for g in gaps), "notice": notice}


# ------------------------------------------------------------------------------------- what the screens ask

def _runs(db: Session, runs: list[AssessmentRun]) -> list[dict]:
    rules = {r.id: r for r in db.scalars(select(AssessmentRule).where(AssessmentRule.id.in_({r.rule_id for r in runs} | {-1})))}
    totals = {i: (n, k) for i, n, k in db.execute(select(AssessmentRunPerson.run_id, func.count(), func.sum(case((AssessmentRunPerson.included.is_(True), 1), else_=0)))
              .where(AssessmentRunPerson.run_id.in_([r.id for r in runs] or [-1])).group_by(AssessmentRunPerson.run_id))}
    who = dict(db.execute(select(User.id, User.full_name).where(User.id.in_({r.decided_by for r in runs if r.decided_by} | {-1}))).all())
    camps = {c.id: c for c in db.scalars(select(Campaign).where(Campaign.id.in_({r.campaign_id for r in runs if r.campaign_id} | {-1})))}
    templates = {t.key: t for t in db.scalars(select(ExamTemplate).where(ExamTemplate.key.in_({r.config["template"] for r in rules.values()} | {""})))}
    out = []
    for r in runs:
        rule, camp = rules[r.rule_id], camps.get(r.campaign_id)
        t = templates.get(rule.config["template"])
        base = t.config if t else {}
        out.append({"id": r.id, "rule_id": rule.id, "rule": rule.name, "trigger": rule.trigger, "needs_approval": rule.needs_approval, "status": r.status,
                    "opens_at": iso(r.opens_at), "closes_at": iso(r.closes_at), "message": r.message, "check": r.check, "checked_at": iso(r.checked_at),
                    "people": totals.get(r.id, (0, 0))[0], "included": int(totals.get(r.id, (0, 0))[1] or 0),
                    "questions": rule.config.get("questions") or base.get("questions"),
                    "duration_minutes": rule.config.get("duration_minutes") or base.get("duration_minutes"), "mode": rule.config["mode"],
                    "assessment_id": r.assessment_id or (camp.assessment_id if camp else None), "campaign_id": r.campaign_id,
                    "campaign_status": camp.status if camp else None, "decided_by": who.get(r.decided_by), "decided_at": iso(r.decided_at),
                    "created_at": iso(r.created_at)})
    return out


def list_runs(db: Session, group: str) -> list[dict]:
    q = select(AssessmentRun).order_by(AssessmentRun.id.desc()).limit(100)
    q = q.where(AssessmentRun.status.in_(WAITING + ("approved",))) if group == "waiting" else q.where(AssessmentRun.status.not_in(WAITING + ("approved",)))
    return _runs(db, list(db.scalars(q)))


def one(db: Session, run_id: int) -> dict:
    """The recommendation: every person with the skills they would be asked about, and what is in the way."""
    run, rule = _run(db, run_id)
    rows = {p.user_id: p.included for p in db.scalars(select(AssessmentRunPerson).where(AssessmentRunPerson.run_id == run.id))}
    seen = profile.audience_preview(db, rows, people_cap=1000)
    fixed = list(db.scalars(select(Skill.name).where(Skill.id.in_(rule.config["skill_ids"] or [-1])).order_by(Skill.name)))
    people = [{**p, "topics": fixed or p["topics"], "included": rows[p["user_id"]], "ready": bool(fixed or p["topics"])} for p in seen["people"]]
    return {**_runs(db, [run])[0], "skills": fixed or seen["topics"], "personal": not fixed, "list": people}


def overview(db: Session) -> dict:
    n = dict(db.execute(select(AssessmentRun.status, func.count()).group_by(AssessmentRun.status)).all())
    return {"rules": db.scalar(select(func.count()).select_from(AssessmentRule)) or 0,
            "active": db.scalar(select(func.count()).select_from(AssessmentRule).where(AssessmentRule.is_active.is_(True))) or 0,
            "needs_approval": n.get("needs_approval", 0), "short": n.get("short", 0), "failed": n.get("failed", 0), "published": n.get("published", 0),
            "exams": db.scalar(select(func.count()).select_from(Assessment)) or 0, "notices": notices(db)}

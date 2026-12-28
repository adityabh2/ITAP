"""Create an examination from a template in one step, and the live checks the builder runs before that.

The administrator picks a template, the people and the time. The questions come from one of three places: hand-picked
(one shared paper), each person's own topics (personal papers), or the approved bank for the chosen skills. The same
audience and the same configuration rules serve the live check and the creation, so they cannot disagree."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, AssessmentVersion, Campaign, ExamTemplate, Organization,
                       WorkModule)
from ...services.audit import audit
from ...services.idempotency import once
from ...utils import get_or_404
from ..campaigns import service as campaigns
from ..exam_campaigns.service import ensure_exists
from ..examinations.service import merged_settings
from ..question_allocation import service as allocation
from . import service
from .audience import AudienceIn, sitters
from .precheck import check_chosen, personal_blueprint, precheck, seen_by
from .schemas import AssessmentIn, RescheduleIn, ScheduleIn
from .templates import ConfigFields, _apply, _get, _now, ensure_system

# ------------------------------------------------------------------ what the builder sends


class QuickCreateIn(AudienceIn, ConfigFields):
    template: str
    name: str = Field(min_length=1, max_length=200)
    skill_ids: list[int] = Field([], max_length=20)  # empty = the template's default skills
    question_count: int | None = Field(None, ge=1, le=100)
    question_ids: list[int] | None = Field(None, min_length=1, max_length=100)  # hand-picked: one shared paper
    personal_topics: bool = False  # each person's questions come from their own topics (unique papers)
    publish_mode: str | None = Field(None, pattern="^(now|schedule|draft)$")
    publish: bool = True  # older clients: False = save as draft
    opens_at: datetime | None = None  # local time in the organisation's time zone
    closes_at: datetime | None = None  # local; default opens_at + window_hours (one-time exams)
    recurrence: str = Field("once", pattern="^(once|weekly|monthly_15_30)$")
    recurrence_until: datetime | None = None  # last date of a recurring series (local)
    reminders_minutes: list[int] | None = Field(None, max_length=5)  # [] = no reminders
    module_ids: list[int] | None = Field(None, max_length=20)  # results feed these modules' progress
    exam_campaign_id: int | None = None  # the campaign it belongs to
    request_key: str | None = Field(None, max_length=100)  # one per click: the same key never creates a second exam

    @model_validator(mode="after")
    def _times(self):
        if self.closes_at and self.opens_at and self.closes_at <= self.opens_at:
            raise ValueError("The closing time must be after the opening time")
        if any(not 1 <= m <= 7 * 24 * 60 for m in self.reminders_minutes or []):
            raise ValueError("Reminders must be between 1 minute and 7 days before the exam")
        return self


class PrecheckIn(AudienceIn, ConfigFields):
    template: str = "custom"
    skill_ids: list[int] = Field([], max_length=20)
    personal_topics: bool = False  # papers from each person's own topics: no skills to choose


class SeenIn(AudienceIn):
    question_ids: list[int] = Field(min_length=1, max_length=200)


# ------------------------------------------------------------------ live checks (nothing is saved)

def _template(db: Session, cu: CurrentUser, key: str, write: bool = False) -> ExamTemplate:
    try:
        return _get(db, cu, key, write=write)
    except HTTPException as e:
        raise HTTPException(422, f"Unknown template '{key}'") if e.status_code == 404 else e


def run_precheck(db: Session, cu: CurrentUser, body: PrecheckIn) -> dict:
    """The builder's live check: same configuration rules as quick-create, nothing saved."""
    t = _template(db, cu, body.template)
    cfg = _apply(db, dict(t.config), body)
    if body.personal_topics:
        return precheck(db, cfg, None, sitters(db, body.targets())[0])
    skill_ids = list(dict.fromkeys(body.skill_ids or (t.config or {}).get("skill_ids") or []))
    return precheck(db, cfg, skill_ids, sitters(db, body.targets())[0])


def seen(db: Session, body: SeenIn) -> list[dict]:
    people, _ = sitters(db, body.targets())
    return [{"question_id": q, "seen_by": who[:5], "count": len(who)}
            for q, who in seen_by(db, body.question_ids, people).items()]


def audience_count(db: Session, audience: AudienceIn) -> dict:
    """How many people an audience reaches, and how many are left out because they can see the answer keys."""
    people, holders = sitters(db, audience.targets()) if audience.chosen() else ([], 0)
    return {"people": len(people), "excluded_answer_key_holders": holders}


# ------------------------------------------------------------------ where the questions come from

@dataclass
class Questions:
    """The questions of one new examination: rules or a hand-picked list, and whether everyone can be served."""
    blueprint: list[dict]
    skill_ids: list[int]
    check: dict = field(default_factory=lambda: {"ok": True})  # {ok, message, ...}; not ok is a warning on a draft
    notes: list[str] = field(default_factory=list)


def _refuse(message: str, **extra) -> HTTPException:
    err = HTTPException(409, message)
    err.extra = extra
    return err


def _hand_picked(db: Session, body: QuickCreateIn, cfg: dict, people: list[int], draft: bool) -> Questions:
    if body.publish_mode == "schedule" and body.recurrence != "once" and not cfg["allow_repeats"]:
        raise HTTPException(409, "Hand-picked questions repeat in every session of a repeating schedule: allow "
                                 "repeats for this exam, or let questions be picked automatically.")
    check = {"ok": True}
    try:
        qs = check_chosen(db, body.question_ids, people, cfg["allow_repeats"])
    except HTTPException as e:  # a draft may keep already-seen questions, with a warning
        if not draft or not str(e.detail).startswith("Some chosen questions"):
            raise
        qs = check_chosen(db, body.question_ids, people, True)
        check = {"ok": False, "message": e.detail}
    return Questions([], list(dict.fromkeys(q.skill_id for q in qs if q.skill_id)), check)


def _personal(db: Session, cfg: dict, people: list[int], draft: bool) -> Questions:
    blueprint = personal_blueprint(cfg, cfg["questions"])
    cap = allocation.capacity_for_settings(db, {"blueprint": blueprint, "paper_mode": "unique" if cfg["unique_papers"] else "shared",
                                                "allow_repeats": cfg["allow_repeats"],
                                                "max_attempts": cfg.get("max_attempts") or 1}, len(people), people)
    if cap["ok"]:
        return Questions(blueprint, [])
    message = allocation.shortage_message(cap)
    if not draft:
        raise _refuse(message, capacity=cap)
    return Questions(blueprint, [], {"ok": False, "message": message, "capacity": cap})


def _by_skill(db: Session, cfg: dict, skill_ids: list[int], people: list[int], draft: bool) -> Questions:
    check = precheck(db, cfg, skill_ids, people, with_fixes=False)
    if not check["ok"] and not draft:
        raise _refuse(check["message"], precheck=check)
    return Questions(check.pop("blueprint"), skill_ids, check, list(check["advice"]))


# ------------------------------------------------------------------ settings and schedule

def security_settings(toggles: dict) -> dict:
    """Translate template/exam security toggles into the exam engine's settings.security."""
    sec = {"require_camera": toggles["require_camera"], "require_microphone": toggles["require_microphone"],
           "require_fullscreen": toggles["require_fullscreen"], "block_copy_paste": toggles["block_copy_paste"],
           "block_right_click": toggles["block_right_click"], "snapshots_enabled": toggles["snapshots"],
           "manual_review_required": toggles["manual_review"]}
    g = int(toggles.get("grace_seconds", 30) or 0)
    sec["grace_seconds"] = {"camera": g, "microphone": g}
    rule = toggles.get("tab_switch") or "warn_only"
    if rule == "end_now":
        sec.update(auto_submit=True, policy={"tab_switch": ["submit"], "window_blur": ["warn", "final_warn", "submit"]})
    elif rule == "end_third":
        sec.update(auto_submit=True, policy={"tab_switch": ["warn", "final_warn", "submit"],
                                             "window_blur": ["warn", "final_warn", "submit"]})
    else:
        sec.update(auto_submit=False)
    return sec


def _exam_settings(t: ExamTemplate, cfg: dict, body: QuickCreateIn, questions: Questions, module_ids: list[int]) -> dict:
    personal = bool(body.personal_topics) and not body.question_ids
    settings = {
        "duration_minutes": cfg["duration_minutes"], "pass_percentage": cfg["pass_percentage"],
        "max_attempts": cfg["max_attempts"], "result_policy": cfg["result_policy"],
        "show_correct_answers": cfg["show_correct_answers"], "blueprint": questions.blueprint,
        "paper_mode": "unique" if cfg["unique_papers"] else "shared",
        "negative_marking": cfg["negative_marking"], "shuffle_questions": cfg["shuffle_questions"],
        "shuffle_options": cfg["shuffle_options"], "navigation": cfg["navigation"],
        "multi_select": {"mode": cfg["multi_select"], "wrong_penalty": 1},
        "security": security_settings(cfg["security"]),
        "template": {"key": t.key, "name": t.name, "version": t.version, "scope": t.scope},
        "studio": {"skill_ids": questions.skill_ids, "qtypes": cfg["qtypes"], "mix": cfg["mix"],
                   **({"personal_topics": True} if personal else {})},
        "level": cfg["level"], "allow_repeats": cfg["allow_repeats"],
        **({"question_ids": list(dict.fromkeys(body.question_ids))} if body.question_ids else {}),
        **({"module_ids": module_ids} if module_ids else {}),
    }
    if body.reminders_minutes is not None:
        settings["reminders_minutes"] = sorted(set(body.reminders_minutes), reverse=True)
    return settings


def _schedule_body(body: QuickCreateIn, cfg: dict, tz: str) -> ScheduleIn:
    now_local = clock.now().astimezone(ZoneInfo(tz)).replace(tzinfo=None, second=0, microsecond=0)
    opens = body.opens_at.replace(tzinfo=None) if body.opens_at else now_local + timedelta(minutes=1)
    if body.closes_at:
        window = int((body.closes_at.replace(tzinfo=None) - opens).total_seconds() // 60)
    else:
        window = int(cfg["window_hours"]) * 60
    if window < cfg["duration_minutes"]:
        raise HTTPException(422, f"The exam must stay open at least as long as it lasts ({cfg['duration_minutes']} minutes)")
    if body.recurrence == "once":
        return ScheduleIn(frequency="once", rule={"once_at": opens.strftime("%Y-%m-%dT%H:%M"), "window_minutes": window},
                          timezone=tz)
    if window > 6 * 24 * 60:
        raise HTTPException(422, "A recurring exam can stay open for at most 6 days each time")
    rule = {"start_date": opens.date().isoformat(), "times": [opens.strftime("%H:%M")], "window_minutes": window}
    if body.recurrence_until:
        if body.recurrence_until.date() < opens.date():
            raise HTTPException(422, "The series must end after it starts")
        rule["end_date"] = body.recurrence_until.date().isoformat()
    if body.recurrence == "weekly":
        return ScheduleIn(frequency="weekly", rule={**rule, "weekdays": [opens.weekday()]}, timezone=tz)
    # 15th and 30th of every month; the 30th falls on the last day of February.
    return ScheduleIn(frequency="monthly", rule={**rule, "month_days": [15, 30]}, timezone=tz)


# ------------------------------------------------------------------ create, publish and schedule

def _people_or_refuse(db: Session, body: QuickCreateIn) -> tuple[list[int], int]:
    if not body.chosen():
        raise HTTPException(422, "Choose who sits the exam: the entire organisation, departments, designations or people")
    people, holders = sitters(db, body.targets())
    if not people and holders:
        raise HTTPException(422, "Nobody can sit this exam: everyone chosen can see the question bank and answer keys "
                                 "(administrators and question managers never sit exams). Choose employees instead.")
    if not people:
        raise HTTPException(422, "Nobody active matches the chosen departments, designations or people")
    return people, holders


def quick_create(db: Session, cu: CurrentUser, body: QuickCreateIn) -> dict:
    return once(db, cu.id, "quick-create", body.request_key, lambda: _create(db, cu, body))


@dataclass
class Prepared:
    """A request that passed every check: nothing is saved yet."""
    template: ExamTemplate
    cfg: dict
    module_ids: list[int]
    people: list[int]
    holders: int  # chosen people left out because they can see the answer keys
    schedule: ScheduleIn | None
    questions: Questions


def _prepare(db: Session, cu: CurrentUser, body: QuickCreateIn) -> Prepared:
    ensure_system(db)
    t = _template(db, cu, body.template, write=True)
    default_skills = list((t.config or {}).get("skill_ids") or [])
    cfg = _apply(db, dict(t.config), body)  # per-exam changes (never saved to the template)
    body.publish_mode = body.publish_mode or ("now" if body.publish else "draft")
    draft = body.publish_mode == "draft"
    if body.publish_mode == "schedule" and not body.opens_at:
        raise HTTPException(422, "Choose when the exam opens")
    ensure_exists(db, body.exam_campaign_id)
    module_ids = list(dict.fromkeys(body.module_ids or []))
    if module_ids and len(set(db.scalars(select(WorkModule.id).where(WorkModule.id.in_(module_ids))))) != len(module_ids):
        raise HTTPException(422, "Unknown module")
    personal = bool(body.personal_topics) and not body.question_ids
    skill_ids = [] if personal else list(dict.fromkeys(body.skill_ids or default_skills))
    if not (skill_ids or body.question_ids or personal):
        raise HTTPException(422, "Choose at least one skill (this template has no default skills)")
    if body.question_ids:  # one shared paper of exactly these questions
        cfg["questions"], cfg["unique_papers"] = len(set(body.question_ids)), False
    elif body.question_count:
        cfg["questions"] = body.question_count
    people, holders = _people_or_refuse(db, body)
    tz = getattr(db.scalar(select(Organization)), "timezone", None) or "UTC"
    sched = None if draft else _schedule_body(body, cfg, tz)
    questions = (_hand_picked(db, body, cfg, people, draft) if body.question_ids
                 else _personal(db, cfg, people, draft) if personal
                 else _by_skill(db, cfg, skill_ids, people, draft))
    return Prepared(t, cfg, module_ids, people, holders, sched, questions)


def _build(db: Session, cu: CurrentUser, body: QuickCreateIn, p: Prepared, campaign: Campaign | None = None) -> tuple[int, int | None]:
    """Create the prepared examination and, unless it is a draft, publish and schedule it. (assessment id, session id)"""
    t, cfg = p.template, p.cfg
    settings = _exam_settings(t, cfg, body, p.questions, p.module_ids)
    if campaign is not None:
        settings["studio"]["campaign_id"] = campaign.id
    a = service.create_assessment(db, cu, AssessmentIn(
        name=body.name.strip(), description=cfg["instructions"].strip() or None,
        kind=cfg.get("kind") or "skill", mode=cfg["mode"], targets=body.targets(), settings=settings),
        audit_extra={"template": t.key, "skills": p.questions.skill_ids})
    if body.exam_campaign_id:
        db.get(Assessment, a["id"]).exam_campaign_id = body.exam_campaign_id
        db.commit()
    instance_id = None
    if p.schedule is not None:
        try:
            service.publish(db, cu, a["id"])
            service.create_schedule(db, cu, a["id"], p.schedule)
        except Exception:  # expected or not: leave nothing half-made
            db.rollback()
            service.discard_unscheduled(db, a["id"])
            db.commit()
            raise
        instance_id = _first_session(db, a["id"])
    t = db.get(ExamTemplate, t.id)
    t.usage_count = (t.usage_count or 0) + 1
    t.last_used_at = _now()
    audit(db, cu.id, "assessment.quick_create", "assessment", a["id"], None,
          {"template": t.key, "template_version": t.version, "skills": p.questions.skill_ids, "questions": cfg["questions"],
           "publish_mode": body.publish_mode, "recurrence": body.recurrence, "instance_id": instance_id})
    return a["id"], instance_id


def _first_session(db: Session, assessment_id: int) -> int | None:
    return db.scalar(select(AssessmentInstance.id).where(AssessmentInstance.assessment_id == assessment_id)
                     .order_by(AssessmentInstance.opens_at).limit(1))


def _create(db: Session, cu: CurrentUser, body: QuickCreateIn) -> dict:
    p = _prepare(db, cu, body)
    draft = p.schedule is None
    left_out = [f"{p.holders} chosen {'person' if p.holders == 1 else 'people'} can see the answer keys and will not sit it"]
    out = {"questions": p.cfg["questions"], "blueprint": p.questions.blueprint, "publish_mode": body.publish_mode,
           "notes": p.questions.notes + (left_out if p.holders else []), "people": len(p.people),
           "excluded_answer_key_holders": p.holders, **({} if p.questions.check["ok"] else {"warning": p.questions.check})}
    if not draft and len(p.people) >= campaigns.BACKGROUND_FROM:
        c = campaigns.start(db, cu, "internal", body.name.strip(), {"body": body.model_dump(mode="json", exclude={"request_key"}, exclude_unset=True)
                                                                    | {"publish_mode": body.publish_mode}}, len(p.people))
        db.commit()
        return {**out, "campaign_id": c.id, "status": "queued", "assessment_id": None, "instance_id": None}
    assessment_id, instance_id = _build(db, cu, body, p)
    db.commit()
    return {**out, "assessment_id": assessment_id, "instance_id": instance_id, "status": "draft" if draft else "published"}


# ------------------------------------------------------------------ large examinations, made by the worker (campaigns)

def advance(db: Session, c: Campaign, until: float) -> bool:
    """Make the queued examination, or carry on from what an interrupted turn left."""
    cu = campaigns.actor(db, c)
    c.assessment_id = c.assessment_id or campaigns.leftover(db, c)
    c.instance_id = c.instance_id or (_first_session(db, c.assessment_id) if c.assessment_id else None)
    if c.instance_id is None:
        if c.assessment_id:
            service.discard_unscheduled(db, c.assessment_id)
            c.assessment_id = None
            db.commit()
        body = QuickCreateIn(**c.params["body"])
        tz = getattr(db.scalar(select(Organization)), "timezone", None) or "UTC"
        if body.opens_at and body.recurrence == "once" and body.opens_at.replace(tzinfo=None) < clock.now().astimezone(ZoneInfo(tz)).replace(tzinfo=None):
            body.opens_at = None  # the opening time passed while this waited: open now, close as planned
        c.assessment_id, c.instance_id = _build(db, cu, body, _prepare(db, cu, body), c)
        campaigns.beat(db, c)
    inst = db.get(AssessmentInstance, c.instance_id)
    unique = merged_settings(db.get(AssessmentVersion, inst.version_id).settings)["paper_mode"] == "unique"
    if unique and allocation.missing_papers(db, inst):
        allocation.allocate(db, inst, cu.id)  # refused with the numbers when the bank shrank meanwhile
    c.total = c.assignments = db.scalar(select(func.count()).select_from(AssessmentAssignment).where(
        AssessmentAssignment.instance_id == inst.id, AssessmentAssignment.status != "cancelled"))
    c.accounts, c.papers = c.total, c.total - (len(allocation.missing_papers(db, inst)) if unique else 0)
    db.commit()
    return True


def abandon(db: Session, c: Campaign) -> None:
    c.assessment_id = c.assessment_id or campaigns.leftover(db, c)
    if c.assessment_id:
        service.discard_unscheduled(db, c.assessment_id)
        c.assessment_id = None
    db.commit()


def start_now(db: Session, cu: CurrentUser, iid: int) -> dict:
    """Open a scheduled session immediately: it opens now, stays open as long as it was meant to, becomes visible
    to its employees now and they are notified (same rules as reschedule: not once attempts have started)."""
    inst = get_or_404(db, AssessmentInstance, iid, "Instance")
    if inst.status != "scheduled":
        raise HTTPException(409, "Only scheduled sessions can be started")
    now = clock.now().replace(second=0, microsecond=0)
    if clock.aware(inst.opens_at) <= now:
        raise HTTPException(409, "This session is already open")
    window = clock.aware(inst.closes_at) - clock.aware(inst.opens_at)
    out = service.reschedule_instance(db, cu, iid, RescheduleIn(opens_at=now, closes_at=now + window, publish_at=now))
    audit(db, cu.id, "instance.start_now", "assessment_instance", iid, None, {"opens_at": now})
    db.commit()
    return out

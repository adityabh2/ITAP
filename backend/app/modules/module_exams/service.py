"""The fortnightly module exam: one organisation-level automation on top of assessments, schedules and unique papers.

* One assessment ("Fortnightly module exam", created idempotently and remembered in ``system_settings``) with unique
  papers: each person gets ``questions_per_exam`` questions drawn only from the active modules they own or are
  assigned (blueprint scope ``own_modules``); within a session no question is on two papers, and (``never_repeat``)
  nobody ever gets a question they already received - by id or by text, so reordered options do not count as new.
* Targets ``{"module_owners": true}``: recomputed on every scheduler run, so adding, assigning, pausing a module or
  deactivating a person changes who sits the next sessions.
* Scheduled ``monthly`` on ``month_days [15, 30]`` (30 falls on 28/29 February) at a configurable local time.
* Question supply: before each exam (worker job, a few days ahead) and whenever a module changes, every person must
  have enough approved, never-received questions for the next two exams. With AI configured, drafts are generated
  from the module's topics / material (validation + duplicate checks as usual) and, only with ``ai_auto_approve``,
  approved when the AI quality review passes. Without AI nothing is generated silently: the module is shown as
  "Questions needed" and its owner and the admins are notified.

Answers are objective and scored by the existing evaluator; AI only reviews question quality.
"""
import logging
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...integrations.ai import question_ai
from ...models import (Assessment, AssessmentInstance, AssessmentSchedule, AssessmentVersion, Attempt,
                       Organization, Question, QuestionAllocation, QuestionOption, SystemSetting, SystemState, User,
                       WorkModule)
from ...services import scheduler
from ...services.audit import audit
from ...utils import get_or_404
from ..examinations.service import merged_settings
from ..notifications.service import notify

log = logging.getLogger("itap.module_exams")

KEY = "module_exams"
STATE_KEY = "module_exams_supply"
DEFAULTS = {"enabled": False, "questions_per_exam": 10, "time": "10:00", "window_minutes": None,
            "duration_minutes": 20, "ai_auto_approve": False}
EXAM_NAME = "Fortnightly module exam"
MONTH_DAYS = [15, 30]
UPCOMING = 2  # the pool must cover this many coming exams
SUPPLY_LEAD_DAYS = 4  # the worker tops up the pools this many days before an exam
MAX_GENERATE = 50
NEEDED = "Questions needed"
NO_AI = "Questions needed — AI is not configured."


# --------------------------------------------------------------------------- settings storage

def _row(db: Session) -> SystemSetting | None:
    return db.scalar(select(SystemSetting).where(SystemSetting.key == KEY))


def load(db: Session) -> dict:
    r = _row(db)
    return {**DEFAULTS, **((r.value or {}) if r else {})}


def _save(db: Session, cfg: dict) -> None:
    r = _row(db)
    if r is None:
        db.add(SystemSetting(key=KEY, value=dict(cfg)))
    else:
        r.value = dict(cfg)
    db.flush()


def org_tz(db: Session) -> str:
    org = db.scalar(select(Organization))
    return (org.timezone if org else None) or "Asia/Kolkata"


def window_minutes(cfg: dict) -> int:
    """Configured window, or from the opening time to the end of that day."""
    if cfg.get("window_minutes"):
        return int(cfg["window_minutes"])
    hh, mm = (int(x) for x in cfg["time"].split(":"))
    return max(15, 24 * 60 - (hh * 60 + mm))


def exam_settings(cfg: dict, tz: str) -> dict:
    return merged_settings({
        "duration_minutes": int(cfg["duration_minutes"]), "paper_mode": "unique", "max_attempts": 1,
        "blueprint": [{"scope": "own_modules", "count": int(cfg["questions_per_exam"])}],
        "lookback_days": 0, "never_repeat": True, "retakes_disjoint": True, "timezone": tz})


TARGETS = {"module_owners": True}


def _rule(cfg: dict, start: date) -> dict:
    return {"start_date": start.isoformat(), "month_days": list(MONTH_DAYS), "times": [cfg["time"]],
            "window_minutes": window_minutes(cfg)}


# --------------------------------------------------------------------------- dates

def next_exams(db: Session, cfg: dict | None = None, n: int = UPCOMING) -> list[dict]:
    """The next `n` exam sessions that have not opened yet: [{date, opens_at, closes_at}] (15th and 30th / last day)."""
    cfg = cfg or load(db)
    tz = ZoneInfo(org_tz(db))
    now = clock.now()
    today = now.astimezone(tz).date()
    hh, mm = (int(x) for x in cfg["time"].split(":"))
    out = []
    for d in scheduler.occurrence_dates("monthly", {"month_days": MONTH_DAYS}, today, today + timedelta(days=70)):
        opens = datetime.combine(d, time(hh, mm), tzinfo=tz)
        if opens > now:
            out.append({"date": d.isoformat(), "opens_at": opens.isoformat(),
                        "closes_at": (opens + timedelta(minutes=window_minutes(cfg))).isoformat()})
        if len(out) >= n:
            break
    return out


# --------------------------------------------------------------------------- assessment + schedule (idempotent)

def _publish(db: Session, a: Assessment, actor_id: int | None) -> AssessmentVersion:
    """Freeze the definition as a new version. Unlike the studio's publish this never refuses on a short pool: a
    person without enough questions simply gets no paper ("Questions needed") while everyone else sits the exam.
    Future sessions that have not started move to the new version and get fresh papers."""
    from ..question_allocation import service as allocation
    n = (db.scalar(select(func.max(AssessmentVersion.version)).where(AssessmentVersion.assessment_id == a.id)) or 0) + 1
    v = AssessmentVersion(assessment_id=a.id, version=n, mode=a.mode, settings=merged_settings(a.settings),
                          targets=dict(a.targets or {}), published_by=actor_id, published_at=clock.now())
    db.add(v)
    db.flush()
    a.current_version_id, a.status = v.id, "published"
    audit(db, actor_id, "assessment.publish", "assessment", a.id, new={"version": n, "source": "module_exams"})
    for inst in db.scalars(select(AssessmentInstance).where(AssessmentInstance.assessment_id == a.id,
                                                            AssessmentInstance.opens_at > clock.now(),
                                                            AssessmentInstance.status == "scheduled")):
        if not db.scalar(select(Attempt.id).where(Attempt.instance_id == inst.id)):
            inst.version_id = v.id
            allocation.release(db, inst, actor_id)
    db.flush()
    return v


def exam_assessment(db: Session, cfg: dict | None = None) -> Assessment | None:
    cfg = cfg or load(db)
    a = db.get(Assessment, cfg["assessment_id"]) if cfg.get("assessment_id") else None
    return a if a is not None and a.status not in ("archived", "deleted") else None


def exam_schedule(db: Session, cfg: dict | None = None) -> AssessmentSchedule | None:
    cfg = cfg or load(db)
    s = db.get(AssessmentSchedule, cfg["schedule_id"]) if cfg.get("schedule_id") else None
    return s if s is not None and s.is_active else None


def sync(db: Session, actor_id: int | None) -> dict:
    """Make the assessment, its published version and its schedule match the settings. Running it again with the
    same settings changes nothing. Commits."""
    cfg = load(db)
    tz = org_tz(db)
    a = exam_assessment(db, cfg)
    if a is None:
        a = Assessment(name=EXAM_NAME, kind="custom", mode="normal", settings=exam_settings(cfg, tz),
                       targets=dict(TARGETS), created_by=actor_id,
                       description="Every 15 days (15th and 30th). Each person answers questions from their own "
                                   "modules; nobody ever gets the same question twice.")
        db.add(a)
        db.flush()
        audit(db, actor_id, "assessment.create", "assessment", a.id, new={"source": "module_exams"})
        cfg["assessment_id"] = a.id
    desired = exam_settings(cfg, tz)
    if a.settings != desired or a.targets != TARGETS:
        a.settings, a.targets = desired, dict(TARGETS)
    sched = exam_schedule(db, cfg)
    if cfg["enabled"]:
        v = db.get(AssessmentVersion, a.current_version_id) if a.current_version_id else None
        if a.status != "published" or v is None or v.settings != desired or v.targets != TARGETS:
            _publish(db, a, actor_id)
        today = clock.now().astimezone(ZoneInfo(tz)).date()
        if sched is None:
            sched = AssessmentSchedule(assessment_id=a.id, frequency="monthly", rule=_rule(cfg, today), timezone=tz,
                                       created_by=actor_id)
            db.add(sched)
            db.flush()
            audit(db, actor_id, "schedule.create", "assessment_schedule", sched.id, new={"rule": sched.rule})
            cfg["schedule_id"] = sched.id
        else:
            want = _rule(cfg, date.fromisoformat(sched.rule.get("start_date") or today.isoformat()))
            if sched.rule != want or sched.timezone != tz:
                withdrawn: list[int] = []
                scheduler.cancel_future_instances(db, sched, notify_users=False, cancelled_ids=withdrawn)
                old = sched.rule
                sched.rule, sched.timezone = want, tz
                audit(db, actor_id, "schedule.update", "assessment_schedule", sched.id, {"rule": old}, {"rule": want})
                _save(db, cfg)
                db.commit()
                scheduler.generate_for_schedule(db, sched, revive=set(withdrawn))
                for iid in withdrawn:
                    if db.get(AssessmentInstance, iid).status == "cancelled":
                        scheduler.withdraw_emails(db, iid, "Session removed by a schedule change")
        _save(db, cfg)
        db.commit()
        scheduler.generate_for_schedule(db, sched)  # creates the coming sessions, enrols people, deals papers
    else:
        if sched is not None:  # paused: future sessions that have not started are cancelled (people are told)
            sched.is_active = False
            n = scheduler.cancel_future_instances(db, sched)
            audit(db, actor_id, "schedule.deactivate", "assessment_schedule", sched.id, new={"cancelled_instances": n})
            cfg["schedule_id"] = None
        _save(db, cfg)
        db.commit()
    return cfg


def settings_out(db: Session) -> dict:
    cfg = load(db)
    a = exam_assessment(db, cfg)
    return {"enabled": cfg["enabled"], "questions_per_exam": cfg["questions_per_exam"], "time": cfg["time"],
            "window_minutes": cfg["window_minutes"], "effective_window_minutes": window_minutes(cfg),
            "duration_minutes": cfg["duration_minutes"], "ai_auto_approve": cfg["ai_auto_approve"],
            "ai_available": question_ai.ai_available(), "timezone": org_tz(db), "month_days": MONTH_DAYS,
            "assessment_id": a.id if a else None, "schedule_id": cfg.get("schedule_id"),
            "next_exams": next_exams(db, cfg)}


def update_settings(db: Session, cu: CurrentUser, body) -> dict:
    data = body.model_dump()
    if data["window_minutes"] and data["duration_minutes"] > data["window_minutes"]:
        raise HTTPException(422, "The exam duration must fit inside the window")
    cfg = load(db)
    old = {k: cfg.get(k) for k in DEFAULTS}
    cfg.update(data)
    if data["duration_minutes"] > window_minutes(cfg):
        raise HTTPException(422, "The exam duration must fit inside the window")
    _save(db, cfg)
    audit(db, cu.id, "module_exams.settings", "system_setting", None, old, data)
    db.commit()
    sync(db, cu.id)
    if cfg["enabled"]:
        try:
            ensure_supply(db, actor_id=cu.id)
            db.commit()
        except Exception:  # noqa: BLE001 - supply problems never undo the settings change
            log.exception("Module exams: question supply after a settings change failed")
            db.rollback()
    return settings_out(db)


# --------------------------------------------------------------------------- pools

def _served_ids(db: Session, uid: int) -> set[int]:
    """Identity clusters the person was already served in an attempt (the allocator's history, without reservations
    for coming sessions: those still count toward the coming exams), so a reordered, re-punctuated or
    near-identical copy is not "unused"."""
    from ..question_allocation.service import served_history
    return served_history(db, [uid], include_reserved=False)[uid]


def _module_counts(db: Session, m: WorkModule, seen: set[int] | None) -> dict:
    """Approved questions of the module a person has not received yet (None = nobody's history; each identity
    cluster counts once), how many were excluded because the person already saw them, and drafts."""
    from ..question_allocation.identity import catalog
    cat = catalog(db)
    clusters: set[int] = set()
    excluded: set[int] = set()
    for (qid,) in db.execute(select(Question.id).where(Question.module_id == m.id, Question.status == "active")):
        c = cat.cluster(qid)
        (excluded if seen and c in seen else clusters).add(c)
    drafts = db.scalar(select(func.count()).select_from(Question).where(Question.module_id == m.id,
                                                                         Question.status == "draft")) or 0
    return {"unused": len(clusters), "seen": len(excluded - clusters), "drafts": drafts}


def person_pool(db: Session, uid: int, cfg: dict, dates: list[dict]) -> dict:
    from ..learning_modules.learning import modules_of
    mods = modules_of(db, uid)
    seen = _served_ids(db, uid)
    needed = int(cfg["questions_per_exam"]) * len(dates)
    rows = []
    for m in mods:
        c = _module_counts(db, m, seen)
        rows.append({"id": m.id, "name": m.name, "owner_id": m.user_id, "topics": list(m.topics or []),
                     "own": m.user_id == uid, **c})
    available = sum(r["unused"] for r in rows)
    excluded = sum(r.pop("seen") for r in rows)
    short = max(0, needed - available)
    share = -(-needed // len(rows)) if rows else needed
    for r in rows:
        r["status"] = "needs_questions" if short and r["unused"] < share else "ready"
        r["gap"] = max(0, share - r["unused"]) if short else 0
    return {"user_id": uid, "available": available, "needed": needed, "short": short,
            "status": "ok" if not short else "short", "modules": rows, "excluded_seen": excluded,
            "message": (f"{NEEDED}: {short} more questions ({excluded} questions excluded because people already "
                        "saw them)") if short else None}


def audience(db: Session) -> list[int]:
    """People who sit the module exam: owners and assignees of active modules, minus answer-key holders."""
    ids = scheduler.module_owner_ids(db)
    return sorted(ids - scheduler.answer_key_holders(db, ids))


def overview(db: Session) -> dict:
    cfg = load(db)
    dates = next_exams(db, cfg)
    ai = question_ai.ai_available()
    people = []
    for uid in audience(db):
        u = db.get(User, uid)
        people.append({"name": u.full_name, **person_pool(db, uid, cfg, dates)})
    people.sort(key=lambda p: (p["status"] != "short", p["name"]))
    sched = exam_schedule(db, cfg)
    sessions = []
    if sched is not None:
        for inst in db.scalars(select(AssessmentInstance).where(AssessmentInstance.schedule_id == sched.id,
                                                                AssessmentInstance.status != "cancelled")
                               .order_by(AssessmentInstance.opens_at.desc()).limit(6)):
            papers = db.scalar(select(func.count(func.distinct(QuestionAllocation.user_id))).where(
                QuestionAllocation.instance_id == inst.id)) or 0
            sessions.append({"id": inst.id, "opens_at": clock.aware(inst.opens_at).isoformat(),
                             "closes_at": clock.aware(inst.closes_at).isoformat(), "status": inst.status,
                             "papers": papers})
    return {"settings": settings_out(db), "ai_available": ai, "next_exams": dates,
            "short_label": NEEDED if ai else NO_AI, "people": people,
            "short_count": sum(1 for p in people if p["status"] == "short"), "sessions": sessions}


def my_overview(db: Session, cu: CurrentUser) -> dict:
    """What a person may see about their own exam: dates and counts only, never questions."""
    cfg = load(db)
    dates = next_exams(db, cfg)
    sits = cu.id in audience(db)
    pool = person_pool(db, cu.id, cfg, dates)
    for r in pool["modules"]:
        r.pop("drafts", None)
    return {"enabled": cfg["enabled"], "sits_exam": sits, "next_exams": dates if cfg["enabled"] else [],
            "questions_per_exam": cfg["questions_per_exam"], "duration_minutes": cfg["duration_minutes"],
            "status": pool["status"], "short": pool["short"], "modules": pool["modules"]}


# --------------------------------------------------------------------------- supply

def _admin_note(db: Session, m: WorkModule, title: str, body: str, key: str) -> None:
    from ..learning_modules.service import notify_reviewers
    notify_reviewers(db, m, title, body, key)


def _ai_review(db: Session, m: WorkModule, ids: list[int], actor_id: int | None) -> int:
    """Approve the AI drafts that pass the AI quality review. A failed review call leaves them all as drafts."""
    qs = [db.get(Question, i) for i in ids]
    items = [{"qtype": q.qtype, "difficulty": q.difficulty, "title": q.title, "scenario": q.scenario,
              "options": [{"text": o.text, "is_correct": o.is_correct} for o in db.scalars(
                  select(QuestionOption).where(QuestionOption.question_id == q.id).order_by(QuestionOption.position))]}
             for q in qs]
    verdicts = question_ai.ai_review(f"{m.name} (topics: {', '.join(m.topics or [])})", items)
    if verdicts is None:
        return 0
    approved = 0
    for q, v in zip(qs, verdicts):
        q.source_ref = {**(q.source_ref or {}), "ai_review": {"passed": v["passed"], "reason": v["reason"]}}
        if v["passed"]:
            q.status = "active"
            approved += 1
    audit(db, actor_id, "module.questions_ai_review", "work_module", m.id,
          new={"reviewed": len(qs), "approved": approved,
               "question_ids": [q.id for q in qs if q.status == "active"]})
    return approved


def _skill_split(db: Session, m: WorkModule, count: int) -> list[tuple[int | None, int]]:
    """Spread `count` over the module's skills so every mapped skill gets questions (skill history per skill)."""
    from ..learning_modules.service import module_skill_ids
    skills = module_skill_ids(db, m) or [None]
    base, extra = divmod(count, len(skills))
    return [(s, base + (1 if i < extra else 0)) for i, s in enumerate(skills) if base + (1 if i < extra else 0)]


def supply_module(db: Session, m: WorkModule, gap: int, exam_date: str, cfg: dict, actor_id: int | None) -> dict:
    """Close a module's gap of `gap` questions. Returns what happened (for the caller / tests)."""
    from ..question_generation import service as qgen
    out = {"module_id": m.id, "gap": gap, "generated": 0, "approved": 0, "notified": False, "generator": None}
    if gap <= 0:
        return out
    if question_ai.ai_available():
        drafts = db.scalar(select(func.count()).select_from(Question).where(
            Question.module_id == m.id, Question.status == "draft", Question.source == "ai")) or 0
        want = min(MAX_GENERATE, gap - drafts)
        created: list[int] = []
        if want > 0:
            use_material = bool(qgen.source_documents(db, m))
            for skill_id, n in _skill_split(db, m, want):
                r = qgen.generate(db, m, n, publish=False, actor_id=actor_id, allow_template=False,
                                  skill_id=skill_id, use_material=use_material)
                created += [x["id"] for x in r["questions"]]
            out["generator"] = "ai"
            out["generated"] = len(created)
        if created and cfg.get("ai_auto_approve"):
            out["approved"] = _ai_review(db, m, created, actor_id)
        left = gap - out["approved"]
        if left > 0:
            _admin_note(db, m, f"Approve questions for {m.name}",
                        f"Add or approve {left} questions for {m.name} before {exam_date}. "
                        "AI drafts are waiting for review.", f"modexam-review:{m.id}:{exam_date}:{left}")
            out["notified"] = True
        return out
    # No AI: never pretend. Nothing is generated; people are asked to act.
    _admin_note(db, m, f"{NO_AI} {m.name}",
                f"Add or approve {gap} questions for {m.name} before {exam_date}. Write them, or use the built-in "
                "templates, then approve.", f"modexam-short:{m.id}:{exam_date}:{gap}")
    notify(db, m.user_id, "module", f"Questions needed for {m.name}",
           f"{m.name} needs {gap} more approved questions before the {exam_date} exam. An admin has been asked to "
           "add them; adding topics or learning material helps.", link="/my/learning",
           dedupe_key=f"modexam-short-owner:{m.id}:{exam_date}:{gap}")
    out["notified"] = True
    return out


def ensure_supply(db: Session, user_ids: list[int] | None = None, actor_id: int | None = None) -> list[dict]:
    """Top up every (or the given) person's pool for the next exams. Idempotent: AI generation counts existing AI
    drafts, and notifications are de-duplicated per module, exam date and gap. Flushes; the caller commits."""
    cfg = load(db)
    dates = next_exams(db, cfg)
    if not dates:
        return []
    people = audience(db)
    if user_ids is not None:
        people = [u for u in people if u in set(user_ids)]
    gaps: dict[int, int] = {}
    mods: dict[int, WorkModule] = {}
    for uid in people:
        pool = person_pool(db, uid, cfg, dates)
        for r in pool["modules"]:
            if r["gap"] > 0:
                gaps[r["id"]] = max(gaps.get(r["id"], 0), r["gap"])
                mods[r["id"]] = db.get(WorkModule, r["id"])
    results = [supply_module(db, mods[mid], gap, dates[0]["date"], cfg, actor_id) for mid, gap in sorted(gaps.items())]
    db.flush()
    return results


def on_module_changed(db: Session, module_id: int, actor_id: int | None) -> None:
    """After a module is added, edited, approved, paused/resumed or (un)assigned: enrol/drop people and top up the
    pools. Never breaks the module action that triggered it."""
    cfg = load(db)
    if not cfg["enabled"]:
        return
    try:
        m = db.get(WorkModule, module_id)
        if m is not None and m.status == "active":
            from ..learning_modules.learning import module_audience
            ensure_supply(db, sorted(module_audience(db).get(m.id, set())), actor_id)
            db.commit()
        sched = exam_schedule(db, cfg)
        if sched is not None:
            scheduler.generate_for_schedule(db, sched)
    except Exception:  # noqa: BLE001
        log.exception("Module exams: update after a module change failed")
        db.rollback()


def supply_job(db: Session) -> int:
    """Worker job: a few days before each exam, top up everyone's pool once per day."""
    cfg = load(db)
    if not cfg["enabled"]:
        return 0
    dates = next_exams(db, cfg, 1)
    if not dates:
        return 0
    tz = ZoneInfo(org_tz(db))
    today = clock.now().astimezone(tz).date()
    if (date.fromisoformat(dates[0]["date"]) - today).days > SUPPLY_LEAD_DAYS:
        return 0
    stamp = f"{dates[0]['date']}:{today.isoformat()}"
    state = db.get(SystemState, STATE_KEY)
    if state is not None and (state.value or {}).get("stamp") == stamp:
        return 0
    results = ensure_supply(db)
    if state is None:
        db.add(SystemState(key=STATE_KEY, value={"stamp": stamp}, updated_at=clock.now()))
    else:
        state.value, state.updated_at = {"stamp": stamp}, clock.now()
    db.commit()
    return len(results)


# --------------------------------------------------------------------------- manual questions

def _module_for_questions(db: Session, cu: CurrentUser, mid: int) -> WorkModule:
    from ..learning_modules.service import ensure_question_reader
    m = get_or_404(db, WorkModule, mid, "Module")
    ensure_question_reader(db, cu, m)  # never the module's own employee: they would know their exam's answers
    return m


def _clean(body) -> dict:
    from ..question_generation.service import validate_item
    item = validate_item({"qtype": body.qtype, "title": body.title, "scenario": body.scenario,
                          "difficulty": body.difficulty, "explanation": body.explanation,
                          "options": [o.model_dump() for o in body.options]})
    if item is None:
        raise HTTPException(422, "Check the question: single choice and scenario need 4 options with one correct; "
                                 "multiple choice 4 options with 2 or 3 correct; true/false 2 options with one "
                                 "correct; options must differ; difficulty easy, medium or hard")
    return item


def _duplicate(db: Session, item: dict, exclude: int | None = None) -> bool:
    """Same normalised text, or the same option-order-independent fingerprint, as a non-rejected bank question."""
    from ..question_allocation.identity import fingerprint, text_hash
    fp = fingerprint(item["title"], [o["text"] for o in item["options"]])
    th = text_hash(item["title"], item.get("scenario"))
    for qid, f, title, scenario in db.execute(select(Question.id, Question.fingerprint, Question.title,
                                                     Question.scenario).where(Question.status != "rejected")):
        if qid != exclude and (f == fp or text_hash(title, scenario) == th):
            return True
    return False


def write_question(db: Session, cu: CurrentUser, mid: int, body) -> dict:
    from ..question_generation.service import question_with_options
    from ..question_allocation.identity import fingerprint
    m = _module_for_questions(db, cu, mid)
    if m.status not in ("active", "paused"):
        raise HTTPException(409, "Approve the module before adding questions")
    item = _clean(body)
    if _duplicate(db, item):
        raise HTTPException(409, "This question already exists in the bank (same text, or the same options in another "
                                 "order)")
    q = Question(qtype=item["qtype"], title=item["title"], scenario=item.get("scenario"), skill_id=m.skill_id,
                 difficulty=item["difficulty"], marks=1, negative_marks=0, explanation=item.get("explanation"),
                 tags=[m.name], status="active" if body.approve else "draft",
                 fingerprint=fingerprint(item["title"], [o["text"] for o in item["options"]]), created_by=cu.id,
                 module_id=m.id, source="manual", version=1, source_ref={"generator": "manual"})
    db.add(q)
    db.flush()
    q.root_id = q.id
    for i, o in enumerate(item["options"]):
        db.add(QuestionOption(question_id=q.id, position=i, text=o["text"], is_correct=o["is_correct"]))
    audit(db, cu.id, "module.question_write", "work_module", m.id, new={"question_id": q.id, "status": q.status})
    db.commit()
    on_module_changed(db, m.id, cu.id)
    return question_with_options(db, q)


def edit_draft(db: Session, cu: CurrentUser, qid: int, body) -> dict:
    from ..question_generation.service import question_with_options
    from ..question_allocation.identity import fingerprint
    q = get_or_404(db, Question, qid, "Question")
    if q.module_id is None:
        raise HTTPException(409, "Only module questions can be edited here")
    _module_for_questions(db, cu, q.module_id)
    if q.status != "draft":
        raise HTTPException(409, "Only drafts can be edited here")
    item = _clean(body)
    if _duplicate(db, item, exclude=q.id):
        raise HTTPException(409, "This question already exists in the bank")
    old = {"title": q.title, "qtype": q.qtype}
    q.qtype, q.title, q.scenario, q.difficulty = item["qtype"], item["title"], item.get("scenario"), item["difficulty"]
    q.explanation = item.get("explanation")
    q.fingerprint = fingerprint(item["title"], [o["text"] for o in item["options"]])
    for o in db.scalars(select(QuestionOption).where(QuestionOption.question_id == q.id)):
        db.delete(o)
    db.flush()
    for i, o in enumerate(item["options"]):
        db.add(QuestionOption(question_id=q.id, position=i, text=o["text"], is_correct=o["is_correct"]))
    if body.approve:
        q.status = "active"
    audit(db, cu.id, "question.edit_draft", "question", q.id, old, {"title": q.title, "qtype": q.qtype,
                                                                    "status": q.status})
    db.commit()
    if q.status == "active":
        on_module_changed(db, q.module_id, cu.id)
    return question_with_options(db, q)

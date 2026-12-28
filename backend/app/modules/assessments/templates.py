"""Exam templates (database-backed) and the one-step "create from template" flow used by the Exam Studio.

A template fixes the shape of an exam: question count, duration, pass mark, difficulty mix, question types, scoring,
exam behaviour, normal or proctored mode, security toggles and (optionally) default skills. The admin picks the
template, the people and the time; questions are then chosen automatically from the approved bank (blueprint rules per
skill, difficulty and question type) with all the usual allocation guarantees (zero overlap with unique papers, no
repeats, duplicate detection, a "Questions needed" refusal when the pool is short).

Template rows (`exam_templates`):
* system       - shipped with TALVO (SYSTEM below). Editable; "restore default" puts the shipped settings back. Never
                 deleted or archived.
* organization - shared by every exam manager.
* personal     - visible to and editable by its owner only ("My templates").
Every change adds an `exam_template_versions` row. Exams keep their own copy of every setting, so editing or deleting
a template never changes an exam already created from it; `settings.template` records the key and version used.

Legacy: earlier releases kept template edits in the system_settings row "exam_templates"; they are folded into the
table the first time templates are read (`ensure_system`) and the row is removed.
"""
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import (QUESTION_TYPES, Assessment, ExamTemplate,
                       ExamTemplateVersion, Question, Skill, SystemSetting, WorkModule)
from ...services.audit import audit
from ..question_allocation import service as allocation
from .behavior import STANDARD
from .levels import LEVELS, level_mix

DIFFICULTIES = ("easy", "medium", "hard")
TAB_RULES = ("end_now", "end_third", "warn_only")
LEGACY_KEY = "exam_templates"  # old system_settings row (edits to built-ins and "_custom" templates)
LEGACY_ALIASES = {"quick_check": "weekly_knowledge", "standard": "monthly_skill", "proctored_cert": "technical",
                  "practice": "onboarding"}
MAX_TEMPLATES = 200
CATEGORIES = ("knowledge", "skills", "technical", "modules", "onboarding", "compliance", "general")

NORMAL_SECURITY = {"require_camera": False, "require_microphone": False, "require_fullscreen": False,
                   "block_copy_paste": True, "block_right_click": True, "tab_switch": "warn_only",
                   "snapshots": False, "manual_review": False, "grace_seconds": 30}
PROCTORED_SECURITY = {"require_camera": True, "require_microphone": True, "require_fullscreen": True,
                      "block_copy_paste": True, "block_right_click": True, "tab_switch": "end_third",
                      "snapshots": True, "manual_review": True, "grace_seconds": 30}
BEHAVIOUR = {"negative_marking": False, "shuffle_questions": True, "shuffle_options": True, "navigation": "free",
             "multi_select": "exact", "instructions": "", "unique_papers": True, "window_hours": 48}


NORMAL_DEFAULT_KEY = "exam_templates_normal_default"  # system_settings markers: stored rows were moved once
PROCTORED_DEFAULT_KEY = "exam_templates_proctored_default"


def _sys(key, name, category, icon, description, questions, minutes, pass_pct, level, best_for, **extra) -> dict:
    # Every built-in template ships proctored with every check on. Normal is one click away and never asks for a device.
    extra.pop("mode", None)
    security = {**PROCTORED_SECURITY, **extra.pop("security", {})}
    cfg = {"kind": extra.pop("kind", "skill"), "questions": questions, "duration_minutes": minutes,
           "pass_percentage": pass_pct, "mode": "proctored", "mix": level_mix(level), "level": level, "best_for": best_for,
           "allow_repeats": False, "qtypes": extra.pop("qtypes", []),
           "max_attempts": extra.pop("max_attempts", 1), "result_policy": extra.pop("result_policy", "immediate"),
           "show_correct_answers": extra.pop("show_correct_answers", True), "skill_ids": [],
           "security": security,
           **BEHAVIOUR, **extra}
    return {"key": key, "name": name, "category": category, "icon": icon, "description": description, "config": cfg}


def _standard() -> dict:
    """The standard examination, from behavior.json (see behavior.py)."""
    t, d = STANDARD.template, STANDARD.defaults.model_dump()
    return _sys(t.key, t.name, t.category, t.icon, t.description, d.pop("questions"), d.pop("duration_minutes"),
                d.pop("pass_percentage"), d.pop("level"), t.best_for, kind="custom", **d)


STANDARD_KEY = STANDARD.template.key
SYSTEM: list[dict] = [
    _standard(),
    _sys("weekly_knowledge", "Weekly Knowledge Test", "knowledge", "zap",
         "A short weekly pulse on the basics. Quick to sit, results straight away.",
         10, 15, 60, "foundation", "A quick weekly check for everyone in a team", kind="weekly"),
    _sys("monthly_skill", "Monthly Skill Assessment", "skills", "target",
         "A balanced monthly check of the skills that matter for the role.",
         20, 30, 60, "intermediate", "Monthly progress on the skills a role needs", kind="monthly"),
    _sys("technical", "Technical Assessment", "technical", "cpu",
         "Harder questions for technical certification. Results come after the examination closes.",
         25, 40, 70, "advanced", "Certifying engineers and specialists", result_policy="after_close",
         show_correct_answers=False, negative_marking=True),
    _sys("module_completion", "Module Completion Test", "modules", "book",
         "Confirms a learning or work module has been understood before it is signed off.",
         20, 30, 70, "intermediate", "Signing off a learning or work module", kind="training", max_attempts=2),
    _sys("onboarding", "Employee Onboarding Test", "onboarding", "graduation",
         "Friendly first test for new joiners: easier questions, two attempts and the answers shown afterwards.",
         10, 20, 50, "foundation", "New joiners in their first weeks", max_attempts=2,
         security={"block_copy_paste": False, "block_right_click": False}),
    _sys("department_knowledge", "Department Knowledge Test", "knowledge", "building",
         "Processes, tools and know-how every member of a department should have.",
         15, 20, 60, "intermediate", "Everyone in one department"),
    _sys("fortnightly_department", "Fortnightly Department Assessment", "knowledge", "building",
         "A regular check of what a department works with. Start it as a recurring test to repeat it every two weeks.",
         15, 20, 60, "intermediate", "One department, every two weeks", kind="department"),
    _sys("networking", "Networking Assessment", "technical", "cpu",
         "Addressing, routing, switching and fault finding.", 20, 30, 60, "intermediate", "Network and support engineers", result_policy="after_close"),
    _sys("devops", "DevOps Assessment", "technical", "cpu",
         "Deployment, containers, automation and monitoring.", 20, 30, 60, "intermediate", "DevOps and platform engineers", result_policy="after_close"),
    _sys("application_testing", "Application Testing Assessment", "technical", "target",
         "Test design, defect reporting and release checks.", 20, 30, 60, "intermediate", "Quality and application support teams", result_policy="after_close"),
    _sys("cctv_technical", "CCTV Technical Assessment", "technical", "cpu",
         "Cameras, recorders, cabling, streaming and maintenance.", 20, 30, 60, "intermediate", "CCTV and field engineers", result_policy="after_close"),
    _sys("scenario", "Scenario-Based Assessment", "skills", "route",
         "Real-world scenarios and situations that test judgement, not recall.",
         12, 30, 60, "advanced", "Experienced staff and team leads", qtypes=["scenario", "situation"]),
    _sys("security_compliance", "Security & Compliance Test", "compliance", "shield",
         "Policy and compliance test with a high pass mark. Results come after the examination closes.",
         20, 30, 80, "intermediate", "Yearly policy and compliance sign-off", result_policy="after_close",
         show_correct_answers=False),
    _sys("custom", "Custom Assessment", "general", "sliders",
         "Start from sensible defaults and shape everything yourself.",
         20, 30, 60, "intermediate", "Anything the other templates do not cover"),
]
SYSTEM_BY_KEY = {t["key"]: t for t in SYSTEM}
# Skills these start with, when the organisation's catalogue has them under one of these names. They can be changed like any other setting.
STARTS_WITH = {"networking": ("networking", "computer networking", "tcp/ip"), "devops": ("devops", "docker", "kubernetes", "ci/cd"),
               "application_testing": ("application testing", "software testing", "testing", "qa"), "cctv_technical": ("cctv", "vms", "rtsp", "onvif")}
# The difficulty mixes shipped before templates had a level: a system row still on its old mix moves to its level's mix.
_OLD_SYSTEM_MIX = {"weekly_knowledge": (0.4, 0.4, 0.2), "technical": (0.2, 0.5, 0.3), "onboarding": (0.5, 0.4, 0.1),
                   "scenario": (0.1, 0.5, 0.4)}


# ------------------------------------------------------------------ input models

class SecurityToggles(BaseModel):
    require_camera: bool | None = None
    require_microphone: bool | None = None
    require_fullscreen: bool | None = None
    block_copy_paste: bool | None = None
    block_right_click: bool | None = None
    tab_switch: str | None = Field(None, pattern="^(end_now|end_third|warn_only)$")
    snapshots: bool | None = None
    manual_review: bool | None = None
    grace_seconds: int | None = Field(None, ge=0, le=600)  # device recovery grace period


class ConfigFields(BaseModel):
    """Every template setting; omitted fields keep their current (or copied) value."""
    questions: int | None = Field(None, ge=1, le=100)
    duration_minutes: int | None = Field(None, ge=5, le=480)
    pass_percentage: int | None = Field(None, ge=1, le=100)
    mode: str | None = Field(None, pattern="^(normal|proctored)$")
    max_attempts: int | None = Field(None, ge=1, le=10)
    result_policy: str | None = Field(None, pattern="^(immediate|after_close|manual)$")
    show_correct_answers: bool | None = None
    mix: dict[str, float] | None = None  # {"easy": .3, "medium": .5, "hard": .2}; normalised to sum 1
    qtypes: list[str] | None = Field(None, max_length=5)  # [] = any question type
    negative_marking: bool | None = None
    shuffle_questions: bool | None = None
    shuffle_options: bool | None = None
    navigation: str | None = Field(None, pattern="^(free|sequential|locked)$")
    multi_select: str | None = Field(None, pattern="^(exact|partial)$")
    instructions: str | None = Field(None, max_length=4000)
    unique_papers: bool | None = None
    window_hours: int | None = Field(None, ge=1, le=24 * 30)
    level: Literal["foundation", "intermediate", "advanced", "expert"] | None = None  # sets the mix unless mix is given
    allow_repeats: bool | None = None  # people may get questions they already had
    kind: str | None = Field(None, max_length=32)
    skill_ids: list[int] | None = Field(None, max_length=20)  # default skills, pre-selected when the template is picked
    security: SecurityToggles | None = None


class TemplateEdit(ConfigFields):
    name: str | None = Field(None, min_length=1, max_length=120)
    description: str | None = Field(None, max_length=500)
    category: str | None = Field(None, pattern="^(" + "|".join(CATEGORIES) + ")$")
    icon: str | None = Field(None, max_length=32)
    best_for: str | None = Field(None, max_length=120)
    note: str | None = Field(None, max_length=200)  # optional version note


class TemplateCreate(TemplateEdit):
    """A new template: everything not given is copied from `copy_from` (default: Custom Assessment)."""
    name: str = Field(min_length=1, max_length=120)
    copy_from: str | None = None
    scope: str = Field("organization", pattern="^(organization|personal)$")


class DuplicateIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    scope: str = Field("personal", pattern="^(organization|personal)$")


# ------------------------------------------------------------------ storage

def _now():
    return clock.now()


def _norm_mix(mix: dict) -> dict:
    m = {d: max(0.0, float(mix.get(d, 0) or 0)) for d in DIFFICULTIES}
    s = sum(m.values())
    if s <= 0:
        raise HTTPException(422, "The difficulty mix needs at least one non-zero share")
    return {d: round(v / s, 4) for d, v in m.items()}


def _version(db: Session, t: ExamTemplate, actor: int | None, note: str | None):
    db.add(ExamTemplateVersion(template_id=t.id, version=t.version, name=t.name, description=t.description,
                               config=dict(t.config), note=note, changed_by=actor, changed_at=_now()))


def _fix(cfg: dict) -> dict:
    """Normalise a config: fill missing keys, keep normal-mode exams free of devices."""
    base = SYSTEM_BY_KEY["custom"]["config"]
    out = {**base, **{k: v for k, v in cfg.items() if k != "security"}}
    sec_base = PROCTORED_SECURITY if out["mode"] == "proctored" else NORMAL_SECURITY
    out["security"] = {**sec_base, **(cfg.get("security") or {})}
    if out["mode"] == "normal":
        out["security"].update(require_camera=False, require_microphone=False, snapshots=False)
    out["mix"] = _norm_mix(out["mix"])
    out["qtypes"] = [t for t in dict.fromkeys(out.get("qtypes") or []) if t in QUESTION_TYPES]
    out["skill_ids"] = list(dict.fromkeys(out.get("skill_ids") or []))
    if out.get("level") not in LEVELS:
        out["level"] = "intermediate"
    out["allow_repeats"] = bool(out.get("allow_repeats"))
    out["best_for"] = str(out.get("best_for") or "")[:120]
    return out


def ensure_system(db: Session) -> None:
    """Create any missing system template rows and fold in the legacy system_settings edits (once). When another
    request is doing the same at this moment, its rows win and the check runs once more."""
    try:
        _ensure_system(db)
    except IntegrityError:
        db.rollback()
        _ensure_system(db)


def _ensure_system(db: Session) -> None:
    have = set(db.scalars(select(ExamTemplate.key).where(ExamTemplate.scope == "system")))
    legacy_row = db.scalar(select(SystemSetting).where(SystemSetting.key == LEGACY_KEY))
    legacy = dict(legacy_row.value or {}) if legacy_row else {}
    _upgrade_system_levels(db)
    _upgrade_system_defaults(db)
    _upgrade_normal_default(db)
    _upgrade_proctored_default(db)
    if have >= set(SYSTEM_BY_KEY) and not legacy_row:
        return
    for t in SYSTEM:
        if t["key"] in have:
            continue
        old = next((v for k, v in legacy.items() if LEGACY_ALIASES.get(k) == t["key"]), None) or {}
        cfg = {**t["config"], **{k: v for k, v in old.items() if k in t["config"] and k != "security"}}
        cfg["security"] = {**t["config"]["security"], **(old.get("security") or {})}
        cfg["unique_papers"] = old.get("unique_papers", allocation.unique_by_default(db))
        if names := STARTS_WITH.get(t["key"]):
            cfg["skill_ids"] = list(db.scalars(select(Skill.id).where(func.lower(Skill.name).in_(names), Skill.is_active.is_(True)).order_by(Skill.id)))
        row = ExamTemplate(key=t["key"], scope="system", name=old.get("name") or t["name"], category=t["category"],
                           icon=t["icon"], description=old.get("description") or t["description"],
                           config=_fix(cfg), version=1)
        db.add(row)
        db.flush()
        _version(db, row, None, "Shipped with TALVO" + (" (with earlier edits)" if old else ""))
    for _k, c in (legacy.get("_custom") or {}).items():
        row = ExamTemplate(key=_new_key(db), scope="organization", name=c.get("name", "Template")[:120],
                           category="general", icon=c.get("icon", "clipboard"), description=c.get("description", ""),
                           config=_fix(c), version=1)
        db.add(row)
        db.flush()
        _version(db, row, None, "Moved from the earlier template store")
    if legacy_row:
        db.delete(legacy_row)
    db.commit()


# Shipped values later changed; a system row still holding them exactly is moved to the new ones (customised kept).
_OLD_SYSTEM_DEFAULTS = {"module_completion": {"questions": 15, "duration_minutes": 25}}


def _upgrade_system_defaults(db: Session) -> None:
    changed = False
    for row in db.scalars(select(ExamTemplate).where(ExamTemplate.scope == "system",
                                                     ExamTemplate.key.in_(list(_OLD_SYSTEM_DEFAULTS)))):
        cfg, old = dict(row.config or {}), _OLD_SYSTEM_DEFAULTS[row.key]
        new = SYSTEM_BY_KEY[row.key]["config"]
        if all(cfg.get(k) == v for k, v in old.items()):
            cfg.update({k: new[k] for k in old})
            changed = True
        if cfg.get("kind") == "module":  # shipped once, never an accepted exam kind: quick-create always failed
            cfg["kind"] = new["kind"]
            changed = True
        row.config = cfg
    if changed:
        db.commit()


_OLD_DESCRIPTIONS = {
    "technical": "Harder, proctored questions for technical certification. Results after any flags are reviewed.",
    "security_compliance": "Proctored policy and compliance test with a high pass mark and results after review."}


def _upgrade_normal_default(db: Session) -> None:
    """Once: built-in templates stored before unique papers were the rule follow the organisation's rule."""
    if db.scalar(select(SystemSetting.id).where(SystemSetting.key == NORMAL_DEFAULT_KEY)):
        return
    for row in db.scalars(select(ExamTemplate).where(ExamTemplate.scope == "system")):
        cfg = {**(row.config or {}), "unique_papers": allocation.unique_by_default(db)}
        row.config = cfg
        if row.description == _OLD_DESCRIPTIONS.get(row.key):
            row.description = SYSTEM_BY_KEY[row.key]["description"]
    db.add(SystemSetting(key=NORMAL_DEFAULT_KEY, value={"done": True}))
    db.commit()


def _upgrade_proctored_default(db: Session) -> None:
    """Once: built-in templates still on the normal settings they were shipped with become proctored. Security somebody
    changed is kept, a later choice is never touched, and examinations already created keep their own settings."""
    if db.scalar(select(SystemSetting.id).where(SystemSetting.key == PROCTORED_DEFAULT_KEY)):
        return
    relaxed = {"block_copy_paste": False, "block_right_click": False}  # the onboarding test was shipped like this
    for row in db.scalars(select(ExamTemplate).where(ExamTemplate.scope == "system")):
        cfg, shipped = dict(row.config or {}), SYSTEM_BY_KEY.get(row.key)
        if shipped and cfg.get("mode") == "normal" and cfg.get("security") in (NORMAL_SECURITY, {**NORMAL_SECURITY, **relaxed}):
            cfg.update(mode="proctored", security=dict(shipped["config"]["security"]))
            row.config = cfg
    db.add(SystemSetting(key=PROCTORED_DEFAULT_KEY, value={"done": True}))
    db.commit()


def apply_unique_default(db: Session, unique: bool) -> None:
    """The organisation changed its rule: every built-in template follows. The caller commits."""
    for row in db.scalars(select(ExamTemplate).where(ExamTemplate.scope == "system")):
        row.config = {**(row.config or {}), "unique_papers": unique}


def _upgrade_system_levels(db: Session) -> None:
    """Rows seeded before templates had a level get their level and "best for" line; a row still on its old shipped
    mix moves to the level's mix. Customised mixes are kept. Not a new version: nothing the admin chose changes."""
    rows = list(db.scalars(select(ExamTemplate).where(ExamTemplate.scope == "system")))
    changed = False
    for row in rows:
        cfg = dict(row.config or {})
        default = SYSTEM_BY_KEY.get(row.key)
        if not default or "level" in cfg:
            continue
        cfg["level"], cfg["best_for"] = default["config"]["level"], default["config"]["best_for"]
        old = _OLD_SYSTEM_MIX.get(row.key)
        mix = cfg.get("mix") or {}
        if old and all(abs(float(mix.get(d, 0)) - v) < 1e-3 for d, v in zip(DIFFICULTIES, old)):
            cfg["mix"] = dict(default["config"]["mix"])
        row.config = cfg
        changed = True
    if changed:
        db.commit()


def _new_key(db: Session) -> str:
    n = (db.scalar(select(func.max(ExamTemplate.id))) or 0) + 1
    while db.scalar(select(ExamTemplate.id).where(ExamTemplate.key == f"t{n}")):
        n += 1
    return f"t{n}"


def _visible(cu: CurrentUser):
    return or_(ExamTemplate.scope != "personal", ExamTemplate.owner_id == cu.id)


def _get(db: Session, cu: CurrentUser, key: str, write: bool = False) -> ExamTemplate:
    ensure_system(db)
    key = LEGACY_ALIASES.get(key, key)
    t = db.scalar(select(ExamTemplate).where(ExamTemplate.key == key))
    if t is None or (t.scope == "personal" and t.owner_id != cu.id):
        raise HTTPException(404, "Template not found")
    if write and t.is_archived:
        raise HTTPException(409, "This template is archived; restore it first")
    return t


def _check_skills(db: Session, skill_ids: list[int]) -> list[int]:
    ids = list(dict.fromkeys(skill_ids))
    known = set(db.scalars(select(Skill.id).where(Skill.id.in_(ids)))) if ids else set()
    if len(known) != len(ids):
        raise HTTPException(422, "One or more default skills do not exist")
    return ids


def _apply(db: Session, cfg: dict, body: ConfigFields) -> dict:
    data = body.model_dump(exclude_none=True, include=set(ConfigFields.model_fields) | {"best_for"})
    if "level" in data and "mix" not in data:
        data["mix"] = level_mix(data["level"])
    if "qtypes" in data and any(t not in QUESTION_TYPES for t in data["qtypes"]):
        raise HTTPException(422, f"Question types must be from: {', '.join(QUESTION_TYPES)}")
    if "skill_ids" in data:
        data["skill_ids"] = _check_skills(db, data["skill_ids"])
    out = {**cfg, **{k: v for k, v in data.items() if k != "security"}}
    if "security" in data:
        out["security"] = {**cfg.get("security", {}), **data["security"]}
    if "mode" in data and data["mode"] == "proctored" and cfg.get("mode") != "proctored":
        # Switching to proctored: start from the proctored defaults unless toggles were given explicitly.
        out["security"] = {**PROCTORED_SECURITY, **(data.get("security") or {})}
    out = _fix(out)
    if out["mode"] == "proctored" and not (out["security"]["require_camera"] or out["security"]["require_microphone"]):
        raise HTTPException(422, "A proctored template needs the camera, the microphone or both")
    return out


def _name_taken(db: Session, cu: CurrentUser, name: str, except_id: int | None = None) -> bool:
    q = select(ExamTemplate.id).where(func.lower(ExamTemplate.name) == name.strip().lower(), ExamTemplate.is_archived.is_(False),
                                      _visible(cu))
    if except_id:
        q = q.where(ExamTemplate.id != except_id)
    return db.scalar(q) is not None


def _difficulty_label(mix: dict) -> str:
    score = mix.get("easy", 0) * 1 + mix.get("medium", 0) * 2 + mix.get("hard", 0) * 3
    return "Easy" if score < 1.75 else "Balanced" if score < 2.15 else "Challenging"


def _public(t: ExamTemplate, cu: CurrentUser | None = None) -> dict:
    c = _fix(t.config or {})
    default = SYSTEM_BY_KEY.get(t.key) if t.scope == "system" else None
    customised = bool(default) and (c != _fix(default["config"]) or t.name != default["name"]
                                    or t.description != default["description"])
    return {
        "id": t.id, "key": t.key, "scope": t.scope, "builtin": t.scope == "system", "standard": t.key == STANDARD_KEY,
        "name": t.name,
        "category": t.category, "icon": t.icon, "description": t.description, "version": t.version,
        "customised": customised, "is_archived": t.is_archived, "usage_count": t.usage_count,
        "last_used_at": t.last_used_at, "mine": bool(cu and t.owner_id == cu.id), "owner_id": t.owner_id,
        "updated_at": t.updated_at,
        **{k: c[k] for k in ("kind", "questions", "duration_minutes", "pass_percentage", "mode", "max_attempts",
                             "result_policy", "show_correct_answers", "qtypes", "negative_marking", "shuffle_questions",
                             "shuffle_options", "navigation", "multi_select", "instructions", "unique_papers",
                             "window_hours", "skill_ids", "security", "level", "allow_repeats", "best_for")},
        "mix": split_mix(c["mix"], c["questions"]), "mix_shares": c["mix"],
        "difficulty": _difficulty_label(c["mix"]),
    }


# ------------------------------------------------------------------ template library

def list_templates(db: Session, cu: CurrentUser, scope: str | None = None, category: str | None = None,
                   q: str | None = None, archived: bool = False) -> list[dict]:
    ensure_system(db)
    stmt = select(ExamTemplate).where(_visible(cu), ExamTemplate.is_archived.is_(archived))
    if scope == "mine":
        stmt = stmt.where(ExamTemplate.owner_id == cu.id)
    elif scope:
        stmt = stmt.where(ExamTemplate.scope == scope)
    if category:
        stmt = stmt.where(ExamTemplate.category == category)
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(ExamTemplate.name).like(like), func.lower(ExamTemplate.description).like(like)))
    order = {k: i for i, k in enumerate(SYSTEM_BY_KEY)}
    rows = list(db.scalars(stmt))
    rows.sort(key=lambda t: ({"system": 0, "organization": 1, "personal": 2}[t.scope], order.get(t.key, 99), t.name.lower()))
    return [_public(t, cu) for t in rows]


def get_template(db: Session, cu: CurrentUser, key: str) -> dict:
    return _public(_get(db, cu, key), cu)


def create_template(db: Session, cu: CurrentUser, body: TemplateCreate) -> dict:
    ensure_system(db)
    base = _get(db, cu, body.copy_from or "custom")
    if db.scalar(select(func.count()).select_from(ExamTemplate).where(ExamTemplate.scope != "system",
                                                                       ExamTemplate.is_archived.is_(False))) >= MAX_TEMPLATES:
        raise HTTPException(409, f"Up to {MAX_TEMPLATES} templates can be kept; archive or delete one first")
    if _name_taken(db, cu, body.name):
        raise HTTPException(409, "A template with this name already exists")
    cfg = _apply(db, dict(base.config), body)
    t = ExamTemplate(key=_new_key(db), scope=body.scope, owner_id=cu.id, created_by=cu.id, name=body.name.strip(),
                     category=body.category or base.category, icon=body.icon or base.icon,
                     description=body.description if body.description is not None else base.description,
                     config=cfg, version=1)
    db.add(t)
    db.flush()
    _version(db, t, cu.id, body.note or f"Created from “{base.name}”")
    audit(db, cu.id, "exam_template.create", "exam_template", t.id, None,
          {"key": t.key, "scope": t.scope, "copy_from": base.key, "name": t.name})
    db.commit()
    return _public(t, cu)


def _can_write(t: ExamTemplate, cu: CurrentUser):
    if t.scope == "personal" and t.owner_id != cu.id:
        raise HTTPException(404, "Template not found")


def update_template(db: Session, cu: CurrentUser, key: str, body: TemplateEdit) -> dict:
    t = _get(db, cu, key, write=True)
    _can_write(t, cu)
    if body.name is not None and _name_taken(db, cu, body.name, t.id):
        raise HTTPException(409, "A template with this name already exists")
    old = {"name": t.name, "version": t.version, **t.config}
    cfg = _apply(db, dict(t.config), body)
    changed = cfg != t.config or any(v is not None and v != getattr(t, f) for f, v in
                                     (("name", body.name and body.name.strip()), ("description", body.description),
                                      ("category", body.category), ("icon", body.icon)))
    if not changed:
        return _public(t, cu)
    t.config = cfg
    for f in ("description", "category", "icon"):
        if getattr(body, f) is not None:
            setattr(t, f, getattr(body, f))
    if body.name is not None:
        t.name = body.name.strip()
    t.version += 1
    t.updated_at = _now()
    _version(db, t, cu.id, body.note)
    audit(db, cu.id, "exam_template.update", "exam_template", t.id, old, {"name": t.name, "version": t.version, **cfg})
    db.commit()
    return _public(t, cu)


def restore_default(db: Session, cu: CurrentUser, key: str) -> dict:
    """System templates only: put the shipped settings back (as a new version; exams are unaffected)."""
    t = _get(db, cu, key)
    if t.scope != "system":
        raise HTTPException(409, "Only built-in templates can be restored to their defaults")
    d = SYSTEM_BY_KEY[t.key]
    if _public(t)["customised"]:
        old = {"name": t.name, "version": t.version, **t.config}
        t.name, t.description, t.config = d["name"], d["description"], _fix(d["config"])
        t.version += 1
        t.updated_at = _now()
        _version(db, t, cu.id, "Restored to the default")
        audit(db, cu.id, "exam_template.reset", "exam_template", t.id, old, {"version": t.version})
        db.commit()
    return _public(t, cu)


def duplicate_template(db: Session, cu: CurrentUser, key: str, body: DuplicateIn) -> dict:
    src = _get(db, cu, key)
    name = (body.name or f"{src.name} (copy)").strip()
    n = 2
    while _name_taken(db, cu, name):
        name = f"{(body.name or src.name).strip()} (copy {n})"
        n += 1
    return create_template(db, cu, TemplateCreate(name=name[:120], copy_from=src.key, scope=body.scope,
                                                  note=f"Duplicated from “{src.name}” v{src.version}"))


def delete_template(db: Session, cu: CurrentUser, key: str) -> dict:
    """Custom templates: deleted outright if never used, otherwise archived (kept for history, hidden from lists)."""
    t = _get(db, cu, key)
    if t.scope == "system":
        raise HTTPException(409, "Built-in templates cannot be deleted; restore them to their defaults instead")
    _can_write(t, cu)
    if t.usage_count or t.is_archived:
        if t.is_archived:
            return {"key": t.key, "result": "archived"}
        t.is_archived = True
        audit(db, cu.id, "exam_template.archive", "exam_template", t.id, None, {"key": t.key})
        db.commit()
        return {"key": t.key, "result": "archived"}
    audit(db, cu.id, "exam_template.delete", "exam_template", t.id, {"key": t.key, "name": t.name, **t.config}, None)
    db.delete(t)
    db.commit()
    return {"key": key, "result": "deleted"}


def unarchive_template(db: Session, cu: CurrentUser, key: str) -> dict:
    t = _get(db, cu, key)
    _can_write(t, cu)
    if t.is_archived:
        if _name_taken(db, cu, t.name, t.id):
            raise HTTPException(409, "Another template now uses this name; rename one of them first")
        t.is_archived = False
        audit(db, cu.id, "exam_template.restore", "exam_template", t.id, None, {"key": t.key})
        db.commit()
    return _public(t, cu)


def versions(db: Session, cu: CurrentUser, key: str) -> list[dict]:
    t = _get(db, cu, key)
    rows = db.scalars(select(ExamTemplateVersion).where(ExamTemplateVersion.template_id == t.id)
                      .order_by(ExamTemplateVersion.version.desc()))
    return [{"version": v.version, "name": v.name, "note": v.note, "changed_by": v.changed_by, "changed_at": v.changed_at,
             "questions": v.config.get("questions"), "duration_minutes": v.config.get("duration_minutes"),
             "mode": v.config.get("mode")} for v in rows]


def usage(db: Session, cu: CurrentUser, key: str, limit: int = 20) -> list[dict]:
    t = _get(db, cu, key)
    out = []
    for a in db.scalars(select(Assessment).where(Assessment.status != "deleted").order_by(Assessment.id.desc()).limit(500)):
        ref = (a.settings or {}).get("template") or {}
        if ref.get("key") == t.key:
            out.append({"assessment_id": a.id, "name": a.name, "status": a.status, "template_version": ref.get("version"),
                        "created_at": a.created_at})
            if len(out) >= limit:
                break
    return out


# ------------------------------------------------------------------ question pool

def skill_pool(db: Session, skill_ids: list[int], qtypes: list[str] | None = None) -> list[dict]:
    """Approved questions available per skill and difficulty (what the template can draw from)."""
    if not skill_ids:
        return []
    names = {s.id: s.name for s in db.scalars(select(Skill).where(Skill.id.in_(skill_ids)))}
    counts: dict[int, dict[str, int]] = {sid: {d: 0 for d in DIFFICULTIES} for sid in names}
    types: dict[int, dict[str, int]] = {sid: {} for sid in names}
    stmt = (select(Question.skill_id, Question.difficulty, Question.qtype, func.count())
            .where(Question.skill_id.in_(list(names)), Question.status == "active")
            .group_by(Question.skill_id, Question.difficulty, Question.qtype))
    for sid, diff, qt, n in db.execute(stmt):
        types[sid][qt] = types[sid].get(qt, 0) + n
        if qtypes and qt not in qtypes:
            continue
        if diff in counts[sid]:
            counts[sid][diff] += n
    return [{"skill_id": sid, "skill": names[sid], "by_difficulty": counts[sid], "by_type": types[sid],
             "total": sum(counts[sid].values())} for sid in names]


def module_skills(db: Session, module_ids: list[int]) -> list[dict]:
    rows = db.scalars(select(WorkModule).where(WorkModule.id.in_(module_ids))) if module_ids else []
    return [{"module_id": m.id, "module": m.name, "skill_id": m.skill_id} for m in rows]


def pool_questions(db: Session, skill_ids: list[int], qtypes: list[str] | None, limit: int = 60) -> list[dict]:
    """A read-only look at approved questions in the pool (never the answers)."""
    if not skill_ids:
        return []
    stmt = select(Question).where(Question.skill_id.in_(skill_ids), Question.status == "active")
    if qtypes:
        stmt = stmt.where(Question.qtype.in_(qtypes))
    names = {s.id: s.name for s in db.scalars(select(Skill).where(Skill.id.in_(skill_ids)))}
    return [{"id": q.id, "title": q.title, "qtype": q.qtype, "difficulty": q.difficulty, "marks": q.marks,
             "skill_id": q.skill_id, "skill": names.get(q.skill_id), "source": q.source}
            for q in db.scalars(stmt.order_by(Question.id.desc()).limit(limit))]


def split_mix(mix: dict, total: int) -> dict[str, int]:
    """`total` questions over the difficulty shares; what rounding leaves goes to the largest remainders (the larger band when equal), so it always adds up."""
    share = {d: float(mix.get(d, 0) or 0) for d in DIFFICULTIES}
    whole = sum(share.values()) or 1.0
    exact = {d: share[d] / whole * total for d in DIFFICULTIES}
    counts = {d: int(exact[d] + 1e-9) for d in DIFFICULTIES}
    order = sorted(DIFFICULTIES, key=lambda d: (-round(exact[d] - counts[d], 6), -share[d]))
    for d in order[:total - sum(counts.values())]:
        counts[d] += 1
    return counts


def build_blueprint(db: Session, cfg: dict, skill_ids: list[int], total: int) -> tuple[list[dict], list[str]]:
    """Split `total` questions evenly across the skills, then by the difficulty mix within each skill. A difficulty
    band without enough questions is topped up with any difficulty of the same skill (and the same question types)."""
    qtypes = cfg.get("qtypes") or []
    pool = {p["skill_id"]: p for p in skill_pool(db, skill_ids, qtypes)}
    missing = [sid for sid in skill_ids if sid not in pool]
    if missing:
        raise HTTPException(422, f"Unknown skill id(s): {', '.join(map(str, missing))}")
    per = [total // len(skill_ids) + (1 if i < total % len(skill_ids) else 0) for i in range(len(skill_ids))]
    extra = {"qtypes": qtypes} if qtypes else {}
    rules, notes = [], []
    for sid, want in zip(skill_ids, per):
        if not want:
            continue
        avail = pool[sid]["by_difficulty"]
        placed = 0
        for d in DIFFICULTIES:
            n = min(round(cfg["mix"].get(d, 0) * want), avail[d], want - placed)
            if n > 0:
                rules.append({"skill_id": sid, "difficulty": d, "count": n, **extra})
                placed += n
        rest = want - placed
        if rest > 0:
            rules.append({"skill_id": sid, "count": rest, **extra})  # any difficulty; earlier picks are excluded
            notes.append(f"{pool[sid]['skill']}: difficulty mix adjusted to the questions available")
    return rules, notes


__all__ = ["SYSTEM", "TemplateCreate", "TemplateEdit", "DuplicateIn", "list_templates", "get_template", "create_template",
           "update_template", "restore_default", "duplicate_template", "delete_template", "unarchive_template", "versions",
           "usage", "skill_pool", "module_skills", "pool_questions", "ensure_system"]

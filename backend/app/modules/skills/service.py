"""Skill framework (proficiency levels, categories, skills and their department/designation requirements), each
employee's skill profile (ratings, evidence, gaps) and the team competency matrix.

Transactions: endpoint functions commit. `set_rating` (also used by performance reviews and the demo loader) only
adds to the caller's transaction.
"""
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import ensure_can_manage_user, ensure_can_view_user, scoped_user_ids
from ...core.security import CurrentUser
from ...models import (Department, DepartmentCompetency, DesignationCompetency, EmployeeProfile, EmployeeSkillProfile,
                       ModuleSkill, ProficiencyLevel, Question, Skill, SkillCategory, SkillEvidence, SkillRatingHistory,
                       User, WorkItem, WorkModule)
from ...services.audit import audit
from ...utils import apply, get_or_404, row, rows
from ...utils.pagination import PageParams, envelope, fetch
from ..organization.listing import like, order_by
from .schemas import CategoryIn, EvidenceIn, LevelIn, RatingIn, RequirementIn, SkillIn

MIN_ASSESSMENTS_FOR_INDICATOR = 2
DEFAULT_REASSESSMENT_DAYS = 90
RECOMMENDED_PER_SKILL = 3


def pct_to_level(pct: float) -> int:
    return 1 if pct < 20 else 2 if pct < 40 else 3 if pct < 60 else 4 if pct < 80 else 5


def required_skills(db: Session, user_id: int) -> dict[int, dict]:
    """{skill_id: {required, weight, source}}. Designation overrides department; employee override wins."""
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user_id))
    out: dict[int, dict] = {}
    if prof and prof.department_id:
        for dc in db.scalars(select(DepartmentCompetency).where(DepartmentCompetency.department_id == prof.department_id)):
            out[dc.skill_id] = {"required": dc.required_level, "weight": dc.weight, "source": "department"}
    if prof and prof.designation_id:
        for dc in db.scalars(select(DesignationCompetency).where(DesignationCompetency.designation_id == prof.designation_id)):
            out[dc.skill_id] = {"required": dc.required_level, "weight": dc.weight, "source": "designation"}
    for esp in db.scalars(select(EmployeeSkillProfile).where(EmployeeSkillProfile.user_id == user_id,
                                                             EmployeeSkillProfile.required_level_override.is_not(None))):
        prev = out.get(esp.skill_id, {"weight": 1.0})
        out[esp.skill_id] = {"required": esp.required_level_override, "weight": prev["weight"], "source": "individual"}
    active = set(db.scalars(select(Skill.id).where(Skill.is_active.is_(True))))
    return {k: v for k, v in out.items() if k in active}


def skill_gaps_for(db: Session, user_ids: list[int]) -> dict[int, list[dict]]:
    """{user_id: [{skill_id, skill, required_level, gap}]} for every required skill a person is below, by skill name.
    The same answer as the rows of `skill_matrix` with a required level and a gap, for many people in a fixed number
    of statements (dashboards read it for everyone in scope)."""
    if not user_ids:
        return {}
    ids = list(user_ids)
    chunks = [ids[i:i + 900] for i in range(0, len(ids), 900)]
    place: dict[int, tuple[int | None, int | None]] = {}
    for c in chunks:
        for uid, dep, des in db.execute(select(EmployeeProfile.user_id, EmployeeProfile.department_id,
                                               EmployeeProfile.designation_id).where(EmployeeProfile.user_id.in_(c))):
            place[uid] = (dep, des)
    by_dept: dict[int, dict[int, int]] = {}
    for dc in db.scalars(select(DepartmentCompetency)):
        by_dept.setdefault(dc.department_id, {})[dc.skill_id] = dc.required_level
    by_desig: dict[int, dict[int, int]] = {}
    for dc in db.scalars(select(DesignationCompetency)):
        by_desig.setdefault(dc.designation_id, {})[dc.skill_id] = dc.required_level
    override: dict[int, dict[int, int]] = {}
    current: dict[tuple[int, int], int | None] = {}
    for c in chunks:
        for uid, sid, req, cur in db.execute(select(
                EmployeeSkillProfile.user_id, EmployeeSkillProfile.skill_id, EmployeeSkillProfile.required_level_override,
                EmployeeSkillProfile.current_level).where(EmployeeSkillProfile.user_id.in_(c))):
            current[(uid, sid)] = cur
            if req is not None:
                override.setdefault(uid, {})[sid] = req
    names = dict(db.execute(select(Skill.id, Skill.name).where(Skill.is_active.is_(True))).all())
    out: dict[int, list[dict]] = {}
    for uid in ids:
        dep, des = place.get(uid, (None, None))
        req = {**by_dept.get(dep, {}), **by_desig.get(des, {}), **override.get(uid, {})}  # later wins
        rows = []
        for sid, required in req.items():
            if sid not in names or not required:
                continue
            gap = max(required - (current.get((uid, sid)) or 0), 0)
            if gap > 0:
                rows.append({"skill_id": sid, "skill": names[sid], "required_level": required, "gap": gap})
        if rows:
            out[uid] = sorted(rows, key=lambda r: r["skill"])
    return out


def assigned_skills(db: Session, user_id: int) -> dict[int, list[str]]:
    """{skill_id: [module names]} for the skills of the active modules a person owns or is assigned."""
    from ..learning_modules.learning import modules_of  # learning imports this module
    from ..learning_modules.service import module_skill_ids
    out: dict[int, list[str]] = {}
    for m in modules_of(db, user_id):
        for sid in module_skill_ids(db, m):
            out.setdefault(sid, []).append(m.name)
    active = set(db.scalars(select(Skill.id).where(Skill.is_active.is_(True))))
    return {k: v for k, v in out.items() if k in active}


def _iso(dt: datetime | None) -> str | None:
    return clock.aware(dt).isoformat() if dt else None


def skill_matrix(db: Session, user_id: int, recommend: bool = True) -> list[dict]:
    """One row per required or rated skill. `recommend=False` skips the learning-module recommendations (the team
    matrix does not show them). Nothing here changes a level: rows only read ratings and evidence."""
    req = required_skills(db, user_id)
    assigned = assigned_skills(db, user_id)
    profiles = {p.skill_id: p for p in db.scalars(select(EmployeeSkillProfile).where(EmployeeSkillProfile.user_id == user_id))}
    skill_ids = (set(req) | set(assigned)
                 | {sid for sid, p in profiles.items() if p.current_level or p.self_rating or p.manager_rating})
    skills = {s.id: s for s in db.scalars(select(Skill).where(Skill.id.in_(skill_ids)))} if skill_ids else {}
    since = clock.now() - timedelta(days=180)
    out_rows = []
    for sid in sorted(skill_ids, key=lambda i: skills[i].name if i in skills else ""):
        if sid not in skills:
            continue
        p = profiles.get(sid)
        ev = list(db.scalars(select(SkillEvidence).where(SkillEvidence.user_id == user_id, SkillEvidence.skill_id == sid)
                             .order_by(SkillEvidence.at.desc())))
        assess = [e.score for e in ev if e.source_type == "assessment" and e.score is not None and clock.aware(e.at) >= since]
        indicator = None
        if len(assess) >= MIN_ASSESSMENTS_FOR_INDICATOR:
            indicator = pct_to_level(sum(assess) / len(assess))
        work_q = list(db.scalars(select(WorkItem.quality_rating).where(
            WorkItem.assignee_id == user_id, WorkItem.skill_id == sid, WorkItem.status == "verified",
            WorkItem.quality_rating.is_not(None))))
        hist = list(db.scalars(select(SkillRatingHistory).where(
            SkillRatingHistory.user_id == user_id, SkillRatingHistory.skill_id == sid,
            SkillRatingHistory.rating_type == "official").order_by(SkillRatingHistory.at.desc(),
                                                                   SkillRatingHistory.id.desc()).limit(2)))
        trend = None
        if hist:
            trend = "up" if (hist[0].old_level or 0) < hist[0].new_level else "down" if (hist[0].old_level or 0) > hist[0].new_level else "flat"
        required = req.get(sid, {}).get("required")
        current = p.current_level if p else None
        sk = skills[sid]
        previous = hist[0].old_level if hist else None
        improvement = (round((current - previous) * 100.0 / previous, 1)
                       if previous and current is not None else None)
        assess_dates = [clock.aware(e.at) for e in ev if e.source_type == "assessment"]
        last_assessed = max(assess_dates) if assess_dates else None
        base = last_assessed or (clock.aware(p.last_evaluated_at) if p and p.last_evaluated_at else None)
        interval = sk.reassessment_days or DEFAULT_REASSESSMENT_DAYS
        next_due = (base + timedelta(days=interval)).date() if base else None
        out_rows.append({
            "skill_id": sid, "skill": skills[sid].name, "category_id": skills[sid].category_id,
            "required_level": required, "required_source": req.get(sid, {}).get("source"),
            "weight": req.get(sid, {}).get("weight", skills[sid].default_weight),
            "current_level": current, "self_rating": p.self_rating if p else None,
            "manager_rating": p.manager_rating if p else None,
            "gap": max(required - (current or 0), 0) if required else 0,
            "assessment_indicator": indicator, "assessment_evidence_count": len(assess),
            "assessment_average": round(sum(assess) / len(assess), 1) if assess else None,
            "verified_work_count": len(work_q),
            "verified_work_quality": round(sum(work_q) / len(work_q), 2) if work_q else None,
            "evidence_count": len(ev),
            "last_evaluated_at": p.last_evaluated_at if p else None, "trend": trend,
            "target_proficiency": sk.target_proficiency, "difficulty": sk.difficulty,
            "previous_level": previous, "improvement_pct": improvement,
            "last_assessment_date": _iso(last_assessed),
            "next_reassessment_date": next_due.isoformat() if next_due else None,
            "reassessment_due": bool(next_due and next_due <= clock.now().date()),
            "reassessment_interval_days": interval,
            "recommended_modules": [],
            # Assigned through modules (owned or assigned): never sets a level. Demonstrated proficiency comes only
            # from exam evidence (assessment_average / assessment_indicator), kept apart from required and current.
            "assigned": sid in assigned, "assigned_via": assigned.get(sid, []),
            "latest_assessment_score": next((e.score for e in ev if e.source_type == "assessment"
                                             and e.score is not None), None),
        })
    if recommend:
        from ..learning_modules.learning import modules_for_skills  # learning imports this module
        for r in out_rows:
            target = max(r["required_level"] or 0, r["target_proficiency"] or 0)
            short = target - (r["current_level"] or 0)
            if short > 0:
                r["recommended_modules"] = modules_for_skills(db, user_id, [(r["skill_id"], r["skill"], short)],
                                                              RECOMMENDED_PER_SKILL)
    return out_rows


def set_rating(db: Session, actor_id: int, user_id: int, skill_id: int, rating_type: str, level: int,
               reason: str | None, evidence_ids: list[int] | None = None) -> EmployeeSkillProfile:
    """rating_type: self | manager | official. Official level changes need a reason and evidence."""
    if not 1 <= level <= 5:
        raise ValueError("Level must be between 1 and 5")
    p = db.scalar(select(EmployeeSkillProfile).where(EmployeeSkillProfile.user_id == user_id,
                                                     EmployeeSkillProfile.skill_id == skill_id))
    if not p:
        p = EmployeeSkillProfile(user_id=user_id, skill_id=skill_id)
        db.add(p)
        db.flush()
    field = {"self": "self_rating", "manager": "manager_rating", "official": "current_level"}[rating_type]
    old = getattr(p, field)
    setattr(p, field, level)
    if rating_type in ("manager", "official"):
        p.last_evaluated_at = clock.now()
    db.add(SkillRatingHistory(user_id=user_id, skill_id=skill_id, rater_id=actor_id, rating_type=rating_type,
                              old_level=old, new_level=level, reason=reason, evidence_ids=evidence_ids or [],
                              at=clock.now()))
    if rating_type != "self":
        db.add(SkillEvidence(user_id=user_id, skill_id=skill_id, source_type="manager", recorded_by=actor_id,
                             score=level * 20.0, note=f"{rating_type} rating {old}→{level}: {reason or ''}",
                             at=clock.now()))
    audit(db, actor_id, f"skill.rating.{rating_type}", "employee_skill", f"{user_id}:{skill_id}",
          old={"level": old}, new={"level": level, "reason": reason, "evidence_ids": evidence_ids or []})
    return p


def validate_official_change(db: Session, user_id: int, skill_id: int, new_level: int, old_level: int | None,
                             evidence_ids: list[int]) -> str | None:
    """Return an error message when an official increase is not backed by meaningful evidence."""
    if old_level is not None and new_level <= old_level:
        return None
    if not evidence_ids:
        return "An official level increase must reference supporting evidence"
    ev = list(db.scalars(select(SkillEvidence).where(SkillEvidence.id.in_(evidence_ids),
                                                     SkillEvidence.user_id == user_id,
                                                     SkillEvidence.skill_id == skill_id)))
    if len(ev) != len(set(evidence_ids)):
        return "Evidence must belong to this employee and skill"
    if new_level >= 4:
        kinds = {e.source_type for e in ev if e.source_type != "manager"}
        if len([e for e in ev if e.source_type != "manager"]) < 2:
            return "Advanced/Expert levels require at least two non-manager evidence items (assessments, verified work or development)"
        if not kinds:
            return "Advanced/Expert levels require assessment or work evidence"
    return None


# ---------------------------------------------------------------- framework endpoints

def list_levels(db: Session) -> list[dict]:
    return rows(db.scalars(select(ProficiencyLevel).order_by(ProficiencyLevel.level)))


def set_levels(db: Session, cu: CurrentUser, body: list[LevelIn]) -> dict:
    if sorted(x.level for x in body) != [1, 2, 3, 4, 5]:
        raise HTTPException(422, "Provide exactly the five levels 1–5")
    for x in body:
        lvl = db.scalar(select(ProficiencyLevel).where(ProficiencyLevel.level == x.level))
        old, new = apply(lvl, x.model_dump(), ["name", "description"])
        audit(db, cu.id, "skill_framework.level", "proficiency_level", x.level, old, new)
    db.commit()
    return {"ok": True}


def list_categories(db: Session) -> list[dict]:
    return rows(db.scalars(select(SkillCategory).order_by(SkillCategory.name)))


def create_category(db: Session, cu: CurrentUser, body: CategoryIn) -> dict:
    if db.scalar(select(SkillCategory.id).where(func.lower(SkillCategory.name) == body.name.lower())):
        raise HTTPException(409, "Category already exists")
    c = SkillCategory(**body.model_dump())
    db.add(c)
    db.flush()
    audit(db, cu.id, "skill_category.create", "skill_category", c.id, new=body.model_dump())
    db.commit()
    return row(c)


def update_category(db: Session, cu: CurrentUser, cat_id: int, body: CategoryIn) -> dict:
    c = get_or_404(db, SkillCategory, cat_id, "Category")
    old, new = apply(c, body.model_dump(), ["name", "description"])
    audit(db, cu.id, "skill_category.update", "skill_category", c.id, old, new)
    db.commit()
    return row(c)


def skill_out(db: Session, s: Skill) -> dict:
    out = row(s)
    out["category"] = db.get(SkillCategory, s.category_id).name if s.category_id else None
    out["departments"] = [{"department_id": c.department_id, "required_level": c.required_level, "weight": c.weight}
                          for c in db.scalars(select(DepartmentCompetency).where(DepartmentCompetency.skill_id == s.id))]
    out["designations"] = [{"designation_id": c.designation_id, "required_level": c.required_level, "weight": c.weight}
                           for c in db.scalars(select(DesignationCompetency).where(DesignationCompetency.skill_id == s.id))]
    out["question_count"] = db.scalar(select(func.count()).select_from(Question).where(
        Question.skill_id == s.id, Question.status == "active"))
    mids = set(db.scalars(select(WorkModule.id).where(WorkModule.skill_id == s.id, WorkModule.status == "active")))
    mids |= set(db.scalars(select(ModuleSkill.module_id).join(WorkModule, WorkModule.id == ModuleSkill.module_id)
                           .where(ModuleSkill.skill_id == s.id, WorkModule.status == "active")))
    out["modules"] = [{"id": m.id, "name": m.name} for m in db.scalars(
        select(WorkModule).where(WorkModule.id.in_(mids)).order_by(WorkModule.name))] if mids else []
    return out


SKILLS_CAP = 2000
SKILL_SORTS = {"name": Skill.name, "difficulty": Skill.difficulty, "target": Skill.target_proficiency,
               "created": Skill.created_at, "updated": Skill.updated_at,
               "category": select(SkillCategory.name).where(SkillCategory.id == Skill.category_id).scalar_subquery()}


def list_skills(db: Session, include_inactive: bool, department_id: int | None, search: str | None = None,
                category_id: int | None = None, difficulty: str | None = None, status: str | None = None,
                module_id: int | None = None, designation_id: int | None = None, sort: str | None = None,
                page: int | None = None, page_size: int | None = None) -> list[dict] | dict:
    """Skills library. Without `page`: the capped array pickers use. `status` = active | inactive | all (overrides
    `include_inactive`); `module_id` = skills mapped to that learning module; `sort` = name | category | difficulty |
    target | created | updated."""
    q = select(Skill)
    if status == "active" or (status is None and not include_inactive):
        q = q.where(Skill.is_active.is_(True))
    elif status == "inactive":
        q = q.where(Skill.is_active.is_(False))
    if department_id:
        q = q.where(Skill.id.in_(select(DepartmentCompetency.skill_id).where(
            DepartmentCompetency.department_id == department_id)))
    if designation_id:
        q = q.where(Skill.id.in_(select(DesignationCompetency.skill_id).where(
            DesignationCompetency.designation_id == designation_id)))
    if category_id:
        q = q.where(Skill.category_id == category_id)
    if difficulty:
        q = q.where(Skill.difficulty == difficulty)
    if module_id:
        q = q.where(or_(Skill.id.in_(select(ModuleSkill.skill_id).where(ModuleSkill.module_id == module_id)),
                        Skill.id.in_(select(WorkModule.skill_id).where(WorkModule.id == module_id))))
    if term := like(search):
        q = q.where(or_(func.lower(Skill.name).like(term, escape="\\"),
                        func.lower(func.coalesce(Skill.description, "")).like(term, escape="\\")))
    p = PageParams(page, page_size, cap=SKILLS_CAP)
    items, total = fetch(db, q.order_by(*order_by(sort, SKILL_SORTS, "name", Skill.id)), p)
    out = [skill_out(db, s) for s in items]
    return envelope(out, total, p) if p.paged else out


def _save_reqs(db: Session, s: Skill, body: SkillIn) -> None:
    if body.department_requirements is not None:
        db.query(DepartmentCompetency).filter(DepartmentCompetency.skill_id == s.id).delete()
        for r in body.department_requirements:
            get_or_404(db, Department, int(r["department_id"]), "Department")
            lvl = int(r.get("required_level") or s.default_required_level)
            if not 1 <= lvl <= 5:
                raise HTTPException(422, "Required level must be 1–5")
            db.add(DepartmentCompetency(skill_id=s.id, department_id=int(r["department_id"]), required_level=lvl,
                                        weight=float(r.get("weight") or s.default_weight)))
    if body.designation_requirements is not None:
        db.query(DesignationCompetency).filter(DesignationCompetency.skill_id == s.id).delete()
        for r in body.designation_requirements:
            lvl = int(r.get("required_level") or s.default_required_level)
            if not 1 <= lvl <= 5:
                raise HTTPException(422, "Required level must be 1–5")
            db.add(DesignationCompetency(skill_id=s.id, designation_id=int(r["designation_id"]), required_level=lvl,
                                         weight=float(r.get("weight") or s.default_weight)))


def create_skill(db: Session, cu: CurrentUser, body: SkillIn) -> dict:
    if db.scalar(select(Skill.id).where(func.lower(Skill.name) == body.name.strip().lower())):
        raise HTTPException(409, "A skill with this name already exists")
    s = Skill(**body.model_dump(exclude={"department_requirements", "designation_requirements"}))
    s.name = s.name.strip()
    db.add(s)
    db.flush()
    _save_reqs(db, s, body)
    audit(db, cu.id, "skill.create", "skill", s.id, new=body.model_dump())
    db.commit()
    return skill_out(db, s)


def update_skill(db: Session, cu: CurrentUser, skill_id: int, body: SkillIn) -> dict:
    s = get_or_404(db, Skill, skill_id, "Skill")
    if db.scalar(select(Skill.id).where(func.lower(Skill.name) == body.name.strip().lower(), Skill.id != s.id)):
        raise HTTPException(409, "A skill with this name already exists")
    data = body.model_dump()
    for k in ("target_proficiency", "difficulty", "reassessment_days"):  # older clients omit them: keep the values
        if k not in body.model_fields_set:
            data.pop(k)
    old, new = apply(s, data, ["name", "category_id", "description", "evaluation_criteria",
                               "default_weight", "default_required_level", "is_active",
                               "target_proficiency", "difficulty", "reassessment_days"])
    _save_reqs(db, s, body)
    audit(db, cu.id, "skill.update", "skill", s.id, old, new)
    db.commit()
    return skill_out(db, s)


# ---------------------------------------------------------------- employee skill profile endpoints

def employee_skills(db: Session, cu: CurrentUser, user_id: int) -> list[dict]:
    ensure_can_view_user(db, cu, user_id)
    return skill_matrix(db, user_id)


def skill_history(db: Session, cu: CurrentUser, user_id: int, skill_id: int | None = None) -> dict:
    """Time series per skill (official level changes and assessment scores, oldest first) plus the strongest and
    weakest skills. Strength = official level against the required (or target) level, then assessment average."""
    ensure_can_view_user(db, cu, user_id)
    rows = skill_matrix(db, user_id, recommend=False)
    if skill_id is not None:
        rows = [r for r in rows if r["skill_id"] == skill_id]
    series = []
    for r in rows:
        sid = r["skill_id"]
        points = [{"at": _iso(h.at), "kind": "official", "level": h.new_level, "previous_level": h.old_level,
                   "score": None}
                  for h in db.scalars(select(SkillRatingHistory).where(
                      SkillRatingHistory.user_id == user_id, SkillRatingHistory.skill_id == sid,
                      SkillRatingHistory.rating_type == "official"))]
        points += [{"at": _iso(e.at), "kind": "assessment", "level": None, "previous_level": None, "score": e.score}
                   for e in db.scalars(select(SkillEvidence).where(
                       SkillEvidence.user_id == user_id, SkillEvidence.skill_id == sid,
                       SkillEvidence.source_type == "assessment", SkillEvidence.score.is_not(None)))]
        points.sort(key=lambda x: x["at"])
        series.append({"skill_id": sid, "skill": r["skill"], "current_level": r["current_level"],
                       "required_level": r["required_level"], "target_proficiency": r["target_proficiency"],
                       "previous_level": r["previous_level"], "improvement_pct": r["improvement_pct"],
                       "points": points})

    def margin(r: dict) -> int:
        goal = r["required_level"] or r["target_proficiency"] or 0
        return (r["current_level"] or 0) - goal

    def summary(r: dict) -> dict:
        return {"skill_id": r["skill_id"], "skill": r["skill"], "current_level": r["current_level"],
                "required_level": r["required_level"], "gap": r["gap"], "margin": margin(r),
                "assessment_average": r["assessment_average"]}

    rated = [r for r in rows if r["current_level"] is not None]
    strongest = sorted(rated, key=lambda r: (-margin(r), -(r["current_level"] or 0), -(r["assessment_average"] or 0),
                                              r["skill"]))[:3]
    strong_ids = {r["skill_id"] for r in strongest}
    pool = [r for r in rows if (r["required_level"] or r["current_level"] is not None)
            and (r["skill_id"] not in strong_ids or margin(r) < 0)]
    weakest = sorted(pool, key=lambda r: (margin(r), r["current_level"] or 0, r["assessment_average"] or 0,
                                          r["skill"]))[:3]
    return {"user_id": user_id, "skills": series, "strongest": [summary(r) for r in strongest],
            "weakest": [summary(r) for r in weakest]}


def rate_skill(db: Session, cu: CurrentUser, user_id: int, skill_id: int, body: RatingIn) -> dict:
    get_or_404(db, Skill, skill_id, "Skill")
    if body.rating_type == "self":
        if user_id != cu.id:
            raise HTTPException(403, "Self-ratings can only be recorded by the employee")
    elif body.rating_type in ("manager", "official"):
        ensure_can_manage_user(db, cu, user_id, "skills.rate")
        if not (body.reason or "").strip():
            raise HTTPException(422, "A reason is required for manager and official ratings")
        if body.rating_type == "official":
            p = db.scalar(select(EmployeeSkillProfile).where(EmployeeSkillProfile.user_id == user_id,
                                                             EmployeeSkillProfile.skill_id == skill_id))
            err = validate_official_change(db, user_id, skill_id, body.level, p.current_level if p else None,
                                           body.evidence_ids)
            if err:
                raise HTTPException(422, err)
    else:
        raise HTTPException(422, "rating_type must be self, manager or official")
    set_rating(db, cu.id, user_id, skill_id, body.rating_type, body.level, body.reason, body.evidence_ids)
    db.commit()
    return {"ok": True}


def set_requirement(db: Session, cu: CurrentUser, user_id: int, skill_id: int, body: RequirementIn) -> dict:
    ensure_can_manage_user(db, cu, user_id, "skills.rate")
    get_or_404(db, Skill, skill_id, "Skill")
    p = db.scalar(select(EmployeeSkillProfile).where(EmployeeSkillProfile.user_id == user_id,
                                                     EmployeeSkillProfile.skill_id == skill_id))
    if not p:
        p = EmployeeSkillProfile(user_id=user_id, skill_id=skill_id)
        db.add(p)
    old = p.required_level_override
    p.required_level_override = body.required_level
    audit(db, cu.id, "skill.requirement", "employee_skill", f"{user_id}:{skill_id}", {"required": old},
          {"required": body.required_level})
    db.commit()
    return {"ok": True}


EVIDENCE_CAP = 500


def skill_evidence(db: Session, cu: CurrentUser, user_id: int, skill_id: int, source_type: str | None = None,
                   page: int | None = None, page_size: int | None = None) -> dict:
    """Evidence (newest first) and rating history of one skill. `source_type` filters evidence. With `page` the
    evidence list is paged (`evidence_total`, `page`, `page_size`, `total_pages`); history stays capped."""
    ensure_can_view_user(db, cu, user_id)
    q = select(SkillEvidence).where(SkillEvidence.user_id == user_id, SkillEvidence.skill_id == skill_id)
    if source_type:
        q = q.where(SkillEvidence.source_type == source_type)
    p = PageParams(page, page_size, cap=EVIDENCE_CAP)
    ev_rows, total = fetch(db, q.order_by(SkillEvidence.at.desc(), SkillEvidence.id.desc()), p)
    hist_rows = list(db.scalars(select(SkillRatingHistory).where(
        SkillRatingHistory.user_id == user_id, SkillRatingHistory.skill_id == skill_id)
        .order_by(SkillRatingHistory.at.desc(), SkillRatingHistory.id.desc()).limit(EVIDENCE_CAP)))
    ids = {e.recorded_by for e in ev_rows} | {h.rater_id for h in hist_rows}
    users = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(ids - {None} | {-1})))}
    ev = [{**row(e), "recorded_by_name": users.get(e.recorded_by)} for e in ev_rows]
    hist = [{**row(h), "rater_name": users.get(h.rater_id)} for h in hist_rows]
    out = {"evidence": ev, "history": hist}
    if p.paged:
        env = envelope(ev, total, p)
        out.update({"evidence_total": total, "page": env["page"], "page_size": env["page_size"],
                    "total_pages": env["total_pages"]})
    return out


def add_evidence(db: Session, cu: CurrentUser, user_id: int, skill_id: int, body: EvidenceIn) -> dict:
    ensure_can_manage_user(db, cu, user_id, "skills.rate")
    if body.source_type not in ("review", "development", "work", "manager"):
        raise HTTPException(422, "Invalid evidence type")
    e = SkillEvidence(user_id=user_id, skill_id=skill_id, source_type=body.source_type, score=body.score,
                      note=body.note, recorded_by=cu.id, at=clock.now())
    db.add(e)
    db.flush()
    audit(db, cu.id, "skill.evidence", "skill_evidence", e.id, new=body.model_dump())
    db.commit()
    return row(e)


def department_matrix(db: Session, cu: CurrentUser, department_id: int | None) -> dict:
    scope = scoped_user_ids(db, cu, "employees.view")
    q = select(User, EmployeeProfile).join(EmployeeProfile, EmployeeProfile.user_id == User.id).where(User.status == "active")
    if department_id:
        q = q.where(EmployeeProfile.department_id == department_id)
    if scope is not None:
        q = q.where(User.id.in_(scope))
    employees, skill_names = [], {}
    for u, p in db.execute(q.order_by(User.full_name)):
        m = skill_matrix(db, u.id, recommend=False)
        for r in m:
            skill_names[r["skill_id"]] = r["skill"]
        employees.append({"user_id": u.id, "full_name": u.full_name,
                          "cells": {r["skill_id"]: {"required": r["required_level"], "current": r["current_level"],
                                                    "gap": r["gap"], "indicator": r["assessment_indicator"]} for r in m}})
    skills_list = [{"skill_id": k, "skill": v} for k, v in sorted(skill_names.items(), key=lambda x: x[1])]
    summary = []
    for s in skills_list:
        cells = [e["cells"].get(s["skill_id"]) for e in employees]
        cells = [c for c in cells if c and c["required"]]
        summary.append({**s, "required_count": len(cells),
                        "meeting": sum(1 for c in cells if (c["current"] or 0) >= c["required"]),
                        "with_gap": sum(1 for c in cells if c["gap"] > 0),
                        "unrated": sum(1 for c in cells if not c["current"])})
    return {"skills": skills_list, "employees": employees, "summary": summary}

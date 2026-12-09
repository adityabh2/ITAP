"""Adaptive assessment planning (spec §17).

From recent evaluated results this finds weak and strong skills, topics (question categories) and modules, with the
evidence behind each figure, and recommends a blueprint adjustment for an assessment that shifts up to N questions
from strong / unrelated areas toward weak ones while keeping, for every employee:

* the same number of questions (total and per difficulty: a question moved out of an "easy" rule goes into an
  "easy" rule),
* the same total marks (a question only moves between rules whose eligible questions all carry the same marks),
* a pool that can still serve every paper (unique-paper capacity or the shared draw is re-checked).

Nothing is changed by the recommendation. An administrator reviews it and applies it explicitly, which writes the
blueprint and (for a published assessment) publishes it as a new version; instances already generated keep their
version until they are re-pointed by that publish (only future, unstarted ones are).
"""
from collections import defaultdict
from copy import deepcopy
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import scoped_user_ids
from ...core.security import CurrentUser
from ...models import (Assessment, Attempt, AttemptQuestion, EvaluationResult, Question, QuestionCategory, Skill, User,
                       WorkModule)
from ...services import scheduler
from ...services.audit import audit
from ...utils import get_or_404
from ..examinations.service import merged_settings, validate_question_pool
from ..question_allocation import service as allocation

WEAK_BELOW = 60.0
STRONG_FROM = 80.0
MIN_EVIDENCE = 3
DIMENSIONS = (("skills", "skill_id"), ("topics", "category_id"), ("modules", "module_id"))


# --------------------------------------------------------------------------- performance profile

def performance_profile(db: Session, user_ids: list[int], lookback_days: int = 90, weak_below: float = WEAK_BELOW,
                        strong_from: float = STRONG_FROM, min_evidence: int = MIN_EVIDENCE) -> dict:
    """Marks-based percentages per skill / topic / module over the employees' evaluated attempts in the window.
    An area is classified only with at least `min_evidence` answered-or-served questions behind it."""
    since = clock.now() - timedelta(days=lookback_days)
    results = db.execute(select(EvaluationResult, Attempt.user_id).join(Attempt, Attempt.id == EvaluationResult.attempt_id)
                         .where(Attempt.user_id.in_(user_ids or [-1]), EvaluationResult.evaluated_at >= since)).all()
    attempt_ids = [r.attempt_id for r, _u in results]
    meta = {}
    for i in range(0, len(attempt_ids), 500):
        for aq_id, cat, mod in db.execute(select(AttemptQuestion.id, AttemptQuestion.category_id, AttemptQuestion.module_id)
                                          .where(AttemptQuestion.attempt_id.in_(attempt_ids[i:i + 500]))):
            meta[aq_id] = (cat, mod)
    agg: dict[str, dict] = {d: defaultdict(lambda: {"earned": 0.0, "max": 0.0, "questions": 0, "correct": 0,
                                                    "attempts": set(), "employees": set()}) for d, _ in DIMENSIONS}
    for res, uid in results:
        for item in res.per_question or []:
            cat, mod = meta.get(item.get("attempt_question_id"), (None, None))
            keys = {"skill_id": item.get("skill_id"), "category_id": cat,
                    "module_id": item.get("module_id", mod) if item.get("module_id") is not None else mod}
            for dim, field in DIMENSIONS:
                key = keys[field]
                if not key:
                    continue
                a = agg[dim][int(key)]
                a["earned"] += float(item.get("earned") or 0)
                a["max"] += float(item.get("marks") or 0)
                a["questions"] += 1
                a["correct"] += 1 if item.get("outcome") == "correct" else 0
                a["attempts"].add(res.attempt_id)
                a["employees"].add(uid)
    names = {
        "skills": dict(db.execute(select(Skill.id, Skill.name)).all()),
        "topics": dict(db.execute(select(QuestionCategory.id, QuestionCategory.name)).all()),
        "modules": dict(db.execute(select(WorkModule.id, WorkModule.name)).all()),
    }
    out: dict = {"attempts": len(results), "employees": len({u for _r, u in results}), "lookback_days": lookback_days,
                 "thresholds": {"weak_below": weak_below, "strong_from": strong_from, "min_evidence": min_evidence}}
    for dim, _field in DIMENSIONS:
        items = []
        for key, a in agg[dim].items():
            pct = round(max(a["earned"], 0) / a["max"] * 100, 2) if a["max"] else None
            enough = a["questions"] >= min_evidence and pct is not None
            items.append({"id": key, "name": names[dim].get(key) or f"#{key}", "percentage": pct,
                          "earned": round(a["earned"], 2), "max": round(a["max"], 2), "questions": a["questions"],
                          "correct": a["correct"], "attempts": len(a["attempts"]), "employees": len(a["employees"]),
                          "status": ("weak" if enough and pct < weak_below else
                                     "strong" if enough and pct >= strong_from else
                                     "insufficient_evidence" if not enough else "on_track")})
        items.sort(key=lambda x: (x["percentage"] if x["percentage"] is not None else 101, x["id"]))
        out[dim] = {"all": items, "weak": [x for x in items if x["status"] == "weak"],
                    "strong": sorted((x for x in items if x["status"] == "strong"), key=lambda x: -x["percentage"])}
    return out


# --------------------------------------------------------------------------- blueprint recommendation

class _Pool:
    def __init__(self, db: Session):
        self.qs = list(db.execute(select(Question.id, Question.skill_id, Question.category_id, Question.difficulty,
                                         Question.marks).where(Question.status == allocation.ACTIVE_STATUS)))

    def matching(self, rule: dict) -> list:
        return [q for q in self.qs
                if (not rule.get("skill_id") or q.skill_id == rule["skill_id"])
                and (not rule.get("category_id") or q.category_id == rule["category_id"])
                and (not rule.get("difficulty") or q.difficulty == rule["difficulty"])]

    def marks(self, rule: dict) -> set[float]:
        return {float(q.marks) for q in self.matching(rule)}


def _own(rule: dict) -> bool:
    return rule.get("scope") == allocation.OWN_MODULES


def _count(rule: dict) -> int:
    return int(rule.get("count") or 0)


def difficulty_mix(rules: list[dict]) -> dict[str, int]:
    mix: dict[str, int] = defaultdict(int)
    for r in rules:
        if _count(r) > 0:
            mix[r.get("difficulty") or "any"] += _count(r)
    return dict(sorted(mix.items()))


def _label(db: Session, rule: dict) -> str:
    parts = []
    if _own(rule):
        parts.append("Own modules")
    if rule.get("skill_id"):
        s = db.get(Skill, rule["skill_id"])
        parts.append(f"Skill: {s.name if s else rule['skill_id']}")
    if rule.get("category_id"):
        c = db.get(QuestionCategory, rule["category_id"])
        parts.append(f"Topic: {c.name if c else rule['category_id']}")
    parts.append(f"{rule.get('difficulty') or 'any'} difficulty")
    return ", ".join(parts)


def _paper_marks(pool: _Pool, rules: list[dict]) -> float | None:
    """Total marks of every paper when each rule's eligible questions share one mark value, else None."""
    total = 0.0
    for r in rules:
        if _count(r) <= 0:
            continue
        if _own(r):
            return None
        m = pool.marks(r)
        if len(m) != 1:
            return None
        total += next(iter(m)) * _count(r)
    return round(total, 4)


def _pool_check(db: Session, settings: dict, user_ids: list[int]) -> dict:
    s = merged_settings(settings)
    if s["paper_mode"] == "unique":
        cap = allocation.capacity_for_settings(db, s, len(user_ids), sorted(user_ids))
        return {"ok": bool(cap["ok"]), "message": None if cap["ok"] else allocation.shortage_message(cap)}
    try:
        validate_question_pool(db, s)
    except HTTPException as e:
        return {"ok": False, "message": e.detail if isinstance(e.detail, str) else str(e.detail)}
    return {"ok": True, "message": None}


def recommend(db: Session, a: Assessment, profile: dict, user_ids: list[int], max_shift: int = 3) -> dict:
    s = merged_settings(a.settings)
    rules = [dict(r) for r in s.get("blueprint") or []]
    notes: list[str] = []
    base = {"current_blueprint": rules, "recommended_blueprint": deepcopy(rules), "shifts": [], "notes": notes}
    if s.get("question_ids"):
        notes.append("This assessment uses a fixed question list; adaptive planning needs a blueprint.")
        return {**base, "applicable": False, "checks": None}
    if not rules:
        notes.append("This assessment has no blueprint rules yet.")
        return {**base, "applicable": False, "checks": None}
    pool = _Pool(db)
    factor = max(1, len(user_ids)) if s["paper_mode"] == "unique" else 1
    weak = [("skill_id", x) for x in profile["skills"]["weak"]] + [("category_id", x) for x in profile["topics"]["weak"]]
    if profile["modules"]["weak"]:
        notes.append("Weak modules are listed for information: own-module rules already draw each person's questions "
                     "from their own modules, so they are not shifted.")
    if not weak:
        notes.append("No weak skills or topics with enough evidence: the blueprint is already balanced for these results.")
    weak_skill_ids = {x["id"] for x in profile["skills"]["weak"]}
    weak_cat_ids = {x["id"] for x in profile["topics"]["weak"]}
    strong_skill_ids = {x["id"] for x in profile["skills"]["strong"]}
    strong_cat_ids = {x["id"] for x in profile["topics"]["strong"]}
    new = deepcopy(rules)
    shifts = []
    turn = 0
    for _ in range(max(0, max_shift)):
        if not weak:
            break
        sources = [r for r in new if not _own(r) and _count(r) > 1
                   and r.get("skill_id") not in weak_skill_ids and r.get("category_id") not in weak_cat_ids]
        sources.sort(key=lambda r: (0 if (r.get("skill_id") in strong_skill_ids or r.get("category_id") in strong_cat_ids)
                                    else 1, -_count(r)))
        moved = False
        for src in sources:
            src_marks = pool.marks(src)
            if len(src_marks) != 1:
                continue
            for k in range(len(weak)):
                field, area = weak[(turn + k) % len(weak)]
                target = {field: area["id"], "difficulty": src.get("difficulty")}
                if pool.marks(target) != src_marks:
                    continue  # marks differ (or nothing to draw): total marks would change
                existing = next((r for r in new if not _own(r) and r.get(field) == area["id"]
                                 and r.get("difficulty") == src.get("difficulty")
                                 and not r.get("skill_id" if field == "category_id" else "category_id")), None)
                have = _count(existing) if existing else 0
                if len(pool.matching(target)) < (have + 1) * factor:
                    continue  # not enough questions in the weak area for every paper
                src["count"] = _count(src) - 1
                if existing:
                    existing["count"] = have + 1
                else:
                    new.append({**({"difficulty": src["difficulty"]} if src.get("difficulty") else {}),
                                field: area["id"], "count": 1})
                shifts.append({"from": _label(db, src), "to": _label(db, target),
                               "difficulty": src.get("difficulty") or "any",
                               "reason": f"{area['name']} at {area['percentage']}% over {area['questions']} questions"})
                turn = (turn + k + 1) % len(weak)
                moved = True
                break
            if moved:
                break
        if not moved:
            if weak and not shifts:
                notes.append("No question could be moved without changing the difficulty mix or total marks, or "
                             "without running out of questions in the weak area. Add questions for the weak areas.")
            break
    new = [r for r in new if _count(r) > 0]
    before_marks, after_marks = _paper_marks(pool, rules), _paper_marks(pool, new)
    pool_ok = _pool_check(db, {**s, "blueprint": new}, user_ids) if shifts else {"ok": True, "message": None}
    checks = {
        "total_questions": {"before": sum(_count(r) for r in rules), "after": sum(_count(r) for r in new)},
        "difficulty_mix": {"before": difficulty_mix(rules), "after": difficulty_mix(new)},
        "marks_per_paper": {"before": before_marks, "after": after_marks},
        "equal_for_all_employees": after_marks is not None or any(_own(r) for r in new),
        "pool": pool_ok,
    }
    checks["ok"] = (checks["total_questions"]["before"] == checks["total_questions"]["after"]
                    and checks["difficulty_mix"]["before"] == checks["difficulty_mix"]["after"]
                    and before_marks == after_marks and pool_ok["ok"])
    if after_marks is None and not any(_own(r) for r in new):
        notes.append("Some rules draw questions with different marks, so totals can differ between papers.")
    return {**base, "recommended_blueprint": new, "shifts": shifts, "checks": checks,
            "applicable": bool(shifts) and checks["ok"]}


# --------------------------------------------------------------------------- endpoint functions

def _scope(db: Session, cu: CurrentUser, user_ids: set[int]) -> list[int]:
    if cu.has("assessments.manage"):
        return sorted(user_ids)
    scope = scoped_user_ids(db, cu, "assessments.results")
    return sorted(user_ids if scope is None else user_ids & set(scope))


def employee_profile(db: Session, cu: CurrentUser, user_id: int, lookback_days: int, weak_below: float,
                     strong_from: float, min_evidence: int) -> dict:
    u = get_or_404(db, User, user_id, "Employee")
    if not _scope(db, cu, {u.id}):
        raise HTTPException(403, "This employee is outside your authorised scope")
    out = performance_profile(db, [u.id], lookback_days, weak_below, strong_from, min_evidence)
    return {"user_id": u.id, "employee": u.full_name, **out}


def assessment_plan(db: Session, cu: CurrentUser, aid: int, user_id: int | None, lookback_days: int, max_shift: int,
                    weak_below: float, strong_from: float, min_evidence: int) -> dict:
    a = get_or_404(db, Assessment, aid, "Assessment")
    from .service import ensure_assessment_visible
    ensure_assessment_visible(db, cu, aid)
    targets = scheduler.eligible_user_ids(db, a.targets or {})
    if user_id is not None:
        if user_id not in targets:
            raise HTTPException(422, "That employee is not targeted by this assessment")
        basis = _scope(db, cu, {user_id})
        if not basis:
            raise HTTPException(403, "This employee is outside your authorised scope")
    else:
        basis = _scope(db, cu, targets)
    profile = performance_profile(db, basis, lookback_days, weak_below, strong_from, min_evidence)
    plan = recommend(db, a, profile, sorted(targets), max_shift)
    if user_id is not None:
        plan["notes"].append("Every employee of an assessment gets the same blueprint; this plan is based on one "
                             "employee's results only.")
    return {"assessment_id": a.id, "basis": "employee" if user_id else "targets", "user_id": user_id,
            "employees_targeted": len(targets), "employees_with_results": profile["employees"],
            "targeted_user_ids": sorted(_scope(db, cu, targets)),
            "max_shift": max_shift, "profile": profile, **plan}


def apply_plan(db: Session, cu: CurrentUser, aid: int, blueprint: list[dict], based_on: list[dict] | None,
               note: str | None) -> dict:
    """Write a reviewed blueprint; for a published assessment publish it as a new version."""
    from . import service
    from .schemas import AssessmentIn
    a = get_or_404(db, Assessment, aid, "Assessment")
    if a.status == "archived" or a.is_template:
        raise HTTPException(409, "Archived assessments and templates cannot be changed")
    s = merged_settings(a.settings)
    current = [dict(r) for r in s.get("blueprint") or []]
    if based_on is not None and based_on != current:
        raise HTTPException(409, "The blueprint changed since this plan was computed; review the new plan")
    for r in blueprint:
        if not isinstance(r, dict) or _count(r) < 0:
            raise HTTPException(422, "Blueprint rules must be objects with a non-negative count")
    blueprint = [dict(r) for r in blueprint if _count(r) > 0]
    if sum(_count(r) for r in blueprint) != sum(_count(r) for r in current):
        raise HTTPException(422, "The adjusted blueprint must keep the same number of questions")
    if difficulty_mix(blueprint) != difficulty_mix(current):
        raise HTTPException(422, "The adjusted blueprint must keep the same difficulty mix")
    if sorted(map(str, (r for r in blueprint if _own(r)))) != sorted(map(str, (r for r in current if _own(r)))):
        raise HTTPException(422, "Own-module rules cannot be changed by adaptive planning")
    pool = _Pool(db)
    if _paper_marks(pool, blueprint) != _paper_marks(pool, current):
        raise HTTPException(422, "The adjusted blueprint must keep the same total marks per paper")
    body = AssessmentIn(name=a.name, description=a.description, kind=a.kind, department_id=a.department_id, mode=a.mode,
                        is_template=a.is_template, settings={**(a.settings or {}), "blueprint": blueprint},
                        targets=a.targets or {})
    service.update_assessment(db, cu, a.id, body)
    audit(db, cu.id, "assessment.adaptive_apply", "assessment", a.id, {"blueprint": current},
          {"blueprint": blueprint, "note": note})
    db.commit()
    if a.status == "published":
        return {"published": True, "assessment": service.publish(db, cu, a.id)}
    return {"published": False, "assessment": service.a_out(db, a)}

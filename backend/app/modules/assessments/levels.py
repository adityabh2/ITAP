"""Exam level: a named difficulty mix (foundation .. expert), and the level a designation's required skill levels
suggest. Everyone on one exam gets the same mix; the administrator can always override the suggestion."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import Designation, DesignationCompetency, Skill

LEVELS: dict[str, dict[str, float]] = {
    "foundation": {"easy": 0.60, "medium": 0.30, "hard": 0.10},
    "intermediate": {"easy": 0.30, "medium": 0.50, "hard": 0.20},
    "advanced": {"easy": 0.15, "medium": 0.45, "hard": 0.40},
    "expert": {"easy": 0.05, "medium": 0.35, "hard": 0.60},
}
LEVEL_LABELS = {"foundation": "Foundation", "intermediate": "Intermediate", "advanced": "Advanced", "expert": "Expert"}
_ORDER = list(LEVELS)


def level_mix(level: str) -> dict[str, float]:
    return dict(LEVELS[level])


def level_from_proficiency(avg: float) -> str:
    """Proficiency 1-5 (average required level, rounded half up): 1-2 foundation, 3 intermediate, 4 advanced,
    5 expert."""
    p = int(avg + 0.5)
    if p <= 2:
        return "foundation"
    return {3: "intermediate", 4: "advanced"}.get(p, "expert")


def designation_profile(db: Session, designation_ids: list[int], skill_ids: list[int] | None = None) -> dict:
    """The designations' required skills and the exam level they suggest. Average over the exam's skills when any
    overlap, else over all of the designation's competencies; several designations: the highest level."""
    names = {d.id: d.name for d in db.scalars(select(Designation).where(Designation.id.in_(designation_ids or [0])))}
    rows = db.execute(select(DesignationCompetency.designation_id, DesignationCompetency.skill_id,
                             DesignationCompetency.required_level, Skill.name)
                      .join(Skill, Skill.id == DesignationCompetency.skill_id)
                      .where(DesignationCompetency.designation_id.in_(list(names) or [0]))).all()
    skills: dict[int, dict] = {}
    for _, sid, lvl, sname in rows:
        cur = skills.get(sid)
        if not cur or lvl > cur["required_level"]:
            skills[sid] = {"id": sid, "name": sname, "required_level": lvl}
    best, basis = None, ""
    for did, dname in names.items():
        mine = [(sid, lvl) for d, sid, lvl, _ in rows if d == did]
        chosen = [lvl for sid, lvl in mine if skill_ids and sid in skill_ids] or [lvl for _, lvl in mine]
        if not chosen:
            continue
        avg = sum(chosen) / len(chosen)
        lvl = level_from_proficiency(avg)
        if best is None or _ORDER.index(lvl) > _ORDER.index(best):
            best, basis = lvl, f"{dname}: average required level {avg:g}"
    return {"skills": sorted(skills.values(), key=lambda s: s["name"].lower()), "suggested_level": best,
            "basis": basis}

"""A person's topic profile for personal exam papers.

Three sources, merged: the skills their department requires, the skills their designation requires (and any personal
requirement an administrator set), and the expertise topics the person or their department has (matched to a skill
by name, ignoring case). Personal topics add to the organisation's requirements; they never remove one. Only active
skills count, because only those have questions. Read for many people in a fixed number of statements."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import (Department, DepartmentCompetency, DepartmentTopic, Designation, DesignationCompetency,
                       EmployeeProfile, EmployeeSkillProfile, ExpertiseTopic, Skill, User, UserTopic)

CHUNK = 900


def _chunks(ids: list[int]):
    return (ids[i:i + CHUNK] for i in range(0, len(ids), CHUNK))


def placements(db: Session, user_ids) -> dict[int, tuple[int | None, int | None]]:
    """{user_id: (department_id, designation_id)}."""
    out: dict[int, tuple[int | None, int | None]] = {}
    for c in _chunks(list(user_ids)):
        for uid, dep, des in db.execute(select(EmployeeProfile.user_id, EmployeeProfile.department_id,
                                               EmployeeProfile.designation_id).where(EmployeeProfile.user_id.in_(c))):
            out[uid] = (dep, des)
    return out


def topic_skills(db: Session, user_ids, place: dict | None = None) -> dict[int, set[int]]:
    """{user_id: {skill ids}} for every id given (an empty set when the profile gives nothing to ask about)."""
    ids = list(dict.fromkeys(user_ids))
    if not ids:
        return {}
    place = place if place is not None else placements(db, ids)
    active = dict(db.execute(select(Skill.id, Skill.name).where(Skill.is_active.is_(True))).all())
    by_name = {name.casefold(): sid for sid, name in active.items()}
    by_dept: dict[int, set[int]] = {}
    for dep, sid, level in db.execute(select(DepartmentCompetency.department_id, DepartmentCompetency.skill_id,
                                             DepartmentCompetency.required_level)):
        if level and sid in active:
            by_dept.setdefault(dep, set()).add(sid)
    for dep, key in db.execute(select(DepartmentTopic.department_id, ExpertiseTopic.key)
                               .join(ExpertiseTopic, ExpertiseTopic.id == DepartmentTopic.topic_id)):
        if key in by_name:
            by_dept.setdefault(dep, set()).add(by_name[key])
    by_desig: dict[int, set[int]] = {}
    for des, sid, level in db.execute(select(DesignationCompetency.designation_id, DesignationCompetency.skill_id,
                                             DesignationCompetency.required_level)):
        if level and sid in active:
            by_desig.setdefault(des, set()).add(sid)
    own: dict[int, set[int]] = {}
    for c in _chunks(ids):
        for uid, sid, level in db.execute(select(
                EmployeeSkillProfile.user_id, EmployeeSkillProfile.skill_id,
                EmployeeSkillProfile.required_level_override).where(EmployeeSkillProfile.user_id.in_(c))):
            if level and sid in active:
                own.setdefault(uid, set()).add(sid)
        for uid, key in db.execute(select(UserTopic.user_id, ExpertiseTopic.key)
                                   .join(ExpertiseTopic, ExpertiseTopic.id == UserTopic.topic_id)
                                   .where(UserTopic.user_id.in_(c))):
            if key in by_name:
                own.setdefault(uid, set()).add(by_name[key])
    out = {}
    for uid in ids:
        dep, des = place.get(uid, (None, None))
        out[uid] = set(by_dept.get(dep, ())) | set(by_desig.get(des, ())) | own.get(uid, set())
    return out


def has_own_topics(db: Session, user_ids) -> set[int]:
    """People who added at least one expertise topic themselves (whether or not it matches a skill)."""
    found: set[int] = set()
    for c in _chunks(list(user_ids)):
        found |= set(db.scalars(select(UserTopic.user_id).where(UserTopic.user_id.in_(c)).distinct()))
    return found


def audience_preview(db: Session, user_ids, people_cap: int = 500) -> dict:
    """Who would sit the examination: totals, a department/designation breakdown, each person's topics and the
    people whose profile is incomplete (no designation, or nothing to ask them about)."""
    ids = sorted(user_ids)
    place = placements(db, ids)
    skills = topic_skills(db, ids, place)
    skill_names = dict(db.execute(select(Skill.id, Skill.name)).all())
    dept_names = dict(db.execute(select(Department.id, Department.name)).all())
    desig_names = dict(db.execute(select(Designation.id, Designation.name)).all())
    names: dict[int, str] = {}
    for c in _chunks(ids):
        names.update(dict(db.execute(select(User.id, User.full_name).where(User.id.in_(c))).all()))
    rows: dict[tuple, int] = {}
    people, incomplete = [], []
    for uid in sorted(ids, key=lambda u: (names.get(u) or "").casefold()):
        dep, des = place.get(uid, (None, None))
        key = (dept_names.get(dep), desig_names.get(des))
        rows[key] = rows.get(key, 0) + 1
        topics = sorted(skill_names[s] for s in skills.get(uid, ()) if s in skill_names)
        missing = ([] if dep else ["department"]) + ([] if des else ["designation"]) + ([] if topics else ["topics"])
        if missing:
            incomplete.append({"user_id": uid, "name": names.get(uid), "missing": missing})
        people.append({"user_id": uid, "name": names.get(uid), "department": key[0], "designation": key[1],
                       "topics": topics})
    return {
        "total": len(ids),
        "departments": len({d for d, _ in place.values() if d}),
        "designations": len({d for _, d in place.values() if d}),
        "complete": len(ids) - len(incomplete),
        "rows": [{"department": d, "designation": g, "candidates": n}
                 for (d, g), n in sorted(rows.items(), key=lambda kv: (kv[0][0] or "~", kv[0][1] or "~"))],
        "topics": sorted({t for p in people for t in p["topics"]}),
        "incomplete": incomplete,
        "people": people[:people_cap],
        "people_truncated": len(people) > people_cap,
    }

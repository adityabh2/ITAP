"""My Expertise: the topics people say they work with. Services commit.

A topic is a personal statement. Nothing here assigns or creates an examination, and nothing here is a verified skill:
assessed performance comes from examination results only.
"""
import re

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import ensure_can_view_user, scoped_user_ids
from ...core.security import CurrentUser
from ...models import (Department, DepartmentCompetency, DepartmentTopic, DesignationCompetency, EmployeeProfile, ExpertiseTopic,
                       Skill, User, UserTopic)
from ...services.audit import audit
from ...utils import get_or_404
from .schemas import MAX_NAME, AssignIn

LIST = 12  # how many suggestions each group shows


def clean(name: str) -> str:
    return re.sub(r"\s+", " ", name or "").strip()


def _topic_out(t: ExpertiseTopic, people: int | None = None) -> dict:
    out = {"id": t.id, "name": t.name}
    if people is not None:
        out["people"] = people
    return out


def resolve(db: Session, names: list[str], actor_id: int | None, suggested: bool = False) -> list[ExpertiseTopic]:
    """Topics for these names, creating the ones that do not exist yet. The same name in another case or spacing is
    the same topic, and its first spelling is kept."""
    out: dict[str, ExpertiseTopic] = {}
    for raw in names:
        name = clean(raw)
        if not name:
            continue
        if len(name) > MAX_NAME:
            raise HTTPException(422, f"A topic name can be at most {MAX_NAME} characters")
        key = name.casefold()
        if key in out:
            continue
        t = db.scalar(select(ExpertiseTopic).where(ExpertiseTopic.key == key))
        if t is None:
            name = db.scalar(select(Skill.name).where(func.lower(Skill.name) == key).limit(1)) or name  # the catalogue's spelling
            t = ExpertiseTopic(name=name, key=key, suggested=suggested, created_by=actor_id)
            db.add(t)
            db.flush()
        out[key] = t
    return list(out.values())


def topics_of(db: Session, user_id: int) -> dict:
    rows = db.execute(select(ExpertiseTopic, UserTopic.level, UserTopic.years, UserTopic.note).join(UserTopic, UserTopic.topic_id == ExpertiseTopic.id)
                      .where(UserTopic.user_id == user_id).order_by(ExpertiseTopic.key))
    return {"topics": [{**_topic_out(t), "level": level, "years": years, "note": note} for t, level, years, note in rows]}


def set_topics(db: Session, cu: CurrentUser, user_id: int, names: list[str],
               levels: dict[str, int | None] | None = None, details: dict | None = None, commit: bool = True) -> dict:
    """Replaces the person's list; a topic without an entry in `levels` keeps the level it had. Their own list needs no permission and no approval."""
    u = get_or_404(db, User, user_id, "Employee")
    if u.status == "deleted":
        raise HTTPException(404, "Employee not found")
    want = {t.id: t for t in resolve(db, names, cu.id)}
    have = {ut.topic_id: ut for ut in db.scalars(select(UserTopic).where(UserTopic.user_id == user_id))}
    before = set(have)
    for tid in before - set(want):
        db.delete(have[tid])
    for tid in set(want) - before:
        have[tid] = UserTopic(user_id=user_id, topic_id=tid, added_by=cu.id)
        db.add(have[tid])
    given = {clean(k).casefold(): v for k, v in (levels or {}).items()}
    for tid, t in want.items():
        if t.key in given:
            have[tid].level = given[t.key]
    for k, d in (details or {}).items():
        tid = next((i for i, t in want.items() if t.key == clean(k).casefold()), None)
        if tid is not None:
            have[tid].years, have[tid].note = d.years, clean(d.note or "") or None
    if user_id != cu.id and before != set(want):
        audit(db, cu.id, "employee.expertise_set", "user", user_id,
              new={"topics": sorted(t.name for t in want.values())})
    if commit:
        db.commit()
    return topics_of(db, user_id)


def _counts(db: Session) -> dict[int, int]:
    return dict(db.execute(select(UserTopic.topic_id, func.count()).join(User, User.id == UserTopic.user_id)
                           .where(User.status != "deleted").group_by(UserTopic.topic_id)).all())


def suggestions(db: Session, cu: CurrentUser, q: str | None, user_id: int | None,
                department_id: int | None = None, designation_id: int | None = None) -> dict:
    """What the picker shows: the skills the department and designation require (`role`), popular topics, the department's, recently added ones and search results. `exact` says
    the typed text already is a topic, so the picker offers it rather than "add as new". Skills of the catalogue that
    nobody has listed yet are offered too (with a negative id: they become topics when somebody picks them)."""
    target = user_id or cu.id
    if target != cu.id:
        ensure_can_view_user(db, cu, target)
    counts = _counts(db)
    topics = {t.id: t for t in db.scalars(select(ExpertiseTopic))}
    by_key = {t.key: i for i, t in topics.items()}
    listed: dict[int, int] = {}  # {skill id: the topic of that name, or minus the skill id}
    for sid, name in db.execute(select(Skill.id, Skill.name).where(Skill.is_active.is_(True)).order_by(Skill.name)):
        listed[sid] = by_key.get(name.casefold(), -sid)
        if listed[sid] < 0:
            topics[-sid] = ExpertiseTopic(id=-sid, name=name, key=name.casefold(), suggested=False)  # never saved
    out = lambda ids: [_topic_out(topics[i], counts.get(i, 0)) for i in ids if i in topics]  # noqa: E731
    ranked = sorted(topics, key=lambda i: (-counts.get(i, 0), not topics[i].suggested, topics[i].key))
    popular = [i for i in ranked if counts.get(i) or topics[i].suggested][:LIST]
    popular += [i for i in listed.values() if i not in popular][:LIST - len(popular)]

    dept_id, desig_id = db.execute(select(EmployeeProfile.department_id, EmployeeProfile.designation_id)
                                   .where(EmployeeProfile.user_id == target)).first() or (None, None)
    dept_id, desig_id = dept_id or department_id, desig_id or designation_id
    needed = [*db.scalars(select(DepartmentCompetency.skill_id).where(DepartmentCompetency.department_id == dept_id)),
              *db.scalars(select(DesignationCompetency.skill_id).where(DesignationCompetency.designation_id == desig_id))]
    dept: list[int] = []
    if dept_id:
        assigned = set(db.scalars(select(DepartmentTopic.topic_id).where(DepartmentTopic.department_id == dept_id)))
        used = dict(db.execute(
            select(UserTopic.topic_id, func.count()).join(EmployeeProfile, EmployeeProfile.user_id == UserTopic.user_id)
            .join(User, User.id == UserTopic.user_id)
            .where(EmployeeProfile.department_id == dept_id, User.status != "deleted").group_by(UserTopic.topic_id)).all())
        dept = sorted(assigned | set(used), key=lambda i: (i not in assigned, -used.get(i, 0), topics[i].key if i in topics else ""))
    dept = [*dict.fromkeys([*(listed[s] for s in needed if s in listed), *dept])][:LIST]

    recent: list[int] = []
    for tid in db.scalars(select(UserTopic.topic_id).order_by(UserTopic.id.desc()).limit(200)):
        if tid not in recent:
            recent.append(tid)
        if len(recent) >= LIST:
            break

    results, exact = [], False
    text = clean(q or "")
    if text:
        results = [i for i, t in topics.items() if text.casefold() in t.key]
        results.sort(key=lambda i: (not topics[i].key.startswith(text.casefold()), -counts.get(i, 0), topics[i].key))
        results = results[:30]
        exact = any(topics[i].key == text.casefold() for i in results)
    role = [*dict.fromkeys(listed[s] for s in needed if s in listed)]
    return {"role": out(role), "popular": out(popular), "department": out(dept), "recent": out(recent), "results": out(results), "exact": exact}


def assign(db: Session, cu: CurrentUser, body: AssignIn) -> dict:
    """Adds topics to chosen people and/or everyone in a department. Never removes a topic."""
    ids = set(body.user_ids)
    if body.department_id:
        get_or_404(db, Department, body.department_id, "Department")
        ids |= set(db.scalars(select(EmployeeProfile.user_id).where(EmployeeProfile.department_id == body.department_id)))
    ids = set(db.scalars(select(User.id).where(User.id.in_(ids or {-1}), User.status.notin_(("deleted", "rejected")))))
    scope = scoped_user_ids(db, cu, "employees.manage")
    if scope is not None:
        ids &= scope
    if not ids:
        raise HTTPException(400, "Choose at least one employee or a department with people in it")
    topics = resolve(db, body.topics, cu.id)
    if not topics:
        raise HTTPException(400, "Choose at least one topic")
    tids = [t.id for t in topics]
    if body.department_id:
        have = set(db.scalars(select(DepartmentTopic.topic_id).where(DepartmentTopic.department_id == body.department_id)))
        db.add_all(DepartmentTopic(department_id=body.department_id, topic_id=t) for t in tids if t not in have)
    existing = set(db.execute(select(UserTopic.user_id, UserTopic.topic_id)
                              .where(UserTopic.user_id.in_(ids), UserTopic.topic_id.in_(tids))).all())
    new = [(u, t) for u in sorted(ids) for t in tids if (u, t) not in existing]
    db.add_all(UserTopic(user_id=u, topic_id=t, added_by=cu.id) for u, t in new)
    audit(db, cu.id, "expertise.assign", "expertise", None,
          new={"topics": [t.name for t in topics], "people": len(ids), "department_id": body.department_id, "added": len(new)})
    db.commit()
    return {"people": len(ids), "added": len(new)}


def catalog(db: Session) -> list[dict]:
    counts = _counts(db)
    return [{"id": t.id, "name": t.name, "people": counts.get(t.id, 0), "suggested": t.suggested}
            for t in db.scalars(select(ExpertiseTopic).order_by(ExpertiseTopic.key))]


def add_suggestion(db: Session, cu: CurrentUser, name: str) -> dict:
    found = resolve(db, [name], cu.id, suggested=True)
    if not found:
        raise HTTPException(422, "Type a topic name")
    t = found[0]
    t.suggested = True
    db.commit()
    return {"id": t.id, "name": t.name, "people": _counts(db).get(t.id, 0), "suggested": True}


def set_suggested(db: Session, cu: CurrentUser, topic_id: int, suggested: bool) -> dict:
    t = get_or_404(db, ExpertiseTopic, topic_id, "Topic")
    t.suggested = suggested
    db.commit()
    return {"id": t.id, "name": t.name, "people": _counts(db).get(t.id, 0), "suggested": t.suggested}


def remove_topic(db: Session, cu: CurrentUser, topic_id: int) -> dict:
    """Removes a topic from the organisation and from everyone who had it (an inappropriate or duplicate entry)."""
    t = get_or_404(db, ExpertiseTopic, topic_id, "Topic")
    people = _counts(db).get(t.id, 0)
    db.execute(delete(UserTopic).where(UserTopic.topic_id == t.id))
    db.execute(delete(DepartmentTopic).where(DepartmentTopic.topic_id == t.id))
    audit(db, cu.id, "expertise.topic_remove", "expertise", t.id, old={"name": t.name, "people": people})
    db.delete(t)
    db.commit()
    return {"ok": True}


def people_with(db: Session, cu: CurrentUser, names: list[str]) -> list[dict]:
    """People who list any of these topics, most matches first. For an administrator choosing whom an examination
    suits; it assigns nothing."""
    keys = {clean(n).casefold() for n in names if clean(n)}
    if not keys:
        return []
    stmt = (select(User.id, User.full_name, ExpertiseTopic.name, EmployeeProfile.department_id)
            .join(UserTopic, UserTopic.user_id == User.id).join(ExpertiseTopic, ExpertiseTopic.id == UserTopic.topic_id)
            .outerjoin(EmployeeProfile, EmployeeProfile.user_id == User.id)
            .where(ExpertiseTopic.key.in_(keys), User.status.notin_(("deleted", "inactive", "rejected"))))
    scope = scoped_user_ids(db, cu, "employees.view")
    if scope is not None:
        stmt = stmt.where(User.id.in_(scope or {-1}))
    depts = dict(db.execute(select(Department.id, Department.name)).all())
    people: dict[int, dict] = {}
    for uid, full_name, topic, dept in db.execute(stmt):
        p = people.setdefault(uid, {"id": uid, "full_name": full_name, "department": depts.get(dept), "matched": []})
        p["matched"].append(topic)
    for p in people.values():
        p["matched"].sort(key=str.casefold)
    return sorted(people.values(), key=lambda p: (-len(p["matched"]), p["full_name"].casefold()))


# ------------------------------------------------------------------------------------- skills the catalogue does not have

def not_in_catalogue(db: Session) -> list[dict]:
    """Skills employees declared that the catalogue does not know and nobody has decided about, most used first."""
    from ..onboarding.resumes import catalogue, suggest
    names, people = catalogue(db), _counts(db)
    known = {n for n, in db.execute(select(func.lower(Skill.name)))}  # switched-off skills too: they were decided about
    rows = [t for t in db.scalars(select(ExpertiseTopic).where(ExpertiseTopic.reviewed_at.is_(None))) if t.key not in known and people.get(t.id)]
    rows.sort(key=lambda t: (-people[t.id], t.key))
    return [{**_topic_out(t, people[t.id]), "similar": suggest(t.name, names)} for t in rows[:200]]


def to_catalogue(db: Session, cu: CurrentUser, topic_id: int, skill_id: int | None) -> dict:
    """Add the topic as a catalogue skill, or say which existing skill it is: everyone who chose it then has that one."""
    from ..onboarding.resumes import _new_skill
    t = get_or_404(db, ExpertiseTopic, topic_id, "Skill")
    if skill_id is None:
        _new_skill(db, cu, t.name)
        t.reviewed_at = clock.now()
    else:
        s = db.get(Skill, skill_id)
        if s is None or not s.is_active:
            raise HTTPException(422, "Choose an active skill from the catalogue")
        real = resolve(db, [s.name], cu.id)[0]
        if real.id != t.id:
            has = set(db.scalars(select(UserTopic.user_id).where(UserTopic.topic_id == real.id)))
            for ut in db.scalars(select(UserTopic).where(UserTopic.topic_id == t.id)):
                if ut.user_id in has:
                    db.delete(ut)
                else:
                    ut.topic_id = real.id
        t.reviewed_at = clock.now()
    audit(db, cu.id, "expertise.to_catalogue", "expertise_topic", t.id, new={"topic": t.name, "skill_id": skill_id})
    db.commit()
    return {"ok": True}


def keep_out(db: Session, cu: CurrentUser, topic_id: int) -> dict:
    """Not a skill for the catalogue. The people who wrote it keep it on their own list."""
    t = get_or_404(db, ExpertiseTopic, topic_id, "Skill")
    t.reviewed_at = clock.now()
    audit(db, cu.id, "expertise.keep_out", "expertise_topic", t.id, new={"topic": t.name})
    db.commit()
    return {"ok": True}

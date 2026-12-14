"""Work modules: areas of an employee's job that questions are generated from, and per-person assessments whose
papers come only from each person's own modules (zero overlap between papers, via unique paper allocation).

Only administrators (modules.manage) create, edit and assign modules. Employees see their own modules with question
*counts* only; they never see the questions or answers of any module, including their own. A module created by a
manager for themselves stays pending until someone above them approves it, and nobody examined on a module (owner or
assignee) may read or generate its questions.

Transactions: endpoint functions commit (module_assessment commits in the same steps as assessment publishing).
"""
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import can_manage_user, ensure_can_manage_user, scoped_user_ids
from ...core.security import CurrentUser, current_user_for
from ...models import (Assessment, AssessmentInstance, AssessmentSchedule, Department, EmployeeProfile, LearningMaterial,
                       ModuleAssignment, ModuleSkill, Permission, Question, QuestionOption, Role, RolePermission, Skill,
                       User, UserRole, WorkModule)
from ...services import scheduler
from ...services.audit import audit
from ...utils import get_or_404, row
from ...utils.pagination import PageParams, envelope, fetch
from ..assessments import service as assessments
from ..assessments.schemas import AssessmentIn
from ..notifications.service import notify
from ..question_allocation import service as allocation
from .schemas import ApproveQuestionsIn, ModuleAssessmentIn, ModuleIn, ModuleUpdate

PERM = "modules.manage"
MODULE_LIST_CAP = 1000  # unpaged /modules never returns more than this


# ---------------------------------------------------------------- helpers

def can_manage(db: Session, cu: CurrentUser, owner_id: int) -> bool:
    """Holders of `modules.manage` manage the modules of people in their scope. A module's owner sits its exams,
    so owning one never grants control of it: only organisation-wide administrators manage their own modules."""
    return cu.has(PERM) and can_manage_user(db, cu, owner_id, PERM)


def counts(db: Session, mids: list[int]) -> dict[int, dict]:
    out = {m: {"draft": 0, "active": 0, "total": 0} for m in mids}
    if mids:
        for mid, status, n in db.execute(select(Question.module_id, Question.status, func.count())
                                         .where(Question.module_id.in_(mids))
                                         .group_by(Question.module_id, Question.status)):
            c = out[mid]
            if status in ("draft", "active"):
                c[status] += n
            c["total"] += n
    return out


def module_skill_ids(db: Session, m: WorkModule) -> list[int]:
    """Primary skill first, then the extra mapped skills."""
    extra = [s for s in db.scalars(select(ModuleSkill.skill_id).where(ModuleSkill.module_id == m.id)
                                   .order_by(ModuleSkill.id)) if s != m.skill_id]
    return ([m.skill_id] if m.skill_id else []) + extra


def topic_tree(m: WorkModule) -> list[dict]:
    subs = m.subtopics or {}
    return [{"name": t, "subtopics": list(subs.get(t) or [])} for t in (m.topics or [])]


def module_out(db: Session, m: WorkModule, cnt: dict | None = None) -> dict:
    owner = db.get(User, m.user_id)
    dept = db.get(Department, m.department_id) if m.department_id else None
    skill = db.get(Skill, m.skill_id) if m.skill_id else None
    skills = [{"id": s.id, "name": s.name} for s in (db.get(Skill, i) for i in module_skill_ids(db, m)) if s]
    return {"id": m.id, "user_id": m.user_id, "owner_name": owner.full_name if owner else None,
            "department": dept.name if dept else None, "name": m.name, "description": m.description,
            "objectives": m.objectives, "skill_id": m.skill_id, "skill": skill.name if skill else None,
            "skills": skills, "topics": list(m.topics or []), "topic_tree": topic_tree(m),
            "topic_skills": m.topic_skills or {}, "objectives_list": list(m.objectives_list or []),
            "status": m.status, "auto_generate": m.auto_generate, "generation_requested": m.generation_requested,
            "question_counts": (cnt or counts(db, [m.id]))[m.id],
            "material_count": db.scalar(select(func.count()).select_from(LearningMaterial)
                                        .where(LearningMaterial.module_id == m.id)) or 0,
            "assignment_count": db.scalar(select(func.count()).select_from(ModuleAssignment)
                                          .where(ModuleAssignment.module_id == m.id,
                                                 ModuleAssignment.removed_at.is_(None))) or 0,
            **file_counts(db, m.id), "people_count": people_count(db, m),
            "created_at": clock.aware(m.created_at).isoformat() if m.created_at else None,
            "approved_at": clock.aware(m.approved_at).isoformat() if m.approved_at else None}


def people_count(db: Session, m: WorkModule) -> int:
    """Active people the module is assigned to now — one COUNT in the database, not a list per department."""
    from .learning import learner_query
    sub = learner_query(db, m).with_only_columns(User.id).distinct().subquery()
    return db.scalar(select(func.count()).select_from(sub)) or 0


def file_counts(db: Session, mid: int) -> dict:
    rows = list(db.execute(select(LearningMaterial.status).where(LearningMaterial.module_id == mid,
                                                                 LearningMaterial.kind == "file")).scalars())
    return {"files_ready": sum(1 for s in rows if s == "ready"), "files_total": len(rows)}


def learners(db: Session, m: WorkModule) -> dict:
    from .learning import learners as _learners
    return _learners(db, m)


def module_assessments(db: Session, cu: CurrentUser, mid: int) -> list[dict]:
    """Exams linked to this module (their settings list it in `module_ids`), newest first."""
    m = module_for_manager(db, cu, mid)
    out = []
    for a in db.scalars(select(Assessment).where(Assessment.is_template.is_(False)).order_by(Assessment.id.desc())):
        if m.id in [int(i) for i in (a.settings or {}).get("module_ids") or [] if str(i).isdigit()]:
            out.append({"id": a.id, "name": a.name, "status": a.status, "mode": a.mode,
                        "created_at": clock.aware(a.created_at).isoformat() if a.created_at else None})
    return out[:50]


def module_for_manager(db: Session, cu: CurrentUser, mid: int) -> WorkModule:
    m = get_or_404(db, WorkModule, mid, "Module")
    ensure_can_manage_user(db, cu, m.user_id, PERM)
    return m


def _check_topic_skills(db: Session, topics: list[str], v: dict[str, list[int]]) -> dict[str, list[int]] | None:
    """Skills per topic: every key must be one of the module's topics and every id a real skill."""
    out: dict[str, list[int]] = {}
    for topic, ids in v.items():
        if topic not in topics:
            raise HTTPException(422, f"'{topic}' is not one of this module's topics")
        ids = list(dict.fromkeys(int(i) for i in ids or []))
        for i in ids:
            if not db.get(Skill, i):
                raise HTTPException(422, "Unknown skill")
        if ids:
            out[topic] = ids
    return out or None


def _check_skill(db: Session, skill_id: int | None) -> None:
    if skill_id is not None and not db.get(Skill, skill_id):
        raise HTTPException(422, "Unknown skill")


def _set_skills(db: Session, m: WorkModule, skill_ids: list[int] | None) -> None:
    """Replace the extra skill mapping (the primary skill_id is stored on the module)."""
    if skill_ids is None:
        return
    ids = list(dict.fromkeys(skill_ids))
    if len(ids) > 20:
        raise HTTPException(422, "Map at most 20 skills to a module")
    for sid in ids:
        _check_skill(db, sid)
    db.query(ModuleSkill).filter(ModuleSkill.module_id == m.id).delete()
    for sid in ids:
        if sid != m.skill_id:
            db.add(ModuleSkill(module_id=m.id, skill_id=sid))
    if m.skill_id is None and ids:
        m.skill_id = ids[0]


def _resolve_skill_names(db: Session, cu: CurrentUser, names: list[str] | None) -> list[int]:
    """Skills picked by name: existing ones are matched case-insensitively; a new name creates the skill, which needs
    skill or module management permission (an employee's personal module can only use existing skills)."""
    ids: list[int] = []
    for raw in names or []:
        name = (raw or "").strip()[:150]
        if not name:
            continue
        sk = db.scalar(select(Skill).where(func.lower(Skill.name) == name.lower()))
        if sk is None:
            if not (cu.has("skills.manage") or cu.has(PERM)):
                raise HTTPException(422, f"Unknown skill '{name}': ask an admin to add it")
            sk = Skill(name=name)
            db.add(sk)
            db.flush()
            audit(db, cu.id, "skill.create", "skill", sk.id, new={"name": name, "source": "module"})
        ids.append(sk.id)
    return ids


def after_change(db: Session, mid: int, actor_id: int | None) -> None:
    """Keep the fortnightly module exam in step (enrolment, question supply). Never fails the module action."""
    from ..module_exams.service import on_module_changed  # local: module_exams imports this module
    on_module_changed(db, mid, actor_id)


def _check_subtopics(topics: list[str], subtopics: dict | None) -> dict | None:
    if subtopics is None:
        return None
    unknown = [t for t in subtopics if t not in topics]
    if unknown:
        raise HTTPException(422, f"Subtopics given for unknown topic(s): {', '.join(unknown)}")
    return subtopics


def notify_reviewers(db: Session, m: WorkModule, title: str, body: str, key: str) -> int:
    """Notify active users holding modules.manage whose scope covers the module owner (never the owner)."""
    q = (select(UserRole.user_id).join(Role, Role.id == UserRole.role_id).join(User, User.id == UserRole.user_id)
         .outerjoin(RolePermission, RolePermission.role_id == Role.id)
         .outerjoin(Permission, Permission.id == RolePermission.permission_id)
         .where(User.status == "active", or_(Role.code == "super_admin", Permission.code == PERM)))
    n = 0
    for uid in sorted(set(db.scalars(q))):
        if uid == m.user_id:
            continue
        cu = current_user_for(db, db.get(User, uid))
        if can_manage_user(db, cu, m.user_id, PERM):
            notify(db, uid, "module", title, body, link=f"/admin/assess/modules/{m.id}", dedupe_key=f"{key}:{uid}")
            n += 1
    return n


def ensure_question_reader(db: Session, cu: CurrentUser, m: WorkModule) -> None:
    """Question bank managers (who see the whole bank anyway), or module managers whose scope covers the owner -
    and who are not themselves examined on the module (its owner, or anyone it is assigned to: D-076)."""
    if cu.has("questions.manage"):
        return
    if not cu.has(PERM) or not can_manage_user(db, cu, m.user_id, PERM):
        raise HTTPException(403, "You do not have permission to view this module's questions")
    if examined_on(db, cu.id, m):
        raise HTTPException(403, "You are examined on this module, so its questions are handled by another administrator")


def examined_on(db: Session, user_id: int, m: WorkModule) -> bool:
    """Is this person in the module's exam audience: its owner, or assigned to it personally or through their
    department or designation?"""
    from .learning import assigned_module_ids  # learning imports this module
    return m.user_id == user_id or m.id in assigned_module_ids(db, user_id)


# ---------------------------------------------------------------- modules

MODULE_SORTS = {"name": WorkModule.name, "status": WorkModule.status, "created": WorkModule.created_at,
                "approved": WorkModule.approved_at,
                "owner": select(User.full_name).where(User.id == WorkModule.user_id).scalar_subquery(),
                "skill": select(Skill.name).where(Skill.id == WorkModule.skill_id).scalar_subquery()}


def list_modules(db: Session, cu: CurrentUser, user_id: int | None, status: str | None, mine: bool,
                 page: int | None, page_size: int | None, search: str | None = None, skill_id: int | None = None,
                 department_id: int | None = None, assigned_to: str | None = None, start: str | None = None,
                 end: str | None = None, sort: str | None = None) -> list[dict] | dict:
    """Scope first (own modules, or owners in the caller's modules.manage scope), then filters. `skill_id` matches
    the primary or any mapped skill; `assigned_to` = department:<id> | designation:<id> | user:<id>; `start`/`end`
    filter the creation date. `sort` = name | status | created | approved | owner | skill (default owner, name)."""
    from ..organization.listing import like, order_by, parse_day
    q = select(WorkModule)
    if mine or not cu.has(PERM):
        q = q.where(WorkModule.user_id == cu.id)
    else:
        scope = scoped_user_ids(db, cu, PERM)
        if scope is not None:
            q = q.where(WorkModule.user_id.in_(scope | {cu.id}))
    if user_id is not None:
        q = q.where(WorkModule.user_id == user_id)
    if status:
        q = q.where(WorkModule.status.in_(status.split(",")))
    if skill_id:
        q = q.where(or_(WorkModule.skill_id == skill_id, WorkModule.id.in_(
            select(ModuleSkill.module_id).where(ModuleSkill.skill_id == skill_id))))
    if department_id:
        q = q.where(WorkModule.department_id == department_id)
    if assigned_to and ":" in assigned_to:
        kind, _, tid = assigned_to.partition(":")
        if kind not in ("department", "designation", "user") or not tid.isdigit():
            raise HTTPException(422, "assigned_to must be department:<id>, designation:<id> or user:<id>")
        q = q.where(WorkModule.id.in_(select(ModuleAssignment.module_id).where(
            ModuleAssignment.target_type == kind, ModuleAssignment.target_id == int(tid),
            ModuleAssignment.removed_at.is_(None))))
    if term := like(search):
        q = q.where(or_(func.lower(WorkModule.name).like(term, escape="\\"),
                        func.lower(func.coalesce(WorkModule.description, "")).like(term, escape="\\")))
    if s := parse_day(start):
        q = q.where(WorkModule.created_at >= s)
    if e := parse_day(end, end=True):
        q = q.where(WorkModule.created_at < e)
    order = (order_by(sort, MODULE_SORTS, "name", WorkModule.id) if sort
             else [WorkModule.user_id, WorkModule.name, WorkModule.id])
    p = PageParams(page, page_size, cap=MODULE_LIST_CAP)
    items, total = fetch(db, q.order_by(*order), p)
    cnt = counts(db, [m.id for m in items])
    out = [module_out(db, m, cnt) for m in items]
    return envelope(out, total, p) if p.paged else out


def create_module(db: Session, cu: CurrentUser, body: ModuleIn) -> dict:
    # An employee may propose a module for themselves: it stays "pending" until an administrator approves it.
    # Creating a module for someone else, and everything after creation, needs the module-management permission.
    owner_id = body.user_id or cu.id
    if not cu.has(PERM) and owner_id != cu.id:
        raise HTTPException(403, "You can add a module for yourself; only administrators add modules for other people")
    if not db.get(User, owner_id):
        raise HTTPException(404, "Employee not found")
    if owner_id != cu.id:
        ensure_can_manage_user(db, cu, owner_id, PERM)
    _check_skill(db, body.skill_id)
    named = _resolve_skill_names(db, cu, body.skill_names)
    # Active at once for someone in the creator's scope. A manager's own module waits for someone above them.
    managed = can_manage(db, cu, owner_id)
    profile = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == owner_id))
    now = clock.now()
    m = WorkModule(user_id=owner_id, department_id=profile.department_id if profile else None, name=body.name,
                   description=body.description, objectives=body.objectives, skill_id=body.skill_id,
                   topics=body.topics, subtopics=_check_subtopics(body.topics, body.subtopics),
                   status="active" if managed else "pending", auto_generate=body.auto_generate,
                   generation_requested=body.auto_generate if managed else 0, created_by=cu.id,
                   approved_by=cu.id if managed else None, approved_at=now if managed else None)
    db.add(m)
    db.flush()
    _set_skills(db, m, (list(body.skill_ids or []) + named) if (body.skill_ids is not None or named) else None)
    audit(db, cu.id, "module.create", "work_module", m.id, new={**body.model_dump(), "user_id": owner_id,
                                                                "status": m.status})
    if not managed:
        notify_reviewers(db, m, f"Work module awaiting approval: {m.name}",
                         f"{db.get(User, owner_id).full_name} proposed a work module.", f"module-pending:{m.id}")
    db.commit()
    after_change(db, m.id, cu.id)
    return module_out(db, m)


def module_assessment(db: Session, cu: CurrentUser, body: ModuleAssessmentIn) -> dict:
    """One-off assessment where every targeted person gets `per_person` questions from their own active modules and
    no question appears in two papers."""
    if body.difficulty not in (None, "easy", "medium", "hard"):
        raise HTTPException(422, "Difficulty must be easy, medium or hard")
    if not body.user_ids and not body.department_id:
        raise HTTPException(422, "Choose employees and/or a department")
    if body.department_id and not db.get(Department, body.department_id):
        raise HTTPException(422, "Unknown department")
    opens = clock.aware(body.opens_at)  # an ISO time without an offset is taken as UTC
    if opens + timedelta(minutes=body.window_minutes) <= clock.now():
        raise HTTPException(422, "The assessment window must end in the future")
    targets = {"user_ids": sorted(set(body.user_ids or [])),
               "department_ids": [body.department_id] if body.department_id else []}
    users = scheduler.eligible_user_ids(db, targets)
    if not users:
        raise HTTPException(422, "No active employees match the selection")
    rule = {"scope": "own_modules", "count": body.per_person}
    if body.difficulty:
        rule["difficulty"] = body.difficulty
    spec = AssessmentIn(name=body.name, kind="one_time", department_id=body.department_id, mode=body.mode,
                        settings={"duration_minutes": body.duration_minutes, "paper_mode": "unique",
                                  "blueprint": [rule]},
                        targets=targets)
    s = assessments.validate_assessment(spec)
    cap = allocation.capacity_for_settings(db, s, len(users), sorted(users))
    if not cap["ok"]:
        raise HTTPException(409, {"message": allocation.shortage_message(cap), "capacity": cap})

    a = assessments.create_assessment(db, cu, spec, audit_extra={"source": "modules"})
    assessments.publish(db, cu, a["id"])
    sched = AssessmentSchedule(assessment_id=a["id"], frequency="once", timezone="UTC", created_by=cu.id,
                               rule={"once_at": opens.isoformat(), "window_minutes": body.window_minutes})
    db.add(sched)
    db.flush()
    audit(db, cu.id, "schedule.create", "assessment_schedule", sched.id, new={"rule": sched.rule})
    db.commit()
    scheduler.generate_for_schedule(db, sched)  # creates the instance, assigns people and allocates papers
    inst = db.scalar(select(AssessmentInstance).where(AssessmentInstance.schedule_id == sched.id))
    if inst is None:
        raise HTTPException(409, "The session could not be created")
    report = allocation.allocate(db, inst, cu.id)  # idempotent; surfaces a shortage as 409 if the pool changed
    db.commit()
    return {"assessment_id": a["id"], "instance_id": inst.id, "report": report}


def update_module(db: Session, cu: CurrentUser, mid: int, body: ModuleUpdate) -> dict:
    m = get_or_404(db, WorkModule, mid, "Module")
    if not can_manage(db, cu, m.user_id):
        raise HTTPException(403, "This module is managed by an administrator above you")
    if m.status == "archived":
        raise HTTPException(409, "Archived modules cannot be edited")
    data = body.model_dump(exclude_unset=True)
    named = _resolve_skill_names(db, cu, data.pop("skill_names", None))
    if named:
        data["skill_ids"] = list(data.get("skill_ids") or module_skill_ids(db, m)) + named
    if "name" in data and data["name"] is not None:
        data["name"] = data["name"].strip()
        if not data["name"]:
            raise HTTPException(422, "Name is required")
    for k in ("name", "topics", "auto_generate"):
        if k in data and data[k] is None:
            data.pop(k)
    _check_skill(db, data.get("skill_id"))
    skill_ids = data.pop("skill_ids", None)
    topics = data.get("topics", m.topics or [])
    if "subtopics" in data:
        data["subtopics"] = _check_subtopics(topics, data["subtopics"])
    elif "topics" in data and m.subtopics:  # drop subtopics of removed topics
        data["subtopics"] = {t: v for t, v in m.subtopics.items() if t in topics} or None
    if data.get("topic_skills") is not None:
        data["topic_skills"] = _check_topic_skills(db, topics, data["topic_skills"])
    elif "topics" in data and m.topic_skills:  # drop skills of removed topics
        data["topic_skills"] = {t: v for t, v in m.topic_skills.items() if t in topics} or None
    topics_changed = "topics" in data and list(data["topics"]) != list(m.topics or [])
    old = {k: getattr(m, k) for k in data}
    for k, v in data.items():
        setattr(m, k, v)
    _set_skills(db, m, skill_ids)
    if skill_ids is not None:
        data["skill_ids"] = skill_ids
    audit(db, cu.id, "module.update", "work_module", m.id, old, data)
    db.commit()
    if topics_changed:
        from .processing import resplit_module
        resplit_module(db, m)
    after_change(db, m.id, cu.id)
    return module_out(db, m)


def approve_module(db: Session, cu: CurrentUser, mid: int) -> dict:
    m = module_for_manager(db, cu, mid)
    if m.status == "active":
        raise HTTPException(409, "Module is already active")
    old = m.status
    m.status, m.approved_by, m.approved_at = "active", cu.id, clock.now()
    if m.auto_generate > 0:
        m.generation_requested = m.auto_generate  # the worker generates them
    audit(db, cu.id, "module.approve", "work_module", m.id, {"status": old},
          {"status": "active", "generation_requested": m.generation_requested})
    notify(db, m.user_id, "module", f"Work module approved: {m.name}", link="/my/learning",
           dedupe_key=f"module-approved:{m.id}:{int(m.approved_at.timestamp())}")
    db.commit()
    after_change(db, m.id, cu.id)
    return module_out(db, m)


def archive_module(db: Session, cu: CurrentUser, mid: int) -> dict:
    """Deleting a module (it is archived, so past results keep their module). Super Administrators only."""
    if "super_admin" not in cu.roles:
        raise HTTPException(403, "Only a Super Administrator can delete a module")
    m = module_for_manager(db, cu, mid)
    if m.status == "archived":
        raise HTTPException(409, "Module is already archived")
    old = m.status
    m.status, m.generation_requested = "archived", 0
    audit(db, cu.id, "module.archive", "work_module", m.id, {"status": old}, {"status": "archived"})
    db.commit()
    after_change(db, m.id, cu.id)
    return module_out(db, m)


def pause_module(db: Session, cu: CurrentUser, mid: int, pause: bool) -> dict:
    """Paused: no exam questions come from the module and people enrolled only through it leave sessions that have
    not started. Resuming makes it active again."""
    m = module_for_manager(db, cu, mid)
    if pause and m.status != "active":
        raise HTTPException(409, "Only active modules can be paused")
    if not pause and m.status != "paused":
        raise HTTPException(409, "The module is not paused")
    old = m.status
    m.status = "paused" if pause else "active"
    audit(db, cu.id, "module.pause" if pause else "module.resume", "work_module", m.id, {"status": old},
          {"status": m.status})
    db.commit()
    after_change(db, m.id, cu.id)
    return module_out(db, m)


def module_questions(db: Session, cu: CurrentUser, mid: int, status: str | None) -> list[dict]:
    m = get_or_404(db, WorkModule, mid, "Module")
    ensure_question_reader(db, cu, m)
    q = select(Question).where(Question.module_id == m.id)
    if status:
        q = q.where(Question.status == status)
    out = []
    for x in db.scalars(q.order_by(Question.id)):
        d = row(x)
        d["options"] = [{"id": o.id, "text": o.text, "is_correct": o.is_correct, "position": o.position}
                        for o in db.scalars(select(QuestionOption).where(QuestionOption.question_id == x.id)
                                            .order_by(QuestionOption.position))]
        out.append(d)
    return out


def approve_questions(db: Session, cu: CurrentUser, mid: int, body: ApproveQuestionsIn | None) -> dict:
    m = get_or_404(db, WorkModule, mid, "Module")
    ensure_question_reader(db, cu, m)
    q = select(Question).where(Question.module_id == m.id, Question.status == "draft")
    ids = body.question_ids if body else None
    if ids is not None:
        q = q.where(Question.id.in_(ids))
    approved = [x.id for x in db.scalars(q)]
    for x in db.scalars(select(Question).where(Question.id.in_(approved))):
        x.status = "active"
    audit(db, cu.id, "module.questions_approve", "work_module", m.id, new={"question_ids": approved})
    db.commit()
    if approved:
        after_change(db, m.id, cu.id)
    return {"approved": len(approved)}

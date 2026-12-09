"""Learning side of modules: materials, assignments to departments / designations / people, employee progress,
"my learning" and recommendations.

Access:
* Managers (modules.manage with the module owner in scope) and question-bank managers manage materials and
  assignments and see completion.
* Employees read a module's details and materials only when it is assigned to them or they own it. They never
  see questions or answer keys here: nothing in this file reads Question options.
* Completing a module is learning evidence only; it never changes an official skill level (skills.set_rating
  is the only path for that).

Transactions: endpoint functions commit.
"""
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import can_manage_user, ensure_can_manage_user, scoped_user_ids
from ...core.security import CurrentUser
from ...integrations.storage import evidence as storage
from ...models import (AssessmentAssignment, AssessmentInstance, AssessmentVersion, Assessment, Department,
                       Designation, EmployeeProfile, LearningMaterial, LearningProgress, ModuleAssignment, ModuleSkill,
                       Question, Skill, User, WorkModule)
from ...services.audit import audit
from ...utils import get_or_404, iso
from ...utils.pagination import PageParams, count, envelope, fetch
from ..organization.listing import like, order_by
from ..notifications.service import notify
from . import materials as mat
from .schemas import AssignIn, MaterialUpdate, ProgressIn, UrlMaterialIn, VerifyIn
from .service import PERM, can_manage, module_for_manager, module_out, module_skill_ids, topic_tree

STORAGE_PREFIX = "learning"
RECOMMEND_LIMIT = 5


# ---------------------------------------------------------------- coverage

ACTIVE = ModuleAssignment.removed_at.is_(None)  # removed assignments are history: they grant nothing


def user_targets(db: Session, user_id: int) -> tuple[int | None, int | None]:
    p = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user_id))
    return (p.department_id, p.designation_id) if p else (None, None)


def assignments_for_user(db: Session, user_id: int) -> list[ModuleAssignment]:
    dept, desig = user_targets(db, user_id)
    conds = [(ModuleAssignment.target_type == "user") & (ModuleAssignment.target_id == user_id)]
    if dept:
        conds.append((ModuleAssignment.target_type == "department") & (ModuleAssignment.target_id == dept))
    if desig:
        conds.append((ModuleAssignment.target_type == "designation") & (ModuleAssignment.target_id == desig))
    return list(db.scalars(select(ModuleAssignment).where(or_(*conds), ACTIVE).order_by(ModuleAssignment.id)))


def assigned_module_ids(db: Session, user_id: int) -> set[int]:
    return {a.module_id for a in assignments_for_user(db, user_id)}


def users_for_target(db: Session, target_type: str, target_id: int) -> set[int]:
    """Active users an assignment target covers right now."""
    q = select(User.id).join(EmployeeProfile, EmployeeProfile.user_id == User.id).where(User.status == "active")
    if target_type == "department":
        q = q.where(EmployeeProfile.department_id == target_id)
    elif target_type == "designation":
        q = q.where(EmployeeProfile.designation_id == target_id)
    else:
        q = select(User.id).where(User.id == target_id, User.status == "active")
    return set(db.scalars(q))


def module_audience(db: Session) -> dict[int, set[int]]:
    """{active module id: active people who may be examined on it} - its owner plus everyone it is assigned to
    (personally, or through their department or designation). Paused, pending and archived modules are absent."""
    active_users = set(db.scalars(select(User.id).where(User.status == "active")))
    out: dict[int, set[int]] = {}
    for mid, owner in db.execute(select(WorkModule.id, WorkModule.user_id).where(WorkModule.status == "active")):
        out[mid] = {owner} & active_users
    if out:
        cache: dict[tuple[str, int], set[int]] = {}
        for a in db.scalars(select(ModuleAssignment).where(ModuleAssignment.module_id.in_(list(out)), ACTIVE)):
            k = (a.target_type, a.target_id)
            if k not in cache:
                cache[k] = users_for_target(db, a.target_type, a.target_id)
            out[a.module_id] |= cache[k]
    return out


def modules_of(db: Session, user_id: int) -> list[WorkModule]:
    """Active modules a person owns or is assigned (the modules their module exam is drawn from)."""
    ids = assigned_module_ids(db, user_id)
    return list(db.scalars(select(WorkModule).where(WorkModule.status == "active", or_(
        WorkModule.user_id == user_id, WorkModule.id.in_(ids or [-1]))).order_by(WorkModule.name, WorkModule.id)))


def learners(db: Session, m: WorkModule) -> dict[int, list[ModuleAssignment]]:
    out: dict[int, list[ModuleAssignment]] = {}
    for a in db.scalars(select(ModuleAssignment).where(ModuleAssignment.module_id == m.id, ACTIVE)):
        for uid in users_for_target(db, a.target_type, a.target_id):
            out.setdefault(uid, []).append(a)
    return out


def _target_name(db: Session, target_type: str, target_id: int) -> str | None:
    model = {"department": Department, "designation": Designation, "user": User}[target_type]
    obj = db.get(model, target_id)
    if obj is None:
        return None
    return obj.full_name if target_type == "user" else obj.name


def is_manager_of(db: Session, cu: CurrentUser, m: WorkModule) -> bool:
    return cu.has("questions.manage") or can_manage(db, cu, m.user_id)


def ensure_reader(db: Session, cu: CurrentUser, m: WorkModule) -> None:
    """Managers in scope, the owner, or someone the module is assigned to."""
    if m.user_id == cu.id or is_manager_of(db, cu, m):
        return
    if m.status == "active" and m.id in assigned_module_ids(db, cu.id):
        return
    raise HTTPException(403, "This module is not assigned to you")


def ensure_material_writer(db: Session, cu: CurrentUser, m: WorkModule) -> None:
    if m.status == "archived":
        raise HTTPException(409, "Archived modules cannot be changed")
    if is_manager_of(db, cu, m):
        return
    raise HTTPException(403, "You cannot change this module's materials")


# ---------------------------------------------------------------- module detail

def module_detail(db: Session, cu: CurrentUser, mid: int) -> dict:
    m = get_or_404(db, WorkModule, mid, "Module")
    ensure_reader(db, cu, m)
    out = module_out(db, m)
    out["materials"] = [material_out(x) for x in _materials(db, m)]
    out["can_manage"] = is_manager_of(db, cu, m)
    return out


# ---------------------------------------------------------------- materials

def material_out(x: LearningMaterial) -> dict:
    return {"id": x.id, "module_id": x.module_id, "kind": x.kind, "title": x.title, "url": x.url,
            "filename": x.filename, "content_type": x.content_type, "size_bytes": x.size_bytes,
            "text_chars": x.text_chars or 0, "has_text": bool(x.text_chars),
            "status": x.status or ("ready" if x.kind == "url" else "queued"), "error": x.error,
            "heading_count": len(x.headings or []), "section_count": len(x.sections or []),
            "preview": (x.extracted_text or "")[:600] if x.status == "ready" else "",
            "processed_at": iso(x.processed_at), "created_at": iso(x.created_at), "uploaded_by": x.uploaded_by}


def _materials(db: Session, m: WorkModule) -> list[LearningMaterial]:
    return list(db.scalars(select(LearningMaterial).where(LearningMaterial.module_id == m.id)
                           .order_by(LearningMaterial.id)))


MATERIAL_SORTS = {"created": LearningMaterial.created_at, "title": LearningMaterial.title,
                  "kind": LearningMaterial.kind, "size": LearningMaterial.size_bytes}


def list_materials(db: Session, cu: CurrentUser, mid: int, kind: str | None = None, search: str | None = None,
                   sort: str | None = None, page: int | None = None, page_size: int | None = None) -> list[dict] | dict:
    """`kind` = file | url; `sort` = created | title | kind | size. Paged with `page`; otherwise capped at 500."""
    m = get_or_404(db, WorkModule, mid, "Module")
    ensure_reader(db, cu, m)
    q = select(LearningMaterial).where(LearningMaterial.module_id == m.id)
    if kind:
        q = q.where(LearningMaterial.kind == kind)
    if term := like(search):
        q = q.where(or_(func.lower(LearningMaterial.title).like(term, escape="\\"),
                        func.lower(func.coalesce(LearningMaterial.filename, "")).like(term, escape="\\")))
    p = PageParams(page, page_size, cap=500)
    items, total = fetch(db, q.order_by(*order_by(sort, MATERIAL_SORTS, "created", LearningMaterial.id)), p)
    out = [material_out(x) for x in items]
    return envelope(out, total, p) if p.paged else out


def upload_material(db: Session, cu: CurrentUser, mid: int, filename: str, data: bytes, title: str | None) -> dict:
    m = get_or_404(db, WorkModule, mid, "Module")
    ensure_material_writer(db, cu, m)
    content_type = mat.validate_file(filename, data)
    name = mat.safe_filename(filename)
    key = storage.put(f"{STORAGE_PREFIX}/{m.id}", data)
    x = LearningMaterial(module_id=m.id, kind="file", title=(title or "").strip()[:200] or name, filename=name,
                         content_type=content_type, size_bytes=len(data), storage_key=key, text_chars=0,
                         status="queued", uploaded_by=cu.id)
    db.add(x)
    db.flush()
    audit(db, cu.id, "module.material_upload", "learning_material", x.id,
          new={"module_id": m.id, "filename": name, "size_bytes": len(data)})
    db.commit()
    return material_out(x)  # the worker reads it within seconds (processing.process_queue)


def _requeue(x: LearningMaterial) -> None:
    x.status, x.error, x.processing_started_at, x.processed_at = "queued", None, None, None
    x.extracted_text, x.text_chars, x.headings, x.sections = None, 0, None, None


def _forget_reading(db: Session, mid: int, material_id: int) -> None:
    """A replaced file is new content: what learners read in the old one no longer counts."""
    key = str(material_id)
    for p in db.scalars(select(LearningProgress).where(LearningProgress.module_id == mid)):
        if key in (p.material_progress or {}):
            p.material_progress = {k: v for k, v in p.material_progress.items() if k != key}
        if material_id in (p.viewed_material_ids or []):
            p.viewed_material_ids = [i for i in p.viewed_material_ids if i != material_id]
        if p.topic_completed:
            p.topic_completed = {}  # recomputed from what is read next; completion dates restart


def retry_material(db: Session, cu: CurrentUser, mid: int, material_id: int) -> dict:
    m, x = _material(db, mid, material_id)
    ensure_material_writer(db, cu, m)
    if x.kind != "file":
        raise HTTPException(422, "Only uploaded files are processed")
    if x.status in ("queued", "processing"):
        raise HTTPException(409, "This file is already being read")
    _requeue(x)
    audit(db, cu.id, "module.material_retry", "learning_material", x.id, new={"module_id": m.id})
    db.commit()
    return material_out(x)


def replace_material(db: Session, cu: CurrentUser, mid: int, material_id: int, filename: str, data: bytes) -> dict:
    m, x = _material(db, mid, material_id)
    ensure_material_writer(db, cu, m)
    if x.kind != "file":
        raise HTTPException(422, "Only uploaded files can be replaced")
    if x.status == "processing":
        raise HTTPException(409, "This file is being read right now. Try again in a moment")
    content_type = mat.validate_file(filename, data)
    name = mat.safe_filename(filename)
    old_key, old = x.storage_key, {"filename": x.filename, "size_bytes": x.size_bytes}
    x.storage_key = storage.put(f"{STORAGE_PREFIX}/{m.id}", data)
    x.filename, x.content_type, x.size_bytes = name, content_type, len(data)
    _requeue(x)
    _forget_reading(db, m.id, x.id)
    audit(db, cu.id, "module.material_replace", "learning_material", x.id, old,
          {"module_id": m.id, "filename": name, "size_bytes": len(data)})
    db.commit()
    if old_key and old_key != x.storage_key:
        storage.delete(old_key)
    return material_out(x)


def topic_suggestions(db: Session, cu: CurrentUser, mid: int) -> list[dict]:
    """Level 1–2 headings of the module's ready files that are not topics yet — suggestions, never applied."""
    m = get_or_404(db, WorkModule, mid, "Module")
    ensure_material_writer(db, cu, m)
    taken = {t.casefold() for t in m.topics or []}
    out: dict[str, dict] = {}
    for x in _materials(db, m):
        if x.kind != "file" or x.status != "ready":
            continue
        for h in x.headings or []:
            text = " ".join(str(h.get("text") or "").split())[:80]
            key = text.casefold()
            if not text or int(h.get("level") or 1) > 2 or key in taken:
                continue
            item = out.setdefault(key, {"text": text, "from": []})
            if x.title not in item["from"]:
                item["from"].append(x.title)
    return list(out.values())[:30]


def _check_url(url: str) -> str:
    url = url.strip()
    if not (url.startswith("https://") or url.startswith("http://")) or " " in url:
        raise HTTPException(422, "Enter a full http(s) URL")
    return url


def add_url(db: Session, cu: CurrentUser, mid: int, body: UrlMaterialIn) -> dict:
    m = get_or_404(db, WorkModule, mid, "Module")
    ensure_material_writer(db, cu, m)
    x = LearningMaterial(module_id=m.id, kind="url", title=body.title.strip(), url=_check_url(body.url),
                         uploaded_by=cu.id)
    db.add(x)
    db.flush()
    audit(db, cu.id, "module.material_url", "learning_material", x.id, new={"module_id": m.id, "url": x.url})
    db.commit()
    return material_out(x)


def _material(db: Session, mid: int, material_id: int) -> tuple[WorkModule, LearningMaterial]:
    m = get_or_404(db, WorkModule, mid, "Module")
    x = db.get(LearningMaterial, material_id)
    if x is None or x.module_id != m.id:
        raise HTTPException(404, "Material not found")
    return m, x


def update_material(db: Session, cu: CurrentUser, mid: int, material_id: int, body: MaterialUpdate) -> dict:
    m, x = _material(db, mid, material_id)
    ensure_material_writer(db, cu, m)
    old = {"title": x.title, "url": x.url}
    if body.title is not None:
        x.title = body.title.strip()
    if body.url is not None:
        if x.kind != "url":
            raise HTTPException(422, "Only reference links have a URL")
        x.url = _check_url(body.url)
    audit(db, cu.id, "module.material_update", "learning_material", x.id, old, {"title": x.title, "url": x.url})
    db.commit()
    return material_out(x)


def delete_material(db: Session, cu: CurrentUser, mid: int, material_id: int) -> dict:
    m, x = _material(db, mid, material_id)
    ensure_material_writer(db, cu, m)
    key = x.storage_key
    audit(db, cu.id, "module.material_delete", "learning_material", x.id,
          old={"module_id": m.id, "title": x.title, "filename": x.filename, "url": x.url})
    db.delete(x)
    db.commit()
    if key:
        storage.delete(key)
    return {"ok": True}


def material_bytes(db: Session, cu: CurrentUser, mid: int, material_id: int) -> tuple[bytes, str, str]:
    m, x = _material(db, mid, material_id)
    ensure_reader(db, cu, m)
    if x.kind != "file" or not x.storage_key:
        raise HTTPException(404, "This material is a link, not a file")
    try:
        data = storage.get(x.storage_key)
    except (FileNotFoundError, OSError):
        raise HTTPException(404, "The file is no longer available") from None
    audit(db, cu.id, "module.material_download", "learning_material", x.id, new={"module_id": m.id})
    if m.user_id == cu.id or (m.status == "active" and m.id in assigned_module_ids(db, cu.id)):
        record_view(db, cu.id, m, x)
    db.commit()
    return data, x.content_type or "application/octet-stream", x.filename or "material"


def material_text(db: Session, m: WorkModule) -> list[tuple[str, str]]:
    """[(title, extracted text)] of the module's documents that have text (for source-based generation)."""
    return [(x.title, x.extracted_text) for x in _materials(db, m) if x.kind == "file" and x.extracted_text]


# ---------------------------------------------------------------- assignments

def assignment_out(db: Session, a: ModuleAssignment) -> dict:
    return {"id": a.id, "module_id": a.module_id, "target_type": a.target_type, "target_id": a.target_id,
            "target_name": _target_name(db, a.target_type, a.target_id),
            "people": len(users_for_target(db, a.target_type, a.target_id)),
            "due_date": a.due_date.isoformat() if a.due_date else None, "created_at": iso(a.created_at),
            "removed_at": iso(a.removed_at)}


ASSIGNMENT_SORTS = {"created": ModuleAssignment.created_at, "due_date": ModuleAssignment.due_date,
                    "type": ModuleAssignment.target_type}


def list_assignments(db: Session, cu: CurrentUser, mid: int, target_type: str | None = None,
                     sort: str | None = None, page: int | None = None, page_size: int | None = None,
                     include_removed: bool = False) -> list[dict] | dict:
    """The module's assignment targets. Without `page` a capped array; with `page` the standard envelope.
    `sort` = created | due_date | type."""
    m = module_for_manager(db, cu, mid)
    q = select(ModuleAssignment).where(ModuleAssignment.module_id == m.id)
    if not include_removed:
        q = q.where(ACTIVE)
    if target_type:
        q = q.where(ModuleAssignment.target_type == target_type)
    p = PageParams(page, page_size, cap=1000)
    items, total = fetch(db, q.order_by(*order_by(sort, ASSIGNMENT_SORTS, "created", ModuleAssignment.id)), p)
    out = [assignment_out(db, a) for a in items]
    return envelope(out, total, p) if p.paged else out


def assign(db: Session, cu: CurrentUser, mid: int, body: AssignIn) -> list[dict]:
    m = module_for_manager(db, cu, mid)
    if m.status != "active":
        raise HTTPException(409, "Approve the module before assigning it")
    if body.target_type not in ("department", "designation", "user"):
        raise HTTPException(422, "target_type must be department, designation or user")
    scope = scoped_user_ids(db, cu, PERM)
    created: list[ModuleAssignment] = []
    for tid in dict.fromkeys(body.target_ids):
        if _target_name(db, body.target_type, tid) is None:
            raise HTTPException(422, f"Unknown {body.target_type} {tid}")
        if body.target_type == "user":
            ensure_can_manage_user(db, cu, tid, PERM)
        elif scope is not None:
            outside = users_for_target(db, body.target_type, tid) - scope - {cu.id}
            if outside:
                raise HTTPException(403, f"Some people in this {body.target_type} are outside your authorised scope")
        a = db.scalar(select(ModuleAssignment).where(ModuleAssignment.module_id == m.id,
                                                     ModuleAssignment.target_type == body.target_type,
                                                     ModuleAssignment.target_id == tid))
        if a is None:
            a = ModuleAssignment(module_id=m.id, target_type=body.target_type, target_id=tid, assigned_by=cu.id,
                                 due_date=body.due_date)
            db.add(a)
            db.flush()
            created.append(a)
        elif a.removed_at is not None:  # re-assigning a removed target brings its row back
            audit(db, cu.id, "module.reassign", "work_module", m.id,
                  old={"assignment_id": a.id, "removed_at": iso(a.removed_at), "due_date": (a.due_date.isoformat() if a.due_date else None)})
            a.removed_at, a.removed_by, a.assigned_by = None, None, cu.id
            if body.due_date is not None:
                a.due_date = body.due_date
            created.append(a)
        elif body.due_date is not None:
            if a.due_date != body.due_date:
                audit(db, cu.id, "module.due_date", "work_module", m.id,
                      old={"assignment_id": a.id, "due_date": (a.due_date.isoformat() if a.due_date else None)},
                      new={"due_date": body.due_date.isoformat()})
            a.due_date = body.due_date
    audit(db, cu.id, "module.assign", "work_module", m.id,
          new={"target_type": body.target_type, "target_ids": body.target_ids,
               "due_date": body.due_date.isoformat() if body.due_date else None,
               "created": [a.id for a in created]})
    notified: set[int] = set()
    for a in created:
        for uid in users_for_target(db, a.target_type, a.target_id) - notified - {cu.id}:
            notify(db, uid, "module", f"New learning module: {m.name}", "It has been added to your learning.",
                   link="/my/learning", dedupe_key=f"module-assigned:{m.id}:{uid}")
            notified.add(uid)
    db.commit()
    if created:
        from .service import after_change
        after_change(db, m.id, cu.id)  # enrols the new people in the fortnightly module exam
    return [assignment_out(db, a) for a in created]


def _ids(v: str | None) -> list[int]:
    try:
        return [int(x) for x in (v or "").split(",") if x.strip()]
    except ValueError:
        raise HTTPException(422, "Give ids as a comma-separated list of numbers") from None


def assignment_preview(db: Session, cu: CurrentUser, mid: int, department_ids: str | None,
                       designation_ids: str | None, user_ids: str | None) -> dict:
    """How many active people the chosen targets cover, and how many of them do not have the module yet."""
    m = module_for_manager(db, cu, mid)
    people: set[int] = set()
    for kind, raw in (("department", department_ids), ("designation", designation_ids), ("user", user_ids)):
        for tid in _ids(raw)[:500]:
            people |= users_for_target(db, kind, tid)
    have = set(learners(db, m))
    return {"people": len(people), "new_people": len(people - have)}


def unassign(db: Session, cu: CurrentUser, mid: int, aid: int) -> dict:
    m = module_for_manager(db, cu, mid)
    a = db.get(ModuleAssignment, aid)
    if a is None or a.module_id != m.id or a.removed_at is not None:
        raise HTTPException(404, "Assignment not found")
    if a.target_type == "user":
        ensure_can_manage_user(db, cu, a.target_id, PERM)
    audit(db, cu.id, "module.unassign", "work_module", m.id,
          old={"assignment_id": a.id, "target_type": a.target_type, "target_id": a.target_id})
    # kept as history; progress rows are kept too: re-assigning later resumes where the person left off
    a.removed_at, a.removed_by = clock.now(), cu.id
    db.commit()
    from .service import after_change
    after_change(db, m.id, cu.id)
    return {"ok": True}


# ---------------------------------------------------------------- progress

def progress_out(db: Session, p: LearningProgress | None) -> dict:
    if p is None:
        return {"status": "not_started", "percent": None, "note": None, "started_at": None, "completed_at": None,
                "verified_at": None, "verified_by_name": None, "last_accessed_at": None, "viewed_material_ids": [],
                "passed": False, "passed_at": None, "assessment": None}
    v = db.get(User, p.verified_by) if p.verified_by else None
    return {"status": p.status, "percent": p.percent, "note": p.note, "started_at": iso(p.started_at),
            "completed_at": iso(p.completed_at), "verified_at": iso(p.verified_at),
            "verified_by_name": v.full_name if v else None, "last_accessed_at": iso(p.last_accessed_at),
            "viewed_material_ids": list(p.viewed_material_ids or []),
            "passed": p.passed_at is not None, "passed_at": iso(p.passed_at), "assessment": p.assessment}


def material_count(db: Session, mid: int) -> int:
    return db.scalar(select(func.count()).select_from(LearningMaterial).where(LearningMaterial.module_id == mid)) or 0


def viewed_count(p: LearningProgress | None, db: Session, mid: int) -> int:
    """How many of the module's *current* materials the learner has opened."""
    ids = set((p.viewed_material_ids or []) if p else [])
    if not ids:
        return 0
    return db.scalar(select(func.count()).select_from(LearningMaterial).where(
        LearningMaterial.module_id == mid, LearningMaterial.id.in_(ids))) or 0


def effective_percent(m: WorkModule, p: LearningProgress | None, materials: list[LearningMaterial]) -> int:
    """Honest learning % (reading.summary): from sections actually read, never from opening or self-report."""
    from .reading import learning_percent
    return learning_percent(m, p, materials)


def record_view(db: Session, uid: int, m: WorkModule, x: LearningMaterial) -> LearningProgress:
    """Remember that `uid` opened material `x`; the first open starts the module. Adds to the caller's transaction."""
    p = _progress(db, m.id, uid)
    if p is None:
        p = LearningProgress(module_id=m.id, user_id=uid, status="not_started", viewed_material_ids=[])
        db.add(p)
    ids = list(p.viewed_material_ids or [])
    if x.id not in ids:
        p.viewed_material_ids = ids + [x.id]
    p.last_accessed_at = clock.now()
    if p.status == "not_started":
        p.status, p.started_at = "in_progress", p.started_at or clock.now()
    db.flush()
    return p


def open_material(db: Session, cu: CurrentUser, mid: int, material_id: int) -> dict:
    """An assigned learner (or the owner) opened a material (a link click, or an in-app view). Persists progress."""
    m, x = _material(db, mid, material_id)
    if not (m.user_id == cu.id or (m.status == "active" and m.id in assigned_module_ids(db, cu.id))):
        raise HTTPException(403, "This module is not assigned to you")
    p = record_view(db, cu.id, m, x)
    db.commit()
    from .reading import progress_payload
    return {**progress_payload(db, m, p), "materials_viewed": viewed_count(p, db, m.id)}


def _progress(db: Session, mid: int, uid: int) -> LearningProgress | None:
    return db.scalar(select(LearningProgress).where(LearningProgress.module_id == mid, LearningProgress.user_id == uid))


def update_my_progress(db: Session, cu: CurrentUser, mid: int, body: ProgressIn) -> dict:
    m = get_or_404(db, WorkModule, mid, "Module")
    if not (m.user_id == cu.id or (m.status == "active" and m.id in assigned_module_ids(db, cu.id))):
        raise HTTPException(403, "This module is not assigned to you")
    if body.status is not None and body.status not in ("not_started", "in_progress", "completed"):
        raise HTTPException(422, "status must be not_started, in_progress or completed")
    p = _progress(db, m.id, cu.id)
    if p is None:
        p = LearningProgress(module_id=m.id, user_id=cu.id, status="not_started")
        db.add(p)
    old = progress_out(db, p) if p.id else None
    now = clock.now()
    status = body.status
    if status is None and body.percent is not None:
        status = "completed" if body.percent >= 100 else "in_progress" if body.percent > 0 else p.status
    if status == "completed" and p.status != "completed":
        from .reading import learning_percent
        if learning_percent(m, p, _materials(db, m)) < 100:
            raise HTTPException(409, "Read every topic before marking the module complete")
    if status is not None and status != p.status:
        p.status = status
        if status == "not_started":
            p.started_at = p.completed_at = None
        elif status == "in_progress":
            p.started_at = p.started_at or now
            p.completed_at = None
        else:
            p.started_at = p.started_at or now
            p.completed_at = now
        p.verified_by = p.verified_at = None  # any change needs a fresh verification
    if body.percent is not None:
        p.percent = body.percent
    if status == "completed":
        p.percent = 100
    if body.note is not None:
        p.note = body.note.strip() or None
    db.flush()
    audit(db, cu.id, "learning.progress", "learning_progress", p.id, old, progress_out(db, p))
    db.commit()
    from .reading import progress_payload
    return progress_payload(db, m, p)


def verify_progress(db: Session, cu: CurrentUser, mid: int, uid: int, body: VerifyIn) -> dict:
    m = get_or_404(db, WorkModule, mid, "Module")
    if uid == cu.id:
        raise HTTPException(403, "You cannot verify your own learning")
    ensure_can_manage_user(db, cu, uid, PERM)
    p = _progress(db, m.id, uid)
    if p is None or p.status != "completed":
        raise HTTPException(409, "Only completed learning can be verified")
    if body.approve:
        p.verified_by, p.verified_at = cu.id, clock.now()
        if body.note:
            p.note = body.note.strip()
        title = f"Learning verified: {m.name}"
    else:
        p.status, p.completed_at, p.verified_by, p.verified_at = "in_progress", None, None, None
        p.percent = min(p.percent or 0, 99)
        p.note = (body.note or "").strip() or "Your manager asked you to revisit this module."
        title = f"Learning returned for more work: {m.name}"
    audit(db, cu.id, "learning.verify", "learning_progress", p.id, new={"approve": body.approve, "note": body.note})
    notify(db, uid, "module", title, p.note if not body.approve else None, link="/my/learning",
           dedupe_key=f"learning-verify:{p.id}:{int(clock.now().timestamp())}")
    db.commit()
    return {"module_id": m.id, "user_id": uid, **progress_out(db, p)}


LEARNER_SORTS = {"name": User.full_name, "status": LearningProgress.status, "percent": LearningProgress.percent,
                 "completed": LearningProgress.completed_at, "started": LearningProgress.started_at,
                 "department": Department.name}
LEARNERS_CAP = 2000


def learner_query(db: Session, m: WorkModule):
    """Active users covered by any of the module's assignments, with their progress row (outer joins), as SQL so
    that filtering, counting and paging happen in the database."""
    targets: dict[str, list[int]] = {"user": [], "department": [], "designation": []}
    for t, tid in db.execute(select(ModuleAssignment.target_type, ModuleAssignment.target_id)
                             .where(ModuleAssignment.module_id == m.id, ACTIVE)):
        targets.setdefault(t, []).append(tid)
    conds = [User.id.in_(targets["user"] or [-1]),
             EmployeeProfile.department_id.in_(targets["department"] or [-1]),
             EmployeeProfile.designation_id.in_(targets["designation"] or [-1])]
    return (select(User, EmployeeProfile, LearningProgress, Department)
            .outerjoin(EmployeeProfile, EmployeeProfile.user_id == User.id)
            .outerjoin(Department, Department.id == EmployeeProfile.department_id)
            .outerjoin(LearningProgress, (LearningProgress.user_id == User.id) & (LearningProgress.module_id == m.id))
            .where(User.status == "active", or_(*conds)))


def _status_filter(q, status: str | None):
    if status == "not_started":
        return q.where(or_(LearningProgress.id.is_(None), LearningProgress.status == "not_started"))
    if status == "verified":
        return q.where(LearningProgress.verified_at.is_not(None))
    if status == "awaiting_verification":
        return q.where(LearningProgress.status == "completed", LearningProgress.verified_at.is_(None))
    if status in ("in_progress", "completed"):
        return q.where(LearningProgress.status == status)
    return q


def completion_overview(db: Session, cu: CurrentUser, mid: int, search: str | None = None,
                        department_id: int | None = None, status: str | None = None, sort: str | None = None,
                        page: int | None = None, page_size: int | None = None) -> dict:
    """Everyone the module is assigned to with progress. `summary` always covers the whole (unfiltered) audience.
    `status` = not_started | in_progress | completed | verified | awaiting_verification; `sort` = name | status |
    percent | completed | started | department. With `page` the standard envelope fields are added and `learners`
    holds that page; without it `learners` is the capped full list."""
    m = module_for_manager(db, cu, mid)
    base = learner_query(db, m)
    scope = scoped_user_ids(db, cu, PERM)
    if scope is not None:  # a manager sees only their own people, even in a module assigned more widely
        base = base.where(User.id.in_(scope | {cu.id}))
    sub = base.with_only_columns(User.id.label("uid"), LearningProgress.status.label("st"),
                                 LearningProgress.verified_at.label("va")).subquery()
    n, done, verified, in_prog = db.execute(select(
        func.count(), func.count().filter(sub.c.st == "completed"), func.count(sub.c.va),
        func.count().filter(sub.c.st == "in_progress"))).one()
    q = base
    if term := like(search):
        q = q.where(or_(func.lower(User.full_name).like(term, escape="\\"),
                        func.lower(User.email).like(term, escape="\\")))
    if department_id:
        q = q.where(EmployeeProfile.department_id == department_id)
    q = _status_filter(q, status)
    p = PageParams(page, page_size, cap=LEARNERS_CAP)
    total = count(db, q) if p.paged else None
    q = q.order_by(*order_by(sort, LEARNER_SORTS, "name", User.id))
    page_rows = list(db.execute(q.offset(p.offset).limit(p.limit)))
    assigns = list(db.scalars(select(ModuleAssignment).where(ModuleAssignment.module_id == m.id, ACTIVE)))
    from .reading import summary
    mats = _materials(db, m)
    total_materials = len(mats)
    rows = []
    for u, prof, prog, dept in page_rows:
        via = [a for a in assigns if (a.target_type == "user" and a.target_id == u.id)
               or (prof and a.target_type == "department" and a.target_id == prof.department_id)
               or (prof and a.target_type == "designation" and a.target_id == prof.designation_id)]
        due = min((a.due_date for a in via if a.due_date), default=None)
        rows.append({"user_id": u.id, "full_name": u.full_name, "department": dept.name if dept else None,
                     "via": sorted({a.target_type for a in via}), "due_date": due.isoformat() if due else None,
                     "overdue": bool(due and due < clock.now().date() and (prog is None or prog.status != "completed")),
                     **progress_out(db, prog), **summary(m, prog, mats),
                     "materials_viewed": viewed_count(prog, db, m.id), "materials_count": total_materials,
                     "can_verify": u.id != cu.id and can_manage_user(db, cu, u.id, PERM)})
    out = {"module_id": m.id, "learners": rows,
           "summary": {"learners": n, "completed": done, "verified": verified, "in_progress": in_prog,
                       "not_started": n - done - in_prog,
                       "completion_pct": round(done * 100 / n, 1) if n else 0.0}}
    if p.paged:
        out.update(envelope(rows, total, p))
    return out


# ---------------------------------------------------------------- my learning

def related_assessments(db: Session, user_id: int, modules: list[WorkModule]) -> dict[int, list[dict]]:
    """Assessment sessions assigned to the user (recent or upcoming) whose questions draw on each module: fixed
    questions from the module or its skills, blueprint rules on its skills, or own-module rules for its owner."""
    out: dict[int, list[dict]] = {m.id: [] for m in modules}
    if not modules:
        return out
    since = clock.now() - timedelta(days=30)
    skills = {m.id: set(module_skill_ids(db, m)) for m in modules}
    q = (select(AssessmentAssignment, AssessmentInstance, Assessment, AssessmentVersion)
         .join(AssessmentInstance, AssessmentInstance.id == AssessmentAssignment.instance_id)
         .join(Assessment, Assessment.id == AssessmentInstance.assessment_id)
         .join(AssessmentVersion, AssessmentVersion.id == AssessmentInstance.version_id)
         .where(AssessmentAssignment.user_id == user_id, AssessmentAssignment.status != "cancelled",
                AssessmentInstance.status != "cancelled", AssessmentInstance.closes_at >= since)
         .order_by(AssessmentInstance.opens_at))
    for asg, inst, a, ver in db.execute(q):
        s = ver.settings or {}
        fixed = s.get("question_ids") or []
        qinfo = list(db.execute(select(Question.module_id, Question.skill_id).where(Question.id.in_(fixed)))) if fixed else []
        rules = s.get("blueprint") or []
        for m in modules:
            hit = any(mid == m.id or (sid and sid in skills[m.id]) for mid, sid in qinfo)
            hit = hit or any(r.get("skill_id") and r["skill_id"] in skills[m.id] for r in rules)
            hit = hit or any(r.get("scope") == "own_modules" and m.user_id == user_id for r in rules)
            if hit:
                out[m.id].append({"instance_id": inst.id, "assessment_id": a.id, "name": a.name,
                                  "opens_at": iso(inst.opens_at), "closes_at": iso(inst.closes_at),
                                  "status": asg.status})
    return out


def recommendations(db: Session, user_id: int, exclude_completed: set[int] | None = None,
                    limit: int = RECOMMEND_LIMIT) -> list[dict]:
    """Active modules mapped to the user's biggest skill gaps that the user has not completed. Modules already
    assigned to the user come first within the same gap."""
    from ..skills.service import skill_matrix  # skills imports this module for its matrix rows
    gaps = sorted([r for r in skill_matrix(db, user_id, recommend=False) if r["gap"] > 0],
                  key=lambda r: (-r["gap"], r["skill"]))
    if not gaps:
        return []
    return modules_for_skills(db, user_id, [(r["skill_id"], r["skill"], r["gap"]) for r in gaps], limit,
                              exclude_completed)


def modules_for_skills(db: Session, user_id: int, skills: list[tuple[int, str, int]], limit: int,
                       exclude_completed: set[int] | None = None) -> list[dict]:
    if exclude_completed is None:
        exclude_completed = set(db.scalars(select(LearningProgress.module_id).where(
            LearningProgress.user_id == user_id, LearningProgress.status == "completed")))
    assigned = assigned_module_ids(db, user_id)
    by_skill: dict[int, set[int]] = {}
    sids = [s[0] for s in skills]
    for mid, sid in db.execute(select(WorkModule.id, WorkModule.skill_id).where(WorkModule.status == "active",
                                                                               WorkModule.skill_id.in_(sids))):
        by_skill.setdefault(sid, set()).add(mid)
    for mid, sid in db.execute(select(ModuleSkill.module_id, ModuleSkill.skill_id)
                               .join(WorkModule, WorkModule.id == ModuleSkill.module_id)
                               .where(WorkModule.status == "active", ModuleSkill.skill_id.in_(sids))):
        by_skill.setdefault(sid, set()).add(mid)
    out, seen = [], set()
    for sid, sname, gap in skills:
        for mid in sorted(by_skill.get(sid, ()), key=lambda i: (i not in assigned, i)):
            if mid in seen or mid in exclude_completed:
                continue
            seen.add(mid)
            m = db.get(WorkModule, mid)
            out.append({"module_id": mid, "name": m.name, "skill_id": sid, "skill": sname, "gap": gap,
                        "assigned": mid in assigned})
            if len(out) >= limit:
                return out
    return out


def my_learning(db: Session, cu: CurrentUser) -> dict:
    from .reading import summary
    assigns = assignments_for_user(db, cu.id)
    by_module: dict[int, list[ModuleAssignment]] = {}
    for a in assigns:
        by_module.setdefault(a.module_id, []).append(a)
    modules = [m for m in (db.get(WorkModule, mid) for mid in by_module) if m and m.status == "active"]
    modules.sort(key=lambda m: m.name.lower())
    progress = {p.module_id: p for p in db.scalars(select(LearningProgress).where(LearningProgress.user_id == cu.id))}
    related = related_assessments(db, cu.id, modules)
    items = []
    for m in modules:
        p = progress.get(m.id)
        a = by_module[m.id]
        due = min((x.due_date for x in a if x.due_date), default=None)
        skills = [{"id": s.id, "name": s.name} for s in (db.get(Skill, i) for i in module_skill_ids(db, m)) if s]
        mats = _materials(db, m)
        viewed = len({x.id for x in mats} & set((p.viewed_material_ids or []) if p else []))
        items.append({
            "module": {"id": m.id, "name": m.name, "description": m.description, "objectives": m.objectives,
                       "topic_tree": topic_tree(m), "skills": skills},
            "assigned_via": [{"type": x.target_type, "id": x.target_id,
                              "name": _target_name(db, x.target_type, x.target_id)} for x in a],
            "due_date": due.isoformat() if due else None,
            "overdue": bool(due and due < clock.now().date() and (p is None or p.status != "completed")),
            "progress": {**progress_out(db, p), **summary(m, p, mats), "materials_viewed": viewed,
                         "materials_count": len(mats)},
            "materials": [material_out(x) for x in mats],
            "related_assessments": related[m.id],
        })
    done = [i for i in items if i["progress"]["status"] == "completed"]
    n = len(items)
    completed_ids = {mid for mid, p in progress.items() if p.status == "completed"}
    return {
        "summary": {"assigned": n, "completed": len(done),
                    "in_progress": sum(1 for i in items if i["progress"]["status"] == "in_progress"),
                    "not_started": sum(1 for i in items if i["progress"]["status"] == "not_started"),
                    "pending": n - len(done), "overdue": sum(1 for i in items if i["overdue"]),
                    "progress_pct": round(sum(i["progress"]["percent"] for i in items) / n, 1) if n else 0.0},
        "items": items,
        "recommended": recommendations(db, cu.id, completed_ids),
    }

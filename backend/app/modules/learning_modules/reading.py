"""The in-app reader and honest learning progress.

Progress comes only from what was actually read: the reader reports each section it reached. A material is completed
when all its sections are reached; a topic when all sections mapped to it are reached (a topic no section maps to
completes once every ready material is completed). Learning % = topics completed / topics, or materials completed /
materials for a module without topics. Opening or downloading a file only marks it viewed. Rows already completed
before this existed stay at 100%."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import LearningMaterial, LearningProgress, WorkModule
from ...utils import get_or_404, iso


def readable(materials: list[LearningMaterial]) -> list[LearningMaterial]:
    """Files whose text was read successfully — the only things progress can be measured on."""
    return [x for x in materials if x.kind == "file" and x.status == "ready" and x.sections]


def _reached(p: LearningProgress | None, material_id: int) -> set[int]:
    mp = (p.material_progress or {}) if p else {}
    return set((mp.get(str(material_id)) or {}).get("reached") or [])


def material_done(p: LearningProgress | None, x: LearningMaterial) -> bool:
    return bool(x.sections) and {s["index"] for s in x.sections} <= _reached(p, x.id)


def topic_done(p: LearningProgress | None, topic: str, mats: list[LearningMaterial]) -> bool:
    mine = [(x, s["index"]) for x in mats for s in x.sections or [] if s.get("topic") == topic]
    if mine:
        return all(i in _reached(p, x.id) for x, i in mine)
    return bool(mats) and all(material_done(p, x) for x in mats)


def summary(module: WorkModule, p: LearningProgress | None, materials: list[LearningMaterial]) -> dict:
    """{percent, topics_done, topics_total, materials_done, materials_total} — the one calculation used everywhere
    (employee pages, manager views, reports)."""
    mats = readable(materials)
    topics = list(module.topics or [])
    t_done = sum(1 for t in topics if topic_done(p, t, mats))
    m_done = sum(1 for x in mats if material_done(p, x))
    if p is not None and p.status == "completed":
        percent = 100  # finished (including rows completed before reading was tracked)
    elif topics:
        percent = round(t_done * 100 / len(topics))
    else:
        percent = round(m_done * 100 / len(mats)) if mats else 0
    return {"percent": percent, "topics_done": t_done, "topics_total": len(topics), "materials_done": m_done,
            "materials_total": len(mats)}


def learning_percent(module: WorkModule, p: LearningProgress | None, materials: list[LearningMaterial]) -> int:
    return summary(module, p, materials)["percent"]


# ---------------------------------------------------------------- endpoints

def _module_for_learner(db: Session, cu: CurrentUser, mid: int) -> WorkModule:
    from .learning import assigned_module_ids
    m = get_or_404(db, WorkModule, mid, "Module")
    if not (m.user_id == cu.id or (m.status == "active" and m.id in assigned_module_ids(db, cu.id))):
        raise HTTPException(403, "This module is not assigned to you")
    return m


def _materials(db: Session, m: WorkModule) -> list[LearningMaterial]:
    return list(db.scalars(select(LearningMaterial).where(LearningMaterial.module_id == m.id)
                           .order_by(LearningMaterial.id)))


def _progress_row(db: Session, m: WorkModule, uid: int) -> LearningProgress:
    """The learner's progress row, locked for this transaction (sections reported in parallel must not overwrite
    each other). Created if missing; a parallel request creating it first is not an error."""
    q = (select(LearningProgress).where(LearningProgress.module_id == m.id, LearningProgress.user_id == uid)
         .with_for_update())
    p = db.scalar(q)
    if p is None:
        try:
            with db.begin_nested():
                db.add(LearningProgress(module_id=m.id, user_id=uid, status="not_started", viewed_material_ids=[]))
        except IntegrityError:
            pass  # created by a parallel request
        p = db.scalar(q)
    return p


def _sync_topics(p: LearningProgress, m: WorkModule, mats: list[LearningMaterial]) -> None:
    done = dict(p.topic_completed or {})
    now = iso(clock.now())
    for t in m.topics or []:
        if t not in done and topic_done(p, t, mats):
            done[t] = now
    p.topic_completed = done


def progress_payload(db: Session, m: WorkModule, p: LearningProgress | None,
                     materials: list[LearningMaterial] | None = None) -> dict:
    from .learning import progress_out
    mats = materials if materials is not None else _materials(db, m)
    return {"module_id": m.id, **progress_out(db, p), **summary(m, p, mats)}


def reader(db: Session, cu: CurrentUser, mid: int) -> dict:
    m = _module_for_learner(db, cu, mid)
    p = db.scalar(select(LearningProgress).where(LearningProgress.module_id == m.id, LearningProgress.user_id == cu.id))
    all_mats = _materials(db, m)
    mats = readable(all_mats)
    done = (p.topic_completed or {}) if p else {}
    topics = [{"name": t, "completed_at": done.get(t) if topic_done(p, t, mats) else None,
               "sections": [{"material_id": x.id, "index": s["index"]} for x in mats for s in x.sections
                            if s.get("topic") == t]} for t in m.topics or []]
    materials = []
    for x in mats:
        text, reached = x.extracted_text or "", _reached(p, x.id)
        materials.append({"id": x.id, "title": x.title, "filename": x.filename, "sections": [
            {"index": s["index"], "heading": s.get("heading"), "topic": s.get("topic"),
             "text": text[s["start"]:s["end"]], "reached": s["index"] in reached} for s in x.sections]})
    links = [{"id": x.id, "title": x.title, "url": x.url} for x in all_mats if x.kind == "url"]
    return {"module": {"id": m.id, "name": m.name, "description": m.description,
                       "objectives_list": list(m.objectives_list or []) or ([m.objectives] if m.objectives else [])},
            "topics": topics, "materials": materials, "links": links,
            "progress": progress_payload(db, m, p, all_mats)}


def section_reached(db: Session, cu: CurrentUser, mid: int, material_id: int, index: int) -> dict:
    m = _module_for_learner(db, cu, mid)
    x = db.get(LearningMaterial, material_id)
    if x is None or x.module_id != m.id or x.kind != "file" or x.status != "ready":
        raise HTTPException(404, "Material not found")
    if index not in {s["index"] for s in x.sections or []}:
        raise HTTPException(422, "No such section")
    p = _progress_row(db, m, cu.id)
    now = clock.now()
    mp = {k: dict(v) for k, v in (p.material_progress or {}).items()}
    entry = mp.setdefault(str(x.id), {})
    entry.setdefault("viewed_at", iso(now))
    entry["reached"] = sorted(set(entry.get("reached") or []) | {index})
    p.material_progress = mp
    if material_done(p, x) and not entry.get("completed_at"):
        entry["completed_at"] = iso(now)
        p.material_progress = {**mp, str(x.id): entry}
    ids = list(p.viewed_material_ids or [])
    if x.id not in ids:
        p.viewed_material_ids = ids + [x.id]
    p.last_accessed_at = now
    if p.status == "not_started":
        p.status, p.started_at = "in_progress", p.started_at or now
    mats = _materials(db, m)
    _sync_topics(p, m, readable(mats))
    db.commit()
    return progress_payload(db, m, p, mats)


def complete_topic(db: Session, cu: CurrentUser, mid: int, topic: str) -> dict:
    m = _module_for_learner(db, cu, mid)
    if topic not in (m.topics or []):
        raise HTTPException(404, "Topic not found")
    mats = _materials(db, m)
    p = _progress_row(db, m, cu.id)
    if not topic_done(p, topic, readable(mats)):
        raise HTTPException(409, "Read every section of this topic first")
    _sync_topics(p, m, readable(mats))
    db.commit()
    return progress_payload(db, m, p, mats)

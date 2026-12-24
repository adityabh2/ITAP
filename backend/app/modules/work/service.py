"""Projects and work items: assignment, progress, evidence, submission and manager verification, plus the monthly
work summary used by dashboards, reports and performance reviews.

Transactions: endpoint functions commit.
"""
from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import can_manage_user, ensure_can_manage_user, ensure_can_view_user, scoped_user_ids
from ...core.security import CurrentUser
from ...models import (Department, EmployeeProfile, Project, Skill, SkillEvidence, User, WorkItem, WorkItemEvidence,
                       WorkItemReview, WorkItemUpdate)
from ...services.audit import audit
from ...utils import get_or_404, row, rows
from ...utils.pagination import PageParams, envelope, fetch
from ..notifications.service import notify, queue_email
from ..performance.service import month_bounds
from .schemas import EvidenceIn, ProgressIn, ProjectIn, ReviewIn, SubmitIn, WorkEdit, WorkIn

EMPLOYEE_STATUSES = {"not_started", "in_progress", "blocked", "on_hold"}
WORK_LIST_CAP = 1000  # unpaged /work-items never returns more than this


# ---------------------------------------------------------------- projects

def list_projects(db: Session) -> list[dict]:
    return rows(db.scalars(select(Project).order_by(Project.name)))


def create_project(db: Session, cu: CurrentUser, body: ProjectIn) -> dict:
    p = Project(**body.model_dump())
    db.add(p)
    db.flush()
    audit(db, cu.id, "project.create", "project", p.id, new=body.model_dump())
    db.commit()
    return row(p)


def update_project(db: Session, cu: CurrentUser, pid: int, body: ProjectIn) -> dict:
    p = get_or_404(db, Project, pid, "Project")
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    audit(db, cu.id, "project.update", "project", p.id, new=body.model_dump())
    db.commit()
    return row(p)


# ---------------------------------------------------------------- work items

def lookups(db: Session) -> dict:
    return {"users": {u.id: u.full_name for u in db.scalars(select(User))},
            "projects": {p.id: p.name for p in db.scalars(select(Project))},
            "skills": {s.id: s.name for s in db.scalars(select(Skill))},
            "depts": {d.id: d.name for d in db.scalars(select(Department))}}


def wi_out(w: WorkItem, lk: dict) -> dict:
    out = row(w)
    out["assignee"] = lk["users"].get(w.assignee_id)
    out["assigned_by_name"] = lk["users"].get(w.assigned_by)
    out["project"] = lk["projects"].get(w.project_id)
    out["skill"] = lk["skills"].get(w.skill_id)
    out["department"] = lk["depts"].get(w.department_id)
    out["overdue"] = bool(w.due_date and w.due_date < clock.now().date()
                          and w.status not in ("completed", "awaiting_verification", "verified", "cancelled"))
    return out


WORK_SORTS = {"title": WorkItem.title, "status": WorkItem.status, "updated": WorkItem.updated_at,
              "assignee": select(User.full_name).where(User.id == WorkItem.assignee_id).scalar_subquery()}
PRIORITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}


def _work_order(sort: str | None) -> list:
    from sqlalchemy import case
    key, desc = (sort or "due_date").lstrip("-"), (sort or "").startswith("-")
    if key == "priority":
        col = case(PRIORITY_RANK, value=WorkItem.priority, else_=0)
    elif key in WORK_SORTS:
        col = WORK_SORTS[key]
    else:
        return [WorkItem.due_date.is_(None), WorkItem.due_date.desc() if desc else WorkItem.due_date, WorkItem.id]
    return [(col.desc() if desc else col.asc()).nulls_last(), WorkItem.id]


def list_work(db: Session, cu: CurrentUser, assignee_id: int | None, status: str | None, project_id: int | None,
              department_id: int | None, month: str | None, mine: bool, page: int | None,
              page_size: int | None, search: str | None = None, sort: str | None = None) -> list[dict] | dict:
    q = select(WorkItem)
    if mine or not (cu.has("work.manage") or cu.has("work.verify")):
        q = q.where(WorkItem.assignee_id == cu.id)
    else:
        scope = scoped_user_ids(db, cu, "work.manage")
        if scope is not None:
            q = q.where(or_(WorkItem.assignee_id.in_(scope), WorkItem.assigned_by == cu.id))
        if assignee_id:
            q = q.where(WorkItem.assignee_id == assignee_id)
    if status:
        q = q.where(WorkItem.status.in_(status.split(",")))
    if project_id:
        q = q.where(WorkItem.project_id == project_id)
    if department_id:
        q = q.where(WorkItem.department_id == department_id)
    if month:
        s, e, _, _ = month_bounds(month)
        q = q.where(or_(and_(WorkItem.due_date >= s, WorkItem.due_date <= e),
                        and_(WorkItem.assigned_date >= s, WorkItem.assigned_date <= e)))
    if search and search.strip():
        term = f"%{search.strip().lower()}%"
        q = q.where(or_(func.lower(WorkItem.title).like(term),
                        WorkItem.assignee_id.in_(select(User.id).where(func.lower(User.full_name).like(term)))))
    p = PageParams(page, page_size, cap=WORK_LIST_CAP)
    items, total = fetch(db, q.order_by(*_work_order(sort)), p)
    lk = lookups(db)
    out = [wi_out(w, lk) for w in items]
    return envelope(out, total, p) if p.paged else out


def create_work(db: Session, cu: CurrentUser, body: WorkIn) -> dict:
    ensure_can_manage_user(db, cu, body.assignee_id, "work.manage")
    if body.priority not in ("low", "medium", "high", "critical"):
        raise HTTPException(422, "Invalid priority")
    dup = db.scalar(select(WorkItem).where(
        WorkItem.assignee_id == body.assignee_id, func.lower(WorkItem.title) == body.title.strip().lower(),
        WorkItem.status.notin_(["verified", "cancelled"])))
    if dup and not body.force:
        raise HTTPException(409, f"An open task with this title is already assigned to this employee (#{dup.id})")
    dept = body.department_id or db.scalar(select(EmployeeProfile.department_id).where(EmployeeProfile.user_id == body.assignee_id))
    w = WorkItem(**body.model_dump(exclude={"force", "department_id"}), department_id=dept, assigned_by=cu.id,
                 assigned_date=clock.now().date())
    w.title = w.title.strip()
    db.add(w)
    db.flush()
    assignee = db.get(User, w.assignee_id)
    notify(db, w.assignee_id, "task", f"New task: {w.title}", f"Due {w.due_date or 'n/a'}", link=f"/my/work/{w.id}",
           dedupe_key=f"task:{w.id}")
    queue_email(db, "task_assigned", assignee, {"task": w.title, "due_date": str(w.due_date or "—"), "priority": w.priority},
                dedupe_key=f"email:task:{w.id}")
    audit(db, cu.id, "work.assign", "work_item", w.id, new=body.model_dump(mode="json"))
    db.commit()
    return wi_out(w, lookups(db))


def _can_see(db: Session, cu: CurrentUser, w: WorkItem) -> bool:
    return w.assignee_id == cu.id or ((cu.has("work.manage") or cu.has("work.verify")) and
                                      (can_manage_user(db, cu, w.assignee_id, "work.manage") or w.assigned_by == cu.id))


def get_work(db: Session, cu: CurrentUser, wid: int) -> dict:
    w = get_or_404(db, WorkItem, wid, "Task")
    if not _can_see(db, cu, w):
        raise HTTPException(403, "You cannot view this task")
    lk = lookups(db)
    out = wi_out(w, lk)
    out["updates"] = [{**row(u), "author": lk["users"].get(u.author_id)} for u in db.scalars(
        select(WorkItemUpdate).where(WorkItemUpdate.work_item_id == w.id).order_by(WorkItemUpdate.at.desc()))]
    out["evidence"] = [{**row(e), "added_by_name": lk["users"].get(e.added_by)} for e in db.scalars(
        select(WorkItemEvidence).where(WorkItemEvidence.work_item_id == w.id).order_by(WorkItemEvidence.at.desc()))]
    out["reviews"] = [{**row(r), "reviewer": lk["users"].get(r.reviewer_id)} for r in db.scalars(
        select(WorkItemReview).where(WorkItemReview.work_item_id == w.id).order_by(WorkItemReview.at.desc()))]
    out["can_manage"] = cu.has("work.manage") and can_manage_user(db, cu, w.assignee_id, "work.manage")
    out["can_verify"] = cu.has("work.verify") and can_manage_user(db, cu, w.assignee_id, "work.verify") and w.assignee_id != cu.id
    return out


def edit_work(db: Session, cu: CurrentUser, wid: int, body: WorkEdit) -> dict:
    w = get_or_404(db, WorkItem, wid, "Task")
    ensure_can_manage_user(db, cu, w.assignee_id, "work.manage")
    data = body.model_dump(exclude_unset=True)
    if "status" in data and data["status"] not in ("cancelled", "on_hold", "not_started", "in_progress"):
        raise HTTPException(422, "Managers can set status to cancelled, on hold, not started or in progress; use verification for completion")
    if w.status == "verified" and set(data) - {"description"}:
        raise HTTPException(409, "Verified work is locked")
    old = {k: getattr(w, k) for k in data}
    for k, v in data.items():
        setattr(w, k, v)
    if "status" in data and old.get("status") != data["status"]:
        db.add(WorkItemUpdate(work_item_id=w.id, author_id=cu.id, old_status=old["status"], new_status=data["status"],
                              comment="Status changed by manager", at=clock.now()))
    audit(db, cu.id, "work.update", "work_item", w.id, old, data)
    db.commit()
    return wi_out(w, lookups(db))


def update_progress(db: Session, cu: CurrentUser, wid: int, body: ProgressIn) -> dict:
    w = get_or_404(db, WorkItem, wid, "Task")
    if w.assignee_id != cu.id:
        raise HTTPException(403, "Only the assignee can update progress")
    if w.status in ("verified", "cancelled", "awaiting_verification"):
        raise HTTPException(409, f"Task is {w.status.replace('_', ' ')} and cannot be updated")
    if body.status and body.status not in EMPLOYEE_STATUSES:
        raise HTTPException(422, "Use 'Submit for verification' to complete a task")
    if body.status == "blocked" and not (body.blocker or w.blocker):
        raise HTTPException(422, "Describe the blocker")
    # Ignore no-op updates so repeated clicks don't create noise or inflate activity.
    if (body.status in (None, w.status)) and (body.progress in (None, w.progress)) and not body.comment and not body.blocker:
        return wi_out(w, lookups(db))
    old_status = w.status
    if body.status:
        w.status = body.status
    if body.progress is not None:
        w.progress = body.progress
    if body.blocker is not None:
        w.blocker = body.blocker or None
    if w.status != "blocked" and body.status:
        w.blocker = None
    db.add(WorkItemUpdate(work_item_id=w.id, author_id=cu.id, old_status=old_status, new_status=w.status,
                          progress=w.progress, comment=body.comment, at=clock.now()))
    if w.status == "blocked" and old_status != "blocked" and w.assigned_by:
        notify(db, w.assigned_by, "task", f"Task blocked: {w.title}", w.blocker, link=f"/admin/work/{w.id}",
               dedupe_key=f"blocked:{w.id}:{int(clock.now().timestamp())}")
    db.commit()
    return wi_out(w, lookups(db))


def add_evidence(db: Session, cu: CurrentUser, wid: int, body: EvidenceIn) -> dict:
    w = get_or_404(db, WorkItem, wid, "Task")
    if not _can_see(db, cu, w):
        raise HTTPException(403, "You cannot add evidence to this task")
    if not body.url.startswith(("http://", "https://")):
        raise HTTPException(422, "Evidence must be an http(s) link")
    e = WorkItemEvidence(work_item_id=w.id, added_by=cu.id, url=body.url, note=body.note, at=clock.now())
    db.add(e)
    db.commit()
    return row(e)


def submit_work(db: Session, cu: CurrentUser, wid: int, body: SubmitIn) -> dict:
    w = get_or_404(db, WorkItem, wid, "Task")
    if w.assignee_id != cu.id:
        raise HTTPException(403, "Only the assignee can submit this task")
    if w.status in ("awaiting_verification", "verified", "cancelled"):
        raise HTTPException(409, "Task already submitted or closed")
    old = w.status
    w.status, w.progress, w.completed_at = "awaiting_verification", 100, clock.now()
    db.add(WorkItemUpdate(work_item_id=w.id, author_id=cu.id, old_status=old, new_status=w.status, progress=100,
                          comment=body.comment or "Submitted for verification", at=clock.now()))
    if w.assigned_by:
        notify(db, w.assigned_by, "task", f"Awaiting verification: {w.title}", link=f"/admin/work/{w.id}",
               dedupe_key=f"verify-req:{w.id}:{int(clock.now().timestamp())}")
    audit(db, cu.id, "work.submit", "work_item", w.id, {"status": old}, {"status": w.status})
    db.commit()
    return wi_out(w, lookups(db))


def review_work(db: Session, cu: CurrentUser, wid: int, body: ReviewIn) -> dict:
    w = get_or_404(db, WorkItem, wid, "Task")
    ensure_can_manage_user(db, cu, w.assignee_id, "work.verify")
    if w.status != "awaiting_verification":
        raise HTTPException(409, "Only tasks awaiting verification can be reviewed")
    if body.decision not in ("verified", "rejected"):
        raise HTTPException(422, "Decision must be verified or rejected")
    if body.decision == "verified" and not body.quality_rating:
        raise HTTPException(422, "Rate the quality (1–5) when verifying")
    if body.decision == "rejected" and not (body.comment or "").strip():
        raise HTTPException(422, "Explain what is missing when rejecting")
    now = clock.now()
    on_time = bool(w.due_date and w.completed_at and clock.aware(w.completed_at).date() <= w.due_date)
    db.add(WorkItemReview(work_item_id=w.id, reviewer_id=cu.id, decision=body.decision, quality_rating=body.quality_rating,
                          on_time=on_time if body.decision == "verified" else None, comment=body.comment, at=now))
    old = w.status
    if body.decision == "verified":
        w.status, w.verified_at, w.verified_by = "verified", now, cu.id
        w.quality_rating, w.review_comment = body.quality_rating, body.comment
        if w.skill_id:
            db.add(SkillEvidence(user_id=w.assignee_id, skill_id=w.skill_id, source_type="work", source_id=w.id,
                                 score=body.quality_rating * 20.0, recorded_by=cu.id,
                                 note=f"Verified task '{w.title}' (quality {body.quality_rating}/5, difficulty {w.difficulty})",
                                 at=now))
    else:
        w.status, w.completed_at, w.review_comment = "in_progress", None, body.comment
    db.add(WorkItemUpdate(work_item_id=w.id, author_id=cu.id, old_status=old, new_status=w.status,
                          comment=body.comment, at=now))
    assignee = db.get(User, w.assignee_id)
    notify(db, w.assignee_id, "task", f"Work {body.decision}: {w.title}", body.comment, link=f"/my/work/{w.id}",
           dedupe_key=f"review:{w.id}:{int(now.timestamp())}")
    queue_email(db, "task_reviewed", assignee, {"task": w.title, "decision": body.decision, "comment": body.comment or ""},
                dedupe_key=f"email:review:{w.id}:{int(now.timestamp())}")
    audit(db, cu.id, f"work.{body.decision}", "work_item", w.id, {"status": old},
          {"status": w.status, "quality_rating": body.quality_rating})
    db.commit()
    return wi_out(w, lookups(db))


def work_summary(db: Session, cu: CurrentUser, user_id: int | None, month: str | None) -> dict:
    uid = user_id or cu.id
    ensure_can_view_user(db, cu, uid)
    month = month or clock.now().strftime("%Y-%m")
    return summarize_work(db, uid, month)


def summarize_work(db: Session, uid: int, month: str) -> dict:
    s, e, sdt, edt = month_bounds(month)
    items = list(db.scalars(select(WorkItem).where(
        WorkItem.assignee_id == uid,
        or_(and_(WorkItem.due_date >= s, WorkItem.due_date <= e), and_(WorkItem.assigned_date >= s, WorkItem.assigned_date <= e),
            and_(WorkItem.verified_at >= sdt, WorkItem.verified_at <= edt)))))
    today = clock.now().date()
    active = [w for w in items if w.status != "cancelled"]
    verified = [w for w in active if w.status == "verified"]
    q = [w.quality_rating for w in verified if w.quality_rating]
    by_group: dict[str, int] = {}
    for w in active:
        by_group[w.work_category or "Uncategorised"] = by_group.get(w.work_category or "Uncategorised", 0) + 1
    return {
        "month": month, "total_assigned": len(active),
        "completed": sum(1 for w in active if w.status in ("completed", "awaiting_verification", "verified")),
        "pending": sum(1 for w in active if w.status in ("not_started", "in_progress", "on_hold")),
        "overdue": sum(1 for w in active if w.due_date and w.due_date < today and w.status not in ("completed", "awaiting_verification", "verified")),
        "blocked": sum(1 for w in active if w.status == "blocked"),
        "awaiting_verification": sum(1 for w in active if w.status == "awaiting_verification"),
        "verified": len(verified),
        "average_quality": round(sum(q) / len(q), 2) if q else None,
        "on_time_verified": sum(1 for w in verified if w.due_date and w.completed_at and clock.aware(w.completed_at).date() <= w.due_date),
        "target_achievement_pct": round(len(verified) / len(active) * 100, 1) if active else None,
        "by_category": by_group,
    }

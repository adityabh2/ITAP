"""Activity feeds built on read from existing records (design 2026-12-07 dashboards): nothing new is written, so
history shows from day one. Each source returns its newest rows (enough for the requested page); the sources are
merged and ordered by (time desc, kind, id desc), which keeps paging stable when times are equal.

Employee feed: only the person's own items, results only once visible to them, never incident notes.
Organisation feed: people in the viewer's reports scope; incident notes only within the viewer's incident scope."""
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import scoped_user_ids
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, Attempt, Department, Designation,
                       EmployeeProfile, EvaluationResult, IncidentNote, LearningMaterial, LearningProgress,
                       ModuleAssignment, MonthlyPerformanceReview, PerformanceReviewCycle, ProctoringEvent, User,
                       WorkModule)
from ...utils import iso
from .personal import local_range

MODULE_KINDS = ("module_assigned", "material_updated", "module_started", "module_completed", "module_passed")
ASSESSMENT_KINDS = ("assessment_scheduled", "attempt_started", "attempt_submitted", "auto_submitted",
                    "result_published", "score_updated")
KINDS = MODULE_KINDS + ASSESSMENT_KINDS + ("feedback", "incident_note")
MAX_PAGE_SIZE = 100
OWN_RESULTS = 2000  # one person's results read for their own activity


class Ctx:
    def __init__(self, db: Session, cu: CurrentUser, employee: bool, users: set[int] | None, start, end,
                 module_id: int | None, assessment_id: int | None, limit: int, org_wide: bool):
        self.db, self.cu, self.employee, self.users = db, cu, employee, users
        self.start, self.end, self.module_id, self.assessment_id = start, end, module_id, assessment_id
        self.limit, self.org_wide = limit, org_wide

    def window(self, q, col, tie):
        """Newest rows first; `tie` (the row id) makes the order — and so paging — stable when times are equal."""
        if self.start:
            q = q.where(col >= self.start)
        if self.end:
            q = q.where(col < self.end)
        return q.where(col.is_not(None)).order_by(col.desc(), tie.desc()).limit(self.limit)

    def people(self, q, col):
        return q if self.users is None else q.where(col.in_(self.users or {-1}))


def _item(kind, at, rid, title, link, user_id=None, subtitle=None):
    return {"id": f"{kind}:{rid}", "kind": kind, "at": iso(at), "_ts": clock.aware(at), "_rid": rid,
            "title": title, "subtitle": subtitle, "link": link, "user_id": user_id}


# ---------------------------------------------------------------- sources

def _module_assigned(c: Ctx):
    q = select(ModuleAssignment, WorkModule).join(WorkModule, WorkModule.id == ModuleAssignment.module_id) \
        .where(ModuleAssignment.removed_at.is_(None))
    if c.module_id:
        q = q.where(ModuleAssignment.module_id == c.module_id)
    if c.employee:
        from ..learning_modules.learning import assignments_for_user
        ids = [a.id for a in assignments_for_user(c.db, c.cu.id)]
        q = q.where(ModuleAssignment.id.in_(ids or [-1]))
    elif c.users is not None:
        depts = select(EmployeeProfile.department_id).where(EmployeeProfile.user_id.in_(c.users or {-1}))
        desigs = select(EmployeeProfile.designation_id).where(EmployeeProfile.user_id.in_(c.users or {-1}))
        q = q.where(or_((ModuleAssignment.target_type == "user") & ModuleAssignment.target_id.in_(c.users or {-1}),
                        (ModuleAssignment.target_type == "department") & ModuleAssignment.target_id.in_(depts),
                        (ModuleAssignment.target_type == "designation") & ModuleAssignment.target_id.in_(desigs)))
    rows = list(c.db.execute(c.window(q, ModuleAssignment.created_at, ModuleAssignment.id)))
    names = _target_names(c.db, [a for a, _ in rows])
    out = []
    for a, m in rows:
        if c.employee:
            out.append(_item("module_assigned", a.created_at, a.id, f"Module assigned: {m.name}",
                             f"/my/learning/{m.id}", c.cu.id))
        else:
            out.append(_item("module_assigned", a.created_at, a.id, f"{m.name} assigned to {names.get(a.id) or '—'}",
                             f"/admin/assess/modules/{m.id}", a.target_id if a.target_type == "user" else None))
    return out


def _target_names(db: Session, rows: list[ModuleAssignment]) -> dict[int, str]:
    out = {}
    for model, kind, label in ((User, "user", "full_name"), (Department, "department", "name"),
                               (Designation, "designation", "name")):
        ids = {a.target_id for a in rows if a.target_type == kind}
        if ids:
            names = {o.id: getattr(o, label) for o in db.scalars(select(model).where(model.id.in_(ids)))}
            out.update({a.id: names.get(a.target_id) for a in rows if a.target_type == kind})
    return out


def _materials(c: Ctx):
    at = func.coalesce(LearningMaterial.processed_at, LearningMaterial.created_at)
    q = select(LearningMaterial, WorkModule).join(WorkModule, WorkModule.id == LearningMaterial.module_id) \
        .where(LearningMaterial.status == "ready")
    if c.module_id:
        q = q.where(LearningMaterial.module_id == c.module_id)
    if c.employee:
        from ..learning_modules.learning import assigned_module_ids
        q = q.where(WorkModule.status == "active",
                    LearningMaterial.module_id.in_(assigned_module_ids(c.db, c.cu.id) or {-1}))
    elif not c.org_wide:
        return []  # files are not about a person; only organisation-wide viewers see them in the feed
    rows = c.db.execute(c.window(q.add_columns(at.label("at")), at, LearningMaterial.id))
    link = (lambda m: f"/my/learning/{m.id}") if c.employee else (lambda m: f"/admin/assess/modules/{m.id}")
    return [_item("material_updated", t, x.id, f"New material in {m.name}: {x.title}", link(m)) for x, m, t in rows]


def _progress(c: Ctx):
    out = []
    for kind, col, verb in (("module_started", LearningProgress.started_at, "Started reading"),
                            ("module_completed", LearningProgress.completed_at, "Completed"),
                            ("module_passed", LearningProgress.passed_at, "Passed the assessment for")):
        q = select(LearningProgress, WorkModule).join(WorkModule, WorkModule.id == LearningProgress.module_id)
        q = c.people(q.where(LearningProgress.user_id == c.cu.id) if c.employee else q, LearningProgress.user_id)
        if c.module_id:
            q = q.where(LearningProgress.module_id == c.module_id)
        for p, m in c.db.execute(c.window(q, col, LearningProgress.id)):
            link = f"/my/learning/{m.id}" if c.employee else f"/admin/assess/modules/{m.id}"
            out.append(_item(kind, getattr(p, col.key), p.id, f"{verb} {m.name}", link, p.user_id))
    return out


def _assessment_filter(c: Ctx, q):
    return q.where(AssessmentInstance.assessment_id == c.assessment_id) if c.assessment_id else q


def _scheduled(c: Ctx):
    from ..examinations.service import instance_published
    at = func.coalesce(AssessmentInstance.published_at, AssessmentInstance.publish_at, AssessmentInstance.created_at)
    q = select(AssessmentInstance, Assessment, at.label("at")).join(
        Assessment, Assessment.id == AssessmentInstance.assessment_id).where(AssessmentInstance.status != "cancelled")
    q = _assessment_filter(c, q)
    if c.employee:
        q = q.where(AssessmentInstance.id.in_(select(AssessmentAssignment.instance_id).where(
            AssessmentAssignment.user_id == c.cu.id, AssessmentAssignment.status != "cancelled")))
    elif c.users is not None:
        q = q.where(AssessmentInstance.id.in_(select(AssessmentAssignment.instance_id).where(
            AssessmentAssignment.user_id.in_(c.users or {-1}))))
    now = clock.now()
    out = []
    for inst, a, t in c.db.execute(c.window(q, at, AssessmentInstance.id)):
        if c.employee and not instance_published(inst, now):
            continue
        link = "/my/exams" if c.employee else f"/admin/instances/{inst.id}"
        out.append(_item("assessment_scheduled", t, inst.id, f"Assessment scheduled: {a.name}", link,
                         c.cu.id if c.employee else None, subtitle=f"Opens {iso(inst.opens_at)}"))
    return out


def _attempts(c: Ctx):
    out = []
    base = select(Attempt, Assessment).join(AssessmentInstance, AssessmentInstance.id == Attempt.instance_id) \
        .join(Assessment, Assessment.id == AssessmentInstance.assessment_id)
    base = _assessment_filter(c, base)
    base = base.where(Attempt.user_id == c.cu.id) if c.employee else c.people(base, Attempt.user_id)
    specs = (("attempt_started", Attempt.started_at, None, "Started"),
             ("attempt_submitted", Attempt.submitted_at,
              or_(Attempt.submit_reason.is_(None), Attempt.submit_reason != "violation"), "Submitted"),
             ("auto_submitted", Attempt.submitted_at, Attempt.submit_reason == "violation",
              "Submitted automatically by a security rule:"))
    for kind, col, cond, verb in specs:
        q = base if cond is None else base.where(cond)
        for att, a in c.db.execute(c.window(q, col, Attempt.id)):
            link = "/my/progress" if c.employee else f"/admin/attempts/{att.id}"
            out.append(_item(kind, getattr(att, col.key), att.id, f"{verb} {a.name}", link, att.user_id))
    return out


def _release_time(att: Attempt, inst: AssessmentInstance, res: EvaluationResult) -> datetime | None:
    from ..evaluation.service import merged_settings
    policy = merged_settings(att.settings).get("result_policy")
    if policy == "after_close":
        return max(clock.aware(inst.closes_at), clock.aware(res.evaluated_at))
    if policy == "manual":
        return inst.results_released_at
    return res.evaluated_at


def _results(c: Ctx):
    from ..evaluation.service import result_visible
    out = []
    q = select(EvaluationResult, Attempt, AssessmentInstance, Assessment) \
        .join(Attempt, Attempt.id == EvaluationResult.attempt_id) \
        .join(AssessmentInstance, AssessmentInstance.id == Attempt.instance_id) \
        .join(Assessment, Assessment.id == AssessmentInstance.assessment_id)
    q = _assessment_filter(c, q)
    q = q.where(Attempt.user_id == c.cu.id) if c.employee else c.people(q, Attempt.user_id)
    # An employee sees a result when it is released, which can be long after it was evaluated: the newest releases are
    # only known once all of that person's results are looked at. The caller sorts and pages them.
    q = q.order_by(EvaluationResult.id.desc()).limit(OWN_RESULTS) if c.employee else \
        c.window(q, EvaluationResult.evaluated_at, EvaluationResult.id).limit(c.limit * 2 + 20)
    for res, att, inst, a in c.db.execute(q):
        if c.employee and not result_visible(att, inst):
            continue
        at = _release_time(att, inst, res) if c.employee else res.evaluated_at
        if at is None or (c.start and clock.aware(at) < c.start) or (c.end and clock.aware(at) >= c.end):
            continue
        link = f"/my/results/{att.id}" if c.employee else f"/admin/attempts/{att.id}"
        out.append(_item("result_published", at, res.id, f"Result: {a.name} — {round(res.percentage, 1)}%", link,
                         att.user_id, subtitle="Passed" if res.passed else "Not passed"))
        if res.review_status == "adjusted" and res.updated_at:
            out.append(_item("score_updated", res.updated_at, res.id, f"Score updated after review: {a.name}", link,
                             att.user_id))
    return out


def _feedback(c: Ctx):
    q = select(MonthlyPerformanceReview, PerformanceReviewCycle).join(
        PerformanceReviewCycle, PerformanceReviewCycle.id == MonthlyPerformanceReview.cycle_id)
    q = q.where(MonthlyPerformanceReview.user_id == c.cu.id) if c.employee else \
        c.people(q, MonthlyPerformanceReview.user_id)
    rows = c.db.execute(c.window(q, MonthlyPerformanceReview.published_at, MonthlyPerformanceReview.id))
    return [_item("feedback", r.published_at, r.id, f"Monthly review published: {cy.period_month}",
                  f"/my/performance/{r.id}" if c.employee else f"/admin/performance/reviews/{r.id}", r.user_id)
            for r, cy in rows]


def _incident_notes(c: Ctx):
    if c.employee or not c.cu.has("integrity.view"):
        return []
    from ..integrity.scope import build
    sc = build(c.db, c.cu)
    q = select(IncidentNote, ProctoringEvent, Attempt).join(ProctoringEvent, ProctoringEvent.id == IncidentNote.event_id) \
        .outerjoin(Attempt, Attempt.id == ProctoringEvent.attempt_id)
    if (clause := sc.event_clause()) is not None:
        q = q.where(clause)
    q = c.people(q, func.coalesce(Attempt.user_id, ProctoringEvent.user_id))
    if c.assessment_id:
        q = q.where(Attempt.instance_id.in_(select(AssessmentInstance.id).where(
            AssessmentInstance.assessment_id == c.assessment_id)))
    return [_item("incident_note", n.at, n.id, "Reviewer note on a flagged event", f"/admin/security/incidents/{ev.id}",
                  att.user_id if att else ev.user_id) for n, ev, att in c.db.execute(c.window(q, IncidentNote.at, IncidentNote.id))]


SOURCES = {
    "module_assigned": _module_assigned, "material_updated": _materials, "module_progress": _progress,
    "assessment_scheduled": _scheduled, "attempts": _attempts, "results": _results, "feedback": _feedback,
    "incident_note": _incident_notes,
}
SOURCE_KINDS = {
    "module_assigned": {"module_assigned"}, "material_updated": {"material_updated"},
    "module_progress": {"module_started", "module_completed", "module_passed"},
    "assessment_scheduled": {"assessment_scheduled"},
    "attempts": {"attempt_started", "attempt_submitted", "auto_submitted"},
    "results": {"result_published", "score_updated"}, "feedback": {"feedback"}, "incident_note": {"incident_note"},
}


def _kinds(kind: str | None, module_id: int | None, assessment_id: int | None) -> set[str]:
    wanted = set(KINDS)
    if kind:
        asked = {k.strip() for k in kind.split(",") if k.strip()}
        if bad := asked - set(KINDS):
            raise HTTPException(422, f"Unknown activity kind: {', '.join(sorted(bad))}")
        wanted &= asked
    if module_id:
        wanted &= set(MODULE_KINDS)
    if assessment_id:
        wanted &= set(ASSESSMENT_KINDS) | {"incident_note"}
    return wanted


def _run(c: Ctx, wanted: set[str], page: int, page_size: int) -> dict:
    items = []
    for name, fn in SOURCES.items():
        if SOURCE_KINDS[name] & wanted:
            items += [i for i in fn(c) if i["kind"] in wanted]
    items.sort(key=lambda i: (-i["_ts"].timestamp(), i["kind"], -i["_rid"]))
    off = (page - 1) * page_size
    chunk = items[off:off + page_size]
    for i in chunk:
        i.pop("_ts"), i.pop("_rid")
    return {"items": chunk, "page": page, "page_size": page_size, "has_more": len(items) > off + page_size}


MAX_FEED_ROWS = 2000  # deepest row a feed page may reach (page * page_size)


def _paging(page: int | None, page_size: int | None) -> tuple[int, int]:
    page = max(1, int(page or 1))
    size = max(1, min(int(page_size or 20), MAX_PAGE_SIZE))
    return min(page, max(1, MAX_FEED_ROWS // size)), size


def my_activity(db: Session, cu: CurrentUser, kind: str | None = None, start: str | None = None,
                end: str | None = None, page: int | None = None, page_size: int | None = None) -> dict:
    page, size = _paging(page, page_size)
    s, e = local_range(db, start, end)
    c = Ctx(db, cu, True, {cu.id}, s, e, None, None, page * size + 1, False)
    return _run(c, _kinds(kind, None, None) - {"incident_note"}, page, size)


def org_activity(db: Session, cu: CurrentUser, start: str | None = None, end: str | None = None,
                 department_id: int | None = None, designation_id: int | None = None, user_id: int | None = None,
                 module_id: int | None = None, assessment_id: int | None = None, kind: str | None = None,
                 page: int | None = None, page_size: int | None = None) -> dict:
    page, size = _paging(page, page_size)
    s, e = local_range(db, start, end)
    users = people_filter(db, cu, department_id, designation_id, user_id,
                          view_perm(cu, ("reports.view", "employees.view", "integrity.view")))
    org_wide = users is None
    c = Ctx(db, cu, False, users, s, e, module_id, assessment_id, page * size + 1, org_wide)
    return _run(c, _kinds(kind, module_id, assessment_id), page, size)


def view_perm(cu: CurrentUser, perms: tuple[str, ...]) -> str:
    """The permission a view is scoped by: the first of the endpoint's accepted permissions the caller holds, so a
    role that reaches the view through another permission gets that permission's scope (never a narrower or wider
    one by accident)."""
    return next((p for p in perms if cu.has(p)), perms[0])


def people_filter(db: Session, cu: CurrentUser, department_id: int | None, designation_id: int | None,
                  user_id: int | None, perm: str = "reports.view") -> set[int] | None:
    """The people a scoped view covers: the caller's scope narrowed by the filters. None = everyone. A filter that
    points outside the caller's scope is refused (403), never answered with data."""
    scope = scoped_user_ids(db, cu, perm)
    if user_id is not None and scope is not None and user_id not in scope:
        raise HTTPException(403, "This employee is outside your authorised scope")
    users = scope
    if department_id or designation_id:
        q = select(EmployeeProfile.user_id)
        if department_id:
            q = q.where(EmployeeProfile.department_id == department_id)
        if designation_id:
            q = q.where(EmployeeProfile.designation_id == designation_id)
        chosen = set(db.scalars(q))
        if scope is not None and department_id and chosen and not (chosen & scope):
            raise HTTPException(403, "This department is outside your authorised scope")
        users = chosen if users is None else users & chosen
    if user_id is not None:
        users = {user_id} if users is None else users & {user_id}
    return users

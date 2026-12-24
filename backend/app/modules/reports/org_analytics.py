"""Organisation analytics for the admin dashboard (design 2026-12-07 dashboards). One response feeds every chart so
all of them use the same filters and the same scope. Scope is applied first (people the caller may see); filters
only ever narrow it; a filter outside the scope is refused by `activity.people_filter`.

Results counted: evaluated attempts submitted in the date range (all of them — this is the managers' view, not the
employee's). Percentages exclude results with no maximum. Per-skill data comes from `per_skill` over at most
RESULT_CAP results."""
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, Attempt, Department, EmployeeProfile,
                       EvaluationResult, LearningProgress, ModuleAssignment, ProctoringEvent, ReviewQueueItem, Skill,
                       User, WorkModule)
from .activity import people_filter, view_perm
from .personal import DEFAULT_TARGET, local_range, month_of, tz

RESULT_CAP = 5000
TOP_N = 5
MODULE_CAP = 30


def _mean(v: list[float]) -> float | None:
    return round(sum(v) / len(v), 1) if v else None


def _default_range(db: Session, start: str | None, end: str | None) -> tuple[str, str]:
    """Without dates: the last six months up to today (organisation time)."""
    today = clock.now().astimezone(tz(db)).date()
    if not end:
        end = today.isoformat()
    if not start:
        first = today.replace(day=1)
        for _ in range(5):
            first = (first - timedelta(days=1)).replace(day=1)
        start = first.isoformat()
    return start, end


def _assessment_ids_for_module(db: Session, module_id: int) -> set[int]:
    ids = set()
    for a in db.scalars(select(Assessment)):
        if module_id in [int(x) for x in ((a.settings or {}).get("module_ids") or []) if str(x).isdigit()]:
            ids.add(a.id)
    return ids


def analytics(db: Session, cu: CurrentUser, start: str | None = None, end: str | None = None,
              department_id: int | None = None, designation_id: int | None = None, user_id: int | None = None,
              module_id: int | None = None, assessment_id: int | None = None) -> dict:
    from ..evaluation.service import merged_settings
    perm = view_perm(cu, ("reports.view", "employees.view", "assessments.manage"))
    users = people_filter(db, cu, department_id, designation_id, user_id, perm)
    from ...core.permissions import scoped_user_ids
    scoped = scoped_user_ids(db, cu, perm) is not None
    start, end = _default_range(db, start, end)
    s, e = local_range(db, start, end)
    module_learners: set[int] | None = None
    assessments: set[int] | None = None
    if module_id:
        from ..learning_modules.learning import learner_query
        m = db.get(WorkModule, module_id)
        module_learners = set(db.scalars(learner_query(db, m).with_only_columns(User.id))) if m else set()
        assessments = _assessment_ids_for_module(db, module_id)
        users = module_learners if users is None else users & module_learners
    if assessment_id:
        assessments = {assessment_id} if assessments is None else assessments & {assessment_id}

    def people(q, col):
        # Employees only: a recruitment candidate has an account and results, but no employee profile.
        return q.where(col.in_(select(EmployeeProfile.user_id) if users is None else users or {-1}))

    def exams(q):
        return q if assessments is None else q.where(AssessmentInstance.assessment_id.in_(assessments or {-1}))

    # ------------------------------------------------------------ results in range
    rq = (select(EvaluationResult, Attempt, EmployeeProfile.department_id)
          .join(Attempt, Attempt.id == EvaluationResult.attempt_id)
          .join(AssessmentInstance, AssessmentInstance.id == Attempt.instance_id)
          .outerjoin(EmployeeProfile, EmployeeProfile.user_id == Attempt.user_id)
          .where(Attempt.status == "evaluated", Attempt.submitted_at >= s, Attempt.submitted_at < e,
                 EvaluationResult.max_score > 0))
    rows = list(db.execute(exams(people(rq, Attempt.user_id))
                           .order_by(Attempt.submitted_at.desc()).limit(RESULT_CAP)))
    pcts = [r.percentage for r, _, _ in rows]
    passed = sum(1 for r, _, _ in rows if r.passed)
    targets = [float(merged_settings(a.settings).get("pass_percentage") or DEFAULT_TARGET) for _, a, _ in rows]

    by_month: dict[str, list] = defaultdict(list)
    by_dept: dict[int | None, list] = defaultdict(list)
    by_user: dict[int, list] = defaultdict(list)
    by_skill: dict[int, list] = defaultdict(list)
    by_day: dict[str, int] = defaultdict(int)
    for r, a, dept in rows:
        by_month[month_of(db, a.submitted_at)].append(r)
        by_dept[dept].append(r)
        by_user[a.user_id].append(r.percentage)
        by_day[clock.aware(a.submitted_at).astimezone(tz(db)).date().isoformat()] += 1
        for key, v in (r.per_skill or {}).items():
            if str(key).isdigit() and isinstance(v, dict) and v.get("percentage") is not None:
                by_skill[int(key)].append(float(v["percentage"]))

    trend = [{"month": mth, "average_percent": _mean([r.percentage for r in rs]),
              "pass_percent": round(sum(1 for r in rs if r.passed) * 100 / len(rs), 1), "attempts": len(rs)}
             for mth, rs in sorted(by_month.items())]
    dept_names = dict(db.execute(select(Department.id, Department.name).where(
        Department.id.in_([d for d in by_dept if d] or [-1]))).all())
    departments = sorted(({"id": d, "name": dept_names.get(d, "No department"),
                           "average_percent": _mean([r.percentage for r in rs]), "attempts": len(rs),
                           "pass_rate": round(sum(1 for r in rs if r.passed) * 100 / len(rs), 1)}
                          for d, rs in by_dept.items()), key=lambda x: (-(x["average_percent"] or 0), x["name"]))
    user_names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(list(by_user) or [-1]))).all())
    ranked = sorted(({"user_id": u, "name": user_names.get(u), "average_percent": _mean(v), "attempts": len(v)}
                     for u, v in by_user.items()), key=lambda x: (-x["average_percent"], x["name"] or ""))
    # The two lists never overlap: "top" takes at most the better half, "needs improvement" the lowest of the rest.
    top = ranked[:min(TOP_N, (len(ranked) + 1) // 2)]
    rest = ranked[len(top):]
    needs = sorted(rest, key=lambda x: (x["average_percent"], x["name"] or ""))[:TOP_N]
    skill_names = dict(db.execute(select(Skill.id, Skill.name).where(Skill.id.in_(list(by_skill) or [-1]))).all())
    skills = sorted(({"skill_id": k, "skill": skill_names[k], "average_percent": _mean(v), "results": len(v)}
                     for k, v in by_skill.items() if k in skill_names), key=lambda x: (-x["average_percent"], x["skill"]))

    # ------------------------------------------------------------ participation (invited vs attempted)
    pq = (select(AssessmentAssignment, AssessmentInstance.opens_at)
          .join(AssessmentInstance, AssessmentInstance.id == AssessmentAssignment.instance_id)
          .where(AssessmentInstance.opens_at >= s, AssessmentInstance.opens_at < e,
                 AssessmentInstance.status != "cancelled", AssessmentAssignment.status != "cancelled"))
    part: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    asg_rows = list(db.execute(exams(people(pq, AssessmentAssignment.user_id)).limit(RESULT_CAP * 2)))
    attempted = set(db.scalars(select(Attempt.assignment_id).where(
        Attempt.assignment_id.in_([x.id for x, _ in asg_rows] or [-1]), Attempt.status != "in_progress")))
    for asg, opens in asg_rows:
        b = part[month_of(db, opens)]
        b[0] += 1
        b[1] += asg.id in attempted
    participation = [{"month": k, "invited": i, "attempted": t, "rate": round(t * 100 / i, 1) if i else None}
                     for k, (i, t) in sorted(part.items())]

    # ------------------------------------------------------------ modules
    from ..learning_modules.learning import learner_query
    mq = select(WorkModule).where(WorkModule.status == "active")
    if module_id:
        mq = mq.where(WorkModule.id == module_id)
    else:
        mq = mq.where(WorkModule.id.in_(select(ModuleAssignment.module_id).where(ModuleAssignment.removed_at.is_(None))))
    modules = []
    for m in db.scalars(mq.order_by(WorkModule.name).limit(MODULE_CAP)):
        learners = set(db.scalars(learner_query(db, m).with_only_columns(User.id)))
        if users is not None:
            learners &= users
        if not learners:
            continue
        done = db.scalar(select(func.count()).select_from(LearningProgress).where(
            LearningProgress.module_id == m.id, LearningProgress.user_id.in_(learners),
            LearningProgress.status == "completed")) or 0
        modules.append({"module_id": m.id, "name": m.name, "assigned": len(learners), "completed": done,
                        "rate": round(done * 100 / len(learners), 1)})

    # ------------------------------------------------------------ KPIs
    # Current employees only: people who left (deactivated), were rejected or were deleted are not counted.
    uq = select(func.count()).select_from(User).where(User.status.notin_(("deleted", "inactive", "rejected", "candidate")))
    if users is not None:
        uq = uq.where(User.id.in_(users or {-1}))
    if module_learners is not None:
        uq = uq.where(User.id.in_(module_learners or {-1}))
    employees = db.scalar(uq) or 0
    active = db.scalar(uq.where(User.status == "active")) or 0
    if users is None and not module_id:
        dept_count = db.scalar(select(func.count()).select_from(Department)) or 0
    else:
        dept_count = len(set(db.scalars(select(EmployeeProfile.department_id).where(
            EmployeeProfile.user_id.in_((users if users is not None else module_learners) or {-1}),
            EmployeeProfile.department_id.is_not(None)))))
    sched_q = select(func.count(func.distinct(AssessmentInstance.id))).select_from(AssessmentInstance).where(
        AssessmentInstance.opens_at >= s, AssessmentInstance.opens_at < e, AssessmentInstance.status != "cancelled")
    if users is not None:
        sched_q = sched_q.where(AssessmentInstance.id.in_(select(AssessmentAssignment.instance_id).where(
            AssessmentAssignment.user_id.in_(users or {-1}))))
    else:
        from ..assessments.service import recruitment_ids
        sched_q = sched_q.where(AssessmentInstance.assessment_id.not_in(recruitment_ids()))
    scheduled = db.scalar(exams(sched_q)) or 0
    rev_q = select(func.count()).select_from(ReviewQueueItem).where(ReviewQueueItem.status == "open")
    if users is not None:
        rev_q = rev_q.where(ReviewQueueItem.attempt_id.in_(select(Attempt.id).where(Attempt.user_id.in_(users or {-1}))))
    new_flags = _new_flags(db, cu, users, s, e) if cu.has("integrity.view") else None

    return {
        "scope": "team" if scoped else "organization",
        "filters": {"start": start, "end": end, "department_id": department_id, "designation_id": designation_id,
                    "user_id": user_id, "module_id": module_id, "assessment_id": assessment_id},
        "kpis": {"employees": employees, "active_employees": active, "departments": dept_count,
                 "modules": len(modules) if (module_id or users is not None) else (db.scalar(
                     select(func.count()).select_from(WorkModule).where(WorkModule.status == "active")) or 0),
                 "scheduled": scheduled, "completed": len(rows), "average_percent": _mean(pcts),
                 "pending_reviews": db.scalar(rev_q) or 0, "new_flags": new_flags},
        "trend": trend, "departments": departments, "employees": {"top": top, "needs_improvement": needs},
        "participation": participation, "pass_fail": {"passed": passed, "failed": len(rows) - passed},
        "modules": modules, "skills": skills,
        "heatmap": [{"date": d, "count": n} for d, n in sorted(by_day.items())],
        "target_percent": _mean(targets) if targets else DEFAULT_TARGET,
    }


def _new_flags(db: Session, cu: CurrentUser, users: set[int] | None, s, e) -> int:
    from ..integrity import engine
    from ..integrity.scope import build
    from ..integrity.stages import queue_assigned_attempts
    q = (select(ProctoringEvent).outerjoin(Attempt, Attempt.id == ProctoringEvent.attempt_id)
         .where(*engine.incident_filter(), ProctoringEvent.at >= s, ProctoringEvent.at < e,
                or_(ProctoringEvent.review_status.is_(None), ProctoringEvent.review_status == "pending"),
                ProctoringEvent.assigned_to.is_(None)))
    if (clause := build(db, cu).event_clause()) is not None:
        q = q.where(clause)
    if users is not None:
        q = q.where(func.coalesce(Attempt.user_id, ProctoringEvent.user_id).in_(users or {-1}))
    events = list(db.scalars(q.limit(20000)))
    queued = queue_assigned_attempts(db, {x.attempt_id for x in events})
    return sum(1 for x in events if x.attempt_id not in queued)

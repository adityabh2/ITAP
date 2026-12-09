"""Module assessments feed module progress and monthly history.

An exam whose settings carry `module_ids` is a module assessment: each evaluated attempt records the score on the
person's progress for those modules ("Passed" when it passes; failing leaves learning as it was). One snapshot per
person, module and month keeps the history; past months are never rewritten."""
import logging
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentInstance, AssessmentVersion, Attempt, Department, EmployeeProfile,
                       EvaluationResult, LearningMaterial, LearningProgress, LearningSnapshot, User, WorkModule)
from ...utils import iso
from .reading import summary

log = logging.getLogger(__name__)


def this_month(db: Session) -> str:
    from ..module_exams.service import org_tz
    return clock.now().astimezone(ZoneInfo(org_tz(db))).strftime("%Y-%m")


def exam_module_ids(db: Session, attempt: Attempt) -> list[int]:
    inst = db.get(AssessmentInstance, attempt.instance_id)
    if inst is None:
        return []
    ids: list[int] = []
    for settings in ((db.get(Assessment, inst.assessment_id).settings if inst.assessment_id else None),
                     (db.get(AssessmentVersion, inst.version_id).settings if inst.version_id else None),
                     attempt.settings):
        ids += [int(i) for i in (settings or {}).get("module_ids") or [] if str(i).isdigit()]
    return list(dict.fromkeys(ids))


def _materials(db: Session, mid: int) -> list[LearningMaterial]:
    return list(db.scalars(select(LearningMaterial).where(LearningMaterial.module_id == mid)))


def _snapshot(db: Session, m: WorkModule, p: LearningProgress, month: str, mats: list[LearningMaterial],
              score: float | None = None, known: dict | None = None) -> tuple[LearningSnapshot, bool]:
    if known is not None:  # this month's rows, loaded once by monthly_snapshots
        s = known.get((p.user_id, m.id))
    else:
        s = db.scalar(select(LearningSnapshot).where(LearningSnapshot.user_id == p.user_id,
                                                     LearningSnapshot.module_id == m.id,
                                                     LearningSnapshot.month == month))
    created = s is None
    if created:
        s = LearningSnapshot(user_id=p.user_id, module_id=m.id, month=month, learning_percent=0, passed=False)
        db.add(s)
    s.learning_percent = summary(m, p, mats)["percent"]
    s.passed = bool(s.passed or p.passed_at)
    if score is not None:
        s.best_score = max(s.best_score or 0.0, float(score))
    return s, created


def _record(db: Session, attempt: Attempt, result: EvaluationResult) -> None:
    now, month = clock.now(), this_month(db)
    for mid in exam_module_ids(db, attempt):
        m = db.get(WorkModule, mid)
        if m is None:
            continue
        p = db.scalar(select(LearningProgress).where(LearningProgress.module_id == mid,
                                                     LearningProgress.user_id == attempt.user_id))
        if p is None:
            p = LearningProgress(module_id=mid, user_id=attempt.user_id, status="not_started", viewed_material_ids=[])
            db.add(p)
        p.assessment = {"attempt_id": attempt.id, "percent": result.percentage, "passed": bool(result.passed),
                        "at": iso(now)}
        if result.passed:
            p.passed_at = p.passed_at or now
            if p.status != "completed":
                p.status, p.completed_at = "completed", now
                p.started_at = p.started_at or now
        db.flush()
        _snapshot(db, m, p, month, _materials(db, mid), result.percentage)


def record_result(db: Session, attempt: Attempt, result: EvaluationResult) -> None:
    """Called inside evaluation. A failure here is logged and rolled back alone; it never blocks the result."""
    try:
        with db.begin_nested():
            _record(db, attempt, result)
    except Exception:  # noqa: BLE001
        log.exception("recording module outcome for attempt %s failed", attempt.id)


def monthly_snapshots(db: Session) -> int:
    """Worker job: keep this month's snapshot of every active learner's progress current. Rows of past months are
    never touched. Returns how many new rows were written."""
    month, created = this_month(db), 0
    rows = db.execute(select(LearningProgress, WorkModule)
                      .join(WorkModule, WorkModule.id == LearningProgress.module_id)
                      .join(User, User.id == LearningProgress.user_id)
                      .where(WorkModule.status == "active", User.status == "active"))
    mats: dict[int, list[LearningMaterial]] = {}
    known = {(s.user_id, s.module_id): s
             for s in db.scalars(select(LearningSnapshot).where(LearningSnapshot.month == month))}
    for p, m in rows:
        if m.id not in mats:
            mats[m.id] = _materials(db, m.id)
        created += _snapshot(db, m, p, month, mats[m.id], known=known)[1]
    db.commit()
    return created


# ---------------------------------------------------------------- views

def module_progress(db: Session, cu: CurrentUser, mid: int) -> dict:
    """Per person (learning %, topics, last score, passed) and per department (people, average learning, pass
    rate) for everyone the module is assigned to now."""
    from .learning import learners
    from .service import module_for_manager
    m = module_for_manager(db, cu, mid)
    mats = _materials(db, m.id)
    from ...core.permissions import scoped_user_ids
    from .service import PERM
    uids = list(learners(db, m))
    scope = scoped_user_ids(db, cu, PERM)
    if scope is not None:
        uids = [u for u in uids if u in scope or u == cu.id]
    prog = {p.user_id: p for p in db.scalars(select(LearningProgress).where(LearningProgress.module_id == m.id,
                                                                            LearningProgress.user_id.in_(uids or [-1])))}
    people, depts = [], {}
    for u, dept in db.execute(select(User, Department).outerjoin(EmployeeProfile, EmployeeProfile.user_id == User.id)
                              .outerjoin(Department, Department.id == EmployeeProfile.department_id)
                              .where(User.id.in_(uids or [-1])).order_by(User.full_name)):
        p = prog.get(u.id)
        s = summary(m, p, mats)
        passed = bool(p and p.passed_at)
        people.append({"user_id": u.id, "name": u.full_name, "department": dept.name if dept else None,
                       "learning_percent": s["percent"], "topics_done": s["topics_done"],
                       "topics_total": s["topics_total"],
                       "last_score": (p.assessment or {}).get("percent") if p else None, "passed": passed})
        d = depts.setdefault(dept.name if dept else "No department", [])
        d.append((s["percent"], passed))
    return {"module_id": m.id, "people": people, "departments": [
        {"department": name, "people": len(v), "avg_learning": round(sum(x for x, _ in v) / len(v), 1),
         "pass_rate": round(sum(1 for _, ok in v if ok) * 100 / len(v), 1)} for name, v in sorted(depts.items())]}


def my_history(db: Session, cu: CurrentUser, mid: int) -> list[dict]:
    from .reading import _module_for_learner
    m = _module_for_learner(db, cu, mid)
    rows = db.scalars(select(LearningSnapshot).where(LearningSnapshot.user_id == cu.id, LearningSnapshot.module_id == m.id)
                      .order_by(LearningSnapshot.month))
    return [{"month": s.month, "learning_percent": s.learning_percent, "best_score": s.best_score, "passed": s.passed}
            for s in rows]

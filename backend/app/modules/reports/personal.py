"""A person's own performance: marks per assessment, skills over time, monthly results, a summary and simple flag
notices (design 2026-12-07 dashboards). Built per user id so the employee dashboard (`for_employee=True`: only results
the employee may see) and the admin employee profile (all evaluated results) share one calculation."""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import clock
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, Attempt, EvaluationResult,
                       LearningProgress, ProctoringEvent, Skill)
from ...utils import iso

EMPLOYEE_CAP = 500  # newest attempts considered for an employee's charts
DEFAULT_TARGET = 70.0


# ---------------------------------------------------------------- dates in the organisation's time zone

def tz(db: Session) -> ZoneInfo:
    """The organisation's time zone, looked up once per database session (one request) and reused."""
    cached = db.info.get("_org_tz")
    if cached is None:
        from ..module_exams.service import org_tz
        cached = db.info["_org_tz"] = ZoneInfo(org_tz(db))
    return cached


def _day(value: str, name: str) -> date:
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        raise HTTPException(422, f"{name} must be a date (YYYY-MM-DD)")


def local_range(db: Session, start: str | None, end: str | None) -> tuple[datetime | None, datetime | None]:
    """Whole local days: start at 00:00 and end at 24:00 in the organisation's time zone, as UTC."""
    z = tz(db)
    s = datetime.combine(_day(start, "start"), time.min, z).astimezone(timezone.utc) if start else None
    e = datetime.combine(_day(end, "end") + timedelta(days=1), time.min, z).astimezone(timezone.utc) if end else None
    if s and e and s >= e:
        raise HTTPException(422, "start must be on or before end")
    return s, e


def month_of(db: Session, at: datetime) -> str:
    return clock.aware(at).astimezone(tz(db)).strftime("%Y-%m")


# ---------------------------------------------------------------- results

def result_rows(db: Session, user_id: int, start: datetime | None = None, end: datetime | None = None,
                for_employee: bool = True, cap: int = EMPLOYEE_CAP) -> list[dict]:
    """Evaluated attempts of one person, oldest first. Hidden results are left out for the employee; results with
    no maximum (0 marks) are skipped everywhere."""
    from ..evaluation.service import merged_settings, result_visible
    q = (select(Attempt, AssessmentInstance, Assessment, EvaluationResult)
         .join(AssessmentInstance, AssessmentInstance.id == Attempt.instance_id)
         .join(Assessment, Assessment.id == AssessmentInstance.assessment_id)
         .join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
         .where(Attempt.user_id == user_id, Attempt.status == "evaluated", Attempt.submitted_at.is_not(None)))
    if start:
        q = q.where(Attempt.submitted_at >= start)
    if end:
        q = q.where(Attempt.submitted_at < end)
    rows = []
    for att, inst, a, res in db.execute(q.order_by(Attempt.submitted_at.desc(), Attempt.id.desc()).limit(cap)):
        if for_employee and not result_visible(att, inst):
            continue
        if not res.max_score or res.percentage is None:
            continue
        rows.append({"attempt": att, "assessment": a, "result": res,
                     "pass_percent": float(merged_settings(att.settings).get("pass_percentage") or DEFAULT_TARGET)})
    rows.reverse()
    return rows


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


def marks(db: Session, user_id: int, start: str | None = None, end: str | None = None,
          for_employee: bool = True) -> dict:
    s, e = local_range(db, start, end)
    rows = result_rows(db, user_id, s, e, for_employee)
    points = [{"attempt_id": r["attempt"].id, "assessment_id": r["assessment"].id, "assessment": r["assessment"].name,
               "at": iso(r["attempt"].submitted_at), "score": r["result"].score, "max_score": r["result"].max_score,
               "percent": r["result"].percentage, "passed": r["result"].passed, "pass_percent": r["pass_percent"]}
              for r in rows]
    pcts = [p["percent"] for p in points]
    change = None
    if len(pcts) >= 2:
        half = len(pcts) // 2
        change = round(_mean(pcts[-half:]) - _mean(pcts[:half]), 1)
    return {"points": points, "average": _mean(pcts), "best": max(pcts) if pcts else None, "change": change}


def skills(db: Session, user_id: int, start: str | None = None, end: str | None = None,
           for_employee: bool = True) -> list[dict]:
    s, e = local_range(db, start, end)
    seen: dict[int, list[tuple[str, float]]] = {}
    for r in result_rows(db, user_id, s, e, for_employee):
        month = month_of(db, r["attempt"].submitted_at)
        for key, v in (r["result"].per_skill or {}).items():
            if str(key).isdigit() and isinstance(v, dict) and v.get("percentage") is not None:
                seen.setdefault(int(key), []).append((month, float(v["percentage"])))
    names = dict(db.execute(select(Skill.id, Skill.name).where(Skill.id.in_(seen or [-1]))).all())
    out = []
    for sid, vals in seen.items():
        if sid not in names:
            continue
        by_month: dict[str, list[float]] = {}
        for m, v in vals:
            by_month.setdefault(m, []).append(v)
        first, latest = round(vals[0][1], 1), round(vals[-1][1], 1)
        out.append({"skill_id": sid, "skill": names[sid], "first": first, "latest": latest,
                    "change": round(latest - first, 1), "attempts": len(vals),
                    "series": [{"month": m, "percent": _mean(v)} for m, v in sorted(by_month.items())]})
    return sorted(out, key=lambda r: (-r["latest"], r["skill"]))


def _months_back(db: Session, n: int) -> list[str]:
    today = clock.now().astimezone(tz(db)).date().replace(day=1)
    out = []
    y, m = today.year, today.month
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out[::-1]


def monthly(db: Session, user_id: int, months: int = 6, for_employee: bool = True) -> list[dict]:
    months = max(1, min(int(months), 24))
    keys = _months_back(db, months)
    start, _ = local_range(db, f"{keys[0]}-01", None)
    buckets = {k: [0, 0] for k in keys}
    for r in result_rows(db, user_id, start, None, for_employee):
        b = buckets.get(month_of(db, r["attempt"].submitted_at))
        if b is not None:
            b[0] += 1
            b[1] += bool(r["result"].passed)
    return [{"month": k, "completed": c, "passed": p, "pass_rate": round(p * 100 / c, 1) if c else None}
            for k, (c, p) in buckets.items()]


def pending_assessments(db: Session, user_id: int) -> int:
    """Assigned, published and still open, with nothing submitted yet."""
    from ..examinations.service import instance_published
    now = clock.now()
    rows = db.execute(select(AssessmentAssignment, AssessmentInstance)
                      .join(AssessmentInstance, AssessmentInstance.id == AssessmentAssignment.instance_id)
                      .where(AssessmentAssignment.user_id == user_id,
                             AssessmentAssignment.status != "cancelled",
                             AssessmentInstance.status != "cancelled",
                             AssessmentInstance.closes_at > now).limit(500)).all()
    open_ids = [asg.id for asg, inst in rows if instance_published(inst, now)]
    done = set(db.scalars(select(Attempt.assignment_id).where(
        Attempt.assignment_id.in_(open_ids or [-1]), Attempt.status != "in_progress")))
    return sum(1 for i in open_ids if i not in done)


def summary(db: Session, user_id: int, for_employee: bool = True) -> dict:
    from ..learning_modules.learning import assigned_module_ids
    from ..skills.service import skill_matrix
    rows = result_rows(db, user_id, for_employee=for_employee)
    pcts = [r["result"].percentage for r in rows]
    scores = [r["result"].score for r in rows]
    mids = assigned_module_ids(db, user_id)
    completed = len(set(db.scalars(select(LearningProgress.module_id).where(
        LearningProgress.user_id == user_id, LearningProgress.module_id.in_(mids or [-1]),
        LearningProgress.status == "completed"))))
    matrix = skill_matrix(db, user_id, recommend=False)
    required = [r for r in matrix if r.get("required_level")]
    met = sum(1 for r in required if (r.get("gap") or 0) <= 0)
    return {"total_assessments": len(rows), "average_marks": round(sum(scores) / len(scores), 2) if scores else None,
            "average_percent": _mean(pcts), "highest_percent": max(pcts) if pcts else None,
            "passed": sum(1 for r in rows if r["result"].passed), "failed": sum(1 for r in rows if not r["result"].passed),
            "pending_assessments": pending_assessments(db, user_id), "completed_modules": completed,
            "total_modules": len(mids), "skill_progress": round(met * 100 / len(required)) if required else None}


# ---------------------------------------------------------------- simple flag notices

_ORDER = {"new": 0, "under_review": 1, "reviewed": 2, "resolved": 3}


def flag_notices(db: Session, user_id: int, limit: int = 50) -> list[dict]:
    """One line per attempt with recorded incidents (or an automatic submission by a security rule): how many
    events, the review stage and — once every event is reviewed — the outcome only. Never evidence, severity or
    notes."""
    from ..integrity import engine
    from ..integrity.stages import queue_assigned_attempts, stage_of
    events = list(db.scalars(select(ProctoringEvent).join(Attempt, Attempt.id == ProctoringEvent.attempt_id)
                             .where(Attempt.user_id == user_id, *engine.incident_filter())
                             .order_by(ProctoringEvent.at.desc()).limit(2000)))
    auto = list(db.scalars(select(Attempt).where(Attempt.user_id == user_id, Attempt.submit_reason == "violation")
                           .order_by(Attempt.submitted_at.desc()).limit(limit)))
    by_att: dict[int, list[ProctoringEvent]] = {}
    for ev in events:
        by_att.setdefault(ev.attempt_id, []).append(ev)
    att_ids = set(by_att) | {a.id for a in auto}
    if not att_ids:
        return []
    queued = queue_assigned_attempts(db, att_ids)
    info = {att.id: (att, a.name) for att, a in db.execute(
        select(Attempt, Assessment).join(AssessmentInstance, AssessmentInstance.id == Attempt.instance_id)
        .join(Assessment, Assessment.id == AssessmentInstance.assessment_id).where(Attempt.id.in_(att_ids)))}
    out = []
    for aid in att_ids:
        att, name = info[aid]
        evs = by_att.get(aid, [])
        stages = [stage_of(e, aid in queued) for e in evs]
        stage = min(stages, key=_ORDER.get) if stages else "reviewed"
        outcome = None
        if evs and all(st in ("reviewed", "resolved") for st in stages):
            outcome = ("Reviewed — a policy issue was confirmed" if any(e.review_status == "confirmed" for e in evs)
                       else "Reviewed — no action needed")
        at = max([clock.aware(e.at) for e in evs] + ([clock.aware(att.submitted_at)] if att.submitted_at else []))
        out.append({"attempt_id": aid, "assessment": name, "at": iso(at), "events": len(evs), "stage": stage,
                    "outcome_text": outcome, "auto_submitted": att.submit_reason == "violation"})
    return sorted(out, key=lambda r: r["at"], reverse=True)[:limit]

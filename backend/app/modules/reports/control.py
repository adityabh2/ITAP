"""The examination control centre: what runs now, what comes next and what waits for a decision.

Employees' examinations only; hiring has its own dashboard. Counts are made by the database. Integrity figures are None for people
who may not open incidents, never zero. Scores and trends come from the performance centre (section `summary` of /dashboard/home)."""
from datetime import datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import scoped_user_ids
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, AssessmentVersion, Attempt, Department, EmployeeProfile,
                       ProctoringEvent)
from ...utils import iso
from ..assessments.service import recruitment_ids
from ..integrity import engine
from ..integrity.scope import build
from .centre import today
from .personal import _day, tz

PERM = "assessments.manage"
SHOWN = 10
INTERRUPTIONS = ("camera_lost", "microphone_lost", "network_lost", "permission_revoked", "camera_obstructed", "heartbeat_lost")


def _span(db: Session, start: str | None, end: str | None):
    """The chosen days in the organisation's time zone, as two moments."""
    e = _day(end, "end") if end else today(db)
    s = _day(start, "start") if start else e - timedelta(days=29)
    if s > e:
        raise HTTPException(422, "start must be on or before end")
    zone = tz(db)
    return datetime.combine(s, time.min, tzinfo=zone), datetime.combine(e + timedelta(days=1), time.min, tzinfo=zone)


def control(db: Session, cu: CurrentUser, start: str | None = None, end: str | None = None, department_id: int | None = None) -> dict:
    now = clock.now()
    since, until = _span(db, start, end)
    scope = scoped_user_ids(db, cu, PERM)

    def people(q, col):
        if scope is not None:
            q = q.where(col.in_(scope or {-1}))
        return q.where(col.in_(select(EmployeeProfile.user_id).where(EmployeeProfile.department_id == department_id))) if department_id else q

    internal = [AssessmentInstance.assessment_id.not_in(recruitment_ids()), AssessmentInstance.status != "cancelled"]
    shown = [*internal, func.coalesce(AssessmentInstance.published_at, AssessmentInstance.publish_at, AssessmentInstance.opens_at) <= now]
    if scope is not None or department_id:  # only examinations these people take
        internal.append(AssessmentInstance.id.in_(people(select(AssessmentAssignment.instance_id).where(AssessmentAssignment.status != "cancelled"),
                                                         AssessmentAssignment.user_id)))
        shown.append(internal[-1])
    count = lambda *w: db.scalar(select(func.count()).select_from(AssessmentInstance).where(*w)) or 0  # noqa: E731
    is_open = [AssessmentInstance.opens_at <= now, AssessmentInstance.closes_at > now]
    ahead = [AssessmentInstance.opens_at > now]
    open_now = list(db.scalars(select(AssessmentInstance).where(*shown, *is_open).order_by(AssessmentInstance.closes_at).limit(SHOWN)))
    coming = list(db.scalars(select(AssessmentInstance).where(*internal, *ahead).order_by(AssessmentInstance.opens_at).limit(SHOWN)))
    pending = db.scalar(people(select(func.count()).select_from(AssessmentAssignment).join(AssessmentInstance, AssessmentInstance.id == AssessmentAssignment.instance_id)
                               .where(*shown, *is_open, AssessmentAssignment.status.in_(("assigned", "in_progress"))), AssessmentAssignment.user_id)) or 0

    ids = [i.id for i in open_now + coming] or [-1]
    by_status: dict[int, dict[str, int]] = {}
    for iid, st, n in db.execute(people(select(AssessmentAssignment.instance_id, AssessmentAssignment.status, func.count()).where(
            AssessmentAssignment.instance_id.in_(ids), AssessmentAssignment.status != "cancelled"), AssessmentAssignment.user_id)
            .group_by(AssessmentAssignment.instance_id, AssessmentAssignment.status)):
        by_status.setdefault(iid, {})[st] = n
    depts: dict[int, list[str]] = {}
    for iid, name in db.execute(people(select(AssessmentAssignment.instance_id, Department.name).join(EmployeeProfile, EmployeeProfile.user_id == AssessmentAssignment.user_id)
                                       .join(Department, Department.id == EmployeeProfile.department_id)
                                       .where(AssessmentAssignment.instance_id.in_(ids), AssessmentAssignment.status != "cancelled"), AssessmentAssignment.user_id)
                                .distinct().order_by(Department.name)):
        depts.setdefault(iid, []).append(name)
    names = dict(db.execute(select(Assessment.id, Assessment.name).where(Assessment.id.in_({i.assessment_id for i in open_now + coming} | {-1}))).all())
    versions = {v.id: v for v in db.scalars(select(AssessmentVersion).where(AssessmentVersion.id.in_({i.version_id for i in open_now + coming} | {-1})))}
    writing = dict(db.execute(people(select(Attempt.instance_id, func.count()).where(Attempt.instance_id.in_(ids), Attempt.status == "in_progress", Attempt.deadline_at > now),
                                     Attempt.user_id).group_by(Attempt.instance_id)).all())

    watch = {"flagged_sessions": None, "pending_reviews": None}
    broken: dict[int, int] = {}
    alerts: dict[int, int] = {}
    sees = cu.has("integrity.view")
    if sees:
        clause = build(db, cu).event_clause()
        mine = [*engine.incident_filter(), *([] if clause is None else [clause]),
                Attempt.instance_id.in_(select(AssessmentInstance.id).where(AssessmentInstance.assessment_id.not_in(recruitment_ids())))]
        q = lambda *cols: people(select(*cols).select_from(ProctoringEvent).join(Attempt, Attempt.id == ProctoringEvent.attempt_id).where(*mine), Attempt.user_id)  # noqa: E731
        watch["flagged_sessions"] = db.scalar(q(func.count(distinct(Attempt.id))).where(ProctoringEvent.at >= since, ProctoringEvent.at < until)) or 0
        waits = func.coalesce(ProctoringEvent.review_status, "pending").in_(engine.OPEN_STATUSES)
        watch["pending_reviews"] = db.scalar(q(func.count()).where(waits)) or 0
        live = [i.id for i in open_now] or [-1]
        alerts = dict(db.execute(q(Attempt.instance_id, func.count()).where(Attempt.instance_id.in_(live), waits).group_by(Attempt.instance_id)).all())
        broken = dict(db.execute(q(Attempt.instance_id, func.count()).where(Attempt.instance_id.in_(live), ProctoringEvent.event_type.in_(INTERRUPTIONS))
                                 .group_by(Attempt.instance_id)).all())

    def row(i: AssessmentInstance) -> dict:
        n, v = by_status.get(i.id, {}), versions.get(i.version_id)
        return {"instance_id": i.id, "name": names.get(i.assessment_id), "departments": depts.get(i.id, []), "participants": sum(n.values()),
                "completed": n.get("completed", 0), "in_progress": writing.get(i.id, 0), "opens_at": iso(i.opens_at), "closes_at": iso(i.closes_at),
                "duration_minutes": (v.settings or {}).get("duration_minutes") if v else None, "mode": v.mode if v else None,
                "published": clock.aware(i.published_at or i.publish_at or i.opens_at) <= now,
                "interruptions": broken.get(i.id, 0) if sees else None, "alerts": alerts.get(i.id, 0) if sees else None}
    return {
        "generated_at": iso(now),
        "kpis": {"active": count(*shown, *is_open), "upcoming": count(*internal, *ahead),
                 "completed": count(*internal, AssessmentInstance.closes_at <= now, AssessmentInstance.closes_at >= since, AssessmentInstance.closes_at < until),
                 "pending_attempts": pending, "writing_now": sum(writing.values()), **watch},
        "live": [row(i) for i in open_now], "upcoming": [row(i) for i in coming],
    }

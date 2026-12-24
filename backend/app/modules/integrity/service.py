"""Security & exam integrity APIs (docs/INTEGRITY_API_CONTRACT.md).

An *incident* is a ProctoringEvent above `info` severity that is not a loss restored within its grace period
(engine.is_incident). Its status is the event's review_status (pending | false_positive | technical_issue |
confirmed | escalated). Every read is scoped (scope.build); out-of-scope ids answer 404 and are recorded as
`unauthorized_access` server events. Endpoint functions commit their own work.
"""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import jwt
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.config import settings as app_settings
from ...core.permissions import assigned_attempt_ids
from ...core.security import CurrentUser, current_user_for
from ...integrations.storage import evidence as storage
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, AssessmentVersion, Attempt, AuditLog,
                       Department, EmployeeProfile, IncidentNote, Permission, ProctoringEvent, ProctoringRecording,
                       ProctoringSnapshot, ReviewQueueItem, Role, RolePermission, User, UserRole)
from ...services.audit import audit
from ...utils import iso
from ...utils.pagination import PageParams, envelope, fetch
from ..examinations.service import (attempt_state, ensure_closed_if_expired, event as attempt_event, lock_attempt,
                                    merged_settings, submit_attempt)
from . import engine, signing
from .events import record_unauthorized
from .policy import IntegrityPolicy, apply_to_settings, cross_validate, diff, policy_from_settings
from .scope import Scope, attempt_in_scope, build, deny
from .stages import STAGES, outcome_of, queue_assigned_attempts, stage_of

RESOLVE_STATUSES = ("false_positive", "technical_issue", "confirmed", "escalated")
INCIDENT_STATUSES = ("pending",) + RESOLVE_STATUSES
SEVERITIES = ("info", "low", "medium", "high")
DEFAULT_RANGE_DAYS = 30
MAX_SCAN = 20000  # rows aggregated in Python for dashboards / reports


# --------------------------------------------------------------------------- small helpers

def _zone(db: Session) -> ZoneInfo:
    from ..module_exams.service import org_tz
    return ZoneInfo(org_tz(db))


def _parse_dt(db: Session, value: str | None, end: bool = False) -> datetime | None:
    """Accepts an ISO date (a whole day in the organisation's time zone; `end` = inclusive end of that day) or an ISO
    datetime."""
    if not value:
        return None
    v = value.strip()
    try:
        if len(v) == 10:
            d = date.fromisoformat(v)
            dt = datetime.combine(d + timedelta(days=1) if end else d, time.min, tzinfo=_zone(db)).astimezone(timezone.utc)
            return dt - timedelta(microseconds=1) if end else dt
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        raise HTTPException(422, f"Invalid date: {value}")


def _range(db: Session, start: str | None, end: str | None) -> tuple[datetime, datetime]:
    e = _parse_dt(db, end, end=True) or clock.now()
    s = _parse_dt(db, start) or (e - timedelta(days=DEFAULT_RANGE_DAYS))
    if s > e:
        raise HTTPException(422, "start must be before end")
    return s, e


def _csv(value: str | None, allowed: tuple | None = None, name: str = "value") -> list[str]:
    items = [x.strip() for x in (value or "").split(",") if x.strip()]
    if allowed is not None:
        bad = [x for x in items if x not in allowed]
        if bad:
            raise HTTPException(422, f"Invalid {name}: {', '.join(bad)}")
    return items


def _user_names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(ids)))}


def _departments(db: Session, user_ids) -> dict[int, tuple[int | None, str | None]]:
    ids = {i for i in user_ids if i}
    if not ids:
        return {}
    out = {}
    for uid, did, dname in db.execute(select(EmployeeProfile.user_id, EmployeeProfile.department_id, Department.name)
                                      .outerjoin(Department, Department.id == EmployeeProfile.department_id)
                                      .where(EmployeeProfile.user_id.in_(ids))):
        out[uid] = (did, dname)
    return out


def _effective_user():
    return func.coalesce(Attempt.user_id, ProctoringEvent.user_id)


def _incident_query(sc: Scope):
    q = (select(ProctoringEvent).outerjoin(Attempt, Attempt.id == ProctoringEvent.attempt_id)
         .where(*engine.incident_filter()))
    clause = sc.event_clause()
    if clause is not None:
        q = q.where(clause)
    return q


def _dept_users(department_id: int):
    return select(EmployeeProfile.user_id).where(EmployeeProfile.department_id == department_id)


def _assessment_instances(assessment_id: int):
    return select(AssessmentInstance.id).where(AssessmentInstance.assessment_id == assessment_id)


# --------------------------------------------------------------------------- incident serialisation

def incidents_out(db: Session, events: list[ProctoringEvent]) -> list[dict]:
    if not events:
        return []
    att_ids = {e.attempt_id for e in events if e.attempt_id}
    atts = {a.id: a for a in db.scalars(select(Attempt).where(Attempt.id.in_(att_ids)))} if att_ids else {}
    inst_ids = {a.instance_id for a in atts.values()} | {e.instance_id for e in events if e.instance_id}
    insts = {i.id: i for i in db.scalars(select(AssessmentInstance).where(AssessmentInstance.id.in_(inst_ids)))} \
        if inst_ids else {}
    assessments = {a.id: a for a in db.scalars(select(Assessment).where(
        Assessment.id.in_({i.assessment_id for i in insts.values()})))} if insts else {}
    owners = {e.id: (atts[e.attempt_id].user_id if e.attempt_id in atts else e.user_id) for e in events}
    names = _user_names(db, set(owners.values()) | {e.resolved_by for e in events} | {e.assigned_to for e in events})
    depts = _departments(db, set(owners.values()))
    queued = queue_assigned_attempts(db, att_ids)
    ev_ids = [e.id for e in events]
    snaps: dict[int, list[ProctoringSnapshot]] = {}
    linked = {e.evidence_snapshot_id for e in events if e.evidence_snapshot_id}
    for s in db.scalars(select(ProctoringSnapshot).where(
            or_(ProctoringSnapshot.event_id.in_(ev_ids), ProctoringSnapshot.id.in_(linked or {-1})),
            ProctoringSnapshot.capture_ok.is_(True))):
        for e in events:
            if s.event_id == e.id or s.id == e.evidence_snapshot_id:
                lst = snaps.setdefault(e.id, [])
                if s not in lst:
                    lst.append(s)
    out = []
    for e in events:
        att = atts.get(e.attempt_id)
        inst = insts.get(att.instance_id if att else e.instance_id)
        a = assessments.get(inst.assessment_id) if inst else None
        uid = owners[e.id]
        did, dname = depts.get(uid, (None, None))
        out.append({
            "id": e.id, "attempt_id": e.attempt_id, "user_id": uid, "employee": names.get(uid),
            "department_id": did, "department": dname, "assessment_id": a.id if a else None,
            "assessment": a.name if a else None, "instance_id": inst.id if inst else None,
            "event_type": e.event_type, "label": engine.label(e.event_type), "severity": e.severity or "low",
            "source": e.source or "browser", "action_taken": engine.action_out(e), "at": iso(e.at),
            "occurrence": e.occurrence, "status": e.review_status or "pending",
            "resolved_by": e.resolved_by, "resolved_by_name": names.get(e.resolved_by),
            "resolved_at": iso(e.resolved_at), "assigned_to": e.assigned_to,
            "assigned_to_name": names.get(e.assigned_to),
            "stage": stage_of(e, e.attempt_id in queued), "outcome": outcome_of(e), "closed_at": iso(e.closed_at),
            "evidence": [{"id": s.id, "kind": "snapshot", "captured_at": iso(s.at), "deleted": s.deleted_at is not None}
                         for s in sorted(snaps.get(e.id, []), key=lambda s: s.id)],
        })
    return out


def incident_out(db: Session, ev: ProctoringEvent) -> dict:
    return incidents_out(db, [ev])[0]


# --------------------------------------------------------------------------- overview

def _scoped_incidents(db: Session, sc: Scope, start: datetime, end: datetime, department_id: int | None = None,
                      assessment_id: int | None = None) -> list[ProctoringEvent]:
    q = _incident_query(sc).where(ProctoringEvent.at >= start, ProctoringEvent.at <= end)
    if department_id:
        q = q.where(_effective_user().in_(_dept_users(department_id)))
    if assessment_id:
        q = q.where(Attempt.instance_id.in_(_assessment_instances(assessment_id)))
    return list(db.scalars(q.order_by(ProctoringEvent.at.desc(), ProctoringEvent.id.desc()).limit(MAX_SCAN)))


def _scoped_attempts(sc: Scope, department_id: int | None = None, assessment_id: int | None = None):
    q = select(Attempt)
    clause = sc.attempt_clause()
    if clause is not None:
        q = q.where(clause)
    if department_id:
        q = q.where(Attempt.user_id.in_(_dept_users(department_id)))
    if assessment_id:
        q = q.where(Attempt.instance_id.in_(_assessment_instances(assessment_id)))
    return q


def _owners(db: Session, events: list[ProctoringEvent]) -> dict[int, int | None]:
    """event id -> the examinee (attempt owner, else the event's user)."""
    att_ids = {x.attempt_id for x in events if x.attempt_id}
    by_att = dict(db.execute(select(Attempt.id, Attempt.user_id).where(Attempt.id.in_(att_ids))).all()) if att_ids else {}
    return {x.id: by_att.get(x.attempt_id, x.user_id) for x in events}


def _days(start: datetime, end: datetime, tz: ZoneInfo) -> list[date]:
    d0, d1 = start.astimezone(tz).date(), end.astimezone(tz).date()
    if (d1 - d0).days > 366:
        d0 = d1 - timedelta(days=366)
    return [d0 + timedelta(days=i) for i in range((d1 - d0).days + 1)]


def _by_type(events: list[ProctoringEvent]) -> list[dict]:
    counts: dict[str, int] = {}
    for e in events:
        counts[e.event_type] = counts.get(e.event_type, 0) + 1
    return [{"event_type": t, "label": engine.label(t), "count": n}
            for t, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def _open_instances(db: Session, sc: Scope, now: datetime, department_id: int | None = None):
    q = select(AssessmentInstance).where(AssessmentInstance.opens_at <= now, AssessmentInstance.closes_at > now,
                                         AssessmentInstance.status != "cancelled")
    users = None
    if not sc.all or department_id:
        users = select(AssessmentAssignment.instance_id).where(AssessmentAssignment.status != "cancelled")
        if not sc.all:
            conds = []
            if sc.user_ids:
                conds.append(AssessmentAssignment.user_id.in_(sc.user_ids))
            if sc.attempt_ids:
                conds.append(AssessmentAssignment.id.in_(select(Attempt.assignment_id).where(
                    Attempt.id.in_(sc.attempt_ids))))
            users = users.where(or_(*conds)) if conds else users.where(AssessmentAssignment.id == -1)
        if department_id:
            users = users.where(AssessmentAssignment.user_id.in_(_dept_users(department_id)))
        q = q.where(AssessmentInstance.id.in_(users))
    from ..examinations.service import instance_published
    return [i for i in db.scalars(q) if instance_published(i, now)]


def overview(db: Session, cu: CurrentUser, start: str | None, end: str | None, department_id: int | None,
             event_type: str | None = None, severity: str | None = None, assessment_id: int | None = None,
             user_id: int | None = None) -> dict:
    sc = build(db, cu)
    s, e = _range(db, start, end)
    tz = _zone(db)
    now = clock.now()
    events = _scoped_incidents(db, sc, s, e, department_id, assessment_id)
    if types := _csv(event_type):
        events = [x for x in events if x.event_type in types]
    if sevs := _csv(severity, SEVERITIES, "severity"):
        events = [x for x in events if (x.severity or "low") in sevs]
    if user_id:
        owner = _owners(db, events)
        events = [x for x in events if owner.get(x.id) == user_id]
    queued = queue_assigned_attempts(db, {x.attempt_id for x in events})
    stages = dict.fromkeys(STAGES, 0)
    for x in events:
        stages[stage_of(x, x.attempt_id in queued)] += 1
    attempts = _scoped_attempts(sc, department_id, assessment_id)
    if user_id:
        attempts = attempts.where(Attempt.user_id == user_id)
    active = list(db.scalars(attempts.where(Attempt.status == "in_progress", Attempt.deadline_at > now)))
    in_range = list(db.scalars(attempts.where(Attempt.started_at >= s, Attempt.started_at <= e)))
    ids_in_range = {a.id for a in in_range} | {a.id for a in active}
    all_atts = {a.id: a for a in in_range + active}
    breakdown = {k: 0 for k in ("clean", "monitoring", "warning", "needs_review", "resolved")}
    for a in all_atts.values():
        breakdown[a.integrity_status or "clean"] = breakdown.get(a.integrity_status or "clean", 0) + 1
    auto = [a for a in db.scalars(attempts.where(
        Attempt.submit_reason == "violation", Attempt.submitted_at >= s, Attempt.submitted_at <= e))]
    open_ev = [x for x in events if (x.review_status or "pending") in engine.OPEN_STATUSES]
    days = {d: {"date": d.isoformat(), "incidents": 0, "high": 0, "auto_submissions": 0} for d in _days(s, e, tz)}
    for x in events:
        d = days.get(clock.aware(x.at).astimezone(tz).date())
        if d:
            d["incidents"] += 1
            d["high"] += x.severity == "high"
    for a in auto:
        d = days.get(clock.aware(a.submitted_at).astimezone(tz).date())
        if d:
            d["auto_submissions"] += 1
    return {
        "kpis": {
            "active_exams": len(_open_instances(db, sc, now, department_id)),
            "active_attempts": len(active), **_now_figures(db, active, now),
            "camera_interruptions": sum(1 for x in events if x.event_type == "camera_lost"),
            "microphone_interruptions": sum(1 for x in events if x.event_type == "microphone_lost"),
            "proctored_active": sum(1 for a in active if a.mode == "proctored"),
            "open_incidents": len(open_ev),
            "high_open": sum(1 for x in open_ev if x.severity == "high"),
            "needs_review_attempts": sum(1 for a in all_atts.values() if a.integrity_status == "needs_review"),
            "auto_submissions": len(auto),
            "resolved": sum(1 for x in events if x.review_status in engine.CLASSIFIED),
            "total": len(events), "high": sum(1 for x in events if x.severity == "high"), "stages": stages,
        },
        "status_breakdown": breakdown,
        "trend": list(days.values()),
        "by_type": _by_type(events),
        "recent": incidents_out(db, events[:8]),
        "range": {"start": s.isoformat(), "end": e.isoformat(), "attempts": len(ids_in_range)},
    }


# --------------------------------------------------------------------------- live monitor

def _now_figures(db: Session, active: list[Attempt], now) -> dict:
    """Of the proctored examinations being taken now: how many have a device off, and how many pages went silent."""
    from ..proctoring.service import DEVICE_EVENTS, HEARTBEAT_LIMIT
    ids = [a.id for a in active if a.mode == "proctored"]
    last: dict[tuple, str] = {}
    of = {t: dev for dev, pair in DEVICE_EVENTS.items() for t in pair}
    for aid, kind in db.execute(select(ProctoringEvent.attempt_id, ProctoringEvent.event_type).where(
            ProctoringEvent.attempt_id.in_(ids or [-1]), ProctoringEvent.event_type.in_(of)).order_by(ProctoringEvent.id)):
        last[(aid, of[kind])] = kind
    off = {k[0] for k, kind in last.items() if kind.endswith("_lost")}
    silent = [a for a in active if a.mode == "proctored" and a.heartbeat_at and (now - clock.aware(a.heartbeat_at)).total_seconds() > HEARTBEAT_LIMIT]
    return {"paused_now": len(off), "silent_now": len(silent)}


DEVICE_KINDS = {"camera": ("camera_lost", "camera_restored", "permission_revoked"),
                "microphone": ("microphone_lost", "microphone_restored")}


def live(db: Session, cu: CurrentUser, instance_id: int | None, department_id: int | None, mode: str | None,
         status: str | None) -> dict:
    sc = build(db, cu)
    now = clock.now()
    q = _scoped_attempts(sc, department_id).where(Attempt.status == "in_progress", Attempt.deadline_at > now)
    if instance_id:
        q = q.where(Attempt.instance_id == instance_id)
    if mode:
        q = q.where(Attempt.mode == mode)
    if status:
        q = q.where(Attempt.integrity_status.in_(_csv(status)))
    attempts = list(db.scalars(q.order_by(Attempt.started_at).limit(2000)))
    ids = [a.id for a in attempts]
    warn_counts: dict[int, int] = {}
    last_ev: dict[int, ProctoringEvent] = {}
    device_last: dict[tuple[int, str], ProctoringEvent] = {}
    if ids:
        for e in db.scalars(select(ProctoringEvent).where(ProctoringEvent.attempt_id.in_(ids))
                            .order_by(ProctoringEvent.at, ProctoringEvent.id)):
            if e.action_taken in ("warn", "final_warn"):
                warn_counts[e.attempt_id] = warn_counts.get(e.attempt_id, 0) + 1
            last_ev[e.attempt_id] = e
            for dev, kinds in DEVICE_KINDS.items():
                if e.event_type in kinds:
                    device_last[(e.attempt_id, dev)] = e
    users = _user_names(db, {a.user_id for a in attempts})
    depts = _departments(db, {a.user_id for a in attempts})
    insts = {i.id: i for i in db.scalars(select(AssessmentInstance).where(
        AssessmentInstance.id.in_({a.instance_id for a in attempts} | {-1})))}
    open_insts = [i for i in _open_instances(db, sc, now, department_id) if not instance_id or i.id == instance_id]
    for i in open_insts:
        insts.setdefault(i.id, i)
    names = {a.id: a.name for a in db.scalars(select(Assessment).where(
        Assessment.id.in_({i.assessment_id for i in insts.values()} | {-1})))}
    vmode = {v.id: v.mode for v in db.scalars(select(AssessmentVersion).where(
        AssessmentVersion.id.in_({i.version_id for i in insts.values()} | {-1})))}

    def device(att: Attempt, dev: str) -> str:
        sec = merged_settings(att.settings)["security"]
        if att.mode != "proctored" or not sec.get(f"require_{dev}", True):
            return "n/a"
        e = device_last.get((att.id, dev))
        if e is None or e.event_type.endswith("_restored"):
            return "on"
        return "grace" if e.action_taken == "grace" else "off"

    rows_ = []
    for a in attempts:
        inst = insts.get(a.instance_id)
        deadline = clock.aware(a.deadline_at)
        le = last_ev.get(a.id)
        rows_.append({
            "attempt_id": a.id, "user_id": a.user_id, "employee": users.get(a.user_id),
            "department": depts.get(a.user_id, (None, None))[1], "instance_id": a.instance_id,
            "assessment": names.get(inst.assessment_id) if inst else None, "mode": a.mode,
            "started_at": iso(a.started_at), "deadline_at": deadline.isoformat(),
            "remaining_ms": max(0, int((deadline - now).total_seconds() * 1000)),
            "camera": device(a, "camera"), "microphone": device(a, "microphone"),
            "last_event_at": iso(le.at) if le else None, "last_event": engine.label(le.event_type) if le else None,
            "heartbeat_at": iso(a.heartbeat_at), "warnings": warn_counts.get(a.id, 0), "integrity_status": a.integrity_status or "clean",
            "risk_score": a.risk_score or 0,
        })
    exams = []
    for i in sorted(insts.values(), key=lambda x: clock.aware(x.opens_at)):
        if not (any(r["instance_id"] == i.id for r in rows_) or i in open_insts):
            continue
        asg_q = select(AssessmentAssignment.user_id).where(AssessmentAssignment.instance_id == i.id,
                                                           AssessmentAssignment.status != "cancelled")
        att_q = _scoped_attempts(sc, department_id).where(Attempt.instance_id == i.id)
        assigned = [u for u in db.scalars(asg_q)]
        if not sc.all:
            visible_users = set(db.scalars(select(Attempt.user_id).where(Attempt.instance_id == i.id,
                                                                         Attempt.id.in_(sc.attempt_ids or {-1}))))
            assigned = [u for u in assigned if u in sc.user_ids or u in visible_users]
        if department_id:
            dept_users = set(db.scalars(_dept_users(department_id)))
            assigned = [u for u in assigned if u in dept_users]
        i_atts = list(db.scalars(att_q))
        i_rows = [r for r in rows_ if r["instance_id"] == i.id]
        exams.append({
            "instance_id": i.id, "assessment_id": i.assessment_id, "assessment": names.get(i.assessment_id),
            "mode": vmode.get(i.version_id), "opens_at": iso(i.opens_at), "closes_at": iso(i.closes_at),
            "assigned": len(set(assigned)), "in_progress": len(i_rows),
            "submitted": sum(1 for a in i_atts if a.status in ("submitted", "evaluated")),
            "warnings": sum(r["warnings"] for r in i_rows),
            "attention": sum(1 for r in i_rows if r["integrity_status"] in ("warning", "needs_review")),
        })
    return {"server_now": now.isoformat(), "exams": exams, "attempts": rows_}


# --------------------------------------------------------------------------- attempts

def force_submit(db: Session, cu: CurrentUser, attempt_id: int, reason: str) -> dict:
    """Submit an in-progress attempt now (submit_reason "admin"). Idempotent: an attempt already closed is returned
    unchanged (200). Audited `exam.force_submit` with the reason."""
    att, _ = attempt_in_scope(db, cu, attempt_id, "integrity.manage")
    if att.user_id == cu.id:
        raise HTTPException(403, "You cannot force-submit your own examination")
    att = lock_attempt(db, att.id)
    if att.status != "in_progress":
        db.commit()
        return {**attempt_state(db, att), "forced": False}
    db.commit()
    if ensure_closed_if_expired(db, att):  # the deadline had already passed: closed as expired, not forced
        return {**attempt_state(db, att), "forced": False}
    attempt_event(db, att.id, "force_submitted", by=cu.id, reason=reason)
    audit(db, cu.id, "exam.force_submit", "attempt", att.id, new={"reason": reason, "user_id": att.user_id})
    db.commit()
    att = submit_attempt(db, att.id, "admin", actor_id=cu.id)
    engine.recompute(db, att)
    db.commit()
    return {**attempt_state(db, att), "forced": True}


def attempt_integrity(db: Session, cu: CurrentUser, attempt_id: int) -> dict:
    att, _ = attempt_in_scope(db, cu, attempt_id)
    out = engine.evaluate(db, att)
    return {"attempt_id": att.id, "status": out["status"], "risk_score": out["risk_score"], "signals": out["signals"],
            "timeline": engine.timeline(db, att),
            "policy": policy_from_settings(att.mode, merged_settings(att.settings))}


# --------------------------------------------------------------------------- incidents

def list_incidents(db: Session, cu: CurrentUser, page: int | None, page_size: int | None, severity: str | None,
                   status: str | None, event_type: str | None, department_id: int | None, assessment_id: int | None,
                   user_id: int | None, assigned_to: str | None, start: str | None, end: str | None,
                   q: str | None, sc: Scope | None = None, stage: str | None = None) -> dict:
    sc = sc or build(db, cu)
    query = _incident_query(sc)
    if sevs := _csv(severity, SEVERITIES, "severity"):
        query = query.where(ProctoringEvent.severity.in_(sevs))
    if sts := _csv(status, INCIDENT_STATUSES, "status"):
        query = query.where(ProctoringEvent.review_status.in_(sts))
    if types := _csv(event_type):
        query = query.where(ProctoringEvent.event_type.in_(types))
    if department_id:
        query = query.where(_effective_user().in_(_dept_users(department_id)))
    if assessment_id:
        query = query.where(Attempt.instance_id.in_(_assessment_instances(assessment_id)))
    if user_id:
        query = query.where(_effective_user() == user_id)
    if assigned_to:
        if assigned_to == "none":
            query = query.where(ProctoringEvent.assigned_to.is_(None))
        elif assigned_to == "me":
            query = query.where(ProctoringEvent.assigned_to == cu.id)
        else:
            try:
                query = query.where(ProctoringEvent.assigned_to == int(assigned_to))
            except ValueError:
                raise HTTPException(422, "assigned_to must be a user id, 'me' or 'none'")
    if start:
        query = query.where(ProctoringEvent.at >= _parse_dt(db, start))
    if end:
        query = query.where(ProctoringEvent.at <= _parse_dt(db, end, end=True))
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        query = query.where(or_(func.lower(ProctoringEvent.event_type).like(term),
                                _effective_user().in_(select(User.id).where(func.lower(User.full_name).like(term)))))
    if stg := _csv(stage, STAGES, "stage"):
        query = query.where(_stage_clause(stg))
    query = query.order_by(ProctoringEvent.at.desc(), ProctoringEvent.id.desc())
    p = PageParams(page or 1, page_size, cap=200)
    items, total = fetch(db, query, p)
    return envelope(incidents_out(db, items), total, p)


def _stage_clause(stages: list[str]):
    """SQL counterpart of stages.stage_of."""
    classified = ProctoringEvent.review_status.in_(engine.CLASSIFIED)
    queued = ProctoringEvent.attempt_id.in_(select(ReviewQueueItem.attempt_id).where(
        ReviewQueueItem.assigned_to.is_not(None)))
    assigned = or_(ProctoringEvent.assigned_to.is_not(None), queued)
    pending = func.coalesce(ProctoringEvent.review_status, "pending") == "pending"
    clauses = {
        "new": pending & ~assigned,
        "under_review": or_(ProctoringEvent.review_status == "escalated", pending & assigned),
        "reviewed": classified & ProctoringEvent.closed_at.is_(None),
        "resolved": classified & ProctoringEvent.closed_at.is_not(None),
    }
    return or_(*(clauses[s] for s in stages))


def _incident(db: Session, incident_id: int) -> tuple[ProctoringEvent, Attempt | None]:
    ev = db.get(ProctoringEvent, incident_id)
    if ev is None or not engine.is_incident(ev):
        raise HTTPException(404, "Incident not found")
    return ev, (db.get(Attempt, ev.attempt_id) if ev.attempt_id else None)


def _visible_incident(db: Session, cu: CurrentUser, incident_id: int) -> tuple[ProctoringEvent, Attempt | None]:
    ev, att = _incident(db, incident_id)
    if not build(db, cu).event_ok(ev, att):
        deny(db, cu, "incident", incident_id)
    return ev, att


def _notes(db: Session, ev: ProctoringEvent) -> list[dict]:
    notes = list(db.scalars(select(IncidentNote).where(IncidentNote.event_id == ev.id)
                            .order_by(IncidentNote.at, IncidentNote.id)))
    names = _user_names(db, {n.author_id for n in notes})
    return [{"id": n.id, "author": names.get(n.author_id) or "System", "author_id": n.author_id, "body": n.body,
             "at": iso(n.at)} for n in notes]


def incident_detail(db: Session, cu: CurrentUser, incident_id: int) -> dict:
    ev, att = _visible_incident(db, cu, incident_id)
    logs = list(db.scalars(select(AuditLog).where(AuditLog.entity_type == "proctoring_event",
                                                  AuditLog.entity_id == str(ev.id)).order_by(AuditLog.at, AuditLog.id)))
    names = _user_names(db, {a.actor_id for a in logs})
    history = [{"at": iso(a.at), "actor": names.get(a.actor_id) or "System", "action": a.action,
                "detail": {"old": a.old_values, "new": a.new_values}} for a in logs]
    tl = engine.timeline(db, att) if att else [
        {"at": iso(ev.at), "kind": "event", "type": ev.event_type, "label": engine.label(ev.event_type),
         "severity": ev.severity or "low", "action_taken": engine.action_out(ev), "detail": None}]
    return {"incident": incident_out(db, ev), "timeline": tl, "notes": _notes(db, ev), "history": history}


def _can_act(db: Session, cu: CurrentUser, ev: ProctoringEvent, att: Attempt | None) -> None:
    """integrity.manage (in its scope), or an Assessment Reviewer on a case assigned to them."""
    ok = False
    if cu.has("integrity.manage") and build(db, cu, "integrity.manage").event_ok(ev, att):
        ok = True
    elif cu.has("exams.review") and (ev.assigned_to == cu.id
                                     or (att is not None and att.id in assigned_attempt_ids(db, cu))):
        ok = True
    if not ok:
        if build(db, cu).event_ok(ev, att):
            raise HTTPException(403, "Only integrity managers or the assigned reviewer can act on this incident")
        deny(db, cu, "incident", ev.id)
    owner = att.user_id if att else ev.user_id
    if owner == cu.id:
        raise HTTPException(403, "You cannot review your own examination")


def resolve_incident(db: Session, cu: CurrentUser, incident_id: int, status: str, note: str | None) -> dict:
    ev, att = _incident(db, incident_id)
    _can_act(db, cu, ev, att)
    if status not in RESOLVE_STATUSES:
        raise HTTPException(422, "status must be false_positive, technical_issue, confirmed or escalated")
    if ev.closed_at is not None:
        raise HTTPException(409, "This case is closed; its decision is final")
    note = (note or "").strip()
    if status in ("confirmed", "escalated") and len(note) < 3:
        raise HTTPException(422, "A note is required to confirm or escalate an incident")
    now = clock.now()
    old = {"status": ev.review_status, "resolved_by": ev.resolved_by}
    ev.review_status = status
    if status == "escalated":
        ev.resolved_by, ev.resolved_at = None, None
    else:
        ev.resolved_by, ev.resolved_at = cu.id, now
    if note:
        db.add(IncidentNote(event_id=ev.id, author_id=cu.id, body=note[:4000], at=now))
    if status == "escalated" and att is not None:
        from ..evaluation.service import queue_review
        queue_review(db, "proctoring_flag", att.id,
                     f"Escalated incident #{ev.id} ({engine.label(ev.event_type)}): {note[:500]}", priority="high")
    audit(db, cu.id, "incident.resolve", "proctoring_event", ev.id, old,
          {"status": status, "resolved_by": ev.resolved_by, "note": note or None})
    if att is not None:
        if status in engine.CLASSIFIED:
            engine.close_items_if_classified(db, att, cu.id, status)
        engine.recompute(db, att)
    db.commit()
    return incident_out(db, ev)


def close_incident(db: Session, cu: CurrentUser, incident_id: int) -> dict:
    """Resolved stage: the follow-up after a review decision is done. Only reviewed (classified) incidents close."""
    ev, att = _incident(db, incident_id)
    _can_act(db, cu, ev, att)
    if ev.review_status not in engine.CLASSIFIED:
        raise HTTPException(409, "Review the incident (record a decision) before closing it")
    if ev.closed_at is not None:
        raise HTTPException(409, "This incident is already closed")
    ev.closed_at, ev.closed_by = clock.now(), cu.id
    audit(db, cu.id, "incident.close", "proctoring_event", ev.id, {"closed_at": None},
          {"closed_at": iso(ev.closed_at), "closed_by": cu.id})
    db.commit()
    return incident_out(db, ev)


def _check_reviewer(db: Session, reviewer_id: int) -> User:
    u = db.get(User, reviewer_id)
    if not u or u.status != "active" or not current_user_for(db, u).has("exams.review"):
        raise HTTPException(422, "Assign incidents only to active users with the examination review permission")
    return u


def assign_incident(db: Session, cu: CurrentUser, incident_id: int, reviewer_id: int | None) -> dict:
    ev, att = _incident(db, incident_id)
    if not build(db, cu, "integrity.manage").event_ok(ev, att):
        deny(db, cu, "incident", incident_id)
    if reviewer_id is not None:
        _check_reviewer(db, reviewer_id)
        owner = att.user_id if att else ev.user_id
        if owner == reviewer_id:
            raise HTTPException(422, "A reviewer cannot be assigned their own examination")
    old = ev.assigned_to
    ev.assigned_to = reviewer_id
    audit(db, cu.id, "incident.assign", "proctoring_event", ev.id, {"assigned_to": old}, {"assigned_to": reviewer_id})
    db.commit()
    return incident_out(db, ev)


def add_note(db: Session, cu: CurrentUser, incident_id: int, body: str) -> dict:
    ev, att = _incident(db, incident_id)
    _can_act(db, cu, ev, att)
    body = (body or "").strip()
    if not body:
        raise HTTPException(422, "The note is empty")
    n = IncidentNote(event_id=ev.id, author_id=cu.id, body=body[:4000], at=clock.now())
    db.add(n)
    db.flush()
    audit(db, cu.id, "incident.note", "proctoring_event", ev.id, new={"note_id": n.id, "length": len(body)})
    db.commit()
    return {"id": n.id, "author": cu.user.full_name, "author_id": cu.id, "body": n.body, "at": iso(n.at)}


def reviewers(db: Session, cu: CurrentUser) -> list[dict]:
    perm_users = set(db.scalars(select(UserRole.user_id).join(RolePermission, RolePermission.role_id == UserRole.role_id)
                                .join(Permission, Permission.id == RolePermission.permission_id)
                                .where(Permission.code == "exams.review")))
    perm_users |= set(db.scalars(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
                                 .where(Role.code == "super_admin")))
    users = list(db.scalars(select(User).where(User.id.in_(perm_users or {-1}), User.status == "active")
                            .order_by(User.full_name)))
    open_ev = dict(db.execute(select(ProctoringEvent.assigned_to, func.count()).where(
        ProctoringEvent.assigned_to.isnot(None), ProctoringEvent.review_status.in_(engine.OPEN_STATUSES))
        .group_by(ProctoringEvent.assigned_to)).all())
    open_items = dict(db.execute(select(ReviewQueueItem.assigned_to, func.count()).where(
        ReviewQueueItem.assigned_to.isnot(None), ReviewQueueItem.status.in_(("open", "escalated")))
        .group_by(ReviewQueueItem.assigned_to)).all())
    return [{"id": u.id, "name": u.full_name, "open_cases": int(open_ev.get(u.id, 0)) + int(open_items.get(u.id, 0))}
            for u in users]


def review_cases(db: Session, cu: CurrentUser, status: str | None, page: int | None, page_size: int | None) -> dict:
    """Incidents assigned to the caller; integrity managers see every case in their scope (assigned and not)."""
    st = status or "pending,escalated"
    st = None if st == "all" else st
    if cu.has("integrity.manage"):
        return list_incidents(db, cu, page, page_size, None, st, None, None, None, None, None, None, None, None,
                              sc=build(db, cu, "integrity.manage"))
    ids = assigned_attempt_ids(db, cu)
    sc = Scope(False, set(), ids, cu.id)
    return list_incidents(db, cu, page, page_size, None, st, None, None, None, None, None, None, None, None, sc=sc)


# --------------------------------------------------------------------------- reports

def reports(db: Session, cu: CurrentUser, start: str | None, end: str | None, department_id: int | None,
            assessment_id: int | None) -> dict:
    sc = build(db, cu)
    s, e = _range(db, start, end)
    tz = _zone(db)
    events = _scoped_incidents(db, sc, s, e, department_id, assessment_id)
    attempts = list(db.scalars(_scoped_attempts(sc, department_id, assessment_id).where(
        Attempt.started_at >= s, Attempt.started_at <= e).limit(MAX_SCAN)))
    auto = [a for a in attempts if a.submit_reason == "violation"]
    att_ids = {a.id for a in attempts}
    manual = 0
    if att_ids:
        manual = db.scalar(select(func.count()).select_from(ReviewQueueItem).where(
            ReviewQueueItem.attempt_id.in_(att_ids), ReviewQueueItem.item_type.in_(engine.INTEGRITY_ITEM_TYPES))) or 0
    warnings = [x for x in events if x.action_taken in ("warn", "final_warn")]
    totals = {
        "incidents": len(events), "warnings": len(warnings), "auto_submissions": len(auto), "manual_reviews": manual,
        "resolved": sum(1 for x in events if x.review_status in engine.CLASSIFIED),
        "unresolved": sum(1 for x in events if (x.review_status or "pending") in engine.OPEN_STATUSES),
        "false_positive": sum(1 for x in events if x.review_status == "false_positive"),
        "confirmed": sum(1 for x in events if x.review_status == "confirmed"),
    }
    days = {d: {"date": d.isoformat(), "incidents": 0, "warnings": 0, "auto_submissions": 0} for d in _days(s, e, tz)}
    for x in events:
        d = days.get(clock.aware(x.at).astimezone(tz).date())
        if d:
            d["incidents"] += 1
            d["warnings"] += x.action_taken in ("warn", "final_warn")
    for a in auto:
        d = days.get(clock.aware(a.submitted_at or a.started_at).astimezone(tz).date())
        if d:
            d["auto_submissions"] += 1
    ev_atts = {a.id: a for a in db.scalars(select(Attempt).where(
        Attempt.id.in_({x.attempt_id for x in events if x.attempt_id} | {-1})))}
    owner = {x.id: (ev_atts[x.attempt_id].user_id if x.attempt_id in ev_atts else x.user_id) for x in events}
    uids = set(owner.values()) | {a.user_id for a in attempts}
    names, depts = _user_names(db, uids), _departments(db, uids)
    by_dept: dict = {}
    for a in attempts:
        did, dn = depts.get(a.user_id, (None, None))
        by_dept.setdefault(did, {"department_id": did, "department": dn, "incidents": 0, "attempts": 0})["attempts"] += 1
    for x in events:
        did, dn = depts.get(owner[x.id], (None, None))
        by_dept.setdefault(did, {"department_id": did, "department": dn, "incidents": 0, "attempts": 0})["incidents"] += 1
    for r in by_dept.values():
        r["rate"] = round(r["incidents"] / r["attempts"], 2) if r["attempts"] else None
    by_emp: dict = {}
    for x in events:
        uid = owner[x.id]
        r = by_emp.setdefault(uid, {"user_id": uid, "employee": names.get(uid), "department": depts.get(uid, (None, None))[1],
                                    "incidents": 0, "high": 0, "confirmed": 0})
        r["incidents"] += 1
        r["high"] += x.severity == "high"
        r["confirmed"] += x.review_status == "confirmed"
    insts = {i.id: i for i in db.scalars(select(AssessmentInstance).where(
        AssessmentInstance.id.in_({a.instance_id for a in attempts} | {a.instance_id for a in ev_atts.values()} | {-1})))}
    anames = {a.id: a.name for a in db.scalars(select(Assessment).where(
        Assessment.id.in_({i.assessment_id for i in insts.values()} | {-1})))}
    by_asm: dict = {}

    def asm_row(aid):
        return by_asm.setdefault(aid, {"assessment_id": aid, "assessment": anames.get(aid), "attempts": 0,
                                       "incidents": 0, "auto_submissions": 0, "confirmed": 0})
    for a in attempts:
        r = asm_row(insts[a.instance_id].assessment_id)
        r["attempts"] += 1
        r["auto_submissions"] += a.submit_reason == "violation"
    for x in events:
        att = ev_atts.get(x.attempt_id)
        if att is None:
            continue
        r = asm_row(insts[att.instance_id].assessment_id)
        r["incidents"] += 1
        r["confirmed"] += x.review_status == "confirmed"
    return {
        "totals": totals, "trend": list(days.values()),
        "by_department": sorted(by_dept.values(), key=lambda r: (-r["incidents"], r["department"] or "")),
        "by_employee": sorted(by_emp.values(), key=lambda r: (-r["incidents"], -r["high"], r["employee"] or ""))[:20],
        "by_assessment": sorted(by_asm.values(), key=lambda r: (-r["incidents"], r["assessment"] or "")),
        "by_type": _by_type(events),
    }


# --------------------------------------------------------------------------- evidence

def _evidence_query(db: Session, model, sc: Scope, attempt_id, user_id, assessment_id, department_id, start, end, include_deleted):
    q = select(model).join(Attempt, Attempt.id == model.attempt_id)
    clause = sc.attempt_clause()
    if clause is not None:
        q = q.where(clause)
    if model is ProctoringSnapshot:
        q = q.where(ProctoringSnapshot.capture_ok.is_(True))
    if attempt_id:
        q = q.where(model.attempt_id == attempt_id)
    if user_id:
        q = q.where(Attempt.user_id == user_id)
    if assessment_id:
        q = q.where(Attempt.instance_id.in_(_assessment_instances(assessment_id)))
    if department_id:
        q = q.where(Attempt.user_id.in_(_dept_users(department_id)))
    if start:
        q = q.where(model.at >= _parse_dt(db, start))
    if end:
        q = q.where(model.at <= _parse_dt(db, end, end=True))
    if not include_deleted:
        q = q.where(model.deleted_at.is_(None))
    return q.order_by(model.at.desc(), model.id.desc())


def list_evidence(db: Session, cu: CurrentUser, page: int | None, page_size: int | None, kind: str | None,
                  attempt_id: int | None, user_id: int | None, assessment_id: int | None, department_id: int | None,
                  start: str | None, end: str | None, include_deleted: bool) -> dict:
    if kind not in (None, "", "snapshot", "recording"):
        raise HTTPException(422, "kind must be snapshot or recording")
    sc = build(db, cu, "evidence.view")
    p = PageParams(page or 1, page_size, cap=200)
    args = (sc, attempt_id, user_id, assessment_id, department_id, start, end, include_deleted)
    kinds = [("snapshot", ProctoringSnapshot), ("recording", ProctoringRecording)]
    kinds = [k for k in kinds if not kind or k[0] == kind]
    merged, total = [], 0
    for name, model in kinds:
        q = _evidence_query(db, model, *args)
        total += db.scalar(select(func.count()).select_from(q.order_by(None).subquery())) or 0
        merged += [(name, x) for x in db.scalars(q.limit(p.offset + p.page_size))]
    merged.sort(key=lambda t: (clock.aware(t[1].at), t[1].id), reverse=True)
    page_items = merged[p.offset:p.offset + p.page_size]
    atts = {a.id: a for a in db.scalars(select(Attempt).where(Attempt.id.in_({x.attempt_id for _, x in page_items} | {-1})))}
    names = _user_names(db, {a.user_id for a in atts.values()})
    insts = {i.id: i for i in db.scalars(select(AssessmentInstance).where(
        AssessmentInstance.id.in_({a.instance_id for a in atts.values()} | {-1})))}
    anames = {a.id: a.name for a in db.scalars(select(Assessment).where(
        Assessment.id.in_({i.assessment_id for i in insts.values()} | {-1})))}
    ev_types = {e.id: e.event_type for e in db.scalars(select(ProctoringEvent).where(ProctoringEvent.id.in_(
        {x.event_id for k, x in page_items if k == "snapshot" and x.event_id} | {-1})))}
    items = []
    for k, x in page_items:
        att = atts.get(x.attempt_id)
        inst = insts.get(att.instance_id) if att else None
        items.append({"id": x.id, "kind": k, "attempt_id": x.attempt_id, "user_id": att.user_id if att else None,
                      "employee": names.get(att.user_id) if att else None,
                      "assessment": anames.get(inst.assessment_id) if inst else None,
                      "event_type": ev_types.get(getattr(x, "event_id", None)), "captured_at": iso(x.at),
                      "delete_after": iso(x.delete_after), "deleted": x.deleted_at is not None})
    return envelope(items, total, p)


def _evidence(db: Session, kind: str, evidence_id: int):
    model = {"snapshot": ProctoringSnapshot, "recording": ProctoringRecording}.get(kind)
    if model is None:
        raise HTTPException(404, "Unknown evidence kind")
    obj = db.get(model, evidence_id)
    if obj is None:
        raise HTTPException(404, "Evidence not found")
    return obj


def evidence_link(db: Session, cu: CurrentUser, kind: str, evidence_id: int) -> dict:
    obj = _evidence(db, kind, evidence_id)
    att = db.get(Attempt, obj.attempt_id)
    if not build(db, cu, "evidence.view").attempt_ok(att):
        deny(db, cu, kind, evidence_id)
    if obj.deleted_at or not obj.storage_key or (kind == "snapshot" and not obj.capture_ok):
        raise HTTPException(404, "No file is stored for this evidence (deleted under the retention policy or failed)")
    token, expires = signing.sign(kind, obj.id, cu.id)
    audit(db, cu.id, "evidence.link", f"proctoring_{kind}", obj.id, new={"expires_at": expires})
    db.commit()
    return {"url": f"/api/evidence/signed/{token}", "expires_at": expires}


def _bearer_user_id(authorization: str | None) -> int | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    try:
        payload = jwt.decode(authorization.split(" ", 1)[1], app_settings.secret_key, algorithms=["HS256"],
                             options={"verify_exp": False, "verify_iat": False, "verify_nbf": False})
        return int(payload["sub"])
    except Exception:  # noqa: BLE001
        return None


def signed_evidence(db: Session, token: str, authorization: str | None) -> tuple[bytes, str]:
    """Bytes for a valid signed link. 410 when expired; 403 when tampered, presented with another user's session,
    or when the user it was issued to no longer has the evidence in scope."""
    try:
        payload = signing.verify(token)
    except signing.LinkError as e:
        raise HTTPException(e.status, str(e))
    uid, kind, eid = int(payload["u"]), payload["k"], int(payload["i"])
    caller = _bearer_user_id(authorization)
    if caller is not None and caller != uid:
        record_unauthorized(db, caller, kind, eid)
        raise HTTPException(403, "This evidence link was issued to another user")
    user = db.get(User, uid)
    if not user or user.status != "active":
        raise HTTPException(403, "This evidence link is no longer valid")
    cu = current_user_for(db, user)
    obj = _evidence(db, kind, eid)
    att = db.get(Attempt, obj.attempt_id)
    if not cu.has("evidence.view") or not build(db, cu, "evidence.view").attempt_ok(att):
        raise HTTPException(403, "This evidence link is no longer valid")
    if obj.deleted_at or not obj.storage_key:
        raise HTTPException(410, "This evidence was deleted under the retention policy")
    data = storage.get(obj.storage_key)
    audit(db, uid, "evidence.access", f"proctoring_{kind}", obj.id, new={"via": "signed_link"})
    db.commit()
    ctype = (obj.content_type or "image/jpeg") if kind == "snapshot" else "video/webm"
    return data, ctype


# --------------------------------------------------------------------------- audit

AUDIT_CATEGORIES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    # category -> (exact actions, action prefixes)
    "auth": ((), ("auth.", "registration.")),
    "exam": (("exam.start", "exam.submit", "exam.review_view", "exam.dispute"),
             ("instance.", "schedule.", "allocation.", "assessment.")),
    "proctoring": ((), ("proctoring.",)),
    "question": ((), ("question.", "question_category.", "module.question")),
    "policy": (("assessment.integrity_policy", "module_exams.settings"), ("settings.",)),
    "review": ((), ("review.", "incident.")),
    "evidence": ((), ("evidence.",)),
    "role": (("employee.roles",), ("role.",)),
    "result": (("exam.evaluate", "exam.score_adjust", "instance.release_results"), ("result.",)),
    "security": (("exam.force_submit", "auth.login_failed", "auth.lockout_clear"), ("security.",)),
}


def audit_list(db: Session, page: int | None, page_size: int | None, action: str | None, actor_id: int | None,
               entity_type: str | None, start: str | None, end: str | None, q: str | None,
               category: str | None) -> dict:
    query = select(AuditLog)
    if action:
        query = query.where(AuditLog.action.like(f"{action}%"))
    if actor_id:
        query = query.where(AuditLog.actor_id == actor_id)
    if entity_type:
        query = query.where(AuditLog.entity_type == entity_type)
    if start:
        query = query.where(AuditLog.at >= _parse_dt(db, start))
    if end:
        query = query.where(AuditLog.at <= _parse_dt(db, end, end=True))
    if category:
        if category not in AUDIT_CATEGORIES:
            raise HTTPException(422, f"category must be one of {', '.join(AUDIT_CATEGORIES)}")
        exact, prefixes = AUDIT_CATEGORIES[category]
        conds = [AuditLog.action.in_(exact)] if exact else []
        conds += [AuditLog.action.like(f"{p}%") for p in prefixes]
        query = query.where(or_(*conds))
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        query = query.where(or_(func.lower(AuditLog.action).like(term), func.lower(AuditLog.entity_type).like(term),
                                func.lower(func.coalesce(AuditLog.entity_id, "")).like(term),
                                func.lower(func.coalesce(AuditLog.ip_address, "")).like(term),
                                AuditLog.actor_id.in_(select(User.id).where(func.lower(User.full_name).like(term)))))
    p = PageParams(page or 1, page_size, cap=200)
    logs, total = fetch(db, query.order_by(AuditLog.at.desc(), AuditLog.id.desc()), p)
    names = _user_names(db, {a.actor_id for a in logs})
    items = [{"id": a.id, "at": iso(a.at), "actor_id": a.actor_id,
              "actor": names.get(a.actor_id) or ("System" if a.actor_id is None else f"#{a.actor_id}"),
              "action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id, "ip_address": a.ip_address,
              "user_agent": a.user_agent, "old_values": a.old_values, "new_values": a.new_values} for a in logs]
    return envelope(items, total, p)


# --------------------------------------------------------------------------- integrity policy

def policy_defaults() -> dict:
    return policy_from_settings("proctored", merged_settings({}))


def get_policy(db: Session, assessment_id: int) -> dict:
    a = db.get(Assessment, assessment_id)
    if a is None:
        raise HTTPException(404, "Assessment not found")
    v = db.get(AssessmentVersion, a.current_version_id) if a.current_version_id else None
    if v is not None:
        return policy_from_settings(v.mode, merged_settings(v.settings))
    return policy_from_settings(a.mode, merged_settings(a.settings))


def put_policy(db: Session, cu: CurrentUser, assessment_id: int, body: IntegrityPolicy) -> dict:
    """Validated policy -> settings.security of the assessment and of every version new attempts can still start from
    (the current version and versions of sessions not yet closed). Running attempts keep their frozen copy."""
    cross_validate(body)
    a = db.get(Assessment, assessment_id)
    if a is None:
        raise HTTPException(404, "Assessment not found")
    if a.status == "archived":
        raise HTTPException(409, "Archived assessments cannot be edited")
    old = get_policy(db, assessment_id)
    a.settings = apply_to_settings(merged_settings(a.settings), body)
    a.mode = body.mode
    now = clock.now()
    version_ids = set(db.scalars(select(AssessmentInstance.version_id).where(
        AssessmentInstance.assessment_id == a.id, AssessmentInstance.closes_at > now,
        AssessmentInstance.status != "cancelled")))
    if a.current_version_id:
        version_ids.add(a.current_version_id)
    for v in db.scalars(select(AssessmentVersion).where(AssessmentVersion.id.in_(version_ids or {-1}))):
        v.settings = apply_to_settings(merged_settings(v.settings), body)
        v.mode = body.mode
    db.flush()
    new = get_policy(db, assessment_id)
    o, n = diff(old, new)
    audit(db, cu.id, "assessment.integrity_policy", "assessment", a.id, o,
          {**n, "versions_updated": sorted(version_ids)})
    db.commit()
    return new

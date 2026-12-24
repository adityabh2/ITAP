"""Employee Performance & Examination Tracking Centre (TALVO brief §19). Read-only.

One *record* per assigned examination (assignment), carrying the result of its latest evaluated attempt, so a retake
never counts twice. Accuracy rules:

* averages, highest/lowest and trends use **evaluated** examinations only; a pending, in-progress or missed
  examination is never treated as a zero, and every average comes with the number of examinations behind it;
* a record belongs to the local day (organisation time zone) it was submitted on, or - when nothing was submitted -
  the day it was scheduled to open; weeks run Monday to Sunday;
* cancelled sessions and cancelled assignments are left out;
* everything is limited to the caller's scope (the same people as the other reports).

Trend: the two most recent weeks that have an evaluated examination are compared; a change of 3 points or more is
"improving"/"declining", less is "stable", and with fewer than two such weeks there is no trend.
"Attention": an average below 50 %, or two or more missed examinations.
"""
import csv
import io
from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import manager_scope_applies
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, Attempt, EmployeeSkillProfile, EvaluationResult,
                       WorkModule)
from ...utils.pagination import PageParams, envelope
from .personal import _day, tz

PERMS = ("reports.view", "assessments.results")
ATTENTION_BELOW = 50.0
ATTENTION_MISSED = 2
TREND_POINTS = 3.0
SORTS = ("name", "department", "total", "completed", "pending", "missed", "average", "highest", "lowest", "this_week",
         "last_week", "month", "last_exam_at", "latest")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
FULL_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
               "November", "December")


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


def _chunks(ids: list, n: int = 900):
    for i in range(0, len(ids), n):
        yield ids[i:i + n]


def _local(db: Session, value: datetime | None) -> datetime | None:
    return clock.aware(value).astimezone(tz(db)) if value else None


def today(db: Session) -> date:
    return clock.now().astimezone(tz(db)).date()


# ---------------------------------------------------------------- records

def people_for(db: Session, cu: CurrentUser, department_id: int | None = None, q: str | None = None,
               user_id: int | None = None, active_only: bool = True, designation_id: int | None = None) -> dict[int, dict]:
    from .activity import view_perm
    from .service import _people
    # Scope follows the permission that let the caller in (a results-only role is not narrowed to its reports.view
    # scope). A role whose access is limited to the cases assigned to it has no place in an all-employees view.
    perm = view_perm(cu, PERMS)
    if not manager_scope_applies(cu, perm):
        raise HTTPException(403, "The performance centre is not available to case-assigned reviewers")
    people = _people(db, cu, department_id, designation_id, user_id=user_id, active_only=active_only, perm=perm)
    needle = (q or "").strip().lower()
    if needle:
        people = {i: p for i, p in people.items()
                  if needle in (p["name"] or "").lower() or needle in (p["email"] or "").lower()
                  or needle in (p.get("employee_code") or "").lower()}
    return people


def records(db: Session, user_ids: list[int], module_id: int | None = None,
            assessment_id: int | None = None) -> dict[int, list[dict]]:
    """{user id: [record]} - one record per assigned examination, oldest first."""
    out: dict[int, list[dict]] = defaultdict(list)
    if not user_ids:
        return out
    now = clock.now()
    rows, attempts = [], {}
    only = [] if assessment_id is None else [AssessmentInstance.assessment_id == assessment_id]
    for chunk in _chunks(user_ids):
        rows += list(db.execute(
            select(AssessmentAssignment.id, AssessmentAssignment.user_id, AssessmentAssignment.status,
                   AssessmentAssignment.created_at, AssessmentInstance.id, AssessmentInstance.assessment_id,
                   AssessmentInstance.opens_at, AssessmentInstance.closes_at)
            .join(AssessmentInstance, AssessmentInstance.id == AssessmentAssignment.instance_id)
            .where(AssessmentAssignment.user_id.in_(chunk), AssessmentAssignment.status != "cancelled",
                   AssessmentInstance.status != "cancelled", *only)))
        for r in db.execute(
                select(Attempt.id, Attempt.assignment_id, Attempt.attempt_number, Attempt.status, Attempt.started_at,
                       Attempt.submitted_at, EvaluationResult.score, EvaluationResult.max_score,
                       EvaluationResult.percentage, EvaluationResult.passed, EvaluationResult.id)
                .outerjoin(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
                .where(Attempt.user_id.in_(chunk))):
            best = attempts.get(r[1])
            # Prefer an evaluated attempt, then the latest one.
            if best is None or (r[10] is not None, r[2]) > (best[10] is not None, best[2]):
                attempts[r[1]] = r
    # Only the assessments these people were given, never the whole catalogue.
    exams = {}
    for chunk in _chunks(sorted({r[5] for r in rows})):
        for i, name, settings in db.execute(select(Assessment.id, Assessment.name, Assessment.settings).where(Assessment.id.in_(chunk))):
            modules = [int(x) for x in ((settings or {}).get("module_ids") or []) if str(x).isdigit()]
            if module_id is None or module_id in modules:
                exams[i] = (name, modules)
    for asg_id, uid, asg_status, assigned_at, inst_id, aid, opens_at, closes_at in rows:
        if aid not in exams:
            continue
        att = attempts.get(asg_id)
        # A result with no marks available (max 0) is stored as 0 %: it is a completed examination, not a score.
        evaluated = bool(att and att[10] is not None and (att[7] or 0) > 0)
        if att and (evaluated or att[3] in ("submitted", "evaluated")):
            status = "completed"
        elif att:
            status = "in_progress"
        elif asg_status == "missed" or clock.aware(closes_at) <= now:
            status = "missed"
        else:
            status = "pending"
        submitted = _local(db, att[5]) if att else None
        started = _local(db, att[4]) if att else None
        scheduled = _local(db, opens_at)
        when = submitted if (status == "completed" and submitted) else scheduled
        out[uid].append({
            "assignment_id": asg_id, "instance_id": inst_id, "assessment_id": aid, "examination": exams[aid][0],
            "module_ids": exams[aid][1], "assigned_at": _local(db, assigned_at), "scheduled_at": scheduled,
            "closes_at": _local(db, closes_at), "attempted_at": started, "submitted_at": submitted, "status": status,
            "evaluated": evaluated, "attempt_id": att[0] if att else None,
            "marks": round(att[6], 2) if evaluated else None, "total_marks": round(att[7], 2) if evaluated else None,
            "percentage": round(att[8], 1) if evaluated else None,
            "result": ("pass" if att[9] else "fail") if evaluated else None,
            "duration_seconds": int((submitted - started).total_seconds()) if submitted and started else None,
            "day": when.date(),
        })
    for recs in out.values():
        recs.sort(key=lambda r: (r["scheduled_at"], r["assignment_id"]))
    return out


def for_skill(db: Session, recs: dict[int, list[dict]], skill_id: int) -> dict[int, list[dict]]:
    """Only the examinations that tested this skill, each scored on that skill alone."""
    ids = [r["attempt_id"] for rs in recs.values() for r in rs if r["evaluated"]]
    scored: dict[int, float] = {}
    for chunk in _chunks(ids):
        for attempt_id, per_skill in db.execute(select(EvaluationResult.attempt_id, EvaluationResult.per_skill)
                                                .where(EvaluationResult.attempt_id.in_(chunk))):
            got = (per_skill or {}).get(str(skill_id))
            if isinstance(got, dict) and got.get("percentage") is not None:
                scored[attempt_id] = round(float(got["percentage"]), 1)
    return {uid: kept for uid, rs in recs.items()
            if (kept := [{**r, "percentage": scored[r["attempt_id"]]} for r in rs if r["attempt_id"] in scored])}


def _verified(db: Session, user_ids: list[int], skill_id: int | None = None) -> dict[int, list[int]]:
    """Official skill levels (set by an authorised reviewer), never the person's own rating."""
    out: dict[int, list[int]] = defaultdict(list)
    for chunk in _chunks(user_ids):
        q = select(EmployeeSkillProfile.user_id, EmployeeSkillProfile.current_level).where(
            EmployeeSkillProfile.user_id.in_(chunk), EmployeeSkillProfile.current_level.is_not(None))
        for uid, level in db.execute(q.where(EmployeeSkillProfile.skill_id == skill_id) if skill_id else q):
            out[uid].append(level)
    return out


def stats(recs: list[dict]) -> dict:
    scores = [r["percentage"] for r in recs if r["evaluated"]]
    count = lambda s: sum(1 for r in recs if r["status"] == s)  # noqa: E731
    return {"total": len(recs), "completed": count("completed"), "pending": count("pending"),
            "in_progress": count("in_progress"), "missed": count("missed"), "evaluated": len(scores),
            "average": _mean(scores), "highest": max(scores) if scores else None,
            "lowest": min(scores) if scores else None,
            "marks": round(sum(r["marks"] for r in recs if r["evaluated"]), 2),
            "max_marks": round(sum(r["total_marks"] for r in recs if r["evaluated"]), 2)}


def _avg(recs: list[dict], start: date, end: date) -> tuple[float | None, int]:
    """Average of evaluated records whose day is in [start, end] (inclusive), and how many there were."""
    scores = [r["percentage"] for r in recs if r["evaluated"] and start <= r["day"] <= end]
    return _mean(scores), len(scores)


def trend_of(recs: list[dict]) -> str | None:
    weeks: dict[date, list[float]] = defaultdict(list)
    for r in recs:
        if r["evaluated"]:
            weeks[monday(r["day"])].append(r["percentage"])
    if len(weeks) < 2:
        return None
    last, prev = sorted(weeks)[-1], sorted(weeks)[-2]
    change = sum(weeks[last]) / len(weeks[last]) - sum(weeks[prev]) / len(weeks[prev])
    return "improving" if change >= TREND_POINTS else "declining" if change <= -TREND_POINTS else "stable"


def _month_bounds(d: date) -> tuple[date, date]:
    first = d.replace(day=1)
    nxt = (first.replace(year=first.year + 1, month=1) if first.month == 12 else first.replace(month=first.month + 1))
    return first, nxt - timedelta(days=1)


def _current(db: Session, recs: list[dict]) -> dict:
    """This week, last week, this month and the trend - always relative to today, whatever the date filter."""
    t = today(db)
    w = monday(t)
    m0, m1 = _month_bounds(t)
    return {"this_week": _avg(recs, w, w + timedelta(days=6))[0],
            "last_week": _avg(recs, w - timedelta(days=7), w - timedelta(days=1))[0],
            "month": _avg(recs, m0, m1)[0], "trend": trend_of(recs)}


def _status(s: dict) -> str:
    if not s["total"]:
        return "no_exams"
    if (s["average"] is not None and s["average"] < ATTENTION_BELOW) or s["missed"] >= ATTENTION_MISSED:
        return "attention"
    return "pending" if s["pending"] or s["in_progress"] else "active"


def _person(p: dict) -> dict:
    return {"id": p["id"], "employee_code": p.get("employee_code"), "name": p["name"], "email": p["email"],
            "department_id": p["department_id"], "department": p["department"], "designation": p["designation"]}


def _sorted(rows: list[dict], sort: str, order: str) -> list[dict]:
    """None always last; ties by name."""
    rows = sorted(rows, key=lambda r: r["name"].lower())
    has = [r for r in rows if r.get(sort) is not None]
    none = [r for r in rows if r.get(sort) is None]
    key = (lambda r: r[sort].lower()) if sort in ("name", "department") else (lambda r: r[sort])
    return sorted(has, key=key, reverse=order == "desc") + none


def _page(rows: list[dict], p: PageParams, **extra) -> dict:
    items = rows[p.offset:p.offset + p.page_size] if p.paged else rows
    return envelope(items, len(rows), p, **extra)


# ---------------------------------------------------------------- master table

def employees(db: Session, cu: CurrentUser, p: PageParams, *, q=None, department_id=None, module_id=None,
              assessment_id=None, start=None, end=None, status=None, min_score=None, max_score=None, trend=None,
              sort="name", order="asc", designation_id=None, skill_id=None, user_id=None) -> dict:
    if sort not in SORTS:
        raise HTTPException(422, f"sort must be one of: {', '.join(SORTS)}")
    s = _day(start, "start") if start else None
    e = _day(end, "end") if end else None
    if s and e and s > e:
        raise HTTPException(422, "start must be on or before end")
    people = people_for(db, cu, department_id, q, user_id=user_id, designation_id=designation_id)
    recs = records(db, list(people), module_id, assessment_id)
    if skill_id is not None:
        recs = for_skill(db, recs, skill_id)
        people = {i: p for i, p in people.items() if i in recs}
    rows = []
    for uid, person in people.items():
        mine = recs.get(uid, [])
        ranged = [r for r in mine if (not s or r["day"] >= s) and (not e or r["day"] <= e)]
        st = stats(ranged)
        done = [r["submitted_at"] for r in ranged if r["status"] == "completed" and r["submitted_at"]]
        row = {**_person(person), **st, **_current(db, mine), "last_exam_at": max(done) if done else None}
        scored = [r for r in ranged if r["evaluated"]]
        row["latest"] = max(scored, key=lambda r: r["submitted_at"])["percentage"] if scored else None
        row["status"] = _status(st)
        rows.append(row)
    if status:
        rows = [r for r in rows if r["status"] == status]
    if min_score is not None:
        rows = [r for r in rows if r["average"] is not None and r["average"] >= min_score]
    if max_score is not None:
        rows = [r for r in rows if r["average"] is not None and r["average"] <= max_score]
    if trend:
        rows = [r for r in rows if r["trend"] == trend]
    rows = _sorted(rows, sort, order)
    scores = [x["percentage"] for r in rows for x in recs.get(r["id"], [])
              if x["evaluated"] and (not s or x["day"] >= s) and (not e or x["day"] <= e)]
    summary = {"employees": len(rows), "evaluated": len(scores), "average": _mean(scores),
               "completed": sum(r["completed"] for r in rows), "pending": sum(r["pending"] + r["in_progress"] for r in rows),
               "missed": sum(r["missed"] for r in rows),
               "attention": sum(1 for r in rows if r["status"] == "attention")}
    out = _page(rows, p, summary=summary, rules={"attention_below": ATTENTION_BELOW, "attention_missed": ATTENTION_MISSED,
                                                 "trend_points": TREND_POINTS})
    shown = [r["id"] for r in out["items"]]
    levels = _verified(db, shown, skill_id)
    flags = _flags_by_person(db, cu, shown, s, e, None if module_id is None and assessment_id is None
                             else {r["instance_id"] for rs in recs.values() for r in rs})
    for r in out["items"]:
        mine = levels.get(r["id"], [])
        r["verified_level"], r["verified_skills"] = _mean(mine), len(mine)
        r["flags"], r["flags_open"] = flags.get(r["id"], (0, 0)) if flags is not None else (None, None)
    return out


# ---------------------------------------------------------------- weekly

def weekly(db: Session, cu: CurrentUser, p: PageParams, *, week=None, q=None, department_id=None, module_id=None,
           assessment_id=None) -> dict:
    ws = monday(_day(week, "week") if week else today(db))
    we, ps = ws + timedelta(days=6), ws - timedelta(days=7)
    people = people_for(db, cu, department_id, q)
    recs = records(db, list(people), module_id, assessment_id)
    rows = []
    for uid, person in people.items():
        mine = recs.get(uid, [])
        st = stats([r for r in mine if ws <= r["day"] <= we])
        prev = _avg(mine, ps, ws - timedelta(days=1))[0]
        rows.append({**_person(person), "assigned": st["total"], "completed": st["completed"],
                     "pending": st["pending"] + st["in_progress"], "missed": st["missed"], "evaluated": st["evaluated"],
                     "marks": st["marks"], "max_marks": st["max_marks"], "average": st["average"], "previous": prev,
                     "change": round(st["average"] - prev, 1) if st["average"] is not None and prev is not None else None})
    rows = _sorted(rows, "name", "asc")
    return _page(rows, p, week_start=ws.isoformat(), week_end=we.isoformat(), previous_week=ps.isoformat(),
                 next_week=(ws + timedelta(days=7)).isoformat(), current_week=monday(today(db)).isoformat())


# ---------------------------------------------------------------- score matrix

def _columns(db: Session, granularity: str, month: str | None, year: int | None) -> tuple[list[dict], date, date, str]:
    t = today(db)
    if granularity == "week":
        try:
            first = date.fromisoformat(f"{month}-01") if month else t.replace(day=1)
        except ValueError:
            raise HTTPException(422, "month must be YYYY-MM")
        m0, m1 = _month_bounds(first)
        cols, w = [], monday(m0)
        while w <= m1:
            end = w + timedelta(days=6)
            cols.append({"start": w.isoformat(), "end": end.isoformat(),
                         "label": f"{w.day} {MONTHS[w.month - 1]} – {end.day} {MONTHS[end.month - 1]}"})
            w += timedelta(days=7)
        return cols, m0, m1, f"{FULL_MONTHS[m0.month - 1]} {m0.year}"
    y = year or t.year
    if not 2000 <= y <= 2100:
        raise HTTPException(422, "year is out of range")
    if granularity == "month":
        cols = []
        for m in range(1, 13):
            a, b = _month_bounds(date(y, m, 1))
            cols.append({"start": a.isoformat(), "end": b.isoformat(), "label": MONTHS[m - 1]})
    else:
        cols = []
        for qn in range(4):
            a = date(y, qn * 3 + 1, 1)
            b = _month_bounds(date(y, qn * 3 + 3, 1))[1]
            cols.append({"start": a.isoformat(), "end": b.isoformat(), "label": f"Q{qn + 1}"})
    return cols, date(y, 1, 1), date(y, 12, 31), str(y)


def matrix(db: Session, cu: CurrentUser, p: PageParams, *, granularity="week", month=None, year=None, q=None,
           department_id=None, module_id=None, assessment_id=None) -> dict:
    if granularity not in ("week", "month", "quarter"):
        raise HTTPException(422, "granularity must be week, month or quarter")
    cols, o0, o1, label = _columns(db, granularity, month, year)
    people = people_for(db, cu, department_id, q)
    recs = records(db, list(people), module_id, assessment_id)
    rows = []
    for uid, person in people.items():
        mine = recs.get(uid, [])
        cells = []
        for c in cols:
            avg, n = _avg(mine, date.fromisoformat(c["start"]), date.fromisoformat(c["end"]))
            cells.append({"average": avg, "count": n})
        overall, n = _avg(mine, o0, o1)
        rows.append({**_person(person), "cells": cells, "overall": overall, "overall_count": n})
    rows = _sorted(rows, "name", "asc")
    return _page(rows, p, granularity=granularity, columns=cols, overall_label=label,
                 period_start=o0.isoformat(), period_end=o1.isoformat())


# ---------------------------------------------------------------- one employee

def employee(db: Session, cu: CurrentUser, user_id: int, p: PageParams) -> dict:
    people = people_for(db, cu, user_id=user_id, active_only=False)
    if user_id not in people:
        raise HTTPException(404, "Employee not found")
    mine = records(db, [user_id]).get(user_id, [])
    names = {m.id: m.name for m in db.scalars(select(WorkModule).where(
        WorkModule.id.in_({i for r in mine for i in r["module_ids"]} or {0})))}
    history = [{k: v for k, v in r.items() if k not in ("day", "module_ids")}
               | {"modules": [names[i] for i in r["module_ids"] if i in names]}
               for r in sorted(mine, key=lambda r: (r["scheduled_at"], r["assignment_id"]), reverse=True)]
    t = today(db)
    weeks = []
    for i in range(11, -1, -1):
        w = monday(t) - timedelta(days=7 * i)
        avg, n = _avg(mine, w, w + timedelta(days=6))
        weeks.append({"start": w.isoformat(), "label": f"{w.day} {MONTHS[w.month - 1]}", "average": avg, "count": n})
    months, y, m = [], t.year, t.month
    for _ in range(12):
        a, b = _month_bounds(date(y, m, 1))
        avg, n = _avg(mine, a, b)
        months.append({"start": a.isoformat(), "label": f"{MONTHS[m - 1]} {y}", "average": avg, "count": n})
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    by_module: dict[str, list[float]] = defaultdict(list)
    for r in mine:
        if r["evaluated"]:
            for i in r["module_ids"]:
                if i in names:
                    by_module[names[i]].append(r["percentage"])
    st = stats(mine)
    return {"employee": {**_person(people[user_id]), "status": people[user_id]["status"],
                         "joining_date": people[user_id].get("joining_date")},
            "summary": {**st, **_current(db, mine), "status": _status(st)},
            "weekly": weeks, "monthly": list(reversed(months)),
            "modules": sorted(({"module": k, "average": _mean(v), "count": len(v)} for k, v in by_module.items()),
                              key=lambda x: x["module"].lower()),
            "history": _page(history, p)}


# ---------------------------------------------------------------- filter options

def options(db: Session, cu: CurrentUser) -> dict:
    """Modules and examinations that the people in scope have actually been assigned, for the filter lists."""
    people = people_for(db, cu, active_only=False)
    recs = [r for rs in records(db, list(people)).values() for r in rs]
    exams = {r["assessment_id"]: r["examination"] for r in recs}
    mids = {i for r in recs for i in r["module_ids"]}
    modules = {m.id: m.name for m in db.scalars(select(WorkModule).where(WorkModule.id.in_(mids or {0})))}
    by_name = lambda d: sorted(({"id": k, "name": v} for k, v in d.items()), key=lambda x: (x["name"].lower(), x["id"]))  # noqa: E731
    return {"modules": by_name(modules), "examinations": by_name(exams)}


# ---------------------------------------------------------------- the employee's own view

def my_progress(db: Session, user_id: int) -> dict:
    """The signed-in employee's own examinations: counts by state, 12 weeks, 12 months and the same summary an
    administrator sees - except that a result which has not been released to the employee yet carries no score."""
    from ..evaluation.service import result_visible
    mine = records(db, [user_id]).get(user_id, [])
    held = [r for r in mine if r["evaluated"]]
    if held:
        attempts = {a.id: a for a in db.scalars(select(Attempt).where(Attempt.id.in_([r["attempt_id"] for r in held])))}
        insts = {i.id: i for i in db.scalars(select(AssessmentInstance).where(
            AssessmentInstance.id.in_({r["instance_id"] for r in held})))}
        for r in held:
            if not result_visible(attempts[r["attempt_id"]], insts[r["instance_id"]]):
                r.update(evaluated=False, marks=None, total_marks=None, percentage=None, result=None)
    now_local = clock.now().astimezone(tz(db))
    counts = {"upcoming": 0, "available": 0, "in_progress": 0, "completed": 0, "missed": 0}
    for r in mine:
        key = r["status"] if r["status"] != "pending" else ("upcoming" if r["scheduled_at"] > now_local else "available")
        counts[key] += 1
    t = today(db)
    weekly = []
    for i in range(11, -1, -1):
        w = monday(t) - timedelta(days=7 * i)
        avg, n = _avg(mine, w, w + timedelta(days=6))
        weekly.append({"start": w.isoformat(), "label": f"{w.day} {MONTHS[w.month - 1]}", "average": avg, "count": n})
    monthly, y, m = [], t.year, t.month
    for _ in range(12):
        a, b = _month_bounds(date(y, m, 1))
        avg, n = _avg(mine, a, b)
        monthly.append({"start": a.isoformat(), "label": f"{MONTHS[m - 1]} {y}", "average": avg, "count": n})
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    st = stats(mine)
    return {"counts": counts, "summary": {**st, **_current(db, mine)}, "weekly": weekly, "monthly": list(reversed(monthly))}


# ---------------------------------------------------------------- dashboard summary

DISTRIBUTION = (("Below 50%", 0, 50), ("50–69%", 50, 70), ("70–84%", 70, 85), ("85–100%", 85, 101))
FLAG_KINDS = (("tab_switch", ("tab", "blur", "focus", "visibility", "fullscreen", "window")),
              ("camera", ("camera", "face", "video", "person", "gaze")),
              ("microphone", ("mic", "audio", "voice", "noise", "speech")))


def flag_kind(event_type: str) -> str:
    t = (event_type or "").lower()
    return next((kind for kind, words in FLAG_KINDS if any(w in t for w in words)), "other")


def _flag_rows(db: Session, cu: CurrentUser, user_ids: list[int], s: date | None, e: date | None,
               instance_ids: set[int] | None = None) -> list[tuple] | None:
    """(event type, review status, person, time) of the integrity incidents. None when the caller may not see them."""
    if not cu.has("integrity.view"):
        return None
    from datetime import time, timezone
    from sqlalchemy import func
    from ...models import ProctoringEvent
    from ..integrity import engine
    from ..integrity.scope import build
    z = tz(db)
    who = func.coalesce(Attempt.user_id, ProctoringEvent.user_id)
    q = (select(ProctoringEvent.event_type, ProctoringEvent.review_status, who, ProctoringEvent.at)
         .outerjoin(Attempt, Attempt.id == ProctoringEvent.attempt_id).where(*engine.incident_filter()))
    if s:
        q = q.where(ProctoringEvent.at >= datetime.combine(s, time.min, z).astimezone(timezone.utc))
    if e:
        q = q.where(ProctoringEvent.at < datetime.combine(e + timedelta(days=1), time.min, z).astimezone(timezone.utc))
    if (clause := build(db, cu).event_clause()) is not None:
        q = q.where(clause)
    if instance_ids is not None:   # a module or examination filter is on: only flags from those sessions
        q = q.where(ProctoringEvent.instance_id.in_(instance_ids or {-1}))
    if len(user_ids) <= 900:
        q = q.where(who.in_(user_ids or [-1]))
    allowed = set(user_ids)
    return [r for r in db.execute(q.order_by(ProctoringEvent.at.desc()).limit(50000)) if r[2] in allowed]


def _flags(rows: list[tuple] | None) -> dict | None:
    """Integrity incidents by kind. None when the caller may not see integrity data."""
    if rows is None:
        return None
    out = {"total": 0, "tab_switch": 0, "camera": 0, "microphone": 0, "other": 0, "pending_review": 0}
    for event_type, review, _uid, _at in rows:
        out["total"] += 1
        out[flag_kind(event_type)] += 1
        out["pending_review"] += review in (None, "pending")
    return out


def _flags_by_person(db: Session, cu: CurrentUser, user_ids: list[int], s: date | None, e: date | None,
                     instance_ids: set[int] | None = None) -> dict[int, tuple[int, int]] | None:
    """{person: (incidents, of which waiting for review)}; None without integrity access."""
    rows = _flag_rows(db, cu, user_ids, s, e, instance_ids)
    if rows is None:
        return None
    out: dict[int, tuple[int, int]] = {}
    for _type, review, uid, _at in rows:
        n, waiting = out.get(uid, (0, 0))
        out[uid] = (n + 1, waiting + (review in (None, "pending")))
    return out


def _flag_weeks(db: Session, rows: list[tuple] | None, weeks: list[date]) -> list[dict] | None:
    """Flags by the week they were raised in, and how many of those a person has decided on."""
    if rows is None:
        return None
    out = {w: {"start": w.isoformat(), "label": _week_label(w), "raised": 0, "reviewed": 0} for w in weeks}
    for _type, review, _uid, at in rows:
        if (row := out.get(monday(_local(db, at).date()))) is not None:
            row["raised"] += 1
            row["reviewed"] += review not in (None, "pending")
    return list(out.values())


def _week_label(w: date) -> str:
    return f"{w.day} {MONTHS[w.month - 1]}"


STRONG, DEVELOPING = 80.0, 50.0


def _skill_bands(db: Session, recs: dict[int, list[dict]]) -> list[dict]:
    """Per skill: how many people score strongly (80 % or more), are developing (50 % or more) or need work, by each
    person's average on that skill. Examination evidence only; official levels are decided by a reviewer."""
    from ...models import Skill
    owner = {r["attempt_id"]: uid for uid, rs in recs.items() for r in rs if r["evaluated"]}
    scores: dict[int, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    for chunk in _chunks(list(owner)):
        for attempt_id, per_skill in db.execute(select(EvaluationResult.attempt_id, EvaluationResult.per_skill)
                                                .where(EvaluationResult.attempt_id.in_(chunk))):
            for key, v in (per_skill or {}).items():
                if str(key).isdigit() and isinstance(v, dict) and v.get("percentage") is not None:
                    scores[int(key)][owner[attempt_id]].append(float(v["percentage"]))
    names = dict(db.execute(select(Skill.id, Skill.name).where(Skill.id.in_(list(scores) or [-1]))).all())
    out = []
    for sid, people in scores.items():
        if sid not in names:
            continue
        means = [sum(v) / len(v) for v in people.values()]
        strong, ok = sum(m >= STRONG for m in means), sum(m >= DEVELOPING for m in means)
        out.append({"skill_id": sid, "skill": names[sid], "average": _mean(means), "employees": len(means),
                    "strong": strong, "developing": ok - strong, "needs_work": len(means) - ok})
    return sorted(out, key=lambda x: (-x["employees"], x["skill"].lower()))


def _progress(recs: dict[int, list[dict]], months: list[tuple[str, date, date]]) -> list[dict]:
    """Per month: people whose average rose, held or fell against their own last month with a result."""
    out = {label: {"label": label, "improved": 0, "steady": 0, "fell": 0} for label, _, _ in months}
    for rs in recs.values():
        last = None
        for label, a, b in months:
            avg, n = _avg(rs, a, b)
            if not n:
                continue
            if last is not None:
                d = avg - last
                out[label]["improved" if d >= TREND_POINTS else "fell" if d <= -TREND_POINTS else "steady"] += 1
            last = avg
    return list(out.values())


def _completion(recs: list[dict], start: date, end: date) -> dict:
    """Examinations of the period by outcome, on the same day rule as the averages."""
    inside = [r["status"] for r in recs if start <= r["day"] <= end]
    return {"assigned": len(inside), "completed": inside.count("completed"), "missed": inside.count("missed")}


def summary(db: Session, cu: CurrentUser, *, start=None, end=None, department_id=None, user_id=None, module_id=None,
            assessment_id=None, designation_id=None, skill_id=None) -> dict:
    """Dashboard figures for a period (default: the last 30 days), with the equally long period before it."""
    t = today(db)
    e = _day(end, "end") if end else t
    s = _day(start, "start") if start else e - timedelta(days=29)
    if s > e:
        raise HTTPException(422, "start must be on or before end")
    days = (e - s).days + 1
    ps, pe = s - timedelta(days=days), s - timedelta(days=1)
    # Current employees only: people who left (deactivated), were rejected or were deleted are not counted.
    everyone = {i: p for i, p in people_for(db, cu, department_id, user_id=user_id, active_only=False,
                                                      designation_id=designation_id).items()
                if p["status"] not in ("inactive", "rejected", "deleted")}
    people = {i: p for i, p in everyone.items() if p["status"] == "active"}
    recs = records(db, list(people), module_id, assessment_id)
    if skill_id is not None:
        recs = for_skill(db, recs, skill_id)
    flat = [r for rs in recs.values() for r in rs]
    cur = [r for r in flat if s <= r["day"] <= e]
    prev = [r for r in flat if ps <= r["day"] <= pe]
    now_local = clock.now().astimezone(tz(db))
    st, pst = stats(cur), stats(prev)
    activity = {"scheduled": 0, "available": 0, "in_progress": 0, "completed": 0, "missed": 0}
    for r in cur:
        key = r["status"] if r["status"] != "pending" else ("scheduled" if r["scheduled_at"] > now_local else "available")
        activity[key] += 1
    scores = [r["percentage"] for r in cur if r["evaluated"]]
    weekly = []
    for i in range(11, -1, -1):
        w = monday(t) - timedelta(days=7 * i)
        avg, n = _avg(flat, w, w + timedelta(days=6))
        weekly.append({"start": w.isoformat(), "label": _week_label(w), "average": avg, "count": n,
                       **_completion(flat, w, w + timedelta(days=6))})
    monthly, bounds, y, m = [], [], t.year, t.month
    for _ in range(12):
        a, b = _month_bounds(date(y, m, 1))
        bounds.append((f"{MONTHS[m - 1]} {y}", a, b))
        avg, n = _avg(flat, a, b)
        monthly.append({"start": a.isoformat(), "label": f"{MONTHS[m - 1]} {y}", "average": avg, "count": n,
                        **_completion(flat, a, b)})
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    ranked, attention, by_dept = [], 0, defaultdict(lambda: {"scores": [], "assigned": 0, "completed": 0, "missed": 0})
    for uid, person in people.items():
        mine = [r for r in recs.get(uid, []) if s <= r["day"] <= e]
        ps_ = stats(mine)
        attention += _status(ps_) == "attention"
        d = by_dept[person["department"] or "No department"]
        d["assigned"] += ps_["total"]
        d["completed"] += ps_["completed"]
        d["missed"] += ps_["missed"]
        d["scores"] += [r["percentage"] for r in mine if r["evaluated"]]
        if ps_["evaluated"]:
            ranked.append({**_person(person), "average": ps_["average"], "evaluated": ps_["evaluated"],
                           "marks": ps_["marks"], "max_marks": ps_["max_marks"]})
    ranked.sort(key=lambda r: (-r["average"], r["name"].lower()))
    over = [r for r in cur if r["status"] in ("completed", "missed")]
    weeks = [monday(t) - timedelta(days=7 * i) for i in range(11, -1, -1)]
    only = {r["instance_id"] for r in flat} if (module_id or assessment_id or skill_id) else None
    flag_rows = _flag_rows(db, cu, list(people), min(s, weeks[0]), max(e, t), only)
    in_period = None if flag_rows is None else [r for r in flag_rows if s <= _local(db, r[3]).date() <= e]
    return {
        "period": {"start": s.isoformat(), "end": e.isoformat(), "days": days},
        "kpis": {"employees": len(everyone), "active_employees": len(people),
                 "examinations": len({r["instance_id"] for r in cur}), "completed": st["completed"],
                 "upcoming": sum(1 for r in flat if r["status"] == "pending" and r["scheduled_at"] > now_local),
                 "average": st["average"], "evaluated": st["evaluated"], "attention": attention,
                 # Sessions whose start has passed; completion looks only at examinations whose time is over.
                 "conducted": len({r["instance_id"] for r in cur if r["scheduled_at"] <= now_local}),
                 "completion_rate": round(100 * st["completed"] / len(over), 1) if over and skill_id is None else None,
                 "highest": st["highest"], "lowest": st["lowest"]},
        "previous": {"start": ps.isoformat(), "end": pe.isoformat(), "completed": pst["completed"],
                     "conducted": len({r["instance_id"] for r in prev}),
                     "average": pst["average"], "evaluated": pst["evaluated"]},
        "activity": activity,
        "distribution": [{"label": label, "count": sum(1 for v in scores if lo <= v < hi)} for label, lo, hi in DISTRIBUTION],
        "pass_fail": {"passed": sum(1 for r in cur if r["result"] == "pass"), "failed": sum(1 for r in cur if r["result"] == "fail")},
        "weekly": weekly, "monthly": list(reversed(monthly)),
        "departments": sorted(({"department": k, "average": _mean(v["scores"]), "evaluated": len(v["scores"]),
                                "assigned": v["assigned"], "completed": v["completed"],
                                "completion": round(100 * v["completed"] / (v["completed"] + v["missed"]), 1)
                                if v["completed"] + v["missed"] and skill_id is None else None}
                               for k, v in by_dept.items()), key=lambda x: x["department"].lower()),
        "employees": ranked[:10], "employees_lowest": list(reversed(ranked[-5:])) if len(ranked) > 10 else [],
        "flags": _flags(in_period), "flag_weeks": _flag_weeks(db, flag_rows, weeks),
        "skills": _skill_bands(db, {uid: [r for r in rs if s <= r["day"] <= e] for uid, rs in recs.items()}),
        "progress": _progress(recs, list(reversed(bounds)))[-6:],
    }


# ---------------------------------------------------------------- export

def _safe(v) -> str:
    """CSV cell: dates as text, empty for None, and no spreadsheet formulas."""
    if v is None:
        return ""
    if isinstance(v, datetime):
        v = v.strftime("%Y-%m-%d %H:%M")
    s = str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") and not isinstance(v, (int, float)) else s


def to_csv(title: str, header: list[str], rows: list[list]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow([f"TALVO — Talent Assessment & Development Platform — {title}"])
    w.writerow([f"Generated {clock.now().strftime('%Y-%m-%d %H:%M')} UTC"])
    w.writerow(header)
    for r in rows:
        w.writerow([_safe(v) for v in r])
    return buf.getvalue()


def employees_csv(out: dict) -> str:
    head = ["Employee ID", "Employee", "Department", "Total exams", "Completed", "Pending", "Missed", "Evaluated",
            "Average %", "Highest %", "Lowest %", "This week %", "Last week %", "This month %", "Trend", "Last exam", "Status"]
    return to_csv("Employee performance", head, [
        [r["employee_code"] or r["id"], r["name"], r["department"], r["total"], r["completed"],
         r["pending"] + r["in_progress"], r["missed"], r["evaluated"], r["average"], r["highest"], r["lowest"],
         r["this_week"], r["last_week"], r["month"], r["trend"], r["last_exam_at"], r["status"]] for r in out["items"]])


def weekly_csv(out: dict) -> str:
    head = ["Employee ID", "Employee", "Department", "Assigned", "Completed", "Pending", "Missed", "Marks", "Total marks",
            "Average %", "Previous week %", "Change"]
    return to_csv(f"Weekly performance {out['week_start']} to {out['week_end']}", head, [
        [r["employee_code"] or r["id"], r["name"], r["department"], r["assigned"], r["completed"], r["pending"],
         r["missed"], r["marks"], r["max_marks"], r["average"], r["previous"], r["change"]] for r in out["items"]])


def matrix_csv(out: dict) -> str:
    head = ["Employee ID", "Employee", "Department"] + [c["label"] for c in out["columns"]] + [out["overall_label"]]
    return to_csv(f"Score matrix ({out['granularity']}) {out['overall_label']}", head, [
        [r["employee_code"] or r["id"], r["name"], r["department"]] + [c["average"] for c in r["cells"]] + [r["overall"]]
        for r in out["items"]])


def history_csv(out: dict) -> str:
    head = ["Examination", "Modules", "Assigned", "Scheduled", "Attempted", "Status", "Marks", "Total marks",
            "Percentage", "Duration (min)", "Result"]
    return to_csv(f"Examination history — {out['employee']['name']}", head, [
        [h["examination"], ", ".join(h["modules"]), h["assigned_at"], h["scheduled_at"], h["attempted_at"],
         h["status"], h["marks"], h["total_marks"], h["percentage"],
         round(h["duration_seconds"] / 60, 1) if h["duration_seconds"] is not None else None, h["result"]]
        for h in out["history"]["items"]])

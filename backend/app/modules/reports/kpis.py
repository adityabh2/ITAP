"""Headline KPIs for the Home dashboard: month-by-month series behind the KPI cards and charts.

Read-only and limited to the caller's people (the same scope as the other dashboards). Every figure is computed from
stored records:
  - headcount: people whose account is active and existed at the end of the month;
  - new people: by joining date (or account creation when no joining date is recorded);
  - deactivated: accounts now inactive whose last change falls in the month (there is no separate exit date);
  - exam figures: submitted attempts with an evaluation result, by submission time;
  - completion: assignments of sessions that closed in the month, completed versus missed.
"""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import Assessment, AssessmentAssignment, AssessmentInstance, Attempt, EvaluationResult, User
from .service import _people


def _month_start(d: date) -> datetime:
    return datetime(d.year, d.month, 1, tzinfo=timezone.utc)


def _add_months(d: datetime, n: int) -> datetime:
    m = d.month - 1 + n
    return d.replace(year=d.year + m // 12, month=m % 12 + 1, day=1)


def _key(dt: datetime) -> str:
    return f"{dt.year:04d}-{dt.month:02d}"


def _avg(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 1) if xs else None


def _change(cur: float | None, prev: float | None) -> float | None:
    """Percent change; None when there is nothing to compare with."""
    if cur is None or not prev:
        return None
    return round((cur - prev) / prev * 100, 1)


def kpis(db: Session, cu: CurrentUser, month: str | None = None) -> dict:
    now = clock.now()
    if month:
        y, m = (int(x) for x in month.split("-"))
        sel = datetime(y, m, 1, tzinfo=timezone.utc)
    else:
        sel = _month_start(now.date())
    months = [_add_months(sel, -i) for i in range(5, -1, -1)]  # six months ending with the selected one
    bounds = [(ms, _add_months(ms, 1)) for ms in months]
    first, end = bounds[0][0], bounds[-1][1]

    people = _people(db, cu, active_only=False)
    ids = list(people)
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}

    def joined(uid: int) -> datetime:
        jd = people[uid].get("joining_date")
        if jd:
            return datetime(jd.year, jd.month, jd.day, tzinfo=timezone.utc)
        return clock.aware(users[uid].created_at)

    headcount, new, left = [], [], []
    for s, e in bounds:
        headcount.append(sum(1 for uid, u in users.items() if u.status == "active" and joined(uid) < e))
        new.append(sum(1 for uid, u in users.items() if u.status not in ("deleted", "candidate") and s <= joined(uid) < e))
        left.append(sum(1 for u in users.values() if u.status == "inactive" and s <= clock.aware(u.updated_at) < e))

    # Exam results in the six months (plus the last 30 days for the activity chart).
    since = min(first, now - timedelta(days=31))
    rows = list(db.execute(
        select(Attempt.submitted_at, Attempt.submit_reason, EvaluationResult.percentage, EvaluationResult.passed,
               EvaluationResult.review_status)
        .join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
        .where(Attempt.user_id.in_(ids), Attempt.submitted_at >= since))) if ids else []
    by_month: dict[str, list[float]] = defaultdict(list)
    for at, _, pct_, _, _ in rows:
        by_month[_key(clock.aware(at))].append(pct_)
    score = [_avg(by_month.get(_key(s), [])) for s, _ in bounds]
    exams = [len(by_month.get(_key(s), [])) for s, _ in bounds]

    # Daily activity, last 30 days: exams completed and passed.
    today = now.date()
    days = [today - timedelta(days=i) for i in range(29, -1, -1)]
    done_day, pass_day = Counter(), Counter()
    for at, _, _, passed, _ in rows:
        d = clock.aware(at).date()
        done_day[d] += 1
        if passed:
            pass_day[d] += 1
    activity = [{"date": d.isoformat(), "completed": done_day[d], "passed": pass_day[d]} for d in days]

    # Pass rate over the last 30 days.
    recent = [r for r in rows if clock.aware(r[0]) >= now - timedelta(days=30)]
    review = sum(1 for r in recent if r[4] == "under_review")
    passed = sum(1 for r in recent if r[3] and r[4] != "under_review")
    failed = len(recent) - passed - review
    outcome = {"passed": passed, "failed": failed, "under_review": review, "total": len(recent),
               "pass_rate": round(passed / len(recent) * 100, 1) if recent else None}

    # Completed versus missed, by the month the session closed.
    asg = list(db.execute(
        select(AssessmentInstance.closes_at, AssessmentAssignment.status)
        .join(AssessmentAssignment, AssessmentAssignment.instance_id == AssessmentInstance.id)
        .where(AssessmentAssignment.user_id.in_(ids), AssessmentInstance.closes_at >= first,
               AssessmentInstance.closes_at < end, AssessmentInstance.status != "cancelled"))) if ids else []
    comp, miss = Counter(), Counter()
    for closes, st in asg:
        k = _key(clock.aware(closes))
        if st == "completed":
            comp[k] += 1
        elif st == "missed":
            miss[k] += 1
    completion = [{"month": _key(s), "completed": comp[_key(s)], "missed": miss[_key(s)]} for s, _ in bounds]
    c_tot, m_tot = sum(comp.values()), sum(miss.values())

    # Upcoming sessions in the next 30 days that involve the caller's people.
    up = list(db.execute(
        select(AssessmentInstance.id, AssessmentInstance.opens_at, AssessmentInstance.closes_at, Assessment.name,
               Assessment.mode, AssessmentAssignment.user_id)
        .join(Assessment, Assessment.id == AssessmentInstance.assessment_id)
        .join(AssessmentAssignment, AssessmentAssignment.instance_id == AssessmentInstance.id)
        .where(AssessmentInstance.status == "scheduled", AssessmentInstance.closes_at > now,
               AssessmentInstance.opens_at < now + timedelta(days=30), AssessmentAssignment.user_id.in_(ids))
        .order_by(AssessmentInstance.opens_at))) if ids else []
    sessions: dict[int, dict] = {}
    for iid, opens, closes, name, mode, uid in up:
        s = sessions.setdefault(iid, {"id": iid, "name": name, "mode": mode, "opens_at": clock.aware(opens).isoformat(),
                                      "closes_at": clock.aware(closes).isoformat(), "assignees": 0, "people": []})
        s["assignees"] += 1
        if len(s["people"]) < 3:
            s["people"].append(people[uid]["name"])

    def card(series: list, cur_idx: int = -1) -> dict:
        cur = series[cur_idx]
        prev = series[cur_idx - 1] if len(series) > 1 else None
        return {"value": cur, "change_pct": _change(cur, prev), "series": series}

    return {
        "month": _key(sel), "months": [_key(s) for s, _ in bounds],
        "generated_at": now.isoformat(),
        "headcount": card(headcount), "new_people": card(new), "deactivated": card(left),
        "average_score": card(score), "exams_completed": card(exams),
        "activity": activity, "outcome": outcome, "completion": completion,
        "completion_rate": round(c_tot / (c_tot + m_tot) * 100, 1) if (c_tot + m_tot) else None,
        "upcoming": list(sessions.values())[:8],
    }

"""Dashboards and reports. Every figure is computed from stored records, filtered to the caller's scope.

Read-only apart from the audit row written for every file export (report.export).
"""
import csv
import io
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import scoped_user_ids
from ...core.security import CurrentUser
from ...services.audit import audit
from ...models import (RATING_LABELS, Assessment, AssessmentAssignment, AssessmentInstance, Attempt, Department,
                      Designation, DevelopmentActivity, DevelopmentPlan, EmailNotificationJob, EmployeeGoal,
                      EmployeeProfile, EvaluationResult, MonthlyPerformanceReview, PerformanceReviewCycle,
                      ProctoringEvent, ReviewDecision, ReviewQueueItem, Skill, User)
from ..questions.service import question_analytics
from ..skills.service import skill_matrix
from ..work.service import summarize_work
from . import extra_reports
from .analytics import department_dashboard_extras


def _people(db: Session, cu: CurrentUser, department_id: int | None = None, designation_id: int | None = None,
            user_id: int | None = None, active_only: bool = True, perm: str = "reports.view") -> dict[int, dict]:
    scope = scoped_user_ids(db, cu, perm)
    q = select(User, EmployeeProfile).join(EmployeeProfile, EmployeeProfile.user_id == User.id)
    if active_only:
        q = q.where(User.status == "active")
    if scope is not None:
        q = q.where(User.id.in_(scope))
    if department_id:
        q = q.where(EmployeeProfile.department_id == department_id)
    if designation_id:
        q = q.where(EmployeeProfile.designation_id == designation_id)
    if user_id:
        q = q.where(User.id == user_id)
    depts = {d.id: d.name for d in db.scalars(select(Department))}
    desig = {d.id: d.name for d in db.scalars(select(Designation))}
    return {u.id: {"id": u.id, "name": u.full_name, "email": u.email, "status": u.status,
                   "department_id": p.department_id, "department": depts.get(p.department_id),
                   "designation": desig.get(p.designation_id), "manager_id": p.manager_id,
                   "employee_code": p.employee_code, "joining_date": p.joining_date}
            for u, p in db.execute(q)}


def _range(start: datetime | None, end: datetime | None) -> tuple[datetime, datetime]:
    e = clock.aware(end) if end else clock.now()
    s = clock.aware(start) if start else e - timedelta(days=30)
    return s, e


# ---------------------------------------------------------------- dashboards

def org_dashboard(db: Session, cu: CurrentUser, department_id: int | None = None, designation_id: int | None = None,
                  start: datetime | None = None, end: datetime | None = None) -> dict:
    s, e = _range(start, end)
    people = _people(db, cu, department_id, designation_id)
    ids = list(people)
    now = clock.now()
    res = list(db.execute(select(Attempt, EvaluationResult).join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
                          .where(Attempt.user_id.in_(ids), Attempt.submitted_at >= s, Attempt.submitted_at <= e)))
    asg = list(db.execute(select(AssessmentAssignment.status, AssessmentInstance.opens_at, AssessmentInstance.closes_at)
                          .join(AssessmentInstance, AssessmentInstance.id == AssessmentAssignment.instance_id)
                          .where(AssessmentAssignment.user_id.in_(ids))))
    reviews = list(db.execute(select(MonthlyPerformanceReview.status, PerformanceReviewCycle.period_month)
                              .join(PerformanceReviewCycle, PerformanceReviewCycle.id == MonthlyPerformanceReview.cycle_id)
                              .where(MonthlyPerformanceReview.user_id.in_(ids))))
    latest_month = max((m for _, m in reviews), default=None)
    month_reviews = [st for st, m in reviews if m == latest_month]
    dept_perf = {}
    for att, r in res:
        d = people[att.user_id]["department"] or "Unassigned"
        dept_perf.setdefault(d, []).append(r.percentage)
    gaps = 0
    gap_by_skill: dict[str, int] = {}
    for uid in ids[:500]:
        for row_ in skill_matrix(db, uid):
            if row_["gap"] > 0:
                gaps += 1
                gap_by_skill[row_["skill"]] = gap_by_skill.get(row_["skill"], 0) + 1
    return {
        "filters": {"start": s.isoformat(), "end": e.isoformat()},
        "total_employees": len(ids),
        "total_departments": db.scalar(select(func.count()).select_from(Department).where(Department.is_active.is_(True))),
        "active_assessments": db.scalar(select(func.count()).select_from(Assessment).where(Assessment.status == "published")),
        "upcoming_examinations": sum(1 for st, o, c in asg if clock.aware(o) > now and st == "assigned"),
        "open_examinations": sum(1 for st, o, c in asg if clock.aware(o) <= now < clock.aware(c) and st in ("assigned", "in_progress")),
        "completed_examinations": len(res),
        "missed_examinations": sum(1 for st, o, c in asg if st == "missed" and s <= clock.aware(c) <= e),
        "pending_exam_reviews": db.scalar(select(func.count()).select_from(ReviewQueueItem)
                                          .join(Attempt, Attempt.id == ReviewQueueItem.attempt_id)
                                          .where(ReviewQueueItem.status != "resolved", Attempt.user_id.in_(ids))),
        "average_assessment_pct": round(sum(r.percentage for _, r in res) / len(res), 1) if res else None,
        "pass_rate_pct": round(sum(1 for _, r in res if r.passed) / len(res) * 100, 1) if res else None,
        "review_month": latest_month,
        "monthly_review_completion_pct": round(sum(1 for x in month_reviews if x in ("approved", "published")) / len(month_reviews) * 100, 1) if month_reviews else None,
        "pending_reviews": sum(1 for x in month_reviews if x not in ("approved", "published")),
        "department_performance": [{"department": k, "average_pct": round(sum(v) / len(v), 1), "attempts": len(v)}
                                   for k, v in sorted(dept_perf.items())],
        "skill_gaps_total": gaps,
        "top_skill_gaps": sorted([{"skill": k, "employees": v} for k, v in gap_by_skill.items()], key=lambda x: -x["employees"])[:8],
        "email_failures": db.scalar(select(func.count()).select_from(EmailNotificationJob).where(EmailNotificationJob.status == "failed"))
        if cu.has("email.manage") else None,
    }


def dept_dashboard(db: Session, cu: CurrentUser, dept_id: int, month: str | None = None) -> dict:
    month = month or clock.now().strftime("%Y-%m")
    people = _people(db, cu, department_id=dept_id)
    ids = list(people)
    work = [summarize_work(db, uid, month) for uid in ids]
    res = list(db.execute(select(Attempt.user_id, EvaluationResult.percentage).join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
                          .where(Attempt.user_id.in_(ids), Attempt.submitted_at >= clock.now() - timedelta(days=90))))
    ratings = list(db.execute(select(MonthlyPerformanceReview.user_id, MonthlyPerformanceReview.final_rating, PerformanceReviewCycle.period_month)
                              .join(PerformanceReviewCycle, PerformanceReviewCycle.id == MonthlyPerformanceReview.cycle_id)
                              .where(MonthlyPerformanceReview.user_id.in_(ids), MonthlyPerformanceReview.status == "published")))
    latest = {}
    for uid, rating, m in sorted(ratings, key=lambda x: x[2]):
        latest[uid] = {"rating": rating, "month": m}
    acts = list(db.execute(select(DevelopmentActivity.status).join(DevelopmentPlan, DevelopmentPlan.id == DevelopmentActivity.plan_id)
                           .where(DevelopmentPlan.user_id.in_(ids))))
    employees = []
    for uid in ids:
        w = next(x for i, x in zip(ids, work) if i == uid)
        mine = [p for u, p in res if u == uid]
        employees.append({"user_id": uid, "name": people[uid]["name"], "designation": people[uid]["designation"],
                          "tasks": w["total_assigned"], "verified": w["verified"], "overdue": w["overdue"],
                          "avg_quality": w["average_quality"],
                          "assessment_avg": round(sum(mine) / len(mine), 1) if mine else None,
                          "latest_rating": latest.get(uid)})
    return {
        "month": month, "department": db.get(Department, dept_id).name if db.get(Department, dept_id) else None,
        "employee_count": len(ids),
        "assigned_work": sum(w["total_assigned"] for w in work),
        "pending_tasks": sum(w["pending"] + w["blocked"] for w in work),
        "verified_completion": sum(w["verified"] for w in work),
        "awaiting_verification": sum(w["awaiting_verification"] for w in work),
        "assessment_avg": round(sum(p for _, p in res) / len(res), 1) if res else None,
        "development": {"total": len(acts), "completed": sum(1 for (s,) in acts if s == "completed")},
        "employees": employees,
        **department_dashboard_extras(db, cu, dept_id, people),
    }


def performance_dashboard(db: Session, cu: CurrentUser, cycle_id: int | None = None,
                          department_id: int | None = None) -> dict:
    people = _people(db, cu, department_id=department_id)
    defaulted = None
    if not cycle_id:
        # Default to the most recent cycle that has final ratings in scope; the newest cycle is often still open
        # with no ratings, which would show an empty chart.
        latest = db.scalar(select(PerformanceReviewCycle.id).order_by(PerformanceReviewCycle.period_month.desc(),
                                                                       PerformanceReviewCycle.id.desc()).limit(1))
        rated = db.scalar(select(PerformanceReviewCycle.id)
                          .join(MonthlyPerformanceReview, MonthlyPerformanceReview.cycle_id == PerformanceReviewCycle.id)
                          .where(MonthlyPerformanceReview.final_rating.is_not(None),
                                 MonthlyPerformanceReview.user_id.in_(list(people)))
                          .order_by(PerformanceReviewCycle.period_month.desc(), PerformanceReviewCycle.id.desc()).limit(1))
        cycle_id = rated or latest
        defaulted = "latest_with_ratings" if rated else ("latest" if latest else None)
    revs = list(db.scalars(select(MonthlyPerformanceReview).where(MonthlyPerformanceReview.cycle_id == cycle_id,
                                                                   MonthlyPerformanceReview.user_id.in_(list(people))))) if cycle_id else []
    dist = {lbl: 0 for lbl in RATING_LABELS.values()}
    for r in revs:
        if r.final_rating:
            dist[RATING_LABELS[r.final_rating]] += 1
    trend = []
    for m, avg, n in db.execute(select(PerformanceReviewCycle.period_month, func.avg(MonthlyPerformanceReview.final_rating), func.count())
                                .join(PerformanceReviewCycle, PerformanceReviewCycle.id == MonthlyPerformanceReview.cycle_id)
                                .where(MonthlyPerformanceReview.status == "published", MonthlyPerformanceReview.user_id.in_(list(people)))
                                .group_by(PerformanceReviewCycle.period_month).order_by(PerformanceReviewCycle.period_month)):
        trend.append({"month": m, "average_rating": round(float(avg), 2), "reviews": n})
    gap_dist = {0: 0, 1: 0, 2: 0, 3: 0}
    for uid in list(people)[:500]:
        for r in skill_matrix(db, uid):
            if r["required_level"]:
                gap_dist[min(r["gap"], 3)] += 1
    cyc = db.get(PerformanceReviewCycle, cycle_id) if cycle_id else None
    return {
        "cycle_id": cycle_id, "cycle_name": cyc.name if cyc else None, "period_month": cyc.period_month if cyc else None,
        "default_reason": defaulted, "total": len(revs),
        "pending_self_reviews": sum(1 for r in revs if r.status == "pending_self"),
        "pending_manager_reviews": sum(1 for r in revs if r.status == "pending_manager"),
        "pending_approval": sum(1 for r in revs if r.status == "pending_approval"),
        "approved": sum(1 for r in revs if r.status == "approved"),
        "published": sum(1 for r in revs if r.status == "published"),
        "completion_rate_pct": round(sum(1 for r in revs if r.status in ("approved", "published")) / len(revs) * 100, 1) if revs else None,
        "rating_distribution": [{"rating": k, "count": v} for k, v in dist.items()],
        "rating_trend": trend,
        "skill_gap_distribution": [{"gap": f"{k}{'+' if k == 3 else ''}", "count": v} for k, v in gap_dist.items()],
    }


def assessment_dashboard(db: Session, cu: CurrentUser, start: datetime | None = None, end: datetime | None = None,
                         department_id: int | None = None) -> dict:
    s, e = _range(start, end)
    people = _people(db, cu, department_id=department_id, active_only=False)
    ids = list(people)
    now = clock.now()
    insts = list(db.scalars(select(AssessmentInstance).where(AssessmentInstance.closes_at >= s, AssessmentInstance.opens_at <= e + timedelta(days=14))))
    asg = list(db.execute(select(AssessmentAssignment.status, AssessmentAssignment.instance_id).where(
        AssessmentAssignment.instance_id.in_([i.id for i in insts]), AssessmentAssignment.user_id.in_(ids))))
    res = list(db.execute(select(Attempt, EvaluationResult).join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
                          .where(Attempt.user_id.in_(ids), Attempt.submitted_at >= s, Attempt.submitted_at <= e)))
    buckets = [0] * 10
    for _, r in res:
        buckets[min(int(r.percentage // 10), 9)] += 1
    flags = dict(db.execute(select(ProctoringEvent.event_type, func.count()).join(Attempt, Attempt.id == ProctoringEvent.attempt_id)
                            .where(Attempt.user_id.in_(ids), ProctoringEvent.at >= s, ProctoringEvent.at <= e)
                            .group_by(ProctoringEvent.event_type)).all())
    return {
        "scheduled": sum(1 for i in insts if i.status == "scheduled" and clock.aware(i.opens_at) > now),
        "open_now": sum(1 for i in insts if i.status == "scheduled" and clock.aware(i.opens_at) <= now < clock.aware(i.closes_at)),
        "active_attempts": db.scalar(select(func.count()).select_from(Attempt).where(Attempt.status == "in_progress", Attempt.user_id.in_(ids))),
        "assigned": len(asg),
        "completed": sum(1 for st, _ in asg if st == "completed"),
        "missed": sum(1 for st, _ in asg if st == "missed"),
        "participation_pct": round(sum(1 for st, _ in asg if st == "completed") / max(1, sum(1 for st, _ in asg if st in ("completed", "missed"))) * 100, 1)
        if any(st in ("completed", "missed") for st, _ in asg) else None,
        "passed": sum(1 for _, r in res if r.passed), "failed": sum(1 for _, r in res if not r.passed),
        "score_distribution": [{"range": f"{i * 10}–{i * 10 + 9 if i < 9 else 100}", "count": c} for i, c in enumerate(buckets)],
        "proctoring_flags": [{"event": k, "count": v} for k, v in sorted(flags.items(), key=lambda x: -x[1])],
        "auto_submissions": sum(1 for a, _ in res if a.submit_reason in ("time_expired", "window_closed")),
        "violation_submissions": sum(1 for a, _ in res if a.submit_reason == "violation"),
    }


def my_dashboard(db: Session, cu: CurrentUser) -> dict:
    month = clock.now().strftime("%Y-%m")
    skills = skill_matrix(db, cu.id)
    return {
        "skills": {"required": sum(1 for r in skills if r["required_level"]), "with_gap": sum(1 for r in skills if r["gap"] > 0),
                   "top_gaps": sorted([r for r in skills if r["gap"] > 0], key=lambda r: -r["gap"])[:5]},
        "work": summarize_work(db, cu.id, month),
        "goals_active": db.scalar(select(func.count()).select_from(EmployeeGoal).where(EmployeeGoal.user_id == cu.id, EmployeeGoal.status.in_(["active", "submitted"]))),
        "latest_review": next(({"final_rating": r, "period_month": m} for r, m in db.execute(
            select(MonthlyPerformanceReview.final_rating, PerformanceReviewCycle.period_month)
            .join(PerformanceReviewCycle, PerformanceReviewCycle.id == MonthlyPerformanceReview.cycle_id)
            .where(MonthlyPerformanceReview.user_id == cu.id, MonthlyPerformanceReview.status == "published")
            .order_by(PerformanceReviewCycle.period_month.desc()).limit(1))), None),
    }


# ---------------------------------------------------------------- reports

REPORTS = {
    "employees": "Employee directory", "skills_matrix": "Competency matrix", "skill_gaps": "Skill gaps",
    "work": "Work completion", "goals": "Goals and targets", "assessment_results": "Assessment results",
    "missed_assessments": "Missed assessments", "participation": "Assessment participation",
    "proctoring_events": "Proctoring events", "review_outcomes": "Examination review outcomes",
    "monthly_ratings": "Monthly performance ratings", "review_completion": "Monthly review completion",
    "development": "Development activities", "question_quality": "Question quality",
    **extra_reports.REPORTS,
}
# Filters each report honours (the UI shows only these). Every report is limited to the caller's scope.
_PEOPLE = ["department_id", "designation_id", "user_id"]
_DATES = ["start", "end"]
REPORT_FILTERS: dict[str, list[str]] = {
    "employees": _PEOPLE, "skills_matrix": _PEOPLE + ["skill_id"], "skill_gaps": _PEOPLE + ["skill_id"],
    "work": _PEOPLE + ["month", "skill_id"], "goals": _PEOPLE + ["skill_id"],
    "assessment_results": _PEOPLE + _DATES + ["assessment_id"], "missed_assessments": _PEOPLE + _DATES + ["assessment_id"],
    "participation": _PEOPLE + _DATES + ["assessment_id"], "proctoring_events": _PEOPLE + _DATES + ["assessment_id"],
    "review_outcomes": _PEOPLE + _DATES, "monthly_ratings": _PEOPLE + ["month"], "review_completion": _PEOPLE,
    "development": _PEOPLE + ["skill_id"], "question_quality": _PEOPLE + ["skill_id", "module_id"],
    **extra_reports.FILTERS,
}


def build_report(db: Session, cu: CurrentUser, kind: str, department_id=None, designation_id=None, user_id=None,
                 start=None, end=None, month=None, skill_id=None, module_id=None,
                 assessment_id=None) -> tuple[list[str], list[list]]:
    if kind in extra_reports.REPORTS:
        return extra_reports.build(db, cu, kind, _people(db, cu, department_id, designation_id, user_id, active_only=False),
                                   *_range(start, end), month=month, skill_id=skill_id, module_id=module_id,
                                   assessment_id=assessment_id, department_id=department_id)
    people = _people(db, cu, department_id, designation_id, user_id, active_only=kind not in ("assessment_results", "monthly_ratings"))
    ids = list(people)
    s, e = _range(start, end)
    if kind == "employees":
        return (["Employee ID", "Name", "E-mail", "Department", "Designation", "Status", "Joining date"],
                [[p["employee_code"], p["name"], p["email"], p["department"], p["designation"], p["status"], p["joining_date"]] for p in people.values()])
    if kind in ("skills_matrix", "skill_gaps"):
        out = []
        for uid in ids:
            for r in skill_matrix(db, uid):
                if kind == "skill_gaps" and r["gap"] <= 0:
                    continue
                if skill_id and r["skill_id"] != skill_id:
                    continue
                out.append([people[uid]["name"], people[uid]["department"], r["skill"], r["required_level"], r["current_level"],
                            r["self_rating"], r["manager_rating"], r["gap"], r["assessment_average"]])
        return (["Employee", "Department", "Skill", "Required", "Current", "Self", "Manager", "Gap", "Assessment avg %"], out)
    if kind == "work":
        m = month or clock.now().strftime("%Y-%m")
        out = []
        for uid in ids:
            w = summarize_work(db, uid, m)
            out.append([people[uid]["name"], people[uid]["department"], m, w["total_assigned"], w["completed"], w["verified"],
                        w["pending"], w["overdue"], w["blocked"], w["average_quality"], w["target_achievement_pct"]])
        return (["Employee", "Department", "Month", "Assigned", "Completed", "Verified", "Pending", "Overdue", "Blocked",
                 "Avg quality", "Verified %"], out)
    if kind == "goals":
        out = [[people[g.user_id]["name"], g.title, g.goal_type, g.target_value, g.current_value, g.verified_achievement,
                g.status, g.due_date] for g in db.scalars(select(EmployeeGoal).where(EmployeeGoal.user_id.in_(ids)).order_by(EmployeeGoal.due_date))
               if not skill_id or g.skill_id == skill_id]
        return (["Employee", "Goal", "Type", "Target", "Current", "Verified achievement %", "Status", "Due"], out)
    if kind == "assessment_results":
        out = []
        for att, r, inst in db.execute(select(Attempt, EvaluationResult, AssessmentInstance)
                                       .join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
                                       .join(AssessmentInstance, AssessmentInstance.id == Attempt.instance_id)
                                       .where(Attempt.user_id.in_(ids), Attempt.submitted_at >= s, Attempt.submitted_at <= e)
                                       .order_by(Attempt.submitted_at)):
            if assessment_id and inst.assessment_id != assessment_id:
                continue
            a = db.get(Assessment, inst.assessment_id)
            out.append([a.name, a.kind, people[att.user_id]["name"], att.attempt_number, clock.aware(att.submitted_at).isoformat(),
                        att.submit_reason, r.score, r.original_score, r.max_score, r.percentage, "Pass" if r.passed else "Fail", r.review_status])
        return (["Assessment", "Type", "Employee", "Attempt", "Submitted", "Reason", "Score", "Original score", "Max",
                 "%", "Outcome", "Review"], out)
    if kind == "missed_assessments":
        out = []
        for asg, inst in db.execute(select(AssessmentAssignment, AssessmentInstance)
                                    .join(AssessmentInstance, AssessmentInstance.id == AssessmentAssignment.instance_id)
                                    .where(AssessmentAssignment.user_id.in_(ids), AssessmentAssignment.status == "missed",
                                           AssessmentInstance.closes_at >= s, AssessmentInstance.closes_at <= e)):
            if assessment_id and inst.assessment_id != assessment_id:
                continue
            out.append([db.get(Assessment, inst.assessment_id).name, people[asg.user_id]["name"], people[asg.user_id]["department"],
                        clock.aware(inst.opens_at).isoformat(), clock.aware(inst.closes_at).isoformat()])
        return (["Assessment", "Employee", "Department", "Opened", "Closed"], out)
    if kind == "participation":
        out = []
        for inst in db.scalars(select(AssessmentInstance).where(AssessmentInstance.closes_at >= s, AssessmentInstance.opens_at <= e)
                               .order_by(AssessmentInstance.opens_at)):
            if assessment_id and inst.assessment_id != assessment_id:
                continue
            st = [x for (x,) in db.execute(select(AssessmentAssignment.status).where(
                AssessmentAssignment.instance_id == inst.id, AssessmentAssignment.user_id.in_(ids)))]
            if not st:
                continue
            done = st.count("completed")
            out.append([db.get(Assessment, inst.assessment_id).name, clock.aware(inst.opens_at).isoformat(), len(st), done,
                        st.count("missed"), round(done / len(st) * 100, 1)])
        return (["Assessment", "Opens", "Assigned", "Completed", "Missed", "Participation %"], out)
    if kind == "proctoring_events":
        out = []
        for ev, att in db.execute(select(ProctoringEvent, Attempt).join(Attempt, Attempt.id == ProctoringEvent.attempt_id)
                                  .where(Attempt.user_id.in_(ids), ProctoringEvent.at >= s, ProctoringEvent.at <= e).order_by(ProctoringEvent.at)):
            inst = db.get(AssessmentInstance, att.instance_id)
            if assessment_id and inst.assessment_id != assessment_id:
                continue
            out.append([people[att.user_id]["name"], db.get(Assessment, inst.assessment_id).name, clock.aware(ev.at).isoformat(),
                        ev.event_type, ev.source, ev.occurrence, ev.action_taken, ev.ai_confidence, ev.review_status])
        return (["Employee", "Assessment", "Time", "Event", "Source", "Occurrence", "Action", "AI confidence", "Review"], out)
    if kind == "review_outcomes":
        users = {u.id: u.full_name for u in db.scalars(select(User))}
        out = []
        for d, it in db.execute(select(ReviewDecision, ReviewQueueItem).join(ReviewQueueItem, ReviewQueueItem.id == ReviewDecision.queue_item_id)
                                .where(ReviewDecision.at >= s, ReviewDecision.at <= e).order_by(ReviewDecision.at)):
            emp = db.get(Attempt, it.attempt_id).user_id if it.attempt_id else None
            if emp is not None and emp not in people:
                continue
            out.append([it.item_type, users.get(emp), users.get(d.reviewer_id), d.decision, d.score_before, d.score_after,
                        d.note, clock.aware(d.at).isoformat()])
        return (["Type", "Employee", "Reviewer", "Decision", "Score before", "Score after", "Note", "At"], out)
    if kind == "monthly_ratings":
        out = []
        for r, c in db.execute(select(MonthlyPerformanceReview, PerformanceReviewCycle)
                               .join(PerformanceReviewCycle, PerformanceReviewCycle.id == MonthlyPerformanceReview.cycle_id)
                               .where(MonthlyPerformanceReview.user_id.in_(ids)).order_by(PerformanceReviewCycle.period_month)):
            if month and c.period_month != month:
                continue
            out.append([c.period_month, people[r.user_id]["name"], people[r.user_id]["department"], r.calculated_score,
                        RATING_LABELS.get(r.calculated_rating), r.final_score, RATING_LABELS.get(r.final_rating), r.status])
        return (["Month", "Employee", "Department", "Calculated score", "Calculated rating", "Final score", "Final rating", "Status"], out)
    if kind == "review_completion":
        out = []
        for c in db.scalars(select(PerformanceReviewCycle).order_by(PerformanceReviewCycle.period_month.desc())):
            st = [r.status for r in db.scalars(select(MonthlyPerformanceReview).where(
                MonthlyPerformanceReview.cycle_id == c.id, MonthlyPerformanceReview.user_id.in_(ids)))]
            if not st:
                continue
            done = sum(1 for x in st if x in ("approved", "published"))
            out.append([c.name, c.period_month, len(st), sum(1 for x in st if x != "pending_self"),
                        sum(1 for x in st if x in ("pending_approval", "approved", "published")), done,
                        st.count("published"), round(done / len(st) * 100, 1)])
        return (["Cycle", "Month", "Reviews", "Self-review done", "Manager review done", "Approved", "Published", "Completion %"], out)
    if kind == "development":
        skills = {x.id: x.name for x in db.scalars(select(Skill))}
        out = [[people[p.user_id]["name"], p.title, a.title, a.activity_type, skills.get(a.skill_id), a.current_level,
                a.target_level, a.status, a.progress, a.due_date]
               for a, p in db.execute(select(DevelopmentActivity, DevelopmentPlan).join(DevelopmentPlan, DevelopmentPlan.id == DevelopmentActivity.plan_id)
                                      .where(DevelopmentPlan.user_id.in_(ids)))
               if not skill_id or a.skill_id == skill_id]
        return (["Employee", "Plan", "Activity", "Type", "Skill", "Current", "Target", "Status", "Progress %", "Due"], out)
    if kind == "question_quality":
        scoped = scoped_user_ids(db, cu, "reports.view") is not None
        if scoped or department_id or designation_id or user_id:
            # Department heads and filtered reports: statistics only from in-scope employees' attempts.
            everyone = _people(db, cu, department_id, designation_id, user_id, active_only=False)
            data = scoped_question_quality(db, list(everyone), skill_id, module_id)
        else:
            data = question_analytics(db, min_served=3)["questions"]
        if skill_id:
            data = [q for q in data if q.get("skill_id") == skill_id]
        if module_id:
            in_module = extra_reports.question_ids_for_module(db, module_id)
            data = [q for q in data if q["question_id"] in in_module]
        return (["Question ID", "Title", "Difficulty", "Served", "Success %", "Skip %", "Flags"],
                [[q["question_id"], q["title"], q["difficulty"], q["served"], q["success_rate"], q["skip_rate"], "; ".join(q["flags"])] for q in data])
    raise HTTPException(404, "Unknown report")


def scoped_question_quality(db: Session, ids: list[int], skill_id: int | None = None,
                            module_id: int | None = None, min_served: int = 3) -> list[dict]:
    """Question quality computed only from the given employees' evaluated attempts (all time), with the same
    thresholds as the organization-wide question analytics. Organization-wide dispute/flag counts are not shown."""
    rows = extra_reports.served_questions(db, ids, datetime(2000, 1, 1, tzinfo=clock.now().tzinfo), clock.now(),
                                          skill_id=skill_id, module_id=module_id)
    agg: dict[int, dict] = {}
    for r in rows:
        a = agg.setdefault(r["question_id"], {"question_id": r["question_id"], "title": r["title"],
                                              "difficulty": r["difficulty"], "skill_id": r["skill_id"],
                                              "served": 0, "correct": 0, "skipped": 0})
        a["served"] += 1
        a["correct"] += r["outcome"] == "correct"
        a["skipped"] += r["outcome"] == "unanswered"
    out = []
    for a in agg.values():
        a["success_rate"] = round(a["correct"] / a["served"] * 100, 1)
        a["skip_rate"] = round(a["skipped"] / a["served"] * 100, 1)
        flags = []
        if a["served"] >= min_served:
            if a["success_rate"] < 25:
                flags.append("Very low success rate — check the answer key or wording")
            if a["skip_rate"] > 30:
                flags.append("Frequently skipped — possibly unclear")
            if a["difficulty"] == "easy" and a["success_rate"] < 50:
                flags.append("Marked easy but performs like a hard question")
            if a["difficulty"] == "hard" and a["success_rate"] > 90:
                flags.append("Marked hard but almost everyone answers correctly")
        a["flags"] = flags
        out.append(a)
    out.sort(key=lambda x: (-len(x["flags"]), x["success_rate"]))
    return out


def list_reports() -> list[dict]:
    return [{"key": k, "title": v, "filters": REPORT_FILTERS.get(k, _PEOPLE + _DATES)} for k, v in REPORTS.items()]


STREAM_THRESHOLD = 5000  # rows; above this CSV is streamed and XLSX written in write-only mode
PDF_ROW_LIMIT = 5000


def _cell(v):
    return "" if v is None else (v.isoformat() if hasattr(v, "isoformat") else v)


def report(db: Session, cu: CurrentUser, kind: str, fmt: str, department_id: int | None = None,
           designation_id: int | None = None, user_id: int | None = None, start: datetime | None = None,
           end: datetime | None = None, month: str | None = None, skill_id: int | None = None,
           module_id: int | None = None, assessment_id: int | None = None):
    """JSON payload for format=json; otherwise (body, media type, file name) where body is bytes or, for large CSV
    exports, an iterator of encoded chunks (streamed).

    Large exports: the report rows are computed in one read-only pass inside the request. Above STREAM_THRESHOLD rows
    the CSV is streamed in chunks and the workbook is written with openpyxl's constant-memory write-only mode; a PDF
    is capped at PDF_ROW_LIMIT rows with a note pointing to CSV/Excel. Background export jobs were not added: there
    is no export file storage or download-expiry mechanism yet, and streaming keeps memory bounded without one."""
    if kind not in REPORTS:
        raise HTTPException(404, "Unknown report")
    cols, data = build_report(db, cu, kind, department_id, designation_id, user_id, start, end, month,
                              skill_id, module_id, assessment_id)
    data = [[_cell(v) for v in r] for r in data]
    title = REPORTS[kind]
    fname = f"talvo-{kind}-{clock.now().strftime('%Y%m%d')}"
    if fmt == "json":
        return {"title": title, "columns": cols, "rows": data, "total": len(data)}
    # Every file export is audited: who, which report, which filters, how many rows.
    filters = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in (
        ("department_id", department_id), ("designation_id", designation_id), ("user_id", user_id), ("start", start),
        ("end", end), ("month", month), ("skill_id", skill_id), ("module_id", module_id),
        ("assessment_id", assessment_id)) if v is not None}
    audit(db, cu.id, "report.export", "report", None, new={"report": kind, "format": fmt, "filters": filters,
                                                           "rows": len(data)})
    db.commit()
    if fmt == "csv":
        def chunks():
            buf = io.StringIO()
            w = csv.writer(buf)
            buf.write("\ufeff")
            w.writerow(cols)
            for i, r in enumerate(data, 1):
                w.writerow(r)
                if i % 1000 == 0:
                    yield buf.getvalue().encode("utf-8")
                    buf.seek(0)
                    buf.truncate()
            yield buf.getvalue().encode("utf-8")
        body = chunks() if len(data) > STREAM_THRESHOLD else b"".join(chunks())
        return body, "text/csv", f"{fname}.csv"
    if fmt == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font
        large = len(data) > STREAM_THRESHOLD
        wb = Workbook(write_only=large)
        sheet = "".join(" " if ch in '[]:*?/\\' else ch for ch in title)[:31].strip() or "Report"
        ws = wb.create_sheet(sheet) if large else wb.active
        if not large:
            ws.title = sheet
        ws.append(cols)
        if not large:
            for c in ws[1]:
                c.font = Font(bold=True)
            for i, col in enumerate(cols, start=1):
                ws.column_dimensions[ws.cell(1, i).column_letter].width = min(50, max(12, len(col) + 4))
        for r in data:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{fname}.xlsx"
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    styles = getSampleStyleSheet()
    cell = styles["BodyText"]
    cell.fontSize = 7
    cell.leading = 9
    shown = data[:PDF_ROW_LIMIT]
    table = Table([[Paragraph(f"<b>{escape(str(c))}</b>", cell) for c in cols]]
                  + [[Paragraph(escape(str(v)), cell) for v in r] for r in shown] if cols else [[""]], repeatRows=1)
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                               ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    note = f"Generated {clock.now().strftime('%Y-%m-%d %H:%M UTC')} · {len(data)} rows"
    if len(data) > len(shown):
        note += f" · PDF shows the first {len(shown)}; export CSV or Excel for all rows"
    doc.build([Paragraph(f"TALVO — {escape(title)}", styles["Title"]), Paragraph(note, styles["Normal"]),
               Spacer(1, 8), table])
    return buf.getvalue(), "application/pdf", f"{fname}.pdf"

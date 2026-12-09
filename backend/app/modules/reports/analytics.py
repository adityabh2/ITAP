"""Department intelligence (fair comparison), department dashboard extras and the reviewer dashboard.

Read-only. Every figure is computed from stored records and limited to the caller's scope.

Difficulty-normalised assessment score (department comparison)
----------------------------------------------------------------
Raw averages favour departments that happened to receive easier papers. For the selected period we compute, over all
in-scope evaluated attempts, the organization's success ratio per difficulty level::

    r_d = sum(marks earned on questions of difficulty d) / sum(marks available on difficulty d)

(per question earned marks are floored at 0, as the overall percentage is). For a department::

    actual    = sum(earned) / sum(available)                         (its raw success ratio)
    expected  = sum(r_d x available_d) / sum(available)              (what an average employee would score on
                                                                      the department's own difficulty mix)
    adjusted  = actual / expected x r_org x 100                      (r_org = organization-wide success ratio)

`adjusted` is therefore expressed on the familiar percentage scale as if every department had sat the
organization's overall difficulty mix: a department scoring exactly as expected for its mix gets the organization
average. Question difficulty comes from the immutable snapshot on the attempt (attempt_questions.difficulty).
"""
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ... import models as _models
from ...core import clock
from ...core.permissions import assigned_attempt_ids, manager_scope_applies, scoped_user_ids
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, Attempt, AttemptQuestion, Department,
                       DevelopmentActivity, DevelopmentPlan, EvaluationResult, MonthlyPerformanceReview,
                       PerformanceRatingHistory, PerformanceReviewCycle, ProctoringEvent, Question, ReviewDecision,
                       ReviewQueueItem, User)
from ..skills.service import skill_matrix

NORMALISATION_METHOD = (
    "Adjusted score = (department success ratio / success ratio expected for the department's own difficulty mix) "
    "x organization success ratio x 100. Expected ratio uses the organization-wide success ratio per difficulty "
    "(easy/medium/hard) over the same period, weighted by the marks the department sat at each difficulty. "
    "A department performing exactly as expected for its mix scores the organization average.")
MATRIX_CAP = 500  # employees evaluated for skill statistics per request


def _people(db: Session, cu: CurrentUser, department_id: int | None = None) -> dict[int, dict]:
    from .service import _people as base_people
    return base_people(db, cu, department_id)


def _chunks(ids: list, n: int = 900):
    for i in range(0, len(ids), n):
        yield ids[i:i + n]


def _range(start: datetime | None, end: datetime | None, days: int = 90) -> tuple[datetime, datetime]:
    e = clock.aware(end) if end else clock.now()
    s = clock.aware(start) if start else e - timedelta(days=days)
    return s, e


def _months_back(n: int) -> list[str]:
    now = clock.now()
    y, m = now.year, now.month
    out = []
    for _ in range(n):
        out.append(f"{y}-{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return list(reversed(out))


def attempt_marks(db: Session, ids: list[int], s: datetime, e: datetime) -> tuple[list[dict], list[tuple]]:
    """One row per answered question of evaluated attempts in range: user, difficulty, earned (>=0), marks, pct."""
    res = []
    for chunk in _chunks(ids):
        res += list(db.execute(select(Attempt.user_id, Attempt.id, EvaluationResult.per_question, EvaluationResult.percentage)
                               .join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
                               .where(Attempt.user_id.in_(chunk), Attempt.submitted_at >= s, Attempt.submitted_at <= e)))
    aq_ids = [q["attempt_question_id"] for _, _, pq, _ in res for q in (pq or []) if q.get("attempt_question_id")]
    diff = {}
    for chunk in _chunks(aq_ids):
        diff.update(dict(db.execute(select(AttemptQuestion.id, AttemptQuestion.difficulty).where(AttemptQuestion.id.in_(chunk))).all()))
    rows = []
    for uid, _aid, pq, _pct in res:
        for q in pq or []:
            rows.append({"user_id": uid, "difficulty": diff.get(q.get("attempt_question_id"), "medium"),
                         "earned": max(float(q.get("earned") or 0), 0.0), "marks": float(q.get("marks") or 0)})
    return rows, [(uid, pct) for uid, _a, _pq, pct in res]


def difficulty_ratios(rows: list[dict]) -> tuple[dict, float | None]:
    tot = defaultdict(lambda: [0.0, 0.0])
    for r in rows:
        tot[r["difficulty"]][0] += r["earned"]
        tot[r["difficulty"]][1] += r["marks"]
    ratios = {d: (e / m if m else None) for d, (e, m) in tot.items()}
    all_e, all_m = sum(v[0] for v in tot.values()), sum(v[1] for v in tot.values())
    return ratios, (all_e / all_m if all_m else None)


def adjusted_score(rows: list[dict], ratios: dict, org_ratio: float | None) -> dict:
    marks = sum(r["marks"] for r in rows)
    if not marks or org_ratio is None:
        return {"raw_pct": None, "expected_pct": None, "adjusted_pct": None, "difficulty_mix": {}}
    earned = sum(r["earned"] for r in rows)
    expected = sum((ratios.get(r["difficulty"]) or 0) * r["marks"] for r in rows) / marks
    actual = earned / marks
    mix = defaultdict(float)
    for r in rows:
        mix[r["difficulty"]] += r["marks"]
    return {"raw_pct": round(actual * 100, 1), "expected_pct": round(expected * 100, 1),
            "adjusted_pct": round(actual / expected * org_ratio * 100, 1) if expected else None,
            "difficulty_mix": {d: round(v / marks * 100, 1) for d, v in sorted(mix.items())}}


def _skill_stats(db: Session, ids: list[int]) -> dict:
    per_skill = defaultdict(list)
    gaps = {"0": 0, "1": 0, "2": 0, "3+": 0}
    gap_people = defaultdict(int)
    for uid in ids[:MATRIX_CAP]:
        for r in skill_matrix(db, uid):
            if not r["required_level"]:
                continue
            per_skill[r["skill"]].append((r["current_level"] or 0) / r["required_level"] * 100)
            gaps["3+" if r["gap"] >= 3 else str(r["gap"])] += 1
            if r["gap"] > 0:
                gap_people[r["skill"]] += 1
    att = sorted(({"skill": k, "attainment_pct": round(sum(v) / len(v), 1), "employees": len(v)}
                  for k, v in per_skill.items()), key=lambda x: (-x["attainment_pct"], x["skill"]))
    return {"strongest": att[:3], "weakest": list(reversed(att[-3:])) if att else [],
            "gap_distribution": [{"gap": k, "count": v} for k, v in gaps.items()],
            "training": sorted(({"skill": k, "employees_below_required": v} for k, v in gap_people.items()),
                               key=lambda x: (-x["employees_below_required"], x["skill"]))[:5]}


def _rating_trend(db: Session, ids: list[int], months: list[str]) -> list[dict]:
    if not ids:
        return [{"month": m, "average_rating": None, "average_score": None, "reviews": 0} for m in months]
    rows = list(db.execute(select(PerformanceReviewCycle.period_month, MonthlyPerformanceReview.final_rating,
                                  MonthlyPerformanceReview.final_score)
                           .join(PerformanceReviewCycle, PerformanceReviewCycle.id == MonthlyPerformanceReview.cycle_id)
                           .where(MonthlyPerformanceReview.user_id.in_(ids),
                                  MonthlyPerformanceReview.status.in_(["approved", "published"]),
                                  PerformanceReviewCycle.period_month.in_(months))))
    out = []
    for m in months:
        rs = [(r, s) for pm, r, s in rows if pm == m and r]
        sc = [s for _, s in rs if s is not None]
        out.append({"month": m, "average_rating": round(sum(r for r, _ in rs) / len(rs), 2) if rs else None,
                    "average_score": round(sum(sc) / len(sc), 1) if sc else None, "reviews": len(rs)})
    return out


def _improvement(trend: list[dict]) -> float | None:
    pts = [t["average_score"] for t in trend if t["average_score"] is not None]
    return round(pts[-1] - pts[-2], 1) if len(pts) >= 2 else None


def department_comparison(db: Session, cu: CurrentUser, start: datetime | None = None, end: datetime | None = None,
                          department_id: int | None = None) -> dict:
    s, e = _range(start, end)
    people = _people(db, cu, department_id)
    by_dept: dict[int | None, list[int]] = defaultdict(list)
    for uid, p in people.items():
        by_dept[p["department_id"]].append(uid)
    ids = list(people)
    qrows, attempts = attempt_marks(db, ids, s, e)
    ratios, org_ratio = difficulty_ratios(qrows)
    now = clock.now()
    asg = []
    for chunk in _chunks(ids):
        asg += list(db.execute(select(AssessmentAssignment.user_id, AssessmentAssignment.status, AssessmentInstance.closes_at,
                                      AssessmentInstance.status)
                               .join(AssessmentInstance, AssessmentInstance.id == AssessmentAssignment.instance_id)
                               .where(AssessmentAssignment.user_id.in_(chunk))))
    acts = []
    for chunk in _chunks(ids):
        acts += list(db.execute(select(DevelopmentPlan.user_id, DevelopmentPlan.status, DevelopmentActivity.status)
                                .join(DevelopmentActivity, DevelopmentActivity.plan_id == DevelopmentPlan.id, isouter=True)
                                .where(DevelopmentPlan.user_id.in_(chunk))))
    months = _months_back(6)
    period_lo, period_hi = s.strftime("%Y-%m"), e.strftime("%Y-%m")
    depts = {d.id: d.name for d in db.scalars(select(Department))}
    out = []
    for did, uids in sorted(by_dept.items(), key=lambda x: depts.get(x[0], "~")):
        u = set(uids)
        closed = [(st, c) for x, st, c, ist in asg if x in u and s <= clock.aware(c) <= e and st in ("completed", "missed")]
        completed = sum(1 for st, _ in closed if st == "completed")
        pcts = [p for x, p in attempts if x in u]
        trend = _rating_trend(db, uids, months)
        in_range = [t for t in trend if period_lo <= t["month"] <= period_hi and t["average_rating"] is not None]
        rated = sum(t["reviews"] for t in in_range)
        skills = _skill_stats(db, uids)
        out.append({
            "department_id": did, "department": depts.get(did, "Unassigned"), "employees": len(uids),
            "participation_pct": round(completed / len(closed) * 100, 1) if closed else None,
            "assessments_completed": completed, "assessments_missed": len(closed) - completed,
            "average_assessment_pct": round(sum(pcts) / len(pcts), 1) if pcts else None,
            **adjusted_score([r for r in qrows if r["user_id"] in u], ratios, org_ratio),
            "average_monthly_rating": round(sum(t["average_rating"] * t["reviews"] for t in in_range) / rated, 2) if rated else None,
            "strongest_skills": skills["strongest"], "weakest_skills": skills["weakest"],
            "skill_gap_distribution": skills["gap_distribution"],
            "improvement_trend": trend, "score_change": _improvement(trend),
            "pending_assessments": sum(1 for x, st, c, ist in asg if x in u and st in ("assigned", "in_progress")
                                       and ist == "scheduled" and clock.aware(c) > now),
            "training_requirements": skills["training"],
            "open_development_activities": sum(1 for x, ps, ast in acts if x in u and ps == "active"
                                               and ast in ("planned", "in_progress")),
            "plans_awaiting_approval": len({(x, ps) for x, ps, _ in acts if x in u and ps == "recommended"}),
        })
    return {"range": {"start": s.isoformat(), "end": e.isoformat()}, "method": NORMALISATION_METHOD,
            "organization": {"success_ratio_pct": round(org_ratio * 100, 1) if org_ratio is not None else None,
                             "by_difficulty_pct": {d: round(v * 100, 1) for d, v in ratios.items() if v is not None},
                             "employees": len(ids)},
            "departments": out}


def department_dashboard_extras(db: Session, cu: CurrentUser, dept_id: int, people: dict) -> dict:
    ids = list(people)
    matrix_skills: dict[str, int] = {}
    matrix_rows, gap_people = [], defaultdict(int)
    for uid in ids[:MATRIX_CAP]:
        levels = {}
        for r in skill_matrix(db, uid):
            if not r["required_level"]:
                continue
            matrix_skills[r["skill"]] = r["skill_id"]
            levels[r["skill"]] = {"current": r["current_level"], "required": r["required_level"], "gap": r["gap"]}
            if r["gap"] > 0:
                gap_people[r["skill"]] += 1
        matrix_rows.append({"user_id": uid, "name": people[uid]["name"], "levels": levels})
    months = _months_back(6)
    trend = _rating_trend(db, ids, months)
    s = clock.now() - timedelta(days=200)
    res = []
    for chunk in _chunks(ids):
        res += list(db.execute(select(Attempt.submitted_at, EvaluationResult.percentage)
                               .join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
                               .where(Attempt.user_id.in_(chunk), Attempt.submitted_at >= s)))
    by_m = defaultdict(list)
    for at, p in res:
        by_m[clock.aware(at).strftime("%Y-%m")].append(p)
    users = {u: people[u]["name"] for u in ids}
    plans = []
    for chunk in _chunks(ids):
        for p in db.scalars(select(DevelopmentPlan).where(DevelopmentPlan.user_id.in_(chunk),
                                                          DevelopmentPlan.status.in_(["recommended", "active"]))):
            progress = [a.progress for a in db.scalars(select(DevelopmentActivity).where(DevelopmentActivity.plan_id == p.id))]
            plans.append({"id": p.id, "employee": users.get(p.user_id), "title": p.title, "status": p.status,
                          "source": p.source, "target_date": p.target_date.isoformat() if p.target_date else None,
                          "progress": round(sum(progress) / len(progress)) if progress else 0, "activities": len(progress)})
    return {
        "skill_matrix": {"skills": sorted(matrix_skills), "rows": matrix_rows},
        "skill_gaps": sorted(({"skill": k, "employees": v} for k, v in gap_people.items()), key=lambda x: (-x["employees"], x["skill"])),
        "rating_trend": trend,
        "assessment_trend": [{"month": m, "average_pct": round(sum(by_m[m]) / len(by_m[m]), 1) if by_m.get(m) else None,
                              "attempts": len(by_m.get(m, []))} for m in months],
        "development_plans": sorted(plans, key=lambda x: (x["status"] != "recommended", x["employee"] or "")),
    }


# ---------------------------------------------------------------- reviewer dashboard

DISPUTE_TYPES = ("question_dispute", "question_flag")  # answer-key disputes / employee question flags


def pending_question_reviews(db: Session, users: dict, limit: int = 50) -> list[dict]:
    """Read-only: draft questions awaiting approval, and questions with open employee flags (QuestionFlag, when the
    question-quality feature provides it), most-flagged first."""
    def item(q, reason, flags):
        return {"question_id": q.id, "title": q.title, "reason": reason, "status": q.status,
                "source": getattr(q, "source", None), "difficulty": q.difficulty, "open_flags": flags,
                "created_by": users.get(q.created_by),
                "created_at": clock.aware(q.created_at).isoformat() if q.created_at else None}
    counts: dict[int, int] = defaultdict(int)
    flag = getattr(_models, "QuestionFlag", None)
    if flag is not None:
        for (qid,) in db.execute(select(flag.question_id).where(flag.status == "open")):
            counts[qid] += 1
    out = [item(q, "draft", counts.get(q.id, 0)) for q in db.scalars(
        select(Question).where(Question.status == "draft").order_by(Question.created_at.desc()).limit(limit))]
    seen = {x["question_id"] for x in out}
    flagged = [qid for qid in counts if qid not in seen]
    if flagged:
        out += [item(q, "flagged", counts[q.id]) for q in db.scalars(select(Question).where(Question.id.in_(flagged)))]
    out.sort(key=lambda x: (-x["open_flags"], x["reason"] != "flagged"))
    return out[:limit * 2]


def reviewer_dashboard(db: Session, cu: CurrentUser) -> dict:
    users = {u.id: u.full_name for u in db.scalars(select(User))}
    out: dict = {"result_reviews": [], "answer_key_disputes": [], "question_reviews": [], "proctoring_incidents": [],
                 "awaiting_review": [], "awaiting_approval": [], "plans_awaiting_approval": [], "history": []}
    if cu.has("exams.review") or cu.has("questions.manage"):
        from ..evaluation.service import review_scope_clause
        titles: dict = {}
        q = (select(ReviewQueueItem, Attempt.user_id).join(Attempt, Attempt.id == ReviewQueueItem.attempt_id, isouter=True)
             .where(ReviewQueueItem.status != "resolved").order_by(ReviewQueueItem.created_at.desc()).limit(200))
        if cu.has("exams.review"):
            # Same visibility as the review queue: org-wide reviewers see everything, Assessment Reviewers only
            # cases assigned to them, managers also their people's cases.
            clause = review_scope_clause(db, cu)
            if clause is not None:
                q = q.where(clause)
            scope = scoped_user_ids(db, cu, "exams.review")
            qscope = None
        else:
            qscope = scope = scoped_user_ids(db, cu, "questions.manage")
        for it, uid in db.execute(q):
            if qscope is not None and (uid is None or uid not in qscope):
                continue
            if it.item_type in DISPUTE_TYPES:
                if it.question_id and it.question_id not in titles:
                    titles[it.question_id] = db.scalar(select(Question.title).where(Question.id == it.question_id))
                out["answer_key_disputes"].append({
                    "id": it.id, "item_type": it.item_type, "summary": it.summary, "priority": it.priority,
                    "question_id": it.question_id, "question": titles.get(it.question_id), "attempt_id": it.attempt_id,
                    "raised_by": users.get(it.raised_by) or users.get(uid),
                    "created_at": clock.aware(it.created_at).isoformat() if it.created_at else None})
                continue
            if not cu.has("exams.review"):
                continue
            out["result_reviews"].append({"id": it.id, "item_type": it.item_type, "summary": it.summary,
                                          "priority": it.priority, "status": it.status, "attempt_id": it.attempt_id,
                                          "employee": users.get(uid), "assigned_to_me": it.assigned_to == cu.id,
                                          "assigned_to": it.assigned_to, "assigned_to_name": users.get(it.assigned_to),
                                          "created_at": clock.aware(it.created_at).isoformat() if it.created_at else None})
        # The question bank is organization-wide, so pending question approvals go to org-wide reviewers only.
        org_q = (cu.has("exams.review") and cu.org_wide_for("exams.review")) or             (cu.has("questions.manage") and scoped_user_ids(db, cu, "questions.manage") is None)
        out["question_reviews"] = pending_question_reviews(db, users) if org_q else []
    if cu.has("exams.review"):
        org_wide = cu.org_wide_for("exams.review")
        scope = scoped_user_ids(db, cu, "exams.review")
        mine = assigned_attempt_ids(db, cu)
        q = (select(ProctoringEvent, Attempt).join(Attempt, Attempt.id == ProctoringEvent.attempt_id)
             .where(ProctoringEvent.review_status == "pending").order_by(ProctoringEvent.at.desc()).limit(200))
        names: dict = {}
        for ev, att in db.execute(q):
            if not org_wide and att.id not in mine and not (manager_scope_applies(cu, "exams.review") and scope and att.user_id in scope):
                continue
            if att.instance_id not in names:
                inst = db.get(AssessmentInstance, att.instance_id)
                a = db.get(Assessment, inst.assessment_id) if inst else None
                names[att.instance_id] = a.name if a else None
            out["proctoring_incidents"].append({"id": ev.id, "attempt_id": att.id, "employee": users.get(att.user_id),
                                                "assessment": names[att.instance_id], "event_type": ev.event_type,
                                                "source": ev.source, "action_taken": ev.action_taken,
                                                "ai_confidence": ev.ai_confidence, "at": clock.aware(ev.at).isoformat()})
            if len(out["proctoring_incidents"]) >= 50:
                break
    if cu.has("performance.review") or cu.has("performance.approve"):
        scope = scoped_user_ids(db, cu, "performance.review")
        q = (select(MonthlyPerformanceReview, PerformanceReviewCycle.period_month)
             .join(PerformanceReviewCycle, PerformanceReviewCycle.id == MonthlyPerformanceReview.cycle_id)
             .where(MonthlyPerformanceReview.status.in_(["pending_manager", "pending_approval"]),
                    MonthlyPerformanceReview.user_id != cu.id)
             .order_by(PerformanceReviewCycle.period_month.desc()))
        for r, m in db.execute(q):
            if not (r.reviewer_id == cu.id or scope is None or r.user_id in scope):
                continue
            item = {"review_id": r.id, "employee": users.get(r.user_id), "period_month": m, "status": r.status,
                    "calculated_score": r.calculated_score, "calculated_rating": r.calculated_rating,
                    "mine": r.reviewer_id == cu.id}
            if r.status == "pending_approval":
                if cu.has("performance.approve"):
                    out["awaiting_approval"].append(item)
            else:
                out["awaiting_review"].append(item)
    if cu.has("development.manage"):
        scope = scoped_user_ids(db, cu, "development.manage")
        cond = [DevelopmentPlan.status == "recommended", DevelopmentPlan.user_id != cu.id]
        if scope is not None:
            cond.append(DevelopmentPlan.user_id.in_(scope or {-1}))
        # The list is capped for display; the count is the real backlog.
        plans_total = db.scalar(select(func.count()).select_from(DevelopmentPlan).where(*cond)) or 0
        for p in db.scalars(select(DevelopmentPlan).where(*cond).order_by(DevelopmentPlan.created_at.desc()).limit(100)):
            out["plans_awaiting_approval"].append({"id": p.id, "employee": users.get(p.user_id), "title": p.title,
                                                   "review_id": p.review_id})
    hist = []
    for d, it in db.execute(select(ReviewDecision, ReviewQueueItem).join(ReviewQueueItem, ReviewQueueItem.id == ReviewDecision.queue_item_id)
                            .where(ReviewDecision.reviewer_id == cu.id).order_by(ReviewDecision.at.desc()).limit(20)):
        hist.append({"kind": "result_review", "at": clock.aware(d.at).isoformat(), "title": f"{it.item_type.replace('_', ' ')}: {d.decision}",
                     "detail": d.note, "link": f"/admin/attempts/{it.attempt_id}" if it.attempt_id else None})
    for h in db.scalars(select(PerformanceRatingHistory).where(PerformanceRatingHistory.actor_id == cu.id)
                        .order_by(PerformanceRatingHistory.at.desc()).limit(20)):
        hist.append({"kind": "monthly_review", "at": clock.aware(h.at).isoformat(),
                     "title": f"{users.get(h.user_id)} — {h.period_month}: {h.event.replace('_', ' ')}",
                     "detail": h.note, "link": f"/admin/performance/reviews/{h.review_id}"})
    out["history"] = sorted(hist, key=lambda x: x["at"], reverse=True)[:20]
    # Organization-wide reviewers may assign cases and see reviewer workload (/review-queue/assign, /workload).
    out["can_assign"] = cu.has("exams.review") and cu.org_wide_for("exams.review")
    out["counts"] = {k: len(out[k]) for k in ("result_reviews", "answer_key_disputes", "question_reviews",
                                              "proctoring_incidents", "awaiting_review", "awaiting_approval",
                                              "plans_awaiting_approval")}
    if cu.has("development.manage"):
        out["counts"]["plans_awaiting_approval"] = plans_total
    return out

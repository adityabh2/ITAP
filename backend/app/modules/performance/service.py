"""Monthly performance reviews.

The calculation is transparent and reproducible: every component carries its evidence, N/A components are excluded
and the remaining weights re-normalised, and approval freezes the breakdown into review_rating_details.

Transactions: calculation helpers only flush; endpoint functions and the worker job commit.
"""
import calendar
import re
from datetime import date, datetime, time, timezone

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import can_manage_user, scoped_user_ids
from ...core.security import CurrentUser
from ...models import (COMPONENTS, RATING_LABELS, AssessmentAssignment, AssessmentInstance, Attempt, Department,
                       Designation, DevelopmentActivity, DevelopmentPlan, EmployeeGoal, EmployeeProfile,
                       EmployeeSelfReview, EvaluationResult, ManagerReview, MonthlyPerformanceReview,
                       OrganizationSettings, PerformanceDispute, PerformanceRatingHistory, PerformanceRatingWeights,
                       PerformanceReviewComment, PerformanceReviewCycle, ReviewCriteria, ReviewRatingDetail, Skill,
                       SkillRatingHistory, User, WorkItem)
from ...integrations.ai import review_summary as review_ai
from ...services.audit import audit
from ...utils import get_or_404, row, rows
from ...utils.pagination import PageParams, envelope, fetch
from ..development.service import recommend_from_review
from ..notifications.service import notify, queue_email
from ..skills.service import set_rating, skill_matrix
from .schemas import ApproveIn, CriteriaIn, CycleIn, ManagerReviewIn, ResolveIn, SelfReviewIn, SummaryIn, WeightsIn

# Recommended default weights (spec §19). Bootstrap writes them for a new organization; an existing organization
# keeps whatever it stored until an administrator applies them explicitly (reset_default_weights). Learning is 0 by
# default but stays a full component so an organization can enable it by giving it a weight.
DEFAULT_WEIGHTS = {"assessments": 35, "skills": 25, "work": 25, "goals": 15, "learning": 0}
LEGACY_DEFAULT_WEIGHTS = {"skills": 30, "work": 30, "goals": 20, "assessments": 10, "learning": 10}
CYCLE_REVIEWS_CAP = 2000  # unpaged cycle review list never returns more than this


def month_bounds(period: str) -> tuple[date, date, datetime, datetime]:
    y, m = (int(x) for x in period.split("-"))
    start = date(y, m, 1)
    end = date(y, m, calendar.monthrange(y, m)[1])
    return start, end, datetime.combine(start, time.min, tzinfo=timezone.utc), \
        datetime.combine(end, time.max, tzinfo=timezone.utc)


def validate_weights(w: dict) -> dict:
    clean = {k: float(w.get(k, 0) or 0) for k in COMPONENTS}
    if any(v < 0 for v in clean.values()):
        raise HTTPException(422, "Weights cannot be negative")
    if abs(sum(clean.values()) - 100) > 0.01:
        raise HTTPException(422, f"Weights must total 100% (currently {sum(clean.values()):g}%)")
    return clean


def weights_for(db: Session, department_id: int | None, designation_id: int | None) -> dict:
    candidates = []
    if department_id and designation_id:
        candidates.append((department_id, designation_id))
    if designation_id:
        candidates.append((None, designation_id))
    if department_id:
        candidates.append((department_id, None))
    candidates.append((None, None))
    W = PerformanceRatingWeights
    for dept, desig in candidates:
        row = db.scalar(select(W).where(
            W.department_id.is_(None) if dept is None else W.department_id == dept,
            W.designation_id.is_(None) if desig is None else W.designation_id == desig))
        if row:
            return dict(row.weights)
    return dict(DEFAULT_WEIGHTS)


def score_to_rating(db: Session, score: float) -> int:
    s = db.scalar(select(OrganizationSettings))
    thresholds = (s.rating_thresholds if s else None) or [40, 55, 70, 85]
    level = 1
    for i, t in enumerate(thresholds):
        if score >= t:
            level = i + 2
    return level


def compute_components(db: Session, user_id: int, period: str) -> dict:
    start, end, start_dt, end_dt = month_bounds(period)
    comps: dict[str, dict] = {}

    # Skills: official level (fallback manager rating) relative to required level, weighted.
    rows = [r for r in skill_matrix(db, user_id) if r["required_level"]]
    rated = [r for r in rows if (r["current_level"] or r["manager_rating"])]
    if rated:
        tw = sum(r["weight"] for r in rated)
        score = sum(min((r["current_level"] or r["manager_rating"]) / r["required_level"], 1) * 100 * r["weight"]
                    for r in rated) / tw
        comps["skills"] = {"score": round(score, 2), "applicable": True, "details": {
            "rated_skills": len(rated), "required_skills": len(rows),
            "skills_meeting_requirement": sum(1 for r in rated if (r["current_level"] or r["manager_rating"]) >= r["required_level"])}}
    else:
        comps["skills"] = {"score": None, "applicable": False, "details": {"reason": "No rated required skills"}}

    # Work: distinct work items (never update counts) due or finished in the month.
    items = list(db.scalars(select(WorkItem).where(
        WorkItem.assignee_id == user_id, WorkItem.status != "cancelled",
        or_(and_(WorkItem.due_date >= start, WorkItem.due_date <= end),
            and_(WorkItem.verified_at >= start_dt, WorkItem.verified_at <= end_dt)))))
    if items:
        verified = [w for w in items if w.status == "verified"]
        weight = lambda w: {1: 0.75, 2: 1.0, 3: 1.5}.get(w.difficulty, 1.0)  # noqa: E731
        total_w = sum(weight(w) for w in items)
        completion = sum(weight(w) for w in verified) / total_w * 100
        rated_v = [w for w in verified if w.quality_rating]
        quality = (sum(w.quality_rating * weight(w) for w in rated_v) / sum(weight(w) for w in rated_v) / 5 * 100) if rated_v else 0
        on_time = [w for w in verified if w.due_date and w.completed_at and clock.aware(w.completed_at).date() <= w.due_date]
        timeliness = (len(on_time) / len(verified) * 100) if verified else 0
        score = completion * 0.4 + quality * 0.4 + timeliness * 0.2
        overdue = [w for w in items if w.status not in ("verified", "completed", "awaiting_verification")
                   and w.due_date and w.due_date < min(end, clock.now().date())]
        comps["work"] = {"score": round(score, 2), "applicable": True, "details": {
            "assigned": len(items), "verified": len(verified), "overdue": len(overdue),
            "completion_pct": round(completion, 1), "quality_pct": round(quality, 1),
            "timeliness_pct": round(timeliness, 1), "formula": "40% verified completion + 40% quality + 20% on-time"}}
    else:
        comps["work"] = {"score": None, "applicable": False, "details": {"reason": "No work assigned in period"}}

    # Goals due in the month.
    goals = list(db.scalars(select(EmployeeGoal).where(
        EmployeeGoal.user_id == user_id, EmployeeGoal.status != "cancelled",
        EmployeeGoal.due_date >= start, EmployeeGoal.due_date <= end)))
    if goals:
        vals, unverified = [], 0
        for g in goals:
            if g.verified_achievement is not None:
                vals.append(min(g.verified_achievement, 100))
            else:
                unverified += 1
                vals.append(min(g.current_value / g.target_value * 100, 100) if g.target_value else 0)
        comps["goals"] = {"score": round(sum(vals) / len(vals), 2), "applicable": True,
                          "details": {"goals": len(goals), "unverified": unverified}}
    else:
        comps["goals"] = {"score": None, "applicable": False, "details": {"reason": "No goals due in period"}}

    # Assessments: evaluated attempts in month (best attempt per instance) + missed assignments as 0.
    res = list(db.execute(select(Attempt, EvaluationResult).join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
                          .where(Attempt.user_id == user_id, Attempt.submitted_at >= start_dt, Attempt.submitted_at <= end_dt)))
    best: dict[int, float] = {}
    for att, r in res:
        best[att.instance_id] = max(best.get(att.instance_id, 0), r.percentage)
    missed = list(db.scalars(select(AssessmentAssignment.id).join(AssessmentInstance, AssessmentInstance.id == AssessmentAssignment.instance_id)
                             .where(AssessmentAssignment.user_id == user_id, AssessmentAssignment.status == "missed",
                                    AssessmentInstance.closes_at >= start_dt, AssessmentInstance.closes_at <= end_dt)))
    vals = list(best.values()) + [0.0] * len(missed)
    if vals:
        comps["assessments"] = {"score": round(sum(vals) / len(vals), 2), "applicable": True,
                                "details": {"taken": len(best), "missed": len(missed)}}
    else:
        comps["assessments"] = {"score": None, "applicable": False, "details": {"reason": "No assessments in period"}}

    # Learning: development activities due/completed in month, plus evidence-based skill improvement.
    acts = list(db.scalars(select(DevelopmentActivity).join(DevelopmentPlan, DevelopmentPlan.id == DevelopmentActivity.plan_id)
                           .where(DevelopmentPlan.user_id == user_id, DevelopmentActivity.status != "cancelled",
                                  or_(and_(DevelopmentActivity.due_date >= start, DevelopmentActivity.due_date <= end),
                                      and_(DevelopmentActivity.completed_at >= start_dt, DevelopmentActivity.completed_at <= end_dt)))))
    improved = list(db.scalars(select(SkillRatingHistory).where(
        SkillRatingHistory.user_id == user_id, SkillRatingHistory.rating_type == "official",
        SkillRatingHistory.at >= start_dt, SkillRatingHistory.at <= end_dt)))
    ups = [h for h in improved if (h.old_level or 0) < h.new_level]
    if acts:
        done = [a for a in acts if a.status == "completed"]
        score = len(done) / len(acts) * 70 + (30 if ups else 0)
        comps["learning"] = {"score": round(score, 2), "applicable": True, "details": {
            "activities": len(acts), "completed": len(done), "skill_improvements": len(ups),
            "formula": "70% activity completion + 30% if an evidence-backed skill level improved"}}
    else:
        comps["learning"] = {"score": None, "applicable": False, "details": {"reason": "No development activities in period"}}
    return comps


def combine(components: dict, weights: dict, manager_scores: dict | None = None) -> dict:
    manager_scores = manager_scores or {}
    rows, applicable_w = [], 0.0
    for c in COMPONENTS:
        sys = components.get(c, {})
        ms = manager_scores.get(c)
        used = ms if ms is not None else sys.get("score")
        applicable = used is not None
        if applicable:
            applicable_w += weights.get(c, 0)
        rows.append({"component": c, "system_score": sys.get("score"), "manager_score": ms, "used_score": used,
                     "applicable": applicable, "weight": weights.get(c, 0)})
    total = 0.0
    for r in rows:
        r["effective_weight"] = round(r["weight"] / applicable_w * 100, 4) if r["applicable"] and applicable_w else 0.0
        r["contribution"] = round(r["used_score"] * r["effective_weight"] / 100, 4) if r["applicable"] else 0.0
        total += r["contribution"]
    return {"rows": rows, "score": round(total, 2) if applicable_w else None}


def refresh_review(db: Session, review: MonthlyPerformanceReview) -> MonthlyPerformanceReview:
    if review.status in ("approved", "published"):
        return review  # frozen
    cycle = db.get(PerformanceReviewCycle, review.cycle_id)
    review.system_components = compute_components(db, review.user_id, cycle.period_month)
    review.weights_used = weights_for(db, review.department_id, review.designation_id)
    mr = db.scalar(select(ManagerReview).where(ManagerReview.review_id == review.id))
    out = combine(review.system_components, review.weights_used, mr.component_scores if mr else None)
    review.calculated_score = out["score"]
    review.calculated_rating = score_to_rating(db, out["score"]) if out["score"] is not None else None
    return review


def freeze_breakdown(db: Session, review: MonthlyPerformanceReview, manager_scores: dict | None) -> dict:
    out = combine(review.system_components, review.weights_used, manager_scores)
    db.query(ReviewRatingDetail).filter(ReviewRatingDetail.review_id == review.id).delete()
    for r in out["rows"]:
        db.add(ReviewRatingDetail(review_id=review.id, **r))
    return out


def generate_reviews(db: Session, cycle: PerformanceReviewCycle) -> int:
    q = select(User, EmployeeProfile).join(EmployeeProfile, EmployeeProfile.user_id == User.id).where(User.status == "active")
    if cycle.scope == "department" and cycle.department_id:
        q = q.where(EmployeeProfile.department_id == cycle.department_id)
    elif cycle.scope == "individual":
        q = q.where(User.id.in_(cycle.user_ids or []))
    created = 0
    for user, prof in db.execute(q):
        if db.scalar(select(MonthlyPerformanceReview.id).where(MonthlyPerformanceReview.cycle_id == cycle.id,
                                                               MonthlyPerformanceReview.user_id == user.id)):
            continue
        r = MonthlyPerformanceReview(cycle_id=cycle.id, user_id=user.id, reviewer_id=prof.manager_id,
                                     department_id=prof.department_id, designation_id=prof.designation_id,
                                     status="pending_self" if cycle.self_review_enabled else "pending_manager")
        db.add(r)
        db.flush()
        refresh_review(db, r)
        created += 1
    return created


COMPONENT_LABELS = {"skills": "Skills & competencies", "work": "Verified work quality & completion",
                    "goals": "Goals & targets", "assessments": "Weekly/monthly assessments",
                    "learning": "Learning & improvement"}


# ---------------------------------------------------------------- comparison, development areas, summary

def review_scores(db: Session, r: MonthlyPerformanceReview) -> dict:
    """{overall, components:{c: used score or None}} — the frozen breakdown once approved, else the live one."""
    if r.status in ("approved", "published"):
        details = list(db.scalars(select(ReviewRatingDetail).where(ReviewRatingDetail.review_id == r.id)))
        if details:
            return {"overall": r.final_score,
                    "components": {d.component: (d.used_score if d.applicable else None) for d in details}}
    mr = db.scalar(select(ManagerReview).where(ManagerReview.review_id == r.id))
    out = combine(r.system_components or {}, r.weights_used or {}, mr.component_scores if mr else None)
    return {"overall": out["score"], "components": {x["component"]: x["used_score"] for x in out["rows"]}}


def previous_review(db: Session, r: MonthlyPerformanceReview, published_only: bool = False) -> tuple | None:
    """(review, period) of the employee's most recent review in an earlier month."""
    period = db.scalar(select(PerformanceReviewCycle.period_month).where(PerformanceReviewCycle.id == r.cycle_id))
    q = (select(MonthlyPerformanceReview, PerformanceReviewCycle.period_month)
         .join(PerformanceReviewCycle, PerformanceReviewCycle.id == MonthlyPerformanceReview.cycle_id)
         .where(MonthlyPerformanceReview.user_id == r.user_id, PerformanceReviewCycle.period_month < period)
         .order_by(PerformanceReviewCycle.period_month.desc(), MonthlyPerformanceReview.id.desc()))
    if published_only:
        q = q.where(MonthlyPerformanceReview.status == "published")
    found = db.execute(q.limit(1)).first()
    return (found[0], found[1]) if found else None


def _delta(cur: float | None, prev: float | None) -> dict:
    change = round(cur - prev, 2) if cur is not None and prev is not None else None
    pct = round((cur - prev) / prev * 100, 1) if change is not None and prev else None
    return {"current": cur, "previous": prev, "change": change, "improvement_pct": pct}


def _prev_month(period: str) -> str:
    y, m = (int(x) for x in period.split("-"))
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def comparison(db: Session, r: MonthlyPerformanceReview, published_only: bool = False) -> dict:
    """Previous-month comparison per component and overall. improvement_pct = (current - previous) / previous x 100;
    None where either side is N/A or the previous score is 0."""
    period = db.scalar(select(PerformanceReviewCycle.period_month).where(PerformanceReviewCycle.id == r.cycle_id))
    cur = review_scores(db, r)
    prev = previous_review(db, r, published_only)
    if not prev:
        return {"previous_period": None, "previous_review_id": None, "consecutive": False,
                "overall": _delta(cur["overall"], None),
                "components": [{"component": c, **_delta(cur["components"].get(c), None)} for c in COMPONENTS]}
    pr, pperiod = prev
    ps = review_scores(db, pr)
    return {"previous_period": pperiod, "previous_review_id": pr.id, "consecutive": pperiod == _prev_month(period),
            "overall": _delta(cur["overall"], ps["overall"]),
            "components": [{"component": c, **_delta(cur["components"].get(c), ps["components"].get(c))}
                           for c in COMPONENTS]}


def component_target(db: Session) -> float:
    """A component scoring below the 'Meets Expectations' threshold (organization rating thresholds) needs development."""
    s = db.scalar(select(OrganizationSettings))
    thresholds = (s.rating_thresholds if s else None) or [40, 55, 70, 85]
    return float(thresholds[1]) if len(thresholds) > 1 else 55.0


def development_areas(db: Session, r: MonthlyPerformanceReview) -> list[dict]:
    """Areas requiring development: required skills below their level (largest weighted gap first), then components
    with a weight that scored below target. N/A components are never listed."""
    out = []
    for s in sorted((x for x in skill_matrix(db, r.user_id) if x["required_level"] and x["gap"] > 0),
                    key=lambda x: (-x["gap"] * (x["weight"] or 1), x["skill"])):
        out.append({"kind": "skill", "skill_id": s["skill_id"], "label": s["skill"], "current_level": s["current_level"],
                    "target_level": s["required_level"], "gap": s["gap"], "weight": s["weight"],
                    "reason": f"Level {s['current_level'] or 'unrated'} against required {s['required_level']}"})
    target = component_target(db)
    scores = review_scores(db, r)["components"]
    weights = r.weights_used or {}
    for c in COMPONENTS:
        v = scores.get(c)
        if v is not None and (weights.get(c) or 0) > 0 and v < target:
            out.append({"kind": "component", "component": c, "label": COMPONENT_LABELS[c], "score": round(v, 2),
                        "target": target, "reason": f"Scored {v:.0f} against a target of {target:.0f}"})
    return out


def _fmt(v: float | None) -> str:
    return "N/A" if v is None else f"{v:.0f}"


def template_summary(name: str, period: str, scores: dict, cmp: dict, areas: list[dict], target: float) -> str:
    """Deterministic draft used when Claude is not configured or unavailable. States facts only; never a rating."""
    y, m = (int(x) for x in period.split("-"))
    month = f"{calendar.month_name[m]} {y}"
    lines = []
    overall = scores["overall"]
    o = cmp["overall"]
    trend = ""
    if o["change"] is not None:
        direction = "up" if o["change"] > 0 else "down" if o["change"] < 0 else "unchanged"
        trend = (f", {direction} {abs(o['change']):.1f} points from {cmp['previous_period']}" if direction != "unchanged"
                 else f", unchanged from {cmp['previous_period']}")
    elif cmp["previous_period"] is None:
        trend = " (first review on record)"
    lines.append(f"{name}'s calculated score for {month} is {_fmt(overall)}{trend}.")
    comps = [(c, v) for c, v in scores["components"].items() if v is not None]
    strong = sorted([(c, v) for c, v in comps if v >= target], key=lambda x: -x[1])
    na = [COMPONENT_LABELS[c].lower() for c, v in scores["components"].items() if v is None]
    if strong:
        lines.append("Went well: " + "; ".join(f"{COMPONENT_LABELS[c]} ({_fmt(v)})" for c, v in strong) + ".")
    improved = [x for x in cmp["components"] if x["change"] is not None and x["change"] > 0]
    if improved:
        lines.append("Improved since last review: " + "; ".join(
            f"{COMPONENT_LABELS[x['component']]} (+{x['change']:.1f})" for x in improved) + ".")
    if areas:
        lines.append("Areas requiring development: " + "; ".join(f"{a['label']} — {a['reason'].lower()}" for a in areas[:6]) + ".")
        lines.append("Focus for next month: " + ", ".join(a["label"] for a in areas[:3]) + ".")
    else:
        lines.append("No component or required skill is below target this month.")
    if na:
        lines.append("Not applicable this month (no evidence, excluded from the score): " + ", ".join(na) + ".")
    return "\n\n".join(lines)


def summary_view(db: Session, r: MonthlyPerformanceReview, reviewer: bool) -> dict | None:
    if reviewer:
        users = {u.id: u.full_name for u in db.scalars(select(User).where(User.id == r.summary_approved_by))} \
            if r.summary_approved_by else {}
        return {"status": r.summary_status or "none", "source": r.summary_source, "draft": r.summary_draft,
                "text": r.summary_text, "generated_at": r.summary_generated_at.isoformat() if r.summary_generated_at else None,
                "approved_at": r.summary_approved_at.isoformat() if r.summary_approved_at else None,
                "approved_by": users.get(r.summary_approved_by), "ai_available": review_ai.ai_available(),
                "locked": r.status == "published" and r.summary_status == "approved"}
    if r.status == "published" and r.summary_status == "approved":
        return {"status": "approved", "text": r.summary_text,
                "approved_at": r.summary_approved_at.isoformat() if r.summary_approved_at else None}
    return None


def draft_summary(db: Session, cu: CurrentUser, rid: int) -> dict:
    r = get_or_404(db, MonthlyPerformanceReview, rid, "Review")
    if not can_review(db, cu, r):
        raise HTTPException(403, "You are not a reviewer for this employee")
    if r.status == "published" and r.summary_status == "approved":
        raise HTTPException(409, "The approved summary of a published review cannot be redrafted")
    refresh_review(db, r)
    period = db.get(PerformanceReviewCycle, r.cycle_id).period_month
    name = db.get(User, r.user_id).full_name
    scores, cmp, areas = review_scores(db, r), comparison(db, r), development_areas(db, r)
    mr = db.scalar(select(ManagerReview).where(ManagerReview.review_id == r.id))
    facts = {"employee_first_name": name.split()[0] if name else "The employee", "month": period,
             "overall_score": scores["overall"],
             "components": {COMPONENT_LABELS[c]: v for c, v in scores["components"].items()},
             "previous_month": cmp["previous_period"], "overall_change": cmp["overall"]["change"],
             "component_changes": {COMPONENT_LABELS[x["component"]]: x["change"] for x in cmp["components"]},
             "development_areas": [a["label"] + ": " + a["reason"] for a in areas],
             "manager_feedback": mr.feedback if mr else None,
             "evidence": {c: (v or {}).get("details") for c, v in (r.system_components or {}).items()}}
    text, source = review_ai.draft_summary(facts), "ai"
    if not text:
        text, source = template_summary(name, period, scores, cmp, areas, component_target(db)), "template"
    r.summary_draft, r.summary_source, r.summary_status = text, source, "draft"
    r.summary_generated_at = clock.now()
    r.summary_text = r.summary_approved_by = r.summary_approved_at = None
    audit(db, cu.id, "performance.summary_draft", "monthly_review", r.id, new={"source": source})
    db.commit()
    return summary_view(db, r, True)


def save_summary(db: Session, cu: CurrentUser, rid: int, body: SummaryIn) -> dict:
    """Edit the draft; with approve=true the edited text becomes the approved summary the employee sees once the
    review is published. Approving the summary never changes the rating."""
    r = get_or_404(db, MonthlyPerformanceReview, rid, "Review")
    if not can_review(db, cu, r):
        raise HTTPException(403, "You are not a reviewer for this employee")
    if r.status == "published" and r.summary_status == "approved":
        raise HTTPException(409, "The approved summary of a published review cannot be changed")
    text = body.text.strip()
    if body.approve and not cu.has("performance.approve"):
        raise HTTPException(403, "Approving the summary requires the approve permission")
    old = {"status": r.summary_status, "text": r.summary_text}
    r.summary_draft = text
    if not r.summary_source:
        r.summary_source = "manual"
    if body.approve:
        r.summary_text, r.summary_status = text, "approved"
        r.summary_approved_by, r.summary_approved_at = cu.id, clock.now()
    else:
        r.summary_status, r.summary_text, r.summary_approved_by, r.summary_approved_at = "draft", None, None, None
    audit(db, cu.id, "performance.summary_approve" if body.approve else "performance.summary_edit", "monthly_review",
          r.id, old, {"status": r.summary_status, "text": text})
    db.commit()
    return summary_view(db, r, True)


# =========================================================================== endpoint functions


# ---------------------------------------------------------------- weights & criteria

def list_weights(db: Session) -> list[dict]:
    d = {x.id: x.name for x in db.scalars(select(Department))}
    g = {x.id: x.name for x in db.scalars(select(Designation))}
    return [{**row(w), "department": d.get(w.department_id), "designation": g.get(w.designation_id)}
            for w in db.scalars(select(PerformanceRatingWeights))]


def set_weights(db: Session, cu: CurrentUser, body: WeightsIn) -> dict:
    clean = validate_weights(body.weights)
    W = PerformanceRatingWeights
    w = db.scalar(select(W).where(
        W.department_id.is_(None) if body.department_id is None else W.department_id == body.department_id,
        W.designation_id.is_(None) if body.designation_id is None else W.designation_id == body.designation_id))
    old = dict(w.weights) if w else None
    if not w:
        w = W(department_id=body.department_id, designation_id=body.designation_id, weights=clean)
        db.add(w)
    else:
        w.weights = clean
    db.flush()
    audit(db, cu.id, "performance.weights", "performance_rating_weights", w.id, {"weights": old}, {"weights": clean})
    db.commit()
    return row(w)


def _org_default(db: Session) -> PerformanceRatingWeights | None:
    W = PerformanceRatingWeights
    return db.scalar(select(W).where(W.department_id.is_(None), W.designation_id.is_(None)))


def recommended_weights(db: Session) -> dict:
    cur = _org_default(db)
    current = dict(cur.weights) if cur else None
    same = current is not None and all(abs(float(current.get(k, 0) or 0) - v) < 0.01 for k, v in DEFAULT_WEIGHTS.items())
    return {"weights": dict(DEFAULT_WEIGHTS), "organization_default": current, "matches_recommended": same}


def reset_default_weights(db: Session, cu: CurrentUser) -> dict:
    """Explicitly apply the recommended weights to the organization default. Department/designation overrides and
    reviews already calculated are untouched (open reviews pick the new weights up on their next refresh)."""
    w = _org_default(db)
    old = dict(w.weights) if w else None
    if not w:
        w = PerformanceRatingWeights(weights=dict(DEFAULT_WEIGHTS))
        db.add(w)
    else:
        w.weights = dict(DEFAULT_WEIGHTS)
    db.flush()
    audit(db, cu.id, "performance.weights_reset", "performance_rating_weights", w.id, {"weights": old},
          {"weights": dict(DEFAULT_WEIGHTS)})
    db.commit()
    return row(w)


def delete_weights(db: Session, cu: CurrentUser, wid: int) -> dict:
    w = get_or_404(db, PerformanceRatingWeights, wid, "Weights")
    if w.department_id is None and w.designation_id is None:
        raise HTTPException(400, "The organization default cannot be removed")
    audit(db, cu.id, "performance.weights_delete", "performance_rating_weights", w.id, {"weights": w.weights}, None)
    db.delete(w)
    db.commit()
    return {"ok": True}


def list_criteria(db: Session) -> list[dict]:
    return rows(db.scalars(select(ReviewCriteria).order_by(ReviewCriteria.level)))


def set_criteria(db: Session, cu: CurrentUser, body: list[CriteriaIn]) -> dict:
    for c in body:
        r = db.scalar(select(ReviewCriteria).where(ReviewCriteria.level == c.level))
        r.label, r.description = c.label, c.description
    audit(db, cu.id, "performance.criteria", "review_criteria", None, new={"criteria": [c.model_dump() for c in body]})
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- cycles

def list_cycles(db: Session, cu: CurrentUser | None = None) -> list[dict]:
    """All cycles for organization-wide callers. A scoped caller (custom or manager role) sees only cycles with
    reviews of their people (or assigned to them as reviewer), and status counts from those reviews only."""
    M = MonthlyPerformanceReview
    rq = select(M)
    if cu is not None and not any(cu.org_wide_for(p) for p in ("performance.cycles", "performance.review",
                                                                "performance.approve")):
        scope = set()
        for p in ("performance.review", "performance.approve", "performance.cycles"):
            if cu.has(p):
                scope |= scoped_user_ids(db, cu, p) or set()
        rq = rq.where(or_(M.user_id.in_(scope or {-1}), M.reviewer_id == cu.id))
    out = []
    visible = None if rq.whereclause is None else set(db.scalars(select(M.cycle_id).where(rq.whereclause).distinct()))
    for c in db.scalars(select(PerformanceReviewCycle).order_by(PerformanceReviewCycle.period_month.desc())):
        if visible is not None and c.id not in visible:
            continue
        statuses = [r.status for r in db.scalars(rq.where(M.cycle_id == c.id))]
        out.append({**row(c), "review_count": len(statuses),
                    "status_counts": {s: statuses.count(s) for s in set(statuses)}})
    return out


def create_cycle(db: Session, cu: CurrentUser, body: CycleIn) -> dict:
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", body.period_month):
        raise HTTPException(422, "Month must be YYYY-MM")
    if body.scope not in ("organization", "department", "individual"):
        raise HTTPException(422, "Invalid scope")
    if body.scope == "department" and not body.department_id:
        raise HTTPException(422, "Choose a department")
    if body.scope == "individual" and not body.user_ids:
        raise HTTPException(422, "Choose employees")
    if body.end_date < body.start_date:
        raise HTTPException(422, "End date must be after start date")
    c = PerformanceReviewCycle(**body.model_dump(), created_by=cu.id, status="open")
    db.add(c)
    db.flush()
    n = generate_reviews(db, c)
    _notify_cycle_open(db, c)
    audit(db, cu.id, "performance.cycle_create", "performance_review_cycle", c.id, new={**body.model_dump(mode="json"), "reviews": n})
    db.commit()
    return {**row(c), "reviews_created": n}


def _notify_cycle_open(db: Session, c: PerformanceReviewCycle) -> None:
    for r in db.scalars(select(MonthlyPerformanceReview).where(MonthlyPerformanceReview.cycle_id == c.id)):
        u = db.get(User, r.user_id)
        notify(db, u.id, "review", f"Monthly review open: {c.period_month}", link=f"/my/performance/{r.id}",
               dedupe_key=f"cycle-open:{c.id}:{u.id}")
        queue_email(db, "review_opened", u, {"month": c.period_month, "deadline": str(c.self_review_deadline or c.end_date)},
                    dedupe_key=f"email:cycle-open:{c.id}:{u.id}")


def regenerate(db: Session, cu: CurrentUser, cid: int) -> dict:
    c = get_or_404(db, PerformanceReviewCycle, cid, "Cycle")
    if c.status == "closed":
        raise HTTPException(409, "Cycle is closed")
    n = generate_reviews(db, c)
    _notify_cycle_open(db, c)
    db.commit()
    return {"reviews_created": n}


def close_cycle(db: Session, cu: CurrentUser, cid: int) -> dict:
    c = get_or_404(db, PerformanceReviewCycle, cid, "Cycle")
    c.status = "closed"
    audit(db, cu.id, "performance.cycle_close", "performance_review_cycle", c.id)
    db.commit()
    return row(c)


def review_summary(db: Session, r: MonthlyPerformanceReview, users: dict) -> dict:
    out = row(r, exclude=["system_components"])
    out["employee"] = users.get(r.user_id)
    out["reviewer"] = users.get(r.reviewer_id)
    out["final_rating_label"] = RATING_LABELS.get(r.final_rating)
    out["calculated_rating_label"] = RATING_LABELS.get(r.calculated_rating)
    return out


def cycle_reviews(db: Session, cu: CurrentUser, cid: int, search: str | None = None, department_id: int | None = None,
                  designation_id: int | None = None, status: str | None = None, sort: str | None = None,
                  page: int | None = None, page_size: int | None = None) -> list[dict] | dict:
    """Reviews of one cycle the caller may see (scope applied before counting). `sort`: employee (default) | status |
    score | rating | department, `-` prefix for descending."""
    M = MonthlyPerformanceReview
    q = select(M).where(M.cycle_id == cid)
    scope = scoped_user_ids(db, cu, "performance.review")
    if scope is not None:
        q = q.where(or_(M.user_id.in_(scope), M.reviewer_id == cu.id))
    if department_id:
        q = q.where(M.department_id == department_id)
    if designation_id:
        q = q.where(M.designation_id == designation_id)
    if status:
        q = q.where(M.status.in_(status.split(",")))
    emp_name = select(User.full_name).where(User.id == M.user_id).scalar_subquery()
    if search and search.strip():
        q = q.where(func.lower(emp_name).like(f"%{search.strip().lower()}%"))
    key, desc = (sort or "employee").lstrip("-"), (sort or "").startswith("-")
    sorts = {"employee": emp_name, "status": M.status, "score": func.coalesce(M.final_score, M.calculated_score),
             "rating": func.coalesce(M.final_rating, M.calculated_rating),
             "department": select(Department.name).where(Department.id == M.department_id).scalar_subquery()}
    col = sorts.get(key, emp_name)
    p = PageParams(page, page_size, cap=CYCLE_REVIEWS_CAP)
    items, total = fetch(db, q.order_by((col.desc() if desc else col.asc()).nulls_last(), M.id.desc() if desc else M.id.asc()), p)
    ids = {r.user_id for r in items} | {r.reviewer_id for r in items if r.reviewer_id}
    users = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
    out = [review_summary(db, r, users) for r in items]
    return envelope(out, total, p) if p.paged else out


# ---------------------------------------------------------------- single review

def can_review(db: Session, cu: CurrentUser, r: MonthlyPerformanceReview) -> bool:
    return r.user_id != cu.id and (cu.has("performance.review") or cu.has("performance.approve")) and (
        r.reviewer_id == cu.id or can_manage_user(db, cu, r.user_id, "performance.review"))


def _load(db: Session, cu: CurrentUser, rid: int) -> tuple[MonthlyPerformanceReview, bool]:
    r = get_or_404(db, MonthlyPerformanceReview, rid, "Review")
    is_self = r.user_id == cu.id
    if not is_self and not can_review(db, cu, r) and not cu.has("performance.cycles"):
        raise HTTPException(403, "You cannot access this review")
    return r, is_self


def get_review(db: Session, cu: CurrentUser, rid: int) -> dict:
    r, is_self = _load(db, cu, rid)
    is_reviewer = can_review(db, cu, r)
    # Before publication the employee sees their own self-review and the evidence, not the manager's rating.
    c = db.get(PerformanceReviewCycle, r.cycle_id)
    users = {u.id: u.full_name for u in db.scalars(select(User))}
    out = review_summary(db, r, users)
    out["cycle"] = row(c)
    out["components"] = r.system_components
    out["component_labels"] = dict(COMPONENT_LABELS)
    sr = db.scalar(select(EmployeeSelfReview).where(EmployeeSelfReview.review_id == r.id))
    mr = db.scalar(select(ManagerReview).where(ManagerReview.review_id == r.id))
    out["self_review"] = row(sr)
    show_manager = not is_self or is_reviewer or r.status == "published"
    out["manager_review"] = row(mr) if show_manager else None
    if r.status in ("approved", "published"):
        out["breakdown"] = rows(db.scalars(select(ReviewRatingDetail).where(ReviewRatingDetail.review_id == r.id)))
    else:
        out["breakdown"] = combine(r.system_components, r.weights_used,
                                   (mr.component_scores if mr and show_manager else None))["rows"]
    if is_self and not show_manager:
        out["calculated_score"] = out["calculated_rating"] = out["calculated_rating_label"] = None
        out["final_rating"] = out["final_score"] = out["final_rating_label"] = None
    out["skills"] = skill_matrix(db, r.user_id)
    out["comments"] = [{**row(x), "author": users.get(x.author_id)} for x in db.scalars(
        select(PerformanceReviewComment).where(PerformanceReviewComment.review_id == r.id).order_by(PerformanceReviewComment.at))]
    out["history"] = [] if (is_self and not show_manager) else [{**row(h), "actor": users.get(h.actor_id)} for h in db.scalars(
        select(PerformanceRatingHistory).where(PerformanceRatingHistory.review_id == r.id).order_by(PerformanceRatingHistory.at))]
    out["disputes"] = rows(db.scalars(select(PerformanceDispute).where(PerformanceDispute.review_id == r.id)))
    out["can_review"] = is_reviewer
    out["can_approve"] = is_reviewer and cu.has("performance.approve")
    out["is_self"] = is_self
    out["criteria"] = rows(db.scalars(select(ReviewCriteria).order_by(ReviewCriteria.level)))
    hidden = is_self and not show_manager
    # Employees only ever compare against their own published reviews.
    out["comparison"] = None if hidden else comparison(db, r, published_only=is_self and not is_reviewer)
    out["development_areas"] = [] if hidden else development_areas(db, r)
    out["development_target"] = component_target(db)
    out["summary"] = summary_view(db, r, is_reviewer)
    plan = db.scalar(select(DevelopmentPlan).where(DevelopmentPlan.review_id == r.id,
                                                   DevelopmentPlan.source == "review_recommendation"))
    out["development_plan"] = ({"id": plan.id, "status": plan.status, "title": plan.title}
                               if plan and (is_reviewer or plan.status != "recommended") else None)
    return out


def refresh(db: Session, cu: CurrentUser, rid: int) -> dict:
    r, _ = _load(db, cu, rid)
    refresh_review(db, r)
    db.commit()
    return {"calculated_score": r.calculated_score if not (r.user_id == cu.id and r.status != "published") else None}


def self_review(db: Session, cu: CurrentUser, rid: int, body: SelfReviewIn) -> dict:
    r = get_or_404(db, MonthlyPerformanceReview, rid, "Review")
    if r.user_id != cu.id:
        raise HTTPException(403, "Only the employee can write the self-review")
    c = db.get(PerformanceReviewCycle, r.cycle_id)
    if not c.self_review_enabled:
        raise HTTPException(409, "Self-review is not enabled for this cycle")
    if r.status != "pending_self":
        raise HTTPException(409, "The self-review has already been submitted")
    if any(not 1 <= v <= 5 for v in body.skill_ratings.values()):
        raise HTTPException(422, "Skill ratings must be 1–5")
    sr = db.scalar(select(EmployeeSelfReview).where(EmployeeSelfReview.review_id == r.id))
    if not sr:
        sr = EmployeeSelfReview(review_id=r.id)
        db.add(sr)
    sr.skill_ratings, sr.achievements = body.skill_ratings, body.achievements
    sr.improvement_areas, sr.comments = body.improvement_areas, body.comments
    if body.submit:
        sr.submitted_at = clock.now()
        r.status = "pending_manager"
        for sid, lvl in body.skill_ratings.items():
            if db.get(Skill, int(sid)):
                set_rating(db, cu.id, cu.id, int(sid), "self", lvl, f"Self-review {c.period_month}")
        if r.reviewer_id:
            notify(db, r.reviewer_id, "review", f"Self-review submitted: {db.get(User, r.user_id).full_name}",
                   link=f"/admin/performance/reviews/{r.id}", dedupe_key=f"selfdone:{r.id}")
        audit(db, cu.id, "performance.self_submit", "monthly_review", r.id, new=body.model_dump())
    db.commit()
    return row(sr)


def manager_review(db: Session, cu: CurrentUser, rid: int, body: ManagerReviewIn) -> dict:
    r = get_or_404(db, MonthlyPerformanceReview, rid, "Review")
    if not can_review(db, cu, r):
        raise HTTPException(403, "You are not a reviewer for this employee")
    if r.status in ("approved", "published"):
        raise HTTPException(409, "This review is already approved")
    for k, v in body.component_scores.items():
        if k not in COMPONENTS:
            raise HTTPException(422, f"Unknown component {k}")
        if v is not None and not 0 <= v <= 100:
            raise HTTPException(422, "Component scores must be 0–100")
        sysv = (r.system_components.get(k) or {}).get("score")
        if v is not None and sysv is not None and abs(v - sysv) > 0.01 and not (body.component_notes.get(k) or "").strip():
            raise HTTPException(422, f"Explain why the {k} score differs from the calculated evidence")
    if any(not 1 <= v <= 5 for v in body.skill_ratings.values()):
        raise HTTPException(422, "Skill ratings must be 1–5")
    mr = db.scalar(select(ManagerReview).where(ManagerReview.review_id == r.id))
    if not mr:
        mr = ManagerReview(review_id=r.id, reviewer_id=cu.id)
        db.add(mr)
    mr.reviewer_id = cu.id
    mr.component_scores = {k: v for k, v in body.component_scores.items() if v is not None}
    mr.component_notes = body.component_notes
    mr.skill_ratings = body.skill_ratings
    mr.proposed_rating = body.proposed_rating
    mr.rating_justification = body.rating_justification
    mr.feedback, mr.development_recommendations = body.feedback, body.development_recommendations
    db.flush()
    refresh_review(db, r)
    if body.submit:
        if not body.feedback:
            raise HTTPException(422, "Feedback is required")
        mr.submitted_at = clock.now()
        r.status = "pending_approval"
        c = db.get(PerformanceReviewCycle, r.cycle_id)
        for sid, lvl in body.skill_ratings.items():
            if db.get(Skill, int(sid)):
                set_rating(db, cu.id, r.user_id, int(sid), "manager", lvl, f"Monthly review {c.period_month}")
        audit(db, cu.id, "performance.manager_submit", "monthly_review", r.id, new=body.model_dump())
    db.commit()
    return {"manager_review": row(mr), "calculated_score": r.calculated_score, "calculated_rating": r.calculated_rating}


def approve(db: Session, cu: CurrentUser, rid: int, body: ApproveIn) -> dict:
    r = get_or_404(db, MonthlyPerformanceReview, rid, "Review")
    if not can_review(db, cu, r):
        raise HTTPException(403, "You cannot approve this review")
    if r.status != "pending_approval":
        raise HTTPException(409, "The manager review must be submitted before approval")
    refresh_review(db, r)
    mr = db.scalar(select(ManagerReview).where(ManagerReview.review_id == r.id))
    if r.calculated_rating is None and not (body.justification or "").strip():
        raise HTTPException(422, "No component has evidence; a written justification is required")
    if r.calculated_rating is not None and body.final_rating != r.calculated_rating and not (body.justification or "").strip():
        raise HTTPException(422, "Explain why the final rating differs from the calculated rating")
    out = freeze_breakdown(db, r, mr.component_scores if mr else None)
    r.final_rating, r.final_score = body.final_rating, out["score"]
    r.status, r.approved_by, r.approved_at = "approved", cu.id, clock.now()
    c = db.get(PerformanceReviewCycle, r.cycle_id)
    db.add(PerformanceRatingHistory(review_id=r.id, user_id=r.user_id, period_month=c.period_month, event="approved",
                                    rating=body.final_rating, score=out["score"], actor_id=cu.id,
                                    note=body.justification, at=clock.now()))
    audit(db, cu.id, "performance.approve", "monthly_review", r.id,
          {"calculated_rating": r.calculated_rating}, {"final_rating": body.final_rating, "score": out["score"],
                                                       "justification": body.justification})
    db.flush()
    plan = recommend_from_review(db, r, c.period_month, development_areas(db, r), cu.id)
    db.commit()
    return {"status": r.status, "final_rating": r.final_rating,
            "development_plan": {"id": plan.id, "status": plan.status} if plan else None}


def publish(db: Session, cu: CurrentUser, rid: int) -> dict:
    r = get_or_404(db, MonthlyPerformanceReview, rid, "Review")
    if not can_review(db, cu, r):
        raise HTTPException(403, "You cannot publish this review")
    if r.status != "approved":
        raise HTTPException(409, "Only approved reviews can be published")
    r.status, r.published_at = "published", clock.now()
    c = db.get(PerformanceReviewCycle, r.cycle_id)
    db.add(PerformanceRatingHistory(review_id=r.id, user_id=r.user_id, period_month=c.period_month, event="published",
                                    rating=r.final_rating, score=r.final_score, actor_id=cu.id, at=clock.now()))
    u = db.get(User, r.user_id)
    notify(db, u.id, "review", f"Your {c.period_month} review is published", RATING_LABELS[r.final_rating],
           link=f"/my/performance/{r.id}", dedupe_key=f"published:{r.id}")
    queue_email(db, "rating_published", u, {"month": c.period_month, "rating": RATING_LABELS[r.final_rating]},
                dedupe_key=f"email:published:{r.id}")
    audit(db, cu.id, "performance.publish", "monthly_review", r.id, new={"final_rating": r.final_rating})
    db.flush()
    # Reviews approved before recommendations existed get theirs at publication (idempotent otherwise).
    recommend_from_review(db, r, c.period_month, development_areas(db, r), cu.id)
    db.commit()
    return {"status": r.status}


def acknowledge(db: Session, cu: CurrentUser, rid: int) -> dict:
    r = get_or_404(db, MonthlyPerformanceReview, rid, "Review")
    if r.user_id != cu.id or r.status != "published":
        raise HTTPException(403, "Only the employee can acknowledge a published review")
    r.acknowledged_at = clock.now()
    audit(db, cu.id, "performance.acknowledge", "monthly_review", r.id)
    db.commit()
    return {"acknowledged_at": r.acknowledged_at.isoformat()}


def comment(db: Session, cu: CurrentUser, rid: int, text: str) -> dict:
    r, _ = _load(db, cu, rid)
    c = PerformanceReviewComment(review_id=r.id, author_id=cu.id, body=text, at=clock.now())
    db.add(c)
    db.commit()
    return row(c)


def raise_dispute(db: Session, cu: CurrentUser, rid: int, reason: str) -> dict:
    r = get_or_404(db, MonthlyPerformanceReview, rid, "Review")
    if r.user_id != cu.id or r.status != "published":
        raise HTTPException(403, "Only the employee can dispute a published review")
    if db.scalar(select(PerformanceDispute.id).where(PerformanceDispute.review_id == r.id, PerformanceDispute.status == "open")):
        raise HTTPException(409, "A dispute is already open")
    d = PerformanceDispute(review_id=r.id, raised_by=cu.id, reason=reason)
    db.add(d)
    db.flush()
    if r.approved_by:
        notify(db, r.approved_by, "review", "Performance review disputed", link=f"/admin/performance/reviews/{r.id}",
               dedupe_key=f"dispute:{d.id}")
    audit(db, cu.id, "performance.dispute", "performance_dispute", d.id, new={"reason": reason})
    db.commit()
    return row(d)


def resolve_dispute(db: Session, cu: CurrentUser, did: int, body: ResolveIn) -> dict:
    """The original published rating is preserved; an upheld dispute records the revised rating separately
    in the dispute and in the rating history."""
    d = get_or_404(db, PerformanceDispute, did, "Dispute")
    r = db.get(MonthlyPerformanceReview, d.review_id)
    if not can_review(db, cu, r):
        raise HTTPException(403, "You cannot resolve this dispute")
    if d.status != "open":
        raise HTTPException(409, "Dispute already resolved")
    if body.status not in ("upheld", "rejected"):
        raise HTTPException(422, "Status must be upheld or rejected")
    if body.status == "upheld" and not body.revised_rating:
        raise HTTPException(422, "Provide the revised rating")
    d.status, d.resolution_note, d.resolved_by, d.resolved_at = body.status, body.resolution_note, cu.id, clock.now()
    d.revised_rating = body.revised_rating if body.status == "upheld" else None
    c = db.get(PerformanceReviewCycle, r.cycle_id)
    db.add(PerformanceRatingHistory(review_id=r.id, user_id=r.user_id, period_month=c.period_month,
                                    event="dispute_" + body.status, rating=d.revised_rating, actor_id=cu.id,
                                    note=body.resolution_note, at=clock.now()))
    notify(db, r.user_id, "review", f"Your dispute was {body.status}", body.resolution_note,
           link=f"/my/performance/{r.id}", dedupe_key=f"dispute-res:{d.id}")
    audit(db, cu.id, "performance.dispute_resolve", "performance_dispute", d.id, new=body.model_dump())
    db.commit()
    return row(d)


def my_performance(db: Session, cu: CurrentUser) -> list[dict]:
    out = []
    for r, c in db.execute(select(MonthlyPerformanceReview, PerformanceReviewCycle)
                           .join(PerformanceReviewCycle, PerformanceReviewCycle.id == MonthlyPerformanceReview.cycle_id)
                           .where(MonthlyPerformanceReview.user_id == cu.id)
                           .order_by(PerformanceReviewCycle.period_month.desc())):
        published = r.status == "published"
        upheld = db.scalar(select(PerformanceDispute).where(PerformanceDispute.review_id == r.id,
                                                            PerformanceDispute.status == "upheld"))
        out.append({"review_id": r.id, "period_month": c.period_month, "cycle": c.name, "status": r.status,
                    "final_rating": r.final_rating if published else None,
                    "final_rating_label": RATING_LABELS.get(r.final_rating) if published else None,
                    "final_score": r.final_score if published else None,
                    "revised_rating": upheld.revised_rating if upheld else None,
                    "self_review_deadline": c.self_review_deadline.isoformat() if c.self_review_deadline else None,
                    "acknowledged_at": r.acknowledged_at.isoformat() if r.acknowledged_at else None})
    return out


def refresh_open_reviews(db: Session) -> int:
    """Worker job: recompute the evidence of reviews that are still being written."""
    n = 0
    for r in db.scalars(select(MonthlyPerformanceReview).where(
            MonthlyPerformanceReview.status.in_(["pending_self", "pending_manager"])).limit(200)):
        refresh_review(db, r)
        n += 1
    db.commit()
    return n

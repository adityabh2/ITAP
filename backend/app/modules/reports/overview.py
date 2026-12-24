"""Action-oriented dashboards: what needs attention now, for the caller's scope.

`overview` serves the admin dashboard (organization-wide callers) and the manager dashboard (department heads and
managers, limited to their departments and reports). `my_insights` adds "how am I doing / what to improve" figures
to the employee dashboard. Read-only; every figure comes from stored records and every list item carries the link of
the page that resolves it. Sections the caller has no permission for are omitted (None), never shown as zero.
"""
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import scoped_user_ids
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, AssessmentVersion, Attempt, Department,
                       DevelopmentPlan, EmailNotificationJob, EmployeeProfile, EvaluationResult, JobRun,
                       LearningProgress, ModuleAssignment, MonthlyPerformanceReview, Question,
                       ReviewQueueItem, Skill, WorkModule)
from ...utils import iso
from ..skills.service import skill_gaps_for

MATRIX_CAP = 500          # employees evaluated for skill statistics per request
SESSION_HORIZON_DAYS = 14  # upcoming sessions listed
SHORTAGE_HORIZON_DAYS = 7  # unique-paper sessions checked for missing papers (same window as /system/attention)
RECENT_DAYS = 45           # "recent" results window for trends
PREVIOUS_DAYS = 90         # comparison window before the recent one
IMPROVING_MIN_CHANGE = 5.0
DECLINING_MAX_CHANGE = -10.0
BIG_GAP = 2                # skill gap (levels) that flags an employee
LIST_CAP = 15
AUTOMATION_VIEW = ("settings.manage", "email.manage", "audit.view")


def _chunks(ids: list, n: int = 900):
    for i in range(0, len(ids), n):
        yield ids[i:i + n]


def _people(db: Session, cu: CurrentUser) -> dict[int, dict]:
    from .service import _people as base_people
    return base_people(db, cu)


def _avg(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 1) if xs else None


# ---------------------------------------------------------------- sessions and allocation

def _sessions(db: Session, cu: CurrentUser, scope: set[int] | None, now) -> dict:
    from ..examinations.service import merged_settings
    from ..question_allocation.service import missing_papers
    from ..assessments.service import recruitment_ids

    insts = list(db.scalars(select(AssessmentInstance).where(
        AssessmentInstance.assessment_id.not_in(recruitment_ids()),  # hiring has its own dashboard
        AssessmentInstance.status == "scheduled", AssessmentInstance.closes_at > now,
        AssessmentInstance.opens_at <= now + timedelta(days=SESSION_HORIZON_DAYS)).order_by(AssessmentInstance.opens_at)))
    if not insts:
        return {"running": [], "upcoming": [], "shortages": []}
    ids = [i.id for i in insts]
    asg = defaultdict(list)
    for chunk in _chunks(ids):
        for iid, uid, st in db.execute(select(AssessmentAssignment.instance_id, AssessmentAssignment.user_id,
                                              AssessmentAssignment.status)
                                       .where(AssessmentAssignment.instance_id.in_(chunk))):
            if scope is None or uid in scope:
                asg[iid].append((uid, st))
    running_attempts = defaultdict(int)
    for chunk in _chunks(ids):
        for iid, uid in db.execute(select(Attempt.instance_id, Attempt.user_id).where(
                Attempt.instance_id.in_(chunk), Attempt.status == "in_progress")):
            if scope is None or uid in scope:
                running_attempts[iid] += 1
    names: dict[int, Assessment] = {}
    versions: dict[int, dict] = {}
    running, upcoming, shortages = [], [], []
    for inst in insts:
        people = asg.get(inst.id, [])
        if scope is not None and not people:
            continue  # a manager only sees sessions their people sit
        if inst.assessment_id not in names:
            names[inst.assessment_id] = db.get(Assessment, inst.assessment_id)
        if inst.version_id not in versions:
            v = db.get(AssessmentVersion, inst.version_id)
            versions[inst.version_id] = merged_settings(v.settings if v else {})
        a, s = names[inst.assessment_id], versions[inst.version_id]
        opens, closes = clock.aware(inst.opens_at), clock.aware(inst.closes_at)
        published = inst.published_at is not None or inst.publish_at is None or clock.aware(inst.publish_at) <= now
        row = {"instance_id": inst.id, "assessment_id": inst.assessment_id, "assessment": a.name if a else None,
               "kind": a.kind if a else None, "mode": a.mode if a else None, "opens_at": iso(inst.opens_at),
               "closes_at": iso(inst.closes_at), "publish_at": iso(inst.publish_at), "is_published": published,
               "paper_mode": s.get("paper_mode", "shared"), "assigned": len(people),
               "completed": sum(1 for _, st in people if st == "completed"),
               "in_progress": running_attempts.get(inst.id, 0), "missing_papers": 0,
               "link": f"/admin/instances/{inst.id}"}
        if s.get("paper_mode") == "unique" and opens <= now + timedelta(days=SHORTAGE_HORIZON_DAYS):
            missing = missing_papers(db, inst)
            if scope is not None:
                missing = [u for u in missing if u in scope]
            row["missing_papers"] = len(missing)
            if missing:
                shortages.append({**{k: row[k] for k in ("instance_id", "assessment_id", "assessment", "opens_at",
                                                          "closes_at", "link")},
                                  "missing_papers": len(missing), "open_now": opens <= now})
        (running if opens <= now < closes else upcoming).append(row)
    return {"running": running[:LIST_CAP], "upcoming": upcoming[:LIST_CAP], "shortages": shortages}


# ---------------------------------------------------------------- automation and e-mail (organization-wide only)

def _automation(db: Session, now) -> dict:
    latest: dict[str, JobRun] = {}
    for r in db.scalars(select(JobRun).where(JobRun.started_at >= now - timedelta(days=7))
                        .order_by(JobRun.started_at.desc(), JobRun.id.desc())):
        latest.setdefault(r.job, r)
    fails_24h = dict(db.execute(select(JobRun.job, func.count()).where(
        JobRun.status == "failed", JobRun.started_at >= now - timedelta(hours=24)).group_by(JobRun.job)).all())
    failing = [{"job": j, "last_failed_at": iso(r.started_at), "error": (r.error or "")[:300],
                "failures_24h": fails_24h.get(j, 0), "link": "/admin/automation"}
               for j, r in sorted(latest.items()) if r.status == "failed"]
    return {"failing_jobs": failing, "failures_24h": sum(fails_24h.values())}


def _email(db: Session, now) -> dict:
    def n(*where) -> int:
        return db.scalar(select(func.count()).select_from(EmailNotificationJob).where(*where)) or 0
    return {"failed": n(EmailNotificationJob.status == "failed"),
            "queued_over_15min": n(EmailNotificationJob.status == "queued",
                                   EmailNotificationJob.send_after <= now - timedelta(minutes=15)),
            "link": "/admin/system/email"}


# ---------------------------------------------------------------- reviews waiting

def _reviews(db: Session, cu: CurrentUser, now) -> dict:
    out: dict = {}

    def in_scope(col, perm):
        scope = scoped_user_ids(db, cu, perm)
        return None if scope is None else col.in_(scope or {-1})

    if cu.has("exams.review"):
        cond = in_scope(Attempt.user_id, "exams.review")
        q = (select(func.count()).select_from(ReviewQueueItem).join(Attempt, Attempt.id == ReviewQueueItem.attempt_id)
             .where(ReviewQueueItem.status != "resolved"))
        out["exam_reviews"] = {"count": db.scalar(q.where(cond) if cond is not None else q) or 0,
                               "link": "/admin/assess/review"}
    if cu.has("performance.review") or cu.has("performance.approve"):
        cond = in_scope(MonthlyPerformanceReview.user_id, "performance.review")
        base = [MonthlyPerformanceReview.user_id != cu.id]
        if cond is not None:
            base.append(cond)
        q = select(MonthlyPerformanceReview.status, func.count()).where(
            MonthlyPerformanceReview.status.in_(["pending_manager", "pending_approval"]), *base
        ).group_by(MonthlyPerformanceReview.status)
        counts = dict(db.execute(q).all())
        out["monthly_reviews"] = {"count": counts.get("pending_manager", 0), "link": "/admin/performance/monthly"}
        if cu.has("performance.approve"):
            out["ratings_to_approve"] = {"count": counts.get("pending_approval", 0), "link": "/admin/performance/monthly"}
    if cu.has("development.manage"):
        cond = in_scope(DevelopmentPlan.user_id, "development.manage")
        where = [DevelopmentPlan.status == "recommended", DevelopmentPlan.user_id != cu.id]
        if cond is not None:
            where.append(cond)
        out["plans_to_approve"] = {"count": db.scalar(select(func.count()).select_from(DevelopmentPlan).where(*where)) or 0,
                                   "link": "/admin/performance/development"}
    # The question bank and module approvals are organization-wide queues.
    if cu.has("questions.manage") and scoped_user_ids(db, cu, "questions.manage") is None:
        out["questions_to_approve"] = {"count": db.scalar(select(func.count()).select_from(Question)
                                                          .where(Question.status == "draft")) or 0,
                                       "link": "/admin/assess/questions"}
    if cu.has("modules.manage"):
        scope = scoped_user_ids(db, cu, "modules.manage")
        where = [WorkModule.status == "pending"]
        if scope is not None:
            where.append(WorkModule.user_id.in_(scope or {-1}))
        out["modules_to_approve"] = {"count": db.scalar(select(func.count()).select_from(WorkModule).where(*where)) or 0,
                                     "link": "/admin/growth/modules"}
    if cu.has("assessments.manage") or cu.has("exams.review"):
        cond = in_scope(Attempt.user_id, "exams.review" if cu.has("exams.review") else "assessments.manage")
        q = select(func.count()).select_from(Attempt).where(
            Attempt.status == "submitted", Attempt.submitted_at <= now - timedelta(minutes=10))
        out["evaluation_backlog"] = {"count": db.scalar(q.where(cond) if cond is not None else q) or 0,
                                     "link": "/admin/automation" if any(cu.has(p) for p in AUTOMATION_VIEW)
                                     else "/admin/assess/review"}
    return out


# ---------------------------------------------------------------- people

def _overdue_modules(db: Session, ids: list[int], today) -> dict[int, int]:
    """Active learning modules past their due date and not completed, per employee."""
    rows = list(db.execute(select(ModuleAssignment.module_id, ModuleAssignment.target_type, ModuleAssignment.target_id)
                           .join(WorkModule, WorkModule.id == ModuleAssignment.module_id)
                           .where(ModuleAssignment.due_date.is_not(None), ModuleAssignment.due_date < today,
                                  ModuleAssignment.removed_at.is_(None),
                                  WorkModule.status == "active")))
    if not rows or not ids:
        return {}
    prof = {}
    for chunk in _chunks(ids):
        for uid, dep, des in db.execute(select(EmployeeProfile.user_id, EmployeeProfile.department_id,
                                               EmployeeProfile.designation_id).where(EmployeeProfile.user_id.in_(chunk))):
            prof[uid] = (dep, des)
    due: dict[int, set[int]] = defaultdict(set)
    for mid, ttype, tid in rows:
        for uid, (dep, des) in prof.items():
            if (ttype == "user" and tid == uid) or (ttype == "department" and tid == dep) \
                    or (ttype == "designation" and tid == des):
                due[uid].add(mid)
    if not due:
        return {}
    done = set()
    for chunk in _chunks(list(due)):
        done |= set(db.execute(select(LearningProgress.user_id, LearningProgress.module_id).where(
            LearningProgress.user_id.in_(chunk), LearningProgress.status == "completed")).all())
    return {uid: n for uid, mids in due.items() if (n := sum(1 for m in mids if (uid, m) not in done))}


def _score_windows(db: Session, ids: list[int], now) -> dict[int, dict]:
    """Per employee: average evaluated percentage in the recent window and the window before it, and the latest
    result in the last 30 days."""
    lo = now - timedelta(days=RECENT_DAYS + PREVIOUS_DAYS)
    out: dict[int, dict] = defaultdict(lambda: {"recent": [], "previous": [], "latest": None})
    for chunk in _chunks(ids):
        for uid, at, pct, passed in db.execute(
                select(Attempt.user_id, Attempt.submitted_at, EvaluationResult.percentage, EvaluationResult.passed)
                .join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
                .where(Attempt.user_id.in_(chunk), Attempt.submitted_at >= lo).order_by(Attempt.submitted_at)):
            at = clock.aware(at)
            d = out[uid]
            (d["recent"] if at >= now - timedelta(days=RECENT_DAYS) else d["previous"]).append(pct)
            if at >= now - timedelta(days=30):
                d["latest"] = {"percentage": pct, "passed": passed, "at": at.isoformat()}
    return out


def _people_section(db: Session, people: dict[int, dict], now, gap_rows: dict[int, list[dict]]) -> tuple[list, list, list]:
    """(needs_attention, improving, departments_with_gaps)."""
    ids = list(people)
    missed = defaultdict(int)
    for chunk in _chunks(ids):
        for (uid,) in db.execute(select(AssessmentAssignment.user_id)
                                 .join(AssessmentInstance, AssessmentInstance.id == AssessmentAssignment.instance_id)
                                 .where(AssessmentAssignment.user_id.in_(chunk), AssessmentAssignment.status == "missed",
                                        AssessmentInstance.closes_at >= now - timedelta(days=30),
                                        AssessmentInstance.closes_at <= now)):
            missed[uid] += 1
    overdue = _overdue_modules(db, ids, now.date())
    scores = _score_windows(db, ids, now)
    big_gaps: dict[int, list[str]] = {}
    dept = defaultdict(lambda: {"employees": 0, "with_gaps": 0, "gaps": 0, "skills": defaultdict(int)})
    for uid in ids[:MATRIX_CAP]:
        p = people[uid]
        d = dept[p["department_id"]]
        d["employees"] += 1
        gaps = gap_rows.get(uid, [])
        if gaps:
            d["with_gaps"] += 1
            d["gaps"] += len(gaps)
            for r in gaps:
                d["skills"][r["skill"]] += 1
        big = [r["skill"] for r in gaps if r["gap"] >= BIG_GAP]
        if big:
            big_gaps[uid] = big
    attention, improving = [], []
    for uid in ids:
        p = people[uid]
        s = scores.get(uid)
        recent, previous = (_avg(s["recent"]), _avg(s["previous"])) if s else (None, None)
        change = round(recent - previous, 1) if recent is not None and previous is not None else None
        reasons = []
        if missed.get(uid):
            reasons.append({"code": "missed", "text": f"Missed {missed[uid]} assessment(s) in the last 30 days"})
        if s and s["latest"] and not s["latest"]["passed"]:
            reasons.append({"code": "failed", "text": f"Failed the latest assessment ({s['latest']['percentage']:.0f}%)"})
        if change is not None and change <= DECLINING_MAX_CHANGE:
            reasons.append({"code": "declining", "text": f"Scores down {abs(change):.0f} points ({previous:.0f}% → {recent:.0f}%)"})
        if overdue.get(uid):
            reasons.append({"code": "overdue_learning", "text": f"{overdue[uid]} learning module(s) overdue"})
        if uid in big_gaps:
            names = ", ".join(big_gaps[uid][:3]) + ("…" if len(big_gaps[uid]) > 3 else "")
            reasons.append({"code": "skill_gap", "text": f"Two or more levels below requirement: {names}"})
        base = {"user_id": uid, "name": p["name"], "department": p["department"], "designation": p["designation"],
                "link": f"/admin/employees/{uid}"}
        if reasons:
            attention.append({**base, "reasons": reasons})
        if change is not None and change >= IMPROVING_MIN_CHANGE:
            improving.append({**base, "previous_pct": previous, "recent_pct": recent, "change": change})
    attention.sort(key=lambda x: (-len(x["reasons"]), x["name"]))
    improving.sort(key=lambda x: (-x["change"], x["name"]))
    names = {d.id: d.name for d in db.scalars(select(Department))}
    depts = []
    for did, d in dept.items():
        if not d["with_gaps"]:
            continue
        top = sorted(d["skills"].items(), key=lambda x: (-x[1], x[0]))[:3]
        depts.append({"department_id": did, "department": names.get(did, "Unassigned"), "employees": d["employees"],
                      "employees_with_gaps": d["with_gaps"], "gaps": d["gaps"],
                      "top_skills": [{"skill": k, "employees": v} for k, v in top],
                      "link": f"/admin/departments/{did}" if did else "/admin/people/employees"})
    depts.sort(key=lambda x: (-x["employees_with_gaps"] / max(1, x["employees"]), x["department"]))
    return attention, improving[:8], depts


def _skill_gaps(people: dict[int, dict], gap_rows: dict[int, list[dict]]) -> list[dict]:
    """Skills with the most employees below the required level in scope (largest average shortfall breaks ties)."""
    per = defaultdict(lambda: {"employees": 0, "total_gap": 0, "skill_id": None})
    for uid in list(people)[:MATRIX_CAP]:
        for r in gap_rows.get(uid, []):
            x = per[r["skill"]]
            x["employees"] += 1
            x["total_gap"] += r["gap"]
            x["skill_id"] = r["skill_id"]
    out = [{"skill": k, "skill_id": v["skill_id"], "employees": v["employees"],
            "average_gap": round(v["total_gap"] / v["employees"], 1), "link": "/admin/growth/skills"}
           for k, v in per.items()]
    out.sort(key=lambda x: (-x["employees"], -x["average_gap"], x["skill"]))
    return out[:8]


# ---------------------------------------------------------------- overview

def _item(key, severity, title, detail, count, link) -> dict:
    return {"key": key, "severity": severity, "title": title, "detail": detail, "count": count, "link": link}


def overview(db: Session, cu: CurrentUser) -> dict:
    now = clock.now()
    scope = scoped_user_ids(db, cu, "reports.view")
    people = _people(db, cu)
    org = scope is None
    can_assess = cu.has("assessments.manage") or cu.has("assessments.results")
    sessions = _sessions(db, cu, None if org else set(people), now) if can_assess else None
    automation = _automation(db, now) if org and any(cu.has(p) for p in AUTOMATION_VIEW) else None
    email = _email(db, now) if org and cu.has("email.manage") else None
    reviews = _reviews(db, cu, now)
    # Everyone's skill gaps, read once in a fixed number of statements (not a skill matrix per person).
    gap_rows = skill_gaps_for(db, list(people)[:MATRIX_CAP])
    attention_people, improving, dept_gaps = _people_section(db, people, now, gap_rows)
    failing_validation = []
    if cu.has("assessments.manage"):
        for a in db.scalars(select(Assessment).where(Assessment.status.notin_(("archived", "deleted")), Assessment.is_template.is_(False))):
            if a.validation and a.validation.get("ok") is False:
                failing_validation.append({"assessment_id": a.id, "assessment": a.name,
                                           "message": a.validation.get("message"),
                                           "link": f"/admin/assessments/{a.id}"})

    items = []
    if sessions:
        for s in sessions["shortages"]:
            items.append(_item(f"shortage:{s['instance_id']}", "high" if s["open_now"] else "medium",
                               f"{s['assessment']}: {s['missing_papers']} paper(s) missing",
                               "Session is open now" if s["open_now"] else f"Opens {s['opens_at']}",
                               s["missing_papers"], s["link"]))
    for v in failing_validation:
        items.append(_item(f"validation:{v['assessment_id']}", "medium", f"{v['assessment']}: validation failing",
                           v["message"] or "The question pool cannot serve this assessment", 1, v["link"]))
    if automation:
        for j in automation["failing_jobs"]:
            items.append(_item(f"job:{j['job']}", "high", f"Automation job failing: {j['job'].replace('_', ' ')}",
                               j["error"] or "Last run failed", j["failures_24h"] or 1, j["link"]))
    if email and email["failed"]:
        items.append(_item("email:failed", "high", "E-mails failed to send", "Retry them after fixing delivery",
                           email["failed"], email["link"]))
    if email and email["queued_over_15min"]:
        items.append(_item("email:queued", "medium", "E-mails waiting over 15 minutes", "The mail worker may be stuck",
                           email["queued_over_15min"], email["link"]))
    labels = {"exam_reviews": ("Exam results to review", "high"), "evaluation_backlog": ("Submitted attempts not yet evaluated", "medium"),
              "monthly_reviews": ("Monthly reviews to write", "medium"), "ratings_to_approve": ("Ratings to approve", "medium"),
              "plans_to_approve": ("Development plans to approve", "low"), "questions_to_approve": ("Draft questions to review", "low"),
              "modules_to_approve": ("Learning modules to approve", "low")}
    for k, r in reviews.items():
        if r["count"]:
            title, sev = labels[k]
            items.append(_item(f"review:{k}", sev, title, None, r["count"], r["link"]))
    order = {"high": 0, "medium": 1, "low": 2}
    items.sort(key=lambda x: order[x["severity"]])
    return {
        "scope": "organization" if org else "team",
        "generated_at": now.isoformat(),
        "employees": len(people),
        "attention": items,
        "sessions": {"running": sessions["running"], "upcoming": sessions["upcoming"]} if sessions else None,
        "allocation_shortages": sessions["shortages"] if sessions else None,
        "failing_validation": failing_validation if cu.has("assessments.manage") else None,
        "automation": automation,
        "email": email,
        "reviews": reviews,
        "people_attention": attention_people[:LIST_CAP],
        "people_attention_total": len(attention_people),
        "improving": improving,
        "skill_gaps": _skill_gaps(people, gap_rows),
        "departments_with_gaps": dept_gaps,
    }


# ---------------------------------------------------------------- employee

def my_insights(db: Session, cu: CurrentUser) -> dict:
    """Visible results only: recent vs previous average, pass rate, and weak skills (by marks) to improve."""
    from ..evaluation.service import result_visible
    now = clock.now()
    lo = now - timedelta(days=RECENT_DAYS + PREVIOUS_DAYS)
    recent, previous, passed, n = [], [], 0, 0
    by_skill = defaultdict(lambda: [0.0, 0.0, 0])
    for att, res, inst in db.execute(
            select(Attempt, EvaluationResult, AssessmentInstance)
            .join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
            .join(AssessmentInstance, AssessmentInstance.id == Attempt.instance_id)
            .where(Attempt.user_id == cu.id, Attempt.submitted_at >= lo)):
        if not result_visible(att, inst):
            continue
        n += 1
        passed += 1 if res.passed else 0
        (recent if clock.aware(att.submitted_at) >= now - timedelta(days=RECENT_DAYS) else previous).append(res.percentage)
        for q in res.per_question or []:
            if q.get("skill_id"):
                g = by_skill[q["skill_id"]]
                g[0] += max(float(q.get("earned") or 0), 0.0)
                g[1] += float(q.get("marks") or 0)
                g[2] += 1
    names = dict(db.execute(select(Skill.id, Skill.name).where(Skill.id.in_(list(by_skill) or [-1]))).all())
    areas = [{"skill_id": sid, "skill": names.get(sid, f"Skill #{sid}"), "percentage": round(e / m * 100, 1),
              "questions": c} for sid, (e, m, c) in by_skill.items() if m and c >= 2]
    weak = sorted((a for a in areas if a["percentage"] < 60), key=lambda a: a["percentage"])[:5]
    strong = sorted((a for a in areas if a["percentage"] >= 80), key=lambda a: -a["percentage"])[:3]
    r, p = _avg(recent), _avg(previous)
    return {"results": {"evaluated": n, "pass_rate_pct": round(passed / n * 100, 1) if n else None,
                        "recent_avg": r, "previous_avg": p,
                        "change": round(r - p, 1) if r is not None and p is not None else None,
                        "recent_days": RECENT_DAYS, "previous_days": PREVIOUS_DAYS},
            "weak_skills": weak, "strong_skills": strong}

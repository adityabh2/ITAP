"""Reports added for spec §23: individual and monthly employee reports, department performance, weekly/monthly
assessment summaries, module-wise and answer-level analysis, question difficulty, employee improvement, the
zero-overlap allocation audit and the automation execution log.

Each builder returns (columns, rows). `people` is already limited to the caller's scope and the people filters.
"""
from collections import defaultdict
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import scoped_user_ids
from ...core.security import CurrentUser
from ...models import (RATING_LABELS, Assessment, AssessmentAssignment, AssessmentInstance, Attempt, AttemptQuestion,
                       DevelopmentActivity, DevelopmentMilestone, DevelopmentPlan, EvaluationResult, JobRun, MonthlyPerformanceReview, PerformanceReviewCycle, Question,
                       QuestionAllocation, Skill, SkillRatingHistory, User, WorkModule)

REPORTS = {
    "employee_assessment": "Individual employee assessment report",
    "employee_monthly_performance": "Employee monthly performance report",
    "department_performance": "Department performance report",
    "weekly_assessment": "Weekly assessment report",
    "monthly_assessment": "Monthly assessment report",
    "module_wise": "Module-wise performance report",
    "answer_correctness": "Correct / incorrect answer report",
    "question_difficulty": "Question difficulty analysis",
    "employee_improvement": "Employee improvement report",
    "allocation_zero_overlap": "Question allocation zero-overlap report",
    "automation_execution": "Automation execution report",
    "employee_development_progress": "Employee development progress",
}
_PEOPLE = ["department_id", "designation_id", "user_id"]
_DATES = ["start", "end"]
FILTERS = {
    "employee_assessment": _PEOPLE + _DATES + ["assessment_id", "skill_id"],
    "employee_monthly_performance": _PEOPLE + ["month"],
    "department_performance": ["department_id"] + _DATES,
    "weekly_assessment": _PEOPLE + _DATES + ["assessment_id"],
    "monthly_assessment": _PEOPLE + _DATES + ["assessment_id"],
    "module_wise": _PEOPLE + _DATES + ["module_id", "skill_id", "assessment_id"],
    "answer_correctness": _PEOPLE + _DATES + ["assessment_id", "skill_id", "module_id"],
    "question_difficulty": _PEOPLE + _DATES + ["assessment_id", "skill_id", "module_id"],
    "employee_improvement": _PEOPLE + _DATES,
    "allocation_zero_overlap": _PEOPLE + _DATES + ["assessment_id"],
    "automation_execution": _DATES,
    "employee_development_progress": _PEOPLE + ["skill_id", "module_id"],
}


def _iso(dt) -> str | None:
    return clock.aware(dt).isoformat() if dt else None


def _chunks(ids: list, n: int = 900):
    for i in range(0, len(ids), n):
        yield ids[i:i + n]


def _pct(a: float, b: float) -> float | None:
    return round(a / b * 100, 1) if b else None


def question_ids_for_module(db: Session, module_id: int) -> set[int]:
    return set(db.scalars(select(Question.id).where(Question.module_id == module_id)))


def _attempts(db: Session, ids: list[int], s: datetime, e: datetime, assessment_id: int | None):
    out = []
    for chunk in _chunks(ids):
        q = (select(Attempt, EvaluationResult, AssessmentInstance.assessment_id)
             .join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
             .join(AssessmentInstance, AssessmentInstance.id == Attempt.instance_id)
             .where(Attempt.user_id.in_(chunk), Attempt.submitted_at >= s, Attempt.submitted_at <= e))
        if assessment_id:
            q = q.where(AssessmentInstance.assessment_id == assessment_id)
        out += list(db.execute(q))
    return sorted(out, key=lambda x: x[0].submitted_at)


def served_questions(db: Session, ids: list[int], s: datetime, e: datetime, assessment_id: int | None = None,
                     skill_id: int | None = None, module_id: int | None = None) -> list[dict]:
    """One row per question served in an evaluated attempt, with the attempt-time snapshot of its difficulty,
    skill and module (falling back to the bank question's module when the snapshot has none)."""
    atts = _attempts(db, ids, s, e, assessment_id)
    items = [(att, q) for att, r, _ in atts for q in (r.per_question or [])]
    aq_ids = [q.get("attempt_question_id") for _, q in items if q.get("attempt_question_id")]
    snap = {}
    has_mod = hasattr(AttemptQuestion, "module_id")
    for chunk in _chunks(aq_ids):
        cols = [AttemptQuestion.id, AttemptQuestion.difficulty, AttemptQuestion.skill_id]
        if has_mod:
            cols.append(AttemptQuestion.module_id)
        for x in db.execute(select(*cols).where(AttemptQuestion.id.in_(chunk))):
            snap[x[0]] = {"difficulty": x[1], "skill_id": x[2], "module_id": x[3] if has_mod else None}
    qids = list({q["question_id"] for _, q in items})
    bank = {}
    for chunk in _chunks(qids):
        bank.update({qid: (mid, title, diff) for qid, mid, title, diff in db.execute(
            select(Question.id, Question.module_id, Question.title, Question.difficulty).where(Question.id.in_(chunk)))})
    rows = []
    for att, q in items:
        sn = snap.get(q.get("attempt_question_id"), {})
        b = bank.get(q["question_id"], (None, None, None))
        row = {"user_id": att.user_id, "attempt_id": att.id, "question_id": q["question_id"], "title": b[1],
               "outcome": q.get("outcome"), "earned": float(q.get("earned") or 0), "marks": float(q.get("marks") or 0),
               "skill_id": sn.get("skill_id", q.get("skill_id")), "module_id": sn.get("module_id") or b[0],
               "difficulty": sn.get("difficulty") or b[2] or "medium"}
        if skill_id and row["skill_id"] != skill_id:
            continue
        if module_id and row["module_id"] != module_id:
            continue
        rows.append(row)
    return rows


def _names(db: Session, model, ids) -> dict:
    ids = [i for i in set(ids) if i]
    return {x.id: x.name for x in db.scalars(select(model).where(model.id.in_(ids)))} if ids else {}


# ---------------------------------------------------------------- builders

def employee_assessment(db, people, s, e, assessment_id=None, skill_id=None, **_):
    skills = {x.id: x.name for x in db.scalars(select(Skill))}
    out = []
    for att, r, aid in _attempts(db, list(people), s, e, assessment_id):
        per_skill = {int(k): v for k, v in (r.per_skill or {}).items()}
        if skill_id and skill_id not in per_skill:
            continue
        a = db.get(Assessment, aid)
        ranked = sorted(((skills.get(k, f"#{k}"), v.get("percentage")) for k, v in per_skill.items()
                         if v.get("percentage") is not None), key=lambda x: x[1])
        out.append([people[att.user_id]["name"], people[att.user_id]["department"], a.name, a.kind,
                    att.attempt_number, _iso(att.submitted_at), r.score, r.max_score, r.percentage,
                    "Pass" if r.passed else "Fail", r.correct_count, r.wrong_count, r.unanswered_count,
                    ranked[0][0] if ranked else None, "; ".join(f"{n} {p:g}%" for n, p in ranked)])
    return (["Employee", "Department", "Assessment", "Type", "Attempt", "Submitted", "Score", "Max", "%", "Outcome",
             "Correct", "Incorrect", "Unanswered", "Weakest skill", "Skill breakdown"], out)


def employee_monthly_performance(db, people, s, e, month=None, **_):
    from ..performance.service import comparison
    from ...models import COMPONENTS
    out = []
    ids = list(people)
    for chunk in _chunks(ids):
        q = (select(MonthlyPerformanceReview, PerformanceReviewCycle.period_month)
             .join(PerformanceReviewCycle, PerformanceReviewCycle.id == MonthlyPerformanceReview.cycle_id)
             .where(MonthlyPerformanceReview.user_id.in_(chunk)))
        if month:
            q = q.where(PerformanceReviewCycle.period_month == month)
        for r, m in db.execute(q.order_by(PerformanceReviewCycle.period_month)):
            c = comparison(db, r)
            comps = {x["component"]: x["current"] for x in c["components"]}
            out.append([m, people[r.user_id]["name"], people[r.user_id]["department"], r.status,
                        *[comps.get(k) if comps.get(k) is not None else "N/A" for k in COMPONENTS],
                        c["overall"]["current"], c["previous_period"], c["overall"]["previous"], c["overall"]["change"],
                        c["overall"]["improvement_pct"], RATING_LABELS.get(r.final_rating)])
    return (["Month", "Employee", "Department", "Status", "Skills", "Work", "Goals", "Assessments", "Learning",
             "Overall score", "Previous month", "Previous score", "Change", "Improvement %", "Final rating"],
            sorted(out, key=lambda x: (x[0], x[1] or "")))


def department_performance(db, people, s, e, cu=None, department_id=None, **_):
    from .analytics import department_comparison
    d = department_comparison(db, cu, s, e, department_id)
    out = []
    for x in d["departments"]:
        out.append([x["department"], x["employees"], x["participation_pct"], x["average_assessment_pct"],
                    x["adjusted_pct"], x["average_monthly_rating"], x["score_change"], x["pending_assessments"],
                    x["strongest_skills"][0]["skill"] if x["strongest_skills"] else None,
                    x["weakest_skills"][0]["skill"] if x["weakest_skills"] else None,
                    "; ".join(f"{t['skill']} ({t['employees_below_required']})" for t in x["training_requirements"])])
    return (["Department", "Employees", "Participation %", "Average assessment %", "Difficulty-adjusted %",
             "Average monthly rating", "Score change (last two months)", "Pending assessments", "Strongest skill",
             "Weakest skill", "Training requirements (employees below required)"], out)


def kind_assessment(db, people, s, e, kind: str, assessment_id=None, **_):
    ids = set(people)
    q = (select(AssessmentInstance, Assessment).join(Assessment, Assessment.id == AssessmentInstance.assessment_id)
         .where(Assessment.kind == kind, AssessmentInstance.opens_at <= e, AssessmentInstance.closes_at >= s)
         .order_by(AssessmentInstance.opens_at))
    if assessment_id:
        q = q.where(Assessment.id == assessment_id)
    out = []
    for inst, a in db.execute(q):
        st = [(u, x) for u, x in db.execute(select(AssessmentAssignment.user_id, AssessmentAssignment.status)
                                            .where(AssessmentAssignment.instance_id == inst.id)) if u in ids]
        if not st:
            continue
        res = [r for att, r in db.execute(select(Attempt, EvaluationResult).join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
                                          .where(Attempt.instance_id == inst.id)) if att.user_id in ids]
        done = sum(1 for _, x in st if x == "completed")
        missed = sum(1 for _, x in st if x == "missed")
        out.append([a.name, inst.id, _iso(inst.opens_at), _iso(inst.closes_at), len(st), done, missed,
                    _pct(done, done + missed), round(sum(r.percentage for r in res) / len(res), 1) if res else None,
                    _pct(sum(1 for r in res if r.passed), len(res))])
    return (["Assessment", "Instance", "Opens", "Closes", "Assigned", "Completed", "Missed", "Participation %",
             "Average %", "Pass rate %"], out)


def module_wise(db, people, s, e, assessment_id=None, skill_id=None, module_id=None, **_):
    rows = served_questions(db, list(people), s, e, assessment_id, skill_id, module_id)
    agg = defaultdict(lambda: {"served": 0, "correct": 0, "wrong": 0, "unanswered": 0, "earned": 0.0, "marks": 0.0, "users": set()})
    for r in rows:
        a = agg[r["module_id"]]
        a["served"] += 1
        a["correct" if r["outcome"] == "correct" else "unanswered" if r["outcome"] == "unanswered" else "wrong"] += 1
        a["earned"] += max(r["earned"], 0)
        a["marks"] += r["marks"]
        a["users"].add(r["user_id"])
    mods = {m.id: m for m in db.scalars(select(WorkModule).where(WorkModule.id.in_([k for k in agg if k])))} if agg else {}
    users = _names_users(db, [m.user_id for m in mods.values()])
    skills = _names(db, Skill, [m.skill_id for m in mods.values()])
    out = []
    for mid, a in sorted(agg.items(), key=lambda x: (x[0] is None, mods[x[0]].name if x[0] in mods else "")):
        m = mods.get(mid)
        out.append([m.name if m else "No module", users.get(m.user_id) if m else None, skills.get(m.skill_id) if m else None,
                    a["served"], a["correct"], a["wrong"], a["unanswered"], _pct(a["correct"], a["served"]),
                    _pct(a["earned"], a["marks"]), len(a["users"])])
    return (["Module", "Owner", "Skill", "Questions served", "Correct", "Incorrect", "Unanswered", "Correct %",
             "Marks %", "Employees"], out)


def _names_users(db, ids) -> dict:
    ids = [i for i in set(ids) if i]
    return {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def _per_question(rows: list[dict]) -> dict:
    agg = {}
    for r in rows:
        a = agg.setdefault(r["question_id"], {"title": r["title"], "difficulty": r["difficulty"], "skill_id": r["skill_id"],
                                              "module_id": r["module_id"], "served": 0, "correct": 0, "wrong": 0,
                                              "partial": 0, "unanswered": 0})
        a["served"] += 1
        a[r["outcome"] if r["outcome"] in ("correct", "wrong", "partial", "unanswered") else "wrong"] += 1
    return agg


def answer_correctness(db, people, s, e, assessment_id=None, skill_id=None, module_id=None, **_):
    agg = _per_question(served_questions(db, list(people), s, e, assessment_id, skill_id, module_id))
    skills = _names(db, Skill, [a["skill_id"] for a in agg.values()])
    mods = _names(db, WorkModule, [a["module_id"] for a in agg.values()])
    out = [[qid, a["title"], mods.get(a["module_id"]), skills.get(a["skill_id"]), a["difficulty"], a["served"],
            a["correct"], a["wrong"], a["partial"], a["unanswered"], _pct(a["correct"], a["served"])]
           for qid, a in sorted(agg.items(), key=lambda x: (_pct(x[1]["correct"], x[1]["served"]) or 0, x[0]))]
    return (["Question ID", "Question", "Module", "Skill", "Difficulty", "Served", "Correct", "Incorrect",
             "Partially correct", "Unanswered", "Correct %"], out)


def observed_difficulty(success: float | None, served: int) -> str:
    if success is None or served < 3:
        return "Not enough data"
    return "easy" if success >= 75 else "hard" if success < 40 else "medium"


def question_difficulty(db, people, s, e, assessment_id=None, skill_id=None, module_id=None, **_):
    agg = _per_question(served_questions(db, list(people), s, e, assessment_id, skill_id, module_id))
    out = []
    for qid, a in sorted(agg.items()):
        succ = _pct(a["correct"], a["served"])
        obs = observed_difficulty(succ, a["served"])
        out.append([qid, a["title"], a["difficulty"], a["served"], succ, _pct(a["unanswered"], a["served"]), obs,
                    "" if obs == "Not enough data" else ("Yes" if obs == a["difficulty"] else "No")])
    return (["Question ID", "Question", "Labelled difficulty", "Served", "Success %", "Skip %",
             "Observed difficulty (>=75% easy, <40% hard)", "Matches label"], out)


def employee_improvement(db, people, s, e, **_):
    from ..performance.service import comparison
    mid = s + (e - s) / 2
    out = []
    for uid, p in people.items():
        latest = db.execute(select(MonthlyPerformanceReview, PerformanceReviewCycle.period_month)
                            .join(PerformanceReviewCycle, PerformanceReviewCycle.id == MonthlyPerformanceReview.cycle_id)
                            .where(MonthlyPerformanceReview.user_id == uid,
                                   MonthlyPerformanceReview.status.in_(["approved", "published"]))
                            .order_by(PerformanceReviewCycle.period_month.desc()).limit(1)).first()
        c = comparison(db, latest[0]) if latest else None
        res = list(db.execute(select(Attempt.submitted_at, EvaluationResult.percentage)
                              .join(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
                              .where(Attempt.user_id == uid, Attempt.submitted_at >= s, Attempt.submitted_at <= e)))
        early = [x for t, x in res if clock.aware(t) < mid]
        late = [x for t, x in res if clock.aware(t) >= mid]
        ea = round(sum(early) / len(early), 1) if early else None
        la = round(sum(late) / len(late), 1) if late else None
        ups = sum(1 for h in db.scalars(select(SkillRatingHistory).where(
            SkillRatingHistory.user_id == uid, SkillRatingHistory.rating_type == "official",
            SkillRatingHistory.at >= s, SkillRatingHistory.at <= e)) if (h.old_level or 0) < h.new_level)
        if not latest and not res and not ups:
            continue
        out.append([p["name"], p["department"], c["previous_period"] if c else None, c["overall"]["previous"] if c else None,
                    latest[1] if latest else None, c["overall"]["current"] if c else None,
                    c["overall"]["change"] if c else None, c["overall"]["improvement_pct"] if c else None,
                    ea, la, round(la - ea, 1) if ea is not None and la is not None else None, ups])
    return (["Employee", "Department", "Previous month", "Previous score", "Latest month", "Latest score",
             "Score change", "Improvement %", "Assessment avg (first half of period)",
             "Assessment avg (second half of period)", "Assessment change", "Skill levels improved"], out)


def allocation_zero_overlap(db, people, s, e, assessment_id=None, **_):
    """Reads question_allocations directly: within an instance a question may appear in at most one paper."""
    ids = set(people)
    q = (select(AssessmentInstance, Assessment).join(Assessment, Assessment.id == AssessmentInstance.assessment_id)
         .where(AssessmentInstance.id.in_(select(QuestionAllocation.instance_id).distinct()),
                AssessmentInstance.opens_at <= e, AssessmentInstance.closes_at >= s).order_by(AssessmentInstance.opens_at))
    if assessment_id:
        q = q.where(Assessment.id == assessment_id)
    out = []
    for inst, a in db.execute(q):
        allocs = list(db.execute(select(QuestionAllocation.user_id, QuestionAllocation.attempt_no,
                                        QuestionAllocation.question_id, QuestionAllocation.status)
                                 .where(QuestionAllocation.instance_id == inst.id)))
        if not any(u in ids for u, *_ in allocs):
            continue
        papers = {(u, n) for u, n, _, st in allocs if st == "reserved"}
        per_q = defaultdict(set)
        for u, n, qid, st in allocs:
            per_q[qid].add((u, n))
        reused = sum(1 for v in per_q.values() if len(v) > 1)
        out.append([a.name, inst.id, _iso(inst.opens_at), len(papers), sum(1 for *_, st in allocs if st == "reserved"),
                    len(per_q), reused, sum(1 for *_, st in allocs if st == "replaced"),
                    "Zero overlap verified" if reused == 0 else "OVERLAP DETECTED"])
    return (["Assessment", "Instance", "Opens", "Papers", "Questions in papers", "Distinct questions",
             "Questions shared between papers", "Replaced questions", "Result"], out)


def automation_execution(db, people, s, e, cu=None, **_):
    if cu is not None and scoped_user_ids(db, cu, "reports.view") is not None:
        raise HTTPException(403, "The automation report is organization-wide")
    users = {u.id: u.full_name for u in db.scalars(select(User))}
    out = []
    for j in db.scalars(select(JobRun).where(JobRun.started_at >= s, JobRun.started_at <= e).order_by(JobRun.started_at.desc())):
        dur = round((clock.aware(j.finished_at) - clock.aware(j.started_at)).total_seconds(), 2) if j.finished_at else None
        out.append([j.job, getattr(j, "trigger", None) or "schedule", users.get(getattr(j, "requested_by", None)),
                    _iso(j.started_at), _iso(j.finished_at), dur, j.status, j.processed, j.error])
    return (["Job", "Trigger", "Requested by", "Started", "Finished", "Duration (s)", "Status", "Processed", "Error"], out)


def employee_development_progress(db, people, s, e, skill_id=None, module_id=None, **_):
    """One row per development activity of in-scope employees (plans of every status; recommended = awaiting
    manager approval)."""
    ids = list(people)
    skills = {x.id: x.name for x in db.scalars(select(Skill))}
    mods = {x.id: x.name for x in db.scalars(select(WorkModule))}
    today = clock.now().date()
    out = []
    for chunk in _chunks(ids):
        q = (select(DevelopmentActivity, DevelopmentPlan).join(DevelopmentPlan, DevelopmentPlan.id == DevelopmentActivity.plan_id)
             .where(DevelopmentPlan.user_id.in_(chunk)))
        if skill_id:
            q = q.where(DevelopmentActivity.skill_id == skill_id)
        if module_id:
            q = q.where(DevelopmentActivity.module_id == module_id)
        for a, p in db.execute(q):
            ms = list(db.scalars(select(DevelopmentMilestone.done).where(DevelopmentMilestone.activity_id == a.id)))
            overdue = bool(a.due_date and a.due_date < today and a.status not in ("completed", "cancelled"))
            out.append([people[p.user_id]["name"], people[p.user_id]["department"], p.title, p.status, p.source,
                        p.target_date, a.title, a.activity_type, skills.get(a.skill_id), mods.get(a.module_id),
                        a.current_level, a.target_level, a.status, a.progress,
                        f"{sum(1 for m in ms if m)}/{len(ms)}" if ms else "",
                        a.due_date, "Yes" if overdue else "No", a.reassessment_date, _iso(a.completed_at)])
    out.sort(key=lambda r: (r[0] or "", r[2] or "", str(r[15] or "")))
    return (["Employee", "Department", "Plan", "Plan status", "Plan source", "Plan target date", "Activity", "Type",
             "Skill", "Module", "Current level", "Target level", "Status", "% complete", "Milestones done",
             "Due date", "Overdue", "Reassessment date", "Completed at"], out)


BUILDERS = {
    "employee_assessment": employee_assessment,
    "employee_monthly_performance": employee_monthly_performance,
    "department_performance": department_performance,
    "weekly_assessment": lambda db, people, s, e, **kw: kind_assessment(db, people, s, e, "weekly", **kw),
    "monthly_assessment": lambda db, people, s, e, **kw: kind_assessment(db, people, s, e, "monthly", **kw),
    "module_wise": module_wise,
    "answer_correctness": answer_correctness,
    "question_difficulty": question_difficulty,
    "employee_improvement": employee_improvement,
    "allocation_zero_overlap": allocation_zero_overlap,
    "automation_execution": automation_execution,
    "employee_development_progress": employee_development_progress,
}


def build(db: Session, cu: CurrentUser, kind: str, people: dict, s: datetime, e: datetime, **filters):
    return BUILDERS[kind](db, people, s, e, cu=cu, **filters)

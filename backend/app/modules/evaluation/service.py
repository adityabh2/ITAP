"""Scoring and results: evaluation of submitted attempts, result visibility, the employee's results and
question disputes, and the examination review queue (flags, decisions, score adjustments).

Transactions: evaluation commits per attempt (it holds a row lock); endpoint functions commit their own changes.
`queue_review` and `notify_result` only add to the caller's transaction.
"""
from dataclasses import dataclass
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import ASSIGNMENT_SCOPED_ROLES, assigned_attempt_ids, scoped_user_ids
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentInstance, Attempt, AttemptAnswer, AttemptAnswerHistory, AttemptEvent,
                       AttemptQuestion, AttemptQuestionOption, EmployeeProfile, EvaluationResult, ProctoringEvent, ProctoringRecording,
                       ProctoringSession, ProctoringSnapshot, QuestionFlag, ReviewDecision, ReviewQueueItem, Skill,
                       SkillEvidence, User, WorkModule)
from ...services.audit import audit
from ...utils import get_or_404, iso, row, rows
from ...utils.pagination import PageParams, count, envelope, fetch
from ..examinations.service import ensure_closed_if_expired, lock_attempt, merged_settings, own_attempt
from ..notifications.service import notify, queue_email

REVIEW_QUEUE_CAP = 500  # unpaged /review-queue never returns more than this
MY_RESULTS_CAP = 500  # unpaged /my/results never returns more than this
ADMIN_RESULTS_CAP = 1000  # unpaged /results never returns more than this


# --------------------------------------------------------------------------- scoring (pure)

@dataclass
class QuestionScore:
    earned: float
    outcome: str  # correct | partial | wrong | unanswered


def score_question(qtype: str, marks: float, negative: float, correct: set[int], selected: set[int],
                   negative_enabled: bool, ms_mode: str = "exact", wrong_penalty: float = 1.0) -> QuestionScore:
    neg = negative if negative_enabled else 0.0
    if not selected:
        return QuestionScore(0.0, "unanswered")
    if selected == correct:
        return QuestionScore(float(marks), "correct")
    if qtype != "multiple" or ms_mode == "exact" or not correct:
        return QuestionScore(-float(neg), "wrong")
    per = marks / len(correct)
    hits = len(selected & correct)
    misses = len(selected - correct)
    raw = per * hits - per * wrong_penalty * misses
    raw = max(-float(neg), min(float(marks), raw))
    return QuestionScore(round(raw, 4), "partial" if raw > 0 else "wrong")


# --------------------------------------------------------------------------- evaluation

def evaluate_attempt(db: Session, attempt_id: int) -> EvaluationResult:
    attempt = lock_attempt(db, attempt_id)
    existing = db.scalar(select(EvaluationResult).where(EvaluationResult.attempt_id == attempt_id))
    if existing:
        db.commit()
        return existing
    if attempt.status not in ("submitted", "evaluated"):
        raise HTTPException(409, "Attempt is not submitted")
    settings = merged_settings(attempt.settings)
    ms = settings["multi_select"]
    aqs = list(db.scalars(select(AttemptQuestion).where(AttemptQuestion.attempt_id == attempt_id)
                          .order_by(AttemptQuestion.position)))
    answers = {a.attempt_question_id: a for a in db.scalars(
        select(AttemptAnswer).where(AttemptAnswer.attempt_id == attempt_id))}
    total = max_score = 0.0
    counts = {"correct": 0, "wrong": 0, "unanswered": 0, "partial": 0}
    per_q, per_skill = [], {}
    for aq in aqs:
        opts = list(db.scalars(select(AttemptQuestionOption).where(
            AttemptQuestionOption.attempt_question_id == aq.id)))
        correct = {o.id for o in opts if o.is_correct}
        ans = answers.get(aq.id)
        selected = set(ans.selected_option_ids) if ans else set()
        s = score_question(aq.qtype, aq.marks, aq.negative_marks, correct, selected,
                           bool(settings["negative_marking"]), ms["mode"], float(ms.get("wrong_penalty", 1.0)))
        total += s.earned
        max_score += aq.marks
        counts[s.outcome] += 1
        per_q.append({"attempt_question_id": aq.id, "question_id": aq.question_id, "position": aq.position,
                      "earned": s.earned, "marks": aq.marks, "outcome": s.outcome, "skill_id": aq.skill_id,
                      "module_id": aq.module_id, "category_id": aq.category_id, "selected": sorted(selected)})
        if aq.skill_id:
            ps = per_skill.setdefault(str(aq.skill_id), {"earned": 0.0, "max": 0.0})
            ps["earned"] += s.earned
            ps["max"] += aq.marks
    for v in per_skill.values():
        v["percentage"] = round(max(v["earned"], 0) / v["max"] * 100, 2) if v["max"] else None
    total = round(total, 4)
    pct = round(max(total, 0) / max_score * 100, 2) if max_score else 0.0
    result = EvaluationResult(
        attempt_id=attempt_id, score=total, original_score=total, max_score=max_score, percentage=pct,
        passed=pct >= float(settings["pass_percentage"]), correct_count=counts["correct"],
        wrong_count=counts["wrong"] + counts["partial"], unanswered_count=counts["unanswered"],
        per_question=per_q, per_skill=per_skill, evaluated_at=clock.now())
    db.add(result)
    attempt.status = "evaluated"
    now = clock.now()
    for skill_id, v in per_skill.items():
        db.add(SkillEvidence(user_id=attempt.user_id, skill_id=int(skill_id), source_type="assessment",
                             source_id=attempt.id, score=v["percentage"],
                             note=f"{v['earned']:g}/{v['max']:g} marks in assessment attempt #{attempt.id}", at=now))
    audit(db, None, "exam.evaluate", "attempt", attempt_id,
          new={"score": total, "max_score": max_score, "percentage": pct, "passed": result.passed})
    db.flush()
    from ..learning_modules.outcomes import record_result
    record_result(db, attempt, result)  # a module assessment moves the modules' progress and history
    instance = db.get(AssessmentInstance, attempt.instance_id)
    if result_visible(attempt, instance):
        notify_result(db, attempt, result)
    db.commit()
    return result


def notify_result(db: Session, attempt: Attempt, result: EvaluationResult) -> None:
    instance = db.get(AssessmentInstance, attempt.instance_id)
    a = db.get(Assessment, instance.assessment_id)
    user = db.get(User, attempt.user_id)
    notify(db, user.id, "assessment", f"Result available: {a.name}", f"{result.percentage}%",
           link=f"/my/results/{attempt.id}", dedupe_key=f"result:{attempt.id}")
    queue_email(db, "result_published", user, {"assessment": a.name, "percentage": result.percentage,
                                               "outcome": "Pass" if result.passed else "Not passed"},
                dedupe_key=f"email:result:{attempt.id}")


def result_visible(attempt: Attempt, instance: AssessmentInstance) -> bool:
    if attempt.status != "evaluated":
        return False
    merged = merged_settings(attempt.settings)
    # Integrity policy "manual review required": a flagged attempt's result stays hidden from the employee until a
    # reviewer has classified its incidents (status leaves needs_review). It never changes the score itself.
    if (merged.get("security") or {}).get("manual_review_required") and \
            getattr(attempt, "integrity_status", None) == "needs_review":
        return False
    policy = merged["result_policy"]
    if policy == "immediate":
        return True
    if policy == "after_close":
        return clock.now() >= clock.aware(instance.closes_at)
    return instance.results_released_at is not None


def evaluate_pending(db: Session) -> int:
    """Worker job: evaluate every submitted-but-unevaluated attempt."""
    ids = list(db.scalars(select(Attempt.id).where(Attempt.status == "submitted")))
    for aid in ids:
        try:
            evaluate_attempt(db, aid)
        except Exception:  # noqa: BLE001
            db.rollback()
    return len(ids)


def queue_review(db: Session, item_type: str, attempt_id: int, summary: str, priority: str = "normal") -> None:
    open_item = db.scalar(select(ReviewQueueItem).where(
        ReviewQueueItem.attempt_id == attempt_id, ReviewQueueItem.item_type == item_type,
        ReviewQueueItem.status == "open"))
    if open_item:
        open_item.summary = (open_item.summary + "\n" + summary)[-4000:]
        return
    default = None
    if attempt_id:
        att = db.get(Attempt, attempt_id)
        default = (att.settings or {}).get("default_reviewer_id") if att else None
        if default == (att.user_id if att else None):
            default = None
    db.add(ReviewQueueItem(item_type=item_type, attempt_id=attempt_id, summary=summary, priority=priority,
                           assigned_to=default))
    if attempt_id:
        db.flush()
        db.query(EvaluationResult).filter(EvaluationResult.attempt_id == attempt_id).update(
            {"review_status": "under_review"})


# --------------------------------------------------------------------------- breakdowns

def _area_rows(groups: dict, names: dict, key_name: str) -> list[dict]:
    out = []
    for key, v in groups.items():
        out.append({key_name: key, "name": names.get(key) or (f"#{key}" if key else "Unassigned"),
                    "earned": round(v["earned"], 4), "max": round(v["max"], 4), "questions": v["questions"],
                    "percentage": round(max(v["earned"], 0) / v["max"] * 100, 2) if v["max"] else None})
    out.sort(key=lambda x: (x[key_name] is None, x["name"]))
    return out


def breakdowns(db: Session, res: EvaluationResult) -> dict:
    """Skill-wise and module-wise results. Percentages are marks obtained / maximum marks of the questions in that
    skill or module (never question counts), negative totals floored at 0 exactly like the overall percentage."""
    items = res.per_question or []
    missing = [x["attempt_question_id"] for x in items if "module_id" not in x]
    snap = {}
    if missing:  # results evaluated before module ids were stored on per_question
        snap = dict(db.execute(select(AttemptQuestion.id, AttemptQuestion.module_id)
                               .where(AttemptQuestion.id.in_(missing))).all())
    by_skill: dict = {}
    by_module: dict = {}
    for x in items:
        mod = x.get("module_id") if "module_id" in x else snap.get(x["attempt_question_id"])
        for groups, key in ((by_skill, x.get("skill_id")), (by_module, mod)):
            g = groups.setdefault(key, {"earned": 0.0, "max": 0.0, "questions": 0})
            g["earned"] += float(x.get("earned") or 0)
            g["max"] += float(x.get("marks") or 0)
            g["questions"] += 1
    skill_ids = [k for k in by_skill if k]
    module_ids = [k for k in by_module if k]
    skills = dict(db.execute(select(Skill.id, Skill.name).where(Skill.id.in_(skill_ids))).all()) if skill_ids else {}
    modules = dict(db.execute(select(WorkModule.id, WorkModule.name).where(WorkModule.id.in_(module_ids))).all()) \
        if module_ids else {}
    return {"skill_breakdown": _area_rows(by_skill, skills, "skill_id"),
            "module_breakdown": _area_rows(by_module, modules, "module_id")}


# --------------------------------------------------------------------------- results (employee)

def credited(score: float | None) -> float | None:
    """Negative marking can take the raw total below zero; the credited score (what the percentage and pass/fail
    use) never goes below 0. Scoring itself is unchanged: the raw score and per-question marks are kept."""
    return None if score is None else round(max(0.0, float(score)), 4)


def scoring_rules(s: dict) -> dict:
    """Plain-language scoring rules shown on the exam instructions and the result page."""
    ms = s.get("multi_select") or {}
    neg = bool(s.get("negative_marking"))
    lines = [("Negative marking is on: a wrong answer deducts the question's negative marks; unanswered questions "
              "score 0." if neg else "Negative marking is off: wrong and unanswered answers score 0."),
             ("Multiple-select questions score only when every correct option and no wrong option is chosen."
              if ms.get("mode", "exact") == "exact" else
              "Multiple-select questions earn partial credit for each correct option chosen, reduced for wrong ones."),
             "Your total can be below zero (raw score); the credited score, percentage and pass/fail never go "
             "below zero."]
    return {"negative_marking": neg, "multi_select_mode": ms.get("mode", "exact"),
            "pass_percentage": s.get("pass_percentage"), "lines": lines}


def _display_status(att: Attempt, visible: bool) -> str:
    return ("Submitted – Evaluation Pending" if att.status == "submitted"
            else ("Result available" if visible else "Awaiting result release"))


def _my_result_row(db: Session, att: Attempt, inst: AssessmentInstance, a: Assessment,
                   res: EvaluationResult | None) -> dict:
    visible = res is not None and result_visible(att, inst)
    return {"attempt_id": att.id, "assessment": a.name, "kind": a.kind, "mode": att.mode,
            "attempt_number": att.attempt_number, "submitted_at": iso(att.submitted_at),
            "submit_reason": att.submit_reason, "status": att.status,
            "display_status": _display_status(att, visible),
            "percentage": res.percentage if visible else None, "score": res.score if visible else None,
            "raw_score": res.score if visible else None, "credited_score": credited(res.score) if visible else None,
            "max_score": res.max_score if visible else None, "passed": res.passed if visible else None}


def my_results(db: Session, cu: CurrentUser, q: str | None = None, kind: str | None = None, start=None, end=None,
               sort: str | None = None, page: int | None = None, page_size: int | None = None) -> list[dict] | dict:
    """The caller's submitted attempts. Scores are only included once the result policy allows it, so sorting is
    by submission date or assessment name only (never by a hidden score)."""
    stmt = (select(Attempt, AssessmentInstance, Assessment, EvaluationResult)
            .join(AssessmentInstance, AssessmentInstance.id == Attempt.instance_id)
            .join(Assessment, Assessment.id == AssessmentInstance.assessment_id)
            .outerjoin(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
            .where(Attempt.user_id == cu.id, Attempt.status != "in_progress"))
    if q and q.strip():
        stmt = stmt.where(func.lower(Assessment.name).like(f"%{q.strip().lower()}%"))
    if kind:
        stmt = stmt.where(Assessment.kind.in_(kind.split(",")))
    if start:
        stmt = stmt.where(Attempt.submitted_at >= start)
    if end:
        stmt = stmt.where(Attempt.submitted_at <= end)
    asc = sort in ("submitted_at", "assessment")
    col = Assessment.name if (sort or "").lstrip("-") == "assessment" else Attempt.submitted_at
    stmt = stmt.order_by(col.asc() if asc else col.desc(), Attempt.id.asc() if asc else Attempt.id.desc())
    p = PageParams(page, page_size, cap=MY_RESULTS_CAP)
    total = count(db, stmt) if p.paged else None
    out = [_my_result_row(db, att, inst, a, res)
           for att, inst, a, res in db.execute(stmt.offset(p.offset).limit(p.limit)).all()]
    return envelope(out, total, p) if p.paged else out


def admin_results(db: Session, cu: CurrentUser, q: str | None, department_id: int | None, designation_id: int | None,
                  user_id: int | None, assessment_id: int | None, instance_id: int | None, status: str | None,
                  passed: bool | None, start, end, sort: str | None, page: int | None,
                  page_size: int | None) -> list[dict] | dict:
    """Submitted/evaluated attempts with their results for reviewers and result viewers. The caller's scope is
    applied in the WHERE clause before counting."""
    stmt = (select(Attempt, AssessmentInstance, Assessment, EvaluationResult, User)
            .join(AssessmentInstance, AssessmentInstance.id == Attempt.instance_id)
            .join(Assessment, Assessment.id == AssessmentInstance.assessment_id)
            .join(User, User.id == Attempt.user_id)
            .outerjoin(EvaluationResult, EvaluationResult.attempt_id == Attempt.id)
            .where(Attempt.status != "in_progress"))
    perm = "assessments.results" if cu.has("assessments.results") else "exams.review"
    if not cu.org_wide_for(perm) and not cu.org_wide_for("exams.review"):
        conds = [Attempt.id.in_(assigned_attempt_ids(db, cu) or {-1})]
        if _manager_role_grants(cu, perm):
            conds.append(Attempt.user_id.in_(scoped_user_ids(db, cu, perm) or {-1}))
        stmt = stmt.where(or_(*conds))
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(User.full_name).like(term), func.lower(Assessment.name).like(term)))
    if department_id or designation_id:
        prof = select(EmployeeProfile.user_id)
        if department_id:
            prof = prof.where(EmployeeProfile.department_id == department_id)
        if designation_id:
            prof = prof.where(EmployeeProfile.designation_id == designation_id)
        stmt = stmt.where(Attempt.user_id.in_(prof))
    if user_id:
        stmt = stmt.where(Attempt.user_id == user_id)
    if assessment_id:
        stmt = stmt.where(AssessmentInstance.assessment_id == assessment_id)
    if instance_id:
        stmt = stmt.where(Attempt.instance_id == instance_id)
    if status:
        stmt = stmt.where(Attempt.status.in_(status.split(",")))
    if passed is not None:
        stmt = stmt.where(EvaluationResult.passed.is_(passed))
    if start:
        stmt = stmt.where(Attempt.submitted_at >= start)
    if end:
        stmt = stmt.where(Attempt.submitted_at <= end)
    key, desc = (sort or "-submitted_at").lstrip("-"), (sort or "-submitted_at").startswith("-")
    sorts = {"submitted_at": Attempt.submitted_at, "employee": User.full_name, "assessment": Assessment.name,
             "percentage": EvaluationResult.percentage, "status": Attempt.status}
    col = sorts.get(key)
    if col is None:
        col, desc = Attempt.submitted_at, True
    stmt = stmt.order_by((col.desc() if desc else col.asc()).nulls_last(), Attempt.id.desc() if desc else Attempt.id.asc())
    p = PageParams(page, page_size, cap=ADMIN_RESULTS_CAP)
    total = count(db, stmt) if p.paged else None
    out = []
    for att, inst, a, res, u in db.execute(stmt.offset(p.offset).limit(p.limit)).all():
        out.append({"attempt_id": att.id, "user_id": u.id, "employee": u.full_name, "assessment_id": a.id,
                    "assessment": a.name, "kind": a.kind, "instance_id": inst.id, "attempt_number": att.attempt_number,
                    "mode": att.mode, "status": att.status, "submitted_at": iso(att.submitted_at),
                    "submit_reason": att.submit_reason,
                    "score": res.score if res else None, "raw_score": res.score if res else None,
                    "credited_score": credited(res.score) if res else None, "max_score": res.max_score if res else None,
                    "percentage": res.percentage if res else None, "passed": res.passed if res else None,
                    "correct_count": res.correct_count if res else None, "wrong_count": res.wrong_count if res else None,
                    "unanswered_count": res.unanswered_count if res else None,
                    "review_status": res.review_status if res else None})
    return envelope(out, total, p) if p.paged else out


def my_result(db: Session, cu: CurrentUser, attempt_id: int) -> dict:
    att = own_attempt(db, cu, attempt_id)
    ensure_closed_if_expired(db, att)
    return result_detail(db, att, for_employee=True)


def result_detail(db: Session, att: Attempt, for_employee: bool) -> dict:
    inst = db.get(AssessmentInstance, att.instance_id)
    a = db.get(Assessment, inst.assessment_id)
    s = merged_settings(att.settings)
    res = db.scalar(select(EvaluationResult).where(EvaluationResult.attempt_id == att.id))
    visible = res is not None and (not for_employee or result_visible(att, inst))
    out = {"attempt_id": att.id, "assessment": a.name, "mode": att.mode, "status": att.status,
           "started_at": iso(att.started_at), "deadline_at": iso(att.deadline_at),
           "submitted_at": iso(att.submitted_at), "submit_reason": att.submit_reason, "result_visible": visible,
           "display_status": _display_status(att, visible), "scoring_rules": scoring_rules(s)}
    if not visible:
        return out
    show_key = (not for_employee) or s.get("show_correct_answers")
    out.update({"score": res.score, "raw_score": res.score, "credited_score": credited(res.score),
                "original_score": res.original_score, "max_score": res.max_score,
                "percentage": res.percentage, "passed": res.passed, "pass_percentage": s["pass_percentage"],
                "correct_count": res.correct_count, "wrong_count": res.wrong_count,
                "unanswered_count": res.unanswered_count, "per_skill": res.per_skill, "review_status": res.review_status,
                **breakdowns(db, res)})
    from .insights import insights
    out.update(insights(db, att, res, for_employee))
    outcomes = {x["attempt_question_id"]: x for x in res.per_question}
    my_flags = {f.attempt_question_id: f for f in db.scalars(select(QuestionFlag).where(
        QuestionFlag.attempt_id == att.id, QuestionFlag.user_id == att.user_id))}
    qs = []
    for aq in db.scalars(select(AttemptQuestion).where(AttemptQuestion.attempt_id == att.id).order_by(AttemptQuestion.position)):
        opts = list(db.scalars(select(AttemptQuestionOption).where(AttemptQuestionOption.attempt_question_id == aq.id)
                               .order_by(AttemptQuestionOption.position)))
        o = outcomes.get(aq.id, {})
        qs.append({"id": aq.id, "position": aq.position, "qtype": aq.qtype, "title": aq.title, "scenario": aq.scenario,
                   "marks": aq.marks, "earned": o.get("earned"), "outcome": o.get("outcome"),
                   "selected": o.get("selected", []),
                   "options": [{"id": x.id, "text": x.text, **({"is_correct": x.is_correct} if show_key else {})} for x in opts],
                   "explanation": aq.explanation if show_key else None,
                   "flag": ({"status": my_flags[aq.id].status, "category": my_flags[aq.id].category}
                            if aq.id in my_flags else None)})
    out["questions"] = qs
    return out


def dispute_question(db: Session, cu: CurrentUser, attempt_id: int, attempt_question_id: int, reason: str) -> dict:
    att = own_attempt(db, cu, attempt_id)
    aq = get_or_404(db, AttemptQuestion, attempt_question_id, "Question")
    if aq.attempt_id != att.id:
        raise HTTPException(404, "Question not in this attempt")
    if att.status != "evaluated":
        raise HTTPException(409, "You can raise a dispute once the attempt is evaluated")
    item = ReviewQueueItem(item_type="question_dispute", attempt_id=att.id, question_id=aq.question_id, raised_by=cu.id,
                           summary=f"Q{aq.position + 1}: {aq.title[:200]}\nEmployee: {reason}")
    db.add(item)
    db.flush()
    audit(db, cu.id, "exam.dispute", "review_queue", item.id,
          new={"attempt_question_id": attempt_question_id, "reason": reason})
    db.commit()
    return {"id": item.id}


FLAG_CATEGORIES = ("wrong_answer", "unclear", "outdated", "typo", "other")


def flag_question(db: Session, cu: CurrentUser, attempt_id: int, attempt_question_id: int, category: str,
                  reason: str) -> dict:
    """An employee flags a question they were served (spec §8). Stored per (attempt question, employee) and placed
    in the review queue as a `question_flag` item; the question-quality view counts open flags."""
    att = own_attempt(db, cu, attempt_id)
    aq = get_or_404(db, AttemptQuestion, attempt_question_id, "Question")
    if aq.attempt_id != att.id:
        raise HTTPException(404, "Question not in this attempt")
    if att.status not in ("submitted", "evaluated"):
        raise HTTPException(409, "You can flag a question after submitting the attempt")
    if category not in FLAG_CATEGORIES:
        raise HTTPException(422, f"Category must be one of {', '.join(FLAG_CATEGORIES)}")
    if db.scalar(select(QuestionFlag.id).where(QuestionFlag.attempt_question_id == aq.id,
                                               QuestionFlag.user_id == cu.id)):
        raise HTTPException(409, "You have already flagged this question")
    item = ReviewQueueItem(item_type="question_flag", attempt_id=att.id, question_id=aq.question_id, raised_by=cu.id,
                           summary=f"Question flagged ({category.replace('_', ' ')}) - Q{aq.position + 1}: "
                                   f"{aq.title[:200]}\nEmployee: {reason}")
    db.add(item)
    db.flush()
    flag = QuestionFlag(question_id=aq.question_id, attempt_id=att.id, attempt_question_id=aq.id, user_id=cu.id,
                        category=category, reason=reason, status="open", review_item_id=item.id)
    db.add(flag)
    db.flush()
    audit(db, cu.id, "question.flag", "question", aq.question_id,
          new={"attempt_question_id": aq.id, "category": category, "reason": reason, "flag_id": flag.id})
    db.commit()
    return {"id": flag.id, "review_item_id": item.id, "status": flag.status}


# --------------------------------------------------------------------------- review queue (reviewers)

def scope_check(db: Session, cu: CurrentUser, user_id: int, attempt_id: int | None = None) -> None:
    """Attempt-level access for reviewers and result viewers. Org-wide exams.review: everything. An Assessment
    Reviewer: only attempts with a review case assigned to them. Managers/heads: their people (for the permission
    they hold). Guessed ids outside that scope get 403."""
    if cu.org_wide_for("exams.review"):
        return
    if attempt_id is not None and attempt_id in assigned_attempt_ids(db, cu):
        return
    for perm in ("exams.review", "assessments.results", "evidence.view"):
        if _manager_role_grants(cu, perm):
            scope = scoped_user_ids(db, cu, perm)
            if scope is None or user_id in scope:
                return
    raise HTTPException(403, "This examination is outside your authorised scope")


def _manager_role_grants(cu: CurrentUser, perm: str) -> bool:
    """`perm` comes from a role other than an assignment-scoped one (department/report scope applies)."""
    return any(perm in cu.role_perms.get(r, set()) for r in cu.roles if r not in ASSIGNMENT_SCOPED_ROLES)


def review_scope_clause(db: Session, cu: CurrentUser):
    """WHERE clause for review-queue items the caller may see (None = all). Unassigned items and items without an
    attempt are visible only to organization-wide reviewers."""
    if cu.org_wide_for("exams.review"):
        return None
    conds = [ReviewQueueItem.assigned_to == cu.id]
    if _manager_role_grants(cu, "exams.review"):
        scope = scoped_user_ids(db, cu, "exams.review") or set()
        conds.append(ReviewQueueItem.attempt_id.in_(select(Attempt.id).where(Attempt.user_id.in_(scope))))
    return or_(*conds)


def item_out(db: Session, it: ReviewQueueItem) -> dict:
    out = row(it)
    if it.attempt_id:
        att = db.get(Attempt, it.attempt_id)
        inst = db.get(AssessmentInstance, att.instance_id)
        out["employee"] = db.get(User, att.user_id).full_name
        out["employee_id"] = att.user_id
        out["assessment"] = db.get(Assessment, inst.assessment_id).name
        out["attempt_status"] = att.status
    out["assigned_to_name"] = db.get(User, it.assigned_to).full_name if it.assigned_to else None
    return out


def review_queue(db: Session, cu: CurrentUser, status: str, item_type: str | None, page: int | None,
                 page_size: int | None, search: str | None = None, priority: str | None = None,
                 sort: str | None = None, assessment_id: int | None = None) -> list[dict] | dict:
    q = select(ReviewQueueItem)
    if status != "all":
        q = q.where(ReviewQueueItem.status.in_(status.split(",")))
    if item_type:
        q = q.where(ReviewQueueItem.item_type.in_(item_type.split(",")))
    if priority:
        q = q.where(ReviewQueueItem.priority.in_(priority.split(",")))
    clause = review_scope_clause(db, cu)
    if clause is not None:
        q = q.where(clause)
    if assessment_id:
        q = q.where(ReviewQueueItem.attempt_id.in_(
            select(Attempt.id).join(AssessmentInstance, AssessmentInstance.id == Attempt.instance_id)
            .where(AssessmentInstance.assessment_id == assessment_id)))
    if search and search.strip():
        term = f"%{search.strip().lower()}%"
        q = q.where(or_(func.lower(ReviewQueueItem.summary).like(term), ReviewQueueItem.attempt_id.in_(
            select(Attempt.id).join(User, User.id == Attempt.user_id).where(func.lower(User.full_name).like(term)))))
    if (sort or "").lstrip("-") == "created":
        desc = (sort or "").startswith("-")
        q = q.order_by(ReviewQueueItem.created_at.desc() if desc else ReviewQueueItem.created_at.asc(),
                       ReviewQueueItem.id.desc() if desc else ReviewQueueItem.id.asc())
    else:  # default: priority, then oldest first
        q = q.order_by(ReviewQueueItem.priority.desc(), ReviewQueueItem.created_at, ReviewQueueItem.id)
    p = PageParams(page, page_size, cap=REVIEW_QUEUE_CAP)
    items, total = fetch(db, q, p)
    out = [item_out(db, it) for it in items]
    return envelope(out, total, p) if p.paged else out


def attempt_review(db: Session, cu: CurrentUser, attempt_id: int, ip: str | None) -> dict:
    att = get_or_404(db, Attempt, attempt_id, "Attempt")
    scope_check(db, cu, att.user_id, att.id)
    ensure_closed_if_expired(db, att)
    out = result_detail(db, att, for_employee=False)
    out["employee"] = db.get(User, att.user_id).full_name
    out["employee_id"] = att.user_id
    out["timeline"] = rows(db.scalars(select(AttemptEvent).where(AttemptEvent.attempt_id == att.id).order_by(AttemptEvent.at)))
    if cu.has("exams.review") or cu.has("evidence.view"):
        out["proctoring_session"] = row(db.scalar(select(ProctoringSession).where(ProctoringSession.attempt_id == att.id)))
        out["proctoring_events"] = rows(db.scalars(select(ProctoringEvent).where(ProctoringEvent.attempt_id == att.id)
                                                   .order_by(ProctoringEvent.at)))
        out["snapshots"] = rows(db.scalars(select(ProctoringSnapshot).where(ProctoringSnapshot.attempt_id == att.id)
                                           .order_by(ProctoringSnapshot.at)), exclude=["storage_key"])
        out["recordings"] = rows(db.scalars(select(ProctoringRecording).where(ProctoringRecording.attempt_id == att.id)
                                            .order_by(ProctoringRecording.chunk_no)), exclude=["storage_key"])
    names = {u.id: u.full_name for u in db.scalars(select(User))}
    out["review_items"] = [{**item_out(db, it), "decisions": [{**d, "reviewer": names.get(d["reviewer_id"])} for d in rows(db.scalars(
        select(ReviewDecision).where(ReviewDecision.queue_item_id == it.id).order_by(ReviewDecision.at)))]}
        for it in db.scalars(select(ReviewQueueItem).where(ReviewQueueItem.attempt_id == att.id))]
    # Every answer the server received, in order (the result only shows the final one).
    positions = {aq.id: aq.position for aq in db.scalars(select(AttemptQuestion).where(AttemptQuestion.attempt_id == att.id))}
    out["answer_history"] = [{**row(h, exclude=["attempt_id"]), "position": positions.get(h.attempt_question_id)}
                             for h in db.scalars(select(AttemptAnswerHistory).where(AttemptAnswerHistory.attempt_id == att.id)
                                                 .order_by(AttemptAnswerHistory.saved_at, AttemptAnswerHistory.id))]
    audit(db, cu.id, "exam.review_view", "attempt", att.id, ip=ip)
    db.commit()
    return out


DECISIONS = ("false_positive", "technical_issue", "confirmed", "approved", "adjusted", "escalated", "note")


def decide(db: Session, cu: CurrentUser, item_id: int, decision: str, note: str, adjusted_score: float | None) -> dict:
    """Scores are only ever changed here, with the original preserved; employee answers are never edited."""
    it = get_or_404(db, ReviewQueueItem, item_id, "Review item")
    if decision not in DECISIONS:
        raise HTTPException(422, "Invalid decision")
    att = db.get(Attempt, it.attempt_id) if it.attempt_id else None
    clause = review_scope_clause(db, cu)
    if clause is not None and not db.scalar(select(ReviewQueueItem.id).where(ReviewQueueItem.id == it.id, clause)):
        raise HTTPException(403, "This review case is not assigned to you")
    if att:
        if att.user_id == cu.id:
            raise HTTPException(403, "You cannot review your own examination")
    res = db.scalar(select(EvaluationResult).where(EvaluationResult.attempt_id == att.id)) if att else None
    before = res.score if res else None
    after = None
    if decision == "adjusted":
        if not res:
            raise HTTPException(409, "The attempt has no evaluated result to adjust")
        if adjusted_score is None or not (-res.max_score <= adjusted_score <= res.max_score):
            raise HTTPException(422, f"Adjusted score must be between {-res.max_score} and {res.max_score}")
        after = round(adjusted_score, 4)
        res.score = after
        res.percentage = round(max(after, 0) / res.max_score * 100, 2) if res.max_score else 0
        res.passed = res.percentage >= float(merged_settings(att.settings)["pass_percentage"])
        res.review_status = "adjusted"
        audit(db, cu.id, "exam.score_adjust", "evaluation_result", res.id,
              {"score": before, "original_score": res.original_score}, {"score": after, "reason": note})
        notify(db, att.user_id, "assessment", "Your examination score was reviewed",
               f"Revised score: {after}/{res.max_score}. Reason: {note}", link=f"/my/results/{att.id}",
               dedupe_key=f"adjust:{res.id}:{int(clock.now().timestamp())}")
    elif decision in ("approved", "false_positive", "technical_issue", "confirmed") and res and res.review_status == "under_review":
        res.review_status = "approved"
    db.add(ReviewDecision(queue_item_id=it.id, reviewer_id=cu.id, decision=decision, note=note,
                          score_before=before, score_after=after, at=clock.now()))
    if decision == "escalated":
        it.status, it.priority = "escalated", "high"
    elif decision != "note":
        it.status = "resolved"
    if it.item_type == "question_flag" and decision not in ("note", "escalated"):
        for fl in db.scalars(select(QuestionFlag).where(QuestionFlag.review_item_id == it.id,
                                                        QuestionFlag.status == "open")):
            fl.status = "dismissed" if decision == "false_positive" else "resolved"
            fl.resolution, fl.resolved_by, fl.resolved_at = decision, cu.id, clock.now()
    if att and decision in ("false_positive", "technical_issue", "confirmed"):
        for ev in db.scalars(select(ProctoringEvent).where(ProctoringEvent.attempt_id == att.id,
                                                           ProctoringEvent.review_status == "pending")):
            ev.review_status = decision
    audit(db, cu.id, f"review.{decision}", "review_queue", it.id,
          new={"decision": decision, "note": note, "adjusted_score": adjusted_score})
    db.commit()
    return item_out(db, it)


def _check_assignee(db: Session, user_id: int | None) -> None:
    if user_id is None:
        return
    from ...core.security import current_user_for
    u = db.get(User, user_id)
    if not u or u.status != "active" or not current_user_for(db, u).has("exams.review"):
        raise HTTPException(422, "Assign cases only to active users with the examination review permission")


def assign_reviewer(db: Session, cu: CurrentUser, item_id: int, user_id: int | None) -> dict:
    """Assign or reassign one case. Only organization-wide reviewers (super admin, assessment manager) assign."""
    return assign_bulk(db, cu, [item_id], user_id)[0]


def assign_bulk(db: Session, cu: CurrentUser, item_ids: list[int], user_id: int | None) -> list[dict]:
    if not cu.org_wide_for("exams.review"):
        raise HTTPException(403, "Only organization-wide reviewers can assign review cases")
    _check_assignee(db, user_id)
    out = []
    for iid in dict.fromkeys(item_ids):
        it = get_or_404(db, ReviewQueueItem, iid, "Review item")
        if it.attempt_id and user_id is not None and db.get(Attempt, it.attempt_id).user_id == user_id:
            raise HTTPException(422, "A reviewer cannot be assigned their own examination")
        old = it.assigned_to
        it.assigned_to = user_id
        audit(db, cu.id, "review.assign", "review_queue", it.id, {"assigned_to": old}, {"assigned_to": user_id})
        out.append(it)
    db.commit()
    return [item_out(db, it) for it in out]


OVERDUE_DAYS = 3  # default: an open case older than this is overdue


def reviewer_workload(db: Session, cu: CurrentUser, overdue_days: int = OVERDUE_DAYS) -> list[dict]:
    """Per assigned reviewer: pending (open/escalated), completed (resolved) and overdue (open longer than
    `overdue_days`) case counts, plus the unassigned backlog. Organization-wide reviewers only."""
    if not cu.org_wide_for("exams.review"):
        raise HTTPException(403, "Only organization-wide reviewers can see reviewer workload")
    cutoff = clock.now() - timedelta(days=overdue_days)
    rows_: dict = {}
    for uid, status, created in db.execute(select(ReviewQueueItem.assigned_to, ReviewQueueItem.status,
                                                  ReviewQueueItem.created_at)):
        r = rows_.setdefault(uid, {"pending": 0, "completed": 0, "overdue": 0})
        if status == "resolved":
            r["completed"] += 1
        else:
            r["pending"] += 1
            if clock.aware(created) < cutoff:
                r["overdue"] += 1
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_([k for k in rows_ if k])))}
    out = [{"reviewer_id": k, "reviewer": names.get(k) if k else None, "unassigned": k is None, **v}
           for k, v in rows_.items()]
    return sorted(out, key=lambda x: (x["unassigned"], x["reviewer"] or ""))


def case_history(db: Session, cu: CurrentUser, item_id: int) -> dict:
    """Assignment and decision history of one review case (from the audit log and recorded decisions)."""
    it = get_or_404(db, ReviewQueueItem, item_id, "Review item")
    clause = review_scope_clause(db, cu)
    if clause is not None and not db.scalar(select(ReviewQueueItem.id).where(ReviewQueueItem.id == it.id, clause)):
        raise HTTPException(403, "This review case is not assigned to you")
    from ...models import AuditLog
    names = {u.id: u.full_name for u in db.scalars(select(User))}
    log = [{"action": a.action, "actor": names.get(a.actor_id), "actor_id": a.actor_id, "old": a.old_values,
            "new": a.new_values, "at": clock.aware(a.at).isoformat()}
           for a in db.scalars(select(AuditLog).where(AuditLog.entity_type == "review_queue",
                                                      AuditLog.entity_id == str(it.id)).order_by(AuditLog.at, AuditLog.id))]
    return {"item": item_out(db, it), "history": log}

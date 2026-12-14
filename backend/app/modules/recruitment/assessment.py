"""One recruitment assessment for all applicants of a job, restricted candidate access, and results.

* The job's REQUIRED skills define the paper: the questions are split evenly across them and the split is the same
  for every candidate. Preferred skills and anything a candidate says about themselves never change the paper.
* The question pool is checked before anything is created; a shortage is refused with the exact numbers.
* Each candidate gets a restricted account (status "candidate", role "candidate", no employee profile, a password
  nobody knows). They enter only through an access link and can reach only their own examination.
* The examination itself is the shared engine: one assessment, one session, one assignment per candidate.
* Results show on the application for recruiters. Nothing here shortlists, hires or rejects.
"""
import secrets
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser, hash_password, hash_token, new_token
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, AssessmentVersion, Attempt, Candidate,
                       CandidateApplication, EmailTemplate, EmployeeInvitation, EvaluationResult, JobOpening,
                       JobSkillRequirement, Organization, Question, Role, Skill, User, UserRole)
from ...services.audit import audit
from ..assessments.schemas import AssessmentIn as ExamIn
from ..assessments.schemas import ScheduleIn
from ..notifications.service import frontend_link, queue_email
from .service import _application, _history, _job

OPEN_STAGES = ("applied", "invited", "assessment_pending")
ACCESS = "candidate_access"
INVITE_TEMPLATE = (
    "Recruitment assessment invitation", "Your assessment: {{assessment}}",
    "Hello {{name}},\n\nYou are invited to take {{assessment}}.\nOpens: {{opens_at}}\nCloses: {{closes_at}}\n"
    "Duration: {{duration}} minutes\nMode: {{mode}}\n\nOpen your assessment with this personal link (do not share it):\n"
    "{{link}}\n",
    ["name", "assessment", "opens_at", "closes_at", "duration", "mode", "link"])


class RecruitmentAssessmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    question_count: int = Field(20, ge=1, le=100)
    duration_minutes: int = Field(30, ge=1, le=600)
    window_hours: int = Field(48, ge=1, le=24 * 60)
    opens_at: datetime | None = None  # local time in the organisation's time zone; default: now
    mode: str = Field("normal", pattern="^(normal|proctored)$")
    pass_percentage: float = Field(60, ge=0, le=100)
    unique_papers: bool = True
    application_ids: list[int] | None = Field(None, max_length=1000)


def _split(total: int, skill_ids: list[int]) -> dict[int, int]:
    k = len(skill_ids)
    return {sid: total // k + (1 if i < total % k else 0) for i, sid in enumerate(skill_ids)}


def _issue_access(db: Session, user: User, expires: datetime, actor_id: int | None) -> str:
    raw, h = new_token()
    db.add(EmployeeInvitation(user_id=user.id, token_hash=h, purpose=ACCESS, expires_at=expires, created_by=actor_id))
    return frontend_link(f"/candidate/access?token={raw}")


def create(db: Session, cu: CurrentUser, job_id: int, body: RecruitmentAssessmentIn) -> dict:
    from ..assessments import service as exams  # local: assessments imports the scheduler, which imports models only
    job = _job(db, cu, job_id)
    names = dict(db.execute(select(Skill.id, Skill.name)).all())
    required = sorted(db.scalars(select(JobSkillRequirement.skill_id).where(
        JobSkillRequirement.job_id == job.id, JobSkillRequirement.importance == "required")),
        key=lambda s: (names.get(s) or "").casefold())
    if not required:
        raise HTTPException(422, "This job has no required skills. Edit the job opening and choose what candidates are assessed on.")
    if body.question_count < len(required):
        raise HTTPException(422, f"Use at least {len(required)} questions: one for each required skill")
    stmt = select(CandidateApplication).where(CandidateApplication.job_id == job.id, CandidateApplication.instance_id.is_(None),
                                              CandidateApplication.stage.in_(OPEN_STAGES))
    if body.application_ids:
        stmt = stmt.where(CandidateApplication.id.in_(body.application_ids))
    apps = list(db.scalars(stmt.order_by(CandidateApplication.id)))
    if not apps:
        raise HTTPException(409, "Every applicant of this job already has an assessment (or there are no applicants yet). "
                                 "Add candidates first.")
    cands = {c.id: c for c in db.scalars(select(Candidate).where(Candidate.id.in_([a.candidate_id for a in apps])))}
    skipped, chosen = [], []
    for a in apps:
        c = cands[a.candidate_id]
        other = db.scalar(select(User).where(func.lower(User.email) == c.email, User.id != (c.user_id or 0)))
        if other is not None and other.status != "candidate":
            skipped.append({"candidate": c.full_name, "reason": "already has an employee account"})
        else:
            chosen.append((a, c))
    if not chosen:
        raise HTTPException(409, "None of these applicants can be invited: they already have employee accounts. "
                                 "Assess employees with an internal examination.")
    # The whole pool is checked before anything is created.
    per = _split(body.question_count, required)
    have = dict(db.execute(select(Question.skill_id, func.count()).where(
        Question.skill_id.in_(required), Question.status == "active").group_by(Question.skill_id)).all())
    papers = len(chosen) if body.unique_papers else 1
    short = [f"{names[s]} needs {per[s] * papers} and has {have.get(s, 0)}" for s in required if have.get(s, 0) < per[s] * papers]
    if short:
        raise HTTPException(409, f"Not enough approved questions for {len(chosen)} "
                                 f"{'different papers' if body.unique_papers else 'candidates'}: " + "; ".join(short)
                                 + ". Add and approve more questions for these skills, or use fewer questions.")
    role = db.scalar(select(Role).where(Role.code == "candidate"))
    if role is None:
        raise HTTPException(500, "The candidate role is missing; restart the server so built-in roles are created")
    made: list[User] = []
    for _, c in chosen:
        if c.user_id and db.get(User, c.user_id):
            continue
        u = User(organization_id=job.organization_id, email=c.email, full_name=c.full_name, status="candidate",
                 password_hash=hash_password(secrets.token_urlsafe(32)), email_verified=False)
        db.add(u)
        db.flush()
        db.add(UserRole(user_id=u.id, role_id=role.id))
        c.user_id = u.id
        made.append(u)
    user_ids = [c.user_id for _, c in chosen]
    settings = {
        "duration_minutes": body.duration_minutes, "pass_percentage": body.pass_percentage, "max_attempts": 1,
        "blueprint": [{"skill_id": s, "count": per[s]} for s in required],
        "paper_mode": "unique" if body.unique_papers else "shared",
        "result_policy": "manual", "show_correct_answers": False, "reminders_minutes": [],
        "studio": {"recruitment_job_id": job.id, "skill_ids": required},
    }
    exam = exams.create_assessment(db, cu, ExamIn(
        name=body.name.strip(), description=f"Recruitment assessment for {job.title}.", kind="custom", mode=body.mode,
        settings=settings, targets={"candidate_user_ids": user_ids}), audit_extra={"recruitment_job_id": job.id})
    tz = getattr(db.scalar(select(Organization)), "timezone", None) or "UTC"
    opens = (body.opens_at.replace(tzinfo=None) if body.opens_at
             else clock.now().astimezone(ZoneInfo(tz)).replace(tzinfo=None, second=0, microsecond=0) + timedelta(minutes=1))
    try:
        exams.publish(db, cu, exam["id"])
        exams.create_schedule(db, cu, exam["id"], ScheduleIn(frequency="once", timezone=tz, rule={
            "once_at": opens.strftime("%Y-%m-%dT%H:%M"), "window_minutes": body.window_hours * 60}))
        inst = db.scalar(select(AssessmentInstance).where(AssessmentInstance.assessment_id == exam["id"])
                         .order_by(AssessmentInstance.opens_at))
        if inst is None:
            raise HTTPException(409, "The assessment could not be scheduled: the opening time is in the past")
    except Exception:
        # Any failure, expected or not: leave nothing half-made (no assessment, no new candidate accounts).
        db.rollback()
        _undo(db, exam["id"], [u.id for u in made])
        raise
    _ensure_template(db)
    expires = clock.aware(inst.closes_at) + timedelta(days=1)
    from ...services.scheduler import _context
    for a, c in chosen:
        user = db.get(User, c.user_id)
        a.instance_id, a.assessment_id = inst.id, exam["id"]
        if a.stage == "applied":
            a.stage = "invited"
            _history(db, a, "applied", "invited", cu.id, f"Invited to “{body.name.strip()}”")
        ctx, _ = _context(db, inst, user)
        queue_email(db, "candidate_invitation", user, {**ctx, "link": _issue_access(db, user, expires, cu.id)},
                    dedupe_key=f"email:candidate:{inst.id}:{user.id}")
    audit(db, cu.id, "recruitment.assessment.create", "job_opening", job.id,
          new={"assessment_id": exam["id"], "instance_id": inst.id, "candidates": len(chosen)})
    db.commit()
    return {"assessment_id": exam["id"], "instance_id": inst.id, "candidates": len(chosen), "questions": body.question_count,
            "skipped": skipped, "blueprint": [{"skill": names[s], "count": per[s]} for s in required]}


def _undo(db: Session, assessment_id: int, new_user_ids: list[int]) -> None:
    obj = db.get(Assessment, assessment_id)
    if obj is not None and not db.scalar(select(AssessmentInstance.id).where(AssessmentInstance.assessment_id == obj.id)):
        for v in db.scalars(select(AssessmentVersion).where(AssessmentVersion.assessment_id == obj.id)):
            db.delete(v)
        db.delete(obj)
    for uid in new_user_ids:
        if db.scalar(select(AssessmentAssignment.id).where(AssessmentAssignment.user_id == uid).limit(1)):
            continue  # already assigned to a session that stays: keep the account
        for c in db.scalars(select(Candidate).where(Candidate.user_id == uid)):
            c.user_id = None
        db.query(UserRole).filter(UserRole.user_id == uid).delete()
        u = db.get(User, uid)
        if u is not None:
            db.delete(u)
    db.commit()


def _ensure_template(db: Session) -> None:
    if not db.scalar(select(EmailTemplate.id).where(EmailTemplate.code == "candidate_invitation")):
        name, subject, text, variables = INVITE_TEMPLATE
        db.add(EmailTemplate(code="candidate_invitation", name=name, subject=subject, body=text, variables=variables))
        db.flush()


def access_link(db: Session, cu: CurrentUser, app_id: int) -> dict:
    """A fresh personal link for one candidate, for the recruiter to pass on when e-mail is not set up or was lost."""
    app, _ = _application(db, cu, app_id)
    cand = db.get(Candidate, app.candidate_id)
    inst = db.get(AssessmentInstance, app.instance_id) if app.instance_id else None
    user = db.get(User, cand.user_id) if cand.user_id else None
    if inst is None or user is None or user.status != "candidate":
        raise HTTPException(409, "This candidate has no assessment yet. Create the recruitment assessment for the job first.")
    expires = clock.aware(inst.closes_at) + timedelta(days=1)
    if expires <= clock.now():
        raise HTTPException(409, "This assessment has closed, so no new link can be made")
    url = _issue_access(db, user, expires, cu.id)
    audit(db, cu.id, "recruitment.access_link", "candidate_application", app.id)
    db.commit()
    return {"url": url, "expires_at": expires.isoformat()}


def enter(db: Session, token: str) -> User:
    """The candidate behind an access link. The link works until it expires, so the candidate can come back."""
    inv = db.scalar(select(EmployeeInvitation).where(EmployeeInvitation.token_hash == hash_token(token or ""),
                                                     EmployeeInvitation.purpose == ACCESS))
    user = db.get(User, inv.user_id) if inv else None
    if not inv or user is None or user.status != "candidate" or clock.aware(inv.expires_at) < clock.now():
        raise HTTPException(400, "This assessment link is not valid or has expired. Ask the recruiter for a new one.")
    if inv.used_at is None:
        inv.used_at = clock.now()   # first opened; opening the link proves the address it was sent to
        user.email_verified = True
    user.last_login_at = clock.now()
    audit(db, user.id, "auth.candidate_access", "user", user.id)
    db.commit()
    return user


# ---------------------------------------------------------------- progress and results

def _progress(db: Session, apps: list[CandidateApplication]) -> dict[int, dict]:
    """{application id: {status, result, attempt_id}} from the shared examination records, read in a fixed number
    of statements however many applications there are."""
    linked = [a for a in apps if a.instance_id]
    if not linked:
        return {}
    users = dict(db.execute(select(Candidate.id, Candidate.user_id).where(Candidate.id.in_({a.candidate_id for a in linked}))).all())
    instances = {a.instance_id for a in linked}
    uids = {u for u in users.values() if u}
    missed = {(i, u) for i, u in db.execute(select(AssessmentAssignment.instance_id, AssessmentAssignment.user_id).where(
        AssessmentAssignment.instance_id.in_(instances), AssessmentAssignment.user_id.in_(uids),
        AssessmentAssignment.status == "missed"))} if uids else set()
    latest: dict[tuple[int, int], Attempt] = {}
    if uids:
        for att in db.scalars(select(Attempt).where(Attempt.instance_id.in_(instances), Attempt.user_id.in_(uids))
                              .order_by(Attempt.attempt_number)):
            latest[(att.instance_id, att.user_id)] = att  # the highest attempt number wins
    results = {r.attempt_id: r for r in db.scalars(select(EvaluationResult).where(
        EvaluationResult.attempt_id.in_([a.id for a in latest.values()])))} if latest else {}
    out: dict[int, dict] = {}
    for a in linked:
        key = (a.instance_id, users.get(a.candidate_id))
        att = latest.get(key)
        res = results.get(att.id) if att else None
        status = ("evaluated" if res is not None else "submitted" if att and att.status in ("submitted", "evaluated")
                  else "in_progress" if att else "missed" if key in missed else "pending")
        out[a.id] = {"status": status, "result": res, "attempt_id": att.id if att else None}
    return out


def sync_stages(db: Session, apps: list[CandidateApplication]) -> dict[int, dict]:
    """Move applications forward to match the examination (in progress, submitted, evaluated). Never backwards, and
    never past "evaluated": what happens after that is a person's decision."""
    order = ["applied", "invited", "assessment_pending", "in_progress", "submitted", "evaluated"]
    prog = _progress(db, apps)
    changed = False
    for a in apps:
        target = (prog.get(a.id) or {}).get("status")
        if target in ("in_progress", "submitted", "evaluated") and a.stage in order and order.index(a.stage) < order.index(target):
            _history(db, a, a.stage, target, None, "From the assessment")
            a.stage = target
            changed = True
    if changed:
        db.commit()
    return prog


def result_out(db: Session, res: EvaluationResult | None) -> dict | None:
    if res is None:
        return None
    names = dict(db.execute(select(Skill.id, Skill.name)).all())
    skills = []
    for sid, v in (res.per_skill or {}).items():
        mx = float(v.get("max") or 0)
        skills.append({"skill": names.get(int(sid)) if str(sid).isdigit() else None,
                       "percent": round(float(v.get("earned") or 0) / mx * 100, 1) if mx else None})
    return {"score": res.score, "max_score": res.max_score, "percentage": res.percentage, "passed": res.passed,
            "correct": res.correct_count, "wrong": res.wrong_count, "unanswered": res.unanswered_count,
            "skills": sorted([s for s in skills if s["skill"]], key=lambda s: s["skill"].casefold())}


def job_results(db: Session, cu: CurrentUser, job_id: int) -> dict:
    """Every applicant of the job with their result, best first, for side-by-side comparison."""
    job = _job(db, cu, job_id)
    apps = list(db.scalars(select(CandidateApplication).where(CandidateApplication.job_id == job.id)))
    prog = sync_stages(db, apps)
    cands = {c.id: c for c in db.scalars(select(Candidate).where(Candidate.id.in_([a.candidate_id for a in apps])))} if apps else {}
    rows = []
    for a in apps:
        r = result_out(db, (prog.get(a.id) or {}).get("result"))
        rows.append({"application_id": a.id, "candidate": cands[a.candidate_id].full_name, "email": cands[a.candidate_id].email,
                     "stage": a.stage, "assessment_status": (prog.get(a.id) or {}).get("status"),
                     "attempt_id": (prog.get(a.id) or {}).get("attempt_id"),
                     "percentage": r["percentage"] if r else None, "score": r["score"] if r else None,
                     "max_score": r["max_score"] if r else None, "passed": r["passed"] if r else None,
                     "skills": r["skills"] if r else []})
    rows.sort(key=lambda x: (x["percentage"] is None, -(x["percentage"] or 0), x["candidate"].casefold()))
    return {"job": job.title, "candidates": rows}


def candidate_home(db: Session, cu: CurrentUser) -> dict:
    """What a candidate sees: the job, the assessment and whether it is done. Never a score, never anyone else."""
    cand = db.scalar(select(Candidate).where(Candidate.user_id == cu.id))
    if cand is None:
        raise HTTPException(403, "This page is for recruitment candidates")
    apps = list(db.scalars(select(CandidateApplication).where(CandidateApplication.candidate_id == cand.id)))
    prog = sync_stages(db, apps)
    now = clock.now()
    out = []
    for a in apps:
        job = db.get(JobOpening, a.job_id)
        inst = db.get(AssessmentInstance, a.instance_id) if a.instance_id else None
        exam = db.get(Assessment, a.assessment_id) if a.assessment_id else None
        version = db.get(AssessmentVersion, inst.version_id) if inst else None
        st = (prog.get(a.id) or {}).get("status")
        if inst is None:
            status = "No assessment yet"
        elif st in ("submitted", "evaluated"):
            status = "Completed"
        elif inst.status != "scheduled" or clock.aware(inst.closes_at) <= now:
            status = "Closed"
        elif clock.aware(inst.opens_at) > now:
            status = "Not open yet"
        else:
            status = "In progress" if st == "in_progress" else "Ready to start"
        out.append({"job": job.title if job else None, "assessment": exam.name if exam else None,
                    "instance_id": inst.id if inst else None, "status": status,
                    "opens_at": inst.opens_at.isoformat() if inst else None, "closes_at": inst.closes_at.isoformat() if inst else None,
                    "duration_minutes": (version.settings or {}).get("duration_minutes") if version else None,
                    "mode": version.mode if version else None})
    return {"name": cand.full_name, "email": cand.email, "applications": out, "server_now": now.isoformat()}

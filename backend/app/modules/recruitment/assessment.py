"""One recruitment assessment for all applicants of a job, and restricted candidate access.

* The job's REQUIRED skills define the paper: the questions are split evenly across them and the split is the same
  for every candidate. Preferred skills and anything a candidate says about themselves never change the paper.
* The question pool is checked before anything is created; a shortage is refused with the exact numbers.
* Each candidate gets a restricted account (status "candidate", role "candidate", no employee profile, a password
  nobody knows). They sign in with the credentials issued for one examination and reach nothing else (credentials.py).
* The examination itself is the shared engine: one assessment, one session, one assignment per candidate.
* Results show on the application for recruiters. Nothing here shortlists, hires or rejects.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser, hash_token, new_token
from ...models import (AssessmentAssignment, AssessmentInstance, Candidate, CandidateApplication, EmployeeInvitation, JobOpening, JobSkillRequirement, Organization, Question, Role, Skill, User,
                       UserRole)
from ...services.audit import audit
from ...services.idempotency import once
from ..assessments import service as exams
from ..assessments.schemas import AssessmentIn as ExamIn
from ..assessments.schemas import ScheduleIn
from ..notifications.service import can_send_email, frontend_link
from . import credentials
from .common import get_application_or_404, get_job_or_404, record_move
from .schemas import RecruitmentAssessmentIn

OPEN_STAGES = ("applied", "invited", "assessment_pending")
ACCESS = "candidate_access"


def _split(total: int, skill_ids: list[int]) -> dict[int, int]:
    k = len(skill_ids)
    return {sid: total // k + (1 if i < total % k else 0) for i, sid in enumerate(skill_ids)}


def _issue_access(db: Session, user: User, expires: datetime, actor_id: int | None) -> str:
    raw, h = new_token()
    db.add(EmployeeInvitation(user_id=user.id, token_hash=h, purpose=ACCESS, expires_at=expires, created_by=actor_id))
    return frontend_link(f"/candidate/access?token={raw}")


def _required_skills(db: Session, job: JobOpening, question_count: int) -> dict[int, str]:
    """{skill id: name} the job assesses, by name."""
    rows = db.execute(select(Skill.id, Skill.name).join(JobSkillRequirement, JobSkillRequirement.skill_id == Skill.id).where(
        JobSkillRequirement.job_id == job.id, JobSkillRequirement.importance == "required")).all()
    if not rows:
        raise HTTPException(422, "This job has no required skills. Edit the job opening and choose what candidates are assessed on.")
    if question_count < len(rows):
        raise HTTPException(422, f"Use at least {len(rows)} questions: one for each required skill")
    return dict(sorted(((i, n) for i, n in rows), key=lambda r: r[1].casefold()))


def _applicants(db: Session, job: JobOpening, only: list[int] | None) -> tuple[list[tuple[CandidateApplication, Candidate]], list[dict]]:
    """(applications to invite with their candidate, people left out and why)."""
    stmt = select(CandidateApplication, Candidate).join(Candidate, Candidate.id == CandidateApplication.candidate_id).where(
        CandidateApplication.job_id == job.id, CandidateApplication.instance_id.is_(None),
        CandidateApplication.stage.in_(OPEN_STAGES))
    if only:
        stmt = stmt.where(CandidateApplication.id.in_(only))
    rows = [(a, c) for a, c in db.execute(stmt.order_by(CandidateApplication.id))]
    if not rows:
        raise HTTPException(409, "Every applicant of this job already has an assessment (or there are no applicants yet). "
                                 "Add candidates first.")
    taken = set(db.scalars(select(func.lower(User.email)).where(
        func.lower(User.email).in_([c.email for _, c in rows]), User.status != "candidate")))
    chosen = [(a, c) for a, c in rows if c.email not in taken]
    if not chosen:
        raise HTTPException(409, "None of these applicants can be invited: they already have employee accounts. "
                                 "Assess employees with an internal examination.")
    return chosen, [{"candidate": c.full_name, "reason": "already has an employee account"} for _, c in rows if c.email in taken]


def _check_pool(db: Session, skills: dict[int, str], per: dict[int, int], candidates: int, unique: bool) -> None:
    have = dict(db.execute(select(Question.skill_id, func.count()).where(
        Question.skill_id.in_(skills), Question.status == "active").group_by(Question.skill_id)).all())
    papers = candidates if unique else 1
    short = [f"{name} needs {per[s] * papers} and has {have.get(s, 0)}" for s, name in skills.items() if have.get(s, 0) < per[s] * papers]
    if short:
        raise HTTPException(409, f"Not enough approved questions for {candidates} {'different papers' if unique else 'candidates'}: "
                                 + "; ".join(short) + ". Add and approve more questions for these skills, or use fewer questions.")


def _give_accounts(db: Session, job: JobOpening, candidates: list[Candidate]) -> list[int]:
    """A restricted account for each candidate who has none. Returns the ids of the new accounts."""
    role = db.scalar(select(Role).where(Role.code == "candidate"))
    if role is None:
        raise HTTPException(500, "The candidate role is missing; restart the server so built-in roles are created")
    made = []
    for c in candidates:
        if c.user_id and db.get(User, c.user_id):
            continue
        u = User(organization_id=job.organization_id, email=c.email, full_name=c.full_name, status="candidate",
                 password_hash=None, email_verified=False)  # signs in with credentials only
        db.add(u)
        db.flush()
        db.add(UserRole(user_id=u.id, role_id=role.id))
        c.user_id = u.id
        made.append(u.id)
    return made


def _publish(db: Session, cu: CurrentUser, job: JobOpening, exam_id: int, body: RecruitmentAssessmentIn) -> AssessmentInstance:
    tz = getattr(db.get(Organization, job.organization_id), "timezone", None) or "UTC"
    opens = (body.opens_at.replace(tzinfo=None) if body.opens_at
             else clock.now().astimezone(ZoneInfo(tz)).replace(tzinfo=None, second=0, microsecond=0) + timedelta(minutes=1))
    exams.publish(db, cu, exam_id)
    exams.create_schedule(db, cu, exam_id, ScheduleIn(frequency="once", timezone=tz, rule={
        "once_at": opens.strftime("%Y-%m-%dT%H:%M"), "window_minutes": body.window_hours * 60}))
    inst = db.scalar(select(AssessmentInstance).where(AssessmentInstance.assessment_id == exam_id)
                     .order_by(AssessmentInstance.opens_at))
    if inst is None:
        raise HTTPException(409, "The assessment could not be scheduled: the opening time is in the past")
    return inst


def _undo(db: Session, exam_id: int, new_user_ids: list[int]) -> None:
    """Leave nothing half-made: no assessment and no new candidate accounts."""
    db.rollback()
    exams.discard_unscheduled(db, exam_id)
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


def _invite(db: Session, cu: CurrentUser, inst: AssessmentInstance, name: str,
            chosen: list[tuple[CandidateApplication, Candidate]]) -> list[dict]:
    """Link each application to the session and give each candidate their own credentials."""
    issued = []
    for app, cand in chosen:
        app.instance_id, app.assessment_id = inst.id, inst.assessment_id
        if app.stage == "applied":
            app.stage = "invited"
            record_move(db, app, "applied", "invited", cu.id, f"Invited to “{name}”")
        issued.append(credentials.issue(db, cu.id, app, cand, inst))
    return issued


def create(db: Session, cu: CurrentUser, job_id: int, body: RecruitmentAssessmentIn) -> dict:
    # With no mail server the answer holds passwords, so it is not kept for a second copy of the request.
    return once(db, cu.id, f"recruitment-assessment:{job_id}", body.request_key, lambda: _create(db, cu, job_id, body),
                secret=None if can_send_email(db) else "This assessment was already created. Its sign-in details were shown "
                "once; for a candidate who needs them, use New sign-in details under Candidates.")


def _create(db: Session, cu: CurrentUser, job_id: int, body: RecruitmentAssessmentIn) -> dict:
    job, name = get_job_or_404(db, cu, job_id), body.name.strip()
    skills = _required_skills(db, job, body.question_count)
    chosen, skipped = _applicants(db, job, body.application_ids)
    per = _split(body.question_count, list(skills))
    _check_pool(db, skills, per, len(chosen), body.unique_papers)  # before anything is created
    made = _give_accounts(db, job, [c for _, c in chosen])
    exam_id = exams.create_assessment(db, cu, ExamIn(
        name=name, description=f"Recruitment assessment for {job.title}.", kind="custom", mode=body.mode,
        targets={"candidate_user_ids": [c.user_id for _, c in chosen]}, settings={
            "duration_minutes": body.duration_minutes, "pass_percentage": body.pass_percentage, "max_attempts": 1,
            "blueprint": [{"skill_id": s, "count": per[s]} for s in skills],
            "paper_mode": "unique" if body.unique_papers else "shared",
            "result_policy": "manual", "show_correct_answers": False, "reminders_minutes": [],
            "studio": {"recruitment_job_id": job.id, "skill_ids": list(skills)}}),
        audit_extra={"recruitment_job_id": job.id})["id"]
    try:
        inst = _publish(db, cu, job, exam_id, body)
    except Exception:  # expected or not
        _undo(db, exam_id, made)
        raise
    issued = _invite(db, cu, inst, name, chosen)
    audit(db, cu.id, "recruitment.assessment.create", "job_opening", job.id,
          new={"assessment_id": exam_id, "instance_id": inst.id, "candidates": len(chosen)})
    db.commit()
    return {"assessment_id": exam_id, "instance_id": inst.id, "candidates": len(chosen), "questions": body.question_count,
            "skipped": skipped, "blueprint": [{"skill": n, "count": per[s]} for s, n in skills.items()],
            # Shown to the recruiter only when nothing could be e-mailed; there is no way to read them again later.
            **({} if all(c["emailed"] for c in issued) else {"credentials": [c for c in issued if not c["emailed"]]})}


def access_link(db: Session, cu: CurrentUser, app_id: int) -> dict:
    """A fresh personal link for one candidate, for the recruiter to pass on when e-mail is not set up or was lost."""
    app, _ = get_application_or_404(db, cu, app_id)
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


def enter(db: Session, token: str) -> tuple[User, int]:
    """The candidate behind an access link. The link works until it expires, so the candidate can come back."""
    inv = db.scalar(select(EmployeeInvitation).where(EmployeeInvitation.token_hash == hash_token(token or ""),
                                                     EmployeeInvitation.purpose == ACCESS))
    user = db.get(User, inv.user_id) if inv else None
    if not inv or user is None or user.status != "candidate" or clock.aware(inv.expires_at) < clock.now():
        raise HTTPException(400, "This assessment link is not valid or has expired. Ask the recruiter for a new one.")
    instance_id = db.scalar(select(CandidateApplication.instance_id).join(Candidate, Candidate.id == CandidateApplication.candidate_id)
                            .where(Candidate.user_id == user.id, CandidateApplication.instance_id.is_not(None))
                            .order_by(CandidateApplication.id.desc()).limit(1))
    if instance_id is None:
        raise HTTPException(400, "This assessment link is not valid or has expired. Ask the recruiter for a new one.")
    if inv.used_at is None:
        inv.used_at = clock.now()   # first opened; opening the link proves the address it was sent to
        user.email_verified = True
    user.last_login_at = clock.now()
    audit(db, user.id, "auth.candidate_access", "user", user.id)
    db.commit()
    return user, instance_id

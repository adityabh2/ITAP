"""One recruitment assessment for all applicants of a job, and restricted candidate access.

* The job's skills define the paper (planning.py): the questions are divided by skill weight, with one difficulty shape
  for every candidate. Preferred skills, and skills found in resumes, count only when a recruiter chooses them,
  and then for every candidate alike.
* `preview` answers everything a person needs to decide and saves nothing. The question pool is checked before anything
  is created; a shortage is refused with the exact numbers and never solved by asking fewer questions.
* Candidates are taken by a campaign under a lock on the job, so two people pressing at once cannot assign anyone twice.
  Large campaigns are finished by the worker (modules/campaigns) in steps that can be interrupted at any point.
* Each candidate gets a restricted account (status "candidate", role "candidate", no employee profile, a password
  nobody knows). They sign in with the credentials issued for one examination and reach nothing else (credentials.py).
* The examination itself is the shared engine: one assessment, one session, one assignment per candidate.
* Results show on the application for recruiters. Nothing here shortlists, hires or rejects.
"""
import random
import re
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser, hash_token, new_token
from ...models import (AssessmentAssignment, AssessmentInstance, Campaign, Candidate, CandidateApplication, EmployeeInvitation, JobOpening,
                       JobSkillRequirement, Organization, Question, QuestionOption, Role, Skill, User, UserRole)
from ...services.audit import audit
from ...services.idempotency import once
from ..assessments import service as exams
from ..assessments.schemas import AssessmentIn as ExamIn
from ..assessments.schemas import ScheduleIn
from ..campaigns import service as campaigns
from ..notifications.service import can_send_email, frontend_link
from ..question_allocation import service as allocation
from . import credentials
from .common import get_application_or_404, get_job_or_404, record_move
from .planning import difficulty_split, weighted_split
from .schemas import RecruitmentAssessmentIn

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CHUNK = 50  # candidates finished between two commits
OPEN_STAGES = ("applied", "invited", "assessment_pending")
ACCESS = "candidate_access"


def _issue_access(db: Session, user: User, expires: datetime, actor_id: int | None) -> str:
    raw, h = new_token()
    db.add(EmployeeInvitation(user_id=user.id, token_hash=h, purpose=ACCESS, expires_at=expires, created_by=actor_id))
    return frontend_link(f"/candidate/access?token={raw}")


def _skills(db: Session, job: JobOpening, body: RecruitmentAssessmentIn) -> list[tuple[int, str, float]]:
    """(skill id, name, weight) of what the job assesses, by name."""
    wanted = ("required", "preferred") if body.include_preferred else ("required",)
    rows = [tuple(r) for r in db.execute(select(Skill.id, Skill.name, JobSkillRequirement.weight).join(
        JobSkillRequirement, JobSkillRequirement.skill_id == Skill.id).where(
        JobSkillRequirement.job_id == job.id, JobSkillRequirement.importance.in_(wanted)))]
    more = set(body.extra_skill_ids) - {r[0] for r in rows}
    if more:
        own = dict(db.execute(select(JobSkillRequirement.skill_id, JobSkillRequirement.weight).where(JobSkillRequirement.job_id == job.id)).all())
        extra = [(i, n, own.get(i, 1.0)) for i, n in db.execute(select(Skill.id, Skill.name).where(Skill.id.in_(more), Skill.is_active.is_(True)))]
        if len(extra) != len(more):
            raise HTTPException(422, "One of the added skills is no longer in the catalogue")
        rows += extra
    if not rows:
        raise HTTPException(422, "This job has no required skills. Edit the job opening and choose what candidates are assessed on.")
    if body.question_count < len(rows):
        raise HTTPException(422, f"Use at least {len(rows)} questions: one for each skill")
    return sorted(rows, key=lambda r: r[1].casefold())


def _people(db: Session, job: JobOpening, only: list[int] | None) -> dict[str, list[tuple[CandidateApplication, Candidate, str]]]:
    """Every applicant in one group: eligible, invited (their assessment is not finished), assessed, excluded, invalid."""
    out: dict[str, list] = {"eligible": [], "invited": [], "assessed": [], "excluded": [], "invalid": []}
    rows = db.execute(select(CandidateApplication, Candidate).join(Candidate, Candidate.id == CandidateApplication.candidate_id).where(
        CandidateApplication.job_id == job.id).order_by(CandidateApplication.id)).all()
    taken = set(db.scalars(select(func.lower(User.email)).join(Candidate, func.lower(User.email) == Candidate.email).where(
        Candidate.id.in_(select(CandidateApplication.candidate_id).where(CandidateApplication.job_id == job.id)), User.status != "candidate")))
    for app, cand in rows:
        if app.stage in ("rejected", "withdrawn", "closed", "hired"):
            group, why = "excluded", f"Application is {app.stage}"
        elif app.instance_id is not None or app.campaign_id is not None:
            done = app.stage in ("submitted", "evaluated", "shortlisted", "interview")
            group, why = ("assessed", "Already took an assessment for this job") if done else ("invited", "Already invited to an assessment")
        elif app.stage not in OPEN_STAGES:
            group, why = "excluded", f"Application is at “{app.stage}”"
        elif cand.email in taken:
            group, why = "invalid", "already has an employee account"
        elif not EMAIL.match(cand.email):
            group, why = "invalid", "the e-mail address is not valid"
        elif only is not None and app.id not in only:
            group, why = "excluded", "Not chosen"
        else:
            group, why = "eligible", ""
        out[group].append((app, cand, why))
    return out


def _eligible(people: dict) -> list[tuple[CandidateApplication, Candidate]]:
    if people["eligible"]:
        return [(a, c) for a, c, _ in people["eligible"]]
    if people["invalid"]:
        raise HTTPException(409, "None of these applicants can be invited: they already have employee accounts. "
                                 "Assess employees with an internal examination.")
    raise HTTPException(409, "Every applicant of this job already has an assessment (or there are no applicants yet). "
                             "Add candidates first.")


@dataclass
class Plan:
    skills: list[dict]    # {skill_id, skill, weight, count, difficulty, any_difficulty}
    blueprint: list[dict]
    shortage: list[dict]  # {skill, need, have, missing}
    pool: list[Question]


def _plan(db: Session, job: JobOpening, body: RecruitmentAssessmentIn, candidates: int) -> Plan:
    rows = _skills(db, job, body)
    per = weighted_split(body.question_count, [(i, w) for i, _, w in rows])
    papers = max(candidates, 1) if body.unique_papers else 1
    # The same list unique papers are built from: approved questions, copies and rewordings counted once.
    pool = [q for q in allocation.eligible_questions(db) if q.skill_id in per]
    plan = Plan([], [], [], pool)
    for sid, name, weight in rows:
        have = Counter(q.difficulty for q in pool if q.skill_id == sid)
        need, total = per[sid] * papers, sum(have.values())
        split, loose = difficulty_split(per[sid], have, papers)
        if total < need:
            plan.shortage.append({"skill_id": sid, "skill": name, "need": need, "have": total, "missing": need - total})
        plan.skills.append({"skill_id": sid, "skill": name, "weight": weight, "count": per[sid], "difficulty": split, "any_difficulty": loose})
        plan.blueprint += [{"skill_id": sid, "difficulty": d, "count": n} for d, n in split.items()]
        if loose:
            plan.blueprint.append({"skill_id": sid, "count": loose})
    return plan


def _shortage_text(plan: Plan, body: RecruitmentAssessmentIn, candidates: int) -> str:
    what = f"{candidates} {'different papers' if body.unique_papers else 'candidates'}"
    return (f"Not enough approved questions for {what}: " + "; ".join(f"{s['skill']} needs {s['need']} and has {s['have']}" for s in plan.shortage)
            + ". Add and approve more questions for these skills, or use fewer questions.")


def _opens(body: RecruitmentAssessmentIn, tz: str) -> datetime:
    """Local opening time. "Now" means the next minute, also when a large campaign gets there later than asked."""
    soon = clock.now().astimezone(ZoneInfo(tz)).replace(tzinfo=None, second=0, microsecond=0) + timedelta(minutes=1)
    return max(body.opens_at.replace(tzinfo=None), soon) if body.opens_at else soon


def _tz(db: Session, job: JobOpening) -> str:
    return getattr(db.get(Organization, job.organization_id), "timezone", None) or "UTC"


def _with_rule(db: Session, body: RecruitmentAssessmentIn) -> RecruitmentAssessmentIn:
    return body if body.unique_papers is not None else body.model_copy(update={"unique_papers": allocation.unique_by_default(db)})


def _refuse_past(db: Session, job: JobOpening, body: RecruitmentAssessmentIn) -> None:
    if body.opens_at and body.opens_at.replace(tzinfo=None, second=0, microsecond=0) < _opens(body.model_copy(update={"opens_at": None}), _tz(db, job)) - timedelta(minutes=1):
        raise HTTPException(422, "The opening time is in the past")
    if body.window_hours * 60 < body.duration_minutes:
        raise HTTPException(422, "The assessment must stay open at least as long as it lasts")


def preview(db: Session, cu: CurrentUser, job_id: int, body: RecruitmentAssessmentIn) -> dict:
    job, body = get_job_or_404(db, cu, job_id), _with_rule(db, body)
    _refuse_past(db, job, body)
    people = _people(db, job, body.application_ids)
    n = len(people["eligible"])
    plan = _plan(db, job, body, n)
    opens = _opens(body, _tz(db, job)).replace(tzinfo=ZoneInfo(_tz(db, job)))
    sample, used = [], set()
    names = {s["skill_id"]: s["skill"] for s in plan.skills}
    for r in plan.blueprint:
        fits = [q for q in plan.pool if q.id not in used and q.skill_id == r["skill_id"] and r.get("difficulty") in (None, q.difficulty)]
        for q in random.sample(fits, min(r["count"], len(fits))):
            used.add(q.id)
            sample.append(q)
    options: dict[int, list[str]] = {}
    for qid, text in db.execute(select(QuestionOption.question_id, QuestionOption.text).where(QuestionOption.question_id.in_(used)).order_by(QuestionOption.position)):
        options.setdefault(qid, []).append(text)
    return {"job": job.title, "skills": plan.skills, "questions": body.question_count, "marks": sum(q.marks for q in sample), "duration_minutes": body.duration_minutes,
            **{k: [{"application_id": a.id, "candidate": c.full_name, "email": c.email, "reason": why} for a, c, why in v] for k, v in people.items()},
            "ok": bool(n) and not plan.shortage, "shortage": plan.shortage,
            "message": _shortage_text(plan, body, n) if plan.shortage else None if n else "Nobody is eligible for this assessment",
            "opens_at": opens.isoformat(), "closes_at": (opens + timedelta(hours=body.window_hours)).isoformat(), "mode": body.mode,
            "unique_papers": body.unique_papers, "email_ready": can_send_email(db), "background": n >= campaigns.BACKGROUND_FROM,
            "sample": [{"title": q.title, "scenario": q.scenario, "skill": names[q.skill_id], "difficulty": q.difficulty, "marks": q.marks,
                        "options": options.get(q.id, [])} for q in sample]}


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
    tz = _tz(db, job)
    opens = _opens(body, tz)
    exams.publish(db, cu, exam_id)
    exams.create_schedule(db, cu, exam_id, ScheduleIn(frequency="once", timezone=tz, rule={
        "once_at": opens.strftime("%Y-%m-%dT%H:%M"), "window_minutes": body.window_hours * 60}))
    inst = db.scalar(select(AssessmentInstance).where(AssessmentInstance.assessment_id == exam_id)
                     .order_by(AssessmentInstance.opens_at))
    if inst is None:
        raise HTTPException(409, "The assessment could not be scheduled: the opening time is in the past")
    return inst


def _taken(db: Session, c: Campaign) -> list[tuple[CandidateApplication, Candidate]]:
    return [(a, k) for a, k in db.execute(select(CandidateApplication, Candidate).join(Candidate, Candidate.id == CandidateApplication.candidate_id)
                                          .where(CandidateApplication.campaign_id == c.id).order_by(CandidateApplication.id))]


def abandon(db: Session, c: Campaign) -> None:
    """Leave nothing half-made: no assessment, no new candidate accounts, and the candidates free for another one."""
    c.assessment_id = c.assessment_id or campaigns.leftover(db, c)
    if c.assessment_id:
        exams.discard_unscheduled(db, c.assessment_id)
        c.assessment_id = None
    new = set(c.params.get("new_user_ids") or [])
    for app, cand in _taken(db, c):
        app.campaign_id = None
        uid = cand.user_id
        if uid not in new or db.scalar(select(AssessmentAssignment.id).where(AssessmentAssignment.user_id == uid).limit(1)):
            continue  # had the account before, or is already assigned to a session that stays
        cand.user_id = None
        db.flush()
        db.query(UserRole).filter(UserRole.user_id == uid).delete()
        user = db.get(User, uid)
        if user is not None:
            db.delete(user)
    c.accounts = 0
    db.commit()


def _exam_body(c: Campaign, job: JobOpening, body: RecruitmentAssessmentIn, user_ids: list[int]) -> ExamIn:
    return ExamIn(
        name=c.name, description=f"Recruitment assessment for {job.title}.", kind="custom", mode=body.mode,
        targets={"candidate_user_ids": user_ids}, settings={
            "duration_minutes": body.duration_minutes, "pass_percentage": body.pass_percentage, "max_attempts": 1,
            "blueprint": c.params["blueprint"], "paper_mode": "unique" if body.unique_papers else "shared",
            "result_policy": "manual", "show_correct_answers": False, "reminders_minutes": [],
            "studio": {"recruitment_job_id": job.id, "campaign_id": c.id, "release_results": body.release_results, "skill_ids": sorted({r["skill_id"] for r in c.params["blueprint"]})}})


def advance(db: Session, c: Campaign, until: float, keep: list[dict] | None = None) -> bool:
    """Carry the campaign on from whatever exists, committing after each step, until it is finished (True) or the time
    is up. `keep` collects the sign-in details for the waiting screen; without it they are kept encrypted."""
    cu, job, body = campaigns.actor(db, c), db.get(JobOpening, c.job_id), RecruitmentAssessmentIn(**c.params["body"])
    people = _taken(db, c)
    if not people:
        raise HTTPException(409, "Every candidate of this assessment has left the process")
    c.total = len(people)
    waiting = [k for _, k in people if not k.user_id]
    while waiting:
        part, waiting = waiting[:CHUNK], waiting[CHUNK:]
        made = _give_accounts(db, job, part)
        c.params = {**c.params, "new_user_ids": [*(c.params.get("new_user_ids") or []), *made]}
        c.accounts = len(people) - len(waiting)
        campaigns.beat(db, c)
        if waiting and time.monotonic() >= until:
            return False
    c.accounts = len(people)
    if c.instance_id is None:
        c.assessment_id = c.assessment_id or campaigns.leftover(db, c)
        if c.assessment_id and (found := db.scalar(select(AssessmentInstance.id).where(AssessmentInstance.assessment_id == c.assessment_id))):
            c.instance_id = found  # stopped just after the session was made
        else:
            if c.assessment_id:
                exams.discard_unscheduled(db, c.assessment_id)
            c.assessment_id = exams.create_assessment(db, cu, _exam_body(c, job, body, [k.user_id for _, k in people]),
                                                      audit_extra={"recruitment_job_id": job.id})["id"]
            db.commit()
            c.instance_id = _publish(db, cu, job, c.assessment_id, body).id
        campaigns.beat(db, c)
    inst = db.get(AssessmentInstance, c.instance_id)
    c.assignments = db.scalar(select(func.count()).select_from(AssessmentAssignment).where(AssessmentAssignment.instance_id == inst.id))
    if body.unique_papers and allocation.missing_papers(db, inst):
        allocation.allocate(db, inst, cu.id)  # refused with the numbers when the bank shrank meanwhile
    c.papers = len(people) - (len(allocation.missing_papers(db, inst)) if body.unique_papers else 0)
    if c.assignments < len(people) or c.papers < len(people):
        raise RuntimeError(f"{c.assignments} assignments and {c.papers} papers for {len(people)} candidates")
    campaigns.beat(db, c)
    left = [(a, k) for a, k in people if a.instance_id is None]
    while left:  # at least one chunk every turn, however long the steps above took
        part, left = left[:CHUNK], left[CHUNK:]
        issued = [x for x in _invite(db, cu, inst, c.name, part) if not x["emailed"]]
        if keep is None:
            campaigns.keep_secrets(c, issued)
        c.credentials = len(people) - len(left)
        campaigns.beat(db, c)
        if keep is not None:
            keep += issued
        if left and time.monotonic() >= until:
            return False
    c.credentials = len(people)
    audit(db, cu.id, "recruitment.assessment.create", "job_opening", job.id,
          new={"assessment_id": c.assessment_id, "instance_id": inst.id, "candidates": len(people), "campaign_id": c.id})
    db.commit()
    return True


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
    get_job_or_404(db, cu, job_id)
    body = _with_rule(db, body)
    # Two people pressing at the same moment take turns: the second finds the candidates already taken.
    job = db.scalar(select(JobOpening).where(JobOpening.id == job_id).with_for_update().execution_options(populate_existing=True))
    _refuse_past(db, job, body)
    people = _people(db, job, body.application_ids)
    chosen = _eligible(people)
    plan = _plan(db, job, body, len(chosen))
    if plan.shortage:  # before anything is created
        err = HTTPException(409, _shortage_text(plan, body, len(chosen)))
        err.extra = {"shortage": plan.shortage}
        raise err
    background = len(chosen) >= campaigns.BACKGROUND_FROM
    c = campaigns.start(db, cu, "recruitment", body.name.strip(), {"body": body.model_dump(mode="json", exclude={"application_ids", "request_key"}),
                        "blueprint": plan.blueprint}, len(chosen), job.id, background)
    for app, _ in chosen:
        app.campaign_id = c.id
    db.commit()
    cid, count = c.id, len(chosen)
    out = {"campaign_id": cid, "candidates": count, "questions": body.question_count,
           "skipped": [{"candidate": k.full_name, "reason": why} for _, k, why in people["invalid"]],
           "blueprint": [{"skill": s["skill"], "count": s["count"]} for s in plan.skills]}
    if background:
        return {**out, "status": "queued"}
    kept: list[dict] = []
    try:
        advance(db, c, float("inf"), kept)
    except Exception:  # expected or not
        db.rollback()
        c = db.get(Campaign, cid)
        if c.instance_id is None:
            abandon(db, c)
            db.delete(c)
            db.commit()
            raise
        # The session exists and some may already be invited: the worker finishes the rest.
        campaigns.keep_secrets(c, kept)
        c.status, c.tries = "queued", 1
        db.commit()
        return {**out, "status": "queued"}
    campaigns.finish(db, c)
    return {**out, "status": "done", "assessment_id": c.assessment_id, "instance_id": c.instance_id,
            # Shown to the recruiter only when nothing could be e-mailed; there is no way to read them again later.
            **({"credentials": kept} if kept else {})}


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

"""Candidates, their applications and the hiring pipeline.

A candidate is not an employee: no user account and no employee profile is made here, so employee lists and counts
never include applicants. Adding candidates is repeatable: the same e-mail is one candidate, with at most one
application per job. Every move is recorded with who made it; nothing here hires or rejects by itself."""
import re
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import Candidate, CandidateApplication, CandidateInterview, CandidateReview, CandidateStageHistory, JobOpening, OnboardingRecord, User
from ...services.audit import audit
from ...utils.pagination import PageParams, envelope, fetch
from .common import NEXT, STAGES, get_application_or_404, get_job_or_404, job_scope, org_of, record_move, refuse_archived, sees_all
from .credentials import ACCESS, access_details, access_query, revoke
from .results import result_out, skill_names, sync_stages
from .schemas import CandidateIn, CandidatesIn, CheckIn, HireIn, ReviewIn, StageIn
from .scorecards import interviews, scorecard

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def add_candidates(db: Session, cu: CurrentUser, job_id: int, body: CandidatesIn) -> dict:
    """Add people to a job (typed in, or rows of an imported file). Repeating the request adds nobody twice."""
    job = get_job_or_404(db, cu, job_id)
    refuse_archived(job)
    cleaned: dict[str, CandidateIn] = {}
    for c in body.candidates:
        email = c.email.strip().lower()
        if not EMAIL.match(email):
            raise HTTPException(422, f"“{c.email}” is not an e-mail address")
        cleaned.setdefault(email, c)
    added = already = 0
    for email, c in cleaned.items():
        cand = db.scalar(select(Candidate).where(Candidate.organization_id == org_of(cu), Candidate.email == email))
        if cand is None:
            cand = Candidate(organization_id=org_of(cu), full_name=" ".join(c.full_name.split()), email=email,
                             phone=c.phone, experience=c.experience, created_by=cu.id)
            db.add(cand)
            db.flush()
        if db.scalar(select(CandidateApplication.id).where(CandidateApplication.candidate_id == cand.id,
                                                           CandidateApplication.job_id == job.id)):
            already += 1
            continue
        app = CandidateApplication(candidate_id=cand.id, job_id=job.id, stage="applied")
        db.add(app)
        db.flush()
        record_move(db, app, None, "applied", cu.id, None)
        added += 1
    if added:
        audit(db, cu.id, "recruitment.candidates.add", "job_opening", job.id, new={"added": added})
    db.commit()
    return {"added": added, "already": already}


def check_candidates(db: Session, cu: CurrentUser, job_id: int, body: CheckIn) -> dict:
    """For each row: new, known (applied for another job), on_job, employee, repeated in the file, or invalid."""
    job = get_job_or_404(db, cu, job_id)
    emails = [r.email.strip().lower() for r in body.candidates]
    known: dict[str, set[str]] = {}
    here: set[str] = set()
    staff: set[str] = set()
    wanted = sorted({e for e in emails if e})
    for k in range(0, len(wanted), 900):
        part = wanted[k:k + 900]
        for email, jid, title in db.execute(select(Candidate.email, JobOpening.id, JobOpening.title)
                                            .outerjoin(CandidateApplication, CandidateApplication.candidate_id == Candidate.id)
                                            .outerjoin(JobOpening, JobOpening.id == CandidateApplication.job_id)
                                            .where(Candidate.organization_id == org_of(cu), Candidate.email.in_(part))):
            known.setdefault(email, set()).update({title} if title else ())
            if jid == job.id:
                here.add(email)
        staff |= set(db.scalars(select(func.lower(User.email)).where(func.lower(User.email).in_(part), User.status != "candidate")))
    seen: set[str] = set()
    rows = []
    for r, email in zip(body.candidates, emails):
        note = None
        if not EMAIL.match(email) or len(email) > 255:
            status, note = "invalid", "The e-mail address is not valid" if email else "No e-mail address"
        elif not r.full_name.strip() or len(r.full_name) > 200:
            status, note = "invalid", "The name is missing or too long"
        elif email in seen:
            status, note = "repeated", "Same e-mail as an earlier row"
        elif email in staff:
            status, note = "employee", "Already has an employee account; assess employees with an internal examination"
        elif email in here:
            status, note = "on_job", "Already on this job"
        elif email in known:
            status = "known"
            note = f"Applied for {', '.join(sorted(known[email]))}" if known[email] else "Already a candidate"
        else:
            status = "new"
        seen.add(email)
        rows.append({"full_name": r.full_name, "email": r.email, "status": status, "note": note})
    return {"rows": rows, "ready": sum(r["status"] in ("new", "known") for r in rows)}


def find_candidates(db: Session, cu: CurrentUser, q: str, not_on_job: int | None) -> list[dict]:
    term = f"%{q.strip().lower()}%"
    stmt = select(Candidate).where(Candidate.organization_id == org_of(cu),
                                   or_(func.lower(Candidate.full_name).like(term), func.lower(Candidate.email).like(term)))
    if not_on_job:
        stmt = stmt.where(Candidate.id.not_in(select(CandidateApplication.candidate_id).where(CandidateApplication.job_id == not_on_job)))
    return [{"id": c.id, "full_name": c.full_name, "email": c.email, "phone": c.phone}
            for c in db.scalars(stmt.order_by(Candidate.full_name, Candidate.id).limit(20))]


def _app_row(app: CandidateApplication, cand: Candidate, job: JobOpening) -> dict:
    return {"id": app.id, "candidate_id": cand.id, "candidate": cand.full_name, "email": cand.email, "phone": cand.phone,
            "experience": cand.experience, "job_id": job.id, "job": job.title, "stage": app.stage,
            "next_stages": sorted(NEXT.get(app.stage, ())),
            "applied_at": app.created_at.isoformat() if app.created_at else None}


def list_applications(db: Session, cu: CurrentUser, job_id: int | None, stage: str | None, q: str | None,
                      page: int | None, page_size: int | None, access: str | None = None, instance_id: int | None = None) -> dict | list:
    stmt = (select(CandidateApplication).join(JobOpening, JobOpening.id == CandidateApplication.job_id)
            .join(Candidate, Candidate.id == CandidateApplication.candidate_id)
            .where(*job_scope(cu)))
    if job_id:
        stmt = stmt.where(CandidateApplication.job_id == job_id)
    if instance_id:
        stmt = stmt.where(CandidateApplication.instance_id == instance_id)
    if access:
        given = access_query()
        stmt = stmt.join(given, given.c.application_id == CandidateApplication.id)
        if access != "any":
            stmt = stmt.where(given.c.state == access)
    if stage:
        stmt = stmt.where(CandidateApplication.stage.in_(stage.split(",")))
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(Candidate.full_name).like(term), func.lower(Candidate.email).like(term)))
    p = PageParams(page, page_size, cap=200)
    items, total = fetch(db, stmt.order_by(CandidateApplication.created_at.desc(), CandidateApplication.id.desc()), p)
    cands = {c.id: c for c in db.scalars(select(Candidate).where(Candidate.id.in_([a.candidate_id for a in items])))} if items else {}
    jobs = {j.id: j for j in db.scalars(select(JobOpening).where(JobOpening.id.in_([a.job_id for a in items])))} if items else {}
    prog = sync_stages(db, items)
    access = access_details(db, [a.id for a in items])
    out = [{**_app_row(a, cands[a.candidate_id], jobs[a.job_id]), "has_assessment": bool(a.instance_id),
            "instance_id": a.instance_id, "access_status": (access.get(a.id) or {}).get("status"), "access": access.get(a.id),
            "assessment_status": (prog.get(a.id) or {}).get("status")} for a in items]
    return envelope(out, total, p) if p.paged else out


def get_application(db: Session, cu: CurrentUser, app_id: int) -> dict:
    app, job = get_application_or_404(db, cu, app_id)
    prog = sync_stages(db, [app]).get(app.id) or {}
    cand = db.get(Candidate, app.candidate_id)
    moves = list(db.scalars(select(CandidateStageHistory).where(
        CandidateStageHistory.application_id == app.id).order_by(CandidateStageHistory.id)))
    written = list(db.scalars(select(CandidateReview).where(
        CandidateReview.application_id == app.id).order_by(CandidateReview.id.desc())))
    who = {h.actor_id for h in moves} | {r.reviewer_id for r in written}
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(who - {None}))).all())
    history = [{"from_stage": h.from_stage, "to_stage": h.to_stage, "actor": names.get(h.actor_id), "note": h.note,
                "at": h.at.isoformat()} for h in moves]
    reviews = [{"id": r.id, "reviewer": names.get(r.reviewer_id), "recommendation": r.recommendation, "comment": r.comment,
                "about": r.about, "interview_id": r.interview_id, "at": r.created_at.isoformat() if r.created_at else None} for r in written]
    result = result_out(prog.get("result"), skill_names(db))
    given = access_details(db, [app.id]).get(app.id)
    from .resumes import for_application  # local: resumes adds candidates through this module
    return {**_app_row(app, cand, job), "resume": for_application(db, app), "scorecard": scorecard(db, app, job, result), "interviews": interviews(db, app.id), "history": history, "reviews": reviews, "has_assessment": bool(app.instance_id),
            "instance_id": app.instance_id, "assessment_status": prog.get("status"), "attempt_id": prog.get("attempt_id"),
            "access_status": (given or {}).get("status"), "access": given, "result": result,
            "employee_record": db.scalar(select(OnboardingRecord.id).where(OnboardingRecord.application_id == app.id).limit(1))}


def move(db: Session, cu: CurrentUser, app_id: int, body: StageIn) -> dict:
    if body.stage not in STAGES:
        raise HTTPException(422, f"Unknown stage. Choose one of: {', '.join(STAGES)}")
    app, job = get_application_or_404(db, cu, app_id)
    if body.stage == app.stage:
        return get_application(db, cu, app_id)  # repeating the same move changes nothing
    if body.stage not in NEXT[app.stage]:
        allowed = ", ".join(sorted(NEXT[app.stage])) or "nothing (this stage is final)"
        raise HTTPException(409, f"An application at “{app.stage}” cannot move to “{body.stage}”. Next: {allowed}")
    old, app.stage = app.stage, body.stage
    if not NEXT[body.stage] and body.stage != "hired":
        revoke(db, app)  # left the process: their sign-in details stop working
        if app.instance_id is None:
            app.campaign_id = None  # a campaign still being made leaves them out
    record_move(db, app, old, body.stage, cu.id, body.note)
    audit(db, cu.id, "recruitment.application.stage", "candidate_application", app.id, {"stage": old}, {"stage": body.stage})
    db.commit()
    return get_application(db, cu, app_id)


def to_employee(db: Session, cu: CurrentUser, app_id: int, body: HireIn) -> dict:
    """HR turns a hired candidate into a new employee: a draft under People & Onboarding, with the job's department and
    designation. Nothing of the recruitment record moves or disappears, and the candidate account can no longer sign in."""
    app, job = get_application_or_404(db, cu, app_id)
    if app.stage != "hired":
        raise HTTPException(409, "Only a hired candidate can become an employee. Move the application to Hired first.")
    if db.scalar(select(OnboardingRecord.id).where(OnboardingRecord.application_id == app.id)):
        raise HTTPException(409, "This candidate is already under People & Onboarding")
    cand = db.get(Candidate, app.candidate_id)
    for other in db.scalars(select(CandidateApplication).where(CandidateApplication.candidate_id == cand.id)):
        revoke(db, other)
    account = db.get(User, cand.user_id) if cand.user_id else None
    if account is not None and account.status == "candidate":
        account.token_version = (account.token_version or 0) + 1
        account.email = f"candidate-{account.id}@hired.invalid"  # the address is free for the employee account; the candidate record keeps it
    r = OnboardingRecord(organization_id=job.organization_id, full_name=cand.full_name, email=body.email, employee_code=(body.employee_code or "").strip() or None,
                         phone=(cand.phone or "")[:32] or None, department_id=job.department_id, designation_id=job.designation_id, joining_date=body.joining_date,
                         status="draft", note=f"Hired through recruitment: {job.title}", application_id=app.id, created_by=cu.id)
    db.add(r)
    db.flush()
    audit(db, cu.id, "recruitment.hire.to_employee", "candidate_application", app.id, new={"onboarding_record_id": r.id})
    db.commit()
    return {"onboarding_record_id": r.id}


def add_review(db: Session, cu: CurrentUser, app_id: int, body: ReviewIn) -> dict:
    if not body.recommendation and not (body.comment or "").strip():
        raise HTTPException(422, "Write a comment or choose a recommendation")
    app, _ = get_application_or_404(db, cu, app_id)
    if not NEXT[app.stage]:  # hired, rejected or closed: the record is finished
        raise HTTPException(409, f"This application is {app.stage}; reviews can no longer be added")
    if body.about == "exam" and (sync_stages(db, [app]).get(app.id) or {}).get("status") not in ("submitted", "evaluated"):
        raise HTTPException(409, "A remark on the examination can be added once the candidate has handed it in")
    if body.about == "interview":
        if body.interview_id is None:
            raise HTTPException(422, "Choose the interview this remark is about")
        held = db.get(CandidateInterview, body.interview_id)
        if held is None or held.application_id != app.id:
            raise HTTPException(404, "Interview not found")
        if held.status != "completed":
            raise HTTPException(409, "A remark on an interview can be added once it is marked as completed")
    r = CandidateReview(application_id=app.id, reviewer_id=cu.id, recommendation=body.recommendation,
                        comment=(body.comment or "").strip() or None, about=body.about,
                        interview_id=body.interview_id if body.about == "interview" else None)
    db.add(r)
    audit(db, cu.id, "recruitment.application.review", "candidate_application", app.id, new={"recommendation": body.recommendation, "about": body.about})
    db.commit()
    return {"id": r.id}


def dashboard(db: Session, cu: CurrentUser) -> dict:
    scope = job_scope(cu)
    sync_stages(db, list(db.scalars(select(CandidateApplication).join(JobOpening, JobOpening.id == CandidateApplication.job_id).where(
        *scope, CandidateApplication.instance_id.is_not(None),
        CandidateApplication.stage.in_(("invited", "assessment_pending", "in_progress", "submitted"))))))
    jobs = dict(db.execute(select(JobOpening.status, func.count()).where(*scope, JobOpening.status != "archived").group_by(JobOpening.status)).all())
    stages = dict(db.execute(select(CandidateApplication.stage, func.count())
                             .join(JobOpening, JobOpening.id == CandidateApplication.job_id)
                             .where(*scope).group_by(CandidateApplication.stage)).all())
    by_job = [{"job_id": j, "job": t, "applications": n} for j, t, n in db.execute(
        select(JobOpening.id, JobOpening.title, func.count(CandidateApplication.id))
        .outerjoin(CandidateApplication, CandidateApplication.job_id == JobOpening.id)
        .where(*scope, JobOpening.status == "open")
        .group_by(JobOpening.id, JobOpening.title).order_by(func.count(CandidateApplication.id).desc()).limit(10))]
    candidates = db.scalar(select(func.count(func.distinct(CandidateApplication.candidate_id)))
                           .join(JobOpening, JobOpening.id == CandidateApplication.job_id).where(*scope)) or 0
    if sees_all(cu):  # a recruiter also counts people not yet attached to a job
        candidates = db.scalar(select(func.count()).select_from(Candidate).where(Candidate.organization_id == org_of(cu))) or 0
    recent = db.scalar(select(func.count()).select_from(CandidateApplication).join(JobOpening, JobOpening.id == CandidateApplication.job_id)
                       .where(*scope, CandidateApplication.created_at >= clock.now() - timedelta(days=7))) or 0
    planned = db.scalar(select(func.count()).select_from(CandidateInterview).join(
        CandidateApplication, CandidateApplication.id == CandidateInterview.application_id).join(JobOpening, JobOpening.id == CandidateApplication.job_id)
        .where(*scope, CandidateInterview.status == "scheduled")) or 0
    given = access_query()
    states = dict(db.execute(select(given.c.state, func.count()).join(CandidateApplication, CandidateApplication.id == given.c.application_id)
                             .join(JobOpening, JobOpening.id == CandidateApplication.job_id).where(*scope).group_by(given.c.state)).all())
    return {"invitations": {**{k: states.get(k, 0) for k in ACCESS}, "generated": sum(states.values())},
            "new_applications": recent, "interviews_scheduled": planned, "jobs": sum(jobs.values()), "open_jobs": jobs.get("open", 0), "candidates": candidates,
            "applications": sum(stages.values()), "stages": {s: stages.get(s, 0) for s in STAGES}, "by_job": by_job}

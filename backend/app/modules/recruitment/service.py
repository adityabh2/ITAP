"""Recruitment: job openings, candidates, applications and the pipeline.

Everything is limited to the caller's organisation. A candidate is not an employee: no user account and no employee
profile is made here, so employee lists and counts never include applicants. Job skills are rows of the existing
skill catalogue. Adding candidates is repeatable: the same e-mail is one candidate, and one candidate has at most one
application per job. Every pipeline move is recorded with who made it; nothing here hires or rejects by itself."""
import re

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import (Candidate, CandidateApplication, CandidateReview, CandidateStageHistory, Department, Designation,
                       JobOpening, JobSkillRequirement, Skill, User)
from ...services.audit import audit
from ...utils.pagination import PageParams, envelope, fetch

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
STAGES = ("applied", "invited", "assessment_pending", "in_progress", "submitted", "evaluated", "shortlisted",
          "rejected", "interview", "hired", "closed")
# Where an application may go next. Hired, rejected and closed are final.
NEXT = {
    "applied": {"invited", "assessment_pending", "shortlisted", "rejected", "closed"},
    "invited": {"assessment_pending", "in_progress", "rejected", "closed"},
    "assessment_pending": {"in_progress", "submitted", "rejected", "closed"},
    "in_progress": {"submitted", "rejected", "closed"},
    "submitted": {"evaluated", "rejected", "closed"},
    "evaluated": {"shortlisted", "rejected", "closed"},
    "shortlisted": {"interview", "rejected", "closed"},
    "interview": {"hired", "rejected", "closed"},
    "hired": set(), "rejected": set(), "closed": set(),
}


class JobSkillIn(BaseModel):
    skill_id: int
    importance: str = Field("required", pattern="^(required|preferred)$")
    weight: float = Field(1.0, gt=0, le=100)


class JobIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    department_id: int | None = None
    designation_id: int | None = None
    description: str | None = None
    location: str | None = Field(None, max_length=150)
    experience: str | None = Field(None, max_length=100)
    employment_type: str | None = Field(None, max_length=40)
    openings: int = Field(1, ge=1, le=1000)
    closes_on: str | None = None  # YYYY-MM-DD
    hiring_manager_id: int | None = None
    status: str = Field("open", pattern="^(draft|open|closed)$")
    skills: list[JobSkillIn] = Field(default_factory=list, max_length=100)


class CandidateIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=255)
    phone: str | None = Field(None, max_length=40)
    experience: str | None = Field(None, max_length=200)


class CandidatesIn(BaseModel):
    candidates: list[CandidateIn] = Field(min_length=1, max_length=500)


class StageIn(BaseModel):
    stage: str
    note: str | None = Field(None, max_length=2000)


class ReviewIn(BaseModel):
    recommendation: str | None = Field(None, pattern="^(hire|hold|reject)$")
    comment: str | None = Field(None, max_length=4000)


def _org(cu: CurrentUser) -> int:
    return cu.user.organization_id


def sees_all(cu: CurrentUser) -> bool:
    """Recruiters see every job. Someone who can only review (a hiring manager) sees the jobs they are the hiring
    manager of, and nothing else."""
    return cu.has("recruitment.manage")


def _job_scope(cu: CurrentUser):
    """SQL conditions limiting job openings to what the caller may see."""
    conds = [JobOpening.organization_id == _org(cu)]
    if not sees_all(cu):
        conds.append(JobOpening.hiring_manager_id == cu.id)
    return conds


def _job(db: Session, cu: CurrentUser, job_id: int) -> JobOpening:
    job = db.get(JobOpening, job_id)
    if job is None or job.organization_id != _org(cu) or (not sees_all(cu) and job.hiring_manager_id != cu.id):
        raise HTTPException(404, "Job opening not found")
    return job


def _application(db: Session, cu: CurrentUser, app_id: int) -> tuple[CandidateApplication, JobOpening]:
    app = db.get(CandidateApplication, app_id)
    job = db.get(JobOpening, app.job_id) if app else None
    if (app is None or job is None or job.organization_id != _org(cu)
            or (not sees_all(cu) and job.hiring_manager_id != cu.id)):
        raise HTTPException(404, "Application not found")
    return app, job


def _in_org(db: Session, cu: CurrentUser, model, obj_id: int | None, label: str) -> None:
    if obj_id is None:
        return
    obj = db.get(model, obj_id)
    if obj is None or getattr(obj, "organization_id", _org(cu)) != _org(cu):
        raise HTTPException(404, f"{label} not found")


def job_out(db: Session, job: JobOpening) -> dict:
    names = dict(db.execute(select(Skill.id, Skill.name)).all())
    skills = [{"skill_id": r.skill_id, "skill": names.get(r.skill_id), "importance": r.importance, "weight": r.weight}
              for r in db.scalars(select(JobSkillRequirement).where(JobSkillRequirement.job_id == job.id))]
    dept = db.get(Department, job.department_id) if job.department_id else None
    desig = db.get(Designation, job.designation_id) if job.designation_id else None
    manager = db.get(User, job.hiring_manager_id) if job.hiring_manager_id else None
    stages = dict(db.execute(select(CandidateApplication.stage, func.count()).where(CandidateApplication.job_id == job.id)
                             .group_by(CandidateApplication.stage)).all())
    return {"id": job.id, "title": job.title, "status": job.status, "department_id": job.department_id,
            "department": dept.name if dept else None, "designation_id": job.designation_id,
            "designation": desig.name if desig else None, "description": job.description, "location": job.location,
            "experience": job.experience, "employment_type": job.employment_type, "openings": job.openings,
            "closes_on": job.closes_on.isoformat() if job.closes_on else None,
            "hiring_manager_id": job.hiring_manager_id, "hiring_manager": manager.full_name if manager else None,
            "skills": sorted(skills, key=lambda s: (s["importance"] != "required", (s["skill"] or "").casefold())),
            "applications": sum(stages.values()), "stages": stages,
            "created_at": job.created_at.isoformat() if job.created_at else None}


def _set_fields(db: Session, cu: CurrentUser, job: JobOpening, body: JobIn) -> None:
    from datetime import date
    _in_org(db, cu, Department, body.department_id, "Department")
    _in_org(db, cu, Designation, body.designation_id, "Designation")
    _in_org(db, cu, User, body.hiring_manager_id, "Hiring manager")
    if body.hiring_manager_id is not None:
        from ...core.security import current_user_for
        manager = db.get(User, body.hiring_manager_id)
        if manager.status != "active" or not current_user_for(db, manager).has("recruitment.review"):
            raise HTTPException(422, "The hiring manager must be an active person who can review candidates "
                                     "(give them the Hiring Manager or Recruiter role first)")
    ids = [s.skill_id for s in body.skills]
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "Each skill can only appear once in a job opening")
    found = set(db.scalars(select(Skill.id).where(Skill.id.in_(ids)))) if ids else set()
    if found != set(ids):
        raise HTTPException(404, "Skill not found: choose skills from the catalogue")
    try:
        closes = date.fromisoformat(body.closes_on) if body.closes_on else None
    except ValueError:
        raise HTTPException(422, "The closing date must look like 2026-12-31") from None
    for k in ("title", "department_id", "designation_id", "description", "location", "experience", "employment_type",
              "openings", "hiring_manager_id", "status"):
        setattr(job, k, getattr(body, k))
    job.title, job.closes_on = body.title.strip(), closes
    db.flush()
    db.query(JobSkillRequirement).filter(JobSkillRequirement.job_id == job.id).delete()
    for s in body.skills:
        db.add(JobSkillRequirement(job_id=job.id, skill_id=s.skill_id, importance=s.importance, weight=s.weight))


def create_job(db: Session, cu: CurrentUser, body: JobIn) -> dict:
    job = JobOpening(organization_id=_org(cu), title=body.title, created_by=cu.id)
    db.add(job)
    _set_fields(db, cu, job, body)
    audit(db, cu.id, "recruitment.job.create", "job_opening", job.id, new={"title": job.title, "skills": len(body.skills)})
    db.commit()
    return job_out(db, job)


def update_job(db: Session, cu: CurrentUser, job_id: int, body: JobIn) -> dict:
    job = _job(db, cu, job_id)
    _set_fields(db, cu, job, body)
    audit(db, cu.id, "recruitment.job.update", "job_opening", job.id, new={"title": job.title, "status": job.status})
    db.commit()
    return job_out(db, job)


def list_jobs(db: Session, cu: CurrentUser, status: str | None, q: str | None) -> list[dict]:
    stmt = select(JobOpening).where(*_job_scope(cu))
    if status:
        stmt = stmt.where(JobOpening.status == status)
    if q and q.strip():
        stmt = stmt.where(func.lower(JobOpening.title).like(f"%{q.strip().lower()}%"))
    return [job_out(db, j) for j in db.scalars(stmt.order_by(JobOpening.created_at.desc(), JobOpening.id.desc()))]


def get_job(db: Session, cu: CurrentUser, job_id: int) -> dict:
    return job_out(db, _job(db, cu, job_id))


def _history(db: Session, app: CandidateApplication, frm: str | None, to: str, actor_id: int | None, note: str | None) -> None:
    db.add(CandidateStageHistory(application_id=app.id, from_stage=frm, to_stage=to, actor_id=actor_id, note=note,
                                 at=clock.now()))


def add_candidates(db: Session, cu: CurrentUser, job_id: int, body: CandidatesIn) -> dict:
    """Add people to a job (typed in, or rows of an imported file). Repeating the request adds nobody twice."""
    job = _job(db, cu, job_id)
    cleaned: dict[str, CandidateIn] = {}
    for c in body.candidates:
        email = c.email.strip().lower()
        if not EMAIL.match(email):
            raise HTTPException(422, f"“{c.email}” is not an e-mail address")
        cleaned.setdefault(email, c)
    added = already = 0
    for email, c in cleaned.items():
        cand = db.scalar(select(Candidate).where(Candidate.organization_id == _org(cu), Candidate.email == email))
        if cand is None:
            cand = Candidate(organization_id=_org(cu), full_name=" ".join(c.full_name.split()), email=email,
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
        _history(db, app, None, "applied", cu.id, None)
        added += 1
    if added:
        audit(db, cu.id, "recruitment.candidates.add", "job_opening", job.id, new={"added": added})
    db.commit()
    return {"added": added, "already": already}


def _app_row(app: CandidateApplication, cand: Candidate, job: JobOpening) -> dict:
    return {"id": app.id, "candidate_id": cand.id, "candidate": cand.full_name, "email": cand.email, "phone": cand.phone,
            "experience": cand.experience, "job_id": job.id, "job": job.title, "stage": app.stage,
            "next_stages": sorted(NEXT.get(app.stage, ())),
            "applied_at": app.created_at.isoformat() if app.created_at else None}


def list_applications(db: Session, cu: CurrentUser, job_id: int | None, stage: str | None, q: str | None,
                      page: int | None, page_size: int | None) -> dict | list:
    stmt = (select(CandidateApplication).join(JobOpening, JobOpening.id == CandidateApplication.job_id)
            .join(Candidate, Candidate.id == CandidateApplication.candidate_id)
            .where(*_job_scope(cu)))
    if job_id:
        stmt = stmt.where(CandidateApplication.job_id == job_id)
    if stage:
        stmt = stmt.where(CandidateApplication.stage.in_(stage.split(",")))
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(Candidate.full_name).like(term), func.lower(Candidate.email).like(term)))
    p = PageParams(page, page_size, cap=200)
    items, total = fetch(db, stmt.order_by(CandidateApplication.created_at.desc(), CandidateApplication.id.desc()), p)
    cands = {c.id: c for c in db.scalars(select(Candidate).where(Candidate.id.in_([a.candidate_id for a in items])))} if items else {}
    jobs = {j.id: j for j in db.scalars(select(JobOpening).where(JobOpening.id.in_([a.job_id for a in items])))} if items else {}
    from .assessment import sync_stages
    prog = sync_stages(db, items)
    out = [{**_app_row(a, cands[a.candidate_id], jobs[a.job_id]), "has_assessment": bool(a.instance_id),
            "assessment_status": (prog.get(a.id) or {}).get("status")} for a in items]
    return envelope(out, total, p) if p.paged else out


def get_application(db: Session, cu: CurrentUser, app_id: int) -> dict:
    from .assessment import result_out, sync_stages
    app, job = _application(db, cu, app_id)
    prog = sync_stages(db, [app]).get(app.id) or {}
    cand = db.get(Candidate, app.candidate_id)
    names = dict(db.execute(select(User.id, User.full_name)).all())
    history = [{"from_stage": h.from_stage, "to_stage": h.to_stage, "actor": names.get(h.actor_id), "note": h.note,
                "at": h.at.isoformat()} for h in db.scalars(select(CandidateStageHistory).where(
                    CandidateStageHistory.application_id == app.id).order_by(CandidateStageHistory.id))]
    reviews = [{"id": r.id, "reviewer": names.get(r.reviewer_id), "recommendation": r.recommendation, "comment": r.comment,
                "at": r.created_at.isoformat() if r.created_at else None} for r in db.scalars(select(CandidateReview).where(
                    CandidateReview.application_id == app.id).order_by(CandidateReview.id.desc()))]
    return {**_app_row(app, cand, job), "history": history, "reviews": reviews, "has_assessment": bool(app.instance_id),
            "instance_id": app.instance_id, "assessment_status": prog.get("status"), "attempt_id": prog.get("attempt_id"),
            "result": result_out(db, prog.get("result"))}


def move(db: Session, cu: CurrentUser, app_id: int, body: StageIn) -> dict:
    if body.stage not in STAGES:
        raise HTTPException(422, f"Unknown stage. Choose one of: {', '.join(STAGES)}")
    app, job = _application(db, cu, app_id)
    if body.stage == app.stage:
        return get_application(db, cu, app_id)  # repeating the same move changes nothing
    if body.stage not in NEXT[app.stage]:
        allowed = ", ".join(sorted(NEXT[app.stage])) or "nothing (this stage is final)"
        raise HTTPException(409, f"An application at “{app.stage}” cannot move to “{body.stage}”. Next: {allowed}")
    old, app.stage = app.stage, body.stage
    _history(db, app, old, body.stage, cu.id, body.note)
    audit(db, cu.id, "recruitment.application.stage", "candidate_application", app.id, {"stage": old}, {"stage": body.stage})
    db.commit()
    return get_application(db, cu, app_id)


def add_review(db: Session, cu: CurrentUser, app_id: int, body: ReviewIn) -> dict:
    if not body.recommendation and not (body.comment or "").strip():
        raise HTTPException(422, "Write a comment or choose a recommendation")
    app, _ = _application(db, cu, app_id)
    if not NEXT[app.stage]:  # hired, rejected or closed: the record is finished
        raise HTTPException(409, f"This application is {app.stage}; reviews can no longer be added")
    r = CandidateReview(application_id=app.id, reviewer_id=cu.id, recommendation=body.recommendation,
                        comment=(body.comment or "").strip() or None)
    db.add(r)
    audit(db, cu.id, "recruitment.application.review", "candidate_application", app.id, new={"recommendation": body.recommendation})
    db.commit()
    return {"id": r.id}


def skill_defaults(db: Session, cu: CurrentUser, department_id: int | None, designation_id: int | None) -> list[dict]:
    """The skills a job would normally need: what its department and designation already require. A suggestion for
    the recruiter to adjust; each skill once, the designation's entry winning."""
    from ...models import DepartmentCompetency, DesignationCompetency
    _in_org(db, cu, Department, department_id, "Department")
    _in_org(db, cu, Designation, designation_id, "Designation")
    found: dict[int, str] = {}
    if department_id:
        for sid in db.scalars(select(DepartmentCompetency.skill_id).where(DepartmentCompetency.department_id == department_id)):
            found[sid] = "department"
    if designation_id:
        for sid in db.scalars(select(DesignationCompetency.skill_id).where(DesignationCompetency.designation_id == designation_id)):
            found[sid] = "designation"
    if not found:
        return []
    names = dict(db.execute(select(Skill.id, Skill.name).where(Skill.id.in_(found), Skill.is_active.is_(True))).all())
    return sorted(({"skill_id": sid, "skill": names[sid], "source": src} for sid, src in found.items() if sid in names),
                  key=lambda x: x["skill"].casefold())


def dashboard(db: Session, cu: CurrentUser) -> dict:
    scope = _job_scope(cu)
    from .assessment import sync_stages
    sync_stages(db, list(db.scalars(select(CandidateApplication).join(JobOpening, JobOpening.id == CandidateApplication.job_id).where(
        *scope, CandidateApplication.instance_id.is_not(None),
        CandidateApplication.stage.in_(("invited", "assessment_pending", "in_progress", "submitted"))))))
    jobs = dict(db.execute(select(JobOpening.status, func.count()).where(*scope).group_by(JobOpening.status)).all())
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
        candidates = db.scalar(select(func.count()).select_from(Candidate).where(Candidate.organization_id == _org(cu))) or 0
    return {"jobs": sum(jobs.values()), "open_jobs": jobs.get("open", 0), "candidates": candidates,
            "applications": sum(stages.values()), "stages": {s: stages.get(s, 0) for s in STAGES}, "by_job": by_job}

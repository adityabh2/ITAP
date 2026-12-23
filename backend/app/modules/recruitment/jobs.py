"""Job openings and the skills they ask for. The skills are rows of the existing catalogue, never copies."""
from datetime import date

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core.security import CurrentUser, current_user_for
from ...models import (CandidateApplication, Department, DepartmentCompetency, Designation, DesignationCompetency,
                       JobOpening, JobSkillRequirement, Permission, RolePermission, Skill, User, UserRole)
from ...services.audit import audit
from .common import ensure_in_org, get_job_or_404, job_scope, org_of
from .schemas import JobIn


def _names(db: Session, model, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    label = model.full_name if model is User else model.name
    return dict(db.execute(select(model.id, label).where(model.id.in_(ids))).all()) if ids else {}


def jobs_out(db: Session, jobs: list[JobOpening]) -> list[dict]:
    """Job openings with their skills and applications per stage, in a fixed number of statements."""
    ids = [j.id for j in jobs]
    if not ids:
        return []
    wanted = list(db.scalars(select(JobSkillRequirement).where(JobSkillRequirement.job_id.in_(ids))))
    skill_names = _names(db, Skill, (r.skill_id for r in wanted))
    departments = _names(db, Department, (j.department_id for j in jobs))
    designations = _names(db, Designation, (j.designation_id for j in jobs))
    managers = _names(db, User, (j.hiring_manager_id for j in jobs))
    skills: dict[int, list[dict]] = {}
    for r in wanted:
        skills.setdefault(r.job_id, []).append({"skill_id": r.skill_id, "skill": skill_names.get(r.skill_id),
                                                "importance": r.importance, "weight": r.weight})
    stages: dict[int, dict[str, int]] = {}
    for job_id, stage, n in db.execute(select(CandidateApplication.job_id, CandidateApplication.stage, func.count()).where(
            CandidateApplication.job_id.in_(ids)).group_by(CandidateApplication.job_id, CandidateApplication.stage)):
        stages.setdefault(job_id, {})[stage] = n
    return [{"id": j.id, "title": j.title, "status": j.status, "department_id": j.department_id,
             "department": departments.get(j.department_id), "designation_id": j.designation_id,
             "designation": designations.get(j.designation_id), "description": j.description, "location": j.location,
             "experience": j.experience, "employment_type": j.employment_type, "openings": j.openings,
             "closes_on": j.closes_on.isoformat() if j.closes_on else None,
             "hiring_manager_id": j.hiring_manager_id, "hiring_manager": managers.get(j.hiring_manager_id),
             "skills": sorted(skills.get(j.id, []), key=lambda s: (s["importance"] != "required", (s["skill"] or "").casefold())),
             "applications": sum(stages.get(j.id, {}).values()), "stages": stages.get(j.id, {}),
             "created_at": j.created_at.isoformat() if j.created_at else None} for j in jobs]


def job_out(db: Session, job: JobOpening) -> dict:
    return jobs_out(db, [job])[0]


def _set_fields(db: Session, cu: CurrentUser, job: JobOpening, body: JobIn) -> None:
    ensure_in_org(db, cu, Department, body.department_id, "Department")
    ensure_in_org(db, cu, Designation, body.designation_id, "Designation")
    ensure_in_org(db, cu, User, body.hiring_manager_id, "Hiring manager")
    if body.hiring_manager_id is not None:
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


def hiring_managers(db: Session, cu: CurrentUser) -> list[dict]:
    rows = db.execute(select(User.id, User.full_name, User.email).where(
        User.organization_id == org_of(cu), User.status == "active", User.id.in_(
            select(UserRole.user_id).join(RolePermission, RolePermission.role_id == UserRole.role_id)
            .join(Permission, Permission.id == RolePermission.permission_id).where(Permission.code == "recruitment.review")))
        .order_by(User.full_name, User.id))
    return [{"id": i, "full_name": n, "email": e} for i, n, e in rows]


def create_job(db: Session, cu: CurrentUser, body: JobIn) -> dict:
    job = JobOpening(organization_id=org_of(cu), title=body.title, created_by=cu.id)
    db.add(job)
    _set_fields(db, cu, job, body)
    audit(db, cu.id, "recruitment.job.create", "job_opening", job.id, new={"title": job.title, "skills": len(body.skills)})
    db.commit()
    return job_out(db, job)


def update_job(db: Session, cu: CurrentUser, job_id: int, body: JobIn) -> dict:
    job = get_job_or_404(db, cu, job_id)
    _set_fields(db, cu, job, body)
    audit(db, cu.id, "recruitment.job.update", "job_opening", job.id, new={"title": job.title, "status": job.status})
    db.commit()
    return job_out(db, job)


def list_jobs(db: Session, cu: CurrentUser, status: str | None, q: str | None) -> list[dict]:
    stmt = select(JobOpening).where(*job_scope(cu))
    if status:
        stmt = stmt.where(JobOpening.status == status)
    if q and q.strip():
        stmt = stmt.where(func.lower(JobOpening.title).like(f"%{q.strip().lower()}%"))
    return jobs_out(db, list(db.scalars(stmt.order_by(JobOpening.created_at.desc(), JobOpening.id.desc()))))


def get_job(db: Session, cu: CurrentUser, job_id: int) -> dict:
    return job_out(db, get_job_or_404(db, cu, job_id))


def skill_defaults(db: Session, cu: CurrentUser, department_id: int | None, designation_id: int | None) -> list[dict]:
    """The skills a job would normally need: what its department and designation already require. A suggestion for
    the recruiter to adjust; each skill once, the designation's entry winning."""
    ensure_in_org(db, cu, Department, department_id, "Department")
    ensure_in_org(db, cu, Designation, designation_id, "Designation")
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

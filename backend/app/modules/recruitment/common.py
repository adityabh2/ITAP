"""What every part of recruitment shares: the pipeline's stages, who may see which job, and the record of a move."""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import CandidateApplication, CandidateStageHistory, JobOpening

STAGES = ("applied", "invited", "assessment_pending", "in_progress", "submitted", "evaluated", "shortlisted",
          "rejected", "interview", "hired", "withdrawn", "closed")
# Where an application may go next. Hired, rejected, withdrawn and closed are final.
NEXT = {
    "applied": {"invited", "assessment_pending", "shortlisted", "rejected", "closed"},
    "invited": {"assessment_pending", "in_progress", "rejected", "closed"},
    "assessment_pending": {"in_progress", "submitted", "rejected", "closed"},
    "in_progress": {"submitted", "rejected", "closed"},
    "submitted": {"evaluated", "rejected", "closed"},
    "evaluated": {"shortlisted", "rejected", "closed"},
    "shortlisted": {"interview", "rejected", "closed"},
    "interview": {"hired", "rejected", "closed"},
    "hired": set(), "rejected": set(), "withdrawn": set(), "closed": set(),
}
for _s in ("applied", "invited", "assessment_pending", "in_progress", "submitted", "evaluated", "shortlisted", "interview"):
    NEXT[_s].add("withdrawn")


def org_of(cu: CurrentUser) -> int:
    return cu.user.organization_id


def sees_all(cu: CurrentUser) -> bool:
    """Recruiters see every job. Someone who can only review (a hiring manager) sees the jobs they are the hiring
    manager of, and nothing else."""
    return cu.has("recruitment.manage")


def job_scope(cu: CurrentUser):
    """SQL conditions limiting job openings to what the caller may see."""
    conds = [JobOpening.organization_id == org_of(cu)]
    if not sees_all(cu):
        conds.append(JobOpening.hiring_manager_id == cu.id)
    return conds


def get_job_or_404(db: Session, cu: CurrentUser, job_id: int) -> JobOpening:
    job = db.get(JobOpening, job_id)
    if job is None or job.organization_id != org_of(cu) or (not sees_all(cu) and job.hiring_manager_id != cu.id):
        raise HTTPException(404, "Job opening not found")
    return job


def refuse_archived(job: JobOpening) -> None:
    if job.status == "archived":
        raise HTTPException(409, "This job is archived. Restore it first.")


def get_application_or_404(db: Session, cu: CurrentUser, app_id: int) -> tuple[CandidateApplication, JobOpening]:
    app = db.get(CandidateApplication, app_id)
    job = db.get(JobOpening, app.job_id) if app else None
    if (app is None or job is None or job.organization_id != org_of(cu)
            or (not sees_all(cu) and job.hiring_manager_id != cu.id)):
        raise HTTPException(404, "Application not found")
    return app, job


def ensure_in_org(db: Session, cu: CurrentUser, model, obj_id: int | None, label: str) -> None:
    if obj_id is None:
        return
    obj = db.get(model, obj_id)
    if obj is None or getattr(obj, "organization_id", org_of(cu)) != org_of(cu):
        raise HTTPException(404, f"{label} not found")


def record_move(db: Session, app: CandidateApplication, frm: str | None, to: str, actor_id: int | None, note: str | None) -> None:
    db.add(CandidateStageHistory(application_id=app.id, from_stage=frm, to_stage=to, actor_id=actor_id, note=note,
                                 at=clock.now()))

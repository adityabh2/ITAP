"""Recruitment workspace: job openings, candidates, applications and the pipeline. Services commit."""
from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ..onboarding import resumes as files
from ..onboarding.router import file_response, read_files
from . import applications, assessment, credentials, jobs, library, resumes, results, scorecards
from .schemas import CandidatesIn, CheckIn, HireIn, InterviewIn, JobIn, JobStatusIn, RecruitmentAssessmentIn, RemindIn, ReviewIn, RevokeManyIn, ScorecardIn, StageIn

router = APIRouter(prefix="/recruitment", tags=["recruitment"])
MANAGE = ("recruitment.manage",)
VIEW = ("recruitment.manage", "recruitment.review")


@router.get("/dashboard")
def dashboard(cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return {**applications.dashboard(db, cu), **library.activity(db, cu)}


@router.get("/skill-defaults")
def skill_defaults(department_id: int | None = None, designation_id: int | None = None,
                   cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    """Skills the chosen department and designation already require, as a starting point for a job opening."""
    return jobs.skill_defaults(db, cu, department_id, designation_id)


@router.get("/hiring-managers")
def hiring_managers(cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    """People who may be the hiring manager of a job: active, and allowed to review candidates."""
    return jobs.hiring_managers(db, cu)


@router.get("/jobs")
def list_jobs(status: str | None = None, q: str | None = None, cu: CurrentUser = Depends(require(*VIEW)),
              db: Session = Depends(get_db)):
    return jobs.list_jobs(db, cu, status, q)


@router.post("/jobs", status_code=201)
def create_job(body: JobIn, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    return jobs.create_job(db, cu, body)


@router.get("/jobs/{job_id}")
def get_job(job_id: int, cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return jobs.get_job(db, cu, job_id)


@router.put("/jobs/{job_id}")
def update_job(job_id: int, body: JobIn, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    return jobs.update_job(db, cu, job_id, body)


@router.post("/jobs/{job_id}/status")
def set_job_status(job_id: int, body: JobStatusIn, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    """Open, close, archive (closed jobs only) or restore a job (archived → closed)."""
    return jobs.set_status(db, cu, job_id, body.status)


@router.delete("/jobs/{job_id}")
def delete_job(job_id: int, confirm_name: str = Query(..., min_length=1, max_length=300),
               cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    """Delete a job that is not open (type its title). With candidates: Super Administrator only. 409 when it has an
    examination or a hire."""
    return jobs.delete_job(db, cu, job_id, confirm_name)


@router.post("/jobs/{job_id}/candidates")
def add_candidates(job_id: int, body: CandidatesIn, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    """Add applicants to a job. The same e-mail is one candidate; repeating the request adds nobody twice."""
    return applications.add_candidates(db, cu, job_id, body)


@router.post("/jobs/{job_id}/candidates/check")
def check_candidates(job_id: int, body: CheckIn, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    """What adding these rows would do, compared with everyone already known. Saves nothing."""
    return applications.check_candidates(db, cu, job_id, body)


@router.post("/jobs/{job_id}/resumes")
async def upload_resumes(job_id: int, later: BackgroundTasks, resume_files: list[UploadFile] = File(..., alias="files"),
                         cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    """Candidates' resumes for one job. Answers per file: uploaded, duplicate or refused, with the reason. They are read and
    compared with the job right after the answer."""
    out = resumes.upload(db, cu, job_id, await read_files(resume_files))
    if out["uploaded"]:
        later.add_task(files.read_soon)
    return out


@router.get("/jobs/{job_id}/resumes")
def job_resumes(job_id: int, cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    """The job's resumes with their match and how it was worked out."""
    return resumes.listed(db, cu, job_id)


@router.get("/resumes")
def resume_library(job_id: int | None = None, state: str | None = Query(None, pattern="^(reading|details|confirm|review|ready)$"), q: str | None = Query(None, max_length=200),
                   page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1), cu: CurrentUser = Depends(require(*VIEW)),
                   db: Session = Depends(get_db)):
    """Candidates' resumes of every job the person may see, newest first."""
    return library.listed(db, cu, job_id, state, q, page, page_size)


@router.get("/resume-analysis")
def resume_analysis(job_id: int | None = None, cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return library.analysis(db, cu, job_id)


@router.post("/jobs/{job_id}/resume-skills")
def job_resume_skills(job_id: int, body: RemindIn, cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    """The skills the chosen candidates' resumes show, beside the ones the job asks for."""
    return library.job_skills(db, cu, job_id, body.application_ids)


@router.post("/resumes/confirm")
def confirm_resumes(body: resumes.ConfirmIn, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    """Add the people behind these resumes as candidates, with the name and address that were read."""
    return resumes.confirm(db, cu, body)


@router.get("/resumes/{resume_id}")
def get_resume(resume_id: int, cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return resumes.one(db, cu, resume_id)


@router.get("/resumes/{resume_id}/file")
def resume_file(resume_id: int, cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    """The original file. Each download is recorded in the audit log."""
    f = resumes.get(db, cu, resume_id)
    return file_response(f, files.original(db, cu, f))


@router.put("/resumes/{resume_id}/details")
def resume_details(resume_id: int, body: resumes.DetailsIn, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    return resumes.details(db, cu, resume_id, body)


@router.post("/resumes/{resume_id}/read-again")
def read_resume_again(resume_id: int, later: BackgroundTasks, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    out = resumes.read_again(db, cu, resume_id)
    later.add_task(files.read_soon)
    return out


@router.put("/resumes/{resume_id}/skills/{sid}")
def review_resume_skill(resume_id: int, sid: int, body: files.SkillReviewIn, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    files.review_skill(db, cu, resumes.get(db, cu, resume_id), sid, body)
    db.commit()
    return resumes.one(db, cu, resume_id)


@router.delete("/resumes/{resume_id}")
def delete_resume(resume_id: int, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    return resumes.delete(db, cu, resume_id)


@router.get("/candidates")
def find_candidates(q: str = Query("", max_length=200), not_on_job: int | None = None, cu: CurrentUser = Depends(require(*MANAGE)),
                    db: Session = Depends(get_db)):
    """People who applied before, to add to another job."""
    return applications.find_candidates(db, cu, q, not_on_job)


@router.post("/jobs/{job_id}/assessment", status_code=201)
def create_assessment(job_id: int, body: RecruitmentAssessmentIn, cu: CurrentUser = Depends(require(*MANAGE)),
                      db: Session = Depends(get_db)):
    """One assessment for every applicant of this job who has none yet, built from the job's required skills."""
    return assessment.create(db, cu, job_id, body)


@router.post("/jobs/{job_id}/assessment/preview")
def preview_assessment(job_id: int, body: RecruitmentAssessmentIn, cu: CurrentUser = Depends(require(*MANAGE)),
                       db: Session = Depends(get_db)):
    """What creating this assessment would do: people, split, capacity, times and a sample paper. Saves and sends nothing."""
    return assessment.preview(db, cu, job_id, body)


@router.get("/assessments")
def list_assessments(cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    """Recruitment examinations with how far the candidates are and whether their sign-in details were sent."""
    return results.assessments(db, cu)


@router.post("/assessments/{instance_id}/remind")
def remind(instance_id: int, body: RemindIn | None = None, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    """E-mail everyone who has not started yet. At most one reminder per candidate per hour."""
    return credentials.remind(db, cu, instance_id, body.application_ids if body else None)


@router.get("/report")
def report(start: date | None = None, end: date | None = None, cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    """One line per job opening: how many applied in the period, how far they came and the average score."""
    return results.report(db, cu, start, end)


@router.get("/jobs/{job_id}/results")
def job_results(job_id: int, cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return results.job_results(db, cu, job_id)


@router.post("/applications/{app_id}/credentials")
def new_credentials(app_id: int, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    """A new one-time sign-in for this candidate. The earlier one stops working; the attempt is kept."""
    return credentials.reissue(db, cu, app_id)


@router.post("/applications/{app_id}/credentials/revoke")
def revoke_credentials(app_id: int, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    """The candidate's sign-in and session stop working. New ones can be given later."""
    return credentials.withdraw(db, cu, app_id)


@router.post("/credentials/revoke")
def revoke_many(body: RevokeManyIn, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    """Revoke the sign-ins of several candidates: {revoked, skipped}."""
    return credentials.withdraw_many(db, cu, body.application_ids)


@router.get("/access-policy")
def access_policy(cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    """How candidates sign in and how long that works."""
    return credentials.policy(db)


@router.put("/access-policy")
def set_access_policy(body: credentials.PolicyIn, cu: CurrentUser = Depends(require("recruitment.manage")), db: Session = Depends(get_db)):
    return credentials.set_policy(db, cu, body)


@router.post("/applications/{app_id}/employee", status_code=201)
def hired_to_employee(app_id: int, body: HireIn, cu: CurrentUser = Depends(require("employees.manage")), db: Session = Depends(get_db)):
    """A hired candidate becomes a draft under People & Onboarding. HR completes and approves it there."""
    return applications.to_employee(db, cu, app_id, body)


@router.get("/applications")
def list_applications(job_id: int | None = None, stage: str | None = None, q: str | None = None,
                      access: str | None = Query(None, pattern="^(any|sent|failed|queued|not_set_up|used|expired|revoked)$"), instance_id: int | None = None,
                      page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1, le=200),
                      cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return applications.list_applications(db, cu, job_id, stage, q, page, page_size, access, instance_id)


@router.get("/applications/{app_id}")
def get_application(app_id: int, cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return applications.get_application(db, cu, app_id)


@router.post("/applications/{app_id}/stage")
def move(app_id: int, body: StageIn, cu: CurrentUser = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    return applications.move(db, cu, app_id, body)


@router.post("/applications/{app_id}/reviews", status_code=201)
def add_review(app_id: int, body: ReviewIn, cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return applications.add_review(db, cu, app_id, body)


@router.put("/applications/{app_id}/scorecard")
def rate(app_id: int, body: ScorecardIn, cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    """The caller's own rating of each skill. Marks are never changed by it."""
    scorecards.rate(db, cu, app_id, body)
    return applications.get_application(db, cu, app_id)


@router.post("/applications/{app_id}/interviews", status_code=201)
def add_interview(app_id: int, body: InterviewIn, cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return scorecards.add_interview(db, cu, app_id, body)


@router.put("/interviews/{interview_id}")
def update_interview(interview_id: int, body: InterviewIn, cu: CurrentUser = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return scorecards.update_interview(db, cu, interview_id, body)


candidate_router = APIRouter(prefix="/candidate", tags=["recruitment"])


@candidate_router.get("/home")
def candidate_home(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """The signed-in candidate's own applications and assessment status. No scores."""
    return results.candidate_home(db, cu)

"""Candidates' resumes for a job: read like any other resume, then compared with what the job asks for.

Reading a resume adds the person to the job as an applicant and nothing more. The comparison is arithmetic on the job's own
skill list, shown with its working; it never moves, ranks out, rejects or hires anybody."""
import re

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core.security import CurrentUser, current_user_for
from ...models import Candidate, CandidateApplication, JobOpening, JobSkillRequirement, Resume, ResumeSkill, Skill, User
from ..onboarding import resumes
from .applications import EMAIL, add_candidates
from .common import get_job_or_404, org_of
from .schemas import CandidateIn, CandidatesIn

PREFERRED_COUNTS = 0.5
HOW = "Each required skill counts by its weight; a preferred skill counts half of its weight. Only skills found in the resume and not removed by a reviewer count."


class DetailsIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=255)
    phone: str | None = Field(None, max_length=40)


def needs(db: Session, jobs: list[int]) -> dict[int, list]:
    out: dict[int, list] = {}
    for q, name in db.execute(select(JobSkillRequirement, Skill.name).join(Skill, Skill.id == JobSkillRequirement.skill_id)
                              .where(JobSkillRequirement.job_id.in_(jobs)).order_by(Skill.name)):
        out.setdefault(q.job_id, []).append((q, name))
    return out


def experience(asked: str | None, years: float | None) -> dict | None:
    """The job's own words about experience beside the years in the resume. Told apart from the percentage, never part of it."""
    if not asked:
        return None
    n = None if re.search(r"\b(up to|under|less|max)", asked, re.I) else re.search(r"\d+(?:\.\d+)?", asked)
    return {"asked": asked, "years": years, "met": None if years is None or n is None else years >= float(n.group())}


def matches(db: Session, files: list[Resume]) -> dict[int, dict]:
    """{resume id: match with its working} for resumes that were read, in a fixed number of statements."""
    ready = [f for f in files if f.status == "ready" and f.job_id]
    asks = dict(db.execute(select(JobOpening.id, JobOpening.experience).where(JobOpening.id.in_({f.job_id for f in ready} or {-1}))).all())
    wanted = needs(db, list({f.job_id for f in ready})) if ready else {}
    found: dict[int, dict[int, ResumeSkill]] = {}
    for x in db.scalars(select(ResumeSkill).where(ResumeSkill.resume_id.in_([f.id for f in ready]), ResumeSkill.skill_id.is_not(None),
                                                  ResumeSkill.status != "rejected")) if ready else ():
        found.setdefault(x.resume_id, {}).setdefault(x.skill_id, x)
    out = {}
    for f in ready:
        have, total, got = found.get(f.id, {}), 0.0, 0.0
        lists: dict[str, list] = {"required": [], "preferred": []}
        for q, name in wanted.get(f.job_id, []):
            x = have.get(q.skill_id)
            w = q.weight * (1 if q.importance == "required" else PREFERRED_COUNTS)
            total, got = total + w, got + (w if x else 0)
            lists["required" if q.importance == "required" else "preferred"].append(
                {"skill": name, "found": x is not None, "inferred": bool(x and x.source == "inferred"), "evidence": x.evidence if x else None,
                 "context": x.context if x else None, "confidence": x.confidence if x else None})
        part = [f"{sum(s['found'] for s in rows)} of {len(rows)} {k}" for k, rows in lists.items() if rows]
        out[f.id] = {**lists, "experience": experience(asks.get(f.job_id), (f.data or {}).get("experience_years")), "percent": round(100 * got / total) if total else None, "calculation": f"{', '.join(part)}. {HOW}" if part else
                     "This job lists no skills, so there is nothing to compare."}
    return out


def _attach(db: Session, f: Resume, cu: CurrentUser, name: str, email: str, phone: str | None) -> None:
    """Put the person on the job as an applicant, once, and hang the resume on them."""
    if db.scalar(select(User.id).where(func.lower(User.email) == email.lower(), User.status != "candidate")):
        raise HTTPException(409, "This e-mail belongs to an employee. Employees are assessed with an internal examination.")
    years = (f.data or {}).get("experience_years")
    add_candidates(db, cu, f.job_id, CandidatesIn(candidates=[CandidateIn(full_name=name, email=email, phone=phone, experience=f"{years:g} years" if years else None)]))
    f.candidate_id = db.scalar(select(Candidate.id).where(Candidate.organization_id == f.organization_id, Candidate.email == email.strip().lower()))


def resume_read(db: Session, f: Resume) -> None:
    """The worker finished a candidate's file. Without a clear name and e-mail a person fills them in."""
    d = f.data or {}
    user = db.get(User, f.uploaded_by) if f.uploaded_by else None
    if f.status != "ready" or f.candidate_id or user is None or not d.get("full_name") or not EMAIL.match(d.get("email") or ""):
        return
    try:
        _attach(db, f, current_user_for(db, user), d["full_name"][:200], d["email"], (d.get("phone") or "")[:40] or None)
    except HTTPException as e:
        f.error = str(e.detail)  # readable, but a person has to decide what to do with it


def get(db: Session, cu: CurrentUser, rid: int) -> Resume:
    f = db.get(Resume, rid)
    if f is None or f.purpose != "candidate" or f.organization_id != org_of(cu):
        raise HTTPException(404, "Resume not found")
    get_job_or_404(db, cu, f.job_id)
    return f


def _out(db: Session, files: list[Resume]) -> list[dict]:
    m = matches(db, files)
    people = {c.id: c for c in db.scalars(select(Candidate).where(Candidate.id.in_({f.candidate_id for f in files if f.candidate_id} | {-1})))}
    apps = {(c, j): (i, stage) for i, c, j, stage in db.execute(select(CandidateApplication.id, CandidateApplication.candidate_id, CandidateApplication.job_id,
            CandidateApplication.stage).where(CandidateApplication.candidate_id.in_(list(people) or [-1])))}
    out = []
    for f in files:
        d, c = f.data or {}, people.get(f.candidate_id)
        app = apps.get((f.candidate_id, f.job_id))
        out.append({**resumes.resume_out(db, f), "job_id": f.job_id, "candidate_id": f.candidate_id, "name": c.full_name if c else d.get("full_name"),
                    "email": c.email if c else d.get("email"), "phone": (c.phone if c else None) or d.get("phone"), "experience_years": d.get("experience_years"),
                    "application_id": app[0] if app else None, "stage": app[1] if app else None, "match": m.get(f.id),
                    "needs_details": f.status == "failed" or (f.status == "ready" and f.candidate_id is None)})
    return out


def listed(db: Session, cu: CurrentUser, job_id: int) -> dict:
    """Every resume of a job, best match first, with what each still needs."""
    job = get_job_or_404(db, cu, job_id)
    rows = _out(db, list(db.scalars(select(Resume).where(Resume.purpose == "candidate", Resume.job_id == job.id).order_by(Resume.id.desc()).limit(500))))
    rows.sort(key=lambda r: -((r["match"] or {}).get("percent") if (r["match"] or {}).get("percent") is not None else -1))
    return {"job": job.title, "job_experience": job.experience, "resumes": rows, "reading": sum(r["status"] in ("queued", "processing") for r in rows)}


def one(db: Session, cu: CurrentUser, rid: int) -> dict:
    f = get(db, cu, rid)
    return {**_out(db, [f])[0], "data": f.data, "skills": resumes.skills_out(db, f.id)}


def for_application(db: Session, app: CandidateApplication) -> dict | None:
    f = db.scalar(select(Resume).where(Resume.candidate_id == app.candidate_id, Resume.job_id == app.job_id).order_by(Resume.id.desc()).limit(1))
    return _out(db, [f])[0] if f else None


def upload(db: Session, cu: CurrentUser, job_id: int, files: list[tuple[str, bytes]]) -> dict:
    job = get_job_or_404(db, cu, job_id)
    if job.status == "closed":
        raise HTTPException(409, "This job is closed. Open it again to add candidates.")
    results = []
    for name, data in files:
        if db.scalar(select(Resume.id).where(Resume.job_id == job.id, Resume.sha256 == resumes.digest(data)).limit(1)):
            results.append({"filename": name, "result": "duplicate", "message": "This file was already uploaded for this job"})
            continue
        try:
            f = resumes.store(db, cu, "candidate", name, data, job_id=job.id)
            db.commit()
            results.append({"filename": name, "result": "uploaded", "resume_id": f.id, "message": None})
        except HTTPException as e:
            db.rollback()
            results.append({"filename": name, "result": "refused", "message": str(e.detail)})
    return {"files": results, **{k: sum(x["result"] == k for x in results) for k in ("uploaded", "duplicate", "refused")}}


def details(db: Session, cu: CurrentUser, rid: int, body: DetailsIn) -> dict:
    """Name and e-mail typed in by a person, for a file that did not say them clearly or could not be read."""
    f = get(db, cu, rid)
    if f.candidate_id:
        raise HTTPException(409, "This resume already belongs to a candidate")
    if f.status in ("queued", "processing"):
        raise HTTPException(409, "This resume is still being read")
    _attach(db, f, cu, body.full_name, body.email, body.phone)
    f.error = None if f.status == "ready" else f.error
    db.commit()
    return one(db, cu, rid)


def read_again(db: Session, cu: CurrentUser, rid: int) -> dict:
    resumes.again(db, cu, get(db, cu, rid))
    db.commit()
    return one(db, cu, rid)


def delete(db: Session, cu: CurrentUser, rid: int) -> dict:
    """Remove a resume and what was read from it. The candidate and their application stay."""
    from ...services.audit import audit
    f = get(db, cu, rid)
    resumes.forget(db, f)
    audit(db, cu.id, "resume.delete", "resume", rid)
    db.commit()
    return {"ok": True}


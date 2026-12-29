"""Candidates' resumes for a job: read like any other resume, then compared with what the job asks for.

Reading a resume adds nobody: a person confirms the name and the e-mail address first, and that puts the candidate on the job.
A resume with several addresses, or none, needs somebody to choose or type the right one. The comparison is arithmetic on the job's own
skill list, shown with its working; it never moves, ranks out, rejects or hires anybody."""
import re

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core.security import CurrentUser
from ...models import Candidate, CandidateApplication, JobOpening, JobSkillRequirement, Resume, ResumeSkill, Skill, User
from ...services.audit import audit
from ..onboarding import resumes
from .applications import EMAIL, add_candidates
from .common import get_job_or_404, org_of, refuse_archived
from .schemas import CandidateIn, CandidatesIn

PREFERRED_COUNTS = 0.5
HOW = "Each required skill counts by its weight; a preferred skill counts half of its weight. Only skills found in the resume and not removed by a reviewer count."


EMPLOYEE = "This e-mail belongs to an employee. Employees are assessed with an internal examination."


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
        raise HTTPException(409, EMPLOYEE)
    years = (f.data or {}).get("experience_years")
    add_candidates(db, cu, f.job_id, CandidatesIn(candidates=[CandidateIn(full_name=name, email=email, phone=phone, experience=f"{years:g} years" if years else None)]))
    f.candidate_id = db.scalar(select(Candidate.id).where(Candidate.organization_id == f.organization_id, Candidate.email == email.strip().lower()))


def resume_read(db: Session, f: Resume) -> None:
    """The worker finished a candidate's file. It waits for a person; only a reason not to add them is worked out here."""
    mail = (f.data or {}).get("email")
    if f.status == "ready" and not f.candidate_id and mail and _staff(db, [mail]):
        f.error = EMPLOYEE


def _staff(db: Session, emails: list[str]) -> set[str]:
    return set(db.scalars(select(func.lower(User.email)).where(func.lower(User.email).in_(emails), User.status != "candidate")))


class ConfirmIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)


def confirm(db: Session, cu: CurrentUser, body: ConfirmIn) -> dict:
    """Add the people behind these resumes as candidates, with the details that were read. Only resumes with a name and exactly one
    address are taken; the others say what they need. Each file is its own step, so one problem never undoes the rest."""
    results = []
    for rid in dict.fromkeys(body.ids):
        f = get(db, cu, rid)
        d, name = f.data or {}, f.filename
        if f.candidate_id:
            result, message = "already", "Already a candidate"
        elif _email_status(f) != "found" or not d.get("full_name"):
            result, message = "needs_details", "Check the name and choose or type the e-mail address first"
        else:
            try:
                _attach(db, f, cu, d["full_name"][:200], d["email"], (d.get("phone") or "")[:40] or None)
                f.error = None
                db.commit()
                result, message = "added", None
            except HTTPException as e:
                db.rollback()
                result, message = "refused", str(e.detail)
        results.append({"id": rid, "filename": name, "result": result, "message": message})
    return {"results": results, "added": sum(r["result"] == "added" for r in results)}


def _email_status(f: Resume) -> str | None:
    """confirmed | found | several | missing, or None while the file is being read. Resumes read by an earlier version kept one address."""
    d = f.data or {}
    if f.candidate_id:
        return "confirmed"
    if f.status in ("queued", "processing"):
        return None
    return d.get("email_status") or ("found" if EMAIL.match(d.get("email") or "") else "missing")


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
    waiting = {f.data["email"].lower() for f in files if not f.candidate_id and (f.data or {}).get("email")}
    known = {c.email: c.full_name for c in db.scalars(select(Candidate).where(Candidate.email.in_(waiting), Candidate.organization_id == files[0].organization_id))} if waiting else {}
    out = []
    for f in files:
        d, c = f.data or {}, people.get(f.candidate_id)
        app = apps.get((f.candidate_id, f.job_id))
        out.append({**resumes.resume_out(db, f), "job_id": f.job_id, "candidate_id": f.candidate_id, "name": c.full_name if c else d.get("full_name"),
                    "email": c.email if c else d.get("email"), "phone": (c.phone if c else None) or d.get("phone"), "experience_years": d.get("experience_years"),
                    "application_id": app[0] if app else None, "stage": app[1] if app else None, "match": m.get(f.id),
                    "email_status": _email_status(f), "emails": d.get("emails") or ([d["email"]] if d.get("email") else []), "editable": c is None or c.user_id is None,
                    "known_candidate": None if c else known.get((d.get("email") or "").lower()),
                    "needs_details": f.candidate_id is None and (f.status == "failed" or (f.status == "ready" and (_email_status(f) != "found" or not d.get("full_name") or bool(f.error))))})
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
    refuse_archived(job)
    if job.status == "closed":
        raise HTTPException(409, "This job is closed. Open it again to add candidates.")
    results = []
    for name, data in files:
        twin = db.scalar(select(Resume.id).where(Resume.job_id == job.id, Resume.sha256 == resumes.digest(data)).limit(1))
        if twin:
            results.append({"filename": name, "result": "duplicate", "resume_id": twin, "message": "This file was already uploaded for this job"})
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
    """A person confirms or corrects the name, e-mail and phone. Before the candidate is invited they can still be corrected."""
    f = get(db, cu, rid)
    if f.status in ("queued", "processing"):
        raise HTTPException(409, "This resume is still being read")
    mail = body.email.strip().lower()
    if not EMAIL.match(mail):
        raise HTTPException(422, "Enter a valid e-mail address")
    if f.candidate_id:
        c = db.get(Candidate, f.candidate_id)
        if c.user_id:
            raise HTTPException(409, "This candidate was already invited. Revoke the sign-in and add them again with the right address.")
        if mail != c.email:
            if _staff(db, [mail]):
                raise HTTPException(409, EMPLOYEE)
            if db.scalar(select(Candidate.id).where(Candidate.organization_id == c.organization_id, Candidate.email == mail, Candidate.id != c.id)):
                raise HTTPException(409, "Another candidate already has this e-mail address")
        old = {"full_name": c.full_name, "email": c.email, "phone": c.phone}
        c.full_name, c.email, c.phone = " ".join(body.full_name.split()), mail, (body.phone or "").strip() or None
        audit(db, cu.id, "recruitment.candidate.correct", "candidate", c.id, old, {"full_name": c.full_name, "email": c.email, "phone": c.phone})
    else:
        _attach(db, f, cu, body.full_name, mail, body.phone)
    f.error = None if f.status == "ready" else f.error
    db.commit()
    return one(db, cu, rid)


def read_again(db: Session, cu: CurrentUser, rid: int) -> dict:
    resumes.again(db, cu, get(db, cu, rid))
    db.commit()
    return one(db, cu, rid)


def delete(db: Session, cu: CurrentUser, rid: int) -> dict:
    """Remove a resume and what was read from it. The candidate and their application stay."""
    f = get(db, cu, rid)
    resumes.forget(db, f)
    audit(db, cu.id, "resume.delete", "resume", rid)
    db.commit()
    return {"ok": True}


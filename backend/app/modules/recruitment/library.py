"""Every candidate's resume in one place, and what they say taken together. Read-only figures over what was read from the
files: nothing here moves, ranks out, rejects or hires anybody, and only jobs the person may see are counted."""
from collections import Counter
from datetime import timedelta

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import AssessmentInstance, Candidate, CandidateApplication, CandidateStageHistory, JobOpening, JobSkillRequirement, Resume, ResumeSkill, Skill
from ...utils.pagination import PageParams, envelope, fetch
from .common import get_job_or_404, job_scope
from .resumes import _out, matches

READ_FOR_FIGURES = 2000  # newest resumes the analysis looks at
WEEKS = 8


def _state():
    """What a resume needs next: reading | details (a person has to fill something in) | confirm (name and one address
    were read; a person says yes) | review (skills to check) | ready."""
    unchecked = select(ResumeSkill.id).where(ResumeSkill.resume_id == Resume.id, ResumeSkill.status == "pending").exists()
    return case((Resume.status.in_(("queued", "processing")), "reading"),
                (and_(Resume.candidate_id.is_(None), Resume.status == "ready", Resume.error.is_(None), Resume.data["email_status"].as_string() == "found",
                      func.coalesce(Resume.data["full_name"].as_string(), "").not_in(("", "null"))), "confirm"),
                (or_(Resume.status == "failed", Resume.candidate_id.is_(None)), "details"), (unchecked, "review"), else_="ready")


def _files(cu: CurrentUser, job_id: int | None = None):
    stmt = select(Resume).join(JobOpening, JobOpening.id == Resume.job_id).where(Resume.purpose == "candidate", *job_scope(cu))
    return stmt.where(Resume.job_id == job_id) if job_id else stmt


def counts(db: Session, cu: CurrentUser, job_id: int | None = None) -> dict:
    state = _state()
    by = dict(db.execute(_files(cu, job_id).with_only_columns(state, func.count()).group_by(state)).all())
    return {**{k: by.get(k, 0) for k in ("reading", "details", "confirm", "review", "ready")}, "all": sum(by.values())}


def email_counts(db: Session, cu: CurrentUser) -> dict:
    """What the reader found of an e-mail address, over every resume it has finished with."""
    state = case((Resume.candidate_id.is_not(None), "confirmed"), else_=func.coalesce(Resume.data["email_status"].as_string(), "missing"))
    by = dict(db.execute(_files(cu).where(Resume.status.not_in(("queued", "processing"))).with_only_columns(state, func.count()).group_by(state)).all())
    return {k: by.get(k, 0) for k in ("confirmed", "found", "several", "missing")}


def listed(db: Session, cu: CurrentUser, job_id: int | None, state: str | None, q: str | None, page: int | None, page_size: int | None) -> dict:
    stmt = _files(cu, job_id).outerjoin(Candidate, Candidate.id == Resume.candidate_id)
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(Candidate.full_name).like(term), func.lower(Candidate.email).like(term), func.lower(Resume.filename).like(term)))
    if state:
        stmt = stmt.where(_state() == state)
    p = PageParams(page or 1, page_size or 25, cap=100)
    files, total = fetch(db, stmt.order_by(Resume.id.desc()), p)
    titles = dict(db.execute(select(JobOpening.id, JobOpening.title).where(JobOpening.id.in_({f.job_id for f in files} or {-1}))).all())
    left = dict(db.execute(select(ResumeSkill.resume_id, func.count()).where(ResumeSkill.resume_id.in_([f.id for f in files] or [-1]),
                                                                             ResumeSkill.status == "pending").group_by(ResumeSkill.resume_id)).all())
    rows = [{**r, "job": titles.get(r["job_id"]), "skills_to_check": left.get(r["id"], 0)} for r in _out(db, files)]
    return {**envelope(rows, total, p), "counts": counts(db, cu, job_id)}


def _found(db: Session, ids: list[int]):
    """(skill id, name, resume id, inferred) for skills a reviewer has not removed."""
    return db.execute(select(ResumeSkill.skill_id, func.coalesce(Skill.name, ResumeSkill.name), ResumeSkill.resume_id, ResumeSkill.source, ResumeSkill.status)
                      .outerjoin(Skill, Skill.id == ResumeSkill.skill_id).where(ResumeSkill.resume_id.in_(ids or [-1]), ResumeSkill.status != "rejected")).all()


def analysis(db: Session, cu: CurrentUser, job_id: int | None) -> dict:
    """Skills found across the resumes, how well they fit the jobs, and which required skills few people have."""
    if job_id:
        get_job_or_404(db, cu, job_id)
    files = list(db.scalars(_files(cu, job_id).where(Resume.status == "ready").order_by(Resume.id.desc()).limit(READ_FOR_FIGURES)))
    skills: dict[str, dict] = {}
    for sid, name, rid, _source, status in _found(db, [f.id for f in files]):
        x = skills.setdefault(name, {"skill_id": sid, "skill": name, "people": set(), "checked": set()})
        x["people"].add(rid)
        if status == "approved":
            x["checked"].add(rid)
    m = matches(db, files)
    bands, gaps, asked = Counter(), Counter(), Counter()
    for x in m.values():
        if x["percent"] is not None:
            bands["strong" if x["percent"] >= 75 else "partial" if x["percent"] >= 40 else "low"] += 1
        for s in x["required"]:
            asked[s["skill"]] += 1
            gaps[s["skill"]] += not s["found"]
    years = [(f.data or {}).get("experience_years") for f in files]
    spread = [("Under 1 year", 0, 1), ("1 to 3 years", 1, 3), ("3 to 5 years", 3, 5), ("5 to 10 years", 5, 10), ("10 years or more", 10, 999)]
    return {
        "resumes": len(files), "counts": counts(db, cu, job_id),
        "skills": sorted(({**x, "people": len(x["people"]), "checked": len(x["checked"])} for x in skills.values()), key=lambda x: (-x["people"], x["skill"].casefold()))[:30],
        "match": [{"key": k, "label": t, "resumes": bands.get(k, 0)} for k, t in (("strong", "Strong, 75% or more"), ("partial", "Partial, 40 to 74%"), ("low", "Low, under 40%"))],
        "gaps": [{"skill": s, "missing": n, "asked": asked[s]} for s, n in sorted(gaps.items(), key=lambda g: (-g[1] / asked[g[0]], g[0].casefold())) if n][:10],
        "experience": [{"label": t, "resumes": sum(y is not None and a <= y < b for y in years)} for t, a, b in spread],
        "experience_unknown": sum(y is None for y in years)}


def job_skills(db: Session, cu: CurrentUser, job_id: int, application_ids: list[int] | None = None) -> dict:
    """What the candidates' resumes show, beside what the job asks for: the choice of what else to test."""
    job = get_job_or_404(db, cu, job_id)
    stmt = select(func.max(Resume.id)).join(CandidateApplication, and_(CandidateApplication.candidate_id == Resume.candidate_id, CandidateApplication.job_id == Resume.job_id)).where(
        Resume.job_id == job.id, Resume.status == "ready").group_by(Resume.candidate_id)
    if application_ids:
        stmt = stmt.where(CandidateApplication.id.in_(application_ids))
    ids = list(db.scalars(stmt))
    have: dict[int, tuple[str, set]] = {}
    for sid, name, rid, _source, _status in _found(db, ids):
        if sid:
            have.setdefault(sid, (name, set()))[1].add(rid)
    wants = {q.skill_id: (name, q.importance) for q, name in db.execute(select(JobSkillRequirement, Skill.name).join(
        Skill, Skill.id == JobSkillRequirement.skill_id).where(JobSkillRequirement.job_id == job.id))}
    rows = [{"skill_id": sid, "skill": name, "importance": imp, "resumes": len(have.get(sid, ("", set()))[1])} for sid, (name, imp) in wants.items()]
    rows += [{"skill_id": sid, "skill": name, "importance": None, "resumes": len(r)} for sid, (name, r) in have.items() if sid not in wants]
    order = {"required": 0, "preferred": 1, None: 2}
    return {"job": job.title, "resumes": len(ids), "skills": sorted(rows, key=lambda r: (order.get(r["importance"], 2), -r["resumes"], r["skill"].casefold()))[:60]}


def activity(db: Session, cu: CurrentUser) -> dict:
    """The recruitment dashboard's figures about resumes, assessments and the last weeks."""
    apps = select(CandidateApplication).join(JobOpening, JobOpening.id == CandidateApplication.job_id).where(*job_scope(cu))
    today = clock.now().replace(hour=0, minute=0, second=0, microsecond=0)
    monday = today - timedelta(days=today.weekday())
    weeks = [{"start": monday - timedelta(weeks=i), "applied": 0, "assessed": 0} for i in range(WEEKS - 1, -1, -1)]

    def add(at, key):
        n = (clock.aware(at) - weeks[0]["start"]).days // 7
        if 0 <= n < WEEKS:
            weeks[n][key] += 1
    for at in db.scalars(apps.with_only_columns(CandidateApplication.created_at).where(CandidateApplication.created_at >= weeks[0]["start"])):
        add(at, "applied")
    for at in db.scalars(select(func.min(CandidateStageHistory.at)).join(CandidateApplication, CandidateApplication.id == CandidateStageHistory.application_id)
                         .join(JobOpening, JobOpening.id == CandidateApplication.job_id).where(*job_scope(cu), CandidateStageHistory.to_stage.in_(("submitted", "evaluated")))
                         .group_by(CandidateStageHistory.application_id)):
        add(at, "assessed")
    now = clock.now()
    sent = list(db.execute(select(AssessmentInstance.id, AssessmentInstance.opens_at, AssessmentInstance.closes_at).where(
        AssessmentInstance.id.in_(apps.with_only_columns(CandidateApplication.instance_id).where(CandidateApplication.instance_id.is_not(None))))))
    return {"resumes": counts(db, cu), "emails": email_counts(db, cu), "weeks": [{**w, "start": w["start"].date().isoformat(), "label": f"{w['start']:%d %b}"} for w in weeks],
            "assessments": {"published": len(sent), "open": sum(clock.aware(o) <= now < clock.aware(c) for _, o, c in sent),
                            "upcoming": sum(clock.aware(o) > now for _, o, _ in sent)}}

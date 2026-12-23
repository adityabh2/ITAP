"""What people think of a candidate: a rating per skill the job asks for, and interviews with an outcome.

Kept apart from examination marks and shown beside them. Nothing here moves an application: that stays a person's own
decision in the pipeline."""
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import CandidateApplication, CandidateInterview, CandidateSkillRating, JobOpening, JobSkillRequirement, Organization, Skill, User
from ...services.audit import audit
from .common import NEXT, get_application_or_404
from .schemas import InterviewIn, ScorecardIn


def _open(app: CandidateApplication) -> None:
    if not NEXT[app.stage]:
        raise HTTPException(409, f"This application is {app.stage}; its record can no longer be changed")


def _job_skills(db: Session, job: JobOpening) -> list[tuple[int, str, str]]:
    return sorted(((i, n, imp) for i, n, imp in db.execute(select(Skill.id, Skill.name, JobSkillRequirement.importance).join(
        JobSkillRequirement, JobSkillRequirement.skill_id == Skill.id).where(JobSkillRequirement.job_id == job.id))),
        key=lambda r: (r[2] != "required", r[1].casefold()))


def rate(db: Session, cu: CurrentUser, app_id: int, body: ScorecardIn) -> None:
    """Save the caller's own ratings. An empty rating takes an earlier one back."""
    app, job = get_application_or_404(db, cu, app_id)
    _open(app)
    allowed = {i for i, _, _ in _job_skills(db, job)}
    if any(r.skill_id not in allowed for r in body.ratings):
        raise HTTPException(422, "Rate only the skills this job asks for")
    mine = {r.skill_id: r for r in db.scalars(select(CandidateSkillRating).where(
        CandidateSkillRating.application_id == app.id, CandidateSkillRating.reviewer_id == cu.id))}
    for r in body.ratings:
        old = mine.get(r.skill_id)
        if r.rating is None:
            if old is not None:
                db.delete(old)
            continue
        if old is None:
            old = mine[r.skill_id] = CandidateSkillRating(application_id=app.id, skill_id=r.skill_id, reviewer_id=cu.id)
            db.add(old)
        old.rating, old.comment, old.evidence = r.rating, (r.comment or "").strip() or None, (r.evidence or "").strip() or None
    audit(db, cu.id, "recruitment.scorecard", "candidate_application", app.id, new={"ratings": {r.skill_id: r.rating for r in body.ratings}})
    db.commit()


def scorecard(db: Session, app: CandidateApplication, job: JobOpening, result: dict | None) -> list[dict]:
    """One row per skill of the job: the marks, and beside them what each reviewer thinks."""
    given: dict[int, list[dict]] = {}
    for r, who in db.execute(select(CandidateSkillRating, User.full_name).outerjoin(User, User.id == CandidateSkillRating.reviewer_id)
                             .where(CandidateSkillRating.application_id == app.id).order_by(CandidateSkillRating.id)):
        given.setdefault(r.skill_id, []).append({"reviewer_id": r.reviewer_id, "reviewer": who, "rating": r.rating, "comment": r.comment, "evidence": r.evidence})
    marks = {s["skill"]: s["percent"] for s in (result or {}).get("skills", [])}
    return [{"skill_id": i, "skill": n, "importance": imp, "exam_percent": marks.get(n), "ratings": given.get(i, []),
             "average_rating": _mean([r["rating"] for r in given.get(i, [])])} for i, n, imp in _job_skills(db, job)]


def _mean(xs: list[int]) -> float | None:
    return round(sum(xs) / len(xs), 1) if xs else None


def average_ratings(db: Session, app_ids: list[int]) -> dict[int, dict[str, float]]:
    """{application: {skill: average rating}} for comparing candidates."""
    raw: dict[int, dict[str, list[int]]] = {}
    for app_id, skill, rating in db.execute(select(CandidateSkillRating.application_id, Skill.name, CandidateSkillRating.rating).join(
            Skill, Skill.id == CandidateSkillRating.skill_id).where(CandidateSkillRating.application_id.in_(app_ids))):
        raw.setdefault(app_id, {}).setdefault(skill, []).append(rating)
    return {a: {s: _mean(v) for s, v in by.items()} for a, by in raw.items()}


# ---------------------------------------------------------------- interviews

def _set(db: Session, job: JobOpening, i: CandidateInterview, body: InterviewIn) -> None:
    data = body.model_dump(exclude_unset=True)
    if data.get("scheduled_at"):
        tz = getattr(db.get(Organization, job.organization_id), "timezone", None) or "UTC"
        at: datetime = data["scheduled_at"]
        data["scheduled_at"] = at if at.tzinfo else at.replace(tzinfo=ZoneInfo(tz))
    for k, v in data.items():
        setattr(i, k, v.strip() or None if isinstance(v, str) else v)
    i.title, i.status = i.title or "Interview", i.status or "scheduled"
    if i.status == "scheduled" and i.scheduled_at is None:
        raise HTTPException(422, "Choose when the interview takes place")
    if i.outcome and i.status != "completed":
        raise HTTPException(422, "An outcome can be recorded once the interview is completed")


def add_interview(db: Session, cu: CurrentUser, app_id: int, body: InterviewIn) -> dict:
    app, job = get_application_or_404(db, cu, app_id)
    _open(app)
    i = CandidateInterview(application_id=app.id, created_by=cu.id)
    _set(db, job, i, body)
    db.add(i)
    db.flush()
    audit(db, cu.id, "recruitment.interview.create", "candidate_application", app.id, new={"interview_id": i.id, "status": i.status})
    db.commit()
    return _row(i)


def update_interview(db: Session, cu: CurrentUser, interview_id: int, body: InterviewIn) -> dict:
    i = db.get(CandidateInterview, interview_id)
    if i is None:
        raise HTTPException(404, "Interview not found")
    app, job = get_application_or_404(db, cu, i.application_id)
    _open(app)
    old = {"status": i.status, "outcome": i.outcome}
    _set(db, job, i, body)
    audit(db, cu.id, "recruitment.interview.update", "candidate_application", app.id, old, {"interview_id": i.id, "status": i.status, "outcome": i.outcome})
    db.commit()
    return _row(i)


def _row(i: CandidateInterview) -> dict:
    return {"id": i.id, "title": i.title, "scheduled_at": clock.aware(i.scheduled_at).isoformat() if i.scheduled_at else None,
            "location": i.location, "status": i.status, "outcome": i.outcome, "notes": i.notes}


def interviews(db: Session, app_id: int) -> list[dict]:
    return [_row(i) for i in db.scalars(select(CandidateInterview).where(CandidateInterview.application_id == app_id).order_by(CandidateInterview.id))]

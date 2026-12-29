"""How far each candidate is in their assessment, and their result.

Read from the shared examination records in a fixed number of statements, however many candidates there are. A
candidate sees only their own status, never a score."""
from collections import Counter
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, AssessmentVersion, Attempt, Candidate,
                       CandidateApplication, CandidateInterview, CandidateReview, EvaluationResult, JobOpening, Organization, Skill, User)
from .common import NEXT, get_job_or_404, job_scope, org_of, record_move
from .credentials import access_status
from .scorecards import average_ratings


def _progress(db: Session, apps: list[CandidateApplication]) -> dict[int, dict]:
    """{application id: {status, result, attempt_id}} from the shared examination records, read in a fixed number
    of statements however many applications there are."""
    linked = [a for a in apps if a.instance_id]
    if not linked:
        return {}
    users = dict(db.execute(select(Candidate.id, Candidate.user_id).where(Candidate.id.in_({a.candidate_id for a in linked}))).all())
    instances = {a.instance_id for a in linked}
    uids = {u for u in users.values() if u}
    missed = {(i, u) for i, u in db.execute(select(AssessmentAssignment.instance_id, AssessmentAssignment.user_id).where(
        AssessmentAssignment.instance_id.in_(instances), AssessmentAssignment.user_id.in_(uids),
        AssessmentAssignment.status == "missed"))} if uids else set()
    latest: dict[tuple[int, int], Attempt] = {}
    if uids:
        for att in db.scalars(select(Attempt).where(Attempt.instance_id.in_(instances), Attempt.user_id.in_(uids))
                              .order_by(Attempt.attempt_number)):
            latest[(att.instance_id, att.user_id)] = att  # the highest attempt number wins
    results = {r.attempt_id: r for r in db.scalars(select(EvaluationResult).where(
        EvaluationResult.attempt_id.in_([a.id for a in latest.values()])))} if latest else {}
    out: dict[int, dict] = {}
    for a in linked:
        key = (a.instance_id, users.get(a.candidate_id))
        att = latest.get(key)
        res = results.get(att.id) if att else None
        status = ("evaluated" if res is not None else "submitted" if att and att.status in ("submitted", "evaluated")
                  else "in_progress" if att else "missed" if key in missed else "pending")
        out[a.id] = {"status": status, "result": res, "attempt_id": att.id if att else None}
    return out


def sync_stages(db: Session, apps: list[CandidateApplication]) -> dict[int, dict]:
    """Move applications forward to match the examination (in progress, submitted, evaluated). Never backwards, and
    never past "evaluated": what happens after that is a person's decision."""
    order = ["applied", "invited", "assessment_pending", "in_progress", "submitted", "evaluated"]
    prog = _progress(db, apps)
    changed = False
    for a in apps:
        target = (prog.get(a.id) or {}).get("status")
        if target in ("in_progress", "submitted", "evaluated") and a.stage in order and order.index(a.stage) < order.index(target):
            record_move(db, a, a.stage, target, None, "From the assessment")
            a.stage = target
            changed = True
    if changed:
        db.commit()
    return prog


def skill_names(db: Session) -> dict[int, str]:
    return dict(db.execute(select(Skill.id, Skill.name)).all())


def result_out(res: EvaluationResult | None, names: dict[int, str]) -> dict | None:
    if res is None:
        return None
    skills = []
    for sid, v in (res.per_skill or {}).items():
        mx = float(v.get("max") or 0)
        skills.append({"skill": names.get(int(sid)) if str(sid).isdigit() else None,
                       "percent": round(float(v.get("earned") or 0) / mx * 100, 1) if mx else None})
    return {"score": res.score, "max_score": res.max_score, "percentage": res.percentage, "passed": res.passed,
            "correct": res.correct_count, "wrong": res.wrong_count, "unanswered": res.unanswered_count,
            "skills": sorted([s for s in skills if s["skill"]], key=lambda s: s["skill"].casefold())}


def job_results(db: Session, cu: CurrentUser, job_id: int) -> dict:
    """Every applicant of the job with their result, best first, for side-by-side comparison."""
    job = get_job_or_404(db, cu, job_id)
    apps = list(db.scalars(select(CandidateApplication).where(CandidateApplication.job_id == job.id)))
    prog = sync_stages(db, apps)
    cands = {c.id: c for c in db.scalars(select(Candidate).where(Candidate.id.in_([a.candidate_id for a in apps])))} if apps else {}
    names = skill_names(db)
    notes: dict[int, list[dict]] = {}
    for r, who in db.execute(select(CandidateReview, User.full_name).outerjoin(User, User.id == CandidateReview.reviewer_id)
                             .where(CandidateReview.application_id.in_([a.id for a in apps])).order_by(CandidateReview.id.desc())):
        notes.setdefault(r.application_id, []).append({"reviewer": who, "recommendation": r.recommendation, "comment": r.comment, "about": r.about})
    ratings = average_ratings(db, [a.id for a in apps])
    held = {}
    for i in db.scalars(select(CandidateInterview).where(CandidateInterview.application_id.in_([a.id for a in apps])).order_by(CandidateInterview.id)):
        held[i.application_id] = {"title": i.title, "status": i.status, "outcome": i.outcome}  # the latest one
    rows = []
    for a in apps:
        r = result_out((prog.get(a.id) or {}).get("result"), names)
        rows.append({"application_id": a.id, "candidate": cands[a.candidate_id].full_name, "email": cands[a.candidate_id].email,
                     "stage": a.stage, "next_stages": sorted(NEXT.get(a.stage, ())), "reviews": notes.get(a.id, []), "ratings": ratings.get(a.id, {}), "interview": held.get(a.id), "assessment_status": (prog.get(a.id) or {}).get("status"),
                     "attempt_id": (prog.get(a.id) or {}).get("attempt_id"),
                     "percentage": r["percentage"] if r else None, "score": r["score"] if r else None,
                     "max_score": r["max_score"] if r else None, "passed": r["passed"] if r else None,
                     "skills": r["skills"] if r else []})
    rows.sort(key=lambda x: (x["percentage"] is None, -(x["percentage"] or 0), x["candidate"].casefold()))
    return {"job": job.title, "candidates": rows}


def _released(version, app: CandidateApplication, prog: dict, db: Session) -> dict | None:
    """The candidate's own percentage, only when the recruiter chose to show it and no review is waiting."""
    res = prog.get("result")
    if res is None or not ((version.settings or {}).get("studio") or {}).get("release_results"):
        return None
    if db.get(Attempt, prog["attempt_id"]).integrity_status == "needs_review":
        return None
    return {"percentage": res.percentage, "score": res.score, "max_score": res.max_score}


def report(db: Session, cu: CurrentUser, start: date | None, end: date | None) -> list[dict]:
    """Per job: applications received in the period and what became of them. Counted by the database."""
    conds = [CandidateApplication.job_id == JobOpening.id]
    tz = ZoneInfo(getattr(db.get(Organization, org_of(cu)), "timezone", None) or "UTC")
    if start:
        conds.append(CandidateApplication.created_at >= datetime.combine(start, time(), tz))
    if end:
        conds.append(CandidateApplication.created_at < datetime.combine(end + timedelta(days=1), time(), tz))
    last = (select(Attempt.instance_id, Attempt.user_id, func.max(Attempt.id).label("attempt_id"))
            .where(Attempt.status.in_(("submitted", "evaluated"))).group_by(Attempt.instance_id, Attempt.user_id).subquery())
    stage = CandidateApplication.stage
    n = lambda *s: func.count(case((stage.in_(s), 1)))  # noqa: E731
    rows = db.execute(
        select(JobOpening.id, JobOpening.title, JobOpening.status, JobOpening.openings, func.count(CandidateApplication.id),
               func.count(CandidateApplication.instance_id), func.count(last.c.attempt_id), func.avg(EvaluationResult.percentage),
               n("shortlisted", "interview", "hired"), n("interview"), n("hired"), n("rejected"))
        .outerjoin(CandidateApplication, and_(*conds))
        .outerjoin(Candidate, Candidate.id == CandidateApplication.candidate_id)
        .outerjoin(last, and_(last.c.instance_id == CandidateApplication.instance_id, last.c.user_id == Candidate.user_id))
        .outerjoin(EvaluationResult, EvaluationResult.attempt_id == last.c.attempt_id)
        .where(*job_scope(cu)).group_by(JobOpening.id, JobOpening.title, JobOpening.status, JobOpening.openings)
        .order_by(JobOpening.title, JobOpening.id))
    return [{"job_id": i, "job": t, "status": s, "openings": o, "applications": a, "invited": inv, "completed": c,
             "average": round(float(avg), 1) if avg is not None else None, "shortlisted": sh, "interview": iv, "hired": h, "rejected": r}
            for i, t, s, o, a, inv, c, avg, sh, iv, h, r in rows]


def candidate_home(db: Session, cu: CurrentUser) -> dict:
    """What a candidate sees: the job, the assessment and whether it is done. Never a score, never anyone else."""
    cand = db.scalar(select(Candidate).where(Candidate.user_id == cu.id))
    if cand is None:
        raise HTTPException(403, "This page is for recruitment candidates")
    # Only the examination this session was opened for, even when the person applied for several jobs.
    apps = list(db.scalars(select(CandidateApplication).where(CandidateApplication.candidate_id == cand.id,
                                                              CandidateApplication.instance_id == cu.instance_id)))
    prog = sync_stages(db, apps)
    now = clock.now()
    out = []
    for a in apps:
        job = db.get(JobOpening, a.job_id)
        inst = db.get(AssessmentInstance, a.instance_id) if a.instance_id else None
        exam = db.get(Assessment, a.assessment_id) if a.assessment_id else None
        version = db.get(AssessmentVersion, inst.version_id) if inst else None
        st = (prog.get(a.id) or {}).get("status")
        if inst is None:
            status = "No assessment yet"
        elif st in ("submitted", "evaluated"):
            status = "Completed"
        elif inst.status != "scheduled" or clock.aware(inst.closes_at) <= now:
            status = "Closed"
        elif clock.aware(inst.opens_at) > now:
            status = "Not open yet"
        else:
            status = "In progress" if st == "in_progress" else "Ready to start"
        att = db.get(Attempt, prog[a.id]["attempt_id"]) if (prog.get(a.id) or {}).get("attempt_id") else None
        out.append({"reference": f"TLV-{att.id:06d}" if att and status == "Completed" else None,
                    "submitted_at": clock.aware(att.submitted_at).isoformat() if att and att.submitted_at else None,
                    "job": job.title if job else None, "assessment": exam.name if exam else None,
                    "instructions": exam.description if exam and not (exam.description or "").startswith("Recruitment assessment for") else None, "instance_id": inst.id if inst else None, "status": status,
                    "opens_at": inst.opens_at.isoformat() if inst else None, "closes_at": inst.closes_at.isoformat() if inst else None,
                    "duration_minutes": (version.settings or {}).get("duration_minutes") if version else None,
                    "mode": version.mode if version else None,
                    "result": _released(version, a, prog.get(a.id) or {}, db)})
    return {"name": cand.full_name, "email": cand.email, "applications": out, "server_now": now.isoformat()}


def assessments(db: Session, cu: CurrentUser) -> list[dict]:
    """Recruitment examinations of the jobs this person may see, newest first, with progress and mail status."""
    apps = list(db.scalars(select(CandidateApplication).join(JobOpening, JobOpening.id == CandidateApplication.job_id).where(
        *job_scope(cu), CandidateApplication.instance_id.is_not(None))))
    if not apps:
        return []
    prog, access = sync_stages(db, apps), access_status(db, [a.id for a in apps])
    groups: dict[int, list[CandidateApplication]] = {}
    for a in apps:
        groups.setdefault(a.instance_id, []).append(a)
    jobs = dict(db.execute(select(JobOpening.id, JobOpening.title).where(JobOpening.id.in_({a.job_id for a in apps}))).all())
    now, out = clock.now(), []
    for inst, exam, version in db.execute(
            select(AssessmentInstance, Assessment, AssessmentVersion).join(Assessment, Assessment.id == AssessmentInstance.assessment_id)
            .join(AssessmentVersion, AssessmentVersion.id == AssessmentInstance.version_id)
            .where(AssessmentInstance.id.in_(groups)).order_by(AssessmentInstance.opens_at.desc(), AssessmentInstance.id.desc())):
        mine = groups[inst.id]
        scores = [r.percentage for a in mine if (r := (prog.get(a.id) or {}).get("result")) is not None]
        opens, closes = clock.aware(inst.opens_at), clock.aware(inst.closes_at)
        out.append({"instance_id": inst.id, "name": exam.name, "job_id": mine[0].job_id, "job": jobs[mine[0].job_id],
                    "opens_at": opens.isoformat(), "closes_at": closes.isoformat(), "mode": version.mode,
                    "duration_minutes": (version.settings or {}).get("duration_minutes"),
                    "state": "closed" if inst.status != "scheduled" or closes <= now else "upcoming" if opens > now else "open",
                    "candidates": len(mine), "progress": dict(Counter((prog.get(a.id) or {}).get("status") or "pending" for a in mine)),
                    "access": dict(Counter(access[a.id] for a in mine if a.id in access)),
                    "average": round(sum(scores) / len(scores), 1) if scores else None})
    return out

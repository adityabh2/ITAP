"""How far each candidate is in their assessment, and their result.

Read from the shared examination records in a fixed number of statements, however many candidates there are. A
candidate sees only their own status, never a score."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentAssignment, AssessmentInstance, AssessmentVersion, Attempt, Candidate,
                       CandidateApplication, EvaluationResult, JobOpening, Skill)
from .common import get_job_or_404, record_move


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
    rows = []
    for a in apps:
        r = result_out((prog.get(a.id) or {}).get("result"), names)
        rows.append({"application_id": a.id, "candidate": cands[a.candidate_id].full_name, "email": cands[a.candidate_id].email,
                     "stage": a.stage, "assessment_status": (prog.get(a.id) or {}).get("status"),
                     "attempt_id": (prog.get(a.id) or {}).get("attempt_id"),
                     "percentage": r["percentage"] if r else None, "score": r["score"] if r else None,
                     "max_score": r["max_score"] if r else None, "passed": r["passed"] if r else None,
                     "skills": r["skills"] if r else []})
    rows.sort(key=lambda x: (x["percentage"] is None, -(x["percentage"] or 0), x["candidate"].casefold()))
    return {"job": job.title, "candidates": rows}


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
        out.append({"job": job.title if job else None, "assessment": exam.name if exam else None,
                    "instance_id": inst.id if inst else None, "status": status,
                    "opens_at": inst.opens_at.isoformat() if inst else None, "closes_at": inst.closes_at.isoformat() if inst else None,
                    "duration_minutes": (version.settings or {}).get("duration_minutes") if version else None,
                    "mode": version.mode if version else None})
    return {"name": cand.full_name, "email": cand.email, "applications": out, "server_now": now.isoformat()}

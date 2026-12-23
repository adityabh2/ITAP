"""Examinations for many people, made in the background with honest progress.

A campaign of BACKGROUND_FROM people or more is written down first and carried out by the worker in short turns, so
other timed work (closing examinations, e-mail) gets its turn in between; only the step that makes all the papers has to
run in one piece (about 20 seconds for 500 people). Every turn commits what it finished; after a crash
or a restart the next turn starts from what exists and gives nothing twice. "Done" is only said when everybody has an
assignment, a paper and, for candidates, sign-in details."""
import json
import logging
import time
from collections import Counter
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.crypto import decrypt_str, encrypt_str
from ...core.security import CurrentUser, current_user_for
from ...models import Assessment, Campaign, CandidateApplication, User
from ...services.audit import audit
from ..notifications.service import notify

log = logging.getLogger("itap.campaigns")
BACKGROUND_FROM = 101  # people; smaller ones are finished while the person waits
TURN_SECONDS = 5.0
STALE = timedelta(minutes=3)   # a turn that stopped reporting was interrupted
MAX_TRIES = 5
KEEP_SECRETS = timedelta(hours=24)
FAILED = "Something went wrong and it could not be finished. Try again; if it keeps failing, ask your administrator to check the server log."


def _handler(kind: str):
    if kind == "recruitment":
        from ..recruitment import assessment
        return assessment
    from ..assessments import exam_creation
    return exam_creation


def start(db: Session, cu: CurrentUser, kind: str, name: str, params: dict, total: int, job_id: int | None = None,
          background: bool = True) -> Campaign:
    """Write the campaign down. The caller commits."""
    params = {**params, "after": db.scalar(select(func.max(Assessment.id))) or 0}
    c = Campaign(kind=kind, name=name, params=params, total=total, job_id=job_id, created_by=cu.id,
                 status="queued" if background else "running", heartbeat_at=clock.now())
    db.add(c)
    db.flush()
    return c


def actor(db: Session, c: Campaign) -> CurrentUser:
    user = db.get(User, c.created_by) if c.created_by else None
    if user is None:
        raise HTTPException(409, "The person who started this no longer has an account")
    return current_user_for(db, user)


def beat(db: Session, c: Campaign) -> None:
    c.heartbeat_at = clock.now()
    db.commit()


def leftover(db: Session, c: Campaign) -> int | None:
    """The examination this campaign had just created when it was interrupted, before it could write the number down."""
    return next((aid for aid, s in db.execute(select(Assessment.id, Assessment.settings).where(
        Assessment.created_by == c.created_by, Assessment.id > (c.params.get("after") or 0)))
        if ((s or {}).get("studio") or {}).get("campaign_id") == c.id), None)


def finish(db: Session, c: Campaign) -> None:
    c.status, c.finished_at, c.error = "done", clock.now(), None
    link = "/admin/recruitment/exams" if c.kind == "recruitment" else f"/admin/assess/assessments/{c.assessment_id}"
    if c.created_by:
        notify(db, c.created_by, "assessment", f"“{c.name}” is ready", f"All {c.total} people have their examination.", link=link,
               dedupe_key=f"campaign:{c.id}:done")
    db.commit()


def _stopped(db: Session, cid: int, message: str, final: bool) -> None:
    db.rollback()
    c = db.get(Campaign, cid)
    c.tries += 1
    if not final and c.tries < MAX_TRIES:
        c.status, c.next_try_at = "queued", clock.now() + timedelta(minutes=2 ** (c.tries - 1))
        db.commit()
        return
    if c.instance_id is None:
        _handler(c.kind).abandon(db, c)
    c.status, c.error = "failed", message
    if c.created_by:
        notify(db, c.created_by, "assessment", f"“{c.name}” was not finished", message, dedupe_key=f"campaign:{c.id}:failed:{c.tries}")
    db.commit()


def run_due(db: Session, budget: float = TURN_SECONDS) -> int:
    """One turn of the oldest campaign that needs work. Returns 1 when there was one."""
    now = clock.now()
    for old in db.scalars(select(Campaign).where(Campaign.secrets_enc.is_not(None), Campaign.finished_at < now - KEEP_SECRETS)):
        old.secrets_enc = None
    db.commit()
    c = db.scalar(select(Campaign).where(or_(
        (Campaign.status == "queued") & or_(Campaign.next_try_at.is_(None), Campaign.next_try_at <= now),
        (Campaign.status == "running") & (Campaign.heartbeat_at < now - STALE))).order_by(Campaign.id).limit(1))
    if c is None:
        return 0
    cid = c.id
    c.status, c.next_try_at = "running", None
    beat(db, c)
    try:
        done = _handler(c.kind).advance(db, c, time.monotonic() + budget)
        c = db.get(Campaign, cid)
        if done:
            finish(db, c)
        else:
            c.status = "queued"
            db.commit()
    except HTTPException as e:  # a rule refused it: trying again would be refused again
        _stopped(db, cid, str(e.detail), final=True)
    except Exception:  # noqa: BLE001 - recorded, and tried again later
        log.exception("Campaign %s stopped", cid)
        _stopped(db, cid, FAILED, final=False)
    return 1


# ---------------------------------------------------------------- what the screens ask

def _visible(db: Session, cu: CurrentUser, cid: int) -> Campaign:
    c = db.get(Campaign, cid)
    if c is None or not cu.has("recruitment.manage" if c.kind == "recruitment" else "assessments.manage"):
        raise HTTPException(404, "Campaign not found")
    return c


def out(db: Session, c: Campaign) -> dict:
    mail = {}
    if c.kind == "recruitment" and c.credentials:
        from ..recruitment.credentials import access_status
        ids = list(db.scalars(select(CandidateApplication.id).where(CandidateApplication.campaign_id == c.id)))
        mail = dict(Counter(access_status(db, ids).values()))
    return {"id": c.id, "kind": c.kind, "name": c.name, "status": c.status, "total": c.total, "accounts": c.accounts,
            "assignments": c.assignments, "papers": c.papers, "credentials": c.credentials, "emails": mail, "error": c.error,
            "job_id": c.job_id, "assessment_id": c.assessment_id, "instance_id": c.instance_id, "retrying": c.status == "queued" and c.tries > 0,
            "details_waiting": bool(c.secrets_enc) and c.status == "done",
            "created_at": clock.aware(c.created_at).isoformat() if c.created_at else None,
            "finished_at": clock.aware(c.finished_at).isoformat() if c.finished_at else None}


def get(db: Session, cu: CurrentUser, cid: int) -> dict:
    return out(db, _visible(db, cu, cid))


def recent(db: Session, cu: CurrentUser, kind: str) -> list[dict]:
    """Campaigns still being made, stopped, or with sign-in details waiting to be collected."""
    if not cu.has("recruitment.manage" if kind == "recruitment" else "assessments.manage"):
        raise HTTPException(403, "You do not have permission for this action")
    rows = db.scalars(select(Campaign).where(Campaign.kind == kind, or_(
        Campaign.status.in_(("queued", "running", "failed")), Campaign.secrets_enc.is_not(None))).order_by(Campaign.id.desc()).limit(20))
    return [out(db, c) for c in rows]


def retry(db: Session, cu: CurrentUser, cid: int) -> dict:
    c = _visible(db, cu, cid)
    if c.status != "failed":
        raise HTTPException(409, "Only a campaign that stopped can be tried again")
    if c.instance_id is None:
        raise HTTPException(409, "Nothing was created, so there is nothing to carry on. Create the examination again.")
    c.status, c.tries, c.error = "queued", 0, None
    audit(db, cu.id, "campaign.retry", "campaign", c.id)
    db.commit()
    return out(db, c)


def keep_secrets(c: Campaign, items: list[dict]) -> None:
    if items:
        c.secrets_enc = encrypt_str(json.dumps((json.loads(decrypt_str(c.secrets_enc)) if c.secrets_enc else []) + items))


def take_secrets(db: Session, cu: CurrentUser, cid: int) -> list[dict]:
    """The sign-in details that could not be e-mailed. Handed over once, then deleted."""
    c = _visible(db, cu, cid)
    if c.status != "done":
        raise HTTPException(409, "The sign-in details are ready when the campaign is finished")
    if not c.secrets_enc:
        raise HTTPException(410, "These sign-in details were already collected, or are more than a day old. For a candidate who "
                                 "needs them, use New sign-in details under Candidates.")
    items = json.loads(decrypt_str(c.secrets_enc))
    c.secrets_enc = None
    audit(db, cu.id, "campaign.credentials.collect", "campaign", c.id, new={"candidates": len(items)})
    db.commit()
    return items

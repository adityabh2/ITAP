"""Resumes: checked and stored encrypted at upload, read in the background, reviewed by a person.

One pipeline for new employees (HR) and for candidates (recruiters); the two never see each other's files. The original
is never changed: when reading fails the file stays, so the details can be typed in or the reading tried again."""
import difflib
import hashlib
import logging
import re
import threading
import time
from datetime import timedelta

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...integrations.ai import provider as ai_provider
from ...integrations.ai import resume_ai
from ...integrations.storage import evidence as storage
from ...database import session as db_session
from ...models import Resume, ResumeSkill, Skill, SystemSetting, User
from ...services.audit import audit
from ...utils import iso
from ..learning_modules.materials import extract, extension, safe_filename, validate_file
from .reader import find_skills, read

log = logging.getLogger("itap.resumes")
MAX_BYTES = 10 * 1024 * 1024
TYPES = (".pdf", ".docx", ".txt")
BATCH, TICK_BUDGET_S = 10, 5.0
SOON_BUDGET_S = 60.0  # how long one upload may keep reading what else is waiting
STUCK_AFTER = timedelta(minutes=10)
MAX_TRIES = 3  # interrupted this often: a file that brings the worker down must not do it for ever
UNREADABLE = "This file could not be read. Try again, or fill in the details by hand; the original is kept."
FIELDS = ("full_name", "email", "phone", "employee_code")

SETTING = "onboarding"
DEFAULTS = {"ai_resumes": False, "second_person": False, "create_accounts": True, "employee_resume": False,
            "auto_approve_enrollment": False, "match_by": ["email", "employee_code", "file_name"]}


def rules(db: Session) -> dict:
    """How onboarding behaves. Every default is the careful choice."""
    saved = db.scalar(select(SystemSetting.value).where(SystemSetting.key == SETTING)) or {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}


# ------------------------------------------------------------------------------------- upload

def check_upload(filename: str, data: bytes) -> tuple[str, str]:
    """(clean file name, content type), or 413/422 with the reason in plain words."""
    if extension(filename) not in TYPES:
        raise HTTPException(422, "Only PDF, DOCX and TXT resumes can be uploaded")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "A resume can be at most 10 MB")
    return safe_filename(filename[-190:]), validate_file(filename, data)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def store(db: Session, cu: CurrentUser, purpose: str, filename: str, data: bytes, **links) -> Resume:
    """Check, encrypt and queue one file. The caller commits."""
    name, ctype = check_upload(filename, data)
    r = Resume(organization_id=cu.user.organization_id, purpose=purpose, filename=name, content_type=ctype, size=len(data),
               sha256=digest(data), storage_key=storage.put("resumes", data), status="queued", uploaded_by=cu.id, **links)
    db.add(r)
    db.flush()
    audit(db, cu.id, "resume.upload", "resume", r.id, new={"purpose": purpose, "size": r.size, **links})
    return r


def forget(db: Session, r: Resume) -> None:
    """Delete a resume: the file, what was read from it and its skills."""
    if r.storage_key:
        storage.delete(r.storage_key)
    db.query(ResumeSkill).filter(ResumeSkill.resume_id == r.id).delete()
    db.delete(r)


def original(db: Session, cu: CurrentUser, r: Resume) -> bytes:
    """The uploaded file. Every look is written to the audit log."""
    try:
        data = storage.get(r.storage_key or "")
    except Exception:  # noqa: BLE001 - missing or undecryptable: say so plainly
        raise HTTPException(410, "The original file is no longer available") from None
    audit(db, cu.id, "resume.view", "resume", r.id)
    db.commit()
    return data


# ------------------------------------------------------------------------------------- reading

def catalogue(db: Session) -> dict[str, int]:
    return {n: i for i, n in db.execute(select(Skill.id, Skill.name).where(Skill.is_active.is_(True)))}


def _with_ai(text: str, found: list[dict], names: dict[str, int]) -> tuple[list[dict], bool]:
    """Skills an AI provider adds. Contact details are taken out first; a skill whose quote is not in the text is dropped."""
    from .reader import EMAIL, PHONE
    known = {s["name"].casefold() for s in found}
    by_key = {n.casefold(): n for n in names}
    clean = PHONE.sub("[phone]", EMAIL.sub("[e-mail]", text))
    who = read(text, clock.now().date())["full_name"]
    if who:
        clean = re.sub(re.escape(who), "[name]", clean, flags=re.I)
    items = resume_ai.find(clean)
    if items is None:
        return found, False
    flat = " ".join(clean.split()).casefold()
    for it in items[:60]:
        name, quote = " ".join(str(it.get("name") or "").split())[:150], " ".join(str(it.get("quote") or "").split())[:400]
        if not name or not quote or quote.casefold() not in flat or name.casefold() in known:
            continue
        known.add(name.casefold())
        name = by_key.get(name.casefold(), name)
        found.append({"name": name, "skill_id": names.get(name), "source": "explicit" if it.get("stated") and name.casefold() in quote.casefold() else "inferred",
                      "evidence": quote, "context": None, "confidence": "low", "level": None})
    return found, True


def read_file(db: Session, r: Resume) -> str | None:
    """Fill `r` from its file. Returns the reason when nothing could be read. Skills a person already decided on are kept."""
    try:
        out = extract(r.filename, storage.get(r.storage_key or ""))
    except Exception:  # noqa: BLE001 - storage or parser trouble is a failure of this file only
        log.exception("reading resume %s failed", r.id)
        return UNREADABLE
    if out.error or not out.text.strip():
        return out.error or "No text was found in this file"
    names = catalogue(db)
    found, method = find_skills(out.text, names), "rules"
    if rules(db)["ai_resumes"] and ai_provider.active():
        found, used = _with_ai(out.text, found, names)
        method = "ai" if used else "rules"
    r.data, r.method = read(out.text, clock.now().date()), method
    db.query(ResumeSkill).filter(ResumeSkill.resume_id == r.id, ResumeSkill.status == "pending").delete()
    db.flush()
    kept = {n.casefold() for n in db.scalars(select(ResumeSkill.name).where(ResumeSkill.resume_id == r.id))}
    db.add_all(ResumeSkill(resume_id=r.id, **s) for s in found if s["name"].casefold() not in kept)
    return None


def process(db: Session, r: Resume) -> None:
    """Read one resume and tell the person or application it belongs to. Commits."""
    problem = read_file(db, r)
    r.status, r.error, r.processed_at = "failed" if problem else "ready", problem, clock.now()
    db.flush()
    if r.purpose == "employee":
        from .service import resume_read
        resume_read(db, r)
    else:
        from ..recruitment.resumes import resume_read
        resume_read(db, r)
    db.commit()


def process_queue(db: Session) -> int:
    """Read waiting resumes one at a time, a few seconds per turn. A resume left half-read by a crash is taken again; one
    that fails is marked with the reason and the others carry on. Called by the worker and right after an upload: each
    file is claimed in one statement, so two readers never take the same one."""
    until, n = time.monotonic() + TICK_BUDGET_S, 0
    while n < BATCH and time.monotonic() < until:
        now = clock.now()
        waiting = or_(Resume.status == "queued", (Resume.status == "processing") & (Resume.started_at < now - STUCK_AFTER))
        rid = db.scalar(select(Resume.id).where(waiting).order_by(Resume.id).limit(1))
        if rid is None:
            break
        mine = db.execute(update(Resume).where(Resume.id == rid, waiting).values(tries=Resume.tries + 1, started_at=now, status="processing")
                          .execution_options(synchronize_session=False)).rowcount
        if not mine:  # somebody else took it in between
            db.rollback()
            continue
        n += 1
        r = db.get(Resume, rid, populate_existing=True)
        if r.record_id:
            from ...models import OnboardingRecord
            db.execute(update(OnboardingRecord).where(OnboardingRecord.id == r.record_id, OnboardingRecord.status == "uploaded")
                       .values(status="processing"))
        given_up = r.tries > MAX_TRIES
        db.commit()
        try:
            if given_up:
                raise RuntimeError("interrupted too often")
            process(db, r)
        except Exception:  # noqa: BLE001 - one bad file never stops the others
            log.exception("resume %s failed", rid)
            db.rollback()
            db.execute(update(Resume).where(Resume.id == rid).values(status="failed", error=UNREADABLE, processed_at=clock.now()))
            if r.record_id:
                from ...models import OnboardingRecord
                db.execute(update(OnboardingRecord).where(OnboardingRecord.id == r.record_id, OnboardingRecord.status.in_(("uploaded", "processing")))
                           .values(status="failed", error=UNREADABLE))
            db.commit()
    return n


_reading = threading.Lock()


def read_soon() -> None:
    """Runs after the answer to an upload was sent, so a resume is read at once instead of at the worker's next turn. One
    reader per process: the one already at work also takes what arrives meanwhile, and the worker takes anything left."""
    if not _reading.acquire(blocking=False):
        return
    try:
        from ...workers.worker import disabled_jobs
        until = time.monotonic() + SOON_BUDGET_S
        with db_session.SessionLocal() as db:
            if "read_resumes" in disabled_jobs(db):  # switched off in the Automation Center
                return
            while time.monotonic() < until and process_queue(db):
                pass
    except Exception:  # noqa: BLE001 - the upload is saved; the worker reads it
        log.exception("reading right after the upload failed")
    finally:
        _reading.release()


def again(db: Session, cu: CurrentUser, r: Resume) -> None:
    """Queue a resume to be read once more. The caller commits."""
    if r.status in ("queued", "processing"):
        raise HTTPException(409, "This resume is already being read")
    r.status, r.error, r.tries, r.started_at = "queued", None, 0, None
    audit(db, cu.id, "resume.retry", "resume", r.id)


# ------------------------------------------------------------------------------------- skills

class SkillReviewIn(BaseModel):
    status: str | None = Field(None, pattern="^(pending|approved|rejected)$")
    skill_id: int | None = None  # the catalogue skill this really is
    add_to_catalogue: bool = False  # approve it as a new catalogue skill
    level: int | None = Field(None, ge=1, le=3)


class SkillAddIn(BaseModel):
    skill_id: int
    level: int | None = Field(None, ge=1, le=3)


def suggest(name: str, names: dict[str, int]) -> dict | None:
    """The closest catalogue skill for a name that is not in it. A suggestion only; a person decides."""
    keys = {n.casefold(): n for n in names}
    hit = difflib.get_close_matches(name.casefold(), list(keys), n=1, cutoff=0.78)
    if not hit:
        first = [k for k in keys if len(name) > 3 and (k.startswith(name.casefold() + " ") or name.casefold().startswith(k + " "))]
        hit = sorted(first, key=len)[:1]
    return {"skill_id": names[keys[hit[0]]], "name": keys[hit[0]]} if hit else None


def skills_out(db: Session, resume_id: int, evidence: bool = True) -> list[dict]:
    rows = list(db.scalars(select(ResumeSkill).where(ResumeSkill.resume_id == resume_id)))
    names = catalogue(db)
    title = dict(db.execute(select(Skill.id, Skill.name).where(Skill.id.in_({x.skill_id for x in rows if x.skill_id} | {-1}))).all())
    who = dict(db.execute(select(User.id, User.full_name).where(User.id.in_({x.reviewed_by for x in rows if x.reviewed_by} | {-1}))).all())
    order = {"high": 0, "medium": 1, "low": 2}
    rows.sort(key=lambda x: (x.status == "rejected", x.source == "inferred", order.get(x.confidence, 3), x.name.casefold()))
    return [{"id": x.id, "name": x.name, "skill_id": x.skill_id, "skill": title.get(x.skill_id), "source": x.source, "level": x.level,
             "confidence": x.confidence, "status": x.status, "reviewed_by": who.get(x.reviewed_by), "reviewed_at": iso(x.reviewed_at),
             "needs_check": x.source == "inferred" or x.skill_id is None or x.confidence == "low",
             **({"evidence": x.evidence, "context": x.context} if evidence else {}),
             "suggestion": suggest(x.name, names) if x.skill_id is None and x.status == "pending" else None} for x in rows]


def _new_skill(db: Session, cu: CurrentUser, name: str) -> Skill:
    s = db.scalar(select(Skill).where(func.lower(Skill.name) == name.lower()))
    if s is None:
        s = Skill(name=name)
        db.add(s)
        db.flush()
        audit(db, cu.id, "skill.create", "skill", s.id, new={"name": name, "from": "resume"})
    elif not s.is_active:
        raise HTTPException(409, f"“{s.name}” is in the catalogue but switched off. Switch it on in the skill catalogue first.")
    return s


def review_skill(db: Session, cu: CurrentUser, r: Resume, skill_row_id: int, body: SkillReviewIn) -> None:
    """Correct, approve or remove one skill. Approval always points at a catalogue skill. The caller commits."""
    x = db.get(ResumeSkill, skill_row_id)
    if x is None or x.resume_id != r.id:
        raise HTTPException(404, "Skill not found on this resume")
    old = {"skill_id": x.skill_id, "status": x.status, "level": x.level}
    if body.skill_id is not None:
        s = db.get(Skill, body.skill_id)
        if s is None or not s.is_active:
            raise HTTPException(422, "Choose an active skill from the catalogue")
        x.skill_id = s.id
    elif body.add_to_catalogue and x.skill_id is None:
        x.skill_id = _new_skill(db, cu, x.name).id
    if "level" in body.model_fields_set:
        x.level = body.level
    if body.status:
        if body.status == "approved" and x.skill_id is None:
            raise HTTPException(409, f"“{x.name}” is not in the skill catalogue. Choose the matching skill or add it to the catalogue first.")
        x.status = body.status
        x.reviewed_by, x.reviewed_at = (None, None) if body.status == "pending" else (cu.id, clock.now())
    audit(db, cu.id, "resume.skill.review", "resume", r.id, old, {"skill": x.name, "skill_id": x.skill_id, "status": x.status, "level": x.level})


def approve_clear(db: Session, cu: CurrentUser, r: Resume) -> int:
    """Approve every skill the resume names outright under a job or project and the catalogue knows. The rest still need a look."""
    rows = list(db.scalars(select(ResumeSkill).where(ResumeSkill.resume_id == r.id, ResumeSkill.status == "pending", ResumeSkill.skill_id.is_not(None),
                                                     ResumeSkill.source == "explicit", ResumeSkill.confidence != "low")))
    for x in rows:
        x.status, x.reviewed_by, x.reviewed_at = "approved", cu.id, clock.now()
    if rows:
        audit(db, cu.id, "resume.skill.approve_clear", "resume", r.id, new={"skills": [x.name for x in rows]})
    return len(rows)


def add_skill(db: Session, cu: CurrentUser, r: Resume, body: SkillAddIn) -> None:
    """A skill the reviewer knows about although the resume was not read that way."""
    s = db.get(Skill, body.skill_id)
    if s is None or not s.is_active:
        raise HTTPException(422, "Choose an active skill from the catalogue")
    if db.scalar(select(ResumeSkill.id).where(ResumeSkill.resume_id == r.id, or_(ResumeSkill.skill_id == s.id, ResumeSkill.name == s.name),
                                              ResumeSkill.status != "rejected")):
        raise HTTPException(409, f"“{s.name}” is already on the list")
    db.query(ResumeSkill).filter(ResumeSkill.resume_id == r.id, ResumeSkill.name == s.name).delete()
    db.add(ResumeSkill(resume_id=r.id, skill_id=s.id, name=s.name, source="added", evidence="Added by the reviewer", confidence="medium", level=body.level,
                       status="approved", reviewed_by=cu.id, reviewed_at=clock.now()))
    audit(db, cu.id, "resume.skill.add", "resume", r.id, new={"skill": s.name})


def resume_out(db: Session, r: Resume | None, skills: bool = False) -> dict | None:
    if r is None:
        return None
    out = {"id": r.id, "filename": r.filename, "size": r.size, "status": r.status, "error": r.error, "method": r.method, "tries": r.tries,
           "uploaded_at": iso(r.created_at), "started_at": iso(r.started_at), "processed_at": iso(r.processed_at)}
    return {**out, "data": r.data, "skills": skills_out(db, r.id)} if skills else out

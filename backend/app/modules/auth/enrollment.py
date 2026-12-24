"""Employee enrollment: the company's employee code, a proven work e-mail, a short profile, then HR.

start -> (a six-digit code by e-mail) verify -> profile -> finish. The browser holds one random ticket for the whole
process; only its hash is stored, and so is only a keyed hash of the six digits. The code is compared with HR's own
records: employees who have one on file, and people being brought in under People & Onboarding. Somebody who is not
there may ask HR for an exception. Nobody is let in by this module unless HR switched automatic approval on, and then
only a person on the records whose e-mail was proven. No second employee record is ever made."""
import hashlib
import hmac
import secrets
from datetime import timedelta
from types import SimpleNamespace

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.config import settings
from ...core.crypto import encrypt_str
from ...core.exceptions import AppError
from ...core.security import CurrentUser, hash_token, new_token
from ...models import (Department, Designation, EmployeeProfile, Enrollment, OnboardingRecord, Organization, OrganizationSettings, RegistrationRequest,
                       Role, Skill, User, UserRole, UserTopic)
from ...schemas.common import Email
from ...services.audit import audit
from ..expertise import service as expertise
from ..expertise.schemas import MAX_TOPICS, Details, Levels
from ..learning_modules.materials import extract
from ..notifications.service import can_send_email, queue_email
from ..onboarding.reader import find_skills
from ..onboarding.resumes import catalogue, check_upload, rules

CODE_MINUTES, TICKET_HOURS, MAX_TRIES = 10, 2, 5
NO_MATCH = "This employee code and work e-mail do not match HR's records. Check both, or ask HR to look into it."
WAITING_ACCOUNT = ("invited", "pending_activation")  # added by HR, never signed in


class StartIn(BaseModel):
    employee_code: str = Field(min_length=1, max_length=64)
    email: Email
    registration_code: str | None = Field(None, max_length=64)
    exception: bool = False  # not on HR's records: ask HR to look into it


class VerifyIn(BaseModel):
    ticket: str = Field(min_length=10, max_length=200)
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class TicketIn(BaseModel):
    ticket: str = Field(min_length=10, max_length=200)


class FinishIn(TicketIn):
    full_name: str = Field(min_length=2, max_length=200)
    department_id: int | None = None
    designation_id: int | None = None
    new_designation: str | None = Field(None, max_length=150)  # not in the list: HR decides whether to add it
    topics: list[str] = Field(default_factory=list, max_length=MAX_TOPICS)
    levels: Levels = Field(default_factory=dict, max_length=MAX_TOPICS)
    details: Details = Field(default_factory=dict, max_length=MAX_TOPICS)


def _digest(ticket_hash: str, code: str) -> str:
    return hmac.new(settings.secret_key.encode(), f"{ticket_hash}:{code}".encode(), hashlib.sha256).hexdigest()


def _open(db: Session) -> OrganizationSettings:
    s = db.scalar(select(OrganizationSettings))
    if not s or not s.allow_self_registration:
        raise HTTPException(403, "Employee enrollment is switched off. Ask your HR team for an invitation.")
    return s


def _latest_request(db: Session, user_id: int) -> RegistrationRequest | None:
    return db.scalar(select(RegistrationRequest).where(RegistrationRequest.user_id == user_id).order_by(RegistrationRequest.id.desc()).limit(1))


def _on_file(db: Session, code: str, email: str) -> tuple[bool, User | None, OnboardingRecord | None]:
    """(on HR's records with this e-mail, their account, the record HR is preparing). An e-mail HR never noted down is accepted:
    the code is on file, the address is proven next, and HR sees that it is new."""
    owner = db.execute(select(User, EmployeeProfile).join(EmployeeProfile, EmployeeProfile.user_id == User.id).where(
        func.lower(EmployeeProfile.employee_code) == code, User.status.not_in(("deleted", "candidate")))).first()
    if owner is not None:
        return (True, owner[0], None) if owner[0].email.lower() == email else (False, None, None)
    r = db.scalar(select(OnboardingRecord).where(func.lower(OnboardingRecord.employee_code) == code, OnboardingRecord.status != "rejected")
                  .order_by(OnboardingRecord.id.desc()).limit(1))
    if r is None or (r.email and r.email.lower() != email):
        return False, None, None
    return True, db.get(User, r.user_id) if r.user_id else None, r


def _send_code(db: Session, e: Enrollment) -> None:
    code = f"{secrets.randbelow(10 ** 6):06d}"
    e.code_hash, e.tries, e.code_expires_at = _digest(e.ticket_hash, code), 0, clock.now() + timedelta(minutes=CODE_MINUTES)
    queue_email(db, "enrollment_code", SimpleNamespace(id=None, email=e.email, full_name="there"), {"code_enc": encrypt_str(code), "minutes": CODE_MINUTES},
                dedupe_key=f"email:enroll:{e.id}:{e.code_hash[:16]}")


def start(db: Session, body: StartIn, ip: str | None) -> dict:
    s = _open(db)
    if s.require_registration_code and (body.registration_code or "").strip() != (s.registration_code or ""):
        raise HTTPException(403, "The organisation code is not correct")
    code, email = body.employee_code.strip(), body.email.lower()
    known, user, record = _on_file(db, code.lower(), email)
    by_mail = db.scalar(select(User).where(func.lower(User.email) == email))
    if known and user is not None:
        if user.status == "active":
            raise AppError(409, "You already have an account. Sign in, or use Forgot password if you need a new one.", code="has_account")
        req = _latest_request(db, user.id)
        if req is not None and req.status in ("pending", "under_review"):
            return {"state": "waiting", "status": req.status}
        if user.status in ("inactive", "rejected"):
            raise HTTPException(409, "HR has closed access for this employee code. Please speak to your HR team.")
    elif by_mail is not None:
        # Known by e-mail only. The code is wrong, or this is an exception request that HR already has.
        req = _latest_request(db, by_mail.id)
        if not (req and (req.employee_code or "").lower() == code.lower() and by_mail.status == "pending_approval" and req.status in RegistrationRequest.OPEN):
            raise AppError(409, NO_MATCH, code="not_on_record")
        if req.status != "more_info":
            return {"state": "waiting", "status": req.status}
        user, body.exception = by_mail, True
    elif not known and not body.exception:
        audit(db, None, "auth.enroll_refused", "enrollment", None, new={"employee_code": code}, ip=ip)
        db.commit()
        raise AppError(409, NO_MATCH, code="not_on_record")
    ticket, hashed = new_token()
    e = Enrollment(email=email, employee_code=code, on_roster=known, user_id=user.id if user else None, record_id=record.id if record else None,
                   ticket_hash=hashed, tries=0, expires_at=clock.now() + timedelta(hours=TICKET_HOURS))
    db.add(e)
    db.flush()
    mail = can_send_email(db)
    if mail:
        _send_code(db, e)
    db.commit()
    # Without a mail server nobody could ever receive a code: HR confirms the person instead, and is told so.
    return {"state": "verify" if mail else "profile", "ticket": ticket, "email": email, "minutes": CODE_MINUTES}


def _ticket(db: Session, raw: str, lock: bool = False) -> Enrollment:
    stmt = select(Enrollment).where(Enrollment.ticket_hash == hash_token(raw))
    e = db.scalar(stmt.with_for_update() if lock else stmt)
    if e is None or e.finished_at or clock.aware(e.expires_at) <= clock.now():
        raise AppError(410, "This enrollment has ended. Please start again.", code="enrollment_ended")
    return e


def resend(db: Session, raw: str) -> dict:
    e = _ticket(db, raw)
    if e.verified_at or not can_send_email(db):
        raise HTTPException(409, "No code is needed")
    _send_code(db, e)
    db.commit()
    return {"ok": True}


def verify(db: Session, body: VerifyIn) -> dict:
    e = _ticket(db, body.ticket, lock=True)
    if e.verified_at:
        return {"state": "profile"}
    if e.tries >= MAX_TRIES or not e.code_hash or clock.aware(e.code_expires_at) <= clock.now():
        raise HTTPException(409, "This code has expired. Ask for a new one.")
    e.tries += 1
    if not hmac.compare_digest(e.code_hash, _digest(e.ticket_hash, body.code)):
        db.commit()  # the wrong try counts even though the answer is an error
        raise HTTPException(422, "That is not the code we sent" if e.tries < MAX_TRIES else "Too many wrong codes. Ask for a new one.")
    e.verified_at, e.code_hash = clock.now(), None
    db.commit()
    return {"state": "profile"}


def _proven(db: Session, e: Enrollment) -> Enrollment:
    if e.verified_at is None and can_send_email(db):
        raise HTTPException(409, "Verify your work e-mail first")
    return e


def _hr_values(db: Session, e: Enrollment) -> dict:
    """What HR already recorded about the person. It stays: the employee fills only what is missing."""
    user, record = db.get(User, e.user_id) if e.user_id else None, db.get(OnboardingRecord, e.record_id) if e.record_id else None
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user.id)) if user else None
    return {"full_name": (user.full_name if user else None) or (record.full_name if record else None),
            "department_id": (prof.department_id if prof else None) or (record.department_id if record else None),
            "designation_id": (prof.designation_id if prof else None) or (record.designation_id if record else None),
            "manager_id": record.manager_id if record else None}


def profile(db: Session, raw: str) -> dict:
    """The profile form: what HR knows, the lists to choose from and the skills the catalogue has."""
    e = _proven(db, _ticket(db, raw))
    def names(model):
        return [{"id": i, "name": n} for i, n in db.execute(select(model.id, model.name).where(model.is_active.is_(True)).order_by(model.name))]
    return {"email": e.email, "employee_code": e.employee_code, "on_roster": e.on_roster, "email_verified": e.verified_at is not None,
            "resume": rules(db)["employee_resume"], "known": _hr_values(db, e), "departments": names(Department), "designations": names(Designation),
            "skills": [n for n, in db.execute(select(Skill.name).where(Skill.is_active.is_(True)).order_by(Skill.name).limit(500))],
            "topics": expertise.topics_of(db, e.user_id)["topics"] if e.user_id else []}


def suggest_skills(db: Session, raw: str, filename: str, data: bytes) -> dict:
    """Skills a resume mentions, for the person to pick from. Read in memory only; the file is not kept."""
    _proven(db, _ticket(db, raw))
    if not rules(db)["employee_resume"]:
        raise HTTPException(403, "Your organisation does not ask for resumes here")
    name, _ = check_upload(filename, data)
    out = extract(name, data)
    if out.error or not out.text.strip():
        raise HTTPException(422, out.error or "No text was found in this file")
    return {"skills": [{"name": s["name"], "level": s["level"], "evidence": s["evidence"]} for s in find_skills(out.text, catalogue(db))[:40]]}


def finish(db: Session, body: FinishIn, ip: str | None) -> dict:
    """Send the profile to HR. Everything the person says stays a statement of theirs until HR approves."""
    from .service import _tell_approvers, approve_registration
    e = _proven(db, _ticket(db, body.ticket, lock=True))
    hr = _hr_values(db, e)
    dept, desig = hr["department_id"] or body.department_id, hr["designation_id"] or body.designation_id
    wanted = expertise.clean(body.new_designation or "") or None
    for value, model, label in ((dept, Department, "department"), (desig, Designation, "designation")):
        if value and not db.scalar(select(model.id).where(model.id == value, or_(model.is_active.is_(True), model.id == hr[f"{label}_id"]))):
            raise HTTPException(422, f"Unknown {label}")
    if not dept and db.scalar(select(Department.id).where(Department.is_active.is_(True)).limit(1)):
        raise HTTPException(422, "Choose your department")
    if not desig and wanted:  # the same title in other words is the one HR already has
        desig = db.scalar(select(Designation.id).where(func.lower(Designation.name) == wanted.lower(), Designation.is_active.is_(True)))
        wanted = None if desig else wanted
    if not desig and not wanted and db.scalar(select(Designation.id).where(Designation.is_active.is_(True)).limit(1)):
        raise HTTPException(422, "Choose your designation, or tell HR which one is missing")
    if not any(expertise.clean(t) for t in body.topics):
        raise HTTPException(422, "Add at least one skill you work with")
    user = db.get(User, e.user_id) if e.user_id else db.scalar(select(User).where(func.lower(User.email) == e.email))
    if user is not None and user.id != e.user_id:
        raise HTTPException(409, "This enrollment was already sent. HR has it.")
    name = body.full_name.strip()
    if user is None:
        org = db.scalar(select(Organization))
        user = User(organization_id=org.id, email=e.email, full_name=name, password_hash=None, status="pending_approval")
        db.add(user)
        db.flush()
        free = not db.scalar(select(EmployeeProfile.id).where(func.lower(EmployeeProfile.employee_code) == e.employee_code.lower()))
        # A code HR has not confirmed stays on the request: writing it down here would put the person on the records.
        db.add(EmployeeProfile(user_id=user.id, employee_code=e.employee_code if free and e.on_roster else None))
        db.add(UserRole(user_id=user.id, role_id=db.scalar(select(Role.id).where(Role.code == "employee"))))
        db.flush()
        record = db.get(OnboardingRecord, e.record_id) if e.record_id else None
        if record is not None and record.user_id is None:
            record.user_id = user.id  # HR's record and this account are one person; approving it makes no second account
            prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user.id))
            prof.joining_date, prof.phone, prof.manager_id = record.joining_date, record.phone, record.manager_id
    else:
        user.full_name = user.full_name if hr["full_name"] and e.on_roster else name
    user.email_verified = user.email_verified or e.verified_at is not None
    expertise.set_topics(db, CurrentUser(user, set(), set()), user.id, body.topics, body.levels, body.details, commit=False)
    req = _latest_request(db, user.id)
    if req is None or req.status not in RegistrationRequest.OPEN:
        req = RegistrationRequest(user_id=user.id)
        db.add(req)
    req.status, req.employee_code, req.on_roster = "pending", e.employee_code, e.on_roster
    req.requested_department_id, req.requested_designation_id, req.requested_designation_name = dept, desig, wanted
    db.flush()
    e.finished_at, e.user_id = clock.now(), user.id
    audit(db, None, "auth.enroll", "user", user.id, new={"employee_code": e.employee_code, "on_roster": e.on_roster, "email_verified": e.verified_at is not None}, ip=ip)
    if e.on_roster and e.verified_at and not wanted and rules(db)["auto_approve_enrollment"]:
        approve_registration(db, req, None)
        state = "active"
    else:
        queue_email(db, "registration_received", user, {}, dedupe_key=f"email:regrecv:{user.id}:{req.id}:{e.id}")
        _tell_approvers(db, user, req)
        state = "pending"
    db.commit()
    return {"status": state}


def purge(db: Session) -> int:
    """Worker job: enrollments nobody finished hold an e-mail address and nothing useful; they go after a day."""
    n = db.query(Enrollment).filter(Enrollment.expires_at < clock.now() - timedelta(days=1)).delete(synchronize_session=False)
    db.commit()
    return n


def topics_for_review(db: Session, user_ids: list[int]) -> dict[int, list[dict]]:
    """{user id: the skills they declared}, for the person who decides."""
    from ...models import ExpertiseTopic
    out: dict[int, list[dict]] = {}
    for uid, name, level, years, note in db.execute(select(UserTopic.user_id, ExpertiseTopic.name, UserTopic.level, UserTopic.years, UserTopic.note).join(
            ExpertiseTopic, ExpertiseTopic.id == UserTopic.topic_id).where(UserTopic.user_id.in_(user_ids or [-1])).order_by(ExpertiseTopic.key)):
        out.setdefault(uid, []).append({"name": name, "level": level, "years": years, "note": note})
    return out

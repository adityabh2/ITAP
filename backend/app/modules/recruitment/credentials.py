"""A candidate's one-time sign-in for one examination.

* One per application and examination: a temporary password, an access code or a personal link, as HR chose. Random, and
  only a salted scrypt hash is kept. The secret itself exists in two places for a moment: encrypted in the e-mail queue
  until that message is sent (then it is removed), or once on the recruiter's screen when no mail server is set up.
* It opens the examination once. The sign-in that uses it gets a session for this examination, which survives a reload and
  a closed browser. Whoever loses that session asks the recruiter; there is no second use.
* A new one cancels the old one, its session and any unsent message. The account, the assignment and the attempt stay the
  same, so the candidate carries on where they were."""
import hashlib
import hmac
import re
import secrets
from datetime import timedelta

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from ...core import clock
from ...core.crypto import encrypt_str
from ...core.exceptions import AppError
from ...core.rate_limit import check_auth_rate, record_login_failure
from ...core.security import CurrentUser, create_access_token
from ...models import (AssessmentInstance, Candidate, CandidateApplication, CandidateCredential,
                       EmailNotificationJob, JobOpening, SystemSetting, User)
from ...services.audit import audit
from ...services.scheduler import message_context
from ..notifications.service import can_send_email, frontend_link, queue_email
from .common import NEXT, get_application_or_404, job_scope

LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"   # no I or O, and no 0 or 1 below: easy to read and type
DIGITS = "23456789"
PREFIX = "TV-CND-"
PASSWORD_LENGTH = 14
LOGIN_PATH = "/candidate/login"
WRONG = "The e-mail address and the access details do not match"
USED = "This one-time sign-in was already used. Carry on in the browser you signed in with, or ask the recruiter for a new one."
OPENS_EARLY = timedelta(minutes=30)      # sign in this long before the start: time to check the camera and read the rules
SESSION_HOURS = 12                       # longer than the longest examination
SESSION_GRACE = timedelta(minutes=15)    # after closing: enough to see that the answers were handed in
SETTING = "recruitment_access"
DEFAULTS = {"method": "password", "valid_hours": None}


class PolicyIn(BaseModel):
    method: str = Field("password", pattern="^(password|code|link)$")
    valid_hours: int | None = Field(None, ge=1, le=24 * 60)  # after sending (or after the opening, when that is later); None: until it closes


def policy(db: Session) -> dict:
    saved = db.scalar(select(SystemSetting.value).where(SystemSetting.key == SETTING)) or {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}


def set_policy(db: Session, cu: CurrentUser, body: PolicyIn) -> dict:
    row, old = db.scalar(select(SystemSetting).where(SystemSetting.key == SETTING)), policy(db)
    if row is None:
        db.add(SystemSetting(key=SETTING, value=body.model_dump()))
    else:
        row.value = body.model_dump()
    audit(db, cu.id, "recruitment.access_policy", "system_setting", SETTING, old, body.model_dump())
    db.commit()
    return policy(db)


def new_username() -> str:
    return PREFIX + "".join(secrets.choice(LETTERS + DIGITS) for _ in range(8))


def new_password() -> str:
    pools = (LETTERS, LETTERS.lower().replace("l", ""), DIGITS)
    chars = [secrets.choice(p) for p in pools] + [secrets.choice("".join(pools)) for _ in range(PASSWORD_LENGTH - len(pools))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def new_code() -> str:
    raw = "".join(secrets.choice(LETTERS + DIGITS) for _ in range(10))
    return f"{raw[:5]}-{raw[5:]}"


def _hash(password: str, salt: str) -> str:
    # The password is long and random, so a light scrypt is enough and hundreds can be issued at once.
    return hashlib.scrypt(password.encode(), salt=salt.encode(), n=2 ** 12, r=8, p=1).hex()


def _matches(password: str, stored: str) -> bool:
    """The secret as typed, or an access code typed in small letters or without its dash."""
    salt, digest = stored.split("$", 1)
    plain = re.sub(r"[\s-]", "", password).upper()
    return any([hmac.compare_digest(_hash(x, salt), digest) for x in (password.strip(), f"{plain[:5]}-{plain[5:]}")])


def issue(db: Session, actor_id: int | None, app: CandidateApplication, cand: Candidate, inst: AssessmentInstance,
          reissue: bool = False) -> dict:
    """A one-time sign-in for one application, e-mailed when a mail server is set up. The caller commits.
    The secret is in the answer only when nothing could be e-mailed: otherwise nobody but the candidate ever sees it."""
    rule = policy(db)
    username, salt = new_username(), secrets.token_hex(8)
    password = new_code() if rule["method"] == "code" else new_password()
    closes, now = clock.aware(inst.closes_at), clock.now()
    expires = min(closes, max(now, clock.aware(inst.opens_at)) + timedelta(hours=rule["valid_hours"])) if rule["valid_hours"] else closes
    cred = CandidateCredential(application_id=app.id, instance_id=inst.id, user_id=cand.user_id, username=username,
                               password_hash=f"{salt}${_hash(password, salt)}", reissue=reissue, issued_at=now, expires_at=expires, created_by=actor_id)
    db.add(cred)
    db.flush()
    link = frontend_link(LOGIN_PATH)
    if rule["method"] == "link":  # after the #, so it never reaches a server log
        link += f"#{username}.{password}"
    if can_send_email(db):
        user, job = db.get(User, cand.user_id), db.get(JobOpening, app.job_id)
        ctx, _ = message_context(db, inst, user)
        how = ("The link above is personal and signs you in. Open it when you are ready to take the assessment." if rule["method"] == "link"
               else f"E-mail: {cand.email}\n{'Access code' if rule['method'] == 'code' else 'Temporary password'}: {password}")
        key = f"email:candidate:{inst.id}:{user.id}:{cred.id}"
        queue_email(db, "candidate_access", user, {**ctx, "job": job.title, "username": username, "expires_at": _local(expires, inst, db), "access_enc": encrypt_str(how),
                                                   "password_enc": encrypt_str(password), "link_enc": encrypt_str(link)}, dedupe_key=key)
        cred.email_job_id = db.scalar(select(EmailNotificationJob.id).where(EmailNotificationJob.dedupe_key == key))
    out = {"application_id": app.id, "candidate": cand.full_name, "email": cand.email, "username": username, "method": rule["method"],
           "expires_at": expires.isoformat(), "closes_at": closes.isoformat(), "emailed": cred.email_job_id is not None}
    return out if out["emailed"] else {**out, "password": password, "login_url": link}


def _local(at, inst: AssessmentInstance, db: Session) -> str:
    from zoneinfo import ZoneInfo

    from ...models import Organization
    tz = db.scalar(select(Organization.timezone)) or "UTC"
    return f"{at.astimezone(ZoneInfo(tz)):%d %b %Y, %H:%M} ({tz})"


def revoke(db: Session, app: CandidateApplication) -> int:
    """Cancel everything that opens this application's examination: sign-ins, their sessions and unsent messages. The caller commits."""
    live = list(db.scalars(select(CandidateCredential).where(CandidateCredential.application_id == app.id,
                                                             CandidateCredential.revoked_at.is_(None))))
    for c in live:
        c.revoked_at = clock.now()
        job = db.get(EmailNotificationJob, c.email_job_id) if c.email_job_id else None
        if job is not None and job.status in ("queued", "failed"):
            job.status, job.last_error = "cancelled", "Replaced or withdrawn before it was sent"
            job.context = {k: v for k, v in (job.context or {}).items() if not k.endswith("_enc")}
    return len(live)


def remind(db: Session, cu: CurrentUser, instance_id: int, only: list[int] | None) -> dict:
    """Remind candidates who have not started. The password is not repeated: only its hash exists."""
    from .results import sync_stages
    rows = db.execute(select(CandidateApplication, Candidate, JobOpening).join(Candidate, Candidate.id == CandidateApplication.candidate_id)
                      .join(JobOpening, JobOpening.id == CandidateApplication.job_id)
                      .where(CandidateApplication.instance_id == instance_id, *job_scope(cu))).all()
    inst = db.get(AssessmentInstance, instance_id)
    if inst is None or not rows:
        raise HTTPException(404, "Assessment not found")
    if inst.status != "scheduled" or clock.aware(inst.closes_at) <= clock.now():
        raise HTTPException(409, "This assessment has closed")
    if not can_send_email(db):
        raise HTTPException(409, "E-mail delivery is not set up, so nobody can be reminded. An administrator can set it up under Settings.")
    status = sync_stages(db, [a for a, _, _ in rows])
    live = dict(db.execute(select(CandidateCredential.application_id, CandidateCredential.username).where(
        CandidateCredential.instance_id == instance_id, CandidateCredential.revoked_at.is_(None))).all())  # used ones too: that person is signed in
    sent = already = 0
    for app, cand, job in rows:
        if (only is not None and app.id not in only) or app.id not in live or not NEXT[app.stage] or (status.get(app.id) or {}).get("status") != "pending":
            continue
        user = db.get(User, cand.user_id)
        ctx, _ = message_context(db, inst, user)
        new = queue_email(db, "candidate_reminder", user, {**ctx, "job": job.title, "username": live[app.id], "link": frontend_link(LOGIN_PATH)},
                          dedupe_key=f"email:nudge:{inst.id}:{user.id}:{clock.now():%Y%m%d%H}")
        sent, already = sent + new, already + (not new)
    audit(db, cu.id, "recruitment.assessment.remind", "assessment_instance", inst.id, new={"reminded": sent})
    db.commit()
    return {"reminded": sent, "already": already}


def reissue(db: Session, cu: CurrentUser, app_id: int) -> dict:
    """Lost, used or leaked access: a new one-time sign-in. The old one and its session stop working at once, the attempt is kept."""
    app, _ = get_application_or_404(db, cu, app_id)
    cand = db.get(Candidate, app.candidate_id)
    inst = db.get(AssessmentInstance, app.instance_id) if app.instance_id else None
    if inst is None or not cand.user_id:
        raise HTTPException(409, "This candidate has no assessment yet. Create the recruitment assessment for the job first.")
    if not NEXT[app.stage]:
        raise HTTPException(409, f"This application is {app.stage}, so no new access can be given")
    if inst.status != "scheduled" or clock.aware(inst.closes_at) <= clock.now():
        raise HTTPException(409, "This assessment has closed, so no new access can be given")
    replaced = revoke(db, app)
    out = issue(db, cu.id, app, cand, inst, reissue=True)
    audit(db, cu.id, "recruitment.credentials.reissue", "candidate_application", app.id,
          new={"username": out["username"], "replaced": replaced, "emailed": out["emailed"]})
    db.commit()
    return out


def withdraw(db: Session, cu: CurrentUser, app_id: int) -> dict:
    """Take the invitation's sign-in back without giving a new one. The assignment and any attempt stay as they are."""
    app, _ = get_application_or_404(db, cu, app_id)
    n = revoke(db, app)
    if not n:
        raise HTTPException(409, "This candidate has no working sign-in to revoke")
    audit(db, cu.id, "recruitment.credentials.revoke", "candidate_application", app.id, new={"revoked": n})
    db.commit()
    return {"revoked": n}


def withdraw_many(db: Session, cu: CurrentUser, app_ids: list[int]) -> dict:
    """The same for several candidates. Those without a working sign-in, or on a job the caller may not see, are skipped."""
    ids, done = set(app_ids), []
    for app in db.scalars(select(CandidateApplication).join(JobOpening, JobOpening.id == CandidateApplication.job_id)
                          .where(CandidateApplication.id.in_(ids), *job_scope(cu)).order_by(CandidateApplication.id)):
        n = revoke(db, app)
        if n:
            done.append(app.id)
            audit(db, cu.id, "recruitment.credentials.revoke", "candidate_application", app.id, new={"revoked": n})
    db.commit()
    return {"revoked": len(done), "skipped": len(ids) - len(done)}


def _find(db: Session, name: str, password: str) -> tuple[CandidateCredential | None, User | None, bool]:
    """(the sign-in these details belong to, the candidate, whether the secret fits). Someone invited for two jobs has one
    for each, so the secret decides which examination it opens."""
    if "@" in name:
        user = db.scalar(select(User).where(func.lower(User.email) == name.lower(), User.status == "candidate"))
        mine = list(db.scalars(select(CandidateCredential).where(CandidateCredential.user_id == user.id).order_by(CandidateCredential.id.desc()).limit(8))) if user else []
    else:
        mine = list(db.scalars(select(CandidateCredential).where(CandidateCredential.username == name.upper())))
        user = db.get(User, mine[0].user_id) if mine else None
    fits = [c for c in mine if _matches(password, c.password_hash)]
    if not mine:
        _matches(password, "none$" + "0" * 128)  # the same work for a name nobody has
    return (fits or mine or [None])[0], user, bool(fits)


def login(db: Session, name: str, password: str, request: Request) -> tuple[User, str]:
    """(candidate, session token limited to the one examination). The same answer for an unknown address, a wrong secret and
    a withdrawn sign-in; the reasons after that are told only to somebody who has the right secret."""
    name = name.strip()[:255]
    check_auth_rate(request, "login", name.lower())
    cred, user, good = _find(db, name, password)

    def refuse(reason: str, status: int, message: str, code: str | None = None):
        audit(db, user.id if user else None, "auth.candidate_login_failed", "user", user.id if user else None, new={"name": name, "reason": reason})
        db.commit()
        raise AppError(status, message, code=code or reason)
    if not good or cred.revoked_at is not None or user is None or user.status != "candidate":
        record_login_failure(db, request, name.lower())
        refuse("replaced" if good else "bad_credentials", 401, WRONG, "bad_credentials")
    now, inst = clock.now(), db.get(AssessmentInstance, cred.instance_id)
    if cred.used_at is not None:
        refuse("used", 403, USED)
    if inst is None or inst.status == "cancelled" or clock.aware(inst.closes_at) <= now:
        refuse("closed", 403, "This assessment has closed. Contact the recruiter if you think this is a mistake.")
    if cred.expires_at is not None and clock.aware(cred.expires_at) <= now:
        refuse("expired", 403, "This one-time sign-in has expired. Ask the recruiter for a new one.")
    if clock.aware(inst.opens_at) - OPENS_EARLY > now:
        refuse("not_open", 403, f"This assessment opens on {_local(clock.aware(inst.opens_at), inst, db)}. You can sign in 30 minutes before. "
               "Your one-time sign-in has not been used.")
    # Whoever changes the row first gets in: two sign-ins at the same moment cannot both use it.
    won = db.execute(update(CandidateCredential).where(CandidateCredential.id == cred.id, CandidateCredential.used_at.is_(None), CandidateCredential.revoked_at.is_(None))
                     .values(used_at=now, last_used_at=now).execution_options(synchronize_session=False)).rowcount
    if not won:
        db.rollback()
        refuse("used", 403, USED)
    user.last_login_at = now
    user.email_verified = user.email_verified or cred.email_job_id is not None  # the secret reached that address
    audit(db, user.id, "auth.candidate_login", "user", user.id, new={"username": cred.username, "instance_id": inst.id})
    db.commit()
    return user, create_access_token(user, until=min(clock.aware(inst.closes_at) + SESSION_GRACE, now + timedelta(hours=SESSION_HOURS)), inst=inst.id, cid=cred.id)


ACCESS = ("generated", "sent", "failed", "queued", "not_set_up", "used", "expired", "revoked")


def access_query():
    """(application id, state) of each application's latest sign-in, as a subquery to filter or count by."""
    newest = select(func.max(CandidateCredential.id)).group_by(CandidateCredential.application_id).scalar_subquery()
    state = case((CandidateCredential.revoked_at.is_not(None), "revoked"), (CandidateCredential.used_at.is_not(None), "used"),
                 (CandidateCredential.expires_at <= clock.now(), "expired"), (EmailNotificationJob.id.is_(None), "not_set_up"),
                 (EmailNotificationJob.status == "queued", "queued"), (EmailNotificationJob.status == "sent", "sent"), else_="failed")
    return (select(CandidateCredential.application_id.label("application_id"), state.label("state"))
            .outerjoin(EmailNotificationJob, EmailNotificationJob.id == CandidateCredential.email_job_id)
            .where(CandidateCredential.id.in_(newest)).subquery())


def access_details(db: Session, application_ids: list[int]) -> dict[int, dict]:
    """{application id: how its latest sign-in travelled and whether it was used}. Only what is known: an SMTP server accepts a
    message ("sent") but does not confirm that it arrived, so "delivered" is never claimed."""
    if not application_ids:
        return {}
    latest: dict[int, CandidateCredential] = {}
    for c in db.scalars(select(CandidateCredential).where(CandidateCredential.application_id.in_(application_ids))
                        .order_by(CandidateCredential.id)):
        latest[c.application_id] = c
    ids = [c.email_job_id for c in latest.values() if c.email_job_id]
    jobs = {j: (s, n, e) for j, s, n, e in db.execute(select(EmailNotificationJob.id, EmailNotificationJob.status, EmailNotificationJob.attempts,
                                                             EmailNotificationJob.last_error).where(EmailNotificationJob.id.in_(ids)))} if ids else {}
    now, out = clock.now(), {}
    iso = lambda at: clock.aware(at).isoformat() if at else None  # noqa: E731
    for app_id, c in latest.items():
        status, attempts, error = jobs.get(c.email_job_id, (None, 0, None))
        mail = ("not_set_up" if status is None else "retrying" if status == "queued" and attempts
                else ("resent" if c.reissue else "sent") if status == "sent" else status)
        state = ("revoked" if c.revoked_at else "used" if c.used_at else "expired" if c.expires_at and clock.aware(c.expires_at) <= now else mail)
        out[app_id] = {"status": state, "mail": mail, "mail_error": error if mail in ("failed", "retrying") else None, "issued_at": iso(c.issued_at),
                       "expires_at": iso(c.expires_at), "used_at": iso(c.used_at), "revoked_at": iso(c.revoked_at)}
    return out


def access_status(db: Session, application_ids: list[int]) -> dict[int, str]:
    return {k: v["status"] for k, v in access_details(db, application_ids).items()}

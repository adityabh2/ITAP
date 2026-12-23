"""A candidate's username and temporary password for one examination.

* One pair per application and examination, random, valid until the examination window closes.
* Only a salted scrypt hash is kept. The password itself exists in two places for a moment: encrypted in the e-mail
  queue until that message is sent (then it is removed), and once on the recruiter's screen when they ask for new
  credentials or when no mail server is set up.
* New credentials cancel the old ones, their sessions and any unsent message. The account, the assignment and the
  attempt stay the same, so the candidate carries on where they were."""
import hashlib
import hmac
import secrets
from datetime import timedelta

from fastapi import HTTPException, Request
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.crypto import encrypt_str
from ...core.rate_limit import check_auth_rate, record_login_failure
from ...core.security import CurrentUser, create_access_token
from ...models import (AssessmentInstance, Candidate, CandidateApplication, CandidateCredential,
                       EmailNotificationJob, EmployeeInvitation, JobOpening, User)
from ...services.audit import audit
from ...services.scheduler import message_context
from ..notifications.service import can_send_email, frontend_link, queue_email
from .common import NEXT, get_application_or_404, job_scope

LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"   # no I or O, and no 0 or 1 below: easy to read and type
DIGITS = "23456789"
PREFIX = "TV-CND-"
PASSWORD_LENGTH = 14
LOGIN_PATH = "/candidate/login"
LINK_PURPOSE = "candidate_access"  # the personal links used before there were usernames
WRONG = "Incorrect username or password"


def new_username() -> str:
    return PREFIX + "".join(secrets.choice(LETTERS + DIGITS) for _ in range(8))


def new_password() -> str:
    pools = (LETTERS, LETTERS.lower().replace("l", ""), DIGITS)
    chars = [secrets.choice(p) for p in pools] + [secrets.choice("".join(pools)) for _ in range(PASSWORD_LENGTH - len(pools))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def _hash(password: str, salt: str) -> str:
    # The password is long and random, so a light scrypt is enough and hundreds can be issued at once.
    return hashlib.scrypt(password.encode(), salt=salt.encode(), n=2 ** 12, r=8, p=1).hex()


def _matches(password: str, stored: str) -> bool:
    salt, digest = stored.split("$", 1)
    return hmac.compare_digest(_hash(password, salt), digest)


def issue(db: Session, actor_id: int | None, app: CandidateApplication, cand: Candidate, inst: AssessmentInstance,
          reissue: bool = False) -> dict:
    """Credentials for one application, e-mailed when a mail server is set up. The caller commits."""
    username, password, salt = new_username(), new_password(), secrets.token_hex(8)
    cred = CandidateCredential(application_id=app.id, instance_id=inst.id, user_id=cand.user_id, username=username,
                               password_hash=f"{salt}${_hash(password, salt)}", reissue=reissue, issued_at=clock.now(),
                               created_by=actor_id)
    db.add(cred)
    db.flush()
    if can_send_email(db):
        user, job = db.get(User, cand.user_id), db.get(JobOpening, app.job_id)
        ctx, _ = message_context(db, inst, user)
        key = f"email:candidate:{inst.id}:{user.id}:{cred.id}"
        queue_email(db, "candidate_access", user, {**ctx, "job": job.title, "username": username,
                                                   "password_enc": encrypt_str(password), "link": frontend_link(LOGIN_PATH)}, dedupe_key=key)
        cred.email_job_id = db.scalar(select(EmailNotificationJob.id).where(EmailNotificationJob.dedupe_key == key))
    return {"application_id": app.id, "candidate": cand.full_name, "email": cand.email, "username": username,
            "password": password, "login_url": frontend_link(LOGIN_PATH), "closes_at": clock.aware(inst.closes_at).isoformat(),
            "emailed": cred.email_job_id is not None}


def revoke(db: Session, app: CandidateApplication) -> int:
    """Cancel everything that opens this application's examination: credentials, their sessions, unsent messages and
    earlier personal links. The caller commits."""
    live = list(db.scalars(select(CandidateCredential).where(CandidateCredential.application_id == app.id,
                                                             CandidateCredential.revoked_at.is_(None))))
    for c in live:
        c.revoked_at = clock.now()
        job = db.get(EmailNotificationJob, c.email_job_id) if c.email_job_id else None
        if job is not None and job.status in ("queued", "failed"):
            job.status, job.last_error = "cancelled", "Replaced or withdrawn before it was sent"
            job.context = {k: v for k, v in (job.context or {}).items() if not k.endswith("_enc")}
    user_id = db.scalar(select(Candidate.user_id).where(Candidate.id == app.candidate_id))
    if user_id:
        for link in db.scalars(select(EmployeeInvitation).where(EmployeeInvitation.user_id == user_id,
                                                                EmployeeInvitation.purpose == LINK_PURPOSE,
                                                                EmployeeInvitation.expires_at > clock.now())):
            link.expires_at = clock.now()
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
        CandidateCredential.instance_id == instance_id, CandidateCredential.revoked_at.is_(None))).all())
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
    """Lost or leaked access: new credentials, the old ones stop working at once, the attempt is kept."""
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


def login(db: Session, username: str, password: str, request: Request) -> tuple[User, str]:
    """(candidate, session token limited to the one examination). The same answer for an unknown username, a wrong
    password and cancelled credentials."""
    name = username.strip().upper()[:40]
    check_auth_rate(request, "login", name)
    cred = db.scalar(select(CandidateCredential).where(CandidateCredential.username == name))
    good = _matches(password, cred.password_hash if cred else "none$" + "0" * 128)  # same work for unknown names
    user = db.get(User, cred.user_id) if cred else None
    if not good or cred is None or cred.revoked_at is not None or user is None or user.status != "candidate":
        record_login_failure(db, request, name)
        audit(db, user.id if user else None, "auth.candidate_login_failed", "user", user.id if user else None,
              new={"username": name, "reason": "replaced" if good and cred else "bad_credentials"})
        db.commit()
        raise HTTPException(401, WRONG)
    inst = db.get(AssessmentInstance, cred.instance_id)
    if inst is None or inst.status == "cancelled" or clock.aware(inst.closes_at) <= clock.now():
        raise HTTPException(403, "This assessment has closed. Contact the recruiter if you think this is a mistake.")
    cred.last_used_at = user.last_login_at = clock.now()
    user.email_verified = user.email_verified or cred.email_job_id is not None  # the password reached that address
    audit(db, user.id, "auth.candidate_login", "user", user.id, new={"username": name, "instance_id": inst.id})
    db.commit()
    return user, create_access_token(user, inst=inst.id, cid=cred.id)


ACCESS = ("generated", "sent", "failed", "queued", "not_set_up", "revoked")


def access_query():
    """(application id, state) of each application's latest credentials, as a subquery to filter or count by."""
    newest = select(func.max(CandidateCredential.id)).group_by(CandidateCredential.application_id).scalar_subquery()
    state = case((CandidateCredential.revoked_at.is_not(None), "revoked"), (EmailNotificationJob.id.is_(None), "not_set_up"),
                 (EmailNotificationJob.status == "queued", "queued"), (EmailNotificationJob.status == "sent", "sent"), else_="failed")
    return (select(CandidateCredential.application_id.label("application_id"), state.label("state"))
            .outerjoin(EmailNotificationJob, EmailNotificationJob.id == CandidateCredential.email_job_id)
            .where(CandidateCredential.id.in_(newest)).subquery())


def access_status(db: Session, application_ids: list[int]) -> dict[int, str]:
    """{application id: how its latest credentials travelled}. Only what is known: an SMTP server accepts a message
    ("sent") but does not confirm that it arrived, so "delivered" is never claimed."""
    if not application_ids:
        return {}
    latest: dict[int, CandidateCredential] = {}
    for c in db.scalars(select(CandidateCredential).where(CandidateCredential.application_id.in_(application_ids))
                        .order_by(CandidateCredential.id)):
        latest[c.application_id] = c
    ids = [c.email_job_id for c in latest.values() if c.email_job_id]
    jobs = {j: (s, n) for j, s, n in db.execute(select(EmailNotificationJob.id, EmailNotificationJob.status, EmailNotificationJob.attempts)
                                                .where(EmailNotificationJob.id.in_(ids)))} if ids else {}
    out = {}
    for app_id, c in latest.items():
        status, attempts = jobs.get(c.email_job_id, (None, 0))
        out[app_id] = ("revoked" if c.revoked_at else "not_set_up" if status is None
                       else "retrying" if status == "queued" and attempts else ("resent" if c.reissue else "sent") if status == "sent" else status)
    return out


SESSION_GRACE = timedelta(minutes=15)  # after closing: enough to see that the answers were handed in

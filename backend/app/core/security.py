"""Password hashing, single-use tokens, JWT access tokens and the authenticated-user dependency.

Authorisation rules (permissions, roles, data scope) live in ``core.permissions``."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from ..database.session import get_db
from ..models import Permission, Role, RolePermission, User, UserRole
from . import clock
from .config import settings
from .exceptions import AppError

bearer = HTTPBearer(auto_error=False)


MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_BYTES = 72  # bcrypt only uses the first 72 bytes: longer passwords are refused, never truncated
# A real bcrypt hash of a random value: unknown e-mails still pay for one bcrypt check (constant-time sign-in).
_DUMMY_HASH = bcrypt.hashpw(secrets.token_bytes(16), bcrypt.gensalt()).decode()


def hash_password(password: str) -> str:
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        raise HTTPException(422, f"Password must be at most {MAX_PASSWORD_BYTES} bytes")
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str | None, dummy_if_missing: bool = False) -> bool:
    """Checks only the first 72 bytes, exactly like the bcrypt versions that created older hashes did, so existing
    hashes keep verifying. With `dummy_if_missing`, a missing hash still costs one bcrypt check."""
    raw = (password or "").encode("utf-8")[:MAX_PASSWORD_BYTES]
    if not hashed:
        if dummy_if_missing:
            bcrypt.checkpw(raw, _DUMMY_HASH.encode())
        return False
    try:
        return bcrypt.checkpw(raw, hashed.encode())
    except ValueError:
        return False


def validate_password_strength(password: str) -> None:
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise HTTPException(422, f"Password is too long: at most {MAX_PASSWORD_BYTES} bytes (fewer characters when "
                                 "using accented letters or symbols)")
    if len(password) < MIN_PASSWORD_LENGTH or password.lower() == password or not any(c.isdigit() for c in password):
        raise HTTPException(422, f"Password must be at least {MIN_PASSWORD_LENGTH} characters with an uppercase letter "
                                 "and a digit")


def create_access_token(user: User, until: datetime | None = None, **claims: int) -> str:
    """`claims` limit a candidate's session: `inst` the one examination, `cid` the sign-in it was opened with. `until` ends it."""
    payload = {
        **claims,
        "sub": str(user.id),
        "tv": user.token_version,
        "iat": int(clock.now().timestamp()),
        "exp": until or clock.now() + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def new_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


class CurrentUser:
    def __init__(self, user: User, roles: set[str], permissions: set[str], role_perms: dict[str, set[str]] | None = None):
        self.user = user
        self.id = user.id
        self.roles = roles
        self.permissions = permissions
        self.role_perms = role_perms or {}
        self.instance_id: int | None = None  # a recruitment candidate's session covers this one examination only

    def has(self, perm: str) -> bool:
        return "super_admin" in self.roles or perm in self.permissions

    @property
    def org_wide(self) -> bool:
        from .permissions import ORG_WIDE_ROLES
        return bool(self.roles & ORG_WIDE_ROLES)

    def org_wide_for(self, perm: str | None) -> bool:
        """Org-wide scope applies only to permissions granted *by* an org-wide role. A Team Lead who is
        also an Examination Reviewer sees every exam result, but can still only assign work to their team."""
        from .permissions import ORG_WIDE_ROLES
        if "super_admin" in self.roles:
            return True
        if perm is None:
            return self.org_wide
        return any(r in ORG_WIDE_ROLES and perm in self.role_perms.get(r, set()) for r in self.roles)


def load_role_perms(db: Session, user_id: int) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for code in db.scalars(select(Role.code).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)):
        out.setdefault(code, set())
    for code, perm in db.execute(
        select(Role.code, Permission.code)
        .join(RolePermission, RolePermission.role_id == Role.id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id)
    ):
        out[code].add(perm)
    return out


def load_roles_permissions(db: Session, user_id: int) -> tuple[set[str], set[str]]:
    rp = load_role_perms(db, user_id)
    return set(rp), (set().union(*rp.values()) if rp else set())


def current_user_for(db: Session, user: User) -> CurrentUser:
    """A CurrentUser for `user` outside a request (worker jobs, notifications)."""
    rp = load_role_perms(db, user.id)
    return CurrentUser(user, set(rp), set().union(*rp.values()) if rp else set(), rp)


# Everything a recruitment candidate's session may call (each still checks that the examination is their own).
CANDIDATE_PATHS = ("/api/auth/me", "/api/auth/logout", "/api/my/assessments", "/api/exams/", "/api/attempts/",
                   "/api/time", "/api/candidate/")


def _candidate_instance(request: Request, db: Session, payload: dict) -> int:
    """The one examination a candidate's session is for. Refuses cancelled credentials, a closed window and any path
    that names another examination or attempt, before the endpoint runs."""
    from ..models import AssessmentInstance, Attempt, CandidateCredential
    from ..modules.recruitment.credentials import SESSION_GRACE
    inst = db.get(AssessmentInstance, payload["inst"]) if payload.get("inst") else None
    cred = db.get(CandidateCredential, payload["cid"]) if payload.get("cid") else None
    if inst is None or (payload.get("cid") and cred is None):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Ask the recruiter for new sign-in details")
    if cred is not None and cred.revoked_at is not None:
        raise AppError(status.HTTP_401_UNAUTHORIZED, "This sign-in was withdrawn or replaced. Use the latest details the recruiter sent you.",
                       code="credentials_replaced")
    if clock.now() > clock.aware(inst.closes_at) + SESSION_GRACE:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This assessment has closed")
    named = request.path_params.get("instance_id")
    if request.path_params.get("attempt_id"):
        named = db.scalar(select(Attempt.instance_id).where(Attempt.id == int(request.path_params["attempt_id"]))) or 0
    if named is not None and int(named) != inst.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This is not available to recruitment candidates")
    return inst.id


def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> CurrentUser:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        payload = jwt.decode(creds.credentials, settings.secret_key, algorithms=["HS256"],
                             options={"verify_exp": False, "verify_iat": False, "require": ["exp", "sub"]})
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired session")
    # Expiry is checked against the same authoritative server clock used everywhere else.
    if int(payload["exp"]) <= int(clock.now().timestamp()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired session")
    user = db.get(User, int(payload["sub"]))
    if not user or user.status not in ("active", "candidate") or user.token_version != payload.get("tv"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account is not active")
    if user.status == "candidate" and not request.url.path.startswith(CANDIDATE_PATHS):
        # An external candidate reaches their own examination and nothing else, whatever the endpoint would allow.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This is not available to recruitment candidates")
    only = _candidate_instance(request, db, payload) if user.status == "candidate" else None
    enforce_idle(db, user, payload)
    cu = current_user_for(db, user)
    cu.instance_id = only
    request.state.user_id = user.id
    return cu


IDLE_TOUCH_SECONDS = 60  # users.last_seen_at is written at most once a minute per user


def enforce_idle(db: Session, user: User, payload: dict) -> None:
    """Server-side idle timeout. The last activity is the later of the user's last authenticated request
    (users.last_seen_at) and the token's issue time, so a freshly issued token is never idle. A token idle longer
    than ``settings.idle_minutes`` gets 401 ``session_idle``; otherwise last_seen_at is refreshed (throttled)."""
    now = clock.now()
    seen = clock.aware(user.last_seen_at) if user.last_seen_at else None
    # A candidate's sign-in works once, so a quiet half hour must not lock them out; their session has its own end.
    limit = 0 if user.status == "candidate" else settings.idle_minutes
    if limit and limit > 0:
        refs = [seen] if seen else []
        if payload.get("iat") is not None:
            refs.append(datetime.fromtimestamp(int(payload["iat"]), timezone.utc))
        if refs and now - max(refs) > timedelta(minutes=limit):
            raise AppError(status.HTTP_401_UNAUTHORIZED, "Signed out after inactivity", code="session_idle")
    if seen is None or abs((now - seen).total_seconds()) >= IDLE_TOUCH_SECONDS:
        # Core UPDATE (keeps updated_at, which describes profile edits, untouched); committed before the endpoint runs.
        db.execute(update(User).where(User.id == user.id).values(last_seen_at=now, updated_at=User.updated_at)
                   .execution_options(synchronize_session=False))
        db.commit()
        set_committed_value(user, "last_seen_at", now)

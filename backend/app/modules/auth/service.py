"""Sign-in, self-registration, e-mail verification, activation / password-reset links and password changes.

Transactions: endpoint functions commit. Helpers used by other features (approve_registration, issue_link) only
add to the caller's transaction.
"""
from datetime import timedelta

from fastapi import HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.config import settings
from ...core.permissions import PERMISSIONS
from ...core.rate_limit import clear_account, record_login_failure
from ...core.security import (CurrentUser, create_access_token, hash_password, hash_token, load_roles_permissions,
                              new_token, validate_password_strength, verify_password)
from ...models import (Department, Designation, EmployeeInvitation, EmployeeProfile, Organization,
                       OrganizationSettings, Permission, RegistrationRequest, Role, RolePermission, User, UserRole)
from ...services.audit import audit
from ...utils import row
from ..notifications.service import can_send_email, frontend_link, notify, queue_email
from .schemas import AccessRequestIn, ActivateIn, ChangePasswordIn, LoginIn, RegisterIn

STATUS_MESSAGES = {"pending_verification": "Please verify your e-mail address first",
                   "pending_approval": "Your registration is awaiting approval",
                   "inactive": "This account is deactivated", "rejected": "This registration was not approved",
                   "invited": "Please activate your account using the invitation link"}


def _onboarding_missing(db: Session, user_id: int, perms) -> list[str]:
    from ..expertise.onboarding import missing  # local: expertise imports auth helpers
    return missing(db, user_id, perms)


def me_payload(db: Session, user: User) -> dict:
    roles, perms = load_roles_permissions(db, user.id)
    if "super_admin" in roles:
        perms = set(PERMISSIONS)
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user.id))
    dept = db.get(Department, prof.department_id) if prof and prof.department_id else None
    desig = db.get(Designation, prof.designation_id) if prof and prof.designation_id else None
    mgr = db.get(User, prof.manager_id) if prof and prof.manager_id else None
    org = db.scalar(select(Organization))
    return {
        "user": row(user, exclude=["password_hash", "token_version"]),
        "profile": row(prof),
        "department": dept.name if dept else None,
        "designation": desig.name if desig else None,
        "manager": mgr.full_name if mgr else None,
        "roles": sorted(roles),
        "permissions": sorted(perms),
        "organization": {"name": org.name, "timezone": org.timezone} if org else None,
        # The client signs out after this much inactivity too (server: core.security.enforce_idle; 0 = off).
        "session": {"idle_minutes": settings.idle_minutes},
        # An employee without a department, designation or topics completes them first (expertise/onboarding.py).
        "onboarding_required": bool(_onboarding_missing(db, user.id, perms)),
    }


def sign_in_email(db: Session, name: str) -> str:
    """The e-mail behind what was typed: an e-mail as it is, or the employee code of exactly one account."""
    name = name.strip().lower()
    if name and "@" not in name:
        found = list(db.scalars(select(User.email).join(EmployeeProfile, EmployeeProfile.user_id == User.id).where(func.lower(EmployeeProfile.employee_code) == name).limit(2)))
        return found[0].lower() if len(found) == 1 else name
    return name


def login(db: Session, body: LoginIn, ip: str | None, request: Request | None = None) -> dict:
    """Constant-time with respect to unknown e-mails (a dummy bcrypt check runs). Failures are counted for the
    shared throttle (core.rate_limit) and audited as ``auth.login_failed`` (never with the attempted password)."""
    email = body.email.lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    ok = verify_password(body.password, user.password_hash if user and user.password_hash else None,
                         dummy_if_missing=True)
    if not user or not ok:
        if request is not None:
            record_login_failure(db, request, email)
        audit(db, user.id if user else None, "auth.login_failed", "user", user.id if user else None,
              new={"email": email, "reason": "bad_credentials" if user else "unknown_account"}, ip=ip)
        db.commit()
        raise HTTPException(401, "These sign-in details are not correct")
    if user.status != "active":
        audit(db, user.id, "auth.login_failed", "user", user.id, new={"email": email, "reason": f"status:{user.status}"},
              ip=ip)
        db.commit()
        raise HTTPException(403, STATUS_MESSAGES.get(user.status, "Account not active"))
    user.last_login_at = clock.now()
    clear_account(db, email)
    audit(db, user.id, "auth.login", "user", user.id, ip=ip)
    db.commit()
    return {"access_token": create_access_token(user), "token_type": "bearer", "me": me_payload(db, user)}


def registration_options(db: Session) -> dict:
    s = db.scalar(select(OrganizationSettings))
    depts = db.scalars(select(Department).where(Department.is_active.is_(True)).order_by(Department.name))
    return {
        "allow_self_registration": bool(s and s.allow_self_registration),
        "require_registration_code": bool(s and s.require_registration_code),
        "require_employee_id": bool(s and s.require_employee_id),
        "departments": [{"id": d.id, "name": d.name} for d in depts],
    }


def register(db: Session, body: RegisterIn, ip: str | None) -> dict:
    s = db.scalar(select(OrganizationSettings))
    if not s or not s.allow_self_registration:
        raise HTTPException(403, "Self-registration is disabled. Ask your administrator for an invitation.")
    if s.require_registration_code and (body.registration_code or "").strip() != (s.registration_code or ""):
        raise HTTPException(403, "Invalid organization registration code")
    if s.require_employee_id and not (body.employee_code or "").strip():
        raise HTTPException(422, "Employee ID is required")
    if not body.full_name.strip():
        raise HTTPException(422, "Full name is required")
    validate_password_strength(body.password)
    if db.scalar(select(User.id).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(409, "An account with this e-mail already exists")
    if body.employee_code and db.scalar(select(EmployeeProfile.id).where(EmployeeProfile.employee_code == body.employee_code)):
        raise HTTPException(409, "This employee ID is already registered")
    if body.department_id and not db.scalar(select(Department.id).where(Department.id == body.department_id,
                                                                          Department.is_active.is_(True))):
        raise HTTPException(422, "Unknown department")
    org = db.scalar(select(Organization))
    # Verifying by e-mail only makes sense when e-mail can be sent. Without mail delivery the verification link would
    # never arrive and the person could never sign in, so the registration goes to an administrator for approval.
    verify = bool(s.require_email_verification) and can_send_email(db)
    user = User(organization_id=org.id, email=body.email.lower(), full_name=body.full_name.strip(),
                password_hash=hash_password(body.password),
                status="pending_verification" if verify else "pending_approval")
    db.add(user)
    db.flush()
    # The department is only a request; an approver confirms it. Employees can never create departments.
    db.add(EmployeeProfile(user_id=user.id, employee_code=body.employee_code or None))
    db.add(RegistrationRequest(user_id=user.id, requested_department_id=body.department_id,
                               requested_department_name=(body.requested_department_name or None),
                               employee_code=body.employee_code))
    emp_role = db.scalar(select(Role).where(Role.code == "employee"))
    db.add(UserRole(user_id=user.id, role_id=emp_role.id))
    if verify:
        raw, h = new_token()
        db.add(EmployeeInvitation(user_id=user.id, token_hash=h, purpose="verify_email",
                                  expires_at=clock.now() + timedelta(hours=48)))
        queue_email(db, "verify_email", user, {"link": frontend_link(f"/verify-email?token={raw}")},
                    dedupe_key=f"email:verify:{user.id}:{h[:12]}")
    else:
        after_verified(db, user, s, verified=False)
    audit(db, None, "auth.register", "user", user.id, new={"email": user.email, "status": user.status}, ip=ip)
    db.commit()
    return {"status": user.status}


def _tell_approvers(db: Session, user: User, req: RegistrationRequest) -> None:
    approvers = set(db.scalars(select(UserRole.user_id).join(RolePermission, RolePermission.role_id == UserRole.role_id)
                               .join(Permission, Permission.id == RolePermission.permission_id)
                               .where(Permission.code == "registrations.approve")))
    approvers |= set(db.scalars(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id).where(Role.code == "super_admin")))
    for uid in approvers:
        notify(db, uid, "account", f"Access request waiting for approval: {user.full_name}",
               link="/admin/onboarding?view=requests", dedupe_key=f"regreq:{req.id}:{uid}")


def request_access(db: Session, body: AccessRequestIn, ip: str | None) -> dict:
    """Save an employee's request for access and put it in front of HR. Somebody HR already added is recognised by
    their e-mail, so the request belongs to that account and no second one is made. An employee code that is on file
    for somebody else is not revealed to the sender; the person who approves sees it. Asking twice changes nothing."""
    s = db.scalar(select(OrganizationSettings))
    if not s or not s.allow_self_registration:
        raise HTTPException(403, "Access requests are switched off. Ask your HR team for an invitation.")
    if s.require_registration_code and (body.registration_code or "").strip() != (s.registration_code or ""):
        raise HTTPException(403, "The organisation code is not correct")
    code, name = (body.employee_code or "").strip() or None, body.full_name.strip()
    if s.require_employee_id and not code:
        raise HTTPException(422, "Enter your employee code")
    if not name:
        raise HTTPException(422, "Enter your full name")
    if body.department_id and not db.scalar(select(Department.id).where(Department.id == body.department_id, Department.is_active.is_(True))):
        raise HTTPException(422, "Unknown department")
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    req = db.scalar(select(RegistrationRequest).where(RegistrationRequest.user_id == user.id).order_by(
        RegistrationRequest.id.desc()).limit(1)) if user else None
    if req is not None and req.status in RegistrationRequest.OPEN:
        if req.status == "more_info":  # the answer to HR's question: back to the front of the list
            req.status, req.employee_code = "pending", code or req.employee_code
            req.requested_department_id = body.department_id or req.requested_department_id
            user.full_name = name
            _tell_approvers(db, user, req)
            audit(db, None, "auth.access_request.updated", "user", user.id, new={"employee_code": req.employee_code}, ip=ip)
            db.commit()
        return {"status": "pending_approval"}
    if user is not None and user.status not in ("invited", "pending_activation"):
        raise HTTPException(409, "An account with this e-mail already exists. Sign in, or use Forgot password.")
    if user is None:
        org = db.scalar(select(Organization))
        user = User(organization_id=org.id, email=body.email.lower(), full_name=name, password_hash=None, status="pending_approval")
        db.add(user)
        db.flush()
        free = code and not db.scalar(select(EmployeeProfile.id).where(func.lower(EmployeeProfile.employee_code) == code.lower()))
        db.add(EmployeeProfile(user_id=user.id, employee_code=code if free else None))
        db.add(UserRole(user_id=user.id, role_id=db.scalar(select(Role.id).where(Role.code == "employee"))))
    req = RegistrationRequest(user_id=user.id, requested_department_id=body.department_id, employee_code=code)
    db.add(req)
    db.flush()
    queue_email(db, "registration_received", user, {}, dedupe_key=f"email:regrecv:{user.id}:{req.id}")
    _tell_approvers(db, user, req)
    audit(db, None, "auth.access_request", "user", user.id, new={"email": user.email, "employee_code": code}, ip=ip)
    db.commit()
    return {"status": "pending_approval"}


def after_verified(db: Session, user: User, s: OrganizationSettings, verified: bool = True) -> None:
    """Active at once when the organisation approves automatically AND the person proved the address is theirs.
    Without that proof (no mail server, or verification switched off) an administrator decides."""
    user.email_verified = verified
    req = db.scalar(select(RegistrationRequest).where(RegistrationRequest.user_id == user.id,
                                                      RegistrationRequest.status.in_(RegistrationRequest.OPEN)))
    if verified and s.auto_approve_registrations and req:
        approve_registration(db, req, None)
    else:
        user.status = "pending_approval"
        queue_email(db, "registration_received", user, {}, dedupe_key=f"email:regrecv:{user.id}")
        if req:
            _tell_approvers(db, user, req)


def approve_registration(db: Session, req: RegistrationRequest, actor_id: int | None,
                         department_id: int | None = None, designation_id: int | None = None,
                         manager_id: int | None = None) -> None:
    from ..employees.service import apply_temp_password, set_placement
    from ..recruitment.credentials import new_password
    user = db.get(User, req.user_id)
    req.status, req.decided_by, req.decided_at = "approved", actor_id, clock.now()
    user.status = "active"
    user.email_verified = True  # an approver vouches for the person, whether or not the verification e-mail arrived
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user.id))
    # What HR recorded before the request stays unless the approver chooses something else.
    set_placement(db, user.id, department_id or (prof and prof.department_id) or req.requested_department_id,
                  designation_id or (prof and prof.designation_id), manager_id or (prof and prof.manager_id), actor_id)
    if user.password_hash:
        queue_email(db, "account_approved", user, {"link": frontend_link("/login")}, dedupe_key=f"email:approved:{user.id}")
    else:  # asked for access without choosing a password: a temporary one is sent, replaced at the first sign-in
        apply_temp_password(db, user, new_password())
    notify(db, user.id, "account", "Welcome to TALVO", "Your account has been approved.",
           dedupe_key=f"approved:{user.id}")
    audit(db, actor_id, "registration.approve", "user", user.id, new={"department_id": department_id})


def verify_email(db: Session, token: str) -> dict:
    inv = db.scalar(select(EmployeeInvitation).where(EmployeeInvitation.token_hash == hash_token(token),
                                                     EmployeeInvitation.purpose == "verify_email"))
    if not inv or inv.used_at or clock.aware(inv.expires_at) < clock.now():
        raise HTTPException(400, "This verification link is invalid or has expired")
    inv.used_at = clock.now()
    user = db.get(User, inv.user_id)
    after_verified(db, user, db.scalar(select(OrganizationSettings)))
    db.commit()
    return {"status": user.status}


def activate(db: Session, body: ActivateIn) -> dict:
    inv = db.scalar(select(EmployeeInvitation).where(EmployeeInvitation.token_hash == hash_token(body.token),
                                                     EmployeeInvitation.purpose.in_(["activation", "reset"])))
    if not inv or inv.used_at or clock.aware(inv.expires_at) < clock.now():
        raise HTTPException(400, "This link is invalid or has expired. Ask for a new one.")
    validate_password_strength(body.password)
    user = db.get(User, inv.user_id)
    if user.status in ("inactive", "rejected"):
        raise HTTPException(403, "This account is not active")
    inv.used_at = clock.now()
    user.password_hash = hash_password(body.password)
    user.must_change_password = False
    user.temp_password_encrypted = None
    user.token_version += 1  # invalidate existing sessions
    user.email_verified = True
    if user.status == "invited":
        user.status = "active"
    audit(db, user.id, "auth.activate", "user", user.id, new={"purpose": inv.purpose})
    db.commit()
    return {"status": user.status}


def forgot_password(db: Session, email: str) -> dict:
    user = db.scalar(select(User).where(func.lower(User.email) == email.lower()))
    if user and user.status == "active":
        issue_link(db, user, "reset", None)
        db.commit()
    return {"ok": True}  # never reveal whether the account exists


def issue_link(db: Session, user: User, purpose: str, actor_id: int | None) -> None:
    raw, h = new_token()
    hours = 72 if purpose == "activation" else 2
    # Previous unused links of the same purpose stop working.
    for old in db.scalars(select(EmployeeInvitation).where(EmployeeInvitation.user_id == user.id,
                                                           EmployeeInvitation.purpose == purpose,
                                                           EmployeeInvitation.used_at.is_(None))):
        old.used_at = clock.now()
    db.add(EmployeeInvitation(user_id=user.id, token_hash=h, purpose=purpose, created_by=actor_id,
                              expires_at=clock.now() + timedelta(hours=hours)))
    path = "/activate" if purpose == "activation" else "/reset-password"
    queue_email(db, "invitation" if purpose == "activation" else "password_reset", user,
                {"link": frontend_link(f"{path}?token={raw}")}, dedupe_key=f"email:{purpose}:{user.id}:{h[:12]}")


def change_password(db: Session, cu: CurrentUser, body: ChangePasswordIn) -> dict:
    if not verify_password(body.current_password, cu.user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    if body.new_password == body.current_password:
        raise HTTPException(400, "Choose a password different from your current one")
    validate_password_strength(body.new_password)
    cu.user.password_hash = hash_password(body.new_password)
    cu.user.must_change_password = False
    cu.user.temp_password_encrypted = None
    cu.user.token_version += 1  # signs out every other session
    audit(db, cu.id, "auth.change_password", "user", cu.id)
    db.commit()
    return {"access_token": create_access_token(cu.user)}


def logout(db: Session, cu: CurrentUser, ip: str | None) -> dict:
    """Server-side sign-out: bumping token_version revokes this token (and the user's other sessions)."""
    cu.user.token_version += 1
    audit(db, cu.id, "auth.logout", "user", cu.id, ip=ip)
    db.commit()
    return {"ok": True}


def clear_lockout(db: Session, cu: CurrentUser, email: str) -> dict:
    cleared = clear_account(db, email)
    audit(db, cu.id, "auth.lockout_clear", "user", None, new={"email": email.lower(), "cleared": cleared})
    db.commit()
    return {"ok": True}

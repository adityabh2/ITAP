"""Employee directory, placement (department / designation / manager with history), roles, bulk import and
self-registration approvals.

Transactions: endpoint functions commit. `set_placement` and `create_employee` only add to the caller's
transaction (the import runs each row in a savepoint).
"""
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import ensure_can_view_user, scoped_user_ids
from ...core.security import CurrentUser, hash_password, validate_password_strength
from ...models import (Assessment, AssessmentAssignment, Department, DepartmentMembership, Designation,
                       DesignationDepartment, DevelopmentPlan, EmployeeInvitation, EmployeeProfile, Organization, RegistrationRequest, Role,
                       User, UserRole, UserTopic)
from ...schemas.common import _email
from ...services.audit import audit
from ...utils import get_or_404, iso, row
from ...utils.pagination import MAX_PAGE_SIZE, PageParams, count, envelope
from ...utils.tables import parse_table
from ..organization.listing import like, order_by, parse_day
from .schemas import ApproveIn, EmployeeIn, EmployeeUpdate, MoveIn


def manager_chain(db: Session, user_id: int | None, limit: int = 50) -> list[int]:
    """`user_id`'s manager, that manager's manager, ... (stops at the top or at a loop in existing data)."""
    out: list[int] = []
    cur = db.scalar(select(EmployeeProfile.manager_id).where(EmployeeProfile.user_id == user_id)) if user_id else None
    while cur is not None and cur not in out and len(out) < limit:
        out.append(cur)
        cur = db.scalar(select(EmployeeProfile.manager_id).where(EmployeeProfile.user_id == cur))
    return out


def check_reporting_line(db: Session, user_id: int, manager_id: int | None) -> None:
    """422 when `manager_id` is unknown, the employee themselves, or (directly or indirectly) reports to the
    employee: a reporting line must never loop."""
    if manager_id is None:
        return
    if manager_id == user_id:
        raise HTTPException(422, "An employee cannot report to themselves")
    mgr = db.get(User, manager_id)
    if not mgr:
        raise HTTPException(422, "Unknown manager")
    if user_id in manager_chain(db, manager_id):
        emp = db.get(User, user_id)
        raise HTTPException(422, f"Circular reporting line: {mgr.full_name} already reports (directly or indirectly) "
                                 f"to {emp.full_name if emp else 'this employee'}")


def set_placement(db: Session, user_id: int, department_id: int | None, designation_id: int | None,
                  manager_id: int | None, actor_id: int | None, keep_manager: bool = False) -> None:
    """Changes department/designation while preserving history in department_memberships."""
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user_id))
    if not prof:
        prof = EmployeeProfile(user_id=user_id)
        db.add(prof)
        db.flush()
    if department_id and not db.get(Department, department_id):
        raise HTTPException(422, "Unknown department")
    if designation_id and not db.get(Designation, designation_id):
        raise HTTPException(422, "Unknown designation")
    if not keep_manager and manager_id != prof.manager_id:
        check_reporting_line(db, user_id, manager_id)
    changed = prof.department_id != department_id or prof.designation_id != designation_id
    if department_id and designation_id and prof.designation_id != designation_id:  # a newly chosen designation
        links = set(db.scalars(select(DesignationDepartment.department_id).where(
            DesignationDepartment.designation_id == designation_id)))
        if links and department_id not in links:
            raise HTTPException(422, "This designation does not belong to the selected department")
    old = {"department_id": prof.department_id, "designation_id": prof.designation_id, "manager_id": prof.manager_id}
    if changed:
        now = clock.now()
        for m in db.scalars(select(DepartmentMembership).where(DepartmentMembership.user_id == user_id,
                                                               DepartmentMembership.ended_at.is_(None))):
            m.ended_at = now
        if department_id:
            db.add(DepartmentMembership(user_id=user_id, department_id=department_id, designation_id=designation_id,
                                        started_at=now))
    prof.department_id, prof.designation_id = department_id, designation_id
    if not keep_manager:
        prof.manager_id = manager_id
    new = {"department_id": department_id, "designation_id": designation_id, "manager_id": prof.manager_id}
    if old != new:
        audit(db, actor_id, "employee.placement", "user", user_id, old, new)


def _lookups(db: Session) -> dict:
    return {"dept": {d.id: d.name for d in db.scalars(select(Department))},
            "desig": {d.id: d.name for d in db.scalars(select(Designation))},
            "users": {u.id: u.full_name for u in db.scalars(select(User))}}


def latest_invitations(db: Session, user_ids: list[int]) -> dict[int, EmployeeInvitation]:
    """The newest activation link per user (sent, used, expired or cancelled)."""
    out: dict[int, EmployeeInvitation] = {}
    if not user_ids:
        return out
    for inv in db.scalars(select(EmployeeInvitation).where(EmployeeInvitation.user_id.in_(user_ids),
                                                           EmployeeInvitation.purpose == "activation")
                          .order_by(EmployeeInvitation.created_at, EmployeeInvitation.id)):
        out[inv.user_id] = inv
    return out


def invitation_out(inv: EmployeeInvitation | None) -> dict | None:
    if not inv:
        return None
    live = inv.used_at is None and clock.aware(inv.expires_at) > clock.now()
    return {"sent_at": iso(inv.created_at), "expires_at": iso(inv.expires_at), "open": live}


def account_state(u: User, inv: EmployeeInvitation | None) -> str:
    """invited (an activation link is open) | pending_activation (invited, but no open link: never sent, expired or
    cancelled) | active | deactivated | pending_verification | pending_approval | rejected."""
    if u.status == "invited":
        info = invitation_out(inv)
        return "invited" if info and info["open"] else "pending_activation"
    return {"inactive": "deactivated"}.get(u.status, u.status)


def emp_out(db: Session, u: User, p: EmployeeProfile | None, lookups: dict | None = None,
            invites: dict[int, EmployeeInvitation] | None = None) -> dict:
    lk = lookups or _lookups(db)
    inv = invites.get(u.id) if invites is not None else latest_invitations(db, [u.id]).get(u.id)
    roles = list(db.scalars(select(Role.code).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == u.id)))
    return {
        "id": u.id, "email": u.email, "full_name": u.full_name, "status": u.status,
        "email_verified": u.email_verified, "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        "employee_code": p.employee_code if p else None, "participates": p.participates if p else None,
        "department_id": p.department_id if p else None, "department": lk["dept"].get(p.department_id) if p else None,
        "designation_id": p.designation_id if p else None, "designation": lk["desig"].get(p.designation_id) if p else None,
        "manager_id": p.manager_id if p else None, "manager": lk["users"].get(p.manager_id) if p else None,
        "joining_date": p.joining_date.isoformat() if p and p.joining_date else None,
        "phone": p.phone if p else None, "roles": sorted(roles),
        "account_state": account_state(u, inv), "invitation": invitation_out(inv),
        "has_temp_password": bool(u.temp_password_encrypted and u.must_change_password),
    }


def _profile(db: Session, user_id: int) -> EmployeeProfile | None:
    return db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user_id))


EMPLOYEE_SORTS = {
    "name": User.full_name, "email": User.email, "status": User.status, "code": EmployeeProfile.employee_code,
    "joined": EmployeeProfile.joining_date, "last_login": User.last_login_at, "created": User.created_at,
    "department": select(Department.name).where(Department.id == EmployeeProfile.department_id).scalar_subquery(),
    "designation": select(Designation.name).where(Designation.id == EmployeeProfile.designation_id).scalar_subquery(),
}


# The three account states an administrator works with; rejected registrations are not employees of any state.
ACCOUNT_GROUPS = {"active": ("active",), "pending": ("invited", "pending_verification", "pending_approval"), "inactive": ("inactive",)}


def list_employees(db: Session, cu: CurrentUser, q: str | None, department_id: int | None, designation_id: int | None,
                   status: str | None, page: int, page_size: int, sort: str | None = None,
                   manager_id: int | None = None, joined_from: date | None = None,
                   joined_to: date | None = None, topic_id: int | None = None, account: str | None = None) -> dict:
    """Always paged (standard envelope); scope is applied before counting. `account` = active | pending | inactive, and
    `counts` says how many people the same filters find in each. `sort` = name | email | status | code |
    joined | last_login | created | department | designation (prefix `-` for descending)."""
    stmt = select(User, EmployeeProfile).outerjoin(EmployeeProfile, EmployeeProfile.user_id == User.id)
    scope = scoped_user_ids(db, cu, "employees.view")
    if scope is not None:
        stmt = stmt.where(User.id.in_(scope))
    if term := like(q):
        stmt = stmt.where(or_(func.lower(User.full_name).like(term, escape="\\"),
                              func.lower(User.email).like(term, escape="\\"),
                              func.lower(EmployeeProfile.employee_code).like(term, escape="\\")))
    if department_id:
        stmt = stmt.where(EmployeeProfile.department_id == department_id)
    if designation_id:
        stmt = stmt.where(EmployeeProfile.designation_id == designation_id)
    if manager_id:
        stmt = stmt.where(EmployeeProfile.manager_id == manager_id)
    of_account = None
    if status:
        stmt = stmt.where(User.status.in_(status.split(",")))
    else:  # deleted people are only listed when asked for; recruitment candidates are never employees
        stmt = stmt.where(User.status.notin_(("deleted", "candidate")))
        if account in ACCOUNT_GROUPS:
            of_account = User.status.in_(ACCOUNT_GROUPS[account])
    if joined_from:
        stmt = stmt.where(EmployeeProfile.joining_date >= joined_from)
    if joined_to:
        stmt = stmt.where(EmployeeProfile.joining_date <= joined_to)
    if topic_id:  # people who list this topic under My Expertise
        stmt = stmt.where(User.id.in_(select(UserTopic.user_id).where(UserTopic.topic_id == topic_id)))
    by_status = dict(db.execute(stmt.with_only_columns(User.status, func.count()).group_by(User.status)).all())
    counts = {k: sum(by_status.get(s, 0) for s in names) for k, names in ACCOUNT_GROUPS.items()}
    counts["all"] = sum(by_status.values())
    if of_account is not None:
        stmt = stmt.where(of_account)
    p = PageParams(page, page_size, cap=MAX_PAGE_SIZE)
    total = count(db, stmt)
    lk = _lookups(db)
    rows_ = list(db.execute(stmt.order_by(*order_by(sort, EMPLOYEE_SORTS, "name", User.id)).offset(p.offset).limit(p.limit)))
    invites = latest_invitations(db, [u.id for u, _ in rows_])
    return {**envelope([emp_out(db, u, pr, lk, invites) for u, pr in rows_], total, p), "counts": counts}


def employee_options(db: Session, cu: CurrentUser, can_sit: bool = False) -> list[dict]:
    """`can_sit`: only people an examination can be given to. People whose role lets them see the question bank
    and answer keys (and people without an employee profile) are left out, so they are never offered as candidates."""
    scope = scoped_user_ids(db, cu, "employees.view") if cu.has("employees.view") else {cu.id}
    stmt = select(User.id, User.full_name, User.email).where(User.status == "active").order_by(User.full_name)
    if scope is not None:
        stmt = stmt.where(User.id.in_(scope | {cu.id}))
    rows = list(db.execute(stmt))
    if can_sit:
        from ...services.scheduler import answer_key_holders  # local: scheduler imports this package's helpers
        ids = {i for i, _, _ in rows}
        keep = set(db.scalars(select(EmployeeProfile.user_id).where(EmployeeProfile.user_id.in_(ids)))) if ids else set()
        keep -= answer_key_holders(db, keep)
        rows = [r for r in rows if r[0] in keep]
    return [{"id": i, "full_name": n, "email": e} for i, n, e in rows]


def get_employee(db: Session, cu: CurrentUser, user_id: int) -> dict:
    ensure_can_view_user(db, cu, user_id)
    u = get_or_404(db, User, user_id, "Employee")
    return emp_out(db, u, _profile(db, user_id))


def check_roles(db: Session, cu: CurrentUser, codes: list[str]) -> list[Role]:
    roles = list(db.scalars(select(Role).where(Role.code.in_(codes))))
    if len(roles) != len(set(codes)):
        raise HTTPException(422, "Unknown role")
    if any(r.code == "super_admin" for r in roles) and "super_admin" not in cu.roles:
        raise HTTPException(403, "Only a Super Admin can grant Super Admin")
    if set(codes) - {"employee"} and not cu.has("roles.manage"):
        raise HTTPException(403, "You cannot assign management roles")
    return roles


def create_employee(db: Session, cu: CurrentUser, body: EmployeeIn, ip: str | None = None) -> User:
    from ..auth.service import issue_link
    existing = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if existing:
        if existing.status == "invited":
            raise HTTPException(409, f"{body.email} has already been invited; resend the invitation from the People "
                                     "list instead of creating a second account")
        raise HTTPException(409, f"An account with e-mail {body.email} already exists")
    if body.employee_code and db.scalar(select(EmployeeProfile.id).where(EmployeeProfile.employee_code == body.employee_code)):
        raise HTTPException(409, f"Employee ID {body.employee_code} is already in use")
    roles = check_roles(db, cu, list(set(body.roles) | {"employee"}))
    if body.temp_password:
        validate_password_strength(body.temp_password)
    org = db.scalar(select(Organization))
    u = User(organization_id=org.id, email=body.email.lower(), full_name=body.full_name.strip(), status="invited")
    db.add(u)
    db.flush()
    db.add(EmployeeProfile(user_id=u.id, employee_code=body.employee_code or None, joining_date=body.joining_date,
                           phone=body.phone))
    db.flush()
    set_placement(db, u.id, body.department_id, body.designation_id, body.manager_id, cu.id)
    for r in roles:
        db.add(UserRole(user_id=u.id, role_id=r.id))
    if body.temp_password:
        apply_temp_password(db, u, body.temp_password)
    elif body.send_invite:
        issue_link(db, u, "activation", cu.id)
    audit(db, cu.id, "employee.create", "user", u.id,
          new={**body.model_dump(mode="json", exclude={"temp_password"}), "temp_password_set": bool(body.temp_password)}, ip=ip)
    return u


def apply_temp_password(db: Session, u: User, password: str) -> None:
    """The person can sign in with `password` now and must choose their own straight after. It is kept encrypted so
    an administrator can look it up until then, and e-mailed to the person (encrypted in the mail queue)."""
    from ...core.crypto import encrypt_str
    from ..notifications.service import frontend_link, queue_email
    enc = encrypt_str(password)
    u.password_hash = hash_password(password)
    u.must_change_password = True
    u.temp_password_encrypted = enc
    u.token_version = (u.token_version or 0) + 1  # any earlier session ends
    if u.status in ("invited", "pending_activation"):
        u.status = "active"
    for inv in db.scalars(select(EmployeeInvitation).where(EmployeeInvitation.user_id == u.id,
                                                           EmployeeInvitation.used_at.is_(None))):
        inv.used_at = clock.now()  # an open activation link would let someone else set the password
    queue_email(db, "temp_password", u, {"link": frontend_link("/login"), "email": u.email, "password_enc": enc},
                dedupe_key=f"email:temp_password:{u.id}:{enc[-16:]}")


def set_temp_password(db: Session, cu: CurrentUser, user_id: int, password: str, ip: str | None) -> dict:
    u = get_or_404(db, User, user_id, "Employee")
    _not_deleted(u)
    if u.id == cu.id:
        raise HTTPException(400, "Change your own password from your profile instead")
    if u.status not in ("active", "invited", "pending_activation"):
        raise HTTPException(409, "This account is not active; reactivate or approve it first")
    validate_password_strength(password)
    apply_temp_password(db, u, password)
    audit(db, cu.id, "employee.temp_password_set", "user", u.id, ip=ip)
    db.commit()
    return emp_out(db, u, _profile(db, u.id))


def view_temp_password(db: Session, cu: CurrentUser, user_id: int, ip: str | None) -> dict:
    """The temporary password, only while the person has not replaced it. Every look-up is audited."""
    from ...core.crypto import decrypt_str
    u = get_or_404(db, User, user_id, "Employee")
    if not (u.temp_password_encrypted and u.must_change_password):
        raise HTTPException(404, "There is no temporary password for this person (they have chosen their own)")
    audit(db, cu.id, "employee.temp_password_view", "user", u.id, ip=ip)
    db.commit()
    return {"temp_password": decrypt_str(u.temp_password_encrypted)}


def create(db: Session, cu: CurrentUser, body: EmployeeIn, ip: str | None) -> dict:
    u = create_employee(db, cu, body, ip)
    db.commit()
    return emp_out(db, u, _profile(db, u.id))


def update_employee(db: Session, cu: CurrentUser, user_id: int, body: EmployeeUpdate) -> dict:
    u = get_or_404(db, User, user_id, "Employee")
    _not_deleted(u)
    p = _profile(db, user_id)
    data = body.model_dump(exclude_unset=True)
    old = {"full_name": u.full_name, "employee_code": p.employee_code, "joining_date": p.joining_date, "phone": p.phone, "participates": p.participates}
    if "employee_code" in data and data["employee_code"] and db.scalar(select(EmployeeProfile.id).where(
            EmployeeProfile.employee_code == data["employee_code"], EmployeeProfile.user_id != user_id)):
        raise HTTPException(409, "Employee ID already in use")
    if "full_name" in data:
        u.full_name = data["full_name"].strip()
    for f in ("employee_code", "joining_date", "phone", "participates"):
        if f in data:
            setattr(p, f, data[f])
    if {"department_id", "designation_id", "manager_id"} & set(data):
        set_placement(db, user_id, data.get("department_id", p.department_id), data.get("designation_id", p.designation_id),
                      data.get("manager_id", p.manager_id), cu.id)
    audit(db, cu.id, "employee.update", "user", user_id, old,
          {"full_name": u.full_name, "employee_code": p.employee_code, "joining_date": p.joining_date, "phone": p.phone, "participates": p.participates})
    db.commit()
    return emp_out(db, u, p)


def _not_deleted(u: User) -> None:
    if u.status == "deleted":
        raise HTTPException(409, "This person was deleted and cannot be changed")


def employee_action(db: Session, cu: CurrentUser, user_id: int, action: str, ip: str | None) -> dict:
    from ..auth.service import issue_link
    u = get_or_404(db, User, user_id, "Employee")
    _not_deleted(u)
    if user_id == cu.id and action == "deactivate":
        raise HTTPException(400, "You cannot deactivate your own account")
    old = u.status
    if action == "deactivate":
        u.status = "inactive"
        u.token_version += 1
    elif action == "reactivate":
        u.status = "active" if u.password_hash else "invited"
    elif action == "resend-invite":
        if u.status != "invited":
            raise HTTPException(400, "This account is already activated")
        issue_link(db, u, "activation", cu.id)
    elif action == "cancel-invite":
        if u.status != "invited":
            raise HTTPException(400, "This account is already activated")
        open_links = list(db.scalars(select(EmployeeInvitation).where(
            EmployeeInvitation.user_id == u.id, EmployeeInvitation.purpose == "activation",
            EmployeeInvitation.used_at.is_(None), EmployeeInvitation.expires_at > clock.now())))
        if not open_links:
            raise HTTPException(400, "There is no open invitation to cancel")
        for inv in open_links:  # the link stops working; the account stays (pending activation) and can be re-invited
            inv.used_at = clock.now()
    elif action == "reset-access":
        u.token_version += 1  # sign out everywhere
        if u.status == "active":
            issue_link(db, u, "reset", cu.id)
    else:
        raise HTTPException(404, "Unknown action")
    audit(db, cu.id, f"employee.{action}", "user", u.id, {"status": old},
          {"status": u.status, **({"invitation": "cancelled"} if action == "cancel-invite" else {})}, ip=ip)
    db.commit()
    inv = latest_invitations(db, [u.id]).get(u.id)
    return {"status": u.status, "account_state": account_state(u, inv), "invitation": invitation_out(inv)}


def set_roles(db: Session, cu: CurrentUser, user_id: int, codes: list[str]) -> dict:
    u = get_or_404(db, User, user_id, "Employee")
    codes = list(set(codes) | {"employee"})
    roles = check_roles(db, cu, codes)
    old = sorted(db.scalars(select(Role.code).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == u.id)))
    if "super_admin" in old and "super_admin" not in codes and "super_admin" not in cu.roles:
        raise HTTPException(403, "Only a Super Admin can remove Super Admin")
    if u.id == cu.id and "super_admin" in old and "super_admin" not in codes:
        raise HTTPException(400, "You cannot remove your own Super Admin role")
    db.query(UserRole).filter(UserRole.user_id == u.id).delete()
    for r in roles:
        db.add(UserRole(user_id=u.id, role_id=r.id))
    u.token_version += 1
    audit(db, cu.id, "employee.roles", "user", u.id, {"roles": old}, {"roles": sorted(codes)})
    db.commit()
    return {"roles": sorted(codes)}


IMPORT_COLUMNS = ["full_name", "email", "employee_code", "department", "designation", "manager_email",
                  "joining_date", "roles"]
IMPORT_MAX_ROWS = 2000


def import_template(db: Session) -> str:
    """CSV template: the header plus one example row using real department / designation names when they exist."""
    import csv
    import io
    dept = db.scalar(select(Department.name).where(Department.is_active.is_(True)).order_by(Department.name))
    desig = db.scalar(select(Designation.name).where(Designation.is_active.is_(True)).order_by(Designation.name))
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(IMPORT_COLUMNS)
    w.writerow(["Jane Doe", "jane.doe@example.com", "E-1001", dept or "Engineering", desig or "Software Engineer",
                "", clock.now().date().isoformat(), "employee"])
    return buf.getvalue()


def _validate_import(db: Session, cu: CurrentUser, records: list[dict]) -> list[dict]:
    """Per-row validation shared by the dry run and the real import. A row may name another row of the same file
    as its manager (`manager_email`); such rows are created after their manager."""
    depts: dict[str, Department] = {}
    for d in db.scalars(select(Department)):
        depts[d.name.lower()] = d
        if d.code:
            depts.setdefault(d.code.lower(), d)
    desigs: dict[str, Designation] = {}
    for d in db.scalars(select(Designation)):
        desigs[d.name.lower()] = d
        if d.code:
            desigs.setdefault(d.code.lower(), d)
    roles: dict[str, str] = {}
    for r in db.scalars(select(Role)):
        roles[r.code.lower()] = r.code
        roles.setdefault(r.name.lower(), r.code)
    emails = {(r.get("email") or "").strip().lower() for r in records} - {""}
    managers = {(r.get("manager_email") or "").strip().lower() for r in records} - {""}
    existing_users = {e.lower(): i for i, e in db.execute(
        select(User.id, User.email).where(func.lower(User.email).in_(emails | managers)))} if emails | managers else {}
    codes = {(r.get("employee_code") or "").strip() for r in records} - {""}
    taken_codes = set(db.scalars(select(EmployeeProfile.employee_code).where(EmployeeProfile.employee_code.in_(codes)))) \
        if codes else set()

    out, seen_email, seen_code = [], {}, {}
    for i, r in enumerate(records, start=2):
        errs: list[str] = []
        name = (r.get("full_name") or "").strip()
        email = (r.get("email") or "").strip().lower()
        code = (r.get("employee_code") or "").strip() or None
        if not name:
            errs.append("full_name is required")
        if not email or not _valid_email(email):
            errs.append("a valid e-mail is required")
        elif email in seen_email:
            errs.append(f"duplicate e-mail in file (also row {seen_email[email]})")
        elif email in existing_users:
            errs.append("e-mail already has an account")
        if email:
            seen_email.setdefault(email, i)
        if code:
            if code in seen_code:
                errs.append(f"duplicate employee_code in file (also row {seen_code[code]})")
            elif code in taken_codes:
                errs.append(f"employee_code {code} is already in use")
            seen_code.setdefault(code, i)
        dept = desig = None
        if (raw := (r.get("department") or "").strip()):
            dept = depts.get(raw.lower())
            if not dept:
                errs.append(f"unknown department '{raw}'")
            elif not dept.is_active:
                errs.append(f"department '{raw}' is inactive")
        if (raw := (r.get("designation") or "").strip()):
            desig = desigs.get(raw.lower())
            if not desig:
                errs.append(f"unknown designation '{raw}'")
            elif not desig.is_active:
                errs.append(f"designation '{raw}' is inactive")
        jd = None
        if (raw := str(r.get("joining_date") or "").strip()):
            try:
                jd = date.fromisoformat(raw[:10])
            except ValueError:
                errs.append("joining_date must be YYYY-MM-DD")
        role_codes: list[str] = []
        for x in (r.get("roles") or "employee").replace(",", ";").split(";"):
            if not x.strip():
                continue
            c = roles.get(x.strip().lower())
            if not c:
                errs.append(f"unknown role '{x.strip()}'")
            elif c == "super_admin" and "super_admin" not in cu.roles:
                errs.append("only a Super Administrator can grant super_admin")
            elif c != "employee" and not cu.has("roles.manage"):
                errs.append(f"you cannot assign the role '{c}'")
            else:
                role_codes.append(c)
        out.append({"row": i, "full_name": name, "email": email, "employee_code": code,
                    "department": dept.name if dept else None, "designation": desig.name if desig else None,
                    "manager_email": (r.get("manager_email") or "").strip().lower() or None,
                    "joining_date": jd.isoformat() if jd else None, "roles": sorted(set(role_codes) | {"employee"}),
                    "errors": errs, "_dept": dept.id if dept else None, "_desig": desig.id if desig else None,
                    "_jd": jd, "_manager_id": None, "_manager_row": None})

    by_email = {x["email"]: x for x in out if x["email"] and seen_email.get(x["email"]) == x["row"]}
    for x in out:
        m = x["manager_email"]
        if not m:
            continue
        if m == x["email"]:
            x["errors"].append("an employee cannot report to themselves")
        elif m in by_email:
            x["_manager_row"] = by_email[m]
        elif m in existing_users:
            x["_manager_id"] = existing_users[m]
        else:
            x["errors"].append(f"manager '{m}' is neither an existing user nor a row in this file")
    # Circular reporting lines inside the file (a -> b -> a).
    for x in out:
        path, cur = [x], x["_manager_row"]
        while cur is not None and cur not in path:
            path.append(cur)
            cur = cur["_manager_row"]
        if cur is x:
            x["errors"].append("circular reporting line in file: " + " -> ".join(p["email"] for p in path + [x]))
    # A row whose manager row cannot be created cannot be created either.
    changed = True
    while changed:
        changed = False
        for x in out:
            mr = x["_manager_row"]
            if mr is not None and mr["errors"] and not x["errors"]:
                x["errors"].append(f"its manager (row {mr['row']}) has errors")
                changed = True
    return out


def _valid_email(v: str) -> bool:
    try:
        _email(v)
        return True
    except ValueError:
        return False


def import_employees(db: Session, cu: CurrentUser, filename: str, raw: bytes, dry_run: bool,
                     send_invite: bool = True) -> dict:
    """Dry run (default): validate every row and report what would happen; nothing is written. Real run: create the
    valid rows (managers before their reports), each in its own savepoint, and report created / failed rows."""
    try:
        records = parse_table(filename, raw)
    except Exception:
        raise HTTPException(422, "Could not read the file. Upload a UTF-8 CSV or an XLSX workbook with a header row.")
    if len(records) > IMPORT_MAX_ROWS:
        raise HTTPException(422, f"A file may contain at most {IMPORT_MAX_ROWS} rows")
    if records and not {"full_name", "email"} <= set(records[0]):
        raise HTTPException(422, "The header row must include at least full_name and email "
                                 f"(columns: {', '.join(IMPORT_COLUMNS)})")
    rows_ = _validate_import(db, cu, records)
    for x in rows_:
        x["status"] = "invalid" if x["errors"] else "ready"
    if not dry_run:
        created_ids: dict[int, int] = {}
        pending = [x for x in rows_ if not x["errors"]]
        while pending:
            progress = False
            for x in list(pending):
                mr = x["_manager_row"]
                if mr is not None and mr["row"] not in created_ids:
                    if mr["status"] == "failed":
                        x["errors"].append(f"its manager (row {mr['row']}) could not be created")
                        x["status"] = "failed"
                        pending.remove(x)
                        progress = True
                    continue
                try:
                    with db.begin_nested():
                        u = create_employee(db, cu, EmployeeIn(
                            full_name=x["full_name"], email=x["email"], employee_code=x["employee_code"],
                            department_id=x["_dept"], designation_id=x["_desig"],
                            manager_id=created_ids[mr["row"]] if mr is not None else x["_manager_id"],
                            joining_date=x["_jd"], roles=x["roles"], send_invite=send_invite))
                    created_ids[x["row"]] = u.id
                    x["status"] = "created"
                except HTTPException as e:
                    x["errors"].append(str(e.detail))
                    x["status"] = "failed"
                pending.remove(x)
                progress = True
            if not progress:  # cannot happen after the cycle check; guard against an endless loop
                for x in pending:
                    x["errors"].append("could not be ordered after its manager")
                    x["status"] = "failed"
                break
        audit(db, cu.id, "employee.import", "user", None, new={
            "file": filename, "rows": len(rows_), "created": sum(1 for x in rows_ if x["status"] == "created"),
            "failed": sum(1 for x in rows_ if x["status"] in ("failed", "invalid"))})
        db.commit()
    public = [{k: v for k, v in x.items() if not k.startswith("_")} for x in rows_]
    return {"dry_run": dry_run, "rows": public, "total": len(public),
            "valid": sum(1 for x in rows_ if x["status"] in ("ready", "created")),
            "invalid": sum(1 for x in rows_ if x["status"] in ("invalid", "failed")),
            "created": sum(1 for x in rows_ if x["status"] == "created"),
            "failed": sum(1 for x in rows_ if x["status"] == "failed")}


# ---------------------------------------------------------------- moving an employee (department / manager)

def _eligible(targets: dict, dept: int | None, desig: int | None, uid: int, takes_part: bool = True) -> bool:
    """Mirror of services.scheduler.eligible_user_ids for one hypothetical placement."""
    D, G, U = (targets or {}).get("department_ids") or [], (targets or {}).get("designation_ids") or [], \
        (targets or {}).get("user_ids") or []
    in_d, in_g, in_u = takes_part and dept in D, takes_part and desig in G, uid in U
    return (in_d and in_g) or in_u if D and G else in_d or in_g or in_u


def _names(db: Session, ids: list[int]) -> list[str]:
    names = {i: n for i, n in db.execute(select(User.id, User.full_name).where(User.id.in_(ids)))} if ids else {}
    return [names.get(i, f"#{i}") for i in ids]


def move_preview(db: Session, cu: CurrentUser, user_id: int, body: MoveIn) -> dict:
    """What moving the employee would change. Validates exactly like the move itself; writes nothing."""
    from ...core.permissions import ensure_can_manage_user
    ensure_can_manage_user(db, cu, user_id, "employees.manage")
    u = get_or_404(db, User, user_id, "Employee")
    p = _profile(db, user_id) or EmployeeProfile(user_id=user_id)
    sent = body.model_fields_set
    new_dept = body.department_id if "department_id" in sent else p.department_id
    new_desig = body.designation_id if "designation_id" in sent else p.designation_id
    new_mgr = body.manager_id if "manager_id" in sent else p.manager_id
    if new_dept and not db.get(Department, new_dept):
        raise HTTPException(422, "Unknown department")
    if new_desig and not db.get(Designation, new_desig):
        raise HTTPException(422, "Unknown designation")
    if new_mgr != p.manager_id:
        check_reporting_line(db, user_id, new_mgr)
    lk = _lookups(db)
    changes = []
    for field, old, new, names in (("department", p.department_id, new_dept, lk["dept"]),
                                   ("designation", p.designation_id, new_desig, lk["desig"]),
                                   ("manager", p.manager_id, new_mgr, lk["users"])):
        if old != new:
            changes.append({"field": field, "from": names.get(old), "to": names.get(new)})
    old_line = _names(db, manager_chain(db, user_id))
    new_line = _names(db, ([new_mgr] + manager_chain(db, new_mgr)) if new_mgr else [])
    heads = {d.id: d.head_user_id for d in db.scalars(select(Department))}
    from ...services.scheduler import participants  # local: scheduler imports this package's helpers
    part = bool(participants(db, {user_id}))
    assessments = []
    for a in db.scalars(select(Assessment).where(Assessment.status == "published")):
        before = _eligible(a.targets, p.department_id, p.designation_id, user_id, part)
        after = _eligible(a.targets, new_dept, new_desig, user_id, part)
        if before != after:
            assessments.append({"id": a.id, "name": a.name, "effect": "joins" if after else "leaves"})
    open_assignments = db.scalar(select(func.count()).select_from(AssessmentAssignment).where(
        AssessmentAssignment.user_id == user_id, AssessmentAssignment.status.in_(["assigned", "in_progress"])))
    plans = [{"id": pl.id, "title": pl.title, "status": pl.status} for pl in db.scalars(
        select(DevelopmentPlan).where(DevelopmentPlan.user_id == user_id,
                                      DevelopmentPlan.status.in_(["active", "recommended"])))]
    warnings = []
    if new_dept and new_desig and db.scalar(select(func.count()).select_from(DesignationDepartment).where(
            DesignationDepartment.designation_id == new_desig)) and not db.scalar(
            select(DesignationDepartment.id).where(DesignationDepartment.designation_id == new_desig,
                                                   DesignationDepartment.department_id == new_dept)):
        warnings.append(f"The designation {lk['desig'].get(new_desig)} is not linked to {lk['dept'].get(new_dept)}.")
    if new_mgr and new_dept:
        mp = _profile(db, new_mgr)
        if mp and mp.department_id not in (new_dept, None) and heads.get(new_dept) != new_mgr:
            warnings.append(f"{lk['users'].get(new_mgr)} works in {lk['dept'].get(mp.department_id)}, "
                            f"not in {lk['dept'].get(new_dept)}.")
    if user_id in heads.values() and new_dept != p.department_id:
        led = [lk["dept"][d] for d, h in heads.items() if h == user_id]
        warnings.append(f"{u.full_name} stays head of {', '.join(led)} until you change it.")
    return {
        "employee": {"id": u.id, "full_name": u.full_name},
        "changes": changes,
        "reporting_line": {"from": old_line, "to": new_line},
        "department_head": {"from": lk["users"].get(heads.get(p.department_id)),
                            "to": lk["users"].get(heads.get(new_dept))},
        "assessments": assessments,
        "open_assignments": open_assignments,
        "development_plans": plans,
        "warnings": warnings,
        "unchanged": "Past assessment results, ratings, reviews and department history are kept as they are.",
    }


def move_employee(db: Session, cu: CurrentUser, user_id: int, body: MoveIn, ip: str | None) -> dict:
    preview = move_preview(db, cu, user_id, body)
    if not preview["changes"]:
        raise HTTPException(422, "Nothing to change: choose a different department, designation or manager")
    p = _profile(db, user_id)
    sent = body.model_fields_set
    old = {"department_id": p.department_id if p else None, "designation_id": p.designation_id if p else None,
           "manager_id": p.manager_id if p else None}
    set_placement(db, user_id,
                  body.department_id if "department_id" in sent else old["department_id"],
                  body.designation_id if "designation_id" in sent else old["designation_id"],
                  body.manager_id if "manager_id" in sent else old["manager_id"], cu.id)
    p = _profile(db, user_id)
    audit(db, cu.id, "employee.move", "user", user_id, old,
          {"department_id": p.department_id, "designation_id": p.designation_id, "manager_id": p.manager_id,
           "reason": body.reason}, ip=ip)
    db.commit()
    return {"employee": emp_out(db, db.get(User, user_id), p), "changes": preview["changes"]}


# ---------------------------------------------------------------- self-registration approvals

REGISTRATION_SORTS = {"created": RegistrationRequest.created_at, "name": User.full_name, "email": User.email,
                      "decided": RegistrationRequest.decided_at, "status": RegistrationRequest.status}
REGISTRATIONS_CAP = 500


def _request_status():
    """The stored decision, and "activated" once an approved person has signed in with a password of their own."""
    return case((and_(RegistrationRequest.status == "approved", User.last_login_at.is_not(None), User.must_change_password.is_(False)), "activated"),
                else_=RegistrationRequest.status)


def _requests_in_scope(cu: CurrentUser):
    stmt = select(RegistrationRequest, User).join(User, User.id == RegistrationRequest.user_id)
    if not cu.org_wide:
        mine = select(Department.id).where(or_(Department.head_user_id == cu.id, Department.manager_user_id == cu.id))
        stmt = stmt.where(or_(RegistrationRequest.requested_department_id.is_(None),
                              RegistrationRequest.requested_department_id.in_(mine)))
    return stmt


def _open_request(db: Session, cu: CurrentUser, req_id: int) -> RegistrationRequest:
    """The request, when this person may decide it and nobody has yet."""
    req = db.scalar(_requests_in_scope(cu).with_only_columns(RegistrationRequest).where(RegistrationRequest.id == req_id))
    if req is None:
        raise HTTPException(404, "Registration not found")
    if req.status not in RegistrationRequest.OPEN:
        raise HTTPException(409, "Already decided")
    return req


def registration_counts(db: Session, cu: CurrentUser) -> dict:
    state = _request_status()
    by = dict(db.execute(_requests_in_scope(cu).with_only_columns(state, func.count()).group_by(state)).all())
    out = {k: by.get(k, 0) for k in ("pending", "under_review", "more_info", "approved", "activated", "rejected")}
    return {**out, "open": sum(by.get(k, 0) for k in RegistrationRequest.OPEN), "all": sum(by.values())}


def _code_owners(db: Session, codes: set[str]) -> dict[str, tuple[int, str]]:
    """{employee code in lower case: (user id, name)} of the people who have these codes on file."""
    if not codes:
        return {}
    return {c.lower(): (uid, name) for c, uid, name in db.execute(select(EmployeeProfile.employee_code, User.id, User.full_name).join(
        User, User.id == EmployeeProfile.user_id).where(func.lower(EmployeeProfile.employee_code).in_(codes)))}


def list_registrations(db: Session, cu: CurrentUser, status: str | None, q: str | None = None,
                       department_id: int | None = None, start: str | None = None, end: str | None = None,
                       sort: str | None = None, page: int | None = None,
                       page_size: int | None = None) -> list[dict] | dict:
    """Self-registration requests. `status` = pending | approved | rejected | all. Users without org-wide scope only
    see requests for departments they head or manage (plus ones with no department). Scope is applied in SQL
    before counting."""
    stmt = _requests_in_scope(cu)
    if status and status != "all":
        stmt = stmt.where(_request_status() == status if status != "open" else RegistrationRequest.status.in_(RegistrationRequest.OPEN))
    if department_id:
        stmt = stmt.where(RegistrationRequest.requested_department_id == department_id)
    if term := like(q):
        stmt = stmt.where(or_(func.lower(User.full_name).like(term, escape="\\"),
                              func.lower(User.email).like(term, escape="\\"),
                              func.lower(func.coalesce(RegistrationRequest.employee_code, "")).like(term, escape="\\")))
    if s := parse_day(start):
        stmt = stmt.where(RegistrationRequest.created_at >= s)
    if e := parse_day(end, end=True):
        stmt = stmt.where(RegistrationRequest.created_at < e)
    from ..auth.enrollment import topics_for_review
    p = PageParams(page, page_size, cap=REGISTRATIONS_CAP)
    total = count(db, stmt) if p.paged else None
    depts = {d.id: d.name for d in db.scalars(select(Department))}
    stmt = stmt.order_by(*order_by(sort, REGISTRATION_SORTS, "-created", RegistrationRequest.id))
    found = list(db.execute(stmt.add_columns(_request_status()).offset(p.offset).limit(p.limit)))
    owners = _code_owners(db, {r.employee_code.lower() for r, _, _ in found if r.employee_code})
    skills = topics_for_review(db, [u.id for _, u, _ in found])
    placed = {x.user_id: x for x in db.scalars(select(EmployeeProfile).where(EmployeeProfile.user_id.in_([u.id for _, u, _ in found] or [-1])))}
    titles = {d.id: d.name for d in db.scalars(select(Designation).where(Designation.id.in_(
        {x.designation_id for x in placed.values()} | {r.requested_designation_id for r, _, _ in found} | {-1})))}
    out = []
    for req, u, state in found:
        prof, owner = placed.get(u.id), owners.get((req.employee_code or "").lower())
        out.append({**row(req), "full_name": u.full_name, "email": u.email, "user_status": u.status, "email_verified": u.email_verified, "stage": state,
                    "requested_department": depts.get(req.requested_department_id) or req.requested_department_name,
                    "department_id": (prof and prof.department_id) or req.requested_department_id, "designation_id": (prof and prof.designation_id) or req.requested_designation_id,
                    "designation": titles.get((prof and prof.designation_id) or req.requested_designation_id),
                    "skills": skills.get(u.id, []),
                    # Compared with the records HR already keeps: the account was there before the request, or the code is somebody else's.
                    "known_employee": u.created_at < req.created_at - timedelta(seconds=5) and u.status in ("invited", "pending_activation"),
                    "code_belongs_to": owner[1] if owner and owner[0] != u.id else None})
    return envelope(out, total, p) if p.paged else out


def approve(db: Session, cu: CurrentUser, req_id: int, body: ApproveIn) -> dict:
    from ...core.crypto import decrypt_str
    from ..notifications.service import can_send_email
    from ..auth.service import approve_registration
    req = _open_request(db, cu, req_id)
    code = (body.employee_code if body.employee_code is not None else req.employee_code or "").strip() or None
    if code:
        owner = _code_owners(db, {code.lower()}).get(code.lower())
        if owner and owner[0] != req.user_id:
            raise HTTPException(409, f"Employee code {code} belongs to {owner[1]}. Correct the code, or ask the person for theirs.")
        req.employee_code = code
        _profile(db, req.user_id).employee_code = code
    wanted = req.requested_designation_name
    if body.add_designation and wanted and not body.designation_id:
        if not any(cu.has(p) for p in ("designations.manage", "departments.manage", "employees.manage")):
            raise HTTPException(403, "Only HR can add a designation. Choose one from the list.")
        d = db.scalar(select(Designation).where(func.lower(Designation.name) == wanted.lower()))
        if d is None:
            d = Designation(organization_id=cu.user.organization_id, name=wanted)
            db.add(d)
            db.flush()
            audit(db, cu.id, "designation.create", "designation", d.id, new={"name": wanted, "from": "enrollment"})
        d.is_active = True
        body.designation_id = d.id
    if wanted and not body.designation_id and not (_profile(db, req.user_id).designation_id or req.requested_designation_id):
        raise HTTPException(409, f"Choose a designation, or add “{wanted}” to the list")
    # An administrator may approve someone who has not verified their e-mail (the message may never have arrived).
    req.decision_note = body.note
    approve_registration(db, req, cu.id, body.department_id, body.designation_id, body.manager_id)
    out = {"ok": True, "emailed": can_send_email(db)}
    u = db.get(User, req.user_id)
    if not out["emailed"] and u.temp_password_encrypted and u.must_change_password and cu.has("employees.manage"):
        # Nobody will receive an e-mail: the approver passes the password on. Same right and record as looking it up.
        out["temp_password"] = decrypt_str(u.temp_password_encrypted)
        audit(db, cu.id, "employee.temp_password_view", "user", u.id)
    db.commit()
    return out


def start_review(db: Session, cu: CurrentUser, req_id: int) -> dict:
    """Someone picked the request up, so nobody else has to. Reversible: it stays open until a decision."""
    req = _open_request(db, cu, req_id)
    if req.status != "under_review":
        req.status = "under_review"
        audit(db, cu.id, "registration.review", "user", req.user_id)
        db.commit()
    return {"ok": True}


def ask_more(db: Session, cu: CurrentUser, req_id: int, note: str) -> dict:
    """Ask the person for something before deciding. They send the request again with the same e-mail."""
    from ..notifications.service import frontend_link, queue_email
    req = _open_request(db, cu, req_id)
    req.status, req.decision_note = "more_info", note.strip()
    u = db.get(User, req.user_id)
    queue_email(db, "access_more_info", u, {"note": req.decision_note, "link": frontend_link("/register")},
                dedupe_key=f"email:access_info:{req.id}:{int(clock.now().timestamp())}")
    audit(db, cu.id, "registration.more_info", "user", u.id, new={"note": req.decision_note})
    db.commit()
    return {"ok": True}


def reject(db: Session, cu: CurrentUser, req_id: int, body: ApproveIn) -> dict:
    req = _open_request(db, cu, req_id)
    req.status, req.decided_by, req.decided_at, req.decision_note = "rejected", cu.id, clock.now(), body.note
    u = db.get(User, req.user_id)
    if u.status not in ("invited", "pending_activation"):  # somebody HR added themselves keeps their invitation
        u.status = "rejected"
    audit(db, cu.id, "registration.reject", "user", req.user_id, new={"note": body.note})
    db.commit()
    return {"ok": True}

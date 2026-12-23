"""Organisation setup (quick setup page at /admin/setup, dashboard checklist) and the organisation structure view.

Setup progress is derived from the data itself (departments exist, heads are assigned, employees exist, ...); only
the moment an administrator pressed "Done" is stored (organizations.setup_completed_at, migration 0010).

Transactions: endpoint functions commit.
"""
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.permissions import scoped_user_ids
from ...core.security import CurrentUser
from ...models import (Assessment, Department, Designation, DesignationDepartment, EmailProviderSettings, EmployeeProfile,
                       Organization, Role, Skill, User, UserRole)
from ...services.audit import audit
from ...utils import iso
from ..assessments.service import recruitment_ids

DEFAULT_ORG_NAME = "My Organization"  # services.bootstrap creates the organisation with this name
# Roles that need no reporting manager (top of the organisation).
TOP_ROLES = {"super_admin", "org_admin"}
LEADERSHIP_ROLES = {"department_head", "team_lead", "assessment_manager", "performance_reviewer", "exam_reviewer",
                    "org_admin"}
STEPS = ["profile", "departments", "designations", "leadership", "employees", "roles", "review"]


def _roles_by_user(db: Session) -> dict[int, set[str]]:
    out: dict[int, set[str]] = {}
    for uid, code in db.execute(select(UserRole.user_id, Role.code).join(Role, Role.id == UserRole.role_id)):
        out.setdefault(uid, set()).add(code)
    return out


def setup_status(db: Session, cu: CurrentUser) -> dict:
    org = db.scalar(select(Organization))
    depts = list(db.scalars(select(Department)))
    active_depts = [d for d in depts if d.is_active]
    desigs = list(db.scalars(select(Designation)))
    active_desigs = [d for d in desigs if d.is_active]
    linked = set(db.scalars(select(DesignationDepartment.designation_id)))
    people = list(db.execute(select(User, EmployeeProfile).outerjoin(EmployeeProfile, EmployeeProfile.user_id == User.id)
                             .where(User.status.notin_(["rejected", "deleted", "candidate"]))))
    current = [(u, p) for u, p in people if u.status != "inactive"]
    roles = _roles_by_user(db)
    heads = {d.head_user_id for d in active_depts if d.head_user_id}
    managers = ({p.manager_id for _, p in current if p and p.manager_id}
                | {d.manager_user_id for d in active_depts if d.manager_user_id})
    role_rows = []
    for r in db.scalars(select(Role).order_by(Role.id)):
        role_rows.append({"code": r.code, "name": r.name,
                          "count": sum(1 for u, _ in current if r.code in roles.get(u.id, set()))})

    no_dept = [u.id for u, p in current if not (p and p.department_id)]
    no_desig = [u.id for u, p in current if not (p and p.designation_id)]
    no_mgr = [u.id for u, p in current
              if not (p and p.manager_id) and not roles.get(u.id, set()) & TOP_ROLES and u.id not in heads]
    heads_missing = [{"id": d.id, "name": d.name} for d in active_depts if not d.head_user_id]
    unlinked = [{"id": d.id, "name": d.name} for d in active_desigs if d.id not in linked]
    inactive_heads = [{"id": d.id, "name": d.name} for d in active_depts if d.head_user_id
                      and any(u.id == d.head_user_id and u.status == "inactive" for u, _ in people)]
    skills = db.scalar(select(func.count()).select_from(Skill).where(Skill.is_active.is_(True)))
    assessments = db.scalar(select(func.count()).select_from(Assessment).where(Assessment.status.notin_(("archived", "deleted")),
                                                                      Assessment.id.notin_(recruitment_ids())))
    leaders = sum(1 for u, _ in current if roles.get(u.id, set()) & LEADERSHIP_ROLES and u.id != cu.id)

    steps = {
        "profile": bool(org and org.name and org.name != DEFAULT_ORG_NAME),
        "departments": bool(active_depts),
        "designations": bool(active_desigs),
        "leadership": bool(active_depts) and not heads_missing,
        "employees": len(current) > 1,
        "roles": leaders > 0,
        "review": bool(org and org.setup_completed_at),
    }
    warnings = []
    if heads_missing:
        warnings.append({"step": "leadership", "message": f"{len(heads_missing)} active department(s) have no head: "
                         + ", ".join(d["name"] for d in heads_missing[:5]) + ("…" if len(heads_missing) > 5 else "")})
    if inactive_heads:
        warnings.append({"step": "leadership", "message": "Deactivated people still head: "
                         + ", ".join(d["name"] for d in inactive_heads)})
    if unlinked:
        warnings.append({"step": "designations", "message": f"{len(unlinked)} designation(s) apply to no department"})
    if no_dept:
        warnings.append({"step": "employees", "message": f"{len(no_dept)} employee(s) have no department"})
    if no_desig:
        warnings.append({"step": "employees", "message": f"{len(no_desig)} employee(s) have no designation"})
    if no_mgr:
        warnings.append({"step": "leadership", "message": f"{len(no_mgr)} employee(s) have no reporting manager"})
    return {
        "organization": {"name": org.name if org else None, "timezone": org.timezone if org else None,
                         "setup_completed_at": iso(org.setup_completed_at) if org else None},
        "counts": {
            "departments": len(active_depts), "departments_inactive": len(depts) - len(active_depts),
            "designations": len(active_desigs), "employees": len(current),
            "employees_active": sum(1 for u, _ in current if u.status == "active"),
            "employees_invited": sum(1 for u, _ in current if u.status == "invited"),
            "employees_deactivated": sum(1 for u, _ in people if u.status == "inactive"),
            "heads": len(heads), "managers": len(managers), "skills": skills or 0, "assessments": assessments or 0,
            "without_department": len(no_dept), "without_designation": len(no_desig), "without_manager": len(no_mgr),
        },
        "departments_without_head": heads_missing,
        # Invitations are always queued; this tells the UI whether they will actually be delivered now.
        "email_configured": bool(db.scalar(select(EmailProviderSettings.id))),
        "roles": role_rows,
        "steps": steps,
        "complete": sum(1 for k in STEPS[:-1] if steps[k]),
        "total": len(STEPS) - 1,
        "warnings": warnings,
    }


def complete_setup(db: Session, cu: CurrentUser) -> dict:
    org = db.scalar(select(Organization))
    if not db.scalar(select(func.count()).select_from(Department).where(Department.is_active.is_(True))):
        raise HTTPException(422, "Add at least one department before finishing the setup")
    old = iso(org.setup_completed_at)
    org.setup_completed_at = clock.now()
    audit(db, cu.id, "organization.setup_complete", "organization", org.id, {"setup_completed_at": old},
          {"setup_completed_at": iso(org.setup_completed_at)})
    db.commit()
    return setup_status(db, cu)


def structure(db: Session, cu: CurrentUser, include_inactive: bool = False) -> dict:
    """Organisation -> departments (nested by parent) -> head / manager -> members (with their manager, so the client
    can draw reporting lines). Callers without organisation-wide scope see only their departments and reports."""
    scope = scoped_user_ids(db, cu, "employees.view")
    org = db.scalar(select(Organization))
    stmt = (select(User, EmployeeProfile).outerjoin(EmployeeProfile, EmployeeProfile.user_id == User.id)
            .where(User.status.notin_(["rejected", "deleted", "candidate"])).order_by(User.full_name, User.id))
    if not include_inactive:
        stmt = stmt.where(User.status != "inactive")
    if scope is not None:
        stmt = stmt.where(User.id.in_(scope | {cu.id}))
    people = list(db.execute(stmt))
    desig = {d.id: d.name for d in db.scalars(select(Designation))}
    names = {i: n for i, n in db.execute(select(User.id, User.full_name))}
    dept_q = select(Department).order_by(Department.name)
    if scope is not None:
        mine = {d for d in db.scalars(select(Department.id).where(
            or_(Department.head_user_id == cu.id, Department.manager_user_id == cu.id)))}
        member_depts = {p.department_id for _, p in people if p and p.department_id}
        dept_q = dept_q.where(Department.id.in_(mine | member_depts))
    depts = list(db.scalars(dept_q))
    visible = {d.id for d in depts}

    def person(u: User, p: EmployeeProfile | None) -> dict:
        return {"id": u.id, "full_name": u.full_name, "email": u.email, "status": u.status,
                "designation_id": p.designation_id if p else None,
                "designation": desig.get(p.designation_id) if p else None,
                "manager_id": p.manager_id if p else None,
                "manager": names.get(p.manager_id) if p and p.manager_id else None}

    members: dict[int | None, list[dict]] = {}
    for u, p in people:
        did = p.department_id if p and p.department_id in visible else None
        if p and p.department_id and p.department_id not in visible:
            continue
        members.setdefault(did, []).append(person(u, p))
    out_depts = [{
        "id": d.id, "name": d.name, "code": d.code, "is_active": d.is_active,
        "parent_id": d.parent_id if d.parent_id in visible else None,
        "head": {"id": d.head_user_id, "full_name": names.get(d.head_user_id)} if d.head_user_id else None,
        "manager": {"id": d.manager_user_id, "full_name": names.get(d.manager_user_id)} if d.manager_user_id else None,
        "members": members.get(d.id, []),
    } for d in depts]
    return {
        "organization": {"id": org.id, "name": org.name} if org else None,
        "scope": "organization" if scope is None else "team",
        "departments": out_depts,
        "unassigned": members.get(None, []) if scope is None else [m for m in members.get(None, []) if m["id"] != cu.id],
        "total_people": len(people),
    }

"""Organization profile and settings, roles and their permissions, department membership history.

Transactions: endpoint functions commit.
"""
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.permissions import ROLE_SUMMARIES, ensure_can_view_user
from ...core.security import CurrentUser
from ...models import (Department, DepartmentMembership, Designation, Organization, OrganizationSettings, Permission,
                       Role, RolePermission)
from ...services.audit import audit
from ...utils import apply, get_or_404, row, rows
from .schemas import OrgIn, SettingsIn


def get_org(db: Session, cu: CurrentUser) -> dict:
    org = db.scalar(select(Organization))
    s = db.scalar(select(OrganizationSettings))
    data = {"organization": row(org)}
    if cu.has("settings.manage") or cu.has("org.manage"):
        data["settings"] = row(s)
    return data


ORG_FIELDS = ["name", "timezone", "date_format", "time_format", "working_days", "contact_email", "contact_phone",
              "website", "address"]


def update_org(db: Session, cu: CurrentUser, body: OrgIn) -> dict:
    org = db.scalar(select(Organization))
    data = body.model_dump(exclude_unset=True)
    for required in ("name", "timezone"):
        if required in data and not (data[required] or "").strip():
            raise HTTPException(422, f"Organisation {'name' if required == 'name' else 'time zone'} is required")
    if data.get("timezone"):
        try:
            ZoneInfo(data["timezone"])
        except Exception:
            raise HTTPException(422, "Unknown time zone")
    if data.get("working_days") is not None:
        days = data["working_days"]
        if not days or any(d not in range(1, 8) for d in days):
            raise HTTPException(422, "Working days must be weekday numbers 1 (Monday) to 7 (Sunday)")
        data["working_days"] = sorted(set(days))
    if data.get("website"):
        w = data["website"].strip()
        if not w.lower().startswith(("http://", "https://")):
            w = "https://" + w
        if " " in w or "." not in w:
            raise HTTPException(422, "Enter a valid website address")
        data["website"] = w
    for k in ("name", "contact_phone", "address"):
        if isinstance(data.get(k), str):
            data[k] = data[k].strip() or None
    old, new = apply(org, data, ORG_FIELDS)
    audit(db, cu.id, "organization.update", "organization", org.id, old, new)
    db.commit()
    return row(org)


def update_settings(db: Session, cu: CurrentUser, body: SettingsIn) -> dict:
    s = db.scalar(select(OrganizationSettings))
    data = body.model_dump(exclude_unset=True)
    if "rating_thresholds" in data:
        t = data["rating_thresholds"]
        if len(t) != 4 or sorted(t) != t or not all(0 <= x <= 100 for x in t):
            raise HTTPException(422, "Provide four ascending thresholds between 0 and 100")
    old, new = apply(s, data, list(SettingsIn.model_fields))
    if "unique_papers_default" in new:
        from ..assessments.templates import apply_unique_default
        apply_unique_default(db, s.unique_papers_default)
    audit(db, cu.id, "settings.update", "organization_settings", s.id, old, new)
    db.commit()
    return row(s)


def _role_out(db: Session, r: Role) -> dict:
    perms = list(db.scalars(select(Permission.code).join(RolePermission, RolePermission.permission_id == Permission.id)
                            .where(RolePermission.role_id == r.id)))
    return {**row(r), "summary": ROLE_SUMMARIES.get(r.code, r.description), "permissions": sorted(perms)}


def list_roles(db: Session) -> list[dict]:
    return [_role_out(db, r) for r in db.scalars(select(Role).order_by(Role.id))]


def get_role(db: Session, role_id: int) -> dict:
    return _role_out(db, get_or_404(db, Role, role_id, "Role"))


def role_options(db: Session) -> list[dict]:
    return [{"id": r.id, "code": r.code, "name": r.name, "description": r.description}
            for r in db.scalars(select(Role).order_by(Role.id))]


def list_permissions(db: Session) -> list[dict]:
    return rows(db.scalars(select(Permission).order_by(Permission.code)))


def set_role_permissions(db: Session, cu: CurrentUser, role_id: int, codes: list[str]) -> dict:
    role = get_or_404(db, Role, role_id, "Role")
    if role.code == "super_admin":
        raise HTTPException(400, "Super Admin always holds every permission")
    if role.code == "employee" and codes:
        raise HTTPException(400, "The Employee role is self-service only and cannot hold management permissions")
    if not cu.has("roles.manage") or ("super_admin" not in cu.roles and set(codes) - cu.permissions):
        raise HTTPException(403, "You cannot grant permissions you do not hold")
    perms = {p.code: p for p in db.scalars(select(Permission))}
    unknown = set(codes) - set(perms)
    if unknown:
        raise HTTPException(422, f"Unknown permissions: {', '.join(sorted(unknown))}")
    old = sorted(db.scalars(select(Permission.code).join(RolePermission, RolePermission.permission_id == Permission.id)
                            .where(RolePermission.role_id == role.id)))
    db.query(RolePermission).filter(RolePermission.role_id == role.id).delete()
    for c in set(codes):
        db.add(RolePermission(role_id=role.id, permission_id=perms[c].id))
    audit(db, cu.id, "role.permissions", "role", role.id, {"permissions": old}, {"permissions": sorted(set(codes))})
    db.commit()
    return {"ok": True}


def membership_history(db: Session, cu: CurrentUser, user_id: int) -> list[dict]:
    ensure_can_view_user(db, cu, user_id)
    depts = {d.id: d.name for d in db.scalars(select(Department))}
    desig = {d.id: d.name for d in db.scalars(select(Designation))}
    out = []
    for m in db.scalars(select(DepartmentMembership).where(DepartmentMembership.user_id == user_id)
                        .order_by(DepartmentMembership.started_at.desc(), DepartmentMembership.id.desc())):
        r = row(m)
        r["department"] = depts.get(m.department_id)
        r["designation"] = desig.get(m.designation_id)
        out.append(r)
    return out

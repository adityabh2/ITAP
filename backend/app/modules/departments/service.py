"""Departments and designations (the organisation's structure) and their required competencies.

Transactions: endpoint functions commit.
"""
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import (Department, DepartmentCompetency, DepartmentHistory, Designation, DesignationCompetency,
                       DesignationDepartment, EmployeeProfile, Organization, Skill, User)
from ...services.audit import audit
from ...utils import apply, get_or_404, row, rows
from ...utils.pagination import PageParams, envelope, fetch
from ..organization.listing import like, order_by
from .schemas import CompetencyIn, DepartmentIn, DeptDesignationIn, DesignationIn, LeadershipIn

DEPT_FIELDS = ["name", "code", "parent_id", "description", "head_user_id", "manager_user_id", "work_categories",
               "assessment_categories", "targets"]
# Leaders must hold an account that can still sign in or be activated.
LEADER_STATUSES = ("active", "invited")


def _code(value: str | None) -> str | None:
    """Codes are trimmed and upper-cased; blank means none."""
    v = (value or "").strip().upper()
    return v or None


def _check_dept_code(db: Session, code: str | None, own_id: int | None) -> None:
    if not code:
        return
    stmt = select(Department.id).where(func.upper(Department.code) == code)
    if own_id:
        stmt = stmt.where(Department.id != own_id)
    if db.scalar(stmt):
        raise HTTPException(409, f"A department with code {code} already exists")


def _check_parent(db: Session, dept_id: int | None, parent_id: int | None) -> None:
    """The parent must exist and must not be the department itself or one of its descendants (no cycles)."""
    if parent_id is None:
        return
    if not db.get(Department, parent_id):
        raise HTTPException(422, "Unknown parent department")
    if dept_id is None:
        return
    seen: set[int] = set()
    cur: int | None = parent_id
    while cur is not None and cur not in seen:
        if cur == dept_id:
            raise HTTPException(422, "A department cannot be placed under itself or one of its sub-departments")
        seen.add(cur)
        cur = db.scalar(select(Department.parent_id).where(Department.id == cur))


def _check_leader(db: Session, user_id: int | None, label: str) -> None:
    if user_id is None:
        return
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(422, f"Unknown {label}")
    if u.status not in LEADER_STATUSES:
        raise HTTPException(422, f"The {label} must be an active or invited account")


# ---------------------------------------------------------------- departments

def _count(db: Session, column, ids: list[int], active_people: bool = False) -> dict[int, int]:
    """{owner id: rows}. With `active_people` the rows are employee profiles and only active accounts count."""
    q = select(column, func.count()).where(column.in_(ids)).group_by(column)
    if active_people:
        q = q.join(User, User.id == EmployeeProfile.user_id).where(User.status == "active")
    return dict(db.execute(q).all())


def _depts_out(db: Session, items: list[Department]) -> list[dict]:
    ids = [d.id for d in items]
    members = _count(db, EmployeeProfile.department_id, ids, active_people=True)
    skills = _count(db, DepartmentCompetency.department_id, ids)
    parents = dict(db.execute(select(Department.id, Department.name).where(Department.id.in_({d.parent_id for d in items if d.parent_id}))).all())
    people = dict(db.execute(select(User.id, User.full_name).where(
        User.id.in_({x for d in items for x in (d.head_user_id, d.manager_user_id) if x}))).all())
    return [{**row(d), "parent_name": parents.get(d.parent_id), "member_count": members.get(d.id, 0), "skill_count": skills.get(d.id, 0),
             "head_name": people.get(d.head_user_id), "manager_name": people.get(d.manager_user_id)} for d in items]


def dept_out(db: Session, d: Department) -> dict:
    return _depts_out(db, [d])[0]


ORG_LIST_CAP = 1000


def _active_filter(stmt, col, status: str | None, include_inactive: bool):
    if status == "active":
        return stmt.where(col.is_(True))
    if status == "inactive":
        return stmt.where(col.is_(False))
    return stmt if include_inactive or status == "all" else stmt.where(col.is_(True))


def list_departments(db: Session, include_inactive: bool, q: str | None = None, status: str | None = None,
                     sort: str | None = None, page: int | None = None, page_size: int | None = None) -> list[dict] | dict:
    """`status` = active | inactive | all (overrides `include_inactive`); `sort` = name | members | created."""
    stmt = _active_filter(select(Department), Department.is_active, status, include_inactive)
    if term := like(q):
        stmt = stmt.where(or_(func.lower(Department.name).like(term, escape="\\"),
                              func.lower(func.coalesce(Department.code, "")).like(term, escape="\\"),
                              func.lower(func.coalesce(Department.description, "")).like(term, escape="\\")))
    members = (select(func.count()).select_from(EmployeeProfile).join(User, User.id == EmployeeProfile.user_id)
               .where(EmployeeProfile.department_id == Department.id, User.status == "active").scalar_subquery())
    stmt = stmt.order_by(*order_by(sort, {"name": Department.name, "members": members,
                                          "created": Department.created_at}, "name", Department.id))
    p = PageParams(page, page_size, cap=ORG_LIST_CAP)
    items, total = fetch(db, stmt, p)
    out = _depts_out(db, items)
    return envelope(out, total, p) if p.paged else out


def get_department(db: Session, dept_id: int) -> dict:
    d = get_or_404(db, Department, dept_id, "Department")
    out = dept_out(db, d)
    members = db.execute(select(User, EmployeeProfile).join(EmployeeProfile, EmployeeProfile.user_id == User.id)
                         .where(EmployeeProfile.department_id == d.id).order_by(User.full_name))
    desig = {x.id: x.name for x in db.scalars(select(Designation))}
    out["members"] = [{"id": u.id, "full_name": u.full_name, "email": u.email, "status": u.status,
                       "designation": desig.get(p.designation_id), "employee_code": p.employee_code}
                      for u, p in members]
    out["competencies"] = [{"skill_id": c.skill_id, "skill": db.get(Skill, c.skill_id).name,
                            "required_level": c.required_level, "weight": c.weight}
                           for c in db.scalars(select(DepartmentCompetency).where(DepartmentCompetency.department_id == d.id))]
    out["designations"] = [{"id": x.id, "name": x.name} for x in db.scalars(
        select(Designation).join(DesignationDepartment, DesignationDepartment.designation_id == Designation.id)
        .where(DesignationDepartment.department_id == d.id))]
    out["history"] = rows(db.scalars(select(DepartmentHistory).where(DepartmentHistory.department_id == d.id)
                                     .order_by(DepartmentHistory.at.desc()).limit(100)))
    return out


def _dept_hist(db: Session, d: Department, actor: int, action: str, details: dict) -> None:
    db.add(DepartmentHistory(department_id=d.id, actor_id=actor, action=action, details=details, at=clock.now()))


def create_department(db: Session, cu: CurrentUser, body: DepartmentIn) -> dict:
    if db.scalar(select(Department.id).where(func.lower(Department.name) == body.name.strip().lower())):
        raise HTTPException(409, "A department with this name already exists")
    code = _code(body.code)
    _check_dept_code(db, code, None)
    _check_parent(db, None, body.parent_id)
    _check_leader(db, body.head_user_id, "department head")
    _check_leader(db, body.manager_user_id, "department manager")
    org = db.scalar(select(Organization))
    d = Department(organization_id=org.id, **{**body.model_dump(), "name": body.name.strip(), "code": code})
    db.add(d)
    db.flush()
    _dept_hist(db, d, cu.id, "created", body.model_dump())
    audit(db, cu.id, "department.create", "department", d.id, new=body.model_dump())
    db.commit()
    return dept_out(db, d)


def update_department(db: Session, cu: CurrentUser, dept_id: int, body: DepartmentIn) -> dict:
    d = get_or_404(db, Department, dept_id, "Department")
    clash = db.scalar(select(Department.id).where(func.lower(Department.name) == body.name.strip().lower(), Department.id != d.id))
    if clash:
        raise HTTPException(409, "A department with this name already exists")
    data = {**body.model_dump(), "name": body.name.strip()}
    # Older clients do not send code / parent_id: leave them unchanged instead of clearing them.
    for k in ("code", "parent_id"):
        if k not in body.model_fields_set:
            data.pop(k)
    if "code" in data:
        data["code"] = _code(data["code"])
        _check_dept_code(db, data["code"], d.id)
    if "parent_id" in data:
        _check_parent(db, d.id, data["parent_id"])
    if data["head_user_id"] != d.head_user_id:
        _check_leader(db, data["head_user_id"], "department head")
    if data["manager_user_id"] != d.manager_user_id:
        _check_leader(db, data["manager_user_id"], "department manager")
    old, new = apply(d, data, DEPT_FIELDS)
    _dept_hist(db, d, cu.id, "updated", {"old": {k: str(v) for k, v in old.items()}, "new": {k: str(v) for k, v in new.items()}})
    audit(db, cu.id, "department.update", "department", d.id, old, new)
    db.commit()
    return dept_out(db, d)


def set_leadership(db: Session, cu: CurrentUser, dept_id: int, body: LeadershipIn) -> dict:
    """Set only the department head / manager (quick setup page)."""
    d = get_or_404(db, Department, dept_id, "Department")
    data = body.model_dump(exclude_unset=True)
    if "head_user_id" in data and data["head_user_id"] != d.head_user_id:
        _check_leader(db, data["head_user_id"], "department head")
    if "manager_user_id" in data and data["manager_user_id"] != d.manager_user_id:
        _check_leader(db, data["manager_user_id"], "department manager")
    old, new = apply(d, data, ["head_user_id", "manager_user_id"])
    if old != new:
        _dept_hist(db, d, cu.id, "leadership_updated", {"old": old, "new": new})
        audit(db, cu.id, "department.leadership", "department", d.id, old, new)
    db.commit()
    return dept_out(db, d)


def toggle_department(db: Session, cu: CurrentUser, dept_id: int, action: str) -> dict:
    if action not in ("activate", "deactivate"):
        raise HTTPException(404, "Unknown action")
    d = get_or_404(db, Department, dept_id, "Department")
    d.is_active = action == "activate"
    _dept_hist(db, d, cu.id, action + "d", {})
    audit(db, cu.id, f"department.{action}", "department", d.id, new={"is_active": d.is_active})
    db.commit()
    return dept_out(db, d)


def set_department_competencies(db: Session, cu: CurrentUser, dept_id: int, body: list[CompetencyIn]) -> dict:
    from .skill_links import check_whole_list
    check_whole_list(db, body)
    d = get_or_404(db, Department, dept_id, "Department")
    old = {c.skill_id: c.required_level for c in db.scalars(select(DepartmentCompetency).where(DepartmentCompetency.department_id == d.id))}
    db.query(DepartmentCompetency).filter(DepartmentCompetency.department_id == d.id).delete()
    for c in body:
        get_or_404(db, Skill, c.skill_id, "Skill")
        db.add(DepartmentCompetency(department_id=d.id, **c.model_dump()))
    _dept_hist(db, d, cu.id, "competencies_updated", {"count": len(body)})
    audit(db, cu.id, "skill_framework.department", "department", d.id, {"competencies": old},
          {"competencies": {c.skill_id: c.required_level for c in body}})
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- designations

def _desigs_out(db: Session, items: list[Designation]) -> list[dict]:
    ids = [d.id for d in items]
    people = _count(db, EmployeeProfile.designation_id, ids, active_people=True)
    depts: dict[int, list[int]] = {}
    for did, dept in db.execute(select(DesignationDepartment.designation_id, DesignationDepartment.department_id)
                                .where(DesignationDepartment.designation_id.in_(ids))):
        depts.setdefault(did, []).append(dept)
    needs: dict[int, list[dict]] = {}
    for c, name in db.execute(select(DesignationCompetency, Skill.name).join(Skill, Skill.id == DesignationCompetency.skill_id)
                              .where(DesignationCompetency.designation_id.in_(ids)).order_by(func.lower(Skill.name))):
        needs.setdefault(c.designation_id, []).append(
            {"skill_id": c.skill_id, "skill": name, "required_level": c.required_level, "weight": c.weight})
    return [{**row(d), "department_ids": depts.get(d.id, []), "competencies": needs.get(d.id, []), "skill_count": len(needs.get(d.id, [])),
             "employee_count": people.get(d.id, 0)} for d in items]


def desig_out(db: Session, d: Designation) -> dict:
    return _desigs_out(db, [d])[0]


def list_designations(db: Session, department_id: int | None, include_inactive: bool, q: str | None = None,
                      status: str | None = None, sort: str | None = None, page: int | None = None,
                      page_size: int | None = None) -> list[dict] | dict:
    """`status` = active | inactive | all (overrides `include_inactive`); `sort` = name | employees | created."""
    stmt = _active_filter(select(Designation), Designation.is_active, status, include_inactive)
    if department_id:
        stmt = stmt.where(Designation.id.in_(select(DesignationDepartment.designation_id).where(
            DesignationDepartment.department_id == department_id)))
    if term := like(q):
        stmt = stmt.where(or_(func.lower(Designation.name).like(term, escape="\\"),
                              func.lower(func.coalesce(Designation.code, "")).like(term, escape="\\")))
    employees = (select(func.count()).select_from(EmployeeProfile).join(User, User.id == EmployeeProfile.user_id)
                 .where(EmployeeProfile.designation_id == Designation.id, User.status == "active").scalar_subquery())
    stmt = stmt.order_by(*order_by(sort, {"name": Designation.name, "employees": employees,
                                          "created": Designation.created_at}, "name", Designation.id))
    p = PageParams(page, page_size, cap=ORG_LIST_CAP)
    items, total = fetch(db, stmt, p)
    out = _desigs_out(db, items)
    return envelope(out, total, p) if p.paged else out


def _save_desig(db: Session, d: Designation, body: DesignationIn) -> None:
    db.query(DesignationDepartment).filter(DesignationDepartment.designation_id == d.id).delete()
    for did in set(body.department_ids):
        get_or_404(db, Department, did, "Department")
        db.add(DesignationDepartment(designation_id=d.id, department_id=did))


def _check_desig_code(db: Session, code: str | None, own_id: int | None) -> None:
    if not code:
        return
    stmt = select(Designation.id).where(func.upper(Designation.code) == code)
    if own_id:
        stmt = stmt.where(Designation.id != own_id)
    if db.scalar(stmt):
        raise HTTPException(409, f"A designation with code {code} already exists")


def create_designation(db: Session, cu: CurrentUser, body: DesignationIn) -> dict:
    if db.scalar(select(Designation.id).where(func.lower(Designation.name) == body.name.strip().lower())):
        raise HTTPException(409, "A designation with this name already exists")
    code = _code(body.code)
    _check_desig_code(db, code, None)
    org = db.scalar(select(Organization))
    data = body.model_dump(exclude={"department_ids"})
    d = Designation(organization_id=org.id, **{**data, "name": body.name.strip(), "code": code})
    db.add(d)
    db.flush()
    _save_desig(db, d, body)
    audit(db, cu.id, "designation.create", "designation", d.id, new=body.model_dump())
    db.commit()
    return desig_out(db, d)


def update_designation(db: Session, cu: CurrentUser, desig_id: int, body: DesignationIn) -> dict:
    d = get_or_404(db, Designation, desig_id, "Designation")
    if db.scalar(select(Designation.id).where(func.lower(Designation.name) == body.name.strip().lower(), Designation.id != d.id)):
        raise HTTPException(409, "A designation with this name already exists")
    data = {**body.model_dump(), "name": body.name.strip()}
    if "code" in body.model_fields_set:
        data["code"] = _code(body.code)
        _check_desig_code(db, data["code"], d.id)
    else:
        data.pop("code")
    old, new = apply(d, data, ["name", "code", "description", "responsibilities", "assessment_categories",
                               "evaluation_criteria"])
    _save_desig(db, d, body)
    audit(db, cu.id, "designation.update", "designation", d.id, old, new)
    db.commit()
    return desig_out(db, d)


def add_department_designation(db: Session, cu: CurrentUser, dept_id: int, body: DeptDesignationIn) -> tuple[dict, bool]:
    """Designations belong to the organisation and are linked to departments. Adding a name to a department
    creates the designation, or links the organisation's existing one of that name (case-insensitive). 409 when the
    department already has it. Returns (designation, created)."""
    d = get_or_404(db, Department, dept_id, "Department")
    if not d.is_active:
        raise HTTPException(422, "This department is inactive")
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Designation name is required")
    desig = db.scalar(select(Designation).where(func.lower(Designation.name) == name.lower()))
    created = desig is None
    if desig is not None:
        if db.scalar(select(DesignationDepartment.id).where(DesignationDepartment.designation_id == desig.id,
                                                            DesignationDepartment.department_id == d.id)):
            raise HTTPException(409, f"{d.name} already has the designation {desig.name}")
        if not desig.is_active:
            desig.is_active = True
    else:
        org = db.scalar(select(Organization))
        desig = Designation(organization_id=org.id, name=name)
        db.add(desig)
        db.flush()
    db.add(DesignationDepartment(designation_id=desig.id, department_id=d.id))
    audit(db, cu.id, "designation.create" if created else "designation.link", "designation", desig.id,
          new={"name": desig.name, "department_id": d.id})
    db.commit()
    return desig_out(db, desig), created


def toggle_designation(db: Session, cu: CurrentUser, desig_id: int, action: str) -> dict:
    if action not in ("activate", "deactivate"):
        raise HTTPException(404, "Unknown action")
    d = get_or_404(db, Designation, desig_id, "Designation")
    d.is_active = action == "activate"
    audit(db, cu.id, f"designation.{action}", "designation", d.id)
    db.commit()
    return desig_out(db, d)


def set_designation_competencies(db: Session, cu: CurrentUser, desig_id: int, body: list[CompetencyIn]) -> dict:
    from .skill_links import check_whole_list
    check_whole_list(db, body)
    d = get_or_404(db, Designation, desig_id, "Designation")
    old = {c.skill_id: c.required_level for c in db.scalars(select(DesignationCompetency).where(DesignationCompetency.designation_id == d.id))}
    db.query(DesignationCompetency).filter(DesignationCompetency.designation_id == d.id).delete()
    for c in body:
        get_or_404(db, Skill, c.skill_id, "Skill")
        db.add(DesignationCompetency(designation_id=d.id, **c.model_dump()))
    audit(db, cu.id, "skill_framework.designation", "designation", d.id, {"competencies": old},
          {"competencies": {c.skill_id: c.required_level for c in body}})
    db.commit()
    return {"ok": True}

"""Departments and designations. Services commit."""
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ...schemas.common import OkResponse, Page
from . import service, skill_links
from .schemas import (CompetencyIn, DepartmentDetail, DepartmentIn, DepartmentOut, DeptDesignationIn, DesignationIn,
                      DesignationOut, LeadershipIn)

router = APIRouter(tags=["organization"])


@router.get("/departments", response_model=Page[DepartmentOut] | list[DepartmentOut])
def list_departments(include_inactive: bool = False, q: str | None = None, status: str | None = None,
                     sort: str | None = None, page: int | None = Query(None, ge=1),
                     page_size: int | None = Query(None, ge=1), cu: CurrentUser = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    """Without `page`: the capped array used by pickers. With `page`: the standard page envelope.
    `status` = active | inactive | all; `sort` = name | members | created (prefix `-` for descending)."""
    return service.list_departments(db, include_inactive, q, status, sort, page, page_size)


@router.get("/departments/{dept_id}", response_model=DepartmentDetail)
def get_department(dept_id: int, cu: CurrentUser = Depends(require("employees.view", "departments.manage")),
                   db: Session = Depends(get_db)):
    return service.get_department(db, dept_id)


@router.post("/departments", status_code=201, response_model=DepartmentOut)
def create_department(body: DepartmentIn, cu: CurrentUser = Depends(require("departments.manage")),
                      db: Session = Depends(get_db)):
    return service.create_department(db, cu, body)


@router.put("/departments/{dept_id}", response_model=DepartmentOut)
def update_department(dept_id: int, body: DepartmentIn, cu: CurrentUser = Depends(require("departments.manage")),
                      db: Session = Depends(get_db)):
    return service.update_department(db, cu, dept_id, body)


@router.put("/departments/{dept_id}/leadership", response_model=DepartmentOut)
def set_leadership(dept_id: int, body: LeadershipIn, cu: CurrentUser = Depends(require("departments.manage")),
                   db: Session = Depends(get_db)):
    """Change only the department head and/or department manager (fields not sent are kept)."""
    return service.set_leadership(db, cu, dept_id, body)


@router.post("/departments/{dept_id}/designations", response_model=DesignationOut)
def add_department_designation(dept_id: int, body: DeptDesignationIn, response: Response,
                               cu: CurrentUser = Depends(require("designations.manage")), db: Session = Depends(get_db)):
    """Add a designation to a department by name: creates it (201) or links the organisation's existing designation
    of that name (200); 409 when the department already has it."""
    out, created = service.add_department_designation(db, cu, dept_id, body)
    response.status_code = 201 if created else 200
    return out


@router.get("/departments/{dept_id}/skills")
def department_skills(dept_id: int, cu: CurrentUser = Depends(require("skills.manage", "departments.manage", "employees.view")),
                      db: Session = Depends(get_db)):
    """The skills this department requires, by name."""
    return skill_links.listed(db, "department", dept_id)


@router.post("/departments/{dept_id}/skills")
def add_department_skills(dept_id: int, body: skill_links.AddSkillsIn, cu: CurrentUser = Depends(require("skills.manage")),
                          db: Session = Depends(get_db)):
    """Require several skills in this department at once (existing by id, new by name). Repeating it adds nothing."""
    return skill_links.add(db, cu, "department", dept_id, body)


@router.patch("/departments/{dept_id}/skills/{skill_id}")
def edit_department_skill(dept_id: int, skill_id: int, body: skill_links.EditSkillIn,
                          cu: CurrentUser = Depends(require("skills.manage")), db: Session = Depends(get_db)):
    return skill_links.edit(db, cu, "department", dept_id, skill_id, body)


@router.delete("/departments/{dept_id}/skills/{skill_id}")
def remove_department_skill(dept_id: int, skill_id: int, cu: CurrentUser = Depends(require("skills.manage")),
                            db: Session = Depends(get_db)):
    """Stops requiring the skill here. The skill itself stays in the catalogue."""
    return skill_links.remove(db, cu, "department", dept_id, skill_id)


@router.post("/departments/{dept_id}/{action}", response_model=DepartmentOut)
def toggle_department(dept_id: int, action: str, cu: CurrentUser = Depends(require("departments.manage")),
                      db: Session = Depends(get_db)):
    return service.toggle_department(db, cu, dept_id, action)


@router.put("/departments/{dept_id}/competencies", response_model=OkResponse)
def set_department_competencies(dept_id: int, body: list[CompetencyIn],
                                cu: CurrentUser = Depends(require("skills.manage")), db: Session = Depends(get_db)):
    return service.set_department_competencies(db, cu, dept_id, body)


@router.get("/designations", response_model=Page[DesignationOut] | list[DesignationOut])
def list_designations(department_id: int | None = None, include_inactive: bool = False, q: str | None = None,
                      status: str | None = None, sort: str | None = None, page: int | None = Query(None, ge=1),
                      page_size: int | None = Query(None, ge=1),
                      cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """`status` = active | inactive | all; `sort` = name | employees | created. Paged with `page`."""
    return service.list_designations(db, department_id, include_inactive, q, status, sort, page, page_size)


@router.post("/designations", status_code=201, response_model=DesignationOut)
def create_designation(body: DesignationIn, cu: CurrentUser = Depends(require("designations.manage")),
                       db: Session = Depends(get_db)):
    return service.create_designation(db, cu, body)


@router.put("/designations/{desig_id}", response_model=DesignationOut)
def update_designation(desig_id: int, body: DesignationIn, cu: CurrentUser = Depends(require("designations.manage")),
                       db: Session = Depends(get_db)):
    return service.update_designation(db, cu, desig_id, body)


@router.get("/designations/{desig_id}/skills")
def designation_skills(desig_id: int, cu: CurrentUser = Depends(require("skills.manage", "designations.manage", "employees.view")),
                       db: Session = Depends(get_db)):
    """The skills this designation requires, by name."""
    return skill_links.listed(db, "designation", desig_id)


@router.post("/designations/{desig_id}/skills")
def add_designation_skills(desig_id: int, body: skill_links.AddSkillsIn, cu: CurrentUser = Depends(require("skills.manage")),
                           db: Session = Depends(get_db)):
    return skill_links.add(db, cu, "designation", desig_id, body)


@router.patch("/designations/{desig_id}/skills/{skill_id}")
def edit_designation_skill(desig_id: int, skill_id: int, body: skill_links.EditSkillIn,
                           cu: CurrentUser = Depends(require("skills.manage")), db: Session = Depends(get_db)):
    return skill_links.edit(db, cu, "designation", desig_id, skill_id, body)


@router.delete("/designations/{desig_id}/skills/{skill_id}")
def remove_designation_skill(desig_id: int, skill_id: int, cu: CurrentUser = Depends(require("skills.manage")),
                             db: Session = Depends(get_db)):
    return skill_links.remove(db, cu, "designation", desig_id, skill_id)


@router.post("/designations/{desig_id}/{action}", response_model=DesignationOut)
def toggle_designation(desig_id: int, action: str, cu: CurrentUser = Depends(require("designations.manage")),
                       db: Session = Depends(get_db)):
    return service.toggle_designation(db, cu, desig_id, action)


@router.put("/designations/{desig_id}/competencies", response_model=OkResponse)
def set_designation_competencies(desig_id: int, body: list[CompetencyIn],
                                 cu: CurrentUser = Depends(require("skills.manage")), db: Session = Depends(get_db)):
    return service.set_designation_competencies(db, cu, desig_id, body)

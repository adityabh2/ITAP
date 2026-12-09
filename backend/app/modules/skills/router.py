"""Skill framework and employee skill profiles. Services commit."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ...schemas.common import OkResponse, Page
from . import service
from .schemas import CategoryIn, EvidenceIn, LevelIn, RatingIn, RequirementIn, SkillIn, SkillOut

router = APIRouter(tags=["skills"])


@router.get("/proficiency-levels")
def levels(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.list_levels(db)


@router.put("/proficiency-levels", response_model=OkResponse)
def set_levels(body: list[LevelIn], cu: CurrentUser = Depends(require("skills.manage")), db: Session = Depends(get_db)):
    return service.set_levels(db, cu, body)


@router.get("/skill-categories")
def categories(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.list_categories(db)


@router.post("/skill-categories", status_code=201)
def create_category(body: CategoryIn, cu: CurrentUser = Depends(require("skills.manage")), db: Session = Depends(get_db)):
    return service.create_category(db, cu, body)


@router.put("/skill-categories/{cat_id}")
def update_category(cat_id: int, body: CategoryIn, cu: CurrentUser = Depends(require("skills.manage")),
                    db: Session = Depends(get_db)):
    return service.update_category(db, cu, cat_id, body)


@router.get("/skills", response_model=Page[SkillOut] | list[SkillOut])
def list_skills(include_inactive: bool = False, department_id: int | None = None, q: str | None = None,
                category_id: int | None = None, difficulty: str | None = None, status: str | None = None,
                module_id: int | None = None, designation_id: int | None = None, sort: str | None = None,
                page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1),
                cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Skills library; paged with `page` (docs/PAGINATION_STANDARD.md). `sort` = name | category | difficulty |
    target | created | updated."""
    return service.list_skills(db, include_inactive, department_id, q, category_id, difficulty, status, module_id,
                               designation_id, sort, page, page_size)


@router.post("/skills", status_code=201, response_model=SkillOut)
def create_skill(body: SkillIn, cu: CurrentUser = Depends(require("skills.manage")), db: Session = Depends(get_db)):
    return service.create_skill(db, cu, body)


@router.put("/skills/{skill_id}", response_model=SkillOut)
def update_skill(skill_id: int, body: SkillIn, cu: CurrentUser = Depends(require("skills.manage")),
                 db: Session = Depends(get_db)):
    return service.update_skill(db, cu, skill_id, body)


@router.get("/employees/{user_id}/skills")
def employee_skills(user_id: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.employee_skills(db, cu, user_id)


@router.get("/employees/{user_id}/skills/history")
def skill_history(user_id: int, skill_id: int | None = None, cu: CurrentUser = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    """Per-skill time series (official levels and assessment scores) and the strongest / weakest skills."""
    return service.skill_history(db, cu, user_id, skill_id)


@router.post("/employees/{user_id}/skills/{skill_id}/rating", response_model=OkResponse)
def rate_skill(user_id: int, skill_id: int, body: RatingIn, cu: CurrentUser = Depends(get_current_user),
               db: Session = Depends(get_db)):
    return service.rate_skill(db, cu, user_id, skill_id, body)


@router.put("/employees/{user_id}/skills/{skill_id}/requirement", response_model=OkResponse)
def set_requirement(user_id: int, skill_id: int, body: RequirementIn,
                    cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Responsibility-specific requirement for one employee (null removes the override)."""
    return service.set_requirement(db, cu, user_id, skill_id, body)


@router.get("/employees/{user_id}/skills/{skill_id}/evidence")
def skill_evidence(user_id: int, skill_id: int, source_type: str | None = None,
                   page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1),
                   cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Assessment / work / review evidence and rating history. Evidence is paged with `page`."""
    return service.skill_evidence(db, cu, user_id, skill_id, source_type, page, page_size)


@router.post("/employees/{user_id}/skills/{skill_id}/evidence", status_code=201)
def add_evidence(user_id: int, skill_id: int, body: EvidenceIn, cu: CurrentUser = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    """Structured competency-review evidence recorded by an authorised manager."""
    return service.add_evidence(db, cu, user_id, skill_id, body)


@router.get("/skills/matrix")
def department_matrix(department_id: int | None = None, cu: CurrentUser = Depends(require("employees.view")),
                      db: Session = Depends(get_db)):
    return service.department_matrix(db, cu, department_id)

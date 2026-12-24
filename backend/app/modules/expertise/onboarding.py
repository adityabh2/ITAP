"""First sign-in profile: department, designation and at least one topic the person works with.

An employee whose profile lacks any of these is asked for them before the portal opens (the sign-in answer carries
``onboarding_required``; the pages check it). People who manage employees are not held up. What an administrator
already set is never changed here: the employee only fills what is missing. A part the organisation has not set up
at all (no departments, or no designations) is not asked for."""
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.security import CurrentUser
from ...models import Department, Designation, EmployeeProfile, UserTopic
from . import service
from .schemas import MAX_TOPICS, Details, Levels

EXEMPT_PERMISSION = "employees.manage"


class OnboardingIn(BaseModel):
    department_id: int | None = None
    designation_id: int | None = None
    topics: list[str] = Field(default_factory=list, max_length=MAX_TOPICS)
    levels: Levels = Field(default_factory=dict, max_length=MAX_TOPICS)
    details: Details = Field(default_factory=dict, max_length=MAX_TOPICS)


def _options(db: Session) -> tuple[list[dict], list[dict]]:
    depts = [{"id": d.id, "name": d.name} for d in db.scalars(
        select(Department).where(Department.is_active.is_(True)).order_by(Department.name))]
    desigs = [{"id": d.id, "name": d.name} for d in db.scalars(
        select(Designation).where(Designation.is_active.is_(True)).order_by(Designation.name))]
    return depts, desigs


def missing(db: Session, user_id: int, permissions) -> list[str]:
    """What the person still has to tell us, in the order the form shows it. Empty for people who manage employees."""
    if EXEMPT_PERMISSION in permissions:
        return []
    from ...models import User
    person = db.get(User, user_id)
    if person is not None and person.status == "candidate":  # external candidates have no employee profile to fill
        return []
    from ...services.scheduler import participants
    if not participants(db, {user_id}):  # runs TALVO and is not assessed: nothing to fill in
        return []
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == user_id))
    out = []
    if not (prof and prof.department_id) and db.scalar(select(Department.id).where(Department.is_active.is_(True)).limit(1)):
        out.append("department")
    if not (prof and prof.designation_id) and db.scalar(select(Designation.id).where(Designation.is_active.is_(True)).limit(1)):
        out.append("designation")
    from ..onboarding.service import approved_skills  # HR already approved skills from the resume: nothing to ask twice
    if not db.scalar(select(UserTopic.id).where(UserTopic.user_id == user_id).limit(1)) and not approved_skills(db, [user_id]):
        out.append("topics")
    return out


def state(db: Session, cu: CurrentUser) -> dict:
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == cu.id))
    need = missing(db, cu.id, cu.permissions)
    depts, desigs = _options(db)
    return {"required": bool(need), "missing": need,
            "department_id": prof.department_id if prof else None, "designation_id": prof.designation_id if prof else None,
            "topics": service.topics_of(db, cu.id)["topics"], "departments": depts, "designations": desigs}


def complete(db: Session, cu: CurrentUser, body: OnboardingIn) -> dict:
    from ..employees.service import set_placement  # local: employees imports this package
    need = missing(db, cu.id, cu.permissions)
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == cu.id))
    dept = prof.department_id if prof and prof.department_id else None
    desig = prof.designation_id if prof and prof.designation_id else None
    if "department" in need:
        if not body.department_id:
            raise HTTPException(422, "Choose your department")
        if not db.scalar(select(Department.id).where(Department.id == body.department_id, Department.is_active.is_(True))):
            raise HTTPException(422, "Unknown department")
        dept = body.department_id
    if "designation" in need:
        if not body.designation_id:
            raise HTTPException(422, "Choose your designation")
        if not db.scalar(select(Designation.id).where(Designation.id == body.designation_id, Designation.is_active.is_(True))):
            raise HTTPException(422, "Unknown designation")
        desig = body.designation_id
    names = [t for t in (service.clean(n) for n in body.topics) if t]
    if "topics" in need and not names:
        raise HTTPException(422, "Add at least one topic you work with")
    if "department" in need or "designation" in need:
        set_placement(db, cu.id, dept, desig, prof.manager_id if prof else None, cu.id, keep_manager=True)
    if names:
        service.set_topics(db, cu, cu.id, names, body.levels, body.details)  # commits
    else:
        db.commit()
    return state(db, cu)

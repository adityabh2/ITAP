"""Permission catalogue, built-in roles, the `require` dependency and data-scope helpers."""
from fastapi import Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..models import Attempt, Department, EmployeeProfile, ReviewQueueItem
from .security import CurrentUser, get_current_user

PERMISSIONS: dict[str, str] = {
    "org.manage": "Manage organization profile",
    "settings.manage": "Manage system settings",
    "departments.manage": "Create and edit departments",
    "designations.manage": "Create and edit designations",
    "employees.view": "View employees in scope",
    "employees.manage": "Create, edit and deactivate employees",
    "employees.delete": "Delete people permanently (their results and history stay, anonymised)",
    "registrations.approve": "Approve self-registrations",
    "onboarding.manage": "Upload employees' resumes, review what was read from them and send people for approval",
    "onboarding.approve": "Approve new employees, which creates their account and sends their sign-in details",
    "roles.manage": "Assign roles and configure permissions",
    "skills.manage": "Manage the skill and competency framework",
    "skills.rate": "Record manager skill ratings for employees in scope",
    "work.manage": "Assign and manage work items",
    "work.verify": "Verify completed work and rate quality",
    "goals.manage": "Assign and verify goals",
    "questions.manage": "Manage the question bank",
    "modules.manage": "Manage and approve work modules and generate questions from them",
    "assessments.manage": "Create, publish and schedule assessments",
    "assessments.results": "View assessment results in scope",
    "exams.review": "Review examinations, flags and adjust scores",
    "evidence.view": "View proctoring evidence",
    "performance.cycles": "Configure monthly review cycles and weights",
    "performance.review": "Conduct manager monthly reviews",
    "performance.approve": "Approve and publish monthly ratings",
    "development.manage": "Manage development plans",
    "reports.view": "View analytics and export reports",
    "email.manage": "Configure SMTP and email templates",
    "audit.view": "View audit history",
    "integrity.view": "View exam integrity: security dashboard, live monitor, incidents and reports (in scope)",
    "integrity.manage": "Resolve and assign integrity incidents, force-submit attempts and edit integrity policies",
    "recruitment.manage": "Manage job openings, candidates and the recruitment pipeline",
    "recruitment.review": "View candidates and record review comments and recommendations",
}

# Built-in roles: code -> (display name, permissions). Codes are stable identifiers used in code and data; only the
# display names follow the product spec (Super Administrator, Administrator, Department Head, Manager, Reviewer / Proctor,
# Employee). Examination Administrator, HR Administrator and Performance Reviewer are additional built-in roles.
ROLE_DEFS: dict[str, tuple[str, list[str]]] = {
    "super_admin": ("Super Administrator", list(PERMISSIONS)),
    "org_admin": ("Administrator", [
        "org.manage", "settings.manage", "departments.manage", "designations.manage", "employees.view",
        "employees.manage", "employees.delete", "registrations.approve", "onboarding.manage", "onboarding.approve", "roles.manage", "skills.manage",
        "reports.view", "email.manage", "audit.view", "performance.cycles", "assessments.results", "integrity.view",
        "integrity.manage", "recruitment.manage", "recruitment.review",
    ]),
    "hr_manager": ("HR Administrator", [
        "employees.view", "employees.manage", "registrations.approve", "onboarding.manage", "onboarding.approve", "reports.view",
    ]),
    # Recruitment only: no access to the employee directory, performance reviews or skill ratings.
    "recruiter": ("Recruiter", ["recruitment.manage", "recruitment.review"]),
    "hiring_manager": ("Hiring Manager", ["recruitment.review"]),
    # Everything about examinations, live monitoring and incidents included; no people administration, roles or settings.
    "assessment_manager": ("Examination Administrator", [
        "questions.manage", "modules.manage", "assessments.manage", "assessments.results", "employees.view",
        "reports.view", "integrity.view", "integrity.manage", "exams.review", "evidence.view",
    ]),
    "department_head": ("Department Head", [
        "employees.view", "skills.rate", "work.manage", "work.verify", "goals.manage", "assessments.results",
        "performance.review", "performance.approve", "development.manage", "reports.view",
        "registrations.approve", "modules.manage", "integrity.view",
    ]),
    "team_lead": ("Manager", [
        "employees.view", "work.manage", "work.verify", "goals.manage", "assessments.results",
        "skills.rate", "development.manage", "modules.manage", "integrity.view",
    ]),
    "performance_reviewer": ("Performance Reviewer", [
        "employees.view", "skills.rate", "performance.review", "assessments.results", "development.manage",
    ]),
    # Assignment-scoped: a reviewer sees only the cases (review-queue items) assigned to them; no directory access.
    "exam_reviewer": ("Reviewer / Proctor", [
        "assessments.results", "exams.review", "evidence.view", "integrity.view",
    ]),
    "employee": ("Employee", []),
    # An external applicant sitting a recruitment assessment. No permissions: the account reaches only its own
    # examination (see core.security.CANDIDATE_PATHS) and is never an employee.
    "candidate": ("External Candidate", []),
}

# One-line explanation of each built-in role (shown when assigning roles). What a role can access is never listed
# here: clients derive it from the role's current permissions (GET /roles), so it cannot drift from the data.
ROLE_SUMMARIES: dict[str, str] = {
    "super_admin": "Full control of TALVO, including granting Super Administrator. Keep to one or two people.",
    "org_admin": "Runs the organisation: profile, departments, designations, people, roles, skills and settings.",
    "hr_manager": "Brings people in: resumes, skill review, approvals, accounts and invitations, and the employee directory.",
    "assessment_manager": "Runs examinations from start to finish: question bank, schedules and automation, live monitoring, "
                          "incidents and results. No people administration, roles or settings.",
    "department_head": "Leads a department: sees its people, assigns and verifies work, reviews and approves "
                       "monthly ratings.",
    "team_lead": "Manages direct and indirect reports: work, goals, skill ratings and development plans.",
    "performance_reviewer": "Conducts monthly performance reviews and rates skills across the organisation.",
    "exam_reviewer": "Reviews only the examination cases assigned to them; no access to the employee directory.",
    "employee": "Self-service: own assessments, results, skills, work, goals and development plan.",
    "recruiter": "Recruitment only: job openings, candidates, invitations and the hiring pipeline. No employee data.",
    "hiring_manager": "Sees candidates and records review comments and hiring recommendations. No employee data.",
    "candidate": "External applicant: their own recruitment assessment only. Given automatically; do not assign by hand.",
}

# Roles whose data scope is the whole organization. Others are limited to their departments/reports.
ORG_WIDE_ROLES = {"super_admin", "org_admin", "hr_manager", "assessment_manager", "performance_reviewer"}
# Roles whose data scope is the set of review cases assigned to the user (not departments or reports).
ASSIGNMENT_SCOPED_ROLES = {"exam_reviewer"}


def require(*perms: str):
    """Dependency: current user must hold at least one of `perms`."""
    def dep(cu: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not any(cu.has(p) for p in perms):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission for this action")
        return cu
    dep.perms, dep.mode = perms, "any"  # read by tests/test_role_matrix.py to check every role against every route
    return dep


def assigned_case_user_ids(db: Session, cu: CurrentUser) -> set[int]:
    """Employees whose attempts have a review-queue item assigned to the caller (a reviewer's whole data scope)."""
    return set(db.scalars(select(Attempt.user_id).join(ReviewQueueItem, ReviewQueueItem.attempt_id == Attempt.id)
                          .where(ReviewQueueItem.assigned_to == cu.id).distinct()))


def assigned_attempt_ids(db: Session, cu: CurrentUser) -> set[int]:
    return set(db.scalars(select(ReviewQueueItem.attempt_id).where(ReviewQueueItem.assigned_to == cu.id,
                                                                   ReviewQueueItem.attempt_id.isnot(None)).distinct()))


def manager_scope_applies(cu: CurrentUser, perm: str | None) -> bool:
    """Whether a department/reports scope contributes for `perm`: some non-reviewer role grants it (or no role
    grants it at all, the historical behaviour where callers check `has` separately)."""
    if perm is None:
        return True
    granting = [r for r in cu.roles if perm in cu.role_perms.get(r, set())]
    return not granting or any(r not in ASSIGNMENT_SCOPED_ROLES for r in granting)


def scoped_user_ids(db: Session, cu: CurrentUser, perm: str | None = None) -> set[int] | None:
    """User ids the caller may act on for `perm`. None means organization-wide.

    Scope is the union over the caller's roles that grant `perm`: organization-wide roles give everything; an
    assignment-scoped role (Assessment Reviewer) gives only the employees of the cases assigned to the caller; any
    other role gives the caller's departments and (indirect) reports. A permission that is org-wide through one
    role never widens a different permission granted by another role (see CurrentUser.org_wide_for)."""
    if cu.org_wide_for(perm):
        return None
    ids: set[int] = set()
    if perm is not None and any(r in ASSIGNMENT_SCOPED_ROLES and perm in cu.role_perms.get(r, set()) for r in cu.roles):
        ids |= assigned_case_user_ids(db, cu)
    if not manager_scope_applies(cu, perm):
        ids.discard(cu.id)
        return ids
    dept_ids = set(db.scalars(select(Department.id).where(
        or_(Department.head_user_id == cu.id, Department.manager_user_id == cu.id))))
    if dept_ids:
        ids |= set(db.scalars(select(EmployeeProfile.user_id).where(EmployeeProfile.department_id.in_(dept_ids))))
    # Direct and indirect reports (bounded depth).
    frontier = {cu.id}
    for _ in range(5):
        nxt = set(db.scalars(select(EmployeeProfile.user_id).where(EmployeeProfile.manager_id.in_(frontier)))) - ids
        if not nxt:
            break
        ids |= nxt
        frontier = nxt
    ids.discard(cu.id)  # managers never review themselves
    return ids


def can_manage_user(db: Session, cu: CurrentUser, user_id: int, perm: str | None = None) -> bool:
    scope = scoped_user_ids(db, cu, perm)
    return scope is None or user_id in scope


def ensure_can_view_user(db: Session, cu: CurrentUser, user_id: int, perm: str = "employees.view") -> None:
    """Self always allowed; otherwise need `perm` and the user in scope."""
    if user_id == cu.id:
        return
    if not cu.has(perm) or not can_manage_user(db, cu, user_id, perm):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot access this employee's records")


def ensure_can_manage_user(db: Session, cu: CurrentUser, user_id: int, perm: str) -> None:
    if not cu.has(perm) or not can_manage_user(db, cu, user_id, perm):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This employee is outside your authorised scope")

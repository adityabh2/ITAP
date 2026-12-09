"""Data scope of the integrity APIs.

* organization-wide for a permission granted by an org-wide role (super_admin, admin);
* department heads / managers: their departments' people and (indirect) reports;
* Assessment Reviewers: only attempts assigned to them (a review-queue case or an incident assigned to them).

Anything outside the scope answers 404 (never revealing that it exists) and records an `unauthorized_access` event.
"""
from fastapi import HTTPException
from sqlalchemy import false, or_, select
from sqlalchemy.orm import Session

from ...core.permissions import ASSIGNMENT_SCOPED_ROLES, assigned_attempt_ids
from ...core.security import CurrentUser
from ...models import Attempt, Department, EmployeeProfile, ProctoringEvent
from .events import record_unauthorized


class Scope:
    def __init__(self, everything: bool, user_ids: set[int] | None = None, attempt_ids: set[int] | None = None,
                 assignee_id: int | None = None):
        self.all = everything
        self.user_ids = user_ids or set()
        self.attempt_ids = attempt_ids or set()
        self.assignee_id = assignee_id

    # -- predicates
    def attempt_ok(self, att: Attempt) -> bool:
        return self.all or att.user_id in self.user_ids or att.id in self.attempt_ids

    def event_ok(self, ev: ProctoringEvent, att: Attempt | None) -> bool:
        if self.all:
            return True
        if self.assignee_id is not None and ev.assigned_to == self.assignee_id:
            return True
        if att is not None:
            return self.attempt_ok(att)
        return ev.user_id in self.user_ids

    # -- SQL
    def attempt_clause(self):
        if self.all:
            return None
        conds = []
        if self.user_ids:
            conds.append(Attempt.user_id.in_(self.user_ids))
        if self.attempt_ids:
            conds.append(Attempt.id.in_(self.attempt_ids))
        return or_(*conds) if conds else false()

    def user_clause(self, col):
        """For queries keyed by a user id column (e.g. the effective user of an event)."""
        if self.all:
            return None
        return col.in_(self.user_ids) if self.user_ids else false()

    def event_clause(self):
        """WHERE for ProctoringEvent (attempt-less events are scoped by their user)."""
        if self.all:
            return None
        conds = []
        if self.user_ids:
            conds.append(ProctoringEvent.attempt_id.in_(select(Attempt.id).where(Attempt.user_id.in_(self.user_ids))))
            conds.append((ProctoringEvent.attempt_id.is_(None)) & ProctoringEvent.user_id.in_(self.user_ids))
        if self.attempt_ids:
            conds.append(ProctoringEvent.attempt_id.in_(self.attempt_ids))
        if self.assignee_id is not None:
            conds.append(ProctoringEvent.assigned_to == self.assignee_id)
        return or_(*conds) if conds else false()


def managed_user_ids(db: Session, cu: CurrentUser) -> set[int]:
    """People in the departments the caller heads/manages and their (indirect) reports; never the caller."""
    ids: set[int] = set()
    dept_ids = set(db.scalars(select(Department.id).where(
        or_(Department.head_user_id == cu.id, Department.manager_user_id == cu.id))))
    if dept_ids:
        ids |= set(db.scalars(select(EmployeeProfile.user_id).where(EmployeeProfile.department_id.in_(dept_ids))))
    frontier = {cu.id}
    for _ in range(5):
        nxt = set(db.scalars(select(EmployeeProfile.user_id).where(EmployeeProfile.manager_id.in_(frontier)))) - ids
        if not nxt:
            break
        ids |= nxt
        frontier = nxt
    ids.discard(cu.id)
    return ids


def reviewer_attempt_ids(db: Session, cu: CurrentUser) -> set[int]:
    ids = assigned_attempt_ids(db, cu)
    ids |= set(db.scalars(select(ProctoringEvent.attempt_id).where(ProctoringEvent.assigned_to == cu.id,
                                                                   ProctoringEvent.attempt_id.isnot(None)).distinct()))
    return ids


def build(db: Session, cu: CurrentUser, perm: str = "integrity.view") -> Scope:
    if cu.org_wide_for(perm):
        return Scope(True)
    granting = [r for r in cu.roles if perm in cu.role_perms.get(r, set())]
    users: set[int] = set()
    attempts: set[int] = set()
    assignee = None
    if any(r not in ASSIGNMENT_SCOPED_ROLES for r in granting):
        users = managed_user_ids(db, cu)
    if any(r in ASSIGNMENT_SCOPED_ROLES for r in granting):
        attempts = reviewer_attempt_ids(db, cu)
        assignee = cu.id
    return Scope(False, users, attempts, assignee)


def deny(db: Session, cu: CurrentUser, target: str, target_id) -> None:
    """Outside the caller's scope: record it and answer as if it did not exist."""
    record_unauthorized(db, cu.id, target, target_id)
    raise HTTPException(404, f"{target.replace('_', ' ').capitalize()} not found")


def attempt_in_scope(db: Session, cu: CurrentUser, attempt_id: int, perm: str = "integrity.view") -> tuple[Attempt, Scope]:
    sc = build(db, cu, perm)
    att = db.get(Attempt, attempt_id)
    if att is None:
        raise HTTPException(404, "Attempt not found")
    if not sc.attempt_ok(att):
        deny(db, cu, "attempt", attempt_id)
    return att, sc

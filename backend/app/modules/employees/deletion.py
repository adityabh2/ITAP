"""Deleting a person (records kept): the account can never sign in again and personal data is wiped, but attempts,
answers, results, skill history and the audit trail stay, shown as "Deleted user #<id>"."""
import hashlib
from contextlib import contextmanager

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...models import (Assessment, AssessmentInstance, AuditLog, EmailNotificationJob, EmployeeInvitation,
                       EmployeeProfile, ModuleAssignment, Role, User, UserRole, UserTopic)
from ...services.audit import audit
from ...utils import get_or_404


def placeholder(user_id: int) -> str:
    return f"Deleted user #{user_id}"


def _drop_from_targets(targets: dict | None, user_id: int) -> dict | None:
    if not targets or user_id not in (targets.get("user_ids") or []):
        return None
    return {**targets, "user_ids": [u for u in targets["user_ids"] if u != user_id]}


PERSONAL_KEYS = {"full_name", "email", "phone", "employee_code", "name", "first_name", "last_name"}


def _scrub(values: dict | None) -> dict | None:
    if not isinstance(values, dict):
        return values
    return {k: ("[removed]" if k in PERSONAL_KEYS and v else v) for k, v in values.items()}


@contextmanager
def audit_scrub(db: Session):
    """Inside this block, UPDATEs that change only old_values / new_values of audit rows are allowed (migration
    0019). The changes are sent to the database before the block ends and the rule is back in force afterwards,
    within the same transaction. Other databases have no such trigger, so nothing needs switching there."""
    pg = db.get_bind().dialect.name == "postgresql"
    if pg:
        db.flush()
        db.execute(text("SET LOCAL itap.audit_scrub = 'on'"))
    yield
    db.flush()
    if pg:  # after an error the transaction is rolled back, which also clears the setting
        db.execute(text("SET LOCAL itap.audit_scrub = 'off'"))


def delete_employee(db: Session, cu: CurrentUser, user_id: int, confirm_name: str, ip: str | None) -> dict:
    u = get_or_404(db, User, user_id, "Employee")
    if u.id == cu.id:
        raise HTTPException(400, "You cannot delete your own account")
    if u.status == "deleted":
        raise HTTPException(409, "This person has already been deleted")
    if (confirm_name or "").strip().casefold() != u.full_name.strip().casefold():
        raise HTTPException(422, "Type the person's full name exactly to confirm")
    super_id = db.scalar(select(Role.id).where(Role.code == "super_admin"))
    if db.scalar(select(UserRole.id).where(UserRole.user_id == u.id, UserRole.role_id == super_id)):
        others = db.scalar(select(User.id).join(UserRole, UserRole.user_id == User.id)
                           .where(UserRole.role_id == super_id, User.id != u.id, User.status == "active").limit(1))
        if not others:
            raise HTTPException(400, "This is the only Super Administrator. Give someone else that role first")

    from ..onboarding.service import forget_person
    forget_person(db, u.id)
    now = clock.now()
    old_email_hash = hashlib.sha256(u.email.lower().encode()).hexdigest()
    u.status = "deleted"
    u.token_version += 1  # every issued token stops working
    u.password_hash = None
    u.temp_password_encrypted = None
    u.full_name = placeholder(u.id)
    u.email = f"deleted-{u.id}@deleted.invalid"
    u.email_verified = False
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == u.id))
    if prof is not None:  # department / designation stay for historical reports
        prof.phone = None
        prof.employee_code = None
        prof.manager_id = None
    for job in db.scalars(select(EmailNotificationJob).where(EmailNotificationJob.user_id == u.id)):
        if job.status == "queued":
            job.status = "cancelled"
        job.to_email, job.context = u.email, {}
    with audit_scrub(db):
        for row in db.scalars(select(AuditLog).where(AuditLog.entity_type == "user", AuditLog.entity_id == str(u.id))):
            row.old_values, row.new_values = _scrub(row.old_values), _scrub(row.new_values)
    for rep in db.scalars(select(EmployeeProfile).where(EmployeeProfile.manager_id == u.id)):
        rep.manager_id = None  # their reports no longer point at a placeholder
    for ut in db.scalars(select(UserTopic).where(UserTopic.user_id == u.id)):
        db.delete(ut)  # their My Expertise list is personal
    for ur in db.scalars(select(UserRole).where(UserRole.user_id == u.id)):
        db.delete(ur)
    for inv in db.scalars(select(EmployeeInvitation).where(EmployeeInvitation.user_id == u.id,
                                                           EmployeeInvitation.used_at.is_(None))):
        inv.used_at = now
    for a in db.scalars(select(ModuleAssignment).where(ModuleAssignment.target_type == "user",
                                                       ModuleAssignment.target_id == u.id,
                                                       ModuleAssignment.removed_at.is_(None))):
        a.removed_at, a.removed_by = now, cu.id
    for a in db.scalars(select(Assessment)):  # exams that have not opened for anyone yet
        if (t := _drop_from_targets(a.targets, u.id)) is not None and not db.scalar(
                select(AssessmentInstance.id).where(AssessmentInstance.assessment_id == a.id,
                                                    AssessmentInstance.opens_at <= now).limit(1)):
            a.targets = t
    audit(db, cu.id, "employee.delete", "user", u.id, {"email_sha256": old_email_hash},
          {"status": "deleted"}, ip=ip)
    db.commit()
    return {"id": u.id, "status": "deleted", "name": u.full_name}

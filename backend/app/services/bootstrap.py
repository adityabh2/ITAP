"""Idempotent reference data: roles, permissions, organization, proficiency framework,
rating criteria, default weights, e-mail templates and the first Super Admin."""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import clock
from ..core.config import settings
from ..models import (EmployeeProfile, Organization, OrganizationSettings, PerformanceRatingWeights, Permission,
                      ProficiencyLevel, ReviewCriteria, Role, RolePermission, User, UserRole)
from ..core.permissions import PERMISSIONS, ROLE_DEFS
from ..core.security import hash_password, verify_password
from ..modules.notifications.service import ensure_templates
from ..modules.performance.service import DEFAULT_WEIGHTS

PROFICIENCY = [
    (1, "Beginner", "Aware of the concept; needs step-by-step guidance and close supervision to perform basic tasks."),
    (2, "Basic", "Performs routine, well-defined tasks with occasional guidance; understands common terminology."),
    (3, "Intermediate", "Works independently on standard tasks, troubleshoots common problems and explains the reasoning."),
    (4, "Advanced", "Handles complex and unusual situations, improves practices and guides others."),
    (5, "Expert", "Recognised authority; designs solutions, sets standards and mentors across teams."),
]

CRITERIA = [
    (1, "Needs Significant Improvement", "Consistently misses expectations for skills, work quality or targets; requires an improvement plan."),
    (2, "Below Expectations", "Meets some expectations but with notable gaps in quality, delivery or required skills."),
    (3, "Meets Expectations", "Reliably delivers assigned work at the expected quality and holds required skill levels."),
    (4, "Exceeds Expectations", "Frequently exceeds targets and quality standards; demonstrates growth beyond the role."),
    (5, "Outstanding", "Exceptional results across skills, work and goals; a role model for others."),
]


def bootstrap(db: Session) -> None:
    org = db.scalar(select(Organization))
    if not org:
        org = Organization(name="My Organization", timezone=settings.default_timezone)
        db.add(org)
        db.flush()
    if not db.scalar(select(OrganizationSettings)):
        db.add(OrganizationSettings(organization_id=org.id))

    perms = {p.code: p for p in db.scalars(select(Permission))}
    added: set[str] = set()
    for code, desc in PERMISSIONS.items():
        if code not in perms:
            perms[code] = Permission(code=code, description=desc)
            db.add(perms[code])
            added.add(code)
    db.flush()
    for code, (name, plist) in ROLE_DEFS.items():
        role = db.scalar(select(Role).where(Role.code == code))
        if not role:
            role = Role(code=code, name=name, is_system=True)
            db.add(role)
            db.flush()
            for p in plist:
                db.add(RolePermission(role_id=role.id, permission_id=perms[p].id))
        else:
            # A permission introduced by an upgrade (e.g. integrity.view / integrity.manage) is granted once, when it
            # is first created, to the existing built-in roles that define it. Later edits to roles are respected.
            for p in plist:
                if p in added:
                    db.add(RolePermission(role_id=role.id, permission_id=perms[p].id))

    if not db.scalar(select(ProficiencyLevel)):
        for lvl, name, desc in PROFICIENCY:
            db.add(ProficiencyLevel(level=lvl, name=name, description=desc))
    if not db.scalar(select(ReviewCriteria)):
        for lvl, label, desc in CRITERIA:
            db.add(ReviewCriteria(level=lvl, label=label, description=desc))
    if not db.scalar(select(PerformanceRatingWeights).where(PerformanceRatingWeights.department_id.is_(None),
                                                            PerformanceRatingWeights.designation_id.is_(None))):
        db.add(PerformanceRatingWeights(weights=DEFAULT_WEIGHTS))
    ensure_templates(db)

    from ..core.crypto import encrypt_str
    from ..models import EmailProviderSettings
    if settings.smtp_host and settings.smtp_sender_email and not db.scalar(select(EmailProviderSettings)):
        db.add(EmailProviderSettings(
            host=settings.smtp_host, port=settings.smtp_port, username=settings.smtp_username or None,
            password_encrypted=encrypt_str(settings.smtp_password) if settings.smtp_password else None,
            sender_email=settings.smtp_sender_email, sender_name=settings.smtp_sender_name,
            encryption=settings.smtp_encryption))

    seeded = db.scalar(select(User).where(User.email == settings.seed_admin_email)) if settings.seed_admin_password else None
    if seeded and not seeded.must_change_password and verify_password(settings.seed_admin_password, seeded.password_hash):
        # Created before migration 0018 and still on the configured password: ask for a new one at next sign-in.
        seeded.must_change_password = True
    if settings.seed_admin_password and not seeded:
        admin = User(organization_id=org.id, email=settings.seed_admin_email, full_name="System Administrator",
                     password_hash=hash_password(settings.seed_admin_password), status="active", email_verified=True,
                     must_change_password=True)  # the password comes from configuration: the administrator picks their own
        db.add(admin)
        db.flush()
        # ADMIN-001 is taken when SEED_ADMIN_EMAIL was changed after an earlier start: use the next free code.
        taken = set(db.scalars(select(EmployeeProfile.employee_code).where(EmployeeProfile.employee_code.like("ADMIN-%"))))
        emp_code = next(c for c in (f"ADMIN-{n:03d}" for n in range(1, len(taken) + 2)) if c not in taken)
        db.add(EmployeeProfile(user_id=admin.id, employee_code=emp_code, joining_date=(clock.now() - timedelta(days=1)).date()))
        for code in ("super_admin", "employee"):
            role = db.scalar(select(Role).where(Role.code == code))
            db.add(UserRole(user_id=admin.id, role_id=role.id))
    db.commit()

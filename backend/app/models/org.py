from sqlalchemy import UniqueConstraint

from .base import *  # noqa: F401,F403


class Organization(IdMixin, TimestampMixin, Base):
    __tablename__ = "organizations"
    name: Mapped[str] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    # Organisation profile (migration 0010). All optional; the quick setup page (/admin/setup) fills them in.
    date_format: Mapped[str | None] = mapped_column(String(32))  # e.g. DD/MM/YYYY
    time_format: Mapped[str | None] = mapped_column(String(8))  # 12h | 24h
    working_days: Mapped[list | None] = mapped_column(JSON)  # ISO weekday numbers, 1 = Monday
    contact_email: Mapped[str | None] = mapped_column(String(255))
    contact_phone: Mapped[str | None] = mapped_column(String(32))
    website: Mapped[str | None] = mapped_column(String(255))
    address: Mapped[str | None] = mapped_column(Text)
    setup_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OrganizationSettings(IdMixin, TimestampMixin, Base):
    __tablename__ = "organization_settings"
    organization_id: Mapped[int] = fk("organizations.id", nullable=False)
    allow_self_registration: Mapped[bool] = mapped_column(Boolean, default=True)
    registration_code: Mapped[str | None] = mapped_column(String(64))
    require_registration_code: Mapped[bool] = mapped_column(Boolean, default=False)
    require_employee_id: Mapped[bool] = mapped_column(Boolean, default=False)
    require_email_verification: Mapped[bool] = mapped_column(Boolean, default=True)
    auto_approve_registrations: Mapped[bool] = mapped_column(Boolean, default=True)  # once the e-mail is verified
    # New examinations give no question to two people unless this is switched off (migration 0028).
    unique_papers_default: Mapped[bool] = mapped_column(Boolean, default=True)
    evidence_retention_days: Mapped[int] = mapped_column(Integer, default=90)
    exam_reminder_minutes: Mapped[list] = mapped_column(JSON, default=lambda: [1440, 60, 15])
    # Monthly rating thresholds (score >= threshold -> rating level). Index 0 is level 2.
    rating_thresholds: Mapped[list] = mapped_column(JSON, default=lambda: [40, 55, 70, 85])


class Department(IdMixin, TimestampMixin, Base):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("organization_id", "name"), UniqueConstraint("organization_id", "code"))
    organization_id: Mapped[int] = fk("organizations.id", nullable=False)
    name: Mapped[str] = mapped_column(String(150))
    code: Mapped[str | None] = mapped_column(String(32))  # migration 0010
    parent_id: Mapped[int | None] = fk("departments.id")  # migration 0010; no cycles (departments.service)
    description: Mapped[str | None] = mapped_column(Text)
    head_user_id: Mapped[int | None] = fk("users.id")
    manager_user_id: Mapped[int | None] = fk("users.id")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    work_categories: Mapped[list] = mapped_column(JSON, default=list)
    assessment_categories: Mapped[list] = mapped_column(JSON, default=list)
    targets: Mapped[str | None] = mapped_column(Text)


class Designation(IdMixin, TimestampMixin, Base):
    __tablename__ = "designations"
    __table_args__ = (UniqueConstraint("organization_id", "name"), UniqueConstraint("organization_id", "code"))
    organization_id: Mapped[int] = fk("organizations.id", nullable=False)
    name: Mapped[str] = mapped_column(String(150))
    code: Mapped[str | None] = mapped_column(String(32))  # migration 0010
    description: Mapped[str | None] = mapped_column(Text)
    responsibilities: Mapped[list] = mapped_column(JSON, default=list)
    assessment_categories: Mapped[list] = mapped_column(JSON, default=list)
    evaluation_criteria: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DesignationDepartment(IdMixin, Base):
    __tablename__ = "designation_departments"
    __table_args__ = (UniqueConstraint("designation_id", "department_id"),)
    designation_id: Mapped[int] = fk("designations.id", ondelete="CASCADE", nullable=False)
    department_id: Mapped[int] = fk("departments.id", ondelete="CASCADE", nullable=False)


class DepartmentMembership(IdMixin, TimestampMixin, Base):
    """Current and historical membership. Exactly one open (ended_at NULL) row per user."""
    __tablename__ = "department_memberships"
    user_id: Mapped[int] = fk("users.id", nullable=False)
    department_id: Mapped[int] = fk("departments.id", nullable=False)
    designation_id: Mapped[int | None] = fk("designations.id")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DepartmentHistory(IdMixin, Base):
    __tablename__ = "department_history"
    department_id: Mapped[int] = fk("departments.id", nullable=False)
    actor_id: Mapped[int | None] = fk("users.id")
    action: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SystemSetting(IdMixin, TimestampMixin, Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(100), unique=True)
    value: Mapped[Any] = mapped_column(JSON)

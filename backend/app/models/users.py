from sqlalchemy import Text, Index, UniqueConstraint, false

from .base import *  # noqa: F401,F403


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"
    organization_id: Mapped[int] = fk("organizations.id", nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    # invited | pending_verification | pending_approval | active | inactive | rejected
    status: Mapped[str] = mapped_column(String(32), default="invited", index=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Migration 0012: server-side idle timeout (last authenticated request, written at most once a minute).
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Migration 0018: the account still has the password it was created with (the seeded administrator); the
    # application asks for a new one after sign-in. Cleared whenever the person sets a password themselves.
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    # Set by an administrator (encrypted); cleared when the person chooses their own password. Migration 0020.
    temp_password_encrypted: Mapped[str | None] = mapped_column(Text)


class EmployeeProfile(IdMixin, TimestampMixin, Base):
    __tablename__ = "employee_profiles"
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE", nullable=False)
    employee_code: Mapped[str | None] = mapped_column(String(64), unique=True)
    department_id: Mapped[int | None] = fk("departments.id")
    designation_id: Mapped[int | None] = fk("designations.id")
    manager_id: Mapped[int | None] = fk("users.id")
    joining_date: Mapped[date | None] = mapped_column(Date, index=True)
    phone: Mapped[str | None] = mapped_column(String(32))
    participates: Mapped[bool | None] = mapped_column(Boolean)  # sits examinations; None: decided by the roles (migration 0032)


class EmployeeInvitation(IdMixin, TimestampMixin, Base):
    """Single-use activation / password-reset links. Only the token hash is stored."""
    __tablename__ = "employee_invitations"
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE", nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True)
    purpose: Mapped[str] = mapped_column(String(32), default="activation")  # activation|reset|verify_email
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int | None] = fk("users.id")


class RegistrationRequest(IdMixin, TimestampMixin, Base):
    """An employee asking for access. `OPEN`: still needs somebody (waiting, being looked at, or waiting for an answer)."""
    OPEN = ("pending", "under_review", "more_info")
    __tablename__ = "registration_requests"
    __table_args__ = (Index("ix_registration_requests_created_at", "created_at"),)  # paged, newest first
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE", nullable=False)
    requested_department_id: Mapped[int | None] = fk("departments.id")
    requested_department_name: Mapped[str | None] = mapped_column(String(150))
    employee_code: Mapped[str | None] = mapped_column(String(64))
    requested_designation_id: Mapped[int | None] = mapped_column(Integer)  # migration 0032
    requested_designation_name: Mapped[str | None] = mapped_column(String(150))  # a title that is not in the list yet
    on_roster: Mapped[bool | None] = mapped_column(Boolean)  # the employee code was on HR's records; None: asked before 0032
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)  # OPEN | approved | rejected
    decided_by: Mapped[int | None] = fk("users.id")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)


class Role(IdMixin, TimestampMixin, Base):
    __tablename__ = "roles"
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    is_system: Mapped[bool] = mapped_column(Boolean, default=True)


class Permission(IdMixin, Base):
    __tablename__ = "permissions"
    code: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str] = mapped_column(String(255))


class RolePermission(IdMixin, Base):
    __tablename__ = "role_permissions"
    __table_args__ = (UniqueConstraint("role_id", "permission_id"),)
    role_id: Mapped[int] = fk("roles.id", ondelete="CASCADE", nullable=False)
    permission_id: Mapped[int] = fk("permissions.id", ondelete="CASCADE", nullable=False)


class UserRole(IdMixin, Base):
    __tablename__ = "user_roles"
    __table_args__ = (UniqueConstraint("user_id", "role_id"),)
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE", nullable=False)
    role_id: Mapped[int] = fk("roles.id", ondelete="CASCADE", nullable=False)


class AuthThrottle(Base):
    """Shared (multi-process) counters for the unauthenticated auth endpoints (core.rate_limit, migration 0008a).
    One fixed-window counter per key; `locked_until` holds an account's temporary cool-down after repeated failures."""
    __tablename__ = "auth_throttle"
    key: Mapped[str] = mapped_column(String(300), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


from sqlalchemy import Index

from .base import *  # noqa: F401,F403


class EmailProviderSettings(IdMixin, TimestampMixin, Base):
    __tablename__ = "email_provider_settings"
    host: Mapped[str] = mapped_column(String(255))
    port: Mapped[int] = mapped_column(Integer, default=587)
    username: Mapped[str | None] = mapped_column(String(255))
    password_encrypted: Mapped[str | None] = mapped_column(Text)
    sender_email: Mapped[str] = mapped_column(String(255))
    sender_name: Mapped[str] = mapped_column(String(150), default="TALVO")
    encryption: Mapped[str] = mapped_column(String(16), default="starttls")  # none|starttls|ssl
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class EmailTemplate(IdMixin, TimestampMixin, Base):
    __tablename__ = "email_templates"
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    variables: Mapped[list] = mapped_column(JSON, default=list)


class EmailNotificationJob(IdMixin, TimestampMixin, Base):
    __tablename__ = "email_notification_jobs"
    # Paginated e-mail queue: filter by template, newest first (migration 0008a).
    __table_args__ = (Index("ix_email_notification_jobs_template_code", "template_code"),
                      Index("ix_email_notification_jobs_created_at", "created_at"))
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True)
    template_code: Mapped[str] = mapped_column(String(64))
    to_email: Mapped[str] = mapped_column(String(255))
    user_id: Mapped[int | None] = fk("users.id")
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    send_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)  # queued|sent|failed|cancelled
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5)
    last_error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmailDeliveryLog(IdMixin, Base):
    __tablename__ = "email_delivery_logs"
    job_id: Mapped[int] = fk("email_notification_jobs.id", ondelete="CASCADE", nullable=False)
    attempt_no: Mapped[int] = mapped_column(Integer)
    success: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Notification(IdMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_id_at", "user_id", "at"),)  # a user's notifications, paged by time
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE", nullable=False)
    dedupe_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    category: Mapped[str] = mapped_column(String(32))  # assessment|task|review|account|development|system
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(300))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class AuditLog(IdMixin, Base):
    """Append-only. A Postgres trigger (see migration) rejects UPDATE/DELETE."""
    __tablename__ = "audit_logs"
    actor_id: Mapped[int | None] = fk("users.id")
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str] = mapped_column(String(64), index=True)
    entity_id: Mapped[str | None] = mapped_column(String(64))
    old_values: Mapped[dict | None] = mapped_column(JSON)
    new_values: Mapped[dict | None] = mapped_column(JSON)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))  # migration 0011
    request_id: Mapped[str | None] = mapped_column(String(64))  # migration 0011
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

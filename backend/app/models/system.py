from .base import *  # noqa: F401,F403


class JobRun(IdMixin, Base):
    """Persistent worker job log. One row per job per tick when the job did something or failed."""
    __tablename__ = "job_runs"
    job: Mapped[str] = mapped_column(String(64), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), index=True)  # ok | failed
    processed: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    trigger: Mapped[str | None] = mapped_column(String(16))  # schedule (NULL on old rows) | manual
    requested_by: Mapped[int | None] = mapped_column(Integer)  # user who asked for a manual run


class SystemState(Base):
    """Small key/value store for runtime state (e.g. the worker heartbeat) that the API can read."""
    __tablename__ = "system_state"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class IdempotencyKey(IdMixin, Base):
    """A create request that must happen once (services/idempotency.py). `response` is empty while it runs."""
    __tablename__ = "idempotency_keys"
    key: Mapped[str] = mapped_column(String(200), unique=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    response: Mapped[dict | None] = mapped_column(JSON)

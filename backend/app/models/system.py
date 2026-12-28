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


class AiCall(IdMixin, Base):
    """One request to the AI provider: what for, how long, whether it worked. Never the text (integrations/ai/usage.py)."""
    __tablename__ = "ai_calls"
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    purpose: Mapped[str] = mapped_column(String(40))
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(80))
    ok: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(String(60))
    duration_ms: Mapped[int] = mapped_column(Integer)
    tries: Mapped[int] = mapped_column(Integer, default=1)
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)


class Campaign(IdMixin, TimestampMixin, Base):
    """An examination being made for many people. The counts say what really exists so far; a campaign left unfinished
    by a restart is carried on by the worker (modules/campaigns)."""
    __tablename__ = "campaigns"
    kind: Mapped[str] = mapped_column(String(16))  # recruitment | internal
    name: Mapped[str] = mapped_column(String(200))
    params: Mapped[dict] = mapped_column(JSON)  # what was asked for, so the work can start again from here
    status: Mapped[str] = mapped_column(String(16), index=True)  # queued | running | done | failed
    total: Mapped[int] = mapped_column(Integer, default=0)
    accounts: Mapped[int] = mapped_column(Integer, default=0)
    assignments: Mapped[int] = mapped_column(Integer, default=0)
    papers: Mapped[int] = mapped_column(Integer, default=0)
    credentials: Mapped[int] = mapped_column(Integer, default=0)
    job_id: Mapped[int | None] = fk("job_openings.id", ondelete="CASCADE")
    assessment_id: Mapped[int | None] = mapped_column(Integer)
    instance_id: Mapped[int | None] = mapped_column(Integer)
    tries: Mapped[int] = mapped_column(Integer, default=0)
    next_try_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    # Sign-in details nobody could be e-mailed, encrypted, until they are collected once or a day has passed.
    secrets_enc: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")

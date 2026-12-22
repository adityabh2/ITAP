from pydantic import BaseModel, Field

from ...schemas.common import ApiModel, Email


class SmtpIn(BaseModel):
    host: str = Field(min_length=1)
    port: int = Field(587, ge=1, le=65535)
    username: str | None = None
    password: str | None = None  # write-only; omitted keeps the stored one
    sender_email: Email
    sender_name: str = "TALVO"
    encryption: str = "starttls"
    is_enabled: bool = True


class TestSendIn(BaseModel):
    to: Email


class TemplateIn(BaseModel):
    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)


class WorkerStatus(ApiModel):
    last_seen: str | None
    healthy: bool


class EmailHealth(ApiModel):
    failed: int
    queued_over_15min: int


class AttentionOut(ApiModel):
    worker: WorkerStatus
    failed_jobs: list[dict]
    email: EmailHealth
    modules_pending: int
    draft_questions: int
    allocation_shortages: list[dict]
    evaluation_pending: int
    review_queue_open: int
    disputes_open: int
    encryption: dict | None = None  # {explicit_key, legacy_derived_key_in_use, message}


class EnabledIn(BaseModel):
    enabled: bool


class RetryIn(BaseModel):
    ids: list[int] | None = None

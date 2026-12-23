from typing import Literal

from pydantic import BaseModel, Field

from ...schemas.common import Email

DATE_FORMATS = ("DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD", "DD MMM YYYY")


class OrgIn(BaseModel):
    """Partial update: only the fields sent are changed; optional profile fields may be cleared with null."""
    name: str | None = Field(None, max_length=200)
    timezone: str | None = None
    date_format: Literal["DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD", "DD MMM YYYY"] | None = None
    time_format: Literal["12h", "24h"] | None = None
    working_days: list[int] | None = None
    contact_email: Email | None = None
    contact_phone: str | None = Field(None, max_length=32)
    website: str | None = Field(None, max_length=255)
    address: str | None = Field(None, max_length=2000)


class SettingsIn(BaseModel):
    allow_self_registration: bool | None = None
    registration_code: str | None = None
    require_registration_code: bool | None = None
    require_employee_id: bool | None = None
    require_email_verification: bool | None = None
    auto_approve_registrations: bool | None = None
    unique_papers_default: bool | None = None
    evidence_retention_days: int | None = Field(None, ge=1, le=3650)
    exam_reminder_minutes: list[int] | None = None
    rating_thresholds: list[float] | None = None

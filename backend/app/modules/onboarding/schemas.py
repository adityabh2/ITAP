from datetime import date

from pydantic import BaseModel, Field, field_validator


def _tidy(v):
    if isinstance(v, str):
        v = " ".join(v.split())
        return v or None
    return v


class RecordIn(BaseModel):
    """A new employee's details. Anything may be missing in a draft; what is still needed is asked before approval."""
    full_name: str | None = Field(None, max_length=200)
    email: str | None = Field(None, max_length=254)
    employee_code: str | None = Field(None, max_length=64)
    phone: str | None = Field(None, max_length=32)
    department_id: int | None = None
    designation_id: int | None = None
    manager_id: int | None = None
    joining_date: date | None = None

    _t = field_validator("full_name", "email", "employee_code", "phone", mode="before")(_tidy)


class IdsIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)


class BulkEditIn(IdsIn):
    """The same department, designation, manager or joining date for several people."""
    department_id: int | None = None
    designation_id: int | None = None
    manager_id: int | None = None
    joining_date: date | None = None


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class RulesIn(BaseModel):
    ai_resumes: bool | None = None
    second_person: bool | None = None
    create_accounts: bool | None = None
    employee_resume: bool | None = None  # an enrolling employee may have their resume read for skill suggestions
    auto_approve_enrollment: bool | None = None  # on HR's records and e-mail proven: no waiting for a person
    match_by: list[str] | None = None

    @field_validator("match_by")
    @classmethod
    def _known(cls, v):
        if v is not None and (not v or set(v) - {"email", "employee_code", "file_name"}):
            raise ValueError("Match resumes by at least one of: email, employee_code, file_name")
        return v

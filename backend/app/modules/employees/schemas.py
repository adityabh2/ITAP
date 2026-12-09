from datetime import date

from pydantic import BaseModel, Field

from ...schemas.common import ApiModel, Email, Page


class EmployeeIn(BaseModel):
    full_name: str
    email: Email
    employee_code: str | None = None
    department_id: int | None = None
    designation_id: int | None = None
    manager_id: int | None = None
    joining_date: date | None = None
    phone: str | None = None
    roles: list[str] = ["employee"]
    send_invite: bool = True


class EmployeeUpdate(BaseModel):
    full_name: str | None = None
    employee_code: str | None = None
    department_id: int | None = None
    designation_id: int | None = None
    manager_id: int | None = None
    joining_date: date | None = None
    phone: str | None = None


class MoveIn(BaseModel):
    """Move an employee. Fields not sent are kept; null clears (no department / designation / manager)."""
    department_id: int | None = None
    designation_id: int | None = None
    manager_id: int | None = None
    reason: str | None = Field(None, max_length=500)


class ApproveIn(BaseModel):
    department_id: int | None = None
    designation_id: int | None = None
    manager_id: int | None = None
    note: str | None = None


# ---------------------------------------------------------------- responses

class EmployeeOut(ApiModel):
    id: int
    email: str
    full_name: str
    status: str
    email_verified: bool
    last_login_at: str | None
    employee_code: str | None
    department_id: int | None
    department: str | None
    designation_id: int | None
    designation: str | None
    manager_id: int | None
    manager: str | None
    joining_date: str | None
    phone: str | None
    roles: list[str]
    # invited | pending_activation | active | deactivated | pending_verification | pending_approval | rejected
    account_state: str | None = None
    invitation: dict | None = None


EmployeePage = Page[EmployeeOut]


class EmployeeOption(ApiModel):
    id: int
    full_name: str
    email: str

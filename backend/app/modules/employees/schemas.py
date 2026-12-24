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
    # Optional: the account is active at once with this password, which the person must replace at first sign-in.
    temp_password: str | None = Field(None, max_length=200)


class TempPasswordIn(BaseModel):
    temp_password: str = Field(..., max_length=200)


class EmployeeUpdate(BaseModel):
    full_name: str | None = None
    employee_code: str | None = None
    department_id: int | None = None
    designation_id: int | None = None
    manager_id: int | None = None
    joining_date: date | None = None
    phone: str | None = None
    participates: bool | None = None  # takes part in examinations; null: decided by their roles


class MoveIn(BaseModel):
    """Move an employee. Fields not sent are kept; null clears (no department / designation / manager)."""
    department_id: int | None = None
    designation_id: int | None = None
    manager_id: int | None = None
    reason: str | None = Field(None, max_length=500)


class ApproveOut(ApiModel):
    ok: bool
    emailed: bool  # False: no mail server, so nothing was sent to the person
    temp_password: str | None = None  # only when it could not be e-mailed and the approver may see it


class ApproveIn(BaseModel):
    department_id: int | None = None
    designation_id: int | None = None
    manager_id: int | None = None
    note: str | None = None
    add_designation: bool = False  # add the title the person asked for to the list of designations
    employee_code: str | None = Field(None, max_length=64)  # corrected by the approver; default: what the person entered


class AskIn(BaseModel):
    note: str = Field(min_length=3, max_length=1000)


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
    # True while a temporary password set by an administrator has not been replaced by the person yet.
    has_temp_password: bool = False


class EmployeePage(Page[EmployeeOut]):
    counts: dict[str, int] = {}  # all | active | pending | inactive, for the same filters


class EmployeeOption(ApiModel):
    id: int
    full_name: str
    email: str

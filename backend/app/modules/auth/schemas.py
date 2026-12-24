from pydantic import BaseModel, Field

from ...schemas.common import ApiModel, Email


class LoginIn(BaseModel):
    email: str = Field(min_length=1, max_length=254)  # the work e-mail, or the employee code
    password: str


class RegisterIn(BaseModel):
    full_name: str
    email: Email
    password: str
    employee_code: str | None = None
    registration_code: str | None = None
    department_id: int | None = None
    requested_department_name: str | None = None


class AccessRequestIn(BaseModel):
    """An employee asks to be let in: no password, because the sign-in details are sent once HR approves."""
    full_name: str = Field(min_length=1, max_length=200)
    email: Email
    employee_code: str | None = Field(None, max_length=64)
    department_id: int | None = None
    registration_code: str | None = Field(None, max_length=64)


class TokenIn(BaseModel):
    token: str


class ActivateIn(BaseModel):
    token: str
    password: str


class ForgotIn(BaseModel):
    email: Email


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


# ---------------------------------------------------------------- responses

class UserOut(ApiModel):
    id: int
    organization_id: int
    email: str
    full_name: str
    status: str
    email_verified: bool
    must_change_password: bool = False
    last_login_at: str | None
    created_at: str | None
    updated_at: str | None


class OrganizationBrief(ApiModel):
    name: str
    timezone: str


class SessionInfo(ApiModel):
    idle_minutes: int


class MeOut(ApiModel):
    user: UserOut
    profile: dict | None
    department: str | None
    designation: str | None
    manager: str | None
    roles: list[str]
    permissions: list[str]
    organization: OrganizationBrief | None
    session: SessionInfo | None = None
    onboarding_required: bool = False


class LoginOut(ApiModel):
    access_token: str
    token_type: str
    me: MeOut


class StatusOut(ApiModel):
    status: str


class AccessTokenOut(ApiModel):
    access_token: str


class RegistrationOptionsOut(ApiModel):
    allow_self_registration: bool
    require_registration_code: bool
    require_employee_id: bool
    departments: list[dict]

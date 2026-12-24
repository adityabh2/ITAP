"""Authentication endpoints. The unauthenticated POSTs are rate limited per client (core.rate_limit)."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ...core.rate_limit import check_auth_rate
from ...schemas.common import OkResponse
from ...utils import client_ip
from . import service
from ..recruitment.schemas import CandidateLoginIn
from .schemas import (AccessRequestIn, AccessTokenOut, ActivateIn, ChangePasswordIn, ForgotIn, LoginIn, LoginOut, MeOut, RegisterIn,
                      RegistrationOptionsOut, StatusOut, TokenIn)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    body.email = service.sign_in_email(db, body.email)  # one failure count per account, however the person signs in
    check_auth_rate(request, "login", body.email)
    return service.login(db, body, client_ip(request), request)


@router.post("/logout", response_model=OkResponse)
def logout(request: Request, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Revokes the presented token server-side (and the user's other sessions); it returns 401 afterwards."""
    return service.logout(db, cu, client_ip(request))


@router.post("/lockouts/clear", response_model=OkResponse)
def clear_lockout(body: ForgotIn, cu: CurrentUser = Depends(require("employees.manage", "settings.manage")),
                  db: Session = Depends(get_db)):
    """Lift an account's temporary sign-in cool-down after repeated failed attempts."""
    return service.clear_lockout(db, cu, body.email)


@router.get("/me", response_model=MeOut)
def me(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.me_payload(db, cu.user)


@router.get("/registration-options", response_model=RegistrationOptionsOut)
def registration_options(db: Session = Depends(get_db)):
    return service.registration_options(db)


@router.post("/register", status_code=201, response_model=StatusOut)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    check_auth_rate(request, "register", body.email)
    return service.register(db, body, client_ip(request))


@router.post("/access-request", status_code=201, response_model=StatusOut)
def request_access(body: AccessRequestIn, request: Request, db: Session = Depends(get_db)):
    """An employee asks for access with their employee code and work e-mail. HR decides; nobody is let in by this."""
    check_auth_rate(request, "register", body.email)
    return service.request_access(db, body, client_ip(request))


@router.post("/verify-email", response_model=StatusOut)
def verify_email(body: TokenIn, db: Session = Depends(get_db)):
    return service.verify_email(db, body.token)


@router.post("/candidate-access")
def candidate_access(body: TokenIn, request: Request, db: Session = Depends(get_db)):
    """A recruitment candidate opens their personal assessment link and gets a restricted session."""
    from ...core.security import create_access_token
    from ..recruitment.assessment import enter
    check_auth_rate(request, "activate")
    user, instance_id = enter(db, body.token)
    return {"access_token": create_access_token(user, inst=instance_id), "token_type": "bearer", "me": service.me_payload(db, user)}


@router.post("/candidate-login")
def candidate_login(body: CandidateLoginIn, request: Request, db: Session = Depends(get_db)):
    """A recruitment candidate signs in with the username and temporary password issued for one examination."""
    from ..recruitment.credentials import login as candidate_sign_in
    user, token = candidate_sign_in(db, body.username, body.password, request)
    return {"access_token": token, "token_type": "bearer", "me": service.me_payload(db, user)}


@router.post("/activate", response_model=StatusOut)
def activate(body: ActivateIn, request: Request, db: Session = Depends(get_db)):
    """Completes an invitation or password reset with a single-use token."""
    check_auth_rate(request, "activate")
    return service.activate(db, body)


@router.post("/forgot-password", response_model=OkResponse)
def forgot(body: ForgotIn, request: Request, db: Session = Depends(get_db)):
    check_auth_rate(request, "forgot-password", body.email)
    return service.forgot_password(db, body.email)


@router.post("/change-password", response_model=AccessTokenOut)
def change_password(body: ChangePasswordIn, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.change_password(db, cu, body)

"""Authentication endpoints. The unauthenticated POSTs are rate limited per client (core.rate_limit)."""
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ...core.rate_limit import check_auth_rate
from ...schemas.common import OkResponse
from ...utils import client_ip
from ..onboarding.resumes import MAX_BYTES
from . import enrollment, service
from ..recruitment.schemas import CandidateLoginIn
from .schemas import (AccessTokenOut, ActivateIn, ChangePasswordIn, ForgotIn, LoginIn, LoginOut, MeOut, RegistrationOptionsOut, StatusOut,
                      TokenIn)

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


@router.post("/enroll/start")
def enroll_start(body: enrollment.StartIn, request: Request, db: Session = Depends(get_db)):
    """An employee names their employee code and work e-mail. A code goes to the e-mail; HR decides later."""
    check_auth_rate(request, "enroll", body.email)
    check_auth_rate(request, "enroll-code", body.employee_code)  # guessing addresses for one code is slowed down too
    return enrollment.start(db, body, client_ip(request))


@router.post("/enroll/resend")
def enroll_resend(body: enrollment.TicketIn, request: Request, db: Session = Depends(get_db)):
    check_auth_rate(request, "enroll-resend")
    return enrollment.resend(db, body.ticket)


@router.post("/enroll/verify")
def enroll_verify(body: enrollment.VerifyIn, request: Request, db: Session = Depends(get_db)):
    check_auth_rate(request, "enroll-verify")
    return enrollment.verify(db, body)


@router.post("/enroll/profile")
def enroll_profile(body: enrollment.TicketIn, db: Session = Depends(get_db)):
    return enrollment.profile(db, body.ticket)


@router.post("/enroll/resume")
async def enroll_resume(request: Request, ticket: str = Form(max_length=200), file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Skill suggestions from a resume. The file is read and dropped: nothing of it is stored."""
    check_auth_rate(request, "enroll-resume")
    data = await file.read(MAX_BYTES + 1)
    return await run_in_threadpool(enrollment.suggest_skills, db, ticket, file.filename or "", data)


@router.post("/enroll/finish", status_code=201, response_model=StatusOut)
def enroll_finish(body: enrollment.FinishIn, request: Request, db: Session = Depends(get_db)):
    """The profile goes to HR. Nobody is signed in by this."""
    return enrollment.finish(db, body, client_ip(request))


@router.post("/verify-email", response_model=StatusOut)
def verify_email(body: TokenIn, db: Session = Depends(get_db)):
    return service.verify_email(db, body.token)


@router.post("/candidate-login")
def candidate_login(body: CandidateLoginIn, request: Request, db: Session = Depends(get_db)):
    """A recruitment candidate signs in with their e-mail address and the one-time secret issued for one examination."""
    from ..recruitment.credentials import login as candidate_sign_in
    user, token = candidate_sign_in(db, body.email or body.username, body.password, request)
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

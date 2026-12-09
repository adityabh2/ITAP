"""Taking an assessment: my assessments, briefing, start/resume, answers, navigation, submission.
The examination engine (service) commits its own steps."""
from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db
from ...services.audit import audit_request_context
from . import service
from .schemas import AnswerIn, MyAssessmentsOut, NavIn, SaveAnswerOut

router = APIRouter(tags=["examinations"], dependencies=[Depends(audit_request_context)])


@router.get("/my/assessments", response_model=MyAssessmentsOut)
def my_assessments(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.my_assessments(db, cu)


@router.get("/exams/{instance_id}/briefing")
def briefing(instance_id: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.briefing(db, cu, instance_id)


@router.post("/exams/{instance_id}/start")
def start(instance_id: int, request: Request, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.start(db, cu, instance_id, request.headers.get("user-agent"))


@router.post("/attempts/{attempt_id}/resume")
def resume(attempt_id: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Recover after refresh/network loss. The deadline is never reset; a fresh session token supersedes
    any other open tab or device."""
    return service.resume(db, cu, attempt_id)


@router.get("/attempts/{attempt_id}")
def get_attempt(attempt_id: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.get_attempt(db, cu, attempt_id)


@router.put("/attempts/{attempt_id}/answers", response_model=SaveAnswerOut)
def save(attempt_id: int, body: AnswerIn, x_exam_session: str | None = Header(None),
         cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.save(db, cu, attempt_id, x_exam_session, body.attempt_question_id, body.selected_option_ids,
                        body.seq)


@router.post("/attempts/{attempt_id}/navigate")
def navigate(attempt_id: int, body: NavIn, x_exam_session: str | None = Header(None),
             cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.navigate(db, cu, attempt_id, x_exam_session, body.position, body.marked_for_review)


@router.post("/attempts/{attempt_id}/submit")
def submit(attempt_id: int, x_exam_session: str | None = Header(None), cu: CurrentUser = Depends(get_current_user),
           db: Session = Depends(get_db)):
    return service.submit(db, cu, attempt_id, x_exam_session)

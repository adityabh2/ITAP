"""The fortnightly module exam (15th and 30th): settings, overview, the employee's own view and hand-written module
questions. The service commits."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ..learning_modules.service import PERM
from . import service
from .schemas import ManualQuestionIn, SettingsIn

router = APIRouter(tags=["module-exams"])
MANAGE = "assessments.manage"


@router.get("/module-exams/settings")
def get_settings(cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    return service.settings_out(db)


@router.put("/module-exams/settings")
def put_settings(body: SettingsIn, cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    """Creates the exam on first use (idempotent). enabled=false pauses it: sessions that have not started are
    cancelled; enabling again schedules the coming 15th/30th sessions."""
    return service.update_settings(db, cu, body)


@router.get("/module-exams/overview")
def overview(cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    """Next two exam dates and, per person, their modules and approved unused questions vs what the next exams need."""
    return service.overview(db)


@router.post("/module-exams/supply")
def run_supply(cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    """Top up the question pools now (AI drafts when configured, otherwise notifications)."""
    out = service.ensure_supply(db, actor_id=cu.id)
    db.commit()
    return {"modules": out}


@router.get("/module-exams/mine")
def mine(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """My next exam dates and whether my question pool is ready (counts only, never questions)."""
    return service.my_overview(db, cu)


@router.post("/module-exams/modules/{mid}/questions", status_code=201)
def write_question(mid: int, body: ManualQuestionIn, cu: CurrentUser = Depends(require(PERM, "questions.manage")),
                   db: Session = Depends(get_db)):
    return service.write_question(db, cu, mid, body)


@router.put("/module-exams/questions/{qid}")
def edit_draft(qid: int, body: ManualQuestionIn, cu: CurrentUser = Depends(require(PERM, "questions.manage")),
               db: Session = Depends(get_db)):
    return service.edit_draft(db, cu, qid, body)

"""Assessment automation. Rules and decisions need assessments.manage; letting a rule publish by itself also needs settings.manage."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_db, require
from . import service
from .schemas import ActiveIn, NoticesIn, PeopleIn, RuleIn, SkipIn, WhenIn

router = APIRouter(prefix="/assessment-automation", tags=["assessment-automation"])
MANAGE = "assessments.manage"


@router.get("/overview")
def overview(cu: CurrentUser = Depends(require(MANAGE, "settings.manage")), db: Session = Depends(get_db)):
    return service.overview(db)


@router.put("/notices")
def notices(body: NoticesIn, cu: CurrentUser = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    return service.set_notices(db, cu, body)


@router.get("/rules")
def rules(cu: CurrentUser = Depends(require(MANAGE, "settings.manage")), db: Session = Depends(get_db)):
    return service.list_rules(db)


@router.post("/rules", status_code=201)
def create(body: RuleIn, cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    return service.create_rule(db, cu, body)


@router.post("/rules/preview")
def preview(body: WhenIn, cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    """The next six dates of a rule that is being written."""
    return service.preview(db, body)


@router.post("/rules/{rule_id}/skip")
def skip(rule_id: int, body: SkipIn, cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    return service.skip(db, cu, rule_id, body)


@router.put("/rules/{rule_id}")
def edit(rule_id: int, body: RuleIn, cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    return service.edit_rule(db, cu, rule_id, body)


@router.post("/rules/{rule_id}/active")
def active(rule_id: int, body: ActiveIn, cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    return service.set_active(db, cu, rule_id, body.is_active)


@router.delete("/rules/{rule_id}")
def delete(rule_id: int, cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    return service.delete_rule(db, cu, rule_id)


@router.get("/runs")
def runs(group: str = "waiting", cu: CurrentUser = Depends(require(MANAGE, "settings.manage")), db: Session = Depends(get_db)):
    """`group`: waiting (for a decision or for questions) or done."""
    return service.list_runs(db, group)


@router.get("/runs/{run_id}")
def run(run_id: int, cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    return service.one(db, run_id)


@router.post("/runs/{run_id}/approve")
def approve(run_id: int, cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    return service.approve(db, cu, run_id)


@router.post("/runs/{run_id}/dismiss")
def dismiss(run_id: int, cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    return service.dismiss(db, cu, run_id)


@router.post("/runs/{run_id}/check")
def check(run_id: int, cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    return service.recheck(db, cu, run_id)


@router.post("/runs/{run_id}/people")
def people(run_id: int, body: PeopleIn, cu: CurrentUser = Depends(require(MANAGE)), db: Session = Depends(get_db)):
    return service.set_people(db, cu, run_id, body.user_ids, body.included)


@router.post("/runs/{run_id}/draft-questions")
def draft_questions(run_id: int, cu: CurrentUser = Depends(require("questions.manage")), db: Session = Depends(get_db)):
    return service.draft_questions(db, cu, run_id)

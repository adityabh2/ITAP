"""Question generation (Claude when configured, templates otherwise) from modules, their learning material, or a
skill and topic; plus reject / regenerate for generated drafts. The service commits."""
from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ..learning_modules.service import PERM
from . import service
from .schemas import GenerateIn, GeneratorStatus

router = APIRouter(tags=["modules"])


@router.get("/question-generator", response_model=GeneratorStatus)
def generator_status(cu: CurrentUser = Depends(get_current_user)):
    return service.generator_status()


@router.post("/question-generator/generate")
def generate_any(body: GenerateIn, cu: CurrentUser = Depends(require(PERM, "questions.manage")),
                 db: Session = Depends(get_db)):
    """By `module_id` (same as /modules/{mid}/generate) or by `skill_id` (+ topic): the latter creates questions
    with skill_id set and module_id null and needs question bank permission."""
    return service.generate_any(db, cu, body)


@router.get("/question-generator/drafts")
def list_drafts(skill_id: int | None = None, status: str | None = None,
                cu: CurrentUser = Depends(require("questions.manage")), db: Session = Depends(get_db)):
    """Generated questions without a module (default status draft), with answer keys."""
    return service.list_drafts(db, cu, skill_id, status)


@router.post("/question-generator/drafts/{qid}/reject")
def reject_draft(qid: int, reason: str | None = Body(None, embed=True),
                 cu: CurrentUser = Depends(require(PERM, "questions.manage")), db: Session = Depends(get_db)):
    """Draft -> rejected. Rejected questions are never approved or allocated."""
    return service.reject_draft(db, cu, qid, reason)


@router.post("/question-generator/drafts/{qid}/regenerate")
def regenerate_draft(qid: int, cu: CurrentUser = Depends(require(PERM, "questions.manage")),
                     db: Session = Depends(get_db)):
    """Replace one draft with a newly generated one (same type, difficulty and source)."""
    return service.regenerate_draft(db, cu, qid)


@router.post("/modules/{mid}/generate")
def generate_questions(mid: int, body: GenerateIn, cu: CurrentUser = Depends(require(PERM)),
                       db: Session = Depends(get_db)):
    """`use_material=true` generates only from the module's learning material (422 when it has none)."""
    return service.generate_questions(db, cu, mid, body)

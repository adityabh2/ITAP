"""Question bank. Services commit."""
from fastapi import APIRouter, Body, Depends, File, Query, Response, UploadFile
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from . import quality, service
from .schemas import QCatIn, QualityActionIn, QuestionIn, QuestionList, QuestionOut

router = APIRouter(tags=["questions"])


@router.get("/question-categories")
def list_cats(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.list_categories(db)


@router.post("/question-categories", status_code=201)
def create_cat(body: QCatIn, cu: CurrentUser = Depends(require("questions.manage")), db: Session = Depends(get_db)):
    return service.create_category(db, cu, body)


@router.put("/question-categories/{cid}")
def update_cat(cid: int, body: QCatIn, cu: CurrentUser = Depends(require("questions.manage")), db: Session = Depends(get_db)):
    return service.update_category(db, cu, cid, body)


@router.get("/questions", response_model=QuestionList)
def list_questions(q: str | None = None, qtype: str | None = None, category_id: int | None = None,
                   skill_id: int | None = None, difficulty: str | None = None, status: str = "active",
                   tag: str | None = None, module_id: int | None = None, source: str | None = None,
                   sort: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=500),
                   cu: CurrentUser = Depends(require("questions.manage", "assessments.manage")),
                   db: Session = Depends(get_db)):
    """Always paged: {items, total, page, page_size, total_pages}; page_size is clamped to 200. `status`, `qtype`,
    `difficulty` and `source` accept comma lists."""
    return service.list_questions(db, q, qtype, category_id, skill_id, difficulty, status, tag, page, page_size,
                                  module_id, source, sort, cu=cu)


@router.get("/questions/duplicates")
def question_duplicates(cu: CurrentUser = Depends(require("questions.manage")), db: Session = Depends(get_db)):
    """Exact duplicates (same normalised text among active questions; the lowest id is the one kept for unique
    papers) and near-duplicates (Jaccard word-set similarity >= 0.85 within the same skill, max 200 pairs)."""
    return service.question_duplicates(db)


@router.get("/questions/quality")
def question_quality_overview(failure_threshold: float = Query(quality.FAILURE_THRESHOLD, ge=0, le=100),
                              min_attempts: int = Query(quality.MIN_ATTEMPTS, ge=1, le=10000),
                              flag_threshold: int = Query(quality.FLAG_THRESHOLD, ge=1, le=1000),
                              cu: CurrentUser = Depends(require("questions.manage")), db: Session = Depends(get_db)):
    """Quality view: per-question stats and quality score, and the detection lists (high failure rate with a minimum
    number of evaluated servings, frequently flagged, invalid answer options, exact/near duplicates)."""
    return quality.quality_overview(db, failure_threshold, min_attempts, flag_threshold)


@router.get("/questions/flags")
def question_flags(status: str = "open", question_id: int | None = None, category: str | None = None,
                   q: str | None = None, page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1, le=200),
                   cu: CurrentUser = Depends(require("questions.manage", "exams.review")), db: Session = Depends(get_db)):
    """Employee flags (newest first); status open | resolved | dismissed | all. Without `page`: max 500 rows.
    With `page`: the standard page envelope."""
    return quality.list_flags(db, status, question_id, category, q, page, page_size)


@router.get("/questions/{qid}/quality")
def question_quality(qid: int, min_attempts: int = Query(quality.MIN_ATTEMPTS, ge=1, le=10000),
                     cu: CurrentUser = Depends(require("questions.manage")), db: Session = Depends(get_db)):
    """times used, correct/incorrect/skipped %, (avg time: not tracked, null), flags, option problems, quality score."""
    return quality.question_quality(db, qid, min_attempts)


@router.post("/questions/{qid}/quality-action")
def question_quality_action(qid: int, body: QualityActionIn, cu: CurrentUser = Depends(require("questions.manage")),
                            db: Session = Depends(get_db)):
    """approve (back to active, open flags resolved) | block (status blocked: never served or allocated) | archive."""
    return quality.quality_action(db, cu, qid, body.action, body.note)


@router.get("/questions/{qid}", response_model=QuestionOut)
def get_question(qid: int, cu: CurrentUser = Depends(require("questions.manage", "assessments.manage")),
                 db: Session = Depends(get_db)):
    return service.get_question(db, qid, cu)


@router.post("/questions", status_code=201, response_model=QuestionOut)
def create_question(body: QuestionIn, cu: CurrentUser = Depends(require("questions.manage")), db: Session = Depends(get_db)):
    return service.create_question(db, cu, body)


@router.put("/questions/{qid}", response_model=QuestionOut)
def update_question(qid: int, body: QuestionIn, cu: CurrentUser = Depends(require("questions.manage")),
                    db: Session = Depends(get_db)):
    """Used questions are never edited in place: a new version is created and the old one superseded.
    Historical attempts keep their own immutable snapshot either way."""
    return service.update_question(db, cu, qid, body)


@router.post("/questions/{qid}/{action}", response_model=QuestionOut)
def question_action(qid: int, action: str, cu: CurrentUser = Depends(require("questions.manage")),
                    db: Session = Depends(get_db)):
    return service.question_action(db, cu, qid, action)


@router.get("/questions/{qid}/history", response_model=list[QuestionOut])  # versions of one question: small
def question_history(qid: int, cu: CurrentUser = Depends(require("questions.manage")), db: Session = Depends(get_db)):
    return service.question_history(db, qid, cu)


@router.post("/questions/bulk-action")
def bulk_action(body: dict = Body(...), cu: CurrentUser = Depends(require("questions.manage")),
                db: Session = Depends(get_db)):
    """Approve, reject, archive ("delete"), activate, deactivate or assign a module for many questions.
    Body: {action, ids? | filter? + expected_total? + exclude_ids?, module_id?}. Returns {done, skipped:[{id, reason}], total}."""
    from . import bulk
    return bulk.bulk_action(db, cu, str(body.get("action") or ""), body.get("ids"), body.get("filter"),
                            body.get("expected_total"), body.get("module_id"), body.get("exclude_ids"))


@router.post("/questions/export")
def export_questions(body: dict = Body(...), cu: CurrentUser = Depends(require("questions.manage")),
                     db: Session = Depends(get_db)):
    """CSV of the selected questions (ids, or filter + expected_total), answer keys included."""
    from . import bulk
    text = bulk.export_csv(db, cu, body.get("ids"), body.get("filter"), body.get("expected_total"),
                           body.get("exclude_ids"))
    return Response(text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="questions.csv"'})


@router.post("/questions/bulk", status_code=201)
def bulk_create(body: list[QuestionIn], cu: CurrentUser = Depends(require("questions.manage")),
                db: Session = Depends(get_db)):
    return service.bulk_create(db, cu, body)


@router.post("/questions/import")
async def import_questions(file: UploadFile = File(...), dry_run: bool = True,
                           cu: CurrentUser = Depends(require("questions.manage")), db: Session = Depends(get_db)):
    """Columns: type,title,description,scenario,category,subcategory,skill,difficulty,marks,negative_marks,
    explanation,tags(;),options(|),correct (1-based numbers or letters, ; separated)."""
    raw = await file.read()
    return service.import_questions(db, cu, file.filename or "", raw, dry_run)


@router.get("/question-analytics")
def question_analytics(min_served: int = 3, cu: CurrentUser = Depends(require("questions.manage")),
                       db: Session = Depends(get_db)):
    return service.question_analytics(db, min_served)

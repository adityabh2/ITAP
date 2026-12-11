"""Work / learning modules, their materials, assignments and learning progress, and own-module assessments.
Services commit."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ...schemas.common import OkResponse
from . import learning, outcomes, reading, service
from .materials import MAX_MATERIAL_BYTES
from .schemas import (ApproveQuestionsIn, AssignIn, MaterialUpdate, ModuleAssessmentIn, ModuleIn, ModuleOut, ModulePage,
                      ModuleUpdate, ProgressIn, SectionReachedIn, TopicIn, UrlMaterialIn, VerifyIn)

router = APIRouter(tags=["modules"])
PERM = service.PERM


@router.get("/modules", response_model=ModulePage | list[ModuleOut])
def list_modules(user_id: int | None = None, status: str | None = None, mine: bool = False,
                 page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1, le=200),
                 q: str | None = None, skill_id: int | None = None, department_id: int | None = None,
                 assigned_to: str | None = None, start: str | None = None, end: str | None = None,
                 sort: str | None = None, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Without `page`: up to 1000 modules. With `page`: {items, total, page, page_size, total_pages}.
    `status` may be comma-separated; `sort` = name | status | created | approved | owner | skill."""
    return service.list_modules(db, cu, user_id, status, mine, page, page_size, q, skill_id, department_id,
                                assigned_to, start, end, sort)


@router.post("/modules", status_code=201, response_model=ModuleOut)
def create_module(body: ModuleIn, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.create_module(db, cu, body)


@router.post("/modules/assessment", status_code=201)
def module_assessment(body: ModuleAssessmentIn, cu: CurrentUser = Depends(require("assessments.manage")),
                      db: Session = Depends(get_db)):
    """One-off assessment where every targeted person gets `per_person` questions from their own active modules and
    no question appears in two papers."""
    return service.module_assessment(db, cu, body)


@router.put("/modules/{mid}", response_model=ModuleOut)
def update_module(mid: int, body: ModuleUpdate, cu: CurrentUser = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    return service.update_module(db, cu, mid, body)


@router.post("/modules/{mid}/approve", response_model=ModuleOut)
def approve_module(mid: int, cu: CurrentUser = Depends(require(PERM)), db: Session = Depends(get_db)):
    return service.approve_module(db, cu, mid)


@router.post("/modules/{mid}/archive", response_model=ModuleOut)
def archive_module(mid: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.archive_module(db, cu, mid)


@router.post("/modules/{mid}/pause", response_model=ModuleOut)
def pause_module(mid: int, cu: CurrentUser = Depends(require(PERM)), db: Session = Depends(get_db)):
    """No exam questions from a paused module; people enrolled only through it leave upcoming sessions."""
    return service.pause_module(db, cu, mid, True)


@router.post("/modules/{mid}/resume", response_model=ModuleOut)
def resume_module(mid: int, cu: CurrentUser = Depends(require(PERM)), db: Session = Depends(get_db)):
    return service.pause_module(db, cu, mid, False)


@router.get("/modules/{mid}/questions")
def module_questions(mid: int, status: str | None = None, cu: CurrentUser = Depends(require(PERM, "questions.manage")),
                     db: Session = Depends(get_db)):
    return service.module_questions(db, cu, mid, status)


@router.post("/modules/{mid}/questions/approve")
def approve_questions(mid: int, body: ApproveQuestionsIn | None = None,
                      cu: CurrentUser = Depends(require(PERM, "questions.manage")), db: Session = Depends(get_db)):
    return service.approve_questions(db, cu, mid, body)


# ---------------------------------------------------------------- learning (declared literal-first: /my/learning)

@router.get("/my/learning")
def my_learning(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Modules assigned to me (via department, designation or personally) with progress, materials and related
    assessments, plus recommended next modules for my biggest skill gaps. Never includes questions."""
    return learning.my_learning(db, cu)


@router.put("/my/learning/{mid}/progress")
def update_my_progress(mid: int, body: ProgressIn, cu: CurrentUser = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    return learning.update_my_progress(db, cu, mid, body)


@router.get("/my/learning/{mid}/reader")
def module_reader(mid: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """The module's readable files as text split into sections, with my topics and progress."""
    return reading.reader(db, cu, mid)


@router.post("/my/learning/{mid}/sections/reached")
def section_reached(mid: int, body: SectionReachedIn, cu: CurrentUser = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    """The reader scrolled to the end of a section. This — not opening a file — is what moves progress."""
    return reading.section_reached(db, cu, mid, body.material_id, body.index)


@router.post("/my/learning/{mid}/topics/complete")
def complete_topic(mid: int, body: TopicIn, cu: CurrentUser = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    return reading.complete_topic(db, cu, mid, body.topic)


@router.get("/my/learning/{mid}/history")
def my_history(mid: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """My monthly snapshots for this module: learning %, best assessment score, passed."""
    return outcomes.my_history(db, cu, mid)


@router.post("/my/learning/{mid}/materials/{material_id}/open")
def open_material(mid: int, material_id: int, cu: CurrentUser = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    """Record that I opened a material (links are opened in a new tab; file downloads are recorded automatically).
    The first open starts the module and marks the file viewed; it does not count as reading it."""
    return learning.open_material(db, cu, mid, material_id)


@router.get("/modules/{mid}")
def module_detail(mid: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Module with materials. Managers in scope, the owner, or people the module is assigned to."""
    return learning.module_detail(db, cu, mid)


@router.get("/modules/{mid}/materials")
def list_materials(mid: int, kind: str | None = None, q: str | None = None, sort: str | None = None,
                   page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1),
                   cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """`kind` = file | url; `sort` = created | title | kind | size. Paged with `page`."""
    return learning.list_materials(db, cu, mid, kind, q, sort, page, page_size)


@router.post("/modules/{mid}/materials", status_code=201)
async def upload_material(mid: int, file: UploadFile = File(...), title: str | None = Form(None),
                          cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """PDF, TXT, MD or DOCX up to 20 MB. Stored encrypted and returned as `queued`; the worker then reads it
    (status `ready`, or `failed` with the reason)."""
    data = await file.read(MAX_MATERIAL_BYTES + 1)
    return learning.upload_material(db, cu, mid, file.filename or "file", data, title)


@router.post("/modules/{mid}/materials/{material_id}/retry")
def retry_material(mid: int, material_id: int, cu: CurrentUser = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Read a failed file again."""
    return learning.retry_material(db, cu, mid, material_id)


@router.put("/modules/{mid}/materials/{material_id}/file")
async def replace_material(mid: int, material_id: int, file: UploadFile = File(...),
                           cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Swap the stored file for a new one (same checks as upload); it is read again."""
    data = await file.read(MAX_MATERIAL_BYTES + 1)
    return learning.replace_material(db, cu, mid, material_id, file.filename or "file", data)


@router.get("/modules/{mid}/topic-suggestions")
def topic_suggestions(mid: int, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return learning.topic_suggestions(db, cu, mid)


@router.post("/modules/{mid}/materials/url", status_code=201)
def add_url(mid: int, body: UrlMaterialIn, cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return learning.add_url(db, cu, mid, body)


@router.put("/modules/{mid}/materials/{material_id}")
def update_material(mid: int, material_id: int, body: MaterialUpdate, cu: CurrentUser = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    return learning.update_material(db, cu, mid, material_id, body)


@router.delete("/modules/{mid}/materials/{material_id}", response_model=OkResponse)
def delete_material(mid: int, material_id: int, cu: CurrentUser = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    return learning.delete_material(db, cu, mid, material_id)


@router.get("/modules/{mid}/materials/{material_id}/download")
def download_material(mid: int, material_id: int, cu: CurrentUser = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    data, content_type, filename = learning.material_bytes(db, cu, mid, material_id)
    return Response(data, media_type=content_type, headers={
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})


@router.get("/modules/{mid}/assignments")
def list_assignments(mid: int, target_type: str | None = None, sort: str | None = None,
                     page: int | None = Query(None, ge=1), page_size: int | None = Query(None, ge=1),
                     include_removed: bool = False,
                     cu: CurrentUser = Depends(require(PERM)), db: Session = Depends(get_db)):
    """`sort` = created | due_date | type. Paged with `page` (docs/PAGINATION_STANDARD.md). Removed assignments
    are history and only listed with `include_removed=1`."""
    return learning.list_assignments(db, cu, mid, target_type, sort, page, page_size, include_removed)


@router.get("/modules/{mid}/assignments/preview")
def assignment_preview(mid: int, department_ids: str | None = None, designation_ids: str | None = None,
                       user_ids: str | None = None, cu: CurrentUser = Depends(require(PERM)),
                       db: Session = Depends(get_db)):
    """`{people, new_people}` the chosen targets (comma-separated ids) would cover, before assigning."""
    return learning.assignment_preview(db, cu, mid, department_ids, designation_ids, user_ids)


@router.post("/modules/{mid}/assignments", status_code=201)
def assign(mid: int, body: AssignIn, cu: CurrentUser = Depends(require(PERM)), db: Session = Depends(get_db)):
    """Assign to departments, designations or people (target_type + target_ids). Existing targets are kept."""
    return learning.assign(db, cu, mid, body)


@router.delete("/modules/{mid}/assignments/{aid}", response_model=OkResponse)
def unassign(mid: int, aid: int, cu: CurrentUser = Depends(require(PERM)), db: Session = Depends(get_db)):
    return learning.unassign(db, cu, mid, aid)


@router.get("/modules/{mid}/assessments")
def module_assessments(mid: int, cu: CurrentUser = Depends(require(PERM)), db: Session = Depends(get_db)):
    """Exams created for this module ("Create assessment"), newest first."""
    return service.module_assessments(db, cu, mid)


@router.get("/modules/{mid}/progress")
def module_progress(mid: int, cu: CurrentUser = Depends(require(PERM)), db: Session = Depends(get_db)):
    """Employee-wise and department-wise learning and assessment progress for the module."""
    return outcomes.module_progress(db, cu, mid)


@router.get("/modules/{mid}/learners")
def completion_overview(mid: int, q: str | None = None, department_id: int | None = None, status: str | None = None,
                        sort: str | None = None, page: int | None = Query(None, ge=1),
                        page_size: int | None = Query(None, ge=1),
                        cu: CurrentUser = Depends(require(PERM)), db: Session = Depends(get_db)):
    """Everyone the module is assigned to, with progress and verification; `summary` covers the whole audience.
    `status` = not_started | in_progress | completed | verified | awaiting_verification; `sort` = name | status |
    percent | completed | started | department. With `page` the envelope fields are added."""
    return learning.completion_overview(db, cu, mid, q, department_id, status, sort, page, page_size)


@router.post("/modules/{mid}/learners/{user_id}/verify")
def verify_progress(mid: int, user_id: int, body: VerifyIn, cu: CurrentUser = Depends(require(PERM)),
                    db: Session = Depends(get_db)):
    """approve=true confirms a completion; approve=false sends it back to in_progress with a note."""
    return learning.verify_progress(db, cu, mid, user_id, body)

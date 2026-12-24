"""People & Onboarding. Preparing people needs onboarding.manage; approving them (which creates accounts) onboarding.approve."""
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ...core.permissions import ensure_can_view_user
from ...utils import client_ip
from . import resumes, service
from .schemas import BulkEditIn, IdsIn, ReasonIn, RecordIn, RulesIn

router = APIRouter(tags=["onboarding"])
PREPARE, APPROVE = "onboarding.manage", "onboarding.approve"
MAX_FILES = 25


async def read_files(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    """The uploaded bytes, never more than one byte past the limit of each file."""
    if len(files) > MAX_FILES:
        raise HTTPException(422, f"Send at most {MAX_FILES} files at a time")
    return [(f.filename or "resume", await f.read(resumes.MAX_BYTES + 1)) for f in files]


def file_response(r, data: bytes) -> Response:
    return Response(data, media_type="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="{r.filename}"', "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@router.get("/onboarding/summary")
def summary(cu: CurrentUser = Depends(require(PREPARE, APPROVE)), db: Session = Depends(get_db)):
    return service.summary(db, cu)


@router.get("/onboarding/rules")
def get_rules(cu: CurrentUser = Depends(require(PREPARE, APPROVE, "settings.manage")), db: Session = Depends(get_db)):
    return service.rules_out(db)


@router.put("/onboarding/rules")
def put_rules(body: RulesIn, cu: CurrentUser = Depends(require("settings.manage")), db: Session = Depends(get_db)):
    return service.set_rules(db, cu, body)


@router.get("/onboarding/records")
def records(group: str | None = None, q: str | None = None, department_id: int | None = None, missing: bool = False,
            page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200),
            cu: CurrentUser = Depends(require(PREPARE, APPROVE)), db: Session = Depends(get_db)):
    """`group`: processing | review | approval | creating | failed | invited | complete | rejected, or one exact stage."""
    return service.list_records(db, cu, group, q, department_id, missing, page, page_size)


@router.post("/onboarding/records", status_code=201)
def create(body: RecordIn, cu: CurrentUser = Depends(require(PREPARE)), db: Session = Depends(get_db)):
    return service.create(db, cu, body)


@router.post("/onboarding/resumes")
async def upload(files: list[UploadFile] = File(...), record_id: int | None = Form(None), cu: CurrentUser = Depends(require(PREPARE)),
                 db: Session = Depends(get_db)):
    """One or more resumes. Answers per file: uploaded, duplicate or refused, with the reason."""
    return service.upload(db, cu, await read_files(files), record_id)


@router.post("/onboarding/import")
async def import_list(file: UploadFile = File(...), cu: CurrentUser = Depends(require(PREPARE)), db: Session = Depends(get_db)):
    """An employee list (CSV/XLSX): full_name, email, employee_code, department, designation, phone, manager_email, joining_date, resume_file."""
    raw = await file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(413, "The list can be at most 5 MB")
    return service.import_list(db, cu, file.filename or "list.csv", raw)


@router.get("/onboarding/import/template")
def import_template(cu: CurrentUser = Depends(require(PREPARE))):
    return Response(",".join(service.COLUMNS) + "\n", media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="onboarding-list.csv"'})


@router.post("/onboarding/bulk-edit")
def bulk_edit(body: BulkEditIn, cu: CurrentUser = Depends(require(PREPARE)), db: Session = Depends(get_db)):
    return service.bulk_edit(db, cu, body)


@router.post("/onboarding/submit")
def submit(body: IdsIn, cu: CurrentUser = Depends(require(PREPARE)), db: Session = Depends(get_db)):
    return service.submit(db, cu, body.ids)


@router.post("/onboarding/approve")
def approve(body: IdsIn, cu: CurrentUser = Depends(require(APPROVE)), db: Session = Depends(get_db)):
    return service.approve(db, cu, body.ids)


@router.get("/onboarding/records/{rid}")
def record(rid: int, cu: CurrentUser = Depends(require(PREPARE, APPROVE)), db: Session = Depends(get_db)):
    return service.one(db, cu, rid)


@router.put("/onboarding/records/{rid}")
def edit(rid: int, body: RecordIn, cu: CurrentUser = Depends(require(PREPARE)), db: Session = Depends(get_db)):
    return service.edit(db, cu, rid, body)


@router.delete("/onboarding/records/{rid}")
def delete(rid: int, cu: CurrentUser = Depends(require(PREPARE)), db: Session = Depends(get_db)):
    return service.delete(db, cu, rid)


@router.post("/onboarding/records/{rid}/read-again")
def read_again(rid: int, cu: CurrentUser = Depends(require(PREPARE)), db: Session = Depends(get_db)):
    return service.retry_reading(db, cu, rid)


@router.post("/onboarding/records/{rid}/link-existing")
def link_existing(rid: int, cu: CurrentUser = Depends(require(PREPARE)), db: Session = Depends(get_db)):
    return service.link_existing(db, cu, rid)


@router.post("/onboarding/records/{rid}/send-back")
def send_back(rid: int, body: ReasonIn, cu: CurrentUser = Depends(require(APPROVE)), db: Session = Depends(get_db)):
    return service.send_back(db, cu, rid, body.reason)


@router.post("/onboarding/records/{rid}/reject")
def reject(rid: int, body: ReasonIn, cu: CurrentUser = Depends(require(APPROVE)), db: Session = Depends(get_db)):
    return service.send_back(db, cu, rid, body.reason, reject=True)


@router.post("/onboarding/records/{rid}/create-account")
def create_account(rid: int, cu: CurrentUser = Depends(require(APPROVE)), db: Session = Depends(get_db)):
    return service.retry_account(db, cu, rid)


@router.post("/onboarding/records/{rid}/resend")
def resend(rid: int, request: Request, cu: CurrentUser = Depends(require(APPROVE)), db: Session = Depends(get_db)):
    return service.resend(db, cu, rid, client_ip(request))


def _resume(db: Session, cu: CurrentUser, rid: int):
    r = service.resume_of(db, service.get(db, cu, rid))
    if r is None:
        raise HTTPException(404, "This record has no resume")
    return r


@router.get("/onboarding/records/{rid}/resume")
def download(rid: int, cu: CurrentUser = Depends(require(PREPARE, APPROVE)), db: Session = Depends(get_db)):
    """The original file. Each download is recorded in the audit log."""
    r = _resume(db, cu, rid)
    return file_response(r, resumes.original(db, cu, r))


@router.post("/onboarding/records/{rid}/skills")
def add_skill(rid: int, body: resumes.SkillAddIn, cu: CurrentUser = Depends(require(PREPARE)), db: Session = Depends(get_db)):
    resumes.add_skill(db, cu, _resume(db, cu, rid), body)
    db.commit()
    return service.one(db, cu, rid)


@router.post("/onboarding/records/{rid}/skills/approve-clear")
def approve_clear(rid: int, cu: CurrentUser = Depends(require(PREPARE)), db: Session = Depends(get_db)):
    resumes.approve_clear(db, cu, _resume(db, cu, rid))
    db.commit()
    return service.one(db, cu, rid)


@router.put("/onboarding/records/{rid}/skills/{sid}")
def review_skill(rid: int, sid: int, body: resumes.SkillReviewIn, cu: CurrentUser = Depends(require(PREPARE)), db: Session = Depends(get_db)):
    resumes.review_skill(db, cu, _resume(db, cu, rid), sid, body)
    db.commit()
    return service.one(db, cu, rid)


@router.get("/my/skill-sources")
def my_skills(cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.skill_sources(db, cu.id)


@router.get("/employees/{user_id}/skill-sources")
def employee_skills(user_id: int, cu: CurrentUser = Depends(require("employees.view")), db: Session = Depends(get_db)):
    ensure_can_view_user(db, cu, user_id)
    return service.skill_sources(db, user_id, evidence=cu.has(PREPARE) or cu.has(APPROVE))

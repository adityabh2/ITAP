"""Security & exam integrity endpoints (docs/INTEGRITY_API_CONTRACT.md). Services commit their own work."""
from fastapi import APIRouter, Depends, Header, HTTPException, Response
from fastapi import status as http_status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ...services.audit import audit_request_context
from . import service
from .policy import IntegrityPolicy

router = APIRouter(tags=["integrity"], dependencies=[Depends(audit_request_context)])

VIEW = require("integrity.view")
MANAGE = require("integrity.manage")


class ForceSubmitIn(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


class ResolveIn(BaseModel):
    status: str
    note: str | None = Field(None, max_length=4000)


class AssignIn(BaseModel):
    reviewer_id: int | None


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


def require_all(*perms: str):
    def dep(cu: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not all(cu.has(p) for p in perms):
            raise HTTPException(http_status.HTTP_403_FORBIDDEN, "You do not have permission for this action")
        return cu
    dep.perms, dep.mode = perms, "all"
    return dep


@router.get("/security/overview")
def overview(start: str | None = None, end: str | None = None, department_id: int | None = None,
             event_type: str | None = None, severity: str | None = None, assessment_id: int | None = None,
             user_id: int | None = None, cu: CurrentUser = Depends(VIEW), db: Session = Depends(get_db)):
    return service.overview(db, cu, start, end, department_id, event_type, severity, assessment_id, user_id)


@router.get("/security/live")
def live(instance_id: int | None = None, department_id: int | None = None, mode: str | None = None,
         status: str | None = None, cu: CurrentUser = Depends(VIEW), db: Session = Depends(get_db)):
    return service.live(db, cu, instance_id, department_id, mode, status)


@router.post("/security/attempts/{attempt_id}/force-submit")
def force_submit(attempt_id: int, body: ForceSubmitIn, cu: CurrentUser = Depends(MANAGE),
                 db: Session = Depends(get_db)):
    reason = body.reason.strip()
    if len(reason) < 5:
        raise HTTPException(422, "A reason of at least 5 characters is required")
    return service.force_submit(db, cu, attempt_id, reason)


@router.get("/security/attempts/{attempt_id}/integrity")
def attempt_integrity(attempt_id: int, cu: CurrentUser = Depends(VIEW), db: Session = Depends(get_db)):
    return service.attempt_integrity(db, cu, attempt_id)


@router.get("/security/incidents")
def incidents(page: int | None = None, page_size: int | None = None, severity: str | None = None,
              status: str | None = None, event_type: str | None = None, department_id: int | None = None,
              assessment_id: int | None = None, user_id: int | None = None, assigned_to: str | None = None,
              start: str | None = None, end: str | None = None, q: str | None = None, stage: str | None = None,
              cu: CurrentUser = Depends(VIEW), db: Session = Depends(get_db)):
    return service.list_incidents(db, cu, page, page_size, severity, status, event_type, department_id,
                                  assessment_id, user_id, assigned_to, start, end, q, stage=stage)


@router.get("/security/incidents/{incident_id}")
def incident(incident_id: int, cu: CurrentUser = Depends(VIEW), db: Session = Depends(get_db)):
    return service.incident_detail(db, cu, incident_id)


@router.post("/security/incidents/{incident_id}/resolve")
def resolve(incident_id: int, body: ResolveIn, cu: CurrentUser = Depends(require("integrity.manage", "exams.review")),
            db: Session = Depends(get_db)):
    return service.resolve_incident(db, cu, incident_id, body.status, body.note)


@router.post("/security/incidents/{incident_id}/close")
def close(incident_id: int, cu: CurrentUser = Depends(require("integrity.manage", "exams.review")),
          db: Session = Depends(get_db)):
    """Resolved stage: close a reviewed incident once its follow-up is done (audited)."""
    return service.close_incident(db, cu, incident_id)


@router.post("/security/incidents/{incident_id}/assign")
def assign(incident_id: int, body: AssignIn, cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    return service.assign_incident(db, cu, incident_id, body.reviewer_id)


@router.post("/security/incidents/{incident_id}/notes", status_code=201)
def add_note(incident_id: int, body: NoteIn, cu: CurrentUser = Depends(require("integrity.manage", "exams.review")),
             db: Session = Depends(get_db)):
    return service.add_note(db, cu, incident_id, body.body)


@router.get("/security/reviewers")
def reviewers(cu: CurrentUser = Depends(MANAGE), db: Session = Depends(get_db)):
    return service.reviewers(db, cu)


@router.get("/security/review/cases")
def review_cases(status: str | None = None, page: int | None = None, page_size: int | None = None,
                 cu: CurrentUser = Depends(require("exams.review", "integrity.manage")), db: Session = Depends(get_db)):
    return service.review_cases(db, cu, status, page, page_size)


@router.get("/security/reports")
def reports(start: str | None = None, end: str | None = None, department_id: int | None = None,
            assessment_id: int | None = None, cu: CurrentUser = Depends(VIEW), db: Session = Depends(get_db)):
    return service.reports(db, cu, start, end, department_id, assessment_id)


@router.get("/security/evidence")
def evidence(page: int | None = None, page_size: int | None = None, kind: str | None = None,
             attempt_id: int | None = None, user_id: int | None = None, assessment_id: int | None = None,
             department_id: int | None = None, start: str | None = None, end: str | None = None,
             include_deleted: bool = False, cu: CurrentUser = Depends(require("evidence.view")),
             db: Session = Depends(get_db)):
    return service.list_evidence(db, cu, page, page_size, kind, attempt_id, user_id, assessment_id, department_id,
                                 start, end, include_deleted)


@router.post("/security/evidence/{kind}/{evidence_id}/link")
def evidence_link(kind: str, evidence_id: int, cu: CurrentUser = Depends(require("evidence.view")),
                  db: Session = Depends(get_db)):
    return service.evidence_link(db, cu, kind, evidence_id)


@router.get("/evidence/signed/{token}")
def signed_evidence(token: str, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    """No bearer needed: the signed token is the credential (60 s, bound to the user it was issued to)."""
    data, ctype = service.signed_evidence(db, token, authorization)
    return Response(data, media_type=ctype, headers={"Cache-Control": "no-store, private",
                                                     "Content-Disposition": "inline",
                                                     "X-Content-Type-Options": "nosniff"})


@router.get("/security/audit")
def audit_log(page: int | None = None, page_size: int | None = None, action: str | None = None,
              actor_id: int | None = None, entity_type: str | None = None, start: str | None = None,
              end: str | None = None, q: str | None = None, category: str | None = None,
              cu: CurrentUser = Depends(require("audit.view")), db: Session = Depends(get_db)):
    return service.audit_list(db, page, page_size, action, actor_id, entity_type, start, end, q, category)


@router.get("/security/policy/defaults")
def policy_defaults(cu: CurrentUser = Depends(VIEW)):
    return service.policy_defaults()


@router.get("/assessments/{assessment_id}/integrity-policy")
def get_policy(assessment_id: int, cu: CurrentUser = Depends(require("assessments.manage", "integrity.view")),
               db: Session = Depends(get_db)):
    return service.get_policy(db, assessment_id)


@router.put("/assessments/{assessment_id}/integrity-policy")
def put_policy(assessment_id: int, body: IntegrityPolicy,
               cu: CurrentUser = Depends(require_all("assessments.manage", "integrity.manage")),
               db: Session = Depends(get_db)):
    return service.put_policy(db, cu, assessment_id, body)

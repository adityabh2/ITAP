"""Proctoring: device check, events, snapshots/recordings, evidence access, event classification. Services commit."""
from fastapi import APIRouter, Depends, File, Form, Header, Request, Response, UploadFile
from sqlalchemy.orm import Session

from ...api.dependencies import CurrentUser, get_current_user, get_db, require
from ...utils import client_ip
from ...services.audit import audit_request_context
from . import service
from .schemas import ClassifyIn, DeviceCheckIn, HeartbeatIn, ProctorEventIn

router = APIRouter(tags=["proctoring"], dependencies=[Depends(audit_request_context)])


@router.post("/exams/{instance_id}/device-check")
def device_check(instance_id: int, body: DeviceCheckIn, request: Request, cu: CurrentUser = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    return service.device_check(db, cu, instance_id, body.camera_ok, body.microphone_ok, body.consent_given,
                                body.recording_consent, request.headers.get("user-agent"))


@router.post("/attempts/{attempt_id}/proctoring-events")
def proctoring_event(attempt_id: int, body: ProctorEventIn, x_exam_session: str | None = Header(None),
                     cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Requires the current exam session (X-Exam-Session); rate limited per attempt."""
    return service.report_event(db, cu, attempt_id, body.event_type, body.source, body.confidence, body.explanation,
                                body.details, body.duration_ms, x_exam_session)


@router.post("/attempts/{attempt_id}/heartbeat")
def heartbeat(attempt_id: int, body: HeartbeatIn, x_exam_session: str | None = Header(None),
              cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """The exam page of a proctored attempt says every few seconds that it is there and which devices are on."""
    return service.heartbeat(db, cu, attempt_id, body.camera, body.microphone, x_exam_session)


@router.get("/attempts/{attempt_id}/proctoring-events")
def attempt_incidents(attempt_id: int, cu: CurrentUser = Depends(require("exams.review", "evidence.view")),
                      db: Session = Depends(get_db)):
    """Reviewers only: every proctoring event of the attempt (type, time, duration, running count, severity, policy
    action, review status) with its audit history. Employees get 403."""
    return service.attempt_incidents(db, cu, attempt_id)


@router.post("/attempts/{attempt_id}/snapshots", status_code=201)
async def upload_snapshot(attempt_id: int, event_id: int | None = Form(None), capture_ok: bool = Form(True),
                          failure_reason: str | None = Form(None), file: UploadFile | None = File(None),
                          x_exam_session: str | None = Header(None),
                          cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    data = await file.read() if (capture_ok and file is not None) else None
    return service.save_snapshot(db, cu, attempt_id, event_id, capture_ok, failure_reason, data,
                                 file.content_type if file is not None else None, x_exam_session)


@router.post("/attempts/{attempt_id}/recordings", status_code=201)
async def upload_recording(attempt_id: int, chunk_no: int = Form(...), file: UploadFile = File(...),
                           cu: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.save_recording(db, cu, attempt_id, chunk_no, await file.read())


@router.get("/evidence/snapshots/{snap_id}")
def view_snapshot(snap_id: int, request: Request, cu: CurrentUser = Depends(require("evidence.view")),
                  db: Session = Depends(get_db)):
    data, content_type = service.snapshot_bytes(db, cu, snap_id, client_ip(request))
    return Response(data, media_type=content_type, headers={"Cache-Control": "no-store", "Content-Disposition": "inline"})


@router.get("/evidence/recordings/{rec_id}")
def view_recording(rec_id: int, request: Request, cu: CurrentUser = Depends(require("evidence.view")),
                   db: Session = Depends(get_db)):
    data = service.recording_bytes(db, cu, rec_id, client_ip(request))
    return Response(data, media_type="video/webm", headers={"Cache-Control": "no-store"})


@router.post("/proctoring-events/{event_id}/classify")
def classify_event(event_id: int, body: ClassifyIn, cu: CurrentUser = Depends(require("exams.review")),
                   db: Session = Depends(get_db)):
    return service.classify_event(db, cu, event_id, body.review_status)

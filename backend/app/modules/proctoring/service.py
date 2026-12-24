"""Proctored-mode safeguards: device check and consent, violation events and the escalation policy, webcam
snapshots and optional recordings (stored encrypted via integrations.storage), audited evidence access and
reviewer classification of events.

Hardening: candidate endpoints (events, snapshots) need the current exam session (X-Exam-Session: 409
session_superseded / 401 session_expired) and are rate limited per attempt (429 + Retry-After). Server security events
(modules.integrity.events) are never accepted from the browser and never count towards the warning policy. Every
recorded event recomputes the attempt's integrity status and risk score (modules.integrity.engine).

Transactions: endpoint functions commit; `record_proctoring_event` commits (it locks the attempt and may submit it).
"""
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core import clock
from ...core.security import CurrentUser
from ...integrations.storage import evidence as storage
from ...models import (AssessmentAssignment, AssessmentInstance, AssessmentVersion, Attempt, AuditLog, OrganizationSettings,
                       ProctoringEvent, ProctoringRecording, ProctoringSession, ProctoringSnapshot, ReviewQueueItem)
from ...services.audit import audit
from ...utils import get_or_404, row
from ..evaluation.service import queue_review, scope_check
from ..examinations.service import (check_exam_session, ensure_closed_if_expired, lock_attempt, merged_settings,
                                    own_attempt, rate_limit, submit_attempt)
from ..integrity.engine import recompute
from ..integrity.events import SERVER_EVENTS, record_server_event, record_unauthorized

CONSENT_VERSION = "2026-12"  # notice now names the on-device person, phone and speech indicators

# Violation events: (policy key whose warning steps apply, severity). A single event is only ever a *possible*
# violation for human review, never proof of misconduct.
VIOLATIONS: dict[str, tuple[str | None, str]] = {
    "tab_switch": ("tab_switch", "medium"), "tab_hidden": ("tab_switch", "medium"),
    "visibility_hidden": ("tab_switch", "medium"), "window_blur": ("window_blur", "low"),
    "fullscreen_exit": ("fullscreen_exit", "medium"), "camera_lost": ("camera_lost", "high"),
    "microphone_lost": ("microphone_lost", "high"), "network_lost": (None, "low"),
    "permission_revoked": ("permission_revoked", "high"), "page_reload": (None, "low"), "page_close": (None, "low"),
    "back_navigation": (None, "low"), "multiple_sessions": ("multiple_sessions", "high"),
    "copy_attempt": (None, "low"), "paste_attempt": (None, "low"), "cut_attempt": (None, "low"),
    "right_click": (None, "low"), "shortcut_blocked": (None, "low"), "text_drag": (None, "low"),
    "face_not_visible": (None, "medium"), "multiple_faces": (None, "high"), "camera_obstructed": (None, "medium"),
    "face_visibility_changed": (None, "low"), "prolonged_absence": (None, "medium"), "audio_event": (None, "low"),
    # On-device detector indicators (camera: another person / a phone; microphone: sustained speech). No policy key:
    # they are recorded and queued for a human, never counted towards warnings or auto-submit.
    "multiple_people": (None, "high"), "phone_detected": (None, "high"), "voice_detected": (None, "medium"),
}
# Detector indicators are always source "ai" (a client cannot relabel them to reach the policy), always request a
# snapshot and each type raises at most one open review item per attempt.
AI_INDICATORS = {"multiple_faces", "multiple_people", "phone_detected", "voice_detected"}
AI_SNAPSHOT_MIN_INTERVAL = 5  # seconds; an indicator's snapshot is not held back by a recent tab-switch snapshot
# Informational, logged-only events: stored for the reviewer, never a violation, never queued.
INFO_EVENTS = {"detector_unavailable": "info"}
# Recovery / return events -> the loss events they close. They are stored (with the measured duration of the
# interruption) but never counted as violations.
RECOVERIES: dict[str, tuple[str, ...]] = {
    "tab_visible": ("tab_hidden", "tab_switch", "visibility_hidden"), "window_focus": ("window_blur",),
    "fullscreen_enter": ("fullscreen_exit",), "camera_restored": ("camera_lost",),
    "microphone_restored": ("microphone_lost",), "network_restored": ("network_lost",),
}
GRACE_EVENTS = {"camera_lost": "camera", "microphone_lost": "microphone"}  # security.grace_seconds keys
ALLOWED_EVENTS = (set(VIOLATIONS) | set(RECOVERIES) | set(INFO_EVENTS)) - set(SERVER_EVENTS)  # browser-reportable
PENDING = "grace"  # action of a camera/microphone loss still inside its grace period


MAGIC = {"image/jpeg": (bytes([0xFF, 0xD8, 0xFF]),),
         "image/png": (bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]),)}


def image_matches(data: bytes, content_type: str) -> bool:
    """Magic-byte check so evidence files are what they claim to be."""
    if content_type == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return any(data.startswith(m) for m in MAGIC.get(content_type, ()))


def _retention(db: Session) -> timedelta:
    org = db.scalar(select(OrganizationSettings))
    return timedelta(days=org.evidence_retention_days if org else 90)


def _policy_action(attempt: Attempt, sec: dict, key: str | None, source: str) -> tuple[str, int]:
    """Count one violation under `key` and return (action, running count). `submit` only when the assessment
    explicitly enables auto_submit; otherwise the strongest action is a final warning plus human review."""
    counts = dict(attempt.warnings or {})
    ckey = key or "_logged"
    counts[ckey] = counts.get(ckey, 0) + 1
    attempt.warnings = counts
    n = counts[ckey]
    steps = sec["policy"].get(key) if key else None
    action = "logged"
    if steps and source != "ai":  # AI findings never trigger automatic sanctions
        action = steps[min(n, len(steps)) - 1]
    if key == "tab_switch" and sec.get("max_tab_switches") and n > int(sec["max_tab_switches"]) and source != "ai":
        action = "submit"
    if action == "log":
        action = "logged"
    if action == "submit" and not sec.get("auto_submit"):
        action = "final_warn"
    return action, n


def _expire_grace(db: Session, attempt: Attempt, sec: dict) -> str | None:
    """Camera/microphone losses not restored within their grace period become counted violations now.
    Returns the strongest action applied (or None)."""
    grace = sec.get("grace_seconds") or {}
    worst = None
    for ev in db.scalars(select(ProctoringEvent).where(ProctoringEvent.attempt_id == attempt.id,
                                                       ProctoringEvent.action_taken == PENDING)):
        limit = int(grace.get(GRACE_EVENTS.get(ev.event_type, ""), 0) or 0)
        if (clock.now() - clock.aware(ev.at)).total_seconds() > limit:
            key = VIOLATIONS[ev.event_type][0]
            ev.action_taken, ev.occurrence = _policy_action(attempt, sec, key, ev.source)
            ev.details = {**(ev.details or {}), "grace_expired": True}
            _interruption_review(db, attempt, sec, ev)
            worst = "submit" if "submit" in (worst, ev.action_taken) else (worst or ev.action_taken)
    return worst


def _interruption_review(db: Session, attempt: Attempt, sec: dict, ev: ProctoringEvent) -> None:
    """Integrity policy camera/microphone_interruption = "review": a counted loss goes to human review."""
    device = GRACE_EVENTS.get(ev.event_type)
    if device and sec.get(f"{device}_interruption") == "review" and ev.action_taken not in (PENDING, "within_grace"):
        queue_review(db, "proctoring_flag", attempt.id,
                     f"{device.capitalize()} interruption not restored within the grace period. Possible policy "
                     "violation for human review; not proof of misconduct.")


def _required_devices(sec: dict) -> dict:
    return {d: v for d, v in DEVICE_EVENTS.items() if sec.get(f"require_{d}", True)}


DEVICE_EVENTS = {"camera": ("camera_lost", "camera_restored"), "microphone": ("microphone_lost", "microphone_restored")}


def devices_off(db: Session, attempt: Attempt) -> list[str]:
    """Devices ("camera", "microphone") whose latest browser report is a loss older than the assessment's grace
    period. A proctored attempt needs both on for the whole exam; answers are refused while one is off.
    Permission revoked from the browser counts as a camera loss until the camera is reported restored."""
    if attempt.mode != "proctored":
        return []
    sec = merged_settings(attempt.settings).get("security") or {}
    grace = sec.get("grace_seconds") or {}
    off = []
    for device, (lost, restored) in _required_devices(sec).items():
        kinds = (lost, restored, "permission_revoked") if device == "camera" else (lost, restored)
        last = db.scalar(select(ProctoringEvent).where(ProctoringEvent.attempt_id == attempt.id,
                                                       ProctoringEvent.event_type.in_(kinds))
                         .order_by(ProctoringEvent.at.desc(), ProctoringEvent.id.desc()).limit(1))
        if last is None or last.event_type == restored:
            continue
        limit = int(grace.get(device, 0) or 0)
        if (clock.now() - clock.aware(last.at)).total_seconds() > limit:
            off.append(device)
    return off


FULLSCREEN_GRACE = 10  # seconds between leaving and answers being refused


def left_fullscreen(db: Session, attempt: Attempt) -> bool:
    """Did the exam page leave fullscreen and not come back? Only for examinations that ask for it."""
    sec = merged_settings(attempt.settings).get("security") or {}
    if attempt.mode != "proctored" or not sec.get("require_fullscreen"):
        return False
    last = db.scalar(select(ProctoringEvent).where(ProctoringEvent.attempt_id == attempt.id, ProctoringEvent.event_type.in_(("fullscreen_exit", "fullscreen_enter")))
                     .order_by(ProctoringEvent.id.desc()).limit(1))
    return last is not None and last.event_type == "fullscreen_exit" and (clock.now() - clock.aware(last.at)).total_seconds() > FULLSCREEN_GRACE


def record_proctoring_event(db: Session, attempt: Attempt, event_type: str, source: str = "browser",
                            confidence: float | None = None, explanation: str | None = None,
                            details: dict | None = None, duration_ms: int | None = None) -> dict:
    if attempt.mode != "proctored":
        raise HTTPException(400, "Proctoring is not active for normal assessments")
    attempt = lock_attempt(db, attempt.id)
    if attempt.status != "in_progress":
        db.commit()
        return {"action": "none", "status": attempt.status, "snapshot": False}
    settings = merged_settings(attempt.settings)
    sec = settings["security"]
    now = clock.now()
    details = dict(details or {})
    if event_type in AI_INDICATORS or event_type in INFO_EVENTS:
        source = "ai"
    expired_action = _expire_grace(db, attempt, sec)

    if event_type in INFO_EVENTS:
        action, severity = "logged", INFO_EVENTS[event_type]
        n = (db.scalar(select(func.count()).select_from(ProctoringEvent).where(
            ProctoringEvent.attempt_id == attempt.id, ProctoringEvent.event_type == event_type)) or 0) + 1
    elif event_type in RECOVERIES:
        loss = db.scalar(select(ProctoringEvent).where(
            ProctoringEvent.attempt_id == attempt.id, ProctoringEvent.event_type.in_(RECOVERIES[event_type]),
            ProctoringEvent.recovered_at.is_(None)).order_by(ProctoringEvent.at.desc(), ProctoringEvent.id.desc()))
        action, severity = "logged", "info"
        if loss is not None:
            measured = int((now - clock.aware(loss.at)).total_seconds() * 1000)
            loss.recovered_at, loss.duration_ms = now, duration_ms if duration_ms is not None else measured
            if loss.action_taken == PENDING:  # restored within the grace period: not a violation
                loss.action_taken = "within_grace"
            details["recovers_event_id"] = loss.id
            duration_ms = loss.duration_ms
        n = (db.scalar(select(func.count()).select_from(ProctoringEvent).where(
            ProctoringEvent.attempt_id == attempt.id, ProctoringEvent.event_type == event_type)) or 0) + 1
    else:
        key, severity = VIOLATIONS[event_type]
        grace = int((sec.get("grace_seconds") or {}).get(GRACE_EVENTS.get(event_type, ""), 0) or 0)
        if event_type in GRACE_EVENTS and grace > 0 and source != "ai":
            action = PENDING
            n = (attempt.warnings or {}).get(key, 0)
        else:
            action, n = _policy_action(attempt, sec, key, source)
    ev = ProctoringEvent(attempt_id=attempt.id, user_id=attempt.user_id, instance_id=attempt.instance_id,
                         event_type=event_type, occurrence=n, action_taken=action,
                         source=source, ai_confidence=confidence, explanation=explanation, details=details,
                         at=now, severity=severity, duration_ms=duration_ms)
    db.add(ev)
    db.flush()
    _interruption_review(db, attempt, sec, ev)
    want_snapshot = False
    if sec.get("snapshots_enabled", True) and (event_type in AI_INDICATORS or event_type in sec.get("snapshot_events", [])):
        min_gap = int(sec.get("snapshot_min_interval_seconds", 10))
        if event_type in AI_INDICATORS:
            min_gap = min(min_gap, AI_SNAPSHOT_MIN_INTERVAL)
        last = db.scalar(select(func.max(ProctoringSnapshot.at)).where(ProctoringSnapshot.attempt_id == attempt.id))
        want_snapshot = last is None or (now - clock.aware(last)).total_seconds() >= min_gap
    if source == "ai" and event_type not in INFO_EVENTS:
        tag = f"AI flag: {event_type} "
        open_item = db.scalar(select(ReviewQueueItem).where(
            ReviewQueueItem.attempt_id == attempt.id, ReviewQueueItem.item_type == "ai_flag",
            ReviewQueueItem.status == "open").limit(1))
        # One open review entry per attempt and indicator type: a condition that continues adds events (with
        # snapshots) to the attempt's timeline, not more queue text.
        if open_item is None or tag not in (open_item.summary or ""):
            dur = f", {round(duration_ms / 1000)} s" if duration_ms else ""
            queue_review(db, "ai_flag", attempt.id,
                         f"{tag}(confidence {confidence if confidence is not None else 'n/a'}{dur}). "
                         f"{explanation or ''} AI indicator; requires human review, not proof of misconduct.",
                         priority="high" if severity == "high" else "normal")
    elif action == "final_warn" and not db.scalar(select(ReviewQueueItem.id).where(
            ReviewQueueItem.attempt_id == attempt.id, ReviewQueueItem.item_type == "proctoring_flag",
            ReviewQueueItem.status == "open").limit(1)):
        queue_review(db, "proctoring_flag", attempt.id,
                     f"Final warning after {n} x {event_type.replace('_', ' ')}. Possible policy violation for human "
                     "review; not proof of misconduct.")
    recompute(db, attempt)
    db.commit()
    if "submit" in (action, expired_action):
        _auto_submit(db, attempt.id, f"{n} x {event_type}")
        action = "submit"
    return {"action": action, "occurrence": n, "event_id": ev.id, "severity": severity, "duration_ms": duration_ms,
            "snapshot": want_snapshot, "status": "submitted" if action == "submit" else "in_progress"}


def _auto_submit(db: Session, attempt_id: int, what: str) -> None:
    """Auto-submit under the assessment's policy: always audited, always queued for a human (never silent)."""
    submit_attempt(db, attempt_id, "violation", actor_id=None)
    queue_review(db, "auto_termination", attempt_id,
                 f"Attempt automatically submitted under the assessment's auto-submit policy after {what} events. "
                 "Possible violation for human review; not proof of misconduct.", priority="high")
    recompute(db, attempt_id)
    db.commit()


def _scope_check(db: Session, cu: CurrentUser, att: Attempt, target: str, target_id) -> None:
    """Existing reviewer scope rule (403), recording an unauthorized_access server event when refused."""
    try:
        scope_check(db, cu, att.user_id, att.id)
    except HTTPException:
        record_unauthorized(db, cu.id, target, target_id)
        raise


def attempt_incidents(db: Session, cu: CurrentUser, attempt_id: int) -> dict:
    """Reviewer view of one attempt's proctoring events with their audit history (classification decisions)."""
    att = get_or_404(db, Attempt, attempt_id, "Attempt")
    _scope_check(db, cu, att, "attempt", att.id)
    events = list(db.scalars(select(ProctoringEvent).where(ProctoringEvent.attempt_id == att.id)
                             .order_by(ProctoringEvent.at, ProctoringEvent.id)))
    history: dict[str, list] = {}
    if events:
        for log in db.scalars(select(AuditLog).where(AuditLog.entity_type == "proctoring_event",
                                                     AuditLog.entity_id.in_([str(e.id) for e in events]))
                              .order_by(AuditLog.at, AuditLog.id)):
            history.setdefault(log.entity_id, []).append(
                {"action": log.action, "actor_id": log.actor_id, "old": log.old_values, "new": log.new_values,
                 "at": clock.aware(log.at).isoformat()})
    counts: dict[str, int] = {}
    for e in events:
        if e.event_type in VIOLATIONS and e.action_taken not in (PENDING, "within_grace"):
            counts[e.event_type] = counts.get(e.event_type, 0) + 1
    return {"attempt_id": att.id, "mode": att.mode, "status": att.status, "violation_counts": counts,
            "note": "Events are possible policy violations for human review; none is proof of misconduct.",
            "events": [{**row(e), "is_recovery": e.event_type in RECOVERIES, "history": history.get(str(e.id), [])}
                       for e in events]}


# --------------------------------------------------------------------------- candidate endpoints

def device_check(db: Session, cu: CurrentUser, instance_id: int, camera_ok: bool, microphone_ok: bool,
                 consent_given: bool, recording_consent: bool, user_agent: str | None) -> dict:
    from ..examinations.service import instance_published
    inst = get_or_404(db, AssessmentInstance, instance_id, "Assessment")
    if not instance_published(inst):
        raise HTTPException(403, "This assessment is not assigned to you")
    v = db.get(AssessmentVersion, inst.version_id)
    if v.mode != "proctored":
        raise HTTPException(400, "Normal assessments never use camera or microphone")
    if not db.scalar(select(AssessmentAssignment.id).where(AssessmentAssignment.instance_id == instance_id,
                                                           AssessmentAssignment.user_id == cu.id)):
        raise HTTPException(403, "This assessment is not assigned to you")
    sec = merged_settings(v.settings)["security"]
    need_cam, need_mic = bool(sec.get("require_camera", True)), bool(sec.get("require_microphone", True))
    if (need_cam and not camera_ok) or (need_mic and not microphone_ok):
        names = " and ".join(n for n, need in (("camera", need_cam), ("microphone", need_mic)) if need)
        raise HTTPException(412, f"Your {names} must be working to start this proctored exam")
    if not consent_given:
        raise HTTPException(412, "Consent is required for a proctored exam")
    ps = ProctoringSession(user_id=cu.id, instance_id=instance_id, camera_ok=True, microphone_ok=True,
                           consent_given=True, recording_consent=recording_consent,
                           consent_text_version=CONSENT_VERSION, checked_at=clock.now(),
                           user_agent=(user_agent or "")[:500])
    db.add(ps)
    db.flush()
    audit(db, cu.id, "proctoring.consent", "proctoring_session", ps.id,
          new={"instance_id": instance_id, "recording_consent": recording_consent, "version": CONSENT_VERSION})
    db.commit()
    return {"ok": True, "valid_for_minutes": 15}


def report_event(db: Session, cu: CurrentUser, attempt_id: int, event_type: str, source: str,
                 confidence: float | None, explanation: str | None, details: dict,
                 duration_ms: int | None = None, token: str | None = None) -> dict:
    att = own_attempt(db, cu, attempt_id)
    if event_type not in ALLOWED_EVENTS:
        raise HTTPException(422, "Unknown event type")
    if source not in ("browser", "ai", "device"):
        raise HTTPException(422, "Unknown source")
    # A closed attempt (submitted, expired or terminated) takes no further events: nothing is recorded, nothing
    # counts towards the policy. The answer stays 200 so a late page_close beacon from the browser is harmless.
    if ensure_closed_if_expired(db, att) or att.status != "in_progress":
        return {"action": "none", "status": att.status, "snapshot": False, "recorded": False}
    if att.mode != "proctored":
        raise HTTPException(400, "Proctoring is not active for normal assessments")
    check_exam_session(db, att, token)
    rate_limit(db, "event", att)
    return record_proctoring_event(db, att, event_type, source, confidence, explanation, details, duration_ms)


HEARTBEAT_LIMIT = 90  # seconds without a report; browsers wake a page in the background at least once a minute


def heartbeat(db: Session, cu: CurrentUser, attempt_id: int, camera: bool, microphone: bool, token: str | None = None) -> dict:
    """Note that the page is alive. A device it says is off, without having reported the loss, becomes that loss now."""
    att = own_attempt(db, cu, attempt_id)
    if ensure_closed_if_expired(db, att) or att.status != "in_progress":
        return {"action": "none", "status": att.status}
    if att.mode != "proctored":
        raise HTTPException(400, "Proctoring is not active for normal assessments")
    check_exam_session(db, att, token)
    att.heartbeat_at = clock.now()
    db.commit()
    out = {"action": "none", "status": att.status}
    for device, (lost, restored) in _required_devices(merged_settings(att.settings)["security"]).items():
        if {"camera": camera, "microphone": microphone}[device]:
            continue
        last = db.scalar(select(ProctoringEvent.event_type).where(ProctoringEvent.attempt_id == att.id, ProctoringEvent.event_type.in_((lost, restored)))
                         .order_by(ProctoringEvent.id.desc()).limit(1))
        if last != lost:
            r = record_proctoring_event(db, att, lost, "device", None, None, {"via": "heartbeat"}, None)
            out = {"action": r["action"], "status": r["status"]}
            if r["status"] != "in_progress":
                break
    return out


def sweep_heartbeats(db: Session) -> int:
    """Worker job: a proctored exam page that went silent is recorded once and sent to a reviewer. A lost connection
    looks the same as a page that was stopped on purpose, so this never warns, pauses or ends an examination."""
    limit = clock.now() - timedelta(seconds=HEARTBEAT_LIMIT)
    silent = db.scalars(select(Attempt).where(Attempt.status == "in_progress", Attempt.mode == "proctored", Attempt.deadline_at > clock.now(),
                                              Attempt.heartbeat_at < limit).limit(500))
    n = 0
    for att in list(silent):
        seen = clock.aware(att.heartbeat_at).isoformat()
        if any((d or {}).get("last_seen") == seen for d in db.scalars(select(ProctoringEvent.details).where(
                ProctoringEvent.attempt_id == att.id, ProctoringEvent.event_type == "heartbeat_lost"))):
            continue
        record_server_event(db, "heartbeat_lost", attempt=att, details={"last_seen": seen}, dedupe_key=seen, commit=False)
        queue_review(db, "proctoring_flag", att.id, "The exam page stopped reporting its camera and microphone. This can be a lost connection. "
                     "Possible policy violation for human review; not proof of misconduct.")
        db.commit()
        n += 1
    return n


def save_snapshot(db: Session, cu: CurrentUser, attempt_id: int, event_id: int | None, capture_ok: bool,
                  failure_reason: str | None, data: bytes | None, content_type: str | None,
                  token: str | None = None) -> dict:
    att = own_attempt(db, cu, attempt_id)
    if att.mode != "proctored":
        raise HTTPException(400, "Snapshots are only used in proctored assessments")
    if ensure_closed_if_expired(db, att) or att.status != "in_progress":
        raise HTTPException(409, "The attempt is closed; no further evidence is accepted")
    check_exam_session(db, att, token)
    if event_id is not None and not db.scalar(select(ProctoringEvent.id).where(ProctoringEvent.id == event_id,
                                                                               ProctoringEvent.attempt_id == att.id)):
        raise HTTPException(422, "That event does not belong to this attempt")
    snap = ProctoringSnapshot(attempt_id=att.id, event_id=event_id, capture_ok=False, at=clock.now(),
                              delete_after=clock.now() + _retention(db))
    if capture_ok and data is not None:
        if len(data) > storage.MAX_SNAPSHOT_BYTES:
            snap.failure_reason = "Image too large"
        elif content_type not in ("image/jpeg", "image/png", "image/webp"):
            snap.failure_reason = "Unsupported image type"
        elif not image_matches(data, content_type):
            raise HTTPException(422, "The file content does not match the declared image type")
        else:
            snap.storage_key = storage.put(f"snapshots/{att.id}", data)
            snap.capture_ok, snap.content_type, snap.size_bytes = True, content_type, len(data)
    else:
        snap.failure_reason = (failure_reason or "Capture failed in browser")[:500]
    db.add(snap)
    db.flush()
    if event_id is not None and snap.capture_ok:
        ev = db.get(ProctoringEvent, event_id)
        if ev is not None and ev.evidence_snapshot_id is None:
            ev.evidence_snapshot_id = snap.id
    db.commit()
    return {"id": snap.id, "capture_ok": snap.capture_ok, "failure_reason": snap.failure_reason}


def save_recording(db: Session, cu: CurrentUser, attempt_id: int, chunk_no: int, data: bytes) -> dict:
    """Continuous audio/video recording is not used: proctoring relies on events and event-triggered snapshots."""
    own_attempt(db, cu, attempt_id)
    raise HTTPException(410, "Continuous recording is disabled; proctoring uses events and snapshots only")


# --------------------------------------------------------------------------- reviewer endpoints

def snapshot_bytes(db: Session, cu: CurrentUser, snap_id: int, ip: str | None) -> tuple[bytes, str]:
    snap = get_or_404(db, ProctoringSnapshot, snap_id, "Snapshot")
    att = db.get(Attempt, snap.attempt_id)
    _scope_check(db, cu, att, "snapshot", snap.id)
    if not snap.capture_ok or not snap.storage_key or snap.deleted_at:
        raise HTTPException(404, "No image is stored for this snapshot")
    audit(db, cu.id, "evidence.access", "proctoring_snapshot", snap.id, ip=ip)
    db.commit()
    return storage.get(snap.storage_key), snap.content_type or "image/jpeg"


def recording_bytes(db: Session, cu: CurrentUser, rec_id: int, ip: str | None) -> bytes:
    rec = get_or_404(db, ProctoringRecording, rec_id, "Recording")
    att = db.get(Attempt, rec.attempt_id)
    _scope_check(db, cu, att, "recording", rec.id)
    if rec.deleted_at:
        raise HTTPException(404, "Recording deleted under the retention policy")
    audit(db, cu.id, "evidence.access", "proctoring_recording", rec.id, ip=ip)
    db.commit()
    return storage.get(rec.storage_key)


def classify_event(db: Session, cu: CurrentUser, event_id: int, review_status: str) -> dict:
    if review_status not in ("false_positive", "technical_issue", "confirmed", "pending"):
        raise HTTPException(422, "Invalid status")
    ev = get_or_404(db, ProctoringEvent, event_id, "Event")
    att = db.get(Attempt, ev.attempt_id) if ev.attempt_id else None
    if att is None:
        raise HTTPException(404, "Event not found")
    _scope_check(db, cu, att, "proctoring_event", ev.id)
    old = ev.review_status
    ev.review_status = review_status
    if review_status == "pending":
        ev.resolved_by = ev.resolved_at = None
    else:
        ev.resolved_by, ev.resolved_at = cu.id, clock.now()
    audit(db, cu.id, "proctoring.classify", "proctoring_event", ev.id, {"review_status": old}, {"review_status": review_status})
    recompute(db, att)
    db.commit()
    return row(ev)


def purge_expired_evidence(db: Session) -> int:
    """Worker job: delete evidence files past their retention date (rows are kept, marked deleted)."""
    now = clock.now()
    n = 0
    for model in (ProctoringSnapshot, ProctoringRecording):
        for item in db.scalars(select(model).where(model.delete_after <= now, model.deleted_at.is_(None)).limit(200)):
            if item.storage_key:
                storage.delete(item.storage_key)
            item.deleted_at = now
            n += 1
    if n:
        audit(db, None, "evidence.retention_purge", "proctoring_evidence", None, new={"deleted": n})
    db.commit()
    return n


def sweep_device_grace(db: Session) -> int:
    """Worker job: a camera/microphone loss still pending after its grace period (the browser never reported the
    device restored, e.g. it crashed or went offline) gets the attempt's frozen policy applied now, exactly as the
    next event would have applied it. Idempotent (an applied loss is no longer pending); each attempt is row-locked.
    An auto-submit is audited and queued for review like any other (never a silent completion)."""
    ids = list(db.scalars(select(ProctoringEvent.attempt_id).join(Attempt, Attempt.id == ProctoringEvent.attempt_id)
                          .where(ProctoringEvent.action_taken == PENDING, Attempt.status == "in_progress")
                          .distinct().limit(500)))
    n = 0
    for aid in ids:
        attempt = lock_attempt(db, aid)
        if attempt.status != "in_progress":
            db.commit()
            continue
        if clock.now() >= clock.aware(attempt.deadline_at):
            db.commit()
            ensure_closed_if_expired(db, attempt)
            continue
        sec = merged_settings(attempt.settings)["security"]
        worst = _expire_grace(db, attempt, sec)
        if worst is None:
            db.commit()
            continue
        n += 1
        if worst == "final_warn" and not db.scalar(select(ReviewQueueItem.id).where(
                ReviewQueueItem.attempt_id == attempt.id, ReviewQueueItem.item_type == "proctoring_flag",
                ReviewQueueItem.status == "open").limit(1)):
            queue_review(db, "proctoring_flag", attempt.id,
                         "Final warning: a camera/microphone loss was not restored within the grace period. Possible "
                         "policy violation for human review; not proof of misconduct.")
        audit(db, None, "proctoring.grace_expired", "attempt", attempt.id, new={"action": worst})
        recompute(db, attempt)
        db.commit()
        if worst == "submit":
            _auto_submit(db, attempt.id, "unrestored device loss")
    return n

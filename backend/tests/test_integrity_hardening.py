"""Exam API hardening (docs/INTEGRITY_API_CONTRACT.md): hashed exam sessions with idle expiry, X-Exam-Session on
proctoring endpoints, answer `seq` replay protection, per-attempt rate limits, server security events (never a
sanction) and the device grace sweep job."""
import hashlib
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.core.rate_limit import exam_limiter
from app.models import Attempt, AttemptAnswer, AuditLog, ProctoringEvent, ReviewQueueItem
from app.modules.proctoring.service import sweep_heartbeats
from app.workers import jobs

from .conftest import ist

JPEG = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + b"0" * 64


@pytest.fixture(autouse=True)
def _limiter():
    exam_limiter.reset()
    yield
    exam_limiter.reset()


def _hdr(tok):
    return {"X-Exam-Session": tok}


def _exam(f, admin, emp, mode="proctored", duration=90, **settings):
    clock.set_now(ist(2026, 12, 7, 9, 0))
    qids = [f.question(admin, f"H q {emp.id}-{i}", ["A", "B"], [0])["id"] for i in range(3)]
    a = f.assessment(admin, qids, [emp.id], mode=mode, duration_minutes=duration, **settings)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 120)
    clock.set_now(ist(2026, 12, 7, 10, 1))
    if mode == "proctored":
        f.api("POST", f"/exams/{inst['id']}/device-check", emp, 200,
              json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
    return f.api("POST", f"/exams/{inst['id']}/start", emp, 200).json(), inst


def _server_events(db, aid, t):
    db.expire_all()
    return list(db.scalars(select(ProctoringEvent).where(ProctoringEvent.attempt_id == aid,
                                                         ProctoringEvent.event_type == t)))


def _answer(st, i=0, opt=0):
    q = st["questions"][i]
    return {"attempt_question_id": q["id"], "selected_option_ids": [q["options"][opt]["id"]]}


def test_session_token_is_stored_hashed(f, admin, db):
    emp = f.user("h1@test.local")
    st, _ = _exam(f, admin, emp, mode="normal")
    att = db.get(Attempt, st["attempt"]["id"])
    assert att.session_token == hashlib.sha256(st["session_token"].encode()).hexdigest()
    assert st["session_token"] not in str(f.api("GET", f"/attempts/{att.id}", emp, 200).json())
    f.api("PUT", f"/attempts/{att.id}/answers", emp, 200, headers=_hdr(st["session_token"]), json=_answer(st))
    # The stored hash itself is not a valid session.
    f.api("PUT", f"/attempts/{att.id}/answers", emp, 409, headers=_hdr(att.session_token), json=_answer(st))


def test_proctoring_endpoints_need_the_session_header(f, admin, db):
    emp = f.user("h2@test.local")
    st, _ = _exam(f, admin, emp)
    aid, tok = st["attempt"]["id"], st["session_token"]
    r = f.api("POST", f"/attempts/{aid}/proctoring-events", emp, 409, json={"event_type": "tab_switch"}).json()
    assert r["code"] == "session_superseded"
    f.api("POST", f"/attempts/{aid}/snapshots", emp, 409, data={"capture_ok": "true"},
          files={"file": ("s.jpg", JPEG, "image/jpeg")})
    assert _server_events(db, aid, "session_superseded") == []  # nothing presented: nothing superseded
    f.api("POST", f"/attempts/{aid}/proctoring-events", emp, 409, json={"event_type": "tab_switch"},
          headers=_hdr("0" * 32))
    assert len(_server_events(db, aid, "session_superseded")) == 1
    ok = f.api("POST", f"/attempts/{aid}/proctoring-events", emp, 200, json={"event_type": "tab_switch"},
               headers=_hdr(tok)).json()
    f.api("POST", f"/attempts/{aid}/snapshots", emp, 201, headers=_hdr(tok),
          data={"capture_ok": "true", "event_id": str(ok["event_id"])}, files={"file": ("s.jpg", JPEG, "image/jpeg")})
    # Server events are not reportable by the browser.
    f.api("POST", f"/attempts/{aid}/proctoring-events", emp, 422, json={"event_type": "multiple_sessions"},
          headers=_hdr(tok))
    f.api("POST", f"/attempts/{aid}/proctoring-events", emp, 422, json={"event_type": "unauthorized_access"},
          headers=_hdr(tok))


def test_idle_session_expires_after_30_minutes(f, admin, db):
    emp = f.user("h3@test.local")
    st, _ = _exam(f, admin, emp)
    aid, tok = st["attempt"]["id"], st["session_token"]
    clock.set_now(ist(2026, 12, 7, 10, 20))
    f.api("PUT", f"/attempts/{aid}/answers", emp, 200, headers=_hdr(tok), json=_answer(st))  # refreshes the timer
    clock.set_now(ist(2026, 12, 7, 10, 49))
    f.api("POST", f"/attempts/{aid}/proctoring-events", emp, 200, json={"event_type": "window_blur"}, headers=_hdr(tok))
    clock.set_now(ist(2026, 12, 7, 11, 20))  # 31 minutes idle
    r = f.api("PUT", f"/attempts/{aid}/answers", emp, 401, headers=_hdr(tok), json=_answer(st, 1)).json()
    assert r["code"] == "session_expired"
    assert f.api("POST", f"/attempts/{aid}/proctoring-events", emp, 401, json={"event_type": "tab_switch"},
                 headers=_hdr(tok)).json()["code"] == "session_expired"
    f.api("POST", f"/attempts/{aid}/navigate", emp, 401, headers=_hdr(tok), json={"position": 1})
    # The candidate is still signed in; resuming issues a new session. An expired session is not a takeover.
    new = f.api("POST", f"/attempts/{aid}/resume", emp, 200).json()
    assert new["session_token"] != tok
    assert _server_events(db, aid, "multiple_sessions") == []
    f.api("PUT", f"/attempts/{aid}/answers", emp, 200, headers=_hdr(new["session_token"]), json=_answer(st, 1))
    f.api("POST", f"/attempts/{aid}/submit", emp, 200, headers=_hdr(new["session_token"]))


def test_stale_seq_never_overwrites(f, admin, db):
    emp = f.user("h4@test.local")
    st, _ = _exam(f, admin, emp, mode="normal")
    aid, tok = st["attempt"]["id"], st["session_token"]
    a = f.api("PUT", f"/attempts/{aid}/answers", emp, 200, headers=_hdr(tok), json={**_answer(st, 0, 0), "seq": 5}).json()
    assert a["saved"] is True and a["stale"] is False
    late = f.api("PUT", f"/attempts/{aid}/answers", emp, 200, headers=_hdr(tok),
                 json={**_answer(st, 0, 1), "seq": 3}).json()
    assert late["stale"] is True and late["saved"] is False and late["selected"] == a["selected"]
    same = f.api("PUT", f"/attempts/{aid}/answers", emp, 200, headers=_hdr(tok),
                 json={**_answer(st, 0, 1), "seq": 5}).json()
    assert same["stale"] is True
    db.expire_all()
    ans = db.scalar(select(AttemptAnswer).where(AttemptAnswer.attempt_question_id == st["questions"][0]["id"]))
    assert ans.selected_option_ids == a["selected"] and ans.client_seq == 5
    # seq is per question: a lower seq on another question is fine. Missing seq = newest (back-compat).
    f.api("PUT", f"/attempts/{aid}/answers", emp, 200, headers=_hdr(tok), json={**_answer(st, 1, 0), "seq": 1})
    nos = f.api("PUT", f"/attempts/{aid}/answers", emp, 200, headers=_hdr(tok), json=_answer(st, 0, 1)).json()
    assert nos["saved"] is True and nos["selected"] != a["selected"]
    newer = f.api("PUT", f"/attempts/{aid}/answers", emp, 200, headers=_hdr(tok),
                  json={**_answer(st, 0, 0), "seq": 6}).json()
    assert newer["saved"] is True and newer["selected"] == a["selected"]


def test_rate_limits_and_suspicious_activity(f, admin, db):
    emp = f.user("h5@test.local")
    st, _ = _exam(f, admin, emp)
    aid, tok = st["attempt"]["id"], st["session_token"]
    codes = [f.api("PUT", f"/attempts/{aid}/answers", emp, None, headers=_hdr(tok), json=_answer(st)).status_code
             for _ in range(31)]
    assert codes[:30] == [200] * 30 and codes[30] == 429
    r = f.api("PUT", f"/attempts/{aid}/answers", emp, 429, headers=_hdr(tok), json=_answer(st))
    assert int(r.headers["Retry-After"]) >= 1 and r.json()["code"] == "rate_limited"
    assert _server_events(db, aid, "suspicious_api_activity") == []
    for _ in range(4):
        f.api("PUT", f"/attempts/{aid}/answers", emp, 429, headers=_hdr(tok), json=_answer(st))
    sus = _server_events(db, aid, "suspicious_api_activity")
    assert len(sus) == 1 and sus[0].source == "server" and sus[0].action_taken == "logged"
    # The bucket refills with time.
    clock.set_now(clock.now() + timedelta(seconds=1))
    f.api("PUT", f"/attempts/{aid}/answers", emp, 200, headers=_hdr(tok), json=_answer(st))
    # Proctoring events: burst 20.
    ev_codes = [f.api("POST", f"/attempts/{aid}/proctoring-events", emp, None, json={"event_type": "right_click"},
                      headers=_hdr(tok)).status_code for _ in range(21)]
    assert ev_codes[:20] == [200] * 20 and ev_codes[20] == 429
    db.expire_all()
    att = db.get(Attempt, aid)
    assert att.status == "in_progress"  # never a sanction


def test_takeover_and_superseded_are_recorded_never_sanctioned(f, admin, db):
    emp = f.user("h6@test.local")
    st, inst = _exam(f, admin, emp, security={"auto_submit": True})
    aid, t1 = st["attempt"]["id"], st["session_token"]
    f.api("PUT", f"/attempts/{aid}/answers", emp, 200, headers=_hdr(t1), json=_answer(st))
    t2 = f.api("POST", f"/exams/{inst['id']}/start", emp, 200).json()["session_token"]  # second tab takes over
    ms = _server_events(db, aid, "multiple_sessions")
    assert len(ms) == 1 and ms[0].source == "server" and ms[0].severity == "medium"  # old tab saved just now
    r = f.api("PUT", f"/attempts/{aid}/answers", emp, 409, headers=_hdr(t1), json=_answer(st)).json()
    assert r == {"detail": "This examination is open in another tab or session.", "code": "session_superseded"}
    f.api("PUT", f"/attempts/{aid}/answers", emp, 409, headers=_hdr(t1), json=_answer(st))
    assert len(_server_events(db, aid, "session_superseded")) == 1  # de-duplicated per token and minute
    for _ in range(3):  # several takeovers in a row: still no warning, no auto-submit
        f.api("POST", f"/attempts/{aid}/resume", emp, 200)
    db.expire_all()
    att = db.get(Attempt, aid)
    assert att.status == "in_progress" and not (att.warnings or {}).get("multiple_sessions")
    assert all(e.action_taken == "logged" for e in _server_events(db, aid, "multiple_sessions"))
    inc = f.api("GET", "/security/incidents?event_type=multiple_sessions,session_superseded", admin, 200).json()
    assert inc["total"] >= 2 and {i["source"] for i in inc["items"]} == {"server"}
    del t2


def _grace_world(f, admin, emp, auto_submit):
    st, _ = _exam(f, admin, emp, security={"auto_submit": auto_submit, "grace_seconds": {"camera": 15, "microphone": 15},
                                           "policy": {"camera_lost": ["submit"]}})
    aid, tok = st["attempt"]["id"], st["session_token"]
    f.api("PUT", f"/attempts/{aid}/answers", emp, 200, headers=_hdr(tok), json=_answer(st))
    r = f.api("POST", f"/attempts/{aid}/proctoring-events", emp, 200, json={"event_type": "camera_lost"},
              headers=_hdr(tok)).json()
    assert r["action"] == "grace"
    return aid


def test_grace_sweep_applies_policy_once(f, admin, db):
    emp = f.user("h7@test.local")
    aid = _grace_world(f, admin, emp, auto_submit=True)
    assert jobs.device_grace(db) == 0  # still inside the grace period
    clock.set_now(clock.now() + timedelta(seconds=20))
    assert jobs.device_grace(db) == 1
    db.expire_all()
    att = db.get(Attempt, aid)
    assert att.status in ("submitted", "evaluated") and att.submit_reason == "violation"
    ev = db.scalar(select(ProctoringEvent).where(ProctoringEvent.attempt_id == aid,
                                                 ProctoringEvent.event_type == "camera_lost"))
    assert ev.action_taken == "submit" and ev.details.get("grace_expired") is True
    assert db.scalar(select(ReviewQueueItem.id).where(ReviewQueueItem.attempt_id == aid,
                                                      ReviewQueueItem.item_type == "auto_termination"))
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "proctoring.grace_expired")) == 1
    assert att.integrity_status == "needs_review"
    assert jobs.device_grace(db) == 0  # idempotent
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "exam.submit")) == 1


def test_grace_sweep_without_auto_submit_routes_to_review(f, admin, db):
    emp = f.user("h8@test.local")
    aid = _grace_world(f, admin, emp, auto_submit=False)
    clock.set_now(clock.now() + timedelta(seconds=20))
    assert jobs.device_grace(db) == 1
    db.expire_all()
    att = db.get(Attempt, aid)
    assert att.status == "in_progress"  # never silently completed
    ev = db.scalar(select(ProctoringEvent).where(ProctoringEvent.attempt_id == aid,
                                                 ProctoringEvent.event_type == "camera_lost"))
    assert ev.action_taken == "final_warn"
    assert db.scalar(select(ReviewQueueItem.id).where(ReviewQueueItem.attempt_id == aid,
                                                      ReviewQueueItem.item_type == "proctoring_flag"))
    assert jobs.device_grace(db) == 0


def test_exam_start_with_audit_request_context(f, admin, db):
    """audit_request_context is a router dependency typed as fastapi.Request (never a query parameter): start answers
    200 and its audit row carries the caller's user agent."""
    emp = f.user("h9@test.local")
    clock.set_now(ist(2026, 12, 7, 9, 0))
    qids = [f.question(admin, f"S q {i}", ["A", "B"], [0])["id"] for i in range(2)]
    a = f.assessment(admin, qids, [emp.id])
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 60)
    clock.set_now(ist(2026, 12, 7, 10, 1))
    r = f.api("POST", f"/exams/{inst['id']}/start", emp, 200, headers={"User-Agent": "StartProbe/2.0"}).json()
    assert r["session_token"] and r["attempt"]["status"] == "in_progress"
    log = db.scalar(select(AuditLog).where(AuditLog.action == "exam.start"))
    assert log.user_agent == "StartProbe/2.0"


def test_heartbeat_reports_devices_and_silence_goes_to_review(f, admin, db):
    emp = f.user("h10@test.local")
    st, _ = _exam(f, admin, emp, security={"auto_submit": True, "grace_seconds": {"camera": 15, "microphone": 15}})
    aid, tok = st["attempt"]["id"], st["session_token"]

    def beat(camera=True, code=200, token=tok, who=emp):
        return f.api("POST", f"/attempts/{aid}/heartbeat", who, code, headers=_hdr(token), json={"camera": camera, "microphone": True})

    assert beat().json()["action"] == "none"
    beat(code=409, token="somebody-elses-token")
    assert beat(who=f.user("h11@test.local"), code=None).status_code in (403, 404)
    # A device that is off without the page having reported it is recorded once, under the same policy as a reported loss.
    assert beat(camera=False).json()["action"] == "grace"
    assert beat(camera=False).json()["action"] == "none"
    losses = select(func.count()).select_from(ProctoringEvent).where(ProctoringEvent.attempt_id == aid, ProctoringEvent.event_type == "camera_lost")
    assert db.scalar(losses) == 1
    now = f.api("GET", "/security/overview", admin, 200).json()["kpis"]
    assert (now["paused_now"], now["silent_now"], now["camera_interruptions"], now["microphone_interruptions"]) == (1, 0, 1, 0)
    f.api("POST", f"/attempts/{aid}/proctoring-events", emp, 200, json={"event_type": "camera_restored"}, headers=_hdr(tok))
    beat()

    assert sweep_heartbeats(db) == 0
    clock.set_now(clock.now() + timedelta(seconds=100))
    assert sweep_heartbeats(db) == 1 and sweep_heartbeats(db) == 0
    clock.set_now(clock.now() + timedelta(seconds=100))
    assert sweep_heartbeats(db) == 0  # the same silence, still one record
    db.expire_all()
    assert db.get(Attempt, aid).status == "in_progress"  # a lost connection is never a sanction
    assert len(_server_events(db, aid, "heartbeat_lost")) == 1
    assert db.scalar(select(ReviewQueueItem.id).where(ReviewQueueItem.attempt_id == aid, ReviewQueueItem.item_type == "proctoring_flag"))
    assert f.api("GET", "/security/overview", admin, 200).json()["kpis"]["silent_now"] == 1


def test_a_normal_examination_has_no_heartbeat(f, admin, db):
    emp = f.user("h12@test.local")
    st, _ = _exam(f, admin, emp, mode="normal")
    aid = st["attempt"]["id"]
    f.api("POST", f"/attempts/{aid}/heartbeat", emp, 400, headers=_hdr(st["session_token"]), json={"camera": True, "microphone": True})
    assert db.get(Attempt, aid).heartbeat_at is None

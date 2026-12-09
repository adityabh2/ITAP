"""On-device detector indicators (another person, a phone, sustained speech; detector unavailable): accepted only for
proctored attempts, stored as source "ai" with severity, queued once per attempt and type for a human, always ask for a
snapshot, never count towards warnings or auto-submit (even with auto_submit on), and are reviewer-only to read."""
import pytest

from app.core import clock
from app.models import Attempt

from .conftest import ist

INDICATORS = {"multiple_people": "high", "phone_detected": "high", "multiple_faces": "high", "voice_detected": "medium"}


@pytest.fixture()
def px(f, admin):
    clock.set_now(ist(2026, 12, 7, 17, 0))
    emp = f.user("ai@test.local", "Indicator Person")
    qids = [f.question(admin, f"AI q {i}", ["A", "B"], [0])["id"] for i in range(2)]
    return emp, qids


def _start(f, admin, emp, qids, mode="proctored", **settings):
    clock.set_now(ist(2026, 12, 7, 17, 0))
    a = f.assessment(admin, qids, [emp.id], mode=mode, **settings)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    if mode == "proctored":
        f.api("POST", f"/exams/{inst['id']}/device-check", emp, 200,
              json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
    st = f.api("POST", f"/exams/{inst['id']}/start", emp, 200).json()
    _TOKENS[st["attempt"]["id"]] = st["session_token"]
    return st["attempt"]["id"]


_TOKENS: dict[int, str] = {}  # attempt id -> current exam session token (X-Exam-Session)


def _ev(f, emp, aid, t, status=200, **kw):
    return f.api("POST", f"/attempts/{aid}/proctoring-events", emp, status, json={"event_type": t, **kw},
                 headers={"X-Exam-Session": _TOKENS.get(aid, "")}).json()


def _ai_items(f, admin, aid):
    return [q for q in f.api("GET", "/review-queue?item_type=ai_flag", admin, 200).json() if q["attempt_id"] == aid]


def test_indicators_accepted_flagged_and_snapshot_requested(f, admin, px):
    emp, qids = px
    aid = _start(f, admin, emp, qids)
    for i, (t, sev) in enumerate(INDICATORS.items()):
        clock.set_now(ist(2026, 12, 7, 18, 1 + i))  # a minute apart: past any snapshot interval
        r = _ev(f, emp, aid, t, source="ai", confidence=0.81, explanation="test", duration_ms=4200)
        assert r["action"] == "logged" and r["severity"] == sev and r["snapshot"] is True, (t, r)
        f.api("POST", f"/attempts/{aid}/snapshots", emp, 201, headers={"X-Exam-Session": _TOKENS[aid]},
              data={"event_id": str(r["event_id"]), "capture_ok": "false", "failure_reason": "test frame"})
    inc = f.api("GET", f"/attempts/{aid}/proctoring-events", admin, 200).json()
    evs = {e["event_type"]: e for e in inc["events"]}
    for t, sev in INDICATORS.items():
        assert evs[t]["source"] == "ai" and evs[t]["severity"] == sev and evs[t]["ai_confidence"] == 0.81
        assert evs[t]["duration_ms"] == 4200
    items = _ai_items(f, admin, aid)
    assert len(items) == 1  # one open ai_flag item per attempt; each indicator type appears in it once
    for t in INDICATORS:
        assert items[0]["summary"].count(f"AI flag: {t} ") == 1
    assert "not proof of misconduct" in items[0]["summary"] and items[0]["priority"] == "high"


def test_client_cannot_relabel_indicator_as_browser_event(f, admin, px):
    emp, qids = px
    aid = _start(f, admin, emp, qids)
    _ev(f, emp, aid, "phone_detected", source="browser", confidence=0.7)
    ev = f.api("GET", f"/attempts/{aid}/proctoring-events", admin, 200).json()["events"][0]
    assert ev["source"] == "ai" and ev["action_taken"] == "logged"


def test_dedup_per_attempt_and_type(f, admin, px):
    emp, qids = px
    aid = _start(f, admin, emp, qids)
    for i in range(4):
        clock.set_now(ist(2026, 12, 7, 18, 1, 10 * i))
        _ev(f, emp, aid, "phone_detected", source="ai", confidence=0.7, explanation=f"Phone visible ({i})")
    items = _ai_items(f, admin, aid)
    assert len(items) == 1 and items[0]["summary"].count("AI flag: phone_detected ") == 1
    events = f.api("GET", f"/attempts/{aid}/proctoring-events", admin, 200).json()["events"]
    assert len([e for e in events if e["event_type"] == "phone_detected"]) == 4  # every occurrence stays on record
    _ev(f, emp, aid, "voice_detected", source="ai", confidence=0.6, duration_ms=5000)
    items = _ai_items(f, admin, aid)
    assert len(items) == 1 and "AI flag: voice_detected " in items[0]["summary"]


def test_no_auto_submit_even_when_auto_submit_is_on(f, admin, px, db):
    emp, qids = px
    aid = _start(f, admin, emp, qids, security={"auto_submit": True, "max_tab_switches": 1,
                                                "policy": {"multiple_faces": ["submit"], "phone_detected": ["submit"]}})
    for i in range(6):
        for t in INDICATORS:
            clock.set_now(ist(2026, 12, 7, 18, 1 + i, 0))
            assert _ev(f, emp, aid, t, source="ai", confidence=0.95)["action"] == "logged"
    assert db.get(Attempt, aid).status == "in_progress"
    assert not [q for q in f.api("GET", "/review-queue?item_type=auto_termination", admin, 200).json()
                if q["attempt_id"] == aid]


def test_detector_unavailable_is_logged_only(f, admin, px):
    emp, qids = px
    aid = _start(f, admin, emp, qids)
    r = _ev(f, emp, aid, "detector_unavailable", explanation="Models failed to load; obstruction check only")
    assert r["action"] == "logged" and r["severity"] == "info" and r["snapshot"] is False
    inc = f.api("GET", f"/attempts/{aid}/proctoring-events", admin, 200).json()
    assert inc["events"][0]["source"] == "ai" and "detector_unavailable" not in inc["violation_counts"]
    assert _ai_items(f, admin, aid) == []


def test_employee_cannot_read_and_normal_mode_rejects(f, admin, px):
    emp, qids = px
    aid = _start(f, admin, emp, qids)
    _ev(f, emp, aid, "multiple_people", source="ai", confidence=0.8)
    f.api("GET", f"/attempts/{aid}/proctoring-events", emp, 403)
    emp2 = f.user("ai2@test.local", "Normal Person")
    aid2 = _start(f, admin, emp2, qids, mode="normal")
    _ev(f, emp2, aid2, "phone_detected", status=400, source="ai", confidence=0.8)

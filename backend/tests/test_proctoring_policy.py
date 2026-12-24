"""Proctoring backend: mode enforced server-side, event catalogue (loss + recovery), running counts, severity,
durations, grace periods, auto-submit only when configured, reviewer-only incident view with audit history, and no
continuous recording."""
import pytest

from app.core import clock

from .conftest import ist


@pytest.fixture()
def px(f, admin):
    clock.set_now(ist(2026, 12, 7, 17, 0))
    emp = f.user("p@test.local", "Proctored Person")
    qids = [f.question(admin, f"P q {i}", ["A", "B"], [0])["id"] for i in range(2)]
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
    return st, inst


_TOKENS: dict[int, str] = {}  # attempt id -> current exam session token (X-Exam-Session)


def _ev(f, emp, aid, t, **kw):
    return f.api("POST", f"/attempts/{aid}/proctoring-events", emp, 200, json={"event_type": t, **kw},
                 headers={"X-Exam-Session": _TOKENS.get(aid, "")}).json()


def test_mode_is_enforced_by_backend(f, admin, px):
    emp, qids = px
    clock.set_now(ist(2026, 12, 7, 17, 0))
    a = f.assessment(admin, qids, [emp.id], mode="proctored")
    inst = f.schedule_once(admin, a["id"], "2026-12-07T18:00", 60)
    clock.set_now(ist(2026, 12, 7, 18, 0))
    # A client that skips the device check (or claims "normal") cannot start a proctored exam.
    f.api("POST", f"/exams/{inst['id']}/start", emp, 412, json={"mode": "normal"})
    f.api("POST", f"/exams/{inst['id']}/device-check", emp, 412,
          json={"camera_ok": False, "microphone_ok": True, "consent_given": True})
    f.api("POST", f"/exams/{inst['id']}/device-check", emp, 200,
          json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
    st = f.api("POST", f"/exams/{inst['id']}/start", emp, 200).json()
    assert st["attempt"]["mode"] == "proctored"
    # Device check expires after 15 minutes for a new start (normal mode never needs it).
    emp2 = f.user("p2@test.local", "Normal Person")
    st2, inst2 = _start(f, admin, emp2, qids, mode="normal")
    assert st2["attempt"]["mode"] == "normal" and st2["assessment"]["security"] is None


def test_events_recoveries_counts_and_no_auto_submit_by_default(f, admin, px, db):
    emp, qids = px
    st, _ = _start(f, admin, emp, qids)
    aid = st["attempt"]["id"]
    acts = []
    for i in range(4):
        clock.set_now(ist(2026, 12, 7, 18, 1, 5 * i))
        r = _ev(f, emp, aid, "tab_hidden")
        acts.append((r["action"], r["occurrence"], r["severity"]))
        clock.set_now(ist(2026, 12, 7, 18, 1, 5 * i + 3))
        back = _ev(f, emp, aid, "tab_visible")
        assert back["action"] == "logged" and back["severity"] == "info" and back["duration_ms"] == 3000
    assert [a[0] for a in acts] == ["warn", "final_warn", "final_warn", "final_warn"]  # never "submit" by default
    assert [a[1] for a in acts] == [1, 2, 3, 4] and {a[2] for a in acts} == {"medium"}
    assert f.api("GET", f"/attempts/{aid}", emp, 200).json()["attempt"]["status"] == "in_progress"
    for t in ("window_blur", "window_focus", "fullscreen_exit", "fullscreen_enter", "network_lost", "network_restored",
              "permission_revoked", "page_reload"):
        assert _ev(f, emp, aid, t)["action"] in ("logged", "warn", "final_warn")
    f.api("POST", f"/attempts/{aid}/proctoring-events", emp, 422, json={"event_type": "proven_cheating"})
    inc = f.api("GET", f"/attempts/{aid}/proctoring-events", admin, 200).json()
    assert inc["violation_counts"]["tab_hidden"] == 4 and "tab_visible" not in inc["violation_counts"]
    assert "proof of misconduct" in inc["note"]
    rec = [e for e in inc["events"] if e["event_type"] == "tab_visible"]
    assert len(rec) == 4 and all(e["is_recovery"] for e in rec)
    lost = [e for e in inc["events"] if e["event_type"] == "tab_hidden"]
    assert all(e["duration_ms"] == 3000 and e["recovered_at"] for e in lost)
    queue = f.api("GET", "/review-queue?item_type=proctoring_flag", admin, 200).json()
    assert len([q for q in queue if q["attempt_id"] == aid]) == 1
    # Employees never see incidents or classify them.
    f.api("GET", f"/attempts/{aid}/proctoring-events", emp, 403)
    f.api("POST", f"/proctoring-events/{lost[0]['id']}/classify", emp, 403, json={"review_status": "confirmed"})
    f.api("POST", f"/proctoring-events/{lost[0]['id']}/classify", admin, 200, json={"review_status": "false_positive"})
    hist = [e for e in f.api("GET", f"/attempts/{aid}/proctoring-events", admin, 200).json()["events"]
            if e["id"] == lost[0]["id"]][0]["history"]
    assert hist[-1]["action"] == "proctoring.classify" and hist[-1]["new"] == {"review_status": "false_positive"}


def test_camera_grace_period(f, admin, px):
    emp, qids = px
    st, _ = _start(f, admin, emp, qids, security={"grace_seconds": {"camera": 30, "microphone": 30}})
    aid = st["attempt"]["id"]
    assert _ev(f, emp, aid, "camera_lost")["action"] == "grace"
    clock.set_now(ist(2026, 12, 7, 18, 0, 20))
    _ev(f, emp, aid, "camera_restored")
    inc = f.api("GET", f"/attempts/{aid}/proctoring-events", admin, 200).json()
    assert inc["events"][0]["action_taken"] == "within_grace" and "camera_lost" not in inc["violation_counts"]
    # Not restored within the grace period -> counted when the next event arrives.
    _ev(f, emp, aid, "camera_lost")
    clock.set_now(ist(2026, 12, 7, 18, 2))
    _ev(f, emp, aid, "camera_restored")
    inc = f.api("GET", f"/attempts/{aid}/proctoring-events", admin, 200).json()
    second = [e for e in inc["events"] if e["event_type"] == "camera_lost"][1]
    assert second["action_taken"] == "warn" and second["duration_ms"] == 100_000


def test_auto_submit_only_when_configured_and_max_tab_switches(f, admin, px, db):
    emp, qids = px
    st, _ = _start(f, admin, emp, qids, security={"auto_submit": True, "max_tab_switches": 1,
                                                  "policy": {"tab_switch": ["warn", "warn", "warn"]}})
    aid = st["attempt"]["id"]
    assert _ev(f, emp, aid, "tab_switch")["action"] == "warn"
    assert _ev(f, emp, aid, "tab_switch")["action"] == "submit"
    assert f.api("GET", f"/attempts/{aid}", emp, 200).json()["attempt"]["status"] in ("submitted", "evaluated")
    items = f.api("GET", "/review-queue?item_type=auto_termination", admin, 200).json()
    assert any("not proof of misconduct" in i["summary"] for i in items)


def test_no_continuous_recording(f, admin, px):
    emp, qids = px
    st, _ = _start(f, admin, emp, qids, recording_enabled=True)
    assert st["assessment"]["recording_enabled"] is False
    f.api("POST", f"/attempts/{st['attempt']['id']}/recordings", emp, 410, data={"chunk_no": "1"},
          files={"file": ("c.webm", b"x" * 10, "video/webm")})
    f.api("POST", "/assessments", admin, 422, json={"name": "Bad", "settings": {"security": {"auto_submit": "yes"}}})


def test_no_events_after_the_attempt_is_closed(f, admin, px, db):
    """D-020: once submitted, an attempt takes no further proctoring events (nothing recorded, nothing counted)."""
    from sqlalchemy import func, select

    from app.models import ProctoringEvent
    emp, qids = px
    st, _ = _start(f, admin, emp, qids)
    aid = st["attempt"]["id"]
    hdr = {"X-Exam-Session": st["session_token"]}
    _ev(f, emp, aid, "tab_hidden")
    f.api("POST", f"/attempts/{aid}/submit", emp, 200, headers=hdr)
    def count():
        return db.scalar(select(func.count()).select_from(ProctoringEvent).where(ProctoringEvent.attempt_id == aid))

    db.expire_all()
    before = count()
    late = _ev(f, emp, aid, "tab_hidden")
    assert late["recorded"] is False and late["action"] == "none"
    db.expire_all()
    assert count() == before


def test_camera_and_microphone_must_stay_on_to_answer(f, admin, px):
    """A proctored attempt needs both devices for the whole exam: once the browser reports the camera or the
    microphone lost for longer than the grace period, answers are refused (423 devices_required, never 401) until
    the device is reported restored. Inside the grace period answering continues. Normal exams are unaffected."""
    emp, qids = px
    st, _ = _start(f, admin, emp, qids, security={"grace_seconds": {"camera": 15, "microphone": 15}})
    aid, hdr = st["attempt"]["id"], {"X-Exam-Session": st["session_token"]}
    q0, q1 = st["questions"][0], st["questions"][1]

    def save(q, expect):
        return f.api("PUT", f"/attempts/{aid}/answers", emp, expect, headers=hdr,
                     json={"attempt_question_id": q["id"], "selected_option_ids": [q["options"][0]["id"]]})

    save(q0, 200)
    _ev(f, emp, aid, "camera_lost")
    clock.set_now(ist(2026, 12, 7, 18, 0, 10))
    save(q0, 200)                                   # still inside the 15 s grace period
    clock.set_now(ist(2026, 12, 7, 18, 0, 30))
    r = save(q1, 423).json()                        # camera off for 30 s: blocked
    assert r["code"] == "devices_required" and "camera" in r["detail"]
    _ev(f, emp, aid, "camera_restored")
    save(q1, 200)                                   # back on: answering works again
    _ev(f, emp, aid, "microphone_lost")
    clock.set_now(ist(2026, 12, 7, 18, 1, 0))
    assert "microphone" in save(q1, 423).json()["detail"]
    _ev(f, emp, aid, "microphone_restored")
    save(q1, 200)
    # Permission revoked from the browser blocks too, until the camera is reported restored.
    _ev(f, emp, aid, "permission_revoked")
    clock.set_now(ist(2026, 12, 7, 18, 1, 30))
    save(q0, 423)
    _ev(f, emp, aid, "camera_restored")
    save(q0, 200)


def test_answers_wait_while_fullscreen_is_left(f, admin, px):
    """Overlays can be removed in a browser, so the server holds answers back too: after a short grace period, until the page is back."""
    emp, qids = px
    st, _ = _start(f, admin, emp, qids, security={"require_fullscreen": True})
    aid, hdr, q = st["attempt"]["id"], {"X-Exam-Session": st["session_token"]}, st["questions"][0]

    def save(expect):
        return f.api("PUT", f"/attempts/{aid}/answers", emp, expect, headers=hdr, json={"attempt_question_id": q["id"], "selected_option_ids": [q["options"][0]["id"]]})
    _ev(f, emp, aid, "fullscreen_exit")
    save(200)
    clock.set_now(ist(2026, 12, 7, 18, 0, 30))
    assert save(423).json()["code"] == "fullscreen_required"
    _ev(f, emp, aid, "fullscreen_enter")
    save(200)


def test_normal_exam_never_needs_devices(f, admin, px):
    emp, qids = px
    st, _ = _start(f, admin, emp, qids, mode="normal")
    q = st["questions"][0]
    f.api("PUT", f"/attempts/{st['attempt']['id']}/answers", emp, 200, headers={"X-Exam-Session": st["session_token"]},
          json={"attempt_question_id": q["id"], "selected_option_ids": [q["options"][0]["id"]]})

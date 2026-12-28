"""Integrity policy API: defaults, mapping onto settings.security, 422 field errors, permissions, audit with diff,
running attempts keep their frozen snapshot, and the risk / manual-review routing switches."""
import pytest
from sqlalchemy import select

from app.core import clock
from app.core.rate_limit import exam_limiter
from app.models import Attempt, AuditLog, ReviewQueueItem

from .conftest import ist


@pytest.fixture(autouse=True)
def _limiter():
    exam_limiter.reset()
    yield
    exam_limiter.reset()


def _hdr(tok):
    return {"X-Exam-Session": tok}


@pytest.fixture()
def setup(f, admin):
    clock.set_now(ist(2026, 12, 7, 9, 0))
    e1, e2 = f.user("p1@test.local", "First"), f.user("p2@test.local", "Second")
    qids = [f.question(admin, f"P q {i}", ["A", "B"], [0])["id"] for i in range(2)]
    a = f.assessment(admin, qids, [e1.id, e2.id], mode="proctored", duration_minutes=45)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 60)
    return dict(e1=e1, e2=e2, a=a, inst=inst)


def _start(f, emp, inst):
    f.api("POST", f"/exams/{inst['id']}/device-check", emp, 200,
          json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
    return f.api("POST", f"/exams/{inst['id']}/start", emp, 200).json()


def _policy(**over):
    p = {"mode": "proctored", "require_camera": True, "require_microphone": True, "require_fullscreen": True,
         "tab_switch": {"warn_after": 2, "final_warn_after": 3, "submit_after": None},
         "focus_loss": {"warn_after": 1, "final_warn_after": 2, "submit_after": 4},
         "grace_seconds": {"camera": 20, "microphone": 30},
         "camera_interruption": "review", "microphone_interruption": "log",
         "snapshots": {"enabled": True, "on_events": ["tab_switch"], "min_interval_seconds": 30},
         "auto_submit": False, "manual_review_required": False, "risk_review_threshold": 60}
    p.update(over)
    return p


def test_defaults_and_current_policy(f, admin, setup):
    d = f.api("GET", "/security/policy/defaults", admin, 200).json()
    assert d["mode"] == "proctored" and d["tab_switch"] == {"warn_after": 1, "final_warn_after": 2, "submit_after": 3}
    assert d["grace_seconds"] == {"camera": 15, "microphone": 15} and d["risk_review_threshold"] == 60
    assert d["camera_interruption"] == "warn" and d["auto_submit"] is False
    cur = f.api("GET", f"/assessments/{setup['a']['id']}/integrity-policy", admin, 200).json()
    assert cur == d
    f.api("GET", "/assessments/99999/integrity-policy", admin, 404)


def test_validation_returns_field_errors(f, admin, setup):
    url = f"/assessments/{setup['a']['id']}/integrity-policy"
    bad = [
        (_policy(tab_switch={"warn_after": 3, "final_warn_after": 2, "submit_after": None}),
         ["body", "tab_switch", "final_warn_after"]),
        (_policy(focus_loss={"warn_after": 1, "final_warn_after": 3, "submit_after": 2}),
         ["body", "focus_loss", "submit_after"]),
        (_policy(mode="normal"), ["body", "require_camera"]),
        (_policy(grace_seconds={"camera": 2, "microphone": 30}), ["body", "grace_seconds", "camera"]),
        (_policy(risk_review_threshold=0), ["body", "risk_review_threshold"]),
        (_policy(camera_interruption="explode"), ["body", "camera_interruption"]),
        (_policy(snapshots={"enabled": True, "on_events": ["telepathy"], "min_interval_seconds": 30}),
         ["body", "snapshots", "on_events"]),
        (_policy(tab_switch={"warn_after": 0, "final_warn_after": 2, "submit_after": None}),
         ["body", "tab_switch", "warn_after"]),
    ]
    for body, loc in bad:
        r = f.api("PUT", url, admin, 422, json=body).json()
        assert r["code"] == "validation_error" and any(e["loc"] == loc for e in r["detail"]), (loc, r)
    f.api("PUT", url, admin, 422, json={**_policy(), "surprise": 1})


def test_permissions(f, admin, setup):
    url = f"/assessments/{setup['a']['id']}/integrity-policy"
    oadmin = f.user("oa@test.local", roles=("org_admin",))  # integrity.manage, not assessments.manage
    am = f.user("am@test.local", roles=("assessment_manager",))  # both: runs examinations from start to finish
    head = f.user("hd@test.local", roles=("department_head",))
    for u in (oadmin, head, setup["e1"]):
        f.api("PUT", url, u, 403, json=_policy())
    f.api("PUT", url, am, 200, json=_policy())
    f.api("GET", url, am, 200)
    f.api("GET", url, head, 200)  # integrity.view
    f.api("GET", url, setup["e1"], 403)


def test_put_maps_audits_and_spares_running_attempts(f, admin, setup, db):
    s = setup
    clock.set_now(ist(2026, 12, 7, 10, 1))
    st1 = _start(f, s["e1"], s["inst"])
    a1 = st1["attempt"]["id"]
    url = f"/assessments/{s['a']['id']}/integrity-policy"
    out = f.api("PUT", url, admin, 200, json=_policy()).json()
    assert out == _policy()
    assert f.api("GET", url, admin, 200).json() == _policy()
    log = db.scalar(select(AuditLog).where(AuditLog.action == "assessment.integrity_policy"))
    assert log.old_values["tab_switch.warn_after"] == 1 and log.new_values["tab_switch.warn_after"] == 2
    assert log.new_values["camera_interruption"] == "review" and "risk_review_threshold" not in log.new_values
    assert log.new_values["versions_updated"]
    # Running attempt: old frozen policy (first tab switch warns).
    r = f.api("POST", f"/attempts/{a1}/proctoring-events", s["e1"], 200, json={"event_type": "tab_switch"},
              headers=_hdr(st1["session_token"])).json()
    assert r["action"] == "warn"
    integ = f.api("GET", f"/security/attempts/{a1}/integrity", admin, 200).json()
    assert integ["policy"]["tab_switch"]["warn_after"] == 1
    # Attempt started after the change: new policy (first tab switch is only logged, the second warns).
    st2 = _start(f, s["e2"], s["inst"])
    a2 = st2["attempt"]["id"]
    acts = [f.api("POST", f"/attempts/{a2}/proctoring-events", s["e2"], 200, json={"event_type": "tab_switch"},
                  headers=_hdr(st2["session_token"])).json()["action"] for _ in range(3)]
    assert acts == ["logged", "warn", "final_warn"]
    att2 = db.get(Attempt, a2)
    assert att2.settings["security"]["grace_seconds"] == {"camera": 20, "microphone": 30}
    assert f.api("GET", f"/security/attempts/{a2}/integrity", admin, 200).json()["policy"] == _policy()
    # camera_interruption "review": a counted camera loss goes to review even without a final warning.
    clock.set_now(ist(2026, 12, 7, 10, 5))
    f.api("POST", f"/attempts/{a2}/proctoring-events", s["e2"], 200, json={"event_type": "camera_lost"},
          headers=_hdr(st2["session_token"]))
    clock.set_now(ist(2026, 12, 7, 10, 5, 30))
    f.api("POST", f"/attempts/{a2}/proctoring-events", s["e2"], 200, json={"event_type": "window_focus"},
          headers=_hdr(st2["session_token"]))
    items = list(db.scalars(select(ReviewQueueItem).where(ReviewQueueItem.attempt_id == a2)))
    assert any("Camera interruption" in (i.summary or "") for i in items)


def test_risk_threshold_and_manual_review_route_to_review(f, admin, setup, db):
    s = setup
    url = f"/assessments/{s['a']['id']}/integrity-policy"
    f.api("PUT", url, admin, 200, json=_policy(risk_review_threshold=5,
                                                tab_switch={"warn_after": 1, "final_warn_after": 5,
                                                            "submit_after": None}))
    clock.set_now(ist(2026, 12, 7, 10, 1))
    st = _start(f, s["e1"], s["inst"])
    aid = st["attempt"]["id"]
    f.api("POST", f"/attempts/{aid}/proctoring-events", s["e1"], 200, json={"event_type": "tab_switch"},
          headers=_hdr(st["session_token"]))
    db.expire_all()
    att = db.get(Attempt, aid)
    assert att.risk_score >= 5 and att.integrity_status == "needs_review" and att.status == "in_progress"
    assert db.scalar(select(ReviewQueueItem.id).where(ReviewQueueItem.attempt_id == aid,
                                                      ReviewQueueItem.item_type == "integrity_review"))
    # manual_review_required: any warning in a submitted proctored attempt is reviewed.
    f.api("PUT", url, admin, 200, json=_policy(manual_review_required=True, risk_review_threshold=100,
                                                tab_switch={"warn_after": 1, "final_warn_after": 5,
                                                            "submit_after": None}))
    st2 = _start(f, s["e2"], s["inst"])
    a2 = st2["attempt"]["id"]
    f.api("POST", f"/attempts/{a2}/proctoring-events", s["e2"], 200, json={"event_type": "tab_switch"},
          headers=_hdr(st2["session_token"]))
    db.expire_all()
    assert db.get(Attempt, a2).integrity_status == "warning"
    f.api("POST", f"/attempts/{a2}/submit", s["e2"], 200, headers=_hdr(st2["session_token"]))
    db.expire_all()
    assert db.get(Attempt, a2).integrity_status == "needs_review"
    item = db.scalar(select(ReviewQueueItem).where(ReviewQueueItem.attempt_id == a2,
                                                   ReviewQueueItem.item_type == "integrity_review"))
    assert item is not None and "manual review" in item.summary

    # ...and its result stays hidden from the employee until every incident is classified.
    from app.models import AssessmentInstance
    from app.modules.evaluation.service import evaluate_attempt, result_visible
    att = db.get(Attempt, a2)
    if att.status == "submitted":
        evaluate_attempt(db, a2)
        db.expire_all()
        att = db.get(Attempt, a2)
    att.settings = {**att.settings, "result_policy": "immediate"}
    db.commit()
    inst = db.get(AssessmentInstance, att.instance_id)
    assert att.status == "evaluated" and not result_visible(att, inst)
    for inc in f.api("GET", f"/security/incidents?page=1&page_size=50&user_id={s['e2'].id}", admin, 200).json()["items"]:
        if inc["attempt_id"] == a2 and inc["status"] == "pending":
            f.api("POST", f"/security/incidents/{inc['id']}/resolve", admin, 200, json={"status": "false_positive", "note": "ok"})
    db.expire_all()
    att = db.get(Attempt, a2)
    assert att.integrity_status == "resolved" and result_visible(att, inst)


def test_normal_mode_policy(f, admin, setup, db):
    url = f"/assessments/{setup['a']['id']}/integrity-policy"
    out = f.api("PUT", url, admin, 200, json=_policy(mode="normal", require_camera=False,
                                                      require_microphone=False)).json()
    assert out["mode"] == "normal" and out["require_camera"] is False
    clock.set_now(ist(2026, 12, 7, 10, 1))
    # New attempts of the open session start in normal mode: no device check.
    st = f.api("POST", f"/exams/{setup['inst']['id']}/start", setup["e1"], 200).json()
    assert st["attempt"]["mode"] == "normal"

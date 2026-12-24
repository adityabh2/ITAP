"""Exam integrity APIs (docs/INTEGRITY_API_CONTRACT.md): roles and scope on every /security endpoint, guessed ids,
incidents (resolve / assign / notes), force-submit, integrity status and risk, signed evidence links, audit."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.models import Attempt, AuditLog, ProctoringEvent, ReviewQueueItem

from .conftest import ist

JPEG = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + b"0" * 64


def _hdr(tok):
    return {"X-Exam-Session": tok}


def _ev(f, emp, w_or_tok, aid, t, status=200, **kw):
    tok = w_or_tok if isinstance(w_or_tok, str) else w_or_tok["tokens"][aid]
    return f.api("POST", f"/attempts/{aid}/proctoring-events", emp, status, json={"event_type": t, **kw},
                 headers=_hdr(tok)).json()


@pytest.fixture()
def world(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 9, 0))
    da = f.api("POST", "/departments", admin, 201, json={"name": "Alpha"}).json()
    dbb = f.api("POST", "/departments", admin, 201, json={"name": "Beta"}).json()
    head = f.user("head@test.local", "Head Alpha", roles=("department_head",), department_id=da["id"])
    f.api("PUT", f"/departments/{da['id']}", admin, 200, json={"name": "Alpha", "head_user_id": head.id})
    lead = f.user("lead@test.local", "Lead Beta", roles=("team_lead",), department_id=dbb["id"])
    ea = f.user("ea@test.local", "Emp Alpha", department_id=da["id"])
    eb = f.user("eb@test.local", "Emp Beta", department_id=dbb["id"], manager_id=lead.id)
    rev = f.user("rev@test.local", "Reviewer One", roles=("exam_reviewer",))
    oadmin = f.user("oa@test.local", "Org Admin", roles=("org_admin",))
    qids = [f.question(admin, f"I q {i}", ["A", "B"], [0])["id"] for i in range(2)]
    a = f.assessment(admin, qids, [ea.id, eb.id], mode="proctored", duration_minutes=45)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 60)
    clock.set_now(ist(2026, 12, 7, 10, 1))
    att, tokens, inc = {}, {}, {}
    for e in (ea, eb):
        f.api("POST", f"/exams/{inst['id']}/device-check", e, 200,
              json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
        st = f.api("POST", f"/exams/{inst['id']}/start", e, 200).json()
        aid = st["attempt"]["id"]
        att[e.id], tokens[aid] = aid, st["session_token"]
    clock.set_now(ist(2026, 12, 7, 10, 2))
    for e in (ea, eb):
        aid = att[e.id]
        r = f.api("POST", f"/attempts/{aid}/proctoring-events", e, 200, json={"event_type": "tab_switch"},
                  headers=_hdr(tokens[aid])).json()
        assert r["action"] == "warn"
        inc[e.id] = r["event_id"]
    return dict(ea=ea, eb=eb, head=head, lead=lead, rev=rev, oadmin=oadmin, a=a, inst=inst, att=att, tokens=tokens,
                inc=inc, da=da, dbb=dbb, qids=qids)


def _unauth(db, actor_id):
    db.expire_all()
    return db.scalar(select(func.count()).select_from(ProctoringEvent).where(
        ProctoringEvent.event_type == "unauthorized_access", ProctoringEvent.user_id == actor_id,
        ProctoringEvent.source == "server"))


# --------------------------------------------------------------------------- roles x endpoints

def test_employee_gets_403_everywhere(f, world):
    w = world
    e = w["ea"]
    aid = w["att"][e.id]
    for method, path, body in [
        ("GET", "/security/overview", None), ("GET", "/security/live", None),
        ("GET", f"/security/attempts/{aid}/integrity", None), ("GET", "/security/incidents", None),
        ("GET", f"/security/incidents/{w['inc'][e.id]}", None),
        ("POST", f"/security/incidents/{w['inc'][e.id]}/resolve", {"status": "false_positive"}),
        ("POST", f"/security/incidents/{w['inc'][e.id]}/assign", {"reviewer_id": None}),
        ("POST", f"/security/incidents/{w['inc'][e.id]}/notes", {"body": "x"}),
        ("POST", f"/security/attempts/{aid}/force-submit", {"reason": "testing it"}),
        ("GET", "/security/reviewers", None), ("GET", "/security/review/cases", None),
        ("GET", "/security/reports", None), ("GET", "/security/evidence", None),
        ("POST", "/security/evidence/snapshot/1/link", None), ("GET", "/security/audit", None),
        ("GET", "/security/policy/defaults", None), ("GET", f"/assessments/{w['a']['id']}/integrity-policy", None),
    ]:
        f.api(method, path, e, 403, **({"json": body} if body is not None else {}))


def test_overview_live_and_incidents_are_scoped(f, admin, world):
    w = world
    for u in (admin, w["oadmin"]):
        ov = f.api("GET", "/security/overview", u, 200).json()
        assert ov["kpis"]["active_attempts"] == 2 and ov["kpis"]["proctored_active"] == 2
        assert ov["kpis"]["open_incidents"] == 2 and ov["kpis"]["active_exams"] == 1
        assert ov["status_breakdown"]["warning"] == 2
        assert {t["event_type"] for t in ov["by_type"]} == {"tab_switch"}
        assert len(ov["recent"]) == 2 and ov["trend"]
        live = f.api("GET", "/security/live", u, 200).json()
        assert len(live["attempts"]) == 2 and live["exams"][0]["in_progress"] == 2
        assert live["exams"][0]["assigned"] == 2
        assert {a["camera"] for a in live["attempts"]} == {"on"} and live["attempts"][0]["warnings"] == 1
    # Department head: only Alpha's person; manager: only their report.
    for u, emp in ((w["head"], w["ea"]), (w["lead"], w["eb"])):
        ov = f.api("GET", "/security/overview", u, 200).json()
        assert ov["kpis"]["active_attempts"] == 1 and ov["kpis"]["open_incidents"] == 1
        items = f.api("GET", "/security/incidents", u, 200).json()
        assert items["total"] == 1 and items["items"][0]["user_id"] == emp.id
        live = f.api("GET", "/security/live", u, 200).json()
        assert [a["user_id"] for a in live["attempts"]] == [emp.id] and live["exams"][0]["assigned"] == 1
    # A reviewer with nothing assigned sees nothing.
    assert f.api("GET", "/security/incidents", w["rev"], 200).json()["total"] == 0
    assert f.api("GET", "/security/live", w["rev"], 200).json()["attempts"] == []
    # Filters, department filter and the incident shape.
    page = f.api("GET", f"/security/incidents?department_id={w['dbb']['id']}&severity=medium&status=pending",
                 admin, 200).json()
    assert page["total"] == 1 and set(page) >= {"items", "total", "page", "page_size", "total_pages"}
    i = page["items"][0]
    assert i["employee"] == "Emp Beta" and i["department"] == "Beta" and i["label"] == "Tab switch"
    assert i["source"] == "browser" and i["action_taken"] == "warn" and i["status"] == "pending"
    assert i["assessment_id"] == w["a"]["id"] and i["evidence"] == []
    assert f.api("GET", "/security/incidents?q=alpha", admin, 200).json()["total"] == 1
    f.api("GET", "/security/incidents?severity=extreme", admin, 422)


def test_overview_attempt_figures_follow_every_filter(f, admin, world):
    w = world
    one = f.api("GET", f"/security/overview?user_id={w['ea'].id}", admin, 200).json()
    assert one["kpis"]["active_attempts"] == 1 and one["kpis"]["open_incidents"] == 1
    assert sum(one["status_breakdown"].values()) == 1
    other = f.assessment(admin, w["qids"], [w["ea"].id], name="Nobody sat this")
    none = f.api("GET", f"/security/overview?assessment_id={other['id']}", admin, 200).json()
    assert none["kpis"]["active_attempts"] == 0 and sum(none["status_breakdown"].values()) == 0


def test_dates_are_days_in_the_organisation_time_zone(f, admin, world, db):
    """01:30 on 9 December in India is still 8 December in UTC; it must count on the 9th."""
    from datetime import date
    ev = db.get(ProctoringEvent, world["inc"][world["ea"].id])
    ev.at = ist(2026, 12, 9, 1, 30)
    db.commit()
    day = str(date(2026, 12, 9))
    out = f.api("GET", f"/security/overview?start={day}&end={day}", admin, 200).json()
    assert [(d["date"], d["incidents"]) for d in out["trend"]] == [(day, 1)]
    assert f.api("GET", f"/security/incidents?start={day}&end={day}", admin, 200).json()["total"] == 1
    assert f.api("GET", "/security/incidents?start=2026-12-08&end=2026-12-08", admin, 200).json()["total"] == 0


def test_guessed_ids_answer_404_and_are_recorded(f, admin, world, db):
    w = world
    other_att, other_inc = w["att"][w["eb"].id], w["inc"][w["eb"].id]
    f.api("GET", f"/security/attempts/{other_att}/integrity", w["head"], 404)
    f.api("GET", f"/security/incidents/{other_inc}", w["head"], 404)
    assert _unauth(db, w["head"].id) == 2
    f.api("GET", f"/security/attempts/{other_att}/integrity", w["rev"], 404)
    assert _unauth(db, w["rev"].id) == 1
    # In scope: fine. Unknown ids: 404 as well.
    f.api("GET", f"/security/attempts/{w['att'][w['ea'].id]}/integrity", w["head"], 200)
    f.api("GET", "/security/attempts/99999/integrity", admin, 404)
    # An employee probing someone else's attempt (403) is recorded too; the victim's attempt is untouched.
    f.api("GET", f"/attempts/{other_att}", w["ea"], 403)
    assert _unauth(db, w["ea"].id) == 1
    ev = db.scalar(select(ProctoringEvent).where(ProctoringEvent.event_type == "unauthorized_access",
                                                 ProctoringEvent.user_id == w["ea"].id))
    assert ev.attempt_id is None and ev.severity == "high" and ev.details["target_id"] == other_att
    # Recorded once per target per minute (no flood).
    f.api("GET", f"/attempts/{other_att}", w["ea"], 403)
    assert _unauth(db, w["ea"].id) == 1
    # Admin sees the probe as an incident of the actor.
    found = f.api("GET", f"/security/incidents?event_type=unauthorized_access&user_id={w['ea'].id}", admin, 200).json()
    assert found["total"] == 1 and found["items"][0]["source"] == "server"


def test_reviewer_works_assigned_cases_only(f, admin, world, db):
    w = world
    ia, ib = w["inc"][w["ea"].id], w["inc"][w["eb"].id]
    revs = f.api("GET", "/security/reviewers", admin, 200).json()
    assert any(r["id"] == w["rev"].id and r["open_cases"] == 0 for r in revs)
    f.api("GET", "/security/reviewers", w["head"], 403)
    f.api("POST", f"/security/incidents/{ia}/assign", w["head"], 403, json={"reviewer_id": w["rev"].id})
    f.api("POST", f"/security/incidents/{ia}/assign", admin, 422, json={"reviewer_id": w["head"].id})  # not a reviewer
    out = f.api("POST", f"/security/incidents/{ia}/assign", admin, 200, json={"reviewer_id": w["rev"].id}).json()
    assert out["assigned_to"] == w["rev"].id and out["assigned_to_name"] == "Reviewer One"
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "incident.assign")) == 1
    cases = f.api("GET", "/security/review/cases", w["rev"], 200).json()
    assert [c["id"] for c in cases["items"]] == [ia]
    assert f.api("GET", "/security/review/cases", admin, 200).json()["total"] == 2  # manage: assigned + unassigned
    assert f.api("GET", "/security/incidents", w["rev"], 200).json()["total"] == 1
    f.api("GET", f"/security/attempts/{w['att'][w['ea'].id]}/integrity", w["rev"], 200)
    f.api("GET", f"/security/incidents/{ib}", w["rev"], 404)
    f.api("POST", f"/security/incidents/{ib}/resolve", w["rev"], 404, json={"status": "false_positive"})
    # Department head sees the incident but cannot act on it.
    f.api("POST", f"/security/incidents/{ia}/resolve", w["head"], 403, json={"status": "false_positive"})
    f.api("POST", f"/security/incidents/{ia}/resolve", w["rev"], 422, json={"status": "confirmed"})  # note required
    f.api("POST", f"/security/incidents/{ia}/resolve", w["rev"], 422, json={"status": "dismissed", "note": "x"})
    note = f.api("POST", f"/security/incidents/{ia}/notes", w["rev"], 201, json={"body": "Looked at the timeline"}).json()
    assert note["author"] == "Reviewer One"
    res = f.api("POST", f"/security/incidents/{ia}/resolve", w["rev"], 200,
                json={"status": "technical_issue", "note": "Notification popup"}).json()
    assert res["status"] == "technical_issue" and res["resolved_by_name"] == "Reviewer One" and res["resolved_at"]
    detail = f.api("GET", f"/security/incidents/{ia}", w["rev"], 200).json()
    assert [n["body"] for n in detail["notes"]] == ["Looked at the timeline", "Notification popup"]
    assert [h["action"] for h in detail["history"]] == ["incident.assign", "incident.note", "incident.resolve"]
    assert any(t["kind"] == "event" and t["type"] == "tab_switch" for t in detail["timeline"])
    db.expire_all()
    assert db.get(Attempt, w["att"][w["ea"].id]).integrity_status == "resolved"


def test_force_submit_is_idempotent_and_audited(f, admin, world, db):
    w = world
    aid = w["att"][w["ea"].id]
    f.api("POST", f"/security/attempts/{aid}/force-submit", admin, 422, json={"reason": "no"})
    f.api("POST", f"/security/attempts/{aid}/force-submit", w["head"], 403, json={"reason": "suspicious"})
    st = f.api("POST", f"/security/attempts/{aid}/force-submit", w["oadmin"], 200,
               json={"reason": "Candidate left the room"}).json()
    assert st["forced"] is True and st["attempt"]["submit_reason"] == "admin" and st["questions"] == []
    assert st["attempt"]["status"] in ("submitted", "evaluated")
    again = f.api("POST", f"/security/attempts/{aid}/force-submit", admin, 200, json={"reason": "second click"}).json()
    assert again["forced"] is False and again["attempt"]["submit_reason"] == "admin"
    logs = list(db.scalars(select(AuditLog).where(AuditLog.action == "exam.force_submit")))
    assert len(logs) == 1 and logs[0].new_values["reason"] == "Candidate left the room"
    assert logs[0].actor_id == w["oadmin"].id
    # The employee's session is closed: further answers are refused.
    f.api("PUT", f"/attempts/{aid}/answers", w["ea"], 410, headers=_hdr(w["tokens"][aid]),
          json={"attempt_question_id": 1, "selected_option_ids": []})
    integ = f.api("GET", f"/security/attempts/{aid}/integrity", admin, 200).json()
    assert any(t["type"] == "exam.force_submit" for t in integ["timeline"])


def test_status_transitions_risk_and_correlation(f, admin, world, db):
    w = world
    e = w["ea"]
    aid = w["att"][e.id]
    integ = f.api("GET", f"/security/attempts/{aid}/integrity", admin, 200).json()
    assert integ["status"] == "warning" and integ["risk_score"] > 0
    assert integ["policy"]["mode"] == "proctored" and integ["policy"]["tab_switch"]["warn_after"] == 1
    # Voice within 60 s of a tab switch: correlated signal; AI indicator opens a review item -> needs_review.
    clock.set_now(ist(2026, 12, 7, 10, 2, 30))
    _ev(f, e, w, aid, "voice_detected", source="ai", confidence=0.9)
    integ = f.api("GET", f"/security/attempts/{aid}/integrity", admin, 200).json()
    keys = {s["key"] for s in integ["signals"]}
    assert "correlation:focus_loss+voice_detected" in keys and "type:tab_switch" in keys
    assert integ["status"] == "needs_review"
    before = integ["risk_score"]
    db.expire_all()
    assert db.get(Attempt, aid).integrity_status == "needs_review"
    # Classify everything: open review items close, status resolved, discounted events leave the score.
    for i in f.api("GET", f"/security/incidents?user_id={e.id}", admin, 200).json()["items"]:
        f.api("POST", f"/security/incidents/{i['id']}/resolve", admin, 200, json={"status": "false_positive"})
    integ = f.api("GET", f"/security/attempts/{aid}/integrity", admin, 200).json()
    assert integ["status"] == "resolved" and integ["risk_score"] < before
    assert not db.scalar(select(ReviewQueueItem.id).where(ReviewQueueItem.attempt_id == aid,
                                                          ReviewQueueItem.status == "open"))
    # An escalation reopens review.
    first = f.api("GET", f"/security/incidents?user_id={e.id}", admin, 200).json()["items"][0]
    f.api("POST", f"/security/incidents/{first['id']}/resolve", admin, 200, json={"status": "escalated", "note": "look again"})
    assert f.api("GET", f"/security/attempts/{aid}/integrity", admin, 200).json()["status"] == "needs_review"
    # Reports reflect the classification (one false positive, one escalated, one pending).
    rep = f.api("GET", "/security/reports", admin, 200).json()
    assert rep["totals"]["incidents"] == 3 and rep["totals"]["false_positive"] == 1
    assert rep["totals"]["unresolved"] == 2 and rep["by_type"]
    assert {d["department"] for d in rep["by_department"]} == {"Alpha", "Beta"}
    assert rep["by_employee"][0]["employee"] == "Emp Alpha"
    assert f.api("GET", "/security/reports", w["head"], 200).json()["totals"]["incidents"] == 2


def test_new_proctored_attempt_is_monitoring_and_normal_is_clean(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 9, 0))
    e1, e2 = f.user("m1@test.local"), f.user("m2@test.local")
    qids = [f.question(admin, f"M q {i}", ["A", "B"], [0])["id"] for i in range(2)]
    pa = f.assessment(admin, qids, [e1.id], mode="proctored")
    na = f.assessment(admin, qids, [e2.id])
    pi = f.schedule_once(admin, pa["id"], "2026-12-07T10:00", 60)
    ni = f.schedule_once(admin, na["id"], "2026-12-07T10:00", 60)
    clock.set_now(ist(2026, 12, 7, 10, 1))
    f.api("POST", f"/exams/{pi['id']}/device-check", e1, 200, json={"camera_ok": True, "microphone_ok": True,
                                                                    "consent_given": True})
    p = f.api("POST", f"/exams/{pi['id']}/start", e1, 200).json()
    n = f.api("POST", f"/exams/{ni['id']}/start", e2, 200).json()
    assert db.get(Attempt, p["attempt"]["id"]).integrity_status == "monitoring"
    f.api("POST", f"/attempts/{n['attempt']['id']}/submit", e2, 200, headers=_hdr(n["session_token"]))
    db.expire_all()
    assert db.get(Attempt, n["attempt"]["id"]).integrity_status == "clean"
    # Proctored, a logged-only event, then submitted: clean.
    _ev(f, e1, p["session_token"], p["attempt"]["id"], "copy_attempt")
    f.api("POST", f"/attempts/{p['attempt']['id']}/submit", e1, 200, headers=_hdr(p["session_token"]))
    db.expire_all()
    assert db.get(Attempt, p["attempt"]["id"]).integrity_status == "clean"


# --------------------------------------------------------------------------- evidence

def _snapshot(f, w, emp):
    aid = w["att"][emp.id]
    return f.api("POST", f"/attempts/{aid}/snapshots", emp, 201, headers=_hdr(w["tokens"][aid]),
                 data={"event_id": str(w["inc"][emp.id]), "capture_ok": "true"},
                 files={"file": ("s.jpg", JPEG, "image/jpeg")}).json()["id"]


def test_signed_evidence_links(f, admin, world, db):
    w = world
    sid = _snapshot(f, w, w["ea"])
    _snapshot(f, w, w["eb"])
    inc = f.api("GET", f"/security/incidents/{w['inc'][w['ea'].id]}", admin, 200).json()["incident"]
    assert inc["evidence"] == [{"id": sid, "kind": "snapshot", "captured_at": inc["evidence"][0]["captured_at"],
                                "deleted": False}]
    lst = f.api("GET", "/security/evidence", admin, 200).json()
    assert lst["total"] == 2 and lst["items"][0]["kind"] == "snapshot" and lst["items"][0]["event_type"] == "tab_switch"
    assert "storage_key" not in lst["items"][0]
    assert f.api("GET", "/security/evidence", w["rev"], 200).json()["total"] == 0
    f.api("GET", "/security/evidence", w["head"], 403)  # no evidence.view
    f.api("POST", f"/security/evidence/snapshot/{sid}/link", w["head"], 403)
    f.api("POST", f"/security/evidence/snapshot/{sid}/link", w["rev"], 404)  # not assigned: as if unknown
    link = f.api("POST", f"/security/evidence/snapshot/{sid}/link", admin, 200,
                 headers={"User-Agent": "IntegrityTest/1.0"}).json()
    assert link["url"].startswith("/api/evidence/signed/")
    r = f.client.get(link["url"])  # no bearer: the token is the credential
    assert r.status_code == 200 and r.content == JPEG and "no-store" in r.headers["cache-control"]
    # Tampered signature or payload -> 403; another user's session -> 403 (and recorded).
    token = link["url"].rsplit("/", 1)[1]
    body, sig = token.split(".")
    assert f.client.get(f"/api/evidence/signed/{body}.{sig[:-2]}AA").status_code == 403
    assert f.client.get(f"/api/evidence/signed/{body[:-2]}xx.{sig}").status_code == 403
    assert f.client.get("/api/evidence/signed/garbage").status_code == 403
    assert f.client.get(link["url"], headers=f.headers(w["eb"])).status_code == 403
    assert _unauth(db, w["eb"].id) == 1
    # Expired after 60 s -> 410.
    clock.set_now(clock.now() + timedelta(seconds=61))
    assert f.client.get(link["url"]).status_code == 410
    db.expire_all()
    actions = [a.action for a in db.scalars(select(AuditLog).where(AuditLog.action.like("evidence.%"))
                                            .order_by(AuditLog.id))]
    assert actions == ["evidence.link", "evidence.access"]
    lk = db.scalar(select(AuditLog).where(AuditLog.action == "evidence.link"))
    assert lk.user_agent == "IntegrityTest/1.0" and lk.actor_id == admin.id
    # The audit endpoint: category filter, user agent, envelope; audit.view only.
    au = f.api("GET", "/security/audit?category=evidence", admin, 200).json()
    assert au["total"] == 2 and {i["action"] for i in au["items"]} == {"evidence.link", "evidence.access"}
    assert any(i["user_agent"] == "IntegrityTest/1.0" for i in au["items"])
    assert f.api("GET", "/security/audit?category=proctoring", w["oadmin"], 200).json()["total"] >= 2  # consent
    f.api("GET", "/security/audit?category=nope", admin, 422)
    f.api("GET", "/security/audit", w["head"], 403)


def test_signed_link_dies_with_access(f, admin, world, db):
    """A link only works while its user still has the evidence in scope."""
    w = world
    sid = _snapshot(f, w, w["ea"])
    f.api("POST", f"/security/incidents/{w['inc'][w['ea'].id]}/assign", admin, 200, json={"reviewer_id": w["rev"].id})
    link = f.api("POST", f"/security/evidence/snapshot/{sid}/link", w["rev"], 200).json()
    assert f.client.get(link["url"]).status_code == 200
    f.api("POST", f"/security/incidents/{w['inc'][w['ea'].id]}/assign", admin, 200, json={"reviewer_id": None})
    assert f.client.get(link["url"]).status_code == 403

"""D-009 reviewer least privilege and related security items: assignment-scoped Assessment Reviewers, role x
endpoint access, list totals without unassigned cases, audited evidence access, snapshot validation (S-008/S-009),
answer-key holders never sit an exam (S-012), exam session takeover and consent refusal."""
import pytest
from sqlalchemy import func, select

from app.core import clock
from app.core.permissions import ORG_WIDE_ROLES, ROLE_DEFS
from app.models import AssessmentAssignment, AuditLog, ProctoringEvent, ReviewQueueItem

from .conftest import ist

JPEG = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + b"0" * 64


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
    rev1 = f.user("rev1@test.local", "Reviewer One", roles=("exam_reviewer",))
    rev2 = f.user("rev2@test.local", "Reviewer Two", roles=("exam_reviewer",))
    oadmin = f.user("oa@test.local", "Org Admin", roles=("org_admin",))
    qids = [f.question(admin, f"S q {i}", ["A", "B"], [0])["id"] for i in range(2)]
    a = f.assessment(admin, qids, [ea.id, eb.id], mode="proctored")
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 60)
    clock.set_now(ist(2026, 12, 7, 10, 1))
    att, snaps, items, tokens = {}, {}, {}, {}
    for e in (ea, eb):
        f.api("POST", f"/exams/{inst['id']}/device-check", e, 200,
              json={"camera_ok": True, "microphone_ok": True, "consent_given": True})
        st = f.api("POST", f"/exams/{inst['id']}/start", e, 200).json()
        aid = st["attempt"]["id"]
        hdr = {"X-Exam-Session": st["session_token"]}
        ev = f.api("POST", f"/attempts/{aid}/proctoring-events", e, 200, headers=hdr,
                   json={"event_type": "multiple_faces", "source": "ai", "confidence": 0.7}).json()
        assert ev["action"] == "logged"  # AI findings never sanction
        snaps[e.id] = f.api("POST", f"/attempts/{aid}/snapshots", e, 201, headers=hdr, data={"event_id": ev["event_id"], "capture_ok": "true"},
                            files={"file": ("s.jpg", JPEG, "image/jpeg")}).json()["id"]
        att[e.id] = aid
        tokens[e.id] = st["session_token"]
        items[e.id] = db.scalar(select(ReviewQueueItem.id).where(ReviewQueueItem.attempt_id == aid))
    return dict(ea=ea, eb=eb, head=head, lead=lead, rev1=rev1, rev2=rev2, oadmin=oadmin, inst=inst, a=a, att=att,
                snaps=snaps, items=items, st=st, tokens=tokens)


def _submit_all(f, w):
    for e in (w["ea"], w["eb"]):
        aid = w["att"][e.id]
        st = f.api("POST", f"/attempts/{aid}/resume", e, 200).json()
        f.api("POST", f"/attempts/{aid}/submit", e, 200, headers={"X-Exam-Session": st["session_token"]})


def test_role_definitions():
    assert "exam_reviewer" not in ORG_WIDE_ROLES
    assert "employees.view" not in ROLE_DEFS["exam_reviewer"][1]


def test_reviewers_see_only_assigned_cases(f, admin, db, world):
    w = world
    r1, r2 = w["rev1"], w["rev2"]
    # Nothing assigned yet: unassigned cases are visible to org-wide reviewers only.
    assert f.api("GET", "/review-queue?page=1", r1, 200).json()["total"] == 0
    assert f.api("GET", "/review-queue?page=1", admin, 200).json()["total"] == 2
    f.api("POST", "/review-queue/assign", r1, 403, json={"item_ids": [w["items"][w["ea"].id]], "user_id": r1.id})
    f.api("POST", "/review-queue/assign", admin, 200, json={"item_ids": [w["items"][w["ea"].id]], "user_id": r1.id})
    f.api("POST", f"/review-queue/{w['items'][w['eb'].id]}/assign", admin, 200, json={"user_id": r2.id})
    f.api("POST", "/review-queue/assign", admin, 422, json={"item_ids": [w["items"][w["ea"].id]], "user_id": w["ea"].id})
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "review.assign")) == 2

    aa, ab = w["att"][w["ea"].id], w["att"][w["eb"].id]
    q1 = f.api("GET", "/review-queue?page=1", r1, 200).json()
    assert q1["total"] == 1 and q1["items"][0]["attempt_id"] == aa
    assert f.api("GET", "/review-queue?page=1", r2, 200).json()["items"][0]["attempt_id"] == ab
    f.api("GET", f"/attempts/{aa}/review", r1, 200)
    f.api("GET", f"/attempts/{ab}/review", r1, 403)
    f.api("GET", f"/attempts/{aa}/proctoring-events", r1, 200)
    f.api("GET", f"/attempts/{ab}/proctoring-events", r1, 403)
    f.api("POST", f"/review-queue/{w['items'][w['eb'].id]}/decision", r1, 403, json={"decision": "note", "note": "peek"})
    f.api("POST", f"/review-queue/{w['items'][w['ea'].id]}/decision", r1, 200, json={"decision": "note", "note": "seen"})
    _submit_all(f, w)
    res = f.api("GET", "/results?page=1", r1, 200).json()
    assert res["total"] == 1 and res["items"][0]["attempt_id"] == aa
    # Evidence: own case only, every view audited.
    before = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "evidence.access"))
    f.api("GET", f"/evidence/snapshots/{w['snaps'][w['ea'].id]}", r1, 200)
    f.api("GET", f"/evidence/snapshots/{w['snaps'][w['eb'].id]}", r1, 403)
    after = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "evidence.access"))
    assert after == before + 1
    # No directory access.
    f.api("GET", "/employees", r1, 403)
    f.api("GET", f"/employees/{w['eb'].id}", r1, 403)
    # Assessment lists are limited to assessments of assigned cases.
    assert [a["id"] for a in f.api("GET", "/assessments", r1, 200).json()] == [w["a"]["id"]]


def test_other_roles(f, admin, world):
    w = world
    aa, ab = w["att"][w["ea"].id], w["att"][w["eb"].id]
    sa = w["snaps"][w["ea"].id]
    _submit_all(f, w)
    # Super admin: everything.
    assert f.api("GET", "/results?page=1", admin, 200).json()["total"] == 2
    f.api("GET", f"/evidence/snapshots/{sa}", admin, 200)
    # Org admin: results org-wide, no review queue, no evidence.
    assert f.api("GET", "/results?page=1", w["oadmin"], 200).json()["total"] == 2
    f.api("GET", "/review-queue", w["oadmin"], 403)
    f.api("GET", f"/evidence/snapshots/{sa}", w["oadmin"], 403)
    # Department head: own department's results only; no queue, no evidence, out-of-scope attempt 403.
    hd = f.api("GET", "/results?page=1", w["head"], 200).json()
    assert hd["total"] == 1 and hd["items"][0]["attempt_id"] == aa
    f.api("GET", f"/attempts/{ab}/review", w["head"], 403)
    f.api("GET", f"/evidence/snapshots/{sa}", w["head"], 403)
    f.api("GET", "/review-queue", w["head"], 403)
    # Team lead: their report only.
    tl = f.api("GET", "/results?page=1", w["lead"], 200).json()
    assert tl["total"] == 1 and tl["items"][0]["attempt_id"] == ab
    f.api("GET", f"/attempts/{aa}/review", w["lead"], 403)
    # Employee: nothing of anyone's.
    for path in ("/review-queue", "/results", f"/attempts/{ab}/review", f"/attempts/{aa}/proctoring-events",
                 f"/evidence/snapshots/{sa}", "/assessments", "/instances"):
        f.api("GET", path, w["ea"], 403)


def test_snapshot_validation(f, admin, world):
    w = world
    e, aid = w["ea"], w["att"][w["ea"].id]
    other_ev = f.api("POST", f"/attempts/{w['att'][w['eb'].id]}/proctoring-events", w["eb"], 200,
                     headers={"X-Exam-Session": w["tokens"][w["eb"].id]},
                     json={"event_type": "window_blur"}).json()["event_id"]
    hdr = {"X-Exam-Session": w["tokens"][e.id]}
    f.api("POST", f"/attempts/{aid}/snapshots", e, 422, headers=hdr, data={"capture_ok": "true"},
          files={"file": ("s.png", JPEG, "image/png")})  # bytes are JPEG, declared PNG
    f.api("POST", f"/attempts/{aid}/snapshots", e, 422, headers=hdr, data={"capture_ok": "true", "event_id": str(other_ev)},
          files={"file": ("s.jpg", JPEG, "image/jpeg")})
    st = f.api("POST", f"/attempts/{aid}/resume", e, 200).json()
    f.api("POST", f"/attempts/{aid}/submit", e, 200, headers={"X-Exam-Session": st["session_token"]})
    f.api("POST", f"/attempts/{aid}/snapshots", e, 409, data={"capture_ok": "true"},
          files={"file": ("s.jpg", JPEG, "image/jpeg")})


def test_answer_key_holders_never_sit_exam_and_session_takeover(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 9, 0))
    qm = f.user("qm@test.local", "Question Manager", roles=("assessment_manager",))
    emp = f.user("tk@test.local", "Taker")
    qids = [f.question(admin, f"K q {i}", ["A", "B"], [0])["id"] for i in range(2)]
    a = f.assessment(admin, qids, [qm.id, emp.id])
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 60)
    assigned = set(db.scalars(select(AssessmentAssignment.user_id).where(AssessmentAssignment.instance_id == inst["id"])))
    assert assigned == {emp.id}
    clock.set_now(ist(2026, 12, 7, 10, 1))
    f.api("POST", f"/exams/{inst['id']}/start", qm, 403)
    # Second tab takes over: the first tab's session token can no longer save.
    t1 = f.api("POST", f"/exams/{inst['id']}/start", emp, 200).json()
    t2 = f.api("POST", f"/exams/{inst['id']}/start", emp, 200).json()
    assert t1["attempt"]["id"] == t2["attempt"]["id"] and t1["session_token"] != t2["session_token"]
    q = t1["questions"][0]
    body = {"attempt_question_id": q["id"], "selected_option_ids": [q["options"][0]["id"]]}
    old = f.api("PUT", f"/attempts/{t1['attempt']['id']}/answers", emp, 409, headers={"X-Exam-Session": t1["session_token"]},
                json=body).json()
    assert old == {"detail": "This examination is open in another tab or session.", "code": "session_superseded"}
    assert t2["attempt"]["deadline_at"] == t1["attempt"]["deadline_at"] and t2["resumed"] is True
    f.api("PUT", f"/attempts/{t1['attempt']['id']}/answers", emp, 200, headers={"X-Exam-Session": t2["session_token"]}, json=body)


def test_consent_refusal_records_no_incident(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 9, 0))
    emp = f.user("cr@test.local", "Consent Refuser")
    qids = [f.question(admin, f"C q {i}", ["A", "B"], [0])["id"] for i in range(2)]
    a = f.assessment(admin, qids, [emp.id], mode="proctored")
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 60)
    clock.set_now(ist(2026, 12, 7, 10, 1))
    f.api("POST", f"/exams/{inst['id']}/device-check", emp, 412,
          json={"camera_ok": True, "microphone_ok": True, "consent_given": False})
    f.api("POST", f"/exams/{inst['id']}/start", emp, 412)
    assert db.scalar(select(func.count()).select_from(ProctoringEvent)) == 0
    assert db.scalar(select(func.count()).select_from(ReviewQueueItem)) == 0


def test_reassignment_moves_access_and_is_audited(f, admin, db, world):
    w = world
    r1, r2 = w["rev1"], w["rev2"]
    item, aa, ab = w["items"][w["ea"].id], w["att"][w["ea"].id], w["att"][w["eb"].id]
    f.api("POST", "/review-queue/assign", admin, 200, json={"item_ids": [item], "user_id": r1.id})
    f.api("POST", f"/review-queue/{w['items'][w['eb'].id]}/assign", admin, 200, json={"user_id": r2.id})
    f.api("GET", f"/attempts/{aa}/review", r1, 200)
    f.api("GET", f"/attempts/{ab}/review", r1, 403)      # Reviewer B's case
    f.api("GET", f"/attempts/{aa + ab + 99}/review", r1, 404)  # nonexistent id
    f.api("POST", f"/review-queue/{item}/assign", admin, 200, json={"user_id": r2.id})  # A -> B
    f.api("GET", f"/attempts/{aa}/review", r1, 403)
    f.api("GET", f"/attempts/{aa}/review", r2, 200)
    f.api("GET", f"/review-queue/{item}/history", r1, 403)
    hist = f.api("GET", f"/review-queue/{item}/history", r2, 200).json()["history"]
    assert [(h["old"], h["new"]) for h in hist if h["action"] == "review.assign"] == [
        ({"assigned_to": None}, {"assigned_to": r1.id}), ({"assigned_to": r1.id}, {"assigned_to": r2.id})]
    # A token issued before the change is not a grant: authorisation is evaluated per request from the database.
    r2_headers = f.headers(r2)
    assert f.client.get(f"/api/attempts/{aa}/review", headers=r2_headers).status_code == 200
    f.api("POST", "/review-queue/assign", admin, 200, json={"item_ids": [item], "user_id": None})  # unassign
    assert f.client.get(f"/api/attempts/{aa}/review", headers=r2_headers).status_code == 403
    f.api("GET", f"/attempts/{aa}/review", r1, 403)
    f.api("GET", f"/attempts/{aa}/review", r2, 403)
    hist = f.api("GET", f"/review-queue/{item}/history", admin, 200).json()["history"]
    assert [h["new"] for h in hist if h["action"] == "review.assign"] == [
        {"assigned_to": r1.id}, {"assigned_to": r2.id}, {"assigned_to": None}]
    clock.set_now(ist(2026, 12, 20, 9, 0))
    load = {x["reviewer_id"]: x for x in f.api("GET", "/review-queue/workload?overdue_days=3", admin, 200).json()}
    rows = db.execute(select(ReviewQueueItem.assigned_to, ReviewQueueItem.status)).all()
    for uid, v in load.items():
        mine = [st for u, st in rows if u == uid]
        assert v["pending"] == sum(1 for st in mine if st != "resolved")
        assert v["completed"] == sum(1 for st in mine if st == "resolved")
    assert load[r2.id]["pending"] == 1 and load[r2.id]["overdue"] == 1 and load[None]["pending"] == 1
    f.api("GET", "/review-queue/workload", r2, 403)

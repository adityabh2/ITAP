"""Publication vs opening time (backend enforced), resume of an in-progress attempt (D-005) and department isolation
of assessment lists, details, sessions and results for scoped callers (D-008)."""
import pytest

from app.core import clock

from .conftest import ist


@pytest.fixture()
def two_depts(f, admin):
    clock.set_now(ist(2026, 12, 7, 9, 0))
    ops = f.api("POST", "/departments", admin, 201, json={"name": "Ops"}).json()
    fin = f.api("POST", "/departments", admin, 201, json={"name": "Finance"}).json()
    head_ops = f.user("hops@test.local", "Head Ops", roles=("department_head",), department_id=ops["id"])
    head_fin = f.user("hfin@test.local", "Head Fin", roles=("department_head",), department_id=fin["id"])
    f.api("PUT", f"/departments/{ops['id']}", admin, 200, json={"name": "Ops", "head_user_id": head_ops.id})
    f.api("PUT", f"/departments/{fin['id']}", admin, 200, json={"name": "Finance", "head_user_id": head_fin.id})
    e_ops = f.user("eops@test.local", "Emp Ops", department_id=ops["id"])
    e_fin = f.user("efin@test.local", "Emp Fin", department_id=fin["id"])
    q = [f.question(admin, f"Dept q {i}", ["A", "B"], [0])["id"] for i in range(2)]
    a_ops = f.api("POST", "/assessments", admin, 201, json={"name": "Ops secret exam", "settings": {
        "question_ids": q, "reminders_minutes": [], "result_policy": "immediate"}, "targets": {"user_ids": [e_ops.id]}}).json()
    a_fin = f.api("POST", "/assessments", admin, 201, json={"name": "Finance secret exam", "settings": {
        "question_ids": q, "reminders_minutes": [], "result_policy": "immediate"}, "targets": {"user_ids": [e_fin.id]}}).json()
    insts = {}
    for a in (a_ops, a_fin):
        f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
        insts[a["id"]] = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 60)
    clock.set_now(ist(2026, 12, 7, 10, 5))
    for emp, a in ((e_ops, a_ops), (e_fin, a_fin)):
        st = f.api("POST", f"/exams/{insts[a['id']]['id']}/start", emp, 200).json()
        f.api("POST", f"/attempts/{st['attempt']['id']}/submit", emp, 200, headers={"X-Exam-Session": st["session_token"]})
    return dict(head_ops=head_ops, head_fin=head_fin, a_ops=a_ops, a_fin=a_fin, insts=insts, e_ops=e_ops, e_fin=e_fin)


def test_department_head_sees_only_own_department(f, admin, two_depts):
    d = two_depts
    hd = d["head_ops"]
    names = [a["name"] for a in f.api("GET", "/assessments", hd, 200).json()]
    assert names == ["Ops secret exam"]
    page = f.api("GET", "/assessments?page=1", hd, 200).json()
    assert page["total"] == 1
    f.api("GET", f"/assessments/{d['a_ops']['id']}", hd, 200)
    f.api("GET", f"/assessments/{d['a_fin']['id']}", hd, 403)
    f.api("GET", f"/assessments/{d['a_fin']['id']}/adaptive-plan", hd, 403)
    inst_fin = d["insts"][d["a_fin"]["id"]]["id"]
    inst_ops = d["insts"][d["a_ops"]["id"]]["id"]
    assert [i["id"] for i in f.api("GET", "/instances", hd, 200).json()] == [inst_ops]
    assert f.api("GET", "/instances?page=1", hd, 200).json()["total"] == 1
    f.api("GET", f"/instances/{inst_fin}", hd, 403)
    f.api("GET", f"/instances/{inst_fin}/assignments", hd, 403)
    f.api("GET", f"/instances/{inst_fin}/allocation", hd, 403)
    det = f.api("GET", f"/instances/{inst_ops}", hd, 200).json()
    assert [p["full_name"] for p in det["assignments"]] == ["Emp Ops"] and det["assigned"] == 1
    res = f.api("GET", "/results?page=1", hd, 200).json()
    assert res["total"] == 1 and res["items"][0]["employee"] == "Emp Ops"
    # The other head sees the mirror image; the admin sees everything.
    assert [a["name"] for a in f.api("GET", "/assessments", d["head_fin"], 200).json()] == ["Finance secret exam"]
    assert f.api("GET", "/assessments?page=1", admin, 200).json()["total"] == 2
    assert f.api("GET", "/results?page=1", admin, 200).json()["total"] == 2


def test_publish_before_open_and_resume(f, admin):
    clock.set_now(ist(2026, 12, 7, 9, 0))
    emp = f.user("r@test.local", "Resume Person")
    q = [f.question(admin, f"R q {i}", ["A", "B"], [0])["id"] for i in range(2)]
    a = f.assessment(admin, q, [emp.id], duration_minutes=30)
    f.api("POST", f"/assessments/{a['id']}/schedules", admin, 201, json={
        "frequency": "once", "rule": {"once_at": "2026-12-07T12:00", "publish_at": "2026-12-07T11:00",
                                      "window_minutes": 120}, "timezone": "Asia/Kolkata"})
    inst = f.api("GET", f"/instances?assessment_id={a['id']}", admin, 200).json()[-1]
    # Before publication: invisible and cannot start.
    clock.set_now(ist(2026, 12, 7, 10, 59))
    assert f.api("GET", "/my/assessments", emp, 200).json()["items"] == []
    f.api("POST", f"/exams/{inst['id']}/start", emp, 403)
    # Published but not open: visible, cannot start yet.
    clock.set_now(ist(2026, 12, 7, 11, 30))
    items = f.api("GET", "/my/assessments", emp, 200).json()["items"]
    assert items[0]["phase"] == "upcoming" and items[0]["in_progress_attempt"] is None
    assert "not open yet" in f.api("POST", f"/exams/{inst['id']}/start", emp, 409).text
    brief = f.api("GET", f"/exams/{inst['id']}/briefing", emp, 200).json()
    assert brief["in_progress_attempt"] is None and brief["scoring_rules"]["lines"]
    # Open: start, save an answer, then "start" again is a resume of the same attempt.
    clock.set_now(ist(2026, 12, 7, 12, 0))
    st = f.api("POST", f"/exams/{inst['id']}/start", emp, 200).json()
    assert st["resumed"] is False
    q0 = st["questions"][0]
    f.api("PUT", f"/attempts/{st['attempt']['id']}/answers", emp, 200, headers={"X-Exam-Session": st["session_token"]},
          json={"attempt_question_id": q0["id"], "selected_option_ids": [q0["options"][1]["id"]]})
    f.api("POST", f"/attempts/{st['attempt']['id']}/navigate", emp, 200, headers={"X-Exam-Session": st["session_token"]},
          json={"position": 1, "marked_for_review": True})
    clock.set_now(ist(2026, 12, 7, 12, 10))
    info = f.api("GET", "/my/assessments", emp, 200).json()["items"][0]["in_progress_attempt"]
    assert info["attempt_id"] == st["attempt"]["id"] and info["deadline_at"] == st["attempt"]["deadline_at"]
    assert info["remaining_seconds"] == 20 * 60
    assert f.api("GET", f"/exams/{inst['id']}/briefing", emp, 200).json()["in_progress_attempt"] == info
    again = f.api("POST", f"/exams/{inst['id']}/start", emp, 200).json()
    assert again["resumed"] is True and again["attempt"]["id"] == st["attempt"]["id"]
    assert again["attempt"]["deadline_at"] == st["attempt"]["deadline_at"]
    assert again["questions"][0]["answer"]["selected"] == [q0["options"][1]["id"]]
    assert again["questions"][1]["answer"]["marked_for_review"] is True


def test_publish_never_after_opening_on_every_path(f, admin):
    clock.set_now(ist(2026, 12, 7, 9, 0))
    emp = f.user("pp@test.local", "Path Person")
    q = [f.question(admin, f"PP q {i}", ["A", "B"], [0])["id"] for i in range(2)]
    a = f.assessment(admin, q, [emp.id])
    msg = "publication time must be on or before the opening time"
    # 1. one-off schedule creation
    bad_once = {"frequency": "once", "rule": {"once_at": "2026-12-08T10:00", "publish_at": "2026-12-08T10:01",
                                               "window_minutes": 60}, "timezone": "Asia/Kolkata"}
    assert msg in f.api("POST", f"/assessments/{a['id']}/schedules", admin, 422, json=bad_once).text
    # 2. schedule edit
    good = {**bad_once, "rule": {**bad_once["rule"], "publish_at": "2026-12-08T09:00"}}
    sid = f.api("POST", f"/assessments/{a['id']}/schedules", admin, 201, json=good).json()["id"]
    assert msg in f.api("PUT", f"/schedules/{sid}", admin, 422, json=bad_once).text
    # 3. reschedule of an instance
    inst = f.api("GET", f"/instances?assessment_id={a['id']}", admin, 200).json()[-1]
    body = {"opens_at": ist(2026, 12, 9, 10, 0).isoformat(), "closes_at": ist(2026, 12, 9, 11, 0).isoformat(),
            "publish_at": ist(2026, 12, 9, 10, 30).isoformat()}
    assert msg in f.api("POST", f"/instances/{inst['id']}/reschedule", admin, 422, json=body).text
    f.api("POST", f"/instances/{inst['id']}/reschedule", admin, 422,
          json={**body, "closes_at": ist(2026, 12, 9, 9, 0).isoformat(), "publish_at": None})  # closes before opens
    # 4. recurring schedules: no fixed publish time, negative lead refused, every generated session publishes
    #    on or before it opens.
    rec = {"frequency": "daily", "rule": {"start_date": "2026-12-10", "end_date": "2026-12-12", "times": ["10:00"],
                                          "window_minutes": 60}, "timezone": "Asia/Kolkata"}
    f.api("POST", f"/assessments/{a['id']}/schedules", admin, 422,
          json={**rec, "rule": {**rec["rule"], "publish_at": "2026-12-10T11:00"}})
    f.api("POST", f"/assessments/{a['id']}/schedules", admin, 422,
          json={**rec, "rule": {**rec["rule"], "publish_lead_minutes": -30}})
    f.api("POST", f"/assessments/{a['id']}/schedules", admin, 201,
          json={**rec, "rule": {**rec["rule"], "publish_lead_minutes": 90}})
    for i in f.api("GET", f"/instances?assessment_id={a['id']}", admin, 200).json():
        assert i["publish_at"] <= i["opens_at"]
    # 5. cancellation from scheduled and published states
    sched = [i for i in f.api("GET", f"/instances?assessment_id={a['id']}", admin, 200).json() if i["lifecycle"] == "scheduled"]
    assert f.api("POST", f"/instances/{sched[0]['id']}/cancel", admin, 200).json()["lifecycle"] == "cancelled"
    pub = f.api("POST", f"/instances/{sched[1]['id']}/publish-now", admin, 200).json()
    assert pub["lifecycle"] == "published"
    assert f.api("POST", f"/instances/{pub['id']}/cancel", admin, 200).json()["lifecycle"] == "cancelled"

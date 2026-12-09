"""Regression tests for the scheduling / examination-lifecycle defects found by the QA toolset
(backend/scripts/qa, docs/SCHEDULING_TEST_REPORT.md). Every instant is controlled with clock.set_now."""
from datetime import timedelta

from sqlalchemy import select

from app.core import clock
from app.models import AssessmentAssignment, AssessmentInstance, EmailNotificationJob, User
from app.services import scheduler
from app.workers import worker

from .conftest import ist


def _setup(f, admin, n_emps=3, **settings):
    emps = [f.user(f"qa{i}@test.local", f"QA Person {i}") for i in range(n_emps)]
    q = [f.question(admin, f"QA regression q {i}", ["A", "B"], [0])["id"] for i in range(2)]
    a = f.assessment(admin, q, [e.id for e in emps], **settings)
    return a, emps


def _insts(f, admin, aid):
    return f.api("GET", f"/instances?assessment_id={aid}", admin, 200).json()


def _mails(db, iid, template=None):
    db.expire_all()
    rows = list(db.scalars(select(EmailNotificationJob).where(EmailNotificationJob.dedupe_key.like(f"email:%:{iid}:%"))))
    return [m for m in rows if m.dedupe_key.split(":")[2] == str(iid)
            and (template is None or m.template_code == template)]


def test_exact_second_boundaries(f, admin):
    """Publication, opening and closing one second before / exactly at / one second after."""
    clock.set_now(ist(2026, 12, 7, 9, 0))
    a, emps = _setup(f, admin, n_emps=6)
    f.api("POST", f"/assessments/{a['id']}/schedules", admin, 201, json={
        "frequency": "once", "rule": {"once_at": "2026-12-07T10:00:00", "publish_at": "2026-12-07T09:30:00",
                                      "window_minutes": 30}, "timezone": "Asia/Kolkata"})
    iid = _insts(f, admin, a["id"])[-1]["id"]
    P, OPEN, C = ist(2026, 12, 7, 9, 30), ist(2026, 12, 7, 10, 0), ist(2026, 12, 7, 10, 30)
    one = timedelta(seconds=1)

    def visible(e):
        return iid in [i["instance_id"] for i in f.api("GET", "/my/assessments", e, 200).json()["items"]]

    clock.set_now(P - one)
    assert not visible(emps[0])
    f.api("POST", f"/exams/{iid}/start", emps[0], 403)
    clock.set_now(P)
    assert visible(emps[0])
    clock.set_now(P + one)
    assert visible(emps[0])
    clock.set_now(OPEN - one)
    assert "not open yet" in f.api("POST", f"/exams/{iid}/start", emps[0], 409).text
    clock.set_now(OPEN)
    f.api("POST", f"/exams/{iid}/start", emps[0], 200)
    clock.set_now(OPEN + one)
    f.api("POST", f"/exams/{iid}/start", emps[1], 200)
    clock.set_now(C - one)
    st = f.api("POST", f"/exams/{iid}/start", emps[2], 200).json()
    assert st["attempt"]["deadline_at"] == C.isoformat() and st["attempt"]["deadline_reason"] == "window_close"
    clock.set_now(C)
    assert "closed" in f.api("POST", f"/exams/{iid}/start", emps[3], 409).text
    clock.set_now(C + one)
    f.api("POST", f"/exams/{iid}/start", emps[4], 409)


def test_cancelled_occurrence_is_not_regenerated(f, admin, db):
    """QA-D1: the scheduler revived every cancelled future instance (single occurrences of a series and one-off
    sessions) on its next run, and so did re-publishing the assessment."""
    clock.set_now(ist(2026, 12, 7, 9, 0))
    a, emps = _setup(f, admin)
    sid = f.api("POST", f"/assessments/{a['id']}/schedules", admin, 201, json={
        "frequency": "daily", "rule": {"start_date": "2026-12-08", "end_date": "2026-12-10", "times": ["10:00"],
                                       "window_minutes": 60}, "timezone": "Asia/Kolkata"}).json()["id"]
    f.api("POST", f"/assessments/{a['id']}/schedules", admin, 201, json={
        "frequency": "once", "rule": {"once_at": "2026-12-09T15:00", "window_minutes": 60}, "timezone": "Asia/Kolkata"})
    insts = _insts(f, admin, a["id"])
    series = [i for i in insts if i["schedule_id"] == sid]
    one_off = next(i for i in insts if i["schedule_id"] != sid)
    f.api("POST", f"/instances/{series[1]['id']}/cancel", admin, 200)
    f.api("POST", f"/instances/{one_off['id']}/cancel", admin, 200)
    worker.tick(db, slow=True)  # run_schedules
    f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)  # re-publish regenerates active schedules
    worker.tick(db, slow=True)
    db.expire_all()
    for iid in (series[1]["id"], one_off["id"]):
        assert db.get(AssessmentInstance, iid).status == "cancelled"
        assert {x.status for x in db.scalars(select(AssessmentAssignment).where(
            AssessmentAssignment.instance_id == iid))} == {"cancelled"}
    assert [db.get(AssessmentInstance, i["id"]).status for i in series] == ["scheduled", "cancelled", "scheduled"]
    # Editing the schedule still replaces its future occurrences (same keys are re-used, not duplicated) ...
    out = f.api("PUT", f"/schedules/{sid}", admin, 200, json={
        "frequency": "daily", "rule": {"start_date": "2026-12-08", "end_date": "2026-12-10", "times": ["10:00"],
                                       "window_minutes": 90}, "timezone": "Asia/Kolkata"}).json()
    assert out["future_instances_replaced"] == 2
    db.expire_all()
    rows = list(db.scalars(select(AssessmentInstance).where(AssessmentInstance.schedule_id == sid)
                           .order_by(AssessmentInstance.opens_at)))
    assert len(rows) == 3
    # ... the occurrence that was cancelled by hand stays cancelled; the others carry the new 90-minute window.
    assert [r.status for r in rows] == ["scheduled", "cancelled", "scheduled"]
    assert clock.aware(rows[0].closes_at) == ist(2026, 12, 8, 11, 30)


def test_reschedule_replaces_reminders_and_emails_assignees(f, admin, db):
    """QA-D2: rescheduling left the old reminder e-mails queued at the old times and queued none for the new time."""
    clock.set_now(ist(2026, 12, 7, 9, 0))
    a, emps = _setup(f, admin, reminders_minutes=[60, 30])
    inst = f.schedule_once(admin, a["id"], "2026-12-07T12:00", 60)
    iid = inst["id"]
    old = _mails(db, iid, "assessment_reminder")
    assert len(old) == 6 and {clock.aware(m.send_after) for m in old} == {ist(2026, 12, 7, 11, 0), ist(2026, 12, 7, 11, 30)}
    f.api("POST", f"/instances/{iid}/reschedule", admin, 200, json={
        "opens_at": ist(2026, 12, 7, 16, 0).isoformat(), "closes_at": ist(2026, 12, 7, 17, 0).isoformat()})
    rem = _mails(db, iid, "assessment_reminder")
    queued = [m for m in rem if m.status == "queued"]
    assert {m.id for m in rem if m.status == "cancelled"} == {m.id for m in old}
    assert len(queued) == 6
    assert {clock.aware(m.send_after) for m in queued} == {ist(2026, 12, 7, 15, 0), ist(2026, 12, 7, 15, 30)}
    assert all("04:00 PM" in m.context["opens_at"] for m in queued)
    resched = _mails(db, iid, "assessment_rescheduled")
    assert sorted(m.user_id for m in resched) == sorted(e.id for e in emps)
    # Rescheduling again to the same time is idempotent; a second real move replaces the reminders again.
    f.api("POST", f"/instances/{iid}/reschedule", admin, 200, json={
        "opens_at": ist(2026, 12, 7, 16, 0).isoformat(), "closes_at": ist(2026, 12, 7, 17, 0).isoformat()})
    assert len([m for m in _mails(db, iid, "assessment_reminder") if m.status == "queued"]) == 6
    # The unsent publication / assignment e-mail now carries the new times too.
    assign = _mails(db, iid, "assessment_assigned")
    assert assign and all("04:00 PM" in m.context["opens_at"] for m in assign)


def test_cancel_withdraws_pending_emails_and_announces_cancellation(f, admin, db):
    """QA-D3: cancelling left reminder e-mails queued (employees would be reminded about a cancelled session) and
    never queued the existing 'assessment_cancelled' e-mail."""
    clock.set_now(ist(2026, 12, 7, 9, 0))
    a, emps = _setup(f, admin, reminders_minutes=[60])
    inst = f.schedule_once(admin, a["id"], "2026-12-07T12:00", 60)
    f.api("POST", f"/instances/{inst['id']}/cancel", admin, 200)
    mails = _mails(db, inst["id"])
    assert not [m for m in mails if m.status == "queued" and m.template_code != "assessment_cancelled"]
    assert sorted(m.user_id for m in mails if m.template_code == "assessment_cancelled") == sorted(e.id for e in emps)
    # A schedule that is deactivated withdraws the e-mails of its future sessions as well.
    sid = f.api("POST", f"/assessments/{a['id']}/schedules", admin, 201, json={
        "frequency": "once", "rule": {"once_at": "2026-12-08T12:00", "window_minutes": 60},
        "timezone": "Asia/Kolkata"}).json()["id"]
    iid2 = next(i["id"] for i in _insts(f, admin, a["id"]) if i["schedule_id"] == sid)
    f.api("POST", f"/schedules/{sid}/deactivate", admin, 200)
    assert not [m for m in _mails(db, iid2) if m.status == "queued" and m.template_code != "assessment_cancelled"]
    # An unpublished session: nobody was told, so nobody gets a cancellation e-mail.
    b = f.api("POST", "/assessments", admin, 201, json={
        "name": "B", "settings": {"question_ids": a["settings"]["question_ids"], "reminders_minutes": [60]},
        "targets": {"user_ids": [emps[0].id]}}).json()
    f.api("POST", f"/assessments/{b['id']}/publish", admin, 200)
    f.api("POST", f"/assessments/{b['id']}/schedules", admin, 201, json={
        "frequency": "once", "rule": {"once_at": "2026-12-09T12:00", "publish_at": "2026-12-09T11:00",
                                      "window_minutes": 60}, "timezone": "Asia/Kolkata"})
    iid3 = _insts(f, admin, b["id"])[-1]["id"]
    f.api("POST", f"/instances/{iid3}/cancel", admin, 200)
    assert _mails(db, iid3) == []


def test_finished_or_cancelled_sessions_cannot_be_cancelled_or_rescheduled(f, admin, db):
    """QA-D4: a closed session could be cancelled (rewriting history: missed -> cancelled) or rescheduled into a new
    window (which re-opened it: an employee marked 'missed' could then start); a cancelled one could be rescheduled."""
    clock.set_now(ist(2026, 12, 7, 9, 0))
    a, emps = _setup(f, admin)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T10:00", 30)
    clock.set_now(ist(2026, 12, 7, 10, 31))
    worker.tick(db, slow=False)
    body = {"opens_at": ist(2026, 12, 7, 10, 30).isoformat(), "closes_at": ist(2026, 12, 7, 12, 0).isoformat()}
    assert "completed" in f.api("POST", f"/instances/{inst['id']}/cancel", admin, 409).text
    f.api("POST", f"/instances/{inst['id']}/reschedule", admin, 409, json=body)
    f.api("POST", f"/exams/{inst['id']}/start", emps[0], 409)
    db.expire_all()
    assert {x.status for x in db.scalars(select(AssessmentAssignment).where(
        AssessmentAssignment.instance_id == inst["id"]))} == {"missed"}
    # Window passed but the worker has not processed it yet: still history.
    inst2 = f.schedule_once(admin, a["id"], "2026-12-07T11:00", 10)
    clock.set_now(ist(2026, 12, 7, 11, 10))
    f.api("POST", f"/instances/{inst2['id']}/cancel", admin, 409)
    # Cancelled: cannot be cancelled again or rescheduled.
    inst3 = f.schedule_once(admin, a["id"], "2026-12-08T10:00", 30)
    f.api("POST", f"/instances/{inst3['id']}/cancel", admin, 200)
    f.api("POST", f"/instances/{inst3['id']}/cancel", admin, 409)
    f.api("POST", f"/instances/{inst3['id']}/reschedule", admin, 409, json={
        "opens_at": ist(2026, 12, 8, 12, 0).isoformat(), "closes_at": ist(2026, 12, 8, 13, 0).isoformat()})
    # Unchanged rule: an open session without attempts may still be rescheduled or cancelled.
    f.schedule_once(admin, a["id"], "2026-12-07T11:05", 60)
    inst4 = max(_insts(f, admin, a["id"]), key=lambda i: i["id"])
    f.api("POST", f"/instances/{inst4['id']}/reschedule", admin, 200, json={
        "opens_at": ist(2026, 12, 7, 13, 0).isoformat(), "closes_at": ist(2026, 12, 7, 14, 0).isoformat()})


def test_manual_assign_rejects_ineligible_people(f, admin, db):
    """QA-D5: POST /instances/{id}/assign assigned deactivated and pending-invitation accounts (the scheduler
    excludes them)."""
    clock.set_now(ist(2026, 12, 7, 9, 0))
    a, emps = _setup(f, admin)
    inst = f.schedule_once(admin, a["id"], "2026-12-07T12:00", 60)
    gone = f.user("gone@test.local", "Gone")
    pending = f.user("pending@test.local", "Pending")
    new = f.user("new@test.local", "New")
    db.get(User, gone.id).status = "inactive"
    db.get(User, pending.id).status = "invited"
    db.commit()
    r = f.api("POST", f"/instances/{inst['id']}/assign", admin, 422, json={"user_ids": [gone.id, new.id]})
    assert str(gone.id) in r.text
    f.api("POST", f"/instances/{inst['id']}/assign", admin, 422, json={"user_ids": [pending.id]})
    f.api("POST", f"/instances/{inst['id']}/assign", admin, 422, json={"user_ids": [999999]})
    assert f.api("GET", f"/instances/{inst['id']}", admin, 200).json()["assigned"] == 3
    assert f.api("POST", f"/instances/{inst['id']}/assign", admin, 200,
                 json={"user_ids": [new.id, new.id, emps[0].id]}).json()["assigned"] == 1


def test_custom_schedule_occurrence_limit(f, admin):
    """QA-D6: an occurrence limit (max_occurrences) was silently ignored; it is now validated and honoured."""
    clock.set_now(ist(2026, 12, 7, 9, 0))
    a, _ = _setup(f, admin)
    base = {"start_date": "2026-12-08", "interval_days": 2, "times": ["10:00", "15:00"], "window_minutes": 30}
    for bad in (0, -1, "x", 1001):
        f.api("POST", f"/assessments/{a['id']}/schedules", admin, 422,
              json={"frequency": "custom", "rule": {**base, "max_occurrences": bad}})
    f.api("POST", f"/assessments/{a['id']}/schedules", admin, 201,
          json={"frequency": "custom", "rule": {**base, "max_occurrences": 3, "excluded_dates": ["2026-12-10"]},
                "timezone": "Asia/Kolkata"})
    keys = [i["occurrence_key"] for i in _insts(f, admin, a["id"])]
    # 3 occurrence days (an excluded day does not count), each with both times.
    assert keys == ["2026-12-08T10:00", "2026-12-08T15:00", "2026-12-12T10:00", "2026-12-12T15:00",
                    "2026-12-14T10:00", "2026-12-14T15:00"]
    # Later scheduler runs (the horizon moving on) never go past the limit.
    clock.set_now(ist(2026, 12, 20, 9, 0))
    from app.models import AssessmentSchedule
    db = f.db
    for s in db.scalars(select(AssessmentSchedule)):
        scheduler.generate_for_schedule(db, s)
    assert len(_insts(f, admin, a["id"])) == 6


def test_archived_assessment_cannot_be_published_or_scheduled(f, admin):
    """QA-D7: publishing an archived assessment silently un-archived it."""
    clock.set_now(ist(2026, 12, 7, 9, 0))
    a, _ = _setup(f, admin)
    f.api("POST", f"/assessments/{a['id']}/archive", admin, 200)
    f.api("POST", f"/assessments/{a['id']}/publish", admin, 409)
    f.api("POST", f"/assessments/{a['id']}/schedules", admin, 409, json={
        "frequency": "once", "rule": {"once_at": "2026-12-08T10:00", "window_minutes": 30}})
    assert f.api("GET", f"/assessments/{a['id']}", admin, 200).json()["status"] == "archived"


def test_start_cancelled_session_answers_409(f, admin):
    """D-023: starting a cancelled session answered 403 'not assigned'; now 409 session_cancelled. Other start
    rules are unchanged."""
    clock.set_now(ist(2026, 12, 7, 9, 0))
    a, emps = _setup(f, admin)
    outsider = f.user("outsider@test.local", "Outsider")
    inst = f.schedule_once(admin, a["id"], "2026-12-07T09:30", 60)  # published now
    f.api("POST", f"/instances/{inst['id']}/cancel", admin, 200)
    clock.set_now(ist(2026, 12, 7, 9, 45))
    r = f.api("POST", f"/exams/{inst['id']}/start", emps[0], 409)
    assert r.json() == {"detail": "This session was cancelled", "code": "session_cancelled"}
    f.api("POST", f"/exams/{inst['id']}/start", outsider, 403)  # not targeted: still 403
    # Cancelled before it was ever published: the employee never knew it existed, still 403.
    f.api("POST", f"/assessments/{a['id']}/schedules", admin, 201, json={
        "frequency": "once", "rule": {"once_at": "2026-12-08T10:00", "publish_at": "2026-12-08T09:00",
                                      "window_minutes": 60}, "timezone": "Asia/Kolkata"})
    hidden = _insts(f, admin, a["id"])[-1]["id"]
    f.api("POST", f"/instances/{hidden}/cancel", admin, 200)
    f.api("POST", f"/exams/{hidden}/start", emps[0], 403)

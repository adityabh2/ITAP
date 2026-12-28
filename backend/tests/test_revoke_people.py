"""Taking one examination back from several people at once."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core import clock
from app.models import AssessmentAssignment, AuditLog, EmailNotificationJob, Notification, QuestionAllocation, Skill
from app.services import scheduler

from .conftest import ist
from .test_candidate_credentials import _apps, _assess
from .test_recruitment_assessment import hiring  # noqa: F401


@pytest.fixture()
def given(f, admin, db):
    """A published examination that opens tomorrow, for four people with papers of their own."""
    clock.set_now(ist(2026, 12, 7, 10, 0))
    s = Skill(name="Docker")
    db.add(s)
    db.commit()
    for i in range(24):
        f.question(admin, f"Docker item{i} alpha{i} omega{i} docker{i}", ["right", "wrong"], [0], skill_id=s.id,
                   difficulty=("easy", "medium", "medium", "hard")[i % 4])
    people = [f.user(f"e{i}@test.local", f"Emp {i}") for i in range(4)]
    out = f.api("POST", "/assessments/quick-create", admin, 201, json={
        "template": "custom", "name": "Docker check", "skill_ids": [s.id], "user_ids": [p.id for p in people], "question_count": 4,
        "level": "intermediate", "mode": "normal", "publish_mode": "schedule", "opens_at": "2026-12-08T10:00:00"}).json()
    return {"iid": out["instance_id"], "people": people}


def _rows(db, iid):
    db.expire_all()
    return {a.user_id: a for a in db.scalars(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == iid))}


def _mails(db, uid, status="queued"):
    db.expire_all()
    return sorted({j.dedupe_key.split(":")[1] for j in db.scalars(select(EmailNotificationJob).where(
        EmailNotificationJob.user_id == uid, EmailNotificationJob.status == status))})


def _revoke(f, admin, iid, expect=200, **body):
    return f.api("POST", f"/instances/{iid}/revoke", admin, expect, json=body).json()


def test_the_chosen_people_lose_it_and_the_others_keep_it(f, admin, db, given):
    iid, (a, b, c, d) = given["iid"], given["people"]
    rows = _rows(db, iid)
    assert {x.status for x in rows.values()} == {"assigned"} and "assign" in _mails(db, a.id)
    assert _revoke(f, admin, iid, assignment_ids=[rows[a.id].id, rows[b.id].id]) == {"revoked": 2, "skipped": 0}
    rows = _rows(db, iid)
    assert [rows[u.id].status for u in (a, b, c, d)] == ["cancelled", "cancelled", "assigned", "assigned"]
    assert rows[a.id].revoked_at and not rows[c.id].revoked_at
    assert _mails(db, a.id) == ["cancel"] and "assign" in _mails(db, c.id)              # nothing more is sent about it
    held = {q.user_id for q in db.scalars(select(QuestionAllocation).where(QuestionAllocation.instance_id == iid))}
    assert held == {c.id, d.id}                                                        # their questions are free again
    assert any("no longer need" in n.title for n in db.scalars(select(Notification).where(Notification.user_id == a.id)))
    assert not any("no longer need" in n.title for n in db.scalars(select(Notification).where(Notification.user_id == c.id)))
    assert db.scalar(select(AuditLog).where(AuditLog.action == "instance.revoke")).new_values["user_ids"] == sorted([a.id, b.id])
    clock.set_now(ist(2026, 12, 8, 10, 5))
    f.api("POST", f"/exams/{iid}/start", a, 403)
    f.api("POST", f"/exams/{iid}/start", c, 200)
    assert f.api("GET", f"/instances/{iid}", admin, 200).json()["assigned"] == 2


def test_somebody_who_has_started_is_never_touched(f, admin, db, given):
    iid, (a, b, *_) = given["iid"], given["people"]
    clock.set_now(ist(2026, 12, 8, 10, 5))
    f.api("POST", f"/exams/{iid}/start", a, 200)
    rows = _rows(db, iid)
    assert _revoke(f, admin, iid, assignment_ids=[rows[a.id].id, rows[b.id].id]) == {"revoked": 1, "skipped": 1}
    assert _revoke(f, admin, iid, everyone=True) == {"revoked": 2, "skipped": 1}
    assert _rows(db, iid)[a.id].status == "in_progress"


def test_the_scheduler_does_not_give_it_back_but_a_person_can(f, admin, db, given):
    from app.models import AssessmentInstance
    iid, (a, b, *_) = given["iid"], given["people"]
    rows = _rows(db, iid)
    _revoke(f, admin, iid, assignment_ids=[rows[a.id].id, rows[b.id].id])
    scheduler.assign_instance(db, db.get(AssessmentInstance, iid))
    scheduler.run_scheduler(db)
    db.commit()
    assert _rows(db, iid)[a.id].status == "cancelled"
    clock.set_now(clock.now() + timedelta(minutes=10))
    f.api("POST", f"/instances/{iid}/assign", admin, 200, json={"user_ids": [a.id]})
    rows = _rows(db, iid)
    assert rows[a.id].status == "assigned" and rows[a.id].revoked_at is None and rows[b.id].status == "cancelled"
    assert "assign" in _mails(db, a.id) and "remind" in _mails(db, a.id)                 # they are told again
    clock.set_now(clock.now() + timedelta(minutes=10))
    assert _revoke(f, admin, iid, assignment_ids=[rows[a.id].id])["revoked"] == 1        # and it can be taken back again
    told = [n for n in db.scalars(select(Notification).where(Notification.user_id == a.id)) if "no longer need" in n.title]
    assert len(told) == 2


def test_cancelling_afterwards_tells_only_those_who_still_had_it(f, admin, db, given):
    iid, (a, b, *_) = given["iid"], given["people"]
    _revoke(f, admin, iid, assignment_ids=[_rows(db, iid)[a.id].id])
    f.api("POST", f"/instances/{iid}/cancel", admin, 200)
    count = {u.id: sum(j.dedupe_key.startswith("email:cancel") for j in db.scalars(select(EmailNotificationJob).where(
        EmailNotificationJob.user_id == u.id))) for u in (a, b)}
    assert count == {a.id: 1, b.id: 1}
    _revoke(f, admin, iid, 409, everyone=True)


def test_what_is_refused(f, admin, db, given):
    iid, (a, *_) = given["iid"], given["people"]
    _revoke(f, admin, iid, 422)
    _revoke(f, admin, iid, 422, assignment_ids=[])
    _revoke(f, admin, iid, 422, assignment_ids=[1], everyone=True)
    f.api("POST", f"/instances/{iid}/revoke", a, 403, json={"everyone": True})
    clock.set_now(ist(2026, 12, 30, 10, 0))
    _revoke(f, admin, iid, 409, everyone=True)


def test_several_candidates_lose_their_sign_in_at_once(f, admin, db, hiring):  # noqa: F811
    out = _assess(f, hiring)
    apps, creds = _apps(f, hiring), out["credentials"]
    ids = [a["id"] for a in apps][:2]
    r = f.api("POST", "/recruitment/credentials/revoke", hiring["recruiter"], 200, json={"application_ids": [*ids, 99999]}).json()
    assert r == {"revoked": 2, "skipped": 1}
    works = {c["username"]: f.client.post("/api/auth/candidate-login", json={"username": c["username"], "password": c["password"]}).status_code for c in creds}
    assert sorted(works.values()) == [200, 401, 401]
    assert f.api("POST", "/recruitment/credentials/revoke", hiring["recruiter"], 200, json={"application_ids": ids}).json()["revoked"] == 0
    f.api("POST", "/recruitment/credentials/revoke", f.user("hm2@test.local", roles=("hiring_manager",)), 403, json={"application_ids": ids})
    _revoke(f, admin, out["instance_id"], 409, everyone=True)

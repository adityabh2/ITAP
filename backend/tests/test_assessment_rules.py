"""Assessment automation: rules prepare, people decide, and one decision makes one examination."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.models import (Assessment, AssessmentAssignment, AssessmentInstance, AssessmentRun, Department, EmailNotificationJob, Notification,
                        Organization, Question, Skill)
from app.modules.assessment_rules import notices, service
from app.services import scheduler
from tests.conftest import ist

MONDAY = ist(2026, 11, 2, 9)


@pytest.fixture()
def team(f, admin, db):
    clock.set_now(MONDAY)
    org = db.scalar(select(Organization))
    org.timezone = "Asia/Kolkata"
    dept = Department(organization_id=org.id, name="Support")
    skill = Skill(name="Linux")
    db.add_all([dept, skill])
    db.commit()
    people = [f.user(f"p{i}@test.local", department_id=dept.id) for i in range(2)]
    return {"dept": dept.id, "skill": skill.id, "people": people}


def _questions(f, admin, skill, n, start=0):
    words = "kernel socket mount cron inode shell daemon pipe signal swap journal quota mask umask alias tunnel bridge route proxy cache".split()
    for i in range(start, start + n):
        f.question(admin, f"What does the {words[i]} number {i * 37} do on server {words[-i - 1]}?", [f"{words[i]} a", f"{words[i]} b", "c", "d"], [0], skill_id=skill)


def _rule(f, who, team, expect=201, **over):
    body = {"name": "Weekly Linux", "trigger": "weekly", "department_ids": [team["dept"]], "skill_ids": [team["skill"]], "questions": 5,
            "duration_minutes": 20, "weekday": 2, "time": "10:00", "window_hours": 24, "prepare_days": 3, **over}
    return f.api("POST", "/assessment-automation/rules", who, expect, json=body).json()


def _run(f, admin, group="waiting"):
    return f.api("GET", f"/assessment-automation/runs?group={group}", admin, 200).json()


def test_a_weekly_rule_prepares_once_and_publishes_only_after_approval(f, admin, db, team):
    _questions(f, admin, team["skill"], 6)
    _rule(f, admin, team)
    assert service.prepare_due(db) == 1 and service.prepare_due(db) == 0
    run = _run(f, admin)[0]
    assert (run["status"], run["people"], run["questions"], run["duration_minutes"]) == ("needs_approval", 2, 5, 20)
    assert db.scalar(select(func.count()).select_from(Assessment)) == 0
    clock.set_now(MONDAY + timedelta(hours=5))
    service.prepare_due(db)
    assert db.scalar(select(func.count()).select_from(Assessment)) == 0                     # time alone publishes nothing
    seen = f.api("GET", f"/assessment-automation/runs/{run['id']}", admin, 200).json()
    assert [p["topics"] for p in seen["list"]] == [["Linux"], ["Linux"]] and seen["check"]["ok"]
    f.api("POST", f"/assessment-automation/runs/{run['id']}/people", admin, 200, json={"user_ids": [team["people"][1].id], "included": False})
    done = f.api("POST", f"/assessment-automation/runs/{run['id']}/approve", admin, 200).json()
    assert done["status"] == "published" and done["assessment_id"]
    f.api("POST", f"/assessment-automation/runs/{run['id']}/approve", admin, 409)
    db.expire_all()
    inst = db.scalar(select(AssessmentInstance))
    assert clock.aware(inst.opens_at) == ist(2026, 11, 4, 10) and clock.aware(inst.closes_at) == ist(2026, 11, 5, 10)
    assert list(db.scalars(select(AssessmentAssignment.user_id))) == [team["people"][0].id]
    scheduler.run_scheduler(db)
    assert db.scalar(select(func.count()).select_from(AssessmentAssignment)) == 1            # nobody drifts in later


def test_an_interrupted_publication_never_makes_a_second_examination(f, admin, db, team, monkeypatch):
    _questions(f, admin, team["skill"], 6)
    _rule(f, admin, team)
    service.prepare_due(db)
    run = db.scalar(select(AssessmentRun))
    real = service.audit

    def crash(s, actor, action, *a, **k):
        if action == "assessment_run.publish":
            raise RuntimeError("power cut")
        return real(s, actor, action, *a, **k)
    with monkeypatch.context() as m:
        m.setattr(service, "audit", crash)
        out = f.api("POST", f"/assessment-automation/runs/{run.id}/approve", admin, 200).json()
    assert out["status"] == "failed" and db.scalar(select(func.count()).select_from(Assessment)) == 1
    db.expire_all()
    service.prepare_due(db)                                                                  # the worker carries on by itself
    db.expire_all()
    run = db.scalar(select(AssessmentRun))
    assert run.status == "published" and run.assessment_id and db.scalar(select(func.count()).select_from(Assessment)) == 1


def test_a_shortage_is_reported_drafts_stay_drafts_and_it_recovers(f, admin, db, team):
    _questions(f, admin, team["skill"], 2)
    _rule(f, admin, team)
    service.prepare_due(db)
    run = _run(f, admin)[0]
    assert run["status"] == "short" and run["check"]["needed"] == 3 and "3 more questions" in run["message"]
    f.api("POST", f"/assessment-automation/runs/{run['id']}/approve", admin, 409)
    f.api("POST", f"/assessment-automation/runs/{run['id']}/draft-questions", admin, 200)
    assert set(db.scalars(select(Question.status).where(Question.status != "active"))) <= {"draft"}
    assert f.api("POST", f"/assessment-automation/runs/{run['id']}/check", admin, 200).json()["status"] == "short"
    _questions(f, admin, team["skill"], 4, start=2)
    clock.set_now(MONDAY + timedelta(hours=2))
    service.prepare_due(db)
    db.expire_all()
    assert db.scalar(select(AssessmentRun.status)) == "needs_approval"


def test_only_an_administrator_may_let_a_rule_publish_by_itself(f, admin, db, team):
    _questions(f, admin, team["skill"], 6)
    maker = f.user("maker@test.local", roles=("assessment_manager",))
    _rule(f, maker, team, expect=403, needs_approval=False)
    rule = _rule(f, admin, team, needs_approval=False)
    f.api("PUT", "/assessment-automation/notices", maker, 403, json={"notify_open": False})
    service.prepare_due(db)
    db.expire_all()
    assert db.scalar(select(AssessmentRun.status)) == "published" and db.scalar(select(func.count()).select_from(Assessment)) == 1
    f.api("POST", f"/assessment-automation/rules/{rule['id']}/active", maker, 200, json={"is_active": False})
    f.api("POST", f"/assessment-automation/rules/{rule['id']}/active", maker, 403, json={"is_active": True})


def test_a_joining_rule_takes_only_new_people_and_each_of_them_once(f, admin, db, team):
    _questions(f, admin, team["skill"], 6)
    clock.set_now(MONDAY + timedelta(minutes=5))
    _rule(f, admin, team, name="Welcome check", trigger="joining", open_after_days=1)
    assert service.prepare_due(db) == 0                                                      # nobody new: people already here are left alone
    clock.set_now(MONDAY + timedelta(hours=1))
    new = f.user("new@test.local", department_id=team["dept"])
    assert service.prepare_due(db) == 1 and service.prepare_due(db) == 0
    clock.set_now(MONDAY + timedelta(days=1, hours=1))
    f.user("later@test.local", department_id=team["dept"])
    assert service.prepare_due(db) == 1
    got = [{p["name"] for p in service.one(db, r.id)["list"]} for r in db.scalars(select(AssessmentRun).order_by(AssessmentRun.id))]
    assert got == [{new.full_name}, {"Later"}]


def test_switching_a_rule_on_again_does_not_catch_up(f, admin, db, team):
    rule = _rule(f, admin, team, trigger="joining")
    f.api("POST", f"/assessment-automation/rules/{rule['id']}/active", admin, 200, json={"is_active": False})
    clock.set_now(MONDAY + timedelta(hours=1))
    f.user("new@test.local", department_id=team["dept"])
    assert service.prepare_due(db) == 0
    clock.set_now(MONDAY + timedelta(hours=2))
    f.api("POST", f"/assessment-automation/rules/{rule['id']}/active", admin, 200, json={"is_active": True})
    assert service.prepare_due(db) == 0


def test_a_rule_saved_as_a_draft_does_nothing_until_it_is_switched_on(f, admin, db, team):
    _questions(f, admin, team["skill"], 5)
    rule = _rule(f, admin, team, is_active=False)
    assert rule["is_active"] is False and service.prepare_due(db) == 0
    f.api("POST", f"/assessment-automation/rules/{rule['id']}/active", admin, 200, json={"is_active": True})
    assert service.prepare_due(db) == 1


def test_an_undecided_examination_expires_and_cannot_be_published(f, admin, db, team):
    _questions(f, admin, team["skill"], 6)
    rule = _rule(f, admin, team)
    service.prepare_due(db)
    f.api("POST", f"/assessment-automation/rules/{rule['id']}/active", admin, 200, json={"is_active": False})
    clock.set_now(ist(2026, 11, 5, 11))
    service.prepare_due(db)
    run = _run(f, admin, "done")[0]
    assert run["status"] == "expired"
    f.api("POST", f"/assessment-automation/runs/{run['id']}/approve", admin, 409)


def test_approving_after_the_opening_opens_now_and_keeps_the_closing_time(f, admin, db, team):
    _questions(f, admin, team["skill"], 6)
    _rule(f, admin, team)
    service.prepare_due(db)
    clock.set_now(ist(2026, 11, 4, 15))
    out = f.api("POST", f"/assessment-automation/runs/{_run(f, admin)[0]['id']}/approve", admin, 200).json()
    assert out["status"] == "published", out["message"]
    inst = db.scalar(select(AssessmentInstance))
    assert ist(2026, 11, 4, 15) <= clock.aware(inst.opens_at) <= ist(2026, 11, 4, 15, 2) and clock.aware(inst.closes_at) == ist(2026, 11, 5, 10)


def test_a_month_without_the_day_uses_its_last_one(f, admin, db, team):
    out = _rule(f, admin, team, trigger="monthly", month_day=31)
    assert out["next_opens_at"].startswith("2026-11-30T10:00")


@pytest.mark.parametrize("over", [{"department_ids": []}, {"time": "25:00"}, {"weekday": 7}, {"skill_ids": [99999]}, {"template": "nope"}, {"reminders_minutes": [0]}])
def test_an_impossible_rule_is_refused(f, admin, team, over):
    _rule(f, admin, team, expect=422, **over)


def _published(f, admin, db, team, opens="2026-11-02T12:00", window=1440):
    q = f.question(admin, "Which port does SSH use by default?", ["22", "80"], [0], skill_id=team["skill"])["id"]
    a = f.assessment(admin, [q], [u.id for u in team["people"]])
    f.schedule_once(admin, a["id"], opens, window)
    scheduler.run_scheduler(db)
    return db.scalar(select(AssessmentInstance))


def _mails(db, code):
    return db.scalar(select(func.count()).select_from(EmailNotificationJob).where(EmailNotificationJob.template_code == code))


def test_opening_and_closing_notices_are_sent_once_to_those_who_have_not_started(f, admin, db, team):
    inst = _published(f, admin, db, team)
    assert notices.run(db) == 0
    clock.set_now(ist(2026, 11, 2, 12, 5))
    assert notices.run(db) == 2 and notices.run(db) == 0 and _mails(db, "assessment_open") == 2
    f.api("PUT", "/assessment-automation/notices", admin, 200, json={"closing_soon_hours": 3})
    assert notices.run(db) == 0
    asg = db.scalar(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == inst.id, AssessmentAssignment.user_id == team["people"][0].id))
    asg.status = "completed"
    db.commit()
    clock.set_now(ist(2026, 11, 3, 10))
    assert notices.run(db) == 1 and notices.run(db) == 0
    assert db.scalar(select(Notification.user_id).where(Notification.dedupe_key.like("closing:%"))) == team["people"][1].id


def test_submitting_is_confirmed_once(f, admin, db, team):
    inst = _published(f, admin, db, team)
    clock.set_now(ist(2026, 11, 2, 12, 1))
    who = team["people"][0]
    att = f.api("POST", f"/exams/{inst.id}/start", who, 200).json()
    from app.modules.examinations.service import submit_attempt
    attempt_id = att.get("attempt_id") or att.get("id") or att["attempt"]["id"]
    submit_attempt(db, attempt_id, "manual", who.id)
    submit_attempt(db, attempt_id, "manual", who.id)
    assert _mails(db, "exam_submitted") == 1


def test_newcomers_stay_out_of_prepared_sessions_when_the_organisation_says_so(f, admin, db, team):
    q = f.question(admin, "Which port does SSH use by default?", ["22", "80"], [0], skill_id=team["skill"])["id"]
    a = f.api("POST", "/assessments", admin, 201, json={"name": "Dept check", "mode": "normal", "settings": {"duration_minutes": 15, "question_ids": [q]},
                                                         "targets": {"department_ids": [team["dept"]]}}).json()
    f.api("POST", f"/assessments/{a['id']}/publish", admin, 200)
    f.schedule_once(admin, a["id"], "2026-11-05T12:00", 60)
    scheduler.run_scheduler(db)
    f.api("PUT", "/assessment-automation/notices", admin, 200, json={"joiners_into_open": False})
    clock.set_now(MONDAY + timedelta(hours=3))
    f.user("new@test.local", department_id=team["dept"])
    scheduler.run_scheduler(db)
    assert db.scalar(select(func.count()).select_from(AssessmentAssignment)) == 2
    f.api("PUT", "/assessment-automation/notices", admin, 200, json={"joiners_into_open": True})
    scheduler.run_scheduler(db)
    assert db.scalar(select(func.count()).select_from(AssessmentAssignment)) == 3


def test_failed_items_are_retried_from_the_control_centre(f, admin, db, team):
    from app.models import OnboardingRecord, Resume
    org = db.scalar(select(Organization.id))
    rec = OnboardingRecord(organization_id=org, status="failed", error="unreadable")
    db.add(rec)
    db.flush()
    db.add(Resume(organization_id=org, purpose="employee", record_id=rec.id, filename="a.txt", content_type="text/plain", size=1, sha256="x", storage_key="none", status="failed"))
    db.commit()
    jobs = {j["name"]: j for j in f.api("GET", "/system/automation", admin, 200).json()["jobs"]}
    assert jobs["read_resumes"]["retry"]["pending"] == 1 and jobs["read_resumes"]["trigger"] == "A resume is uploaded"
    assert all(j["trigger"] and j["label"] for j in jobs.values())
    assert f.api("POST", "/system/automation/jobs/read_resumes/retry", admin, 200, json={}).json()["retried"] == 1
    db.expire_all()
    assert db.get(OnboardingRecord, rec.id).status == "uploaded"


def test_every_two_weeks_is_fourteen_days_from_the_first_date(f, admin, db, team):
    _questions(f, admin, team["skill"], 6)
    f.api("POST", "/assessment-automation/rules", admin, 422, json={"name": "x", "trigger": "fortnightly", "department_ids": [team["dept"]]})
    when = {"trigger": "fortnightly", "starts_on": "2026-11-04", "time": "10:00"}
    seen = f.api("POST", "/assessment-automation/rules/preview", admin, 200, json=when).json()["upcoming"]
    assert [d["day"] for d in seen] == ["2026-11-04", "2026-11-18", "2026-12-02", "2026-12-16", "2026-12-30", "2027-01-13"]
    rule = _rule(f, admin, team, name="Fortnight", **when, weekday=0)
    assert service.prepare_due(db) == 1 and service.prepare_due(db) == 0
    clock.set_now(ist(2026, 11, 11, 9))                                                      # the week between: nothing, however often it is asked
    assert [r.period_key for r in db.scalars(select(AssessmentRun))] == ["fortnight-2026-11-04"]
    before = db.scalar(select(func.count()).select_from(AssessmentRun))
    service.prepare_due(db)
    assert db.scalar(select(func.count()).select_from(AssessmentRun)) == before
    # Renaming or pausing it never moves the rhythm.
    body = {"name": "Renamed", "department_ids": [team["dept"]], "skill_ids": [team["skill"]], "questions": 5, "duration_minutes": 20, **when}
    f.api("PUT", f"/assessment-automation/rules/{rule['id']}", admin, 200, json=body)
    for on in (False, True):
        out = f.api("POST", f"/assessment-automation/rules/{rule['id']}/active", admin, 200, json={"is_active": on}).json()
    assert out["next_opens_at"].startswith("2026-11-18T10:00") and [u["day"] for u in out["upcoming"]][:2] == ["2026-11-18", "2026-12-02"]


def test_the_opening_hour_stays_when_the_clocks_change():
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/London")
    got = service.occasions("fortnightly", {"time": "09:30", "starts_on": "2026-10-14"}, tz, MONDAY.replace(month=10, day=10), 2)
    assert [o.strftime("%Y-%m-%d %H:%M") for o in got] == ["2026-10-14 09:30", "2026-10-28 09:30"] and got[0].utcoffset() != got[1].utcoffset()


def test_one_occasion_is_skipped_and_the_end_date_ends_the_rule(f, admin, db, team):
    _questions(f, admin, team["skill"], 6)
    rule = _rule(f, admin, team, ends_on="2026-11-18")
    url = f"/assessment-automation/rules/{rule['id']}"
    assert [u["day"] for u in rule["upcoming"]] == ["2026-11-04", "2026-11-11", "2026-11-18"]
    service.prepare_due(db)
    f.api("POST", url + "/skip", admin, 422, json={"day": "2026-11-05"})
    out = f.api("POST", url + "/skip", admin, 200, json={"day": "2026-11-04"}).json()
    assert out["next_opens_at"].startswith("2026-11-11") and out["upcoming"][0]["skipped"]
    db.expire_all()
    assert db.scalar(select(AssessmentRun.status)) == "dismissed"
    back = f.api("POST", url + "/skip", admin, 200, json={"day": "2026-11-04", "skipped": False}).json()
    assert back["upcoming"][0] == {**back["upcoming"][0], "skipped": False, "status": "needs_approval"}
    clock.set_now(ist(2026, 11, 19, 9))
    ended = f.api("GET", "/assessment-automation/rules", admin, 200).json()[0]
    assert ended["finished"] and ended["next_opens_at"] is None
    service.prepare_due(db)                                                                  # nothing more, and no error


def test_people_who_run_talvo_are_not_assessed_unless_named_or_marked(f, admin, db, team):
    from app.modules.assessments.audience import sitters
    hr = f.user("hr@test.local", roles=("hr_manager",), department_id=team["dept"])
    me = lambda u: f.api("GET", "/auth/me", u, 200).json()["participates"]  # noqa: E731
    staff = {p.id for p in team["people"]}
    assert set(sitters(db, {"department_ids": [team["dept"]]})[0]) == staff == set(sitters(db, {"all_employees": True})[0])
    assert set(sitters(db, {"user_ids": [hr.id]})[0]) == {hr.id}
    assert (me(hr), me(admin), me(team["people"][0])) == (False, False, True)
    f.api("PUT", f"/employees/{hr.id}", admin, 200, json={"participates": True})
    assert me(hr) and hr.id in sitters(db, {"all_employees": True})[0]

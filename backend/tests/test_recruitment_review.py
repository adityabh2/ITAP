"""Judging candidates: a scorecard per skill kept apart from marks, interviews with an outcome, reminders for a whole
assessment, and an import that is checked before anything is added."""
import pytest
from sqlalchemy import func, select

from app.core import clock
from app.models import Candidate, EmailNotificationJob, Skill

from .conftest import ist

SMTP = {"host": "smtp.test.local", "port": 587, "username": "m", "password": "x-y-z", "sender_email": "no@test.local"}


@pytest.fixture()
def job(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    s = Skill(name="Docker")
    db.add(s)
    db.commit()
    for i in range(12):
        f.question(admin, f"Docker item{i} alpha{i} omega{i} docker{i}", ["right", "wrong"], [0], skill_id=s.id)
    rec, boss = f.user("rec@test.local", "Rhea", roles=("recruiter",)), f.user("hm@test.local", "Hana", roles=("hiring_manager",))
    j = f.api("POST", "/recruitment/jobs", rec, 201, json={"title": "Engineer", "hiring_manager_id": boss.id,
                                                          "skills": [{"skill_id": s.id}]}).json()
    f.api("POST", f"/recruitment/jobs/{j['id']}/candidates", rec, 200,
          json={"candidates": [{"full_name": f"Person {i}", "email": f"p{i}@example.org"} for i in range(3)]})
    apps = f.api("GET", f"/recruitment/applications?job_id={j['id']}&page=1", rec, 200).json()["items"]
    return {"rec": rec, "boss": boss, "id": j["id"], "skill": s.id, "apps": sorted(apps, key=lambda a: a["candidate"])}


def test_each_reviewer_rates_each_skill_apart_from_the_marks(f, db, job):
    url = f"/recruitment/applications/{job['apps'][0]['id']}"
    f.api("PUT", f"{url}/scorecard", job["rec"], 200, json={"ratings": [{"skill_id": job["skill"], "rating": 4, "comment": "Clear", "evidence": "Fixed a Compose file"}]})
    f.api("PUT", f"{url}/scorecard", job["boss"], 200, json={"ratings": [{"skill_id": job["skill"], "rating": 2}]})
    f.api("PUT", f"{url}/scorecard", job["rec"], 200, json={"ratings": [{"skill_id": job["skill"], "rating": 5, "comment": "Clear"}]})  # replaces own
    row = f.api("GET", url, job["rec"], 200).json()["scorecard"][0]
    assert row["skill"] == "Docker" and row["exam_percent"] is None and row["average_rating"] == 3.5
    assert {(r["reviewer"], r["rating"]) for r in row["ratings"]} == {("Rhea", 5), ("Hana", 2)}
    f.api("PUT", f"{url}/scorecard", job["rec"], 422, json={"ratings": [{"skill_id": job["skill"], "rating": 6}]})
    f.api("PUT", f"{url}/scorecard", job["rec"], 422, json={"ratings": [{"skill_id": 999, "rating": 3}]})
    f.api("PUT", f"{url}/scorecard", job["rec"], 200, json={"ratings": [{"skill_id": job["skill"], "rating": None}]})  # taken back
    assert f.api("GET", url, job["rec"], 200).json()["scorecard"][0]["average_rating"] == 2
    me = next(c for c in f.api("GET", f"/recruitment/jobs/{job['id']}/results", job["boss"], 200).json()["candidates"] if c["candidate"] == "Person 0")
    assert me["ratings"] == {"Docker": 2} and me["percentage"] is None and me["stage"] == "applied"
    f.api("PUT", f"{url}/scorecard", f.user("x@test.local"), 403, json={"ratings": []})


def test_an_interview_has_a_status_and_an_outcome_and_moves_nobody(f, db, job):
    app = job["apps"][0]["id"]
    f.api("POST", f"/recruitment/applications/{app}/interviews", job["rec"], 422, json={"title": "Technical", "status": "scheduled"})  # when?
    i = f.api("POST", f"/recruitment/applications/{app}/interviews", job["rec"], 201,
              json={"title": "Technical", "scheduled_at": "2026-12-10T15:00", "location": "Room 2"}).json()
    f.api("PUT", f"/recruitment/interviews/{i['id']}", job["rec"], 422, json={"status": "scheduled", "outcome": "passed"})  # not held yet
    f.api("PUT", f"/recruitment/interviews/{i['id']}", job["boss"], 200, json={"status": "completed", "outcome": "passed", "notes": "Strong"})
    d = f.api("GET", f"/recruitment/applications/{app}", job["rec"], 200).json()
    assert [(x["title"], x["status"], x["outcome"], x["location"]) for x in d["interviews"]] == [("Technical", "completed", "passed", "Room 2")]
    assert d["interviews"][0]["scheduled_at"].startswith("2026-12-10T") and d["stage"] == "applied"
    stranger = f.user("hm2@test.local", "Other", roles=("hiring_manager",))
    f.api("PUT", f"/recruitment/interviews/{i['id']}", stranger, 404, json={"status": "cancelled"})


def test_reminders_go_once_to_candidates_who_have_not_started(f, admin, db, job):
    out = f.api("POST", f"/recruitment/jobs/{job['id']}/assessment", job["rec"], 201, json={"name": "Screen", "question_count": 2, "duration_minutes": 20, "window_hours": 24, "mode": "normal"}).json()
    url = f"/recruitment/assessments/{out['instance_id']}/remind"
    f.api("POST", url, job["rec"], 409)  # no mail server: say so instead of pretending
    f.api("PUT", "/email/settings", admin, 200, json=SMTP)
    clock.set_now(ist(2026, 12, 7, 11, 0))
    first = out["credentials"][0]
    s = f.client.post("/api/auth/candidate-login", json={"username": first["username"], "password": first["password"]}).json()
    f.client.post(f"/api/exams/{out['instance_id']}/start", headers={"Authorization": f"Bearer {s['access_token']}"})
    before = db.scalar(select(func.count()).select_from(EmailNotificationJob))
    r = f.api("POST", url, job["rec"], 200).json()
    assert r == {"reminded": 2, "already": 0}
    assert f.api("POST", url, job["rec"], 200).json() == {"reminded": 0, "already": 2}  # pressed again
    assert db.scalar(select(func.count()).select_from(EmailNotificationJob)) == before + 2
    mail = db.scalar(select(EmailNotificationJob).order_by(EmailNotificationJob.id.desc()))
    assert mail.context["username"] and "password" not in str(mail.context).lower()
    f.api("POST", url, job["boss"], 403)
    clock.set_now(ist(2026, 12, 9, 11, 0))
    f.api("POST", url, job["rec"], 409)  # closed


def test_an_import_is_checked_against_people_already_known(f, db, job):
    other = f.api("POST", "/recruitment/jobs", job["rec"], 201, json={"title": "Analyst", "skills": []}).json()
    f.user("staff@example.org", "Staff")
    rows = [{"full_name": "New", "email": "new@example.org"}, {"full_name": "P", "email": "P0@example.org"},
            {"full_name": "Staff", "email": "staff@example.org"}, {"full_name": "Bad", "email": "nope"},
            {"full_name": "New again", "email": "NEW@example.org"}]
    before = db.scalar(select(func.count()).select_from(Candidate))
    got = f.api("POST", f"/recruitment/jobs/{other['id']}/candidates/check", job["rec"], 200, json={"candidates": rows}).json()
    assert [r["status"] for r in got["rows"]] == ["new", "known", "employee", "invalid", "repeated"]
    assert got["rows"][1]["note"] == "Applied for Engineer"
    got = f.api("POST", f"/recruitment/jobs/{job['id']}/candidates/check", job["rec"], 200, json={"candidates": rows[1:2]}).json()
    assert got["rows"][0]["status"] == "on_job"
    assert db.scalar(select(func.count()).select_from(Candidate)) == before
    found = f.api("GET", f"/recruitment/candidates?q=person&not_on_job={other['id']}", job["rec"], 200).json()
    assert {c["full_name"] for c in found} == {"Person 0", "Person 1", "Person 2"}
    assert f.api("GET", f"/recruitment/candidates?q=person&not_on_job={job['id']}", job["rec"], 200).json() == []
    f.api("GET", "/recruitment/candidates?q=person", job["boss"], 403)


def test_the_dashboard_counts_new_applications_and_interviews(f, db, job):
    app = job["apps"][0]["id"]
    f.api("POST", f"/recruitment/applications/{app}/interviews", job["rec"], 201, json={"title": "T", "scheduled_at": "2026-12-10T15:00"})
    d = f.api("GET", "/recruitment/dashboard", job["rec"], 200).json()
    assert d["new_applications"] == 3 and d["interviews_scheduled"] == 1


def _assess(f, job, **kw):
    return f.api("POST", f"/recruitment/jobs/{job['id']}/assessment", job["rec"], 201,
                 json={"name": "Screen", "question_count": 2, "duration_minutes": 20, "window_hours": 24, "mode": "normal", **kw}).json()


def _sit(f, out, i=0):
    c = out["credentials"][i]
    s = f.client.post("/api/auth/candidate-login", json={"username": c["username"], "password": c["password"]}).json()
    h = {"Authorization": f"Bearer {s['access_token']}"}
    st = f.client.post(f"/api/exams/{out['instance_id']}/start", headers=h).json()
    f.client.post(f"/api/attempts/{st['attempt']['id']}/submit", headers={**h, "X-Exam-Session": st["session_token"]})
    from app.modules.evaluation import service
    service.evaluate_pending(f.db)
    return f.client.get("/api/candidate/home", headers=h).json()["applications"][0]


@pytest.mark.parametrize("released", [False, True])
def test_a_candidate_sees_their_score_only_when_the_recruiter_chose_that(f, db, job, released):
    out = _assess(f, job, release_results=released)
    clock.set_now(ist(2026, 12, 7, 11, 0))
    seen = _sit(f, out)
    assert seen["status"] == "Completed"
    assert seen["result"] == ({"percentage": 0.0, "score": 0.0, "max_score": 2.0} if released else None)


def test_invitations_can_be_filtered_by_delivery_and_are_counted_on_the_dashboard(f, db, job):
    out = _assess(f, job)
    rows = f.api("GET", f"/recruitment/applications?page=1&access=not_set_up&instance_id={out['instance_id']}", job["rec"], 200).json()
    assert rows["total"] == 3 and {r["access_status"] for r in rows["items"]} == {"not_set_up"}
    assert f.api("GET", "/recruitment/applications?page=1&access=failed", job["rec"], 200).json()["total"] == 0
    f.api("POST", f"/recruitment/applications/{rows['items'][0]['id']}/credentials", job["rec"], 200)  # replaces, not adds
    assert f.api("GET", "/recruitment/applications?page=1&access=any", job["rec"], 200).json()["total"] == 3
    d = f.api("GET", "/recruitment/dashboard", job["rec"], 200).json()
    assert d["invitations"] == {"generated": 3, "sent": 0, "failed": 0, "queued": 0, "not_set_up": 3, "used": 0, "expired": 0, "revoked": 0}


def test_the_recruitment_report_has_one_line_per_job(f, db, job):
    out = _assess(f, job)
    clock.set_now(ist(2026, 12, 7, 11, 0))
    _sit(f, out)
    f.api("POST", "/recruitment/jobs", job["rec"], 201, json={"title": "Empty", "skills": []})
    rows = {r["job"]: r for r in f.api("GET", "/recruitment/report", job["rec"], 200).json()}
    e = rows["Engineer"]
    assert (e["applications"], e["invited"], e["completed"], e["average"], e["hired"]) == (3, 3, 1, 0.0, 0)
    assert rows["Empty"]["applications"] == 0 and rows["Empty"]["average"] is None
    later = {r["job"]: r for r in f.api("GET", "/recruitment/report?start=2027-01-01", job["rec"], 200).json()}
    assert later["Engineer"]["applications"] == 0
    f.api("GET", "/recruitment/report", f.user("nobody@test.local"), 403)


def test_only_people_who_may_review_are_offered_as_hiring_manager(f, admin, db, job):
    names = [p["full_name"] for p in f.api("GET", "/recruitment/hiring-managers", job["rec"], 200).json()]
    f.user("plain@test.local", "Plain Employee")
    assert "Hana" in names and "Rhea" in names
    assert "Plain Employee" not in [p["full_name"] for p in f.api("GET", "/recruitment/hiring-managers", job["rec"], 200).json()]
    f.api("GET", "/recruitment/hiring-managers", job["boss"], 403)


def test_a_recruitment_assessment_is_not_counted_with_the_employees_examinations(f, admin, job):
    count = lambda: f.api("GET", "/organization/setup-status", admin, 200).json()["counts"]["assessments"]  # noqa: E731
    before = count()
    f.api("POST", f"/recruitment/jobs/{job['id']}/assessment", job["rec"], 201,
          json={"name": "Screen", "question_count": 2, "duration_minutes": 20, "window_hours": 24})
    names = lambda path: [a["name"] for a in f.api("GET", path, admin, 200).json()]  # noqa: E731
    assert "Screen" in names("/assessments") and "Screen" not in names("/assessments?internal=true")
    assert count() == before

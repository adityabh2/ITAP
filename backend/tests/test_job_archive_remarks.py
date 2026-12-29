"""What happens to a job after it is closed (archive, restore, delete), and remarks after an examination or interview."""
from sqlalchemy import func, select

from app.core import clock
from app.models import Candidate, CandidateApplication, CandidateReview, Resume
from app.modules.onboarding.resumes import storage

from .conftest import ist
from .test_candidate_resumes import _send
from .test_candidate_resumes import job as resume_job  # noqa: F401 - a fixture
from .test_recruitment_review import _assess, job  # noqa: F401 - a fixture


def _status(f, who, jid, status, expect=200):
    return f.api("POST", f"/recruitment/jobs/{jid}/status", who, expect, json={"status": status}).json()


def _titles(f, who, q=""):
    return [j["title"] for j in f.api("GET", f"/recruitment/jobs{q}", who, 200).json()]


def _delete(f, who, jid, name, expect=200):
    return f.api("DELETE", f"/recruitment/jobs/{jid}?confirm_name={name}", who, expect).json()


def _sit(f, out, i=0):
    clock.set_now(ist(2026, 12, 7, 10, 5))                                     # the window has opened
    c = out["credentials"][i]
    s = f.client.post("/api/auth/candidate-login", json={"username": c["username"], "password": c["password"]}).json()
    h = {"Authorization": f"Bearer {s['access_token']}"}
    att = f.client.post(f"/api/exams/{out['instance_id']}/start", headers=h).json()
    return {**h, "X-Exam-Session": att["session_token"]}, att["attempt"]["id"]


def test_a_closed_job_is_archived_and_restored(f, admin, db, job):  # noqa: F811
    rec, jid = job["rec"], job["id"]
    _status(f, rec, jid, "archived", 409)                                       # still open
    assert _status(f, rec, jid, "closed")["status"] == "closed"
    _status(f, job["boss"], jid, "archived", 403)                               # a hiring manager only reviews
    assert _status(f, rec, jid, "archived")["status"] == "archived"
    assert _titles(f, rec) == [] and _titles(f, rec, "?status=archived") == ["Engineer"] == _titles(f, rec, "?status=all")
    assert f.api("GET", f"/recruitment/jobs/{jid}", rec, 200).json()["applications"] == 3      # nothing was lost
    assert f.api("GET", "/recruitment/dashboard", rec, 200).json()["jobs"] == 0
    # It is out of use: no edit, no new people, no new examination.
    f.api("PUT", f"/recruitment/jobs/{jid}", rec, 409, json={"title": "Engineer", "skills": []})
    f.api("POST", f"/recruitment/jobs/{jid}/candidates", rec, 409, json={"candidates": [{"full_name": "Z", "email": "z@example.org"}]})
    f.api("POST", f"/recruitment/jobs/{jid}/assessment", rec, 409, json={"name": "S", "question_count": 2, "duration_minutes": 20, "window_hours": 24, "mode": "normal"})
    _status(f, rec, jid, "open", 409)                                           # restored first
    _status(f, rec, jid, "closed")
    assert _status(f, rec, jid, "open")["status"] == "open" and _titles(f, rec) == ["Engineer"]


def test_only_a_job_that_is_not_open_is_deleted_and_its_name_is_typed(f, admin, db, job):  # noqa: F811
    rec = job["rec"]
    empty = f.api("POST", "/recruitment/jobs", rec, 201, json={"title": "Analyst", "skills": [{"skill_id": job["skill"]}]}).json()["id"]
    _delete(f, rec, empty, "Analyst", 409)                                      # open
    _status(f, rec, empty, "closed")
    _delete(f, rec, empty, "Other", 422)
    _delete(f, job["boss"], empty, "Analyst", 403)
    _delete(f, rec, empty, "analyst")
    f.api("GET", f"/recruitment/jobs/{empty}", rec, 404)


def test_a_job_with_applicants_is_deleted_by_the_super_administrator(f, admin, db, job):  # noqa: F811
    rec, jid = job["rec"], job["id"]
    app = job["apps"][0]["id"]
    f.api("POST", f"/recruitment/applications/{app}/reviews", rec, 201, json={"comment": "Good"})
    _status(f, rec, jid, "closed")
    assert "Super Administrator" in _delete(f, rec, jid, "Engineer", 403)["detail"]
    assert _delete(f, admin, jid, "Engineer") == {"ok": True, "applications": 3}
    db.expire_all()
    for m in (CandidateApplication, CandidateReview):
        assert db.scalar(select(func.count()).select_from(m)) == 0
    assert db.scalar(select(func.count()).select_from(Candidate)) == 3          # the people stay for other jobs


def test_deleting_a_job_removes_its_resume_files(f, admin, db, resume_job):  # noqa: F811
    _send(f, resume_job, ("a.txt", "Asha Rao\nasha@example.org\nDocker for four years"))
    key = db.scalar(select(Resume.storage_key))
    assert key and storage.get(key)
    rec, jid = resume_job["rec"], resume_job["id"]
    title = f.api("GET", f"/recruitment/jobs/{jid}", rec, 200).json()["title"]
    _status(f, rec, jid, "closed")
    _delete(f, admin, jid, title)
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Resume)) == 0
    try:
        storage.get(key)
        raise AssertionError("the file is still there")
    except (FileNotFoundError, OSError):
        pass


def test_a_job_with_an_examination_or_a_hire_is_kept(f, admin, db, job):  # noqa: F811
    _assess(f, job)
    _status(f, job["rec"], job["id"], "closed")
    assert "archive" in _delete(f, admin, job["id"], "Engineer", 409)["detail"].lower()
    other = f.api("POST", "/recruitment/jobs", job["rec"], 201, json={"title": "Hired", "skills": []}).json()["id"]
    f.api("POST", f"/recruitment/jobs/{other}/candidates", job["rec"], 200, json={"candidates": [{"full_name": "H", "email": "h@example.org"}]})
    app = f.api("GET", f"/recruitment/applications?job_id={other}&page=1", job["rec"], 200).json()["items"][0]["id"]
    for s in ("shortlisted", "interview", "hired"):
        f.api("POST", f"/recruitment/applications/{app}/stage", job["rec"], 200, json={"stage": s})
    _status(f, job["rec"], other, "closed")
    _delete(f, admin, other, "Hired", 409)


def test_a_remark_on_the_examination_waits_until_it_was_taken(f, admin, db, job):  # noqa: F811
    out = _assess(f, job)
    app = next(a["id"] for a in job["apps"] if a["candidate"] == out["credentials"][0]["candidate"])
    url = f"/recruitment/applications/{app}/reviews"
    f.api("POST", url, job["rec"], 409, json={"about": "exam", "comment": "Too early"})
    h, att = _sit(f, out)
    f.api("POST", url, job["rec"], 409, json={"about": "exam", "comment": "Still writing"})
    r = f.client.post(f"/api/attempts/{att}/submit", headers=h)
    assert r.status_code == 200, r.text
    f.api("POST", url, job["rec"], 422, json={"about": "exam"})                 # a remark needs words or a recommendation
    f.api("POST", url, job["boss"], 201, json={"about": "exam", "comment": "Weak on networks", "recommendation": "hold"})
    d = f.api("GET", f"/recruitment/applications/{app}", job["rec"], 200).json()
    assert [(x["about"], x["interview_id"], x["comment"], x["reviewer"]) for x in d["reviews"]] == [("exam", None, "Weak on networks", "Hana")]
    me = next(c for c in f.api("GET", f"/recruitment/jobs/{job['id']}/results", job["rec"], 200).json()["candidates"] if c["application_id"] == app)
    assert me["reviews"][0]["about"] == "exam"


def test_a_remark_on_an_interview_belongs_to_that_interview(f, db, job):  # noqa: F811
    a, b = job["apps"][0]["id"], job["apps"][1]["id"]
    i = f.api("POST", f"/recruitment/applications/{a}/interviews", job["rec"], 201, json={"title": "Technical", "scheduled_at": "2026-12-10T15:00"}).json()["id"]
    body = {"about": "interview", "interview_id": i, "comment": "Explained volumes well"}
    f.api("POST", f"/recruitment/applications/{a}/reviews", job["rec"], 409, json=body)            # not held yet
    f.api("PUT", f"/recruitment/interviews/{i}", job["rec"], 200, json={"status": "completed"})
    f.api("POST", f"/recruitment/applications/{a}/reviews", job["rec"], 201, json=body)
    f.api("POST", f"/recruitment/applications/{b}/reviews", job["rec"], 404, json=body)            # somebody else's interview
    f.api("POST", f"/recruitment/applications/{a}/reviews", job["rec"], 422, json={"about": "interview", "comment": "Which one?"})
    f.api("POST", f"/recruitment/applications/{a}/reviews", job["rec"], 422, json={"about": "weather", "comment": "x"})
    got = f.api("GET", f"/recruitment/applications/{a}", job["rec"], 200).json()["reviews"]
    assert [(x["about"], x["interview_id"]) for x in got] == [("interview", i)]

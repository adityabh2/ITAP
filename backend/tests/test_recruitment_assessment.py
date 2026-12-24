"""One recruitment assessment for all applicants of a job, and restricted candidate access to sit it.

The job's required skills define the paper (the same split for every candidate), each candidate gets one assignment
and a different paper, the pool is checked before anything is created, candidates sign in only through their access
link and can reach nothing but their own examination, results show on the application, and candidates never count
as employees."""
import pytest
from sqlalchemy import func, select

from app.core import clock
from app.models import (Assessment, AssessmentAssignment, Candidate, Department, Designation, EmployeeProfile,
                        Organization, Skill, User)

from .conftest import ist

REQUIRED = ("Linux", "Docker", "Kubernetes", "AWS")


@pytest.fixture()
def hiring(f, admin, db):
    clock.set_now(ist(2026, 12, 7, 10, 0))
    org_id = db.scalar(select(Organization.id))
    dept, desig = Department(organization_id=org_id, name="DevOps"), Designation(organization_id=org_id, name="DevOps Engineer")
    skills = {n: Skill(name=n) for n in (*REQUIRED, "Terraform")}
    db.add_all([dept, desig, *skills.values()])
    db.commit()
    for name in REQUIRED:   # 6 questions per required skill; the right answer is always "right"
        for i in range(6):
            f.question(admin, f"{name} check{i} alpha{i} omega{i} {name.lower()}{i}", ["right", "wrong", "other"], [0], skill_id=skills[name].id)
    recruiter = f.user("recruiter@test.local", "Rhea Recruiter", roles=("recruiter",))
    job = f.api("POST", "/recruitment/jobs", recruiter, 201, json={
        "title": "DevOps Engineer", "department_id": dept.id, "designation_id": desig.id,
        "skills": [*({"skill_id": skills[n].id} for n in REQUIRED), {"skill_id": skills["Terraform"].id, "importance": "preferred"}]}).json()
    people = [{"full_name": n, "email": f"{n.split()[0].lower()}@example.org"} for n in ("Asha Rao", "Ben Ortiz", "Cara Lim")]
    f.api("POST", f"/recruitment/jobs/{job['id']}/candidates", recruiter, 200, json={"candidates": people})
    return {"recruiter": recruiter, "job": job, "skills": skills}


def _assess(f, h, expect=201, **kw):
    body = {"name": "DevOps Engineer screening", "question_count": 4, "duration_minutes": 20, "window_hours": 24, "mode": "normal",
            "unique_papers": True, **kw}
    return f.api("POST", f"/recruitment/jobs/{h['job']['id']}/assessment", h["recruiter"], expect, json=body).json()


def _apps(f, h):
    return f.api("GET", f"/recruitment/applications?job_id={h['job']['id']}&page=1", h["recruiter"], 200).json()["items"]


def _enter(f, h, app_id):
    """The candidate signs in with a new one-time sign-in. Returns the headers of their restricted session."""
    new = f.api("POST", f"/recruitment/applications/{app_id}/credentials", h["recruiter"], 200).json()
    out = f.client.post("/api/auth/candidate-login", json={"email": new["email"], "password": new["password"]})
    assert out.status_code == 200, out.text
    return {"Authorization": f"Bearer {out.json()['access_token']}"}, out.json()["me"]


def test_one_assessment_for_every_applicant_built_from_the_jobs_required_skills(f, admin, db, hiring):
    employees_before = f.api("GET", "/performance-centre/summary", admin, 200).json()["kpis"]["employees"]
    directory_before = f.api("GET", "/employees?page=1&page_size=100", admin, 200).json()["total"]
    out = _assess(f, hiring)
    assert out["candidates"] == 3 and out["questions"] == 4
    a = db.get(Assessment, out["assessment_id"])
    by_skill = {r["skill_id"]: r["count"] for r in a.settings["blueprint"]}
    assert by_skill == {hiring["skills"][n].id: 1 for n in REQUIRED}            # required skills only, split evenly
    assert a.settings["paper_mode"] == "unique" and a.settings["result_policy"] == "manual"
    assert db.scalar(select(func.count()).select_from(AssessmentAssignment).where(AssessmentAssignment.instance_id == out["instance_id"])) == 3
    assert {x["stage"] for x in _apps(f, hiring)} == {"invited"}
    # Every candidate has a different paper with the same shape.
    users = [db.get(Candidate, x["candidate_id"]).user_id for x in _apps(f, hiring)]
    papers = [f.api("GET", f"/instances/{out['instance_id']}/allocation/papers/{u}", admin, 200).json() for u in users]
    ids = [q["question_id"] for p in papers for q in p]
    assert len(set(ids)) == 12 and all(sorted(q["skill"] for q in p) == sorted(REQUIRED) for p in papers)
    # Candidate accounts are restricted and are not employees.
    for uid in users:
        u = db.get(User, uid)
        assert u.status == "candidate" and db.scalar(select(EmployeeProfile.id).where(EmployeeProfile.user_id == uid)) is None
    assert f.api("GET", "/performance-centre/summary", admin, 200).json()["kpis"]["employees"] == employees_before
    assert f.api("GET", "/employees?page=1&page_size=100", admin, 200).json()["total"] == directory_before
    assert not [p for p in f.api("GET", "/employees/options", admin, 200).json() if p["email"].endswith("@example.org")]
    # Asking again invites nobody twice and makes no second assessment.
    again = _assess(f, hiring, expect=409)
    assert "already" in again["detail"].lower()
    assert db.scalar(select(func.count()).select_from(Assessment)) == 1


def test_too_few_questions_blocks_it_and_keeps_nothing(f, admin, db, hiring):
    out = _assess(f, hiring, expect=409, question_count=12)      # 3 per skill x 3 candidates = 9 needed, 6 exist
    assert "Linux" in out["detail"] and "9" in out["detail"] and "6" in out["detail"]
    assert db.scalar(select(func.count()).select_from(Assessment)) == 0
    assert db.scalar(select(func.count()).select_from(User).where(User.status == "candidate")) == 0
    assert {x["stage"] for x in _apps(f, hiring)} == {"applied"}
    f.api("POST", f"/recruitment/jobs/{hiring['job']['id']}/assessment", f.user("emp@test.local"), 403, json={"name": "x"})


def test_a_candidate_gets_in_only_with_their_own_sign_in_and_reaches_only_their_examination(f, admin, db, hiring):
    out = _assess(f, hiring)
    app = _apps(f, hiring)[0]
    hdr, me = _enter(f, hiring, app["id"])
    assert me["roles"] == ["candidate"] and me["permissions"] == [] and me["onboarding_required"] is False
    mine = f.client.get("/api/my/assessments", headers=hdr).json()["items"]
    assert [x["instance_id"] for x in mine] == [out["instance_id"]]
    home = f.client.get("/api/candidate/home", headers=hdr).json()
    assert home["applications"][0]["job"] == "DevOps Engineer" and home["name"] == app["candidate"]
    for path in ("/api/employees/options", "/api/skills", "/api/recruitment/jobs", "/api/me/expertise", "/api/departments", "/api/modules"):
        assert f.client.get(path, headers=hdr).status_code == 403, path
    assert f.client.post("/api/modules", headers=hdr, json={"name": "Mine", "topics": ["x"]}).status_code == 403
    # A candidate cannot use the employees' sign-in, and the old reusable links are gone.
    assert f.client.post("/api/auth/login", json={"email": app["email"], "password": "anything-At-all-1"}).status_code in (401, 403)
    assert f.client.post("/api/auth/candidate-access", json={"token": "x"}).status_code in (404, 405)
    # An employee cannot make a candidate's sign-in.
    f.api("POST", f"/recruitment/applications/{app['id']}/credentials", f.user("emp@test.local"), 403)


def test_sitting_the_examination_updates_the_pipeline_and_shows_the_result_to_the_recruiter(f, admin, db, hiring):
    out = _assess(f, hiring)
    apps = {x["candidate"]: x for x in _apps(f, hiring)}
    clock.set_now(ist(2026, 12, 7, 10, 5))    # the window has opened
    scores = {}
    for name, correct in (("Asha Rao", 4), ("Ben Ortiz", 2)):
        hdr, _ = _enter(f, hiring, apps[name]["id"])
        st = f.client.post(f"/api/exams/{out['instance_id']}/start", headers=hdr)
        assert st.status_code == 200, st.text
        st = st.json()
        sess = {**hdr, "X-Exam-Session": st["session_token"]}
        for n, q in enumerate(st["questions"]):
            pick = "right" if n < correct else "wrong"
            opt = next(o for o in q["options"] if o["text"] == pick)
            r = f.client.put(f"/api/attempts/{st['attempt']['id']}/answers", headers=sess,
                             json={"attempt_question_id": q["id"], "selected_option_ids": [opt["id"]]})
            assert r.status_code == 200, r.text
        assert f.client.post(f"/api/attempts/{st['attempt']['id']}/submit", headers=sess).status_code == 200
        scores[name] = correct * 25.0
    board = f.api("GET", f"/recruitment/jobs/{hiring['job']['id']}/results", hiring["recruiter"], 200).json()
    assert [(r["candidate"], r["percentage"]) for r in board["candidates"]] == [("Asha Rao", 100.0), ("Ben Ortiz", 50.0), ("Cara Lim", None)]
    assert {s["skill"] for s in board["candidates"][0]["skills"]} == set(REQUIRED)
    stages = {x["candidate"]: x["stage"] for x in _apps(f, hiring)}
    assert stages == {"Asha Rao": "evaluated", "Ben Ortiz": "evaluated", "Cara Lim": "invited"}
    detail = f.api("GET", f"/recruitment/applications/{apps['Asha Rao']['id']}", hiring["recruiter"], 200).json()
    assert detail["result"]["percentage"] == 100.0 and detail["history"][-1]["to_stage"] == "evaluated"
    # The candidate is not shown the score (results are released by the organisation, not automatically).
    hdr, _ = _enter(f, hiring, apps["Asha Rao"]["id"])
    mine = f.client.get("/api/candidate/home", headers=hdr).json()
    assert mine["applications"][0]["status"] == "Completed" and "percentage" not in mine["applications"][0]
    # A person decides: shortlisting is a recorded move, not something the score does.
    f.api("POST", f"/recruitment/applications/{apps['Asha Rao']['id']}/stage", hiring["recruiter"], 200, json={"stage": "shortlisted"})


def test_an_applicant_who_already_has_an_employee_account_is_named_and_left_out(f, admin, db, hiring):
    f.user("dana@example.org", "Dana Employee")
    f.api("POST", f"/recruitment/jobs/{hiring['job']['id']}/candidates", hiring["recruiter"], 200,
          json={"candidates": [{"full_name": "Dana Employee", "email": "dana@example.org"}]})
    out = _assess(f, hiring)
    assert out["candidates"] == 3 and out["skipped"] == [{"candidate": "Dana Employee", "reason": "already has an employee account"}]
    assert db.get(User, db.scalar(select(User.id).where(User.email == "dana@example.org"))).status == "active"


def test_an_unexpected_failure_while_publishing_leaves_no_assessment_and_no_candidate_accounts(f, admin, db, hiring, monkeypatch):
    from app.modules.assessments import service as exams

    def boom(*a, **k):
        raise RuntimeError("database went away")
    monkeypatch.setattr(exams, "create_schedule", boom)
    _assess(f, hiring, expect=500)
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Assessment)) == 0
    assert db.scalar(select(func.count()).select_from(User).where(User.status == "candidate")) == 0
    assert db.scalar(select(func.count()).select_from(Candidate).where(Candidate.user_id.is_not(None))) == 0
    assert {x["stage"] for x in _apps(f, hiring)} == {"applied"}
    monkeypatch.undo()
    assert _assess(f, hiring)["candidates"] == 3          # and it works when tried again


def test_reading_progress_does_not_run_queries_per_candidate(f, admin, db, hiring, engine):
    from sqlalchemy import event
    _assess(f, hiring)

    def count(path):
        seen = []
        listener = lambda *a: seen.append(1)  # noqa: E731
        event.listen(engine, "before_cursor_execute", listener)
        try:
            f.api("GET", path, hiring["recruiter"], 200)
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        return len(seen)
    path = f"/recruitment/jobs/{hiring['job']['id']}/results"
    small = count(path)
    more = [{"full_name": f"Extra {i}", "email": f"extra{i}@example.org"} for i in range(6)]
    f.api("POST", f"/recruitment/jobs/{hiring['job']['id']}/candidates", hiring["recruiter"], 200, json={"candidates": more})
    for n in ("Linux", "Docker", "Kubernetes", "AWS"):
        for i in range(6, 14):
            f.question(admin, f"{n} more{i} beta{i} gamma{i} {n.lower()}x{i}", ["right", "wrong"], [0], skill_id=hiring["skills"][n].id)
    _assess(f, hiring, name="Second batch")
    assert count(path) <= small + 3, "the number of statements must not grow with the number of candidates"


def test_results_do_not_run_queries_per_finished_candidate(f, admin, db, hiring, engine):
    from sqlalchemy import event
    out = _assess(f, hiring)
    clock.set_now(ist(2026, 12, 7, 10, 5))

    def finish(app):
        hdr, _ = _enter(f, hiring, app["id"])
        st = f.client.post(f"/api/exams/{out['instance_id']}/start", headers=hdr).json()
        r = f.client.post(f"/api/attempts/{st['attempt']['id']}/submit", headers={**hdr, "X-Exam-Session": st["session_token"]})
        assert r.status_code == 200, r.text

    def count():
        path = f"/recruitment/jobs/{hiring['job']['id']}/results"
        f.api("GET", path, hiring["recruiter"], 200)   # stages catch up here; the next read only reads
        seen = []
        listener = lambda *a: seen.append(1)  # noqa: E731
        event.listen(engine, "before_cursor_execute", listener)
        try:
            rows = f.api("GET", path, hiring["recruiter"], 200).json()["candidates"]
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        return len(seen), sum(r["percentage"] is not None for r in rows)
    apps = _apps(f, hiring)
    finish(apps[0])
    one, done = count()
    assert done == 1
    finish(apps[1])
    finish(apps[2])
    three, done = count()
    assert done == 3 and three == one, "the number of statements must not grow with the number of results"

"""Recruitment: job openings that use the company's own skill catalogue, external candidates kept apart from
employees, one application per candidate and job, and a traceable pipeline."""
import pytest
from sqlalchemy import func, select

from app.models import Candidate, CandidateApplication, Department, Designation, Organization, Skill, User


@pytest.fixture()
def hiring(f, admin, db):
    org_id = db.scalar(select(Organization.id))
    dept, desig = Department(organization_id=org_id, name="DevOps"), Designation(organization_id=org_id, name="DevOps Engineer")
    skills = {n: Skill(name=n) for n in ("Linux", "Docker", "Kubernetes", "AWS", "Terraform")}
    db.add_all([dept, desig, *skills.values()])
    db.commit()
    recruiter = f.user("recruiter@test.local", "Rhea Recruiter", roles=("recruiter",))
    return {"dept": dept, "desig": desig, "skills": skills, "recruiter": recruiter}


def _job(f, who, h, expect=201, **kw):
    s = h["skills"]
    body = {"title": "DevOps Engineer", "department_id": h["dept"].id, "designation_id": h["desig"].id, "openings": 2,
            "description": "Runs the platform.",
            "skills": [{"skill_id": s["Linux"].id}, {"skill_id": s["Docker"].id}, {"skill_id": s["Kubernetes"].id},
                       {"skill_id": s["AWS"].id}, {"skill_id": s["Terraform"].id, "importance": "preferred"}], **kw}
    return f.api("POST", "/recruitment/jobs", who, expect, json=body).json()


def test_a_recruiter_creates_a_job_from_the_existing_skill_catalogue(f, admin, db, hiring):
    before = db.scalar(select(func.count()).select_from(Skill))
    job = _job(f, hiring["recruiter"], hiring)
    assert job["status"] == "open" and job["department"] == "DevOps" and job["designation"] == "DevOps Engineer"
    assert {(x["skill"], x["importance"]) for x in job["skills"]} == {
        ("Linux", "required"), ("Docker", "required"), ("Kubernetes", "required"), ("AWS", "required"), ("Terraform", "preferred")}
    assert db.scalar(select(func.count()).select_from(Skill)) == before          # no duplicate skills
    assert f.api("GET", f"/recruitment/jobs/{job['id']}", hiring["recruiter"], 200).json()["skills"] == job["skills"]
    # A skill listed twice, an unknown skill or an unknown department is refused.
    s = hiring["skills"]
    f.api("POST", "/recruitment/jobs", admin, 422, json={"title": "X", "skills": [{"skill_id": s["AWS"].id}, {"skill_id": s["AWS"].id}]})
    f.api("POST", "/recruitment/jobs", admin, 404, json={"title": "X", "skills": [{"skill_id": 99999}]})
    f.api("POST", "/recruitment/jobs", admin, 404, json={"title": "X", "department_id": 99999, "skills": []})
    # Employees cannot see or create recruitment records; a recruiter cannot open the employee directory.
    emp = f.user("emp@test.local")
    _job(f, emp, hiring, expect=403)
    f.api("GET", "/recruitment/jobs", emp, 403)
    f.api("GET", "/employees?page=1", hiring["recruiter"], 403)


def test_candidates_are_added_once_and_can_apply_to_several_jobs(f, admin, db, hiring):
    r = hiring["recruiter"]
    job1, job2 = _job(f, r, hiring), _job(f, r, hiring, title="Cloud Engineer")
    people = [{"full_name": "Asha Rao", "email": "asha@example.org"}, {"full_name": "Ben Ortiz", "email": "Ben@Example.org", "phone": "555-0101"}]
    out = f.api("POST", f"/recruitment/jobs/{job1['id']}/candidates", r, 200, json={"candidates": people}).json()
    assert out == {"added": 2, "already": 0}
    # The same request again (a retry, a double click, the same file imported twice) adds nobody twice.
    assert f.api("POST", f"/recruitment/jobs/{job1['id']}/candidates", r, 200, json={"candidates": people}).json() == {"added": 0, "already": 2}
    f.api("POST", f"/recruitment/jobs/{job2['id']}/candidates", r, 200, json={"candidates": [people[0]]})
    assert db.scalar(select(func.count()).select_from(Candidate)) == 2
    assert db.scalar(select(func.count()).select_from(CandidateApplication)) == 3
    rows = f.api("GET", f"/recruitment/applications?job_id={job1['id']}&page=1", r, 200).json()
    assert rows["total"] == 2 and {x["candidate"] for x in rows["items"]} == {"Asha Rao", "Ben Ortiz"}
    assert all(x["stage"] == "applied" for x in rows["items"])
    assert f.api("GET", "/recruitment/applications?q=asha&page=1", r, 200).json()["total"] == 2   # one person, two jobs
    f.api("POST", f"/recruitment/jobs/{job1['id']}/candidates", r, 422, json={"candidates": [{"full_name": "No Mail", "email": "not-an-email"}]})


def test_candidates_never_count_as_employees(f, admin, db, hiring):
    r = hiring["recruiter"]
    job = _job(f, r, hiring)
    users_before = db.scalar(select(func.count()).select_from(User))
    tile_before = f.api("GET", "/performance-centre/summary", admin, 200).json()["kpis"]["employees"]
    f.api("POST", f"/recruitment/jobs/{job['id']}/candidates", r, 200, json={"candidates": [
        {"full_name": f"Applicant {i}", "email": f"a{i}@example.org"} for i in range(5)]})
    assert db.scalar(select(func.count()).select_from(User)) == users_before          # no employee accounts made
    assert f.api("GET", "/performance-centre/summary", admin, 200).json()["kpis"]["employees"] == tile_before
    assert not [e for e in f.api("GET", "/employees?page=1&page_size=100", admin, 200).json()["items"] if "Applicant" in e["full_name"]]
    dash = f.api("GET", "/recruitment/dashboard", r, 200).json()
    assert (dash["jobs"], dash["open_jobs"], dash["candidates"], dash["applications"]) == (1, 1, 5, 5)
    assert dash["stages"]["applied"] == 5


def test_the_pipeline_moves_in_order_and_every_move_is_recorded(f, admin, db, hiring):
    r = hiring["recruiter"]
    job = _job(f, r, hiring)
    f.api("POST", f"/recruitment/jobs/{job['id']}/candidates", r, 200, json={"candidates": [{"full_name": "Asha Rao", "email": "asha@example.org"}]})
    app_id = f.api("GET", f"/recruitment/applications?job_id={job['id']}&page=1", r, 200).json()["items"][0]["id"]
    f.api("POST", f"/recruitment/applications/{app_id}/stage", r, 422, json={"stage": "promoted"})        # not a stage
    f.api("POST", f"/recruitment/applications/{app_id}/stage", r, 409, json={"stage": "hired"})           # cannot skip to hired
    f.api("POST", f"/recruitment/applications/{app_id}/reviews", r, 201, json={"recommendation": "hire", "comment": "Strong on Linux."})   # reviewed while the application is still open
    for stage in ("shortlisted", "interview", "hired"):
        out = f.api("POST", f"/recruitment/applications/{app_id}/stage", r, 200, json={"stage": stage, "note": f"moved to {stage}"}).json()
        assert out["stage"] == stage
    f.api("POST", f"/recruitment/applications/{app_id}/stage", r, 409, json={"stage": "rejected"})        # hired is final
    detail = f.api("GET", f"/recruitment/applications/{app_id}", r, 200).json()
    assert [(h["from_stage"], h["to_stage"]) for h in detail["history"]] == [
        (None, "applied"), ("applied", "shortlisted"), ("shortlisted", "interview"), ("interview", "hired")]
    assert all(h["actor"] == "Rhea Recruiter" for h in detail["history"])
    assert detail["reviews"][0]["recommendation"] == "hire" and detail["reviews"][0]["reviewer"] == "Rhea Recruiter"
    assert f.api("GET", "/recruitment/dashboard", r, 200).json()["stages"]["hired"] == 1


def test_a_job_can_start_from_the_skills_its_department_and_designation_already_require(f, admin, db, hiring):
    from app.models import DepartmentCompetency, DesignationCompetency
    s = hiring["skills"]
    db.add_all([DepartmentCompetency(department_id=hiring["dept"].id, skill_id=s["Linux"].id),
                DesignationCompetency(designation_id=hiring["desig"].id, skill_id=s["AWS"].id),
                DesignationCompetency(designation_id=hiring["desig"].id, skill_id=s["Linux"].id)])
    db.commit()
    r = hiring["recruiter"]
    out = f.api("GET", f"/recruitment/skill-defaults?department_id={hiring['dept'].id}&designation_id={hiring['desig'].id}", r, 200).json()
    assert [(x["skill"], x["source"]) for x in out] == [("AWS", "designation"), ("Linux", "designation")]   # each skill once
    only_dept = f.api("GET", f"/recruitment/skill-defaults?department_id={hiring['dept'].id}", r, 200).json()
    assert [(x["skill"], x["source"]) for x in only_dept] == [("Linux", "department")]
    assert f.api("GET", "/recruitment/skill-defaults", r, 200).json() == []
    f.api("GET", f"/recruitment/skill-defaults?department_id={hiring['dept'].id}", f.user("emp2@test.local"), 403)


def test_a_hiring_manager_sees_only_their_own_jobs_and_cannot_review_a_closed_application(f, admin, db, hiring):
    r = hiring["recruiter"]
    hm = f.user("hm@test.local", "Hana Manager", roles=("hiring_manager",))
    other = f.user("hm2@test.local", "Other Manager", roles=("hiring_manager",))
    mine = _job(f, r, hiring, title="Mine", hiring_manager_id=hm.id)
    theirs = _job(f, r, hiring, title="Theirs", hiring_manager_id=other.id)
    for j in (mine, theirs):
        f.api("POST", f"/recruitment/jobs/{j['id']}/candidates", r, 200, json={"candidates": [{"full_name": "Asha Rao", "email": "asha@example.org"}]})
    assert [j["title"] for j in f.api("GET", "/recruitment/jobs", hm, 200).json()] == ["Mine"]
    f.api("GET", f"/recruitment/jobs/{theirs['id']}", hm, 404)
    f.api("GET", f"/recruitment/jobs/{theirs['id']}/results", hm, 404)
    apps = f.api("GET", "/recruitment/applications?page=1", hm, 200).json()
    assert apps["total"] == 1 and apps["items"][0]["job"] == "Mine"
    their_app = f.api("GET", f"/recruitment/applications?job_id={theirs['id']}&page=1", r, 200).json()["items"][0]["id"]
    f.api("GET", f"/recruitment/applications/{their_app}", hm, 404)
    f.api("POST", f"/recruitment/applications/{their_app}/reviews", hm, 404, json={"comment": "peeking"})
    dash = f.api("GET", "/recruitment/dashboard", hm, 200).json()
    assert (dash["jobs"], dash["applications"]) == (1, 1)
    assert f.api("GET", "/recruitment/dashboard", r, 200).json()["jobs"] == 2          # the recruiter still sees everything
    # A review belongs to a live application: once it is closed nothing more is added.
    my_app = apps["items"][0]["id"]
    f.api("POST", f"/recruitment/applications/{my_app}/reviews", hm, 201, json={"comment": "Good fit", "recommendation": "hire"})
    f.api("POST", f"/recruitment/applications/{my_app}/stage", r, 200, json={"stage": "rejected"})
    out = f.api("POST", f"/recruitment/applications/{my_app}/reviews", hm, 409, json={"comment": "late"}).json()
    assert "rejected" in out["detail"]
    # Only a person who can review candidates can be a job's hiring manager.
    emp = f.user("plain2@test.local")
    out = _job(f, r, hiring, expect=422, title="Bad manager", hiring_manager_id=emp.id)
    assert "hiring manager" in out["detail"].lower()

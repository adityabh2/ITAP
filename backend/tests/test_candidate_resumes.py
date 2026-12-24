"""Candidates' resumes: compared with the job, never deciding anything, and apart from employees."""
import io

import pytest
from sqlalchemy import func, select

from app.models import Candidate, CandidateApplication, Organization, Skill, User
from app.modules.onboarding import resumes

CV = """Ben Ortiz
Email: {mail}
Skills: Linux, Docker
Work Experience
Engineer, Beta Networks (Jan 2020 - Dec 2022)
- Ran Docker hosts on Linux and managed EC2 machines
"""


@pytest.fixture()
def job(f, admin, db):
    assert db.scalar(select(Organization.id))
    s = {n: Skill(name=n) for n in ("Linux", "Docker", "AWS", "Terraform", "Kubernetes")}
    db.add_all(s.values())
    db.commit()
    rec = f.user("rec@test.local", "Rhea", roles=("recruiter",))
    j = f.api("POST", "/recruitment/jobs", rec, 201, json={"title": "DevOps", "skills": [
        {"skill_id": s["Linux"].id}, {"skill_id": s["Docker"].id}, {"skill_id": s["AWS"].id}, {"skill_id": s["Kubernetes"].id},
        {"skill_id": s["Terraform"].id, "importance": "preferred"}]}).json()
    return {"id": j["id"], "rec": rec}


def _send(f, job, *files):
    return f.api("POST", f"/recruitment/jobs/{job['id']}/resumes", job["rec"], 200,
                 files=[("files", (n, io.BytesIO(b.encode()), "text/plain")) for n, b in files]).json()


def test_a_resume_becomes_an_applicant_with_an_explained_match(f, db, job):
    _send(f, job, ("ben.txt", CV.format(mail="ben@example.org")))
    resumes.process_queue(db)
    row = f.api("GET", f"/recruitment/jobs/{job['id']}/resumes", job["rec"], 200).json()["resumes"][0]
    assert (row["name"], row["email"], row["stage"], row["experience_years"]) == ("Ben Ortiz", "ben@example.org", "applied", 3.0)
    m = row["match"]
    assert m["percent"] == round(100 * 3 / 4.5) and m["calculation"].startswith("3 of 4 required, 0 of 1 preferred")
    aws = next(s for s in m["required"] if s["skill"] == "AWS")
    assert aws["found"] and aws["inferred"] and "EC2" in aws["evidence"]
    assert [s["skill"] for s in m["required"] if not s["found"]] == ["Kubernetes"]
    app = f.api("GET", f"/recruitment/applications/{row['application_id']}", job["rec"], 200).json()
    assert app["stage"] == "applied" and app["resume"]["match"]["percent"] == m["percent"]
    # A reviewer who removes a skill changes the figure.
    one = f.api("GET", f"/recruitment/resumes/{row['id']}", job["rec"], 200).json()
    sid = next(s["id"] for s in one["skills"] if s["name"] == "AWS")
    after = f.api("PUT", f"/recruitment/resumes/{row['id']}/skills/{sid}", job["rec"], 200, json={"status": "rejected"}).json()
    assert after["match"]["percent"] == round(100 * 2 / 4.5)


def test_the_same_person_or_file_is_never_added_twice(f, db, job):
    cv = CV.format(mail="ben@example.org")
    out = _send(f, job, ("ben.txt", cv), ("ben-copy.txt", cv), ("bad.exe", "x"))
    assert [x["result"] for x in out["files"]] == ["uploaded", "duplicate", "refused"]
    _send(f, job, ("ben-new.txt", cv + "\nUpdated"))
    resumes.process_queue(db)
    assert db.scalar(select(func.count()).select_from(Candidate)) == 1
    assert db.scalar(select(func.count()).select_from(CandidateApplication)) == 1


def test_missing_details_are_asked_and_employees_are_not_candidates(f, db, job):
    f.user("staff@example.org", "Sam Staff")
    _send(f, job, ("nomail.txt", CV.format(mail="none")), ("staff.txt", CV.format(mail="staff@example.org")))
    resumes.process_queue(db)
    rows = {r["filename"]: r for r in f.api("GET", f"/recruitment/jobs/{job['id']}/resumes", job["rec"], 200).json()["resumes"]}
    assert rows["nomail.txt"]["needs_details"] and rows["staff.txt"]["needs_details"] and "employee" in rows["staff.txt"]["error"]
    assert db.scalar(select(func.count()).select_from(Candidate)) == 0
    f.api("PUT", f"/recruitment/resumes/{rows['staff.txt']['id']}/details", job["rec"], 409, json={"full_name": "Sam", "email": "staff@example.org"})
    done = f.api("PUT", f"/recruitment/resumes/{rows['nomail.txt']['id']}/details", job["rec"], 200, json={"full_name": "Ben Ortiz", "email": "ben@example.org"}).json()
    assert done["stage"] == "applied" and not done["needs_details"]
    assert db.scalar(select(func.count()).select_from(User).where(User.status == "candidate")) == 0


def test_only_people_who_recruit_for_the_job_see_its_resumes(f, db, job):
    out = _send(f, job, ("ben.txt", CV.format(mail="ben@example.org")))
    rid = out["files"][0]["resume_id"]
    hm, emp, hr = f.user("hm@test.local", roles=("hiring_manager",)), f.user("e@test.local"), f.user("hr@test.local", roles=("hr_manager",))
    f.api("GET", f"/recruitment/resumes/{rid}/file", hm, 404)    # another manager's job
    for who in (emp, hr):
        f.api("GET", f"/recruitment/resumes/{rid}/file", who, 403)
    assert b"Ben Ortiz" in f.api("GET", f"/recruitment/resumes/{rid}/file", job["rec"], 200).content

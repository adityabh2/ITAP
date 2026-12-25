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


def _confirm(f, job, *ids):
    return f.api("POST", "/recruitment/resumes/confirm", job["rec"], 200, json={"ids": list(ids)}).json()


def _confirm_all(f, job):
    rows = f.api("GET", f"/recruitment/jobs/{job['id']}/resumes", job["rec"], 200).json()["resumes"]
    return _confirm(f, job, *(r["id"] for r in rows))


def test_several_addresses_are_all_shown_and_a_person_chooses(f, db, job):
    cv = CV.format(mail="hr@agency.example") + "\nReferences\nJane Doe, jane.doe@client.example\nben.ortiz@example.org"
    _send(f, job, ("ben.txt", cv))
    resumes.process_queue(db)
    row = f.api("GET", f"/recruitment/jobs/{job['id']}/resumes", job["rec"], 200).json()["resumes"][0]
    assert row["email_status"] == "several" and row["needs_details"] and row["emails"][0] == "ben.ortiz@example.org" and len(row["emails"]) == 3
    assert _confirm(f, job, row["id"])["results"][0]["result"] == "needs_details"
    assert db.scalar(select(func.count()).select_from(Candidate)) == 0
    done = f.api("PUT", f"/recruitment/resumes/{row['id']}/details", job["rec"], 200, json={"full_name": "Ben Ortiz", "email": "Ben.Ortiz@example.org"}).json()
    assert done["email"] == "ben.ortiz@example.org" and done["editable"]
    # Until the invitation goes out the address can still be corrected, but not to somebody else's.
    f.api("PUT", f"/recruitment/resumes/{row['id']}/details", job["rec"], 422, json={"full_name": "Ben Ortiz", "email": "ben@"})
    fixed = f.api("PUT", f"/recruitment/resumes/{row['id']}/details", job["rec"], 200, json={"full_name": "Ben Ortiz", "email": "ben@example.org"}).json()
    assert fixed["email"] == "ben@example.org" and db.scalar(select(func.count()).select_from(Candidate)) == 1


def test_a_resume_becomes_an_applicant_with_an_explained_match(f, db, job):
    _send(f, job, ("ben.txt", CV.format(mail="ben@example.org")))
    resumes.process_queue(db)
    row = f.api("GET", f"/recruitment/jobs/{job['id']}/resumes", job["rec"], 200).json()["resumes"][0]
    assert (row["candidate_id"], row["email_status"], row["needs_details"]) == (None, "found", False)     # read, but nobody is added yet
    assert _confirm(f, job, row["id"])["added"] == 1 and _confirm(f, job, row["id"])["added"] == 0
    row = f.api("GET", f"/recruitment/jobs/{job['id']}/resumes", job["rec"], 200).json()["resumes"][0]
    assert row["email_status"] == "confirmed" and (row["name"], row["email"], row["stage"], row["experience_years"]) == ("Ben Ortiz", "ben@example.org", "applied", 3.0)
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
    _confirm_all(f, job)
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


def test_the_library_and_the_analysis_cover_every_job_the_person_may_see(f, db, job):
    _send(f, job, ("ben.txt", CV.format(mail="ben@example.org")), ("nomail.txt", CV.format(mail="none")))
    resumes.process_queue(db)
    assert f.api("GET", "/recruitment/resumes?state=confirm", job["rec"], 200).json()["counts"]["confirm"] == 1
    _confirm_all(f, job)
    lib = f.api("GET", "/recruitment/resumes", job["rec"], 200).json()
    assert lib["total"] == 2 and lib["counts"] == {"reading": 0, "details": 1, "confirm": 0, "review": 1, "ready": 0, "all": 2}
    assert lib["items"][0]["job"] == "DevOps"
    assert [r["filename"] for r in f.api("GET", "/recruitment/resumes?state=details", job["rec"], 200).json()["items"]] == ["nomail.txt"]
    assert f.api("GET", "/recruitment/resumes?q=ben@", job["rec"], 200).json()["total"] == 1
    a = f.api("GET", f"/recruitment/resume-analysis?job_id={job['id']}", job["rec"], 200).json()
    assert a["resumes"] == 2 and next(s for s in a["skills"] if s["skill"] == "Linux")["people"] == 2
    assert a["gaps"] == [{"skill": "Kubernetes", "missing": 2, "asked": 2}]
    assert {m["key"]: m["resumes"] for m in a["match"]} == {"strong": 0, "partial": 2, "low": 0}
    assert next(e for e in a["experience"] if e["label"] == "3 to 5 years")["resumes"] == 2
    d = f.api("GET", "/recruitment/dashboard", job["rec"], 200).json()
    assert d["emails"] == {"confirmed": 1, "found": 0, "several": 0, "missing": 1}
    assert d["resumes"]["all"] == 2 and sum(w["applied"] for w in d["weeks"]) == 1 and d["assessments"]["published"] == 0
    # A hiring manager of another job sees none of it, an employee nothing at all.
    other = f.user("hm@test.local", "Hugo", roles=("hiring_manager",))
    assert f.api("GET", "/recruitment/resumes", other, 200).json()["total"] == 0
    assert f.api("GET", "/recruitment/resume-analysis", other, 200).json()["resumes"] == 0
    f.api("GET", f"/recruitment/resume-analysis?job_id={job['id']}", other, 404)
    f.api("GET", "/recruitment/resumes", f.user("emp@test.local", "Eve"), 403)


@pytest.mark.parametrize("asked,years,met", [("3-5 years", 3.0, True), ("5+ years", 3.0, False), ("Up to 2 years", 3.0, None), ("Senior", 3.0, None), ("2 years", None, None)])
def test_experience_is_compared_only_when_the_job_names_a_minimum(asked, years, met):
    from app.modules.recruitment.resumes import experience
    assert experience(asked, years)["met"] is met and experience(None, years) is None


def test_skills_found_in_resumes_can_be_tested_for_everyone(f, admin, db, job):
    _send(f, job, ("ben.txt", CV.format(mail="ben@example.org")))
    resumes.process_queue(db)
    _confirm_all(f, job)
    extra = Skill(name="Ansible")
    db.add(extra)
    db.commit()
    s = f.api("POST", f"/recruitment/jobs/{job['id']}/resume-skills", job["rec"], 200, json={}).json()
    assert s["resumes"] == 1 and {x["skill"]: x["resumes"] for x in s["skills"]}["Kubernetes"] == 0
    body = {"name": "Screen", "question_count": 5, "extra_skill_ids": [extra.id], "mode": "normal"}
    p = f.api("POST", f"/recruitment/jobs/{job['id']}/assessment/preview", job["rec"], 200, json=body).json()
    assert {x["skill"] for x in p["skills"]} == {"Linux", "Docker", "AWS", "Kubernetes", "Ansible"} and p["mode"] == "normal"
    assert f.api("POST", f"/recruitment/jobs/{job['id']}/assessment/preview", job["rec"], 200, json={"name": "Screen", "question_count": 5}).json()["mode"] == "proctored"
    f.api("POST", f"/recruitment/jobs/{job['id']}/assessment/preview", job["rec"], 422, json={**body, "extra_skill_ids": [99999]})


def test_a_resume_is_read_and_matched_right_after_the_upload(f, db, job):
    sent = _send(f, job, ("ben.txt", CV.format(mail="ben@example.org")))["files"][0]
    row = f.api("GET", f"/recruitment/jobs/{job['id']}/resumes", job["rec"], 200).json()
    assert row["reading"] == 0 and row["resumes"][0]["id"] == sent["resume_id"] and row["resumes"][0]["status"] == "ready"
    assert row["resumes"][0]["match"]["percent"] > 0 and row["resumes"][0]["candidate_id"] is None  # matched, and still nobody was added
    again = _send(f, job, ("copy.txt", CV.format(mail="ben@example.org")))["files"][0]
    assert again["result"] == "duplicate" and again["resume_id"] == sent["resume_id"]


def test_reading_switched_off_stays_off_after_an_upload(f, db, job):
    from app.models import SystemState
    from app.workers.worker import DISABLED_KEY
    db.add(SystemState(key=DISABLED_KEY, value=["read_resumes"], updated_at=resumes.clock.now()))
    db.commit()
    _send(f, job, ("ben.txt", CV.format(mail="ben@example.org")))
    assert f.api("GET", f"/recruitment/jobs/{job['id']}/resumes", job["rec"], 200).json()["reading"] == 1


def test_a_file_another_reader_took_is_left_to_them(f, db, job, monkeypatch):
    from sqlalchemy import update

    from app.models import Resume, SystemState
    from app.workers.worker import DISABLED_KEY
    db.add(SystemState(key=DISABLED_KEY, value=["read_resumes"], updated_at=resumes.clock.now()))
    db.commit()
    _send(f, job, ("ben.txt", CV.format(mail="ben@example.org")))
    read, find = [], db.scalar
    monkeypatch.setattr(resumes, "process", lambda _db, r: read.append(r.id))

    def beaten(stmt, *a, **k):  # the other reader claims it between our look and our claim
        rid = find(stmt, *a, **k)
        db.execute(update(Resume).values(status="processing", started_at=resumes.clock.now()))
        db.commit()
        return rid
    monkeypatch.setattr(db, "scalar", beaten)
    assert resumes.process_queue(db) == 0 and read == []

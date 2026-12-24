"""Employee enrollment: the code is compared with HR's records, the e-mail is proven, HR decides, one person stays one record."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.core.crypto import decrypt_str
from app.models import (AuditLog, Department, Designation, EmailNotificationJob, EmployeeProfile, Enrollment, ExpertiseTopic, OnboardingRecord, Organization,
                        RegistrationRequest, Skill, User, UserTopic)
from app.modules.onboarding import service as onboarding

from .enrolling import emailed_code, enroll, mail_on, post

MAIL = "nora@test.local"


@pytest.fixture()
def hr(f, admin):
    return f.user("hr@test.local", "Hana HR", roles=("hr_manager",))


@pytest.fixture()
def roster(db, hr):
    """HR prepared one person: code EMP-7, in Support."""
    org = db.scalar(select(Organization.id))
    dept, other, desig = Department(organization_id=org, name="Support"), Department(organization_id=org, name="Sales"), Designation(organization_id=org, name="Engineer")
    db.add_all([dept, other, desig, Skill(name="Linux")])
    db.flush()
    rec = OnboardingRecord(organization_id=org, full_name="Nora New", email=MAIL, employee_code="EMP-7", department_id=dept.id, status="draft")
    db.add(rec)
    db.commit()
    return {"dept": dept.id, "other": other.id, "desig": desig.id, "rec": rec.id}


def _list(f, hr, status="open"):
    return f.api("GET", f"/registrations?status={status}&page=1", hr, 200).json()["items"]


def test_the_whole_way_from_code_to_the_first_sign_in(f, client, db, hr, roster):
    mail_on(db)
    s = post(client, "start", employee_code="emp-7", email="Nora@test.local")
    assert s["state"] == "verify" and "code" not in s
    post(client, "profile", 409, ticket=s["ticket"])                                        # nothing is shown before the e-mail is proven
    post(client, "verify", 422, ticket=s["ticket"], code="000000" if emailed_code(db, MAIL) != "000000" else "111111")
    post(client, "verify", ticket=s["ticket"], code=emailed_code(db, MAIL))
    p = post(client, "profile", ticket=s["ticket"])
    assert p["on_roster"] and p["known"]["department_id"] == roster["dept"] and p["skills"] == ["Linux"]
    done = post(client, "finish", 201, ticket=s["ticket"], full_name="Nora New", department_id=roster["other"], new_designation="Site Reliability Lead",
                topics=["linux", "Tetra radio"], levels={"linux": 3}, details={"Linux": {"years": 4.5, "note": "Ran 40 servers"}})
    assert done == {"status": "pending"}
    post(client, "finish", 410, ticket=s["ticket"], full_name="Nora New", topics=["x"])      # a ticket works once
    row = _list(f, hr)[0]
    assert row["on_roster"] and row["email_verified"] and row["department_id"] == roster["dept"]                          # HR's department stays
    assert row["requested_designation_name"] == "Site Reliability Lead"
    assert {"name": "Linux", "level": 3, "years": 4.5, "note": "Ran 40 servers"} in row["skills"]
    assert client.post("/api/auth/login", json={"email": MAIL, "password": "anything"}).status_code == 401
    f.api("POST", f"/registrations/{row['id']}/approve", hr, 409, json={})                  # the title must be settled first
    f.api("POST", f"/registrations/{row['id']}/approve", hr, 200, json={"add_designation": True})
    u = db.scalar(select(User).where(User.email == MAIL))
    db.refresh(u)
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == u.id))
    assert u.status == "active" and prof.employee_code.lower() == "emp-7" and db.get(Designation, prof.designation_id).name == "Site Reliability Lead"
    assert db.scalar(select(func.count()).select_from(User).where(User.email == MAIL)) == 1
    me = client.post("/api/auth/login", json={"email": "EMP-7", "password": decrypt_str(u.temp_password_encrypted)})
    assert me.status_code == 200 and me.json()["me"]["onboarding_required"] is False         # nothing is asked a second time


def test_a_wrong_code_a_wrong_address_and_a_used_code_are_refused(f, client, db, hr, roster):
    for code, mail in (("EMP-8", MAIL), ("EMP-7", "else@test.local")):
        r = client.post("/api/auth/enroll/start", json={"employee_code": code, "email": mail})
        assert r.status_code == 409 and "do not match" in r.json()["detail"]                 # the same words: neither half is confirmed
    assert db.scalar(select(func.count()).select_from(User).where(User.email.in_([MAIL, "else@test.local"]))) == 0
    enroll(client, db, new_designation="Engineer")
    assert post(client, "start", employee_code="EMP-7", email=MAIL) == {"state": "waiting", "status": "pending"}
    f.api("POST", f"/registrations/{_list(f, hr)[0]['id']}/approve", hr, 200, json={})
    r = client.post("/api/auth/enroll/start", json={"employee_code": "EMP-7", "email": MAIL})
    assert r.status_code == 409 and "already have an account" in r.json()["detail"]
    assert client.post("/api/auth/enroll/start", json={"employee_code": "EMP-7", "email": "thief@test.local"}).status_code == 409


def test_a_code_expires_and_cannot_be_guessed(client, db, roster):
    mail_on(db)
    s = post(client, "start", employee_code="EMP-7", email=MAIL)
    right = emailed_code(db, MAIL)
    wrong = "123456" if right != "123456" else "654321"
    for _ in range(5):
        post(client, "verify", 422, ticket=s["ticket"], code=wrong)
    post(client, "verify", 409, ticket=s["ticket"], code=right)                               # five wrong tries end this code
    assert db.scalar(select(Enrollment.code_hash)) != right
    clock.set_now(clock.now() + timedelta(minutes=2))
    post(client, "resend", ticket=s["ticket"])
    fresh = emailed_code(db, MAIL)
    clock.set_now(clock.now() + timedelta(minutes=11))
    post(client, "verify", 409, ticket=s["ticket"], code=fresh)


def test_an_exception_request_reaches_hr_and_a_foreign_code_must_be_corrected(f, admin, client, db, hr):
    f.api("POST", "/employees", admin, 201, json={"full_name": "Omar Old", "email": "omar@test.local", "employee_code": "emp-9"})
    assert enroll(client, db, code="EMP-9", exception=True) == {"status": "pending"}          # the sender learns nothing
    row = _list(f, hr)[0]
    assert row["on_roster"] is False and row["code_belongs_to"] == "Omar Old"
    assert "Omar Old" in f.api("POST", f"/registrations/{row['id']}/approve", hr, 409, json={}).json()["detail"]
    f.api("POST", f"/registrations/{row['id']}/approve", hr, 200, json={"employee_code": "EMP-10"})
    assert db.scalar(select(EmployeeProfile.employee_code).where(EmployeeProfile.user_id == row["user_id"])) == "EMP-10"


def test_hr_approving_the_record_first_makes_no_second_account(f, client, db, hr, roster):
    enroll(client, db, designation_id=roster["desig"])
    rec = db.get(OnboardingRecord, roster["rec"])
    db.refresh(rec)
    assert rec.user_id and not [p for p in onboarding.problems(db, [rec])[rec.id] if p["kind"] == "duplicate"]
    rec.status, rec.approved_by, rec.designation_id = "approved", hr.id, roster["desig"]
    db.commit()
    assert onboarding.make_accounts(db) == 1 and onboarding.make_accounts(db) == 0
    db.expire_all()
    assert db.scalar(select(User.status).where(User.email == MAIL)) == "active"
    assert db.scalar(select(RegistrationRequest.status)) == "approved" and db.get(OnboardingRecord, roster["rec"]).status == "account_created"
    assert db.scalar(select(func.count()).select_from(User).where(User.email == MAIL)) == 1


def test_automatic_approval_needs_the_switch_the_records_and_a_proven_address(f, client, db, admin, hr, roster):
    f.api("PUT", "/onboarding/rules", admin, 200, json={"auto_approve_enrollment": True})
    assert enroll(client, db, designation_id=roster["desig"])["status"] == "pending"          # no mail server: nobody proved the address
    db.add(OnboardingRecord(organization_id=hr.organization_id, full_name="Mia", email="mia@test.local", employee_code="EMP-8", status="draft"))
    db.commit()
    mail_on(db)
    assert enroll(client, db, "mia@test.local", "EMP-8", department_id=roster["dept"], designation_id=roster["desig"])["status"] == "active"
    assert enroll(client, db, "zed@test.local", "EMP-99", exception=True, department_id=roster["dept"], designation_id=roster["desig"])["status"] == "pending"


def test_required_details_are_checked_and_departments_are_never_made_up(client, db, roster):
    s = post(client, "start", employee_code="EMP-7", email=MAIL)
    for bad in ({"topics": []}, {}, {"designation_id": 999}):
        post(client, "finish", 422, ticket=s["ticket"], **{"full_name": "Nora New", "topics": ["Linux"], **bad})
    x = post(client, "start", employee_code="EMP-50", email="x@test.local", exception=True)
    assert "department" in post(client, "finish", 422, ticket=x["ticket"], full_name="Xa Xu", topics=["Linux"], designation_id=roster["desig"])["detail"]


def test_resume_suggestions_only_when_switched_on_and_nothing_is_kept(f, client, db, admin, roster):
    s = post(client, "start", employee_code="EMP-7", email=MAIL)
    cv = {"file": ("cv.txt", b"Nora New\nExperience\nEngineer, Acme, 2020 - 2024\n- Ran Linux servers\nSkills\nLinux, Docker", "text/plain")}
    assert client.post("/api/auth/enroll/resume", data={"ticket": s["ticket"]}, files=cv).status_code == 403
    f.api("PUT", "/onboarding/rules", admin, 200, json={"employee_resume": True})
    out = client.post("/api/auth/enroll/resume", data={"ticket": s["ticket"]}, files=cv)
    assert out.status_code == 200 and {"Linux", "Docker"} <= {x["name"] for x in out.json()["skills"]}
    assert db.scalar(select(func.count()).select_from(UserTopic)) == 0
    assert client.post("/api/auth/enroll/resume", data={"ticket": "wrong-ticket-value"}, files=cv).status_code == 410


def test_missing_skills_wait_for_hr_and_become_one_catalogue_entry(f, client, db, admin, hr, roster):
    enroll(client, db, topics=["Linux", "Linx", "Tetra radio", "tetra  RADIO"], designation_id=roster["desig"])
    new = f.api("GET", "/expertise/new-skills", hr, 200).json()
    assert [(t["name"], t["similar"] and t["similar"]["name"]) for t in new] == [("Linx", "Linux"), ("Tetra radio", None)]
    linux = db.scalar(select(Skill.id).where(Skill.name == "Linux"))
    f.api("POST", f"/expertise/topics/{new[0]['id']}/catalogue", hr, 200, json={"skill_id": linux})
    f.api("POST", f"/expertise/topics/{new[1]['id']}/catalogue", hr, 200, json={})
    assert f.api("GET", "/expertise/new-skills", hr, 200).json() == []
    assert sorted(db.scalars(select(Skill.name))) == ["Linux", "Tetra radio"]
    mine = set(db.scalars(select(ExpertiseTopic.name).join(UserTopic, UserTopic.topic_id == ExpertiseTopic.id)))
    assert mine == {"Linux", "Tetra radio"}
    f.api("GET", "/expertise/new-skills", f.user("e@test.local", "Eve"), 403)


def test_unfinished_enrollments_are_forgotten_and_the_code_leaves_the_queue_encrypted(client, db, roster):
    from app.modules.auth.enrollment import purge
    mail_on(db)
    post(client, "start", employee_code="EMP-7", email=MAIL)
    job = db.scalar(select(EmailNotificationJob).where(EmailNotificationJob.template_code == "enrollment_code"))
    assert decrypt_str(job.context["code_enc"]) not in str(job.context)
    assert purge(db) == 0
    clock.set_now(clock.now() + timedelta(days=2))
    assert purge(db) == 1


def test_the_old_open_registration_is_gone(client):
    for path in ("register", "access-request"):
        assert client.post(f"/api/auth/{path}", json={}).status_code in (404, 405)


def test_refused_codes_are_logged_without_the_address(client, db, admin):
    client.post("/api/auth/enroll/start", json={"employee_code": "EMP-1", "email": MAIL})
    row = db.scalar(select(AuditLog).where(AuditLog.action == "auth.enroll_refused"))
    assert row.new_values == {"employee_code": "EMP-1"}

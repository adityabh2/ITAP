"""An employee who is not on HR's records asks for access. The request always reaches the people who approve, the
account is made ready only by their approval, and the sign-in details go to the person by e-mail."""
import pytest
from sqlalchemy import func, select

from app.core.crypto import decrypt_str
from app.models import AuditLog, EmailNotificationJob, EmployeeProfile, Notification, RegistrationRequest, User

from .enrolling import enroll, mail_on

ASK = {"full_name": "Nora New", "email": "nora@test.local", "employee_code": "EMP-7"}


def _ask(client, db, email=ASK["email"], employee_code=ASK["employee_code"], **kw):
    return enroll(client, db, email, employee_code, exception=True, **{"full_name": ASK["full_name"], **kw})


@pytest.fixture()
def hr(f, admin):
    return f.user("hr@test.local", "Hana HR", roles=("hr_manager",))


def _list(f, hr, status="open"):
    return f.api("GET", f"/registrations?status={status}&page=1", hr, 200).json()["items"]


def test_a_request_reaches_hr_and_approval_sends_a_temporary_password(f, client, db, hr):
    assert _ask(client, db) == {"status": "pending"}
    row = _list(f, hr)[0]
    assert (row["full_name"], row["employee_code"], row["stage"], row["known_employee"], row["code_belongs_to"]) == ("Nora New", "EMP-7", "pending", False, None)
    assert db.scalar(select(Notification.link).where(Notification.user_id == hr.id)) == "/admin/onboarding?view=requests"
    assert client.post("/api/auth/login", json={"email": ASK["email"], "password": "anything"}).status_code == 401  # no password exists yet
    f.api("POST", f"/registrations/{row['id']}/approve", hr, 200, json={})
    u = db.scalar(select(User).where(User.email == ASK["email"]))
    db.refresh(u)
    assert u.status == "active" and u.must_change_password
    sent = [j.template_code for j in db.scalars(select(EmailNotificationJob).where(EmailNotificationJob.user_id == u.id))]
    assert sent.count("temp_password") == 1 and "account_approved" not in sent
    pw = decrypt_str(u.temp_password_encrypted)
    me = client.post("/api/auth/login", json={"email": "EMP-7", "password": pw})  # the code works too
    assert me.status_code == 200 and me.json()["me"]["user"]["must_change_password"] is True
    assert f.api("GET", "/registrations/counts", hr, 200).json()["approved"] == 1
    head = {"Authorization": f"Bearer {me.json()['access_token']}"}
    assert client.post("/api/auth/change-password", headers=head, json={"current_password": pw, "new_password": "MyOwn-Passw0rd"}).status_code == 200
    assert _list(f, hr, "activated")[0]["full_name"] == "Nora New"


def test_asking_twice_makes_one_request_and_one_account(f, client, db, hr):
    _ask(client, db)
    _ask(client, db, email="NORA@test.local")
    assert db.scalar(select(func.count()).select_from(RegistrationRequest)) == 1
    assert db.scalar(select(func.count()).select_from(User).where(User.email == ASK["email"])) == 1
    f.api("POST", f"/registrations/{_list(f, hr)[0]['id']}/approve", hr, 200, json={})
    assert f.api("POST", f"/registrations/{_list(f, hr, 'approved')[0]['id']}/approve", hr, 409, json={}).json()
    assert client.post("/api/auth/enroll/start", json={"employee_code": "EMP-7", "email": ASK["email"]}).status_code == 409


def test_somebody_hr_already_added_is_recognised_not_duplicated(f, admin, client, db, hr):
    made = f.api("POST", "/employees", admin, 201, json={"full_name": "Nora New", "email": ASK["email"], "employee_code": "EMP-7"}).json()
    u = db.get(User, made["id"])
    u.created_at = u.created_at.replace(year=u.created_at.year - 1)
    db.commit()
    _ask(client, db)
    row = _list(f, hr)[0]
    assert row["user_id"] == made["id"] and row["known_employee"] is True and row["code_belongs_to"] is None
    f.api("POST", f"/registrations/{row['id']}/approve", hr, 200, json={})
    assert db.scalar(select(func.count()).select_from(EmployeeProfile).where(EmployeeProfile.employee_code == "EMP-7")) == 1


def test_a_code_that_belongs_to_somebody_else_is_shown_to_hr_only_and_must_be_corrected(f, admin, client, db, hr):
    f.api("POST", "/employees", admin, 201, json={"full_name": "Omar Old", "email": "omar@test.local", "employee_code": "emp-7"})
    assert _ask(client, db) == {"status": "pending"}  # the sender learns nothing
    row = _list(f, hr)[0]
    assert row["code_belongs_to"] == "Omar Old"
    assert "Omar Old" in f.api("POST", f"/registrations/{row['id']}/approve", hr, 409, json={}).json()["detail"]
    f.api("POST", f"/registrations/{row['id']}/approve", hr, 200, json={"employee_code": "EMP-8"})
    assert db.scalar(select(EmployeeProfile.employee_code).where(EmployeeProfile.user_id == row["user_id"])) == "EMP-8"


def test_review_question_answer_and_rejection(f, client, db, hr):
    _ask(client, db)
    rid = _list(f, hr)[0]["id"]
    f.api("POST", f"/registrations/{rid}/review", hr, 200)
    assert _list(f, hr, "under_review")
    f.api("POST", f"/registrations/{rid}/ask", hr, 200, json={"note": "Which office do you work in?"})
    assert db.scalar(select(func.count()).select_from(EmailNotificationJob).where(EmailNotificationJob.template_code == "access_more_info")) == 1
    _ask(client, db, full_name="Nora New, Pune")
    row = _list(f, hr, "pending")[0]
    assert row["id"] == rid and row["full_name"] == "Nora New, Pune"
    f.api("POST", f"/registrations/{rid}/reject", hr, 200, json={"note": "Not an employee"})
    assert f.api("GET", "/registrations/counts", hr, 200).json() == {"pending": 0, "under_review": 0, "more_info": 0, "approved": 0, "activated": 0, "rejected": 1, "open": 0, "all": 1}
    f.api("POST", f"/registrations/{rid}/ask", hr, 409, json={"note": "Too late"})


def test_a_department_head_decides_only_requests_for_their_department(f, admin, client, db, hr):
    head = f.user("head@test.local", "Dev Head", roles=("department_head",))
    mine = f.api("POST", "/departments", admin, 201, json={"name": "Mine", "head_user_id": head.id}).json()["id"]
    other = f.api("POST", "/departments", admin, 201, json={"name": "Other"}).json()["id"]
    _ask(client, db, department_id=other)
    _ask(client, db, email="mia@test.local", employee_code="EMP-8", department_id=mine)
    assert [r["email"] for r in _list(f, head)] == ["mia@test.local"]
    foreign = next(r["id"] for r in _list(f, hr) if r["email"] == ASK["email"])
    f.api("POST", f"/registrations/{foreign}/approve", head, 404, json={})
    f.api("GET", "/registrations/counts", f.user("e@test.local", "Eve"), 403)


def test_switched_off_means_no_requests(f, admin, client):
    f.api("PUT", "/organization/settings", admin, 200, json={"allow_self_registration": False})
    assert client.post("/api/auth/enroll/start", json={"employee_code": "EMP-7", "email": ASK["email"]}).status_code == 403


def test_without_mail_the_approver_gets_the_password_once_to_pass_on(f, client, db, hr):
    """Nothing is sent when no mail server is set up: the approver must hear that, not "on their way"."""
    _ask(client, db)
    out = f.api("POST", f"/registrations/{_list(f, hr)[0]['id']}/approve", hr, 200, json={}).json()
    assert out["emailed"] is False
    assert client.post("/api/auth/login", json={"email": ASK["email"], "password": out["temp_password"]}).status_code == 200
    assert "employee.temp_password_view" in set(db.scalars(select(AuditLog.action)))


def test_with_mail_the_approver_never_sees_the_password(f, client, db, hr):
    mail_on(db)
    _ask(client, db)
    out = f.api("POST", f"/registrations/{_list(f, hr)[0]['id']}/approve", hr, 200, json={}).json()
    assert out == {"ok": True, "emailed": True, "temp_password": None}

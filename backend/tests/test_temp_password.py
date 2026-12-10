"""An administrator can create a person with a temporary password: the person signs in with it straight away, is
made to choose their own, and until then the administrator can look the temporary password up again. It is also
e-mailed to the person. It is stored encrypted, never in the audit log and never in plain text in the mail queue."""
from sqlalchemy import select

from app.models import AuditLog, EmailNotificationJob, EmailTemplate, User
from app.modules.notifications.service import render, send_context

TEMP = "Temp-Pass-4821"
OWN = "My0wn-Choice-77"


def _create(f, admin, email="new@test.local", expect=201, **extra):
    return f.api("POST", "/employees", admin, expect, json={"full_name": "Nina New", "email": email, **extra})


def _login(client, email, password, expect=200):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == expect, r.text
    return r.json()


def test_person_created_with_a_temporary_password_can_sign_in_and_must_change_it(f, admin, client, db):
    out = _create(f, admin, temp_password=TEMP).json()
    assert out["status"] == "active" and out["has_temp_password"] is True
    me = _login(client, "new@test.local", TEMP)
    assert me["me"]["user"]["must_change_password"] is True
    h = {"Authorization": f"Bearer {me['access_token']}"}
    assert client.post("/api/auth/change-password", headers=h,
                       json={"current_password": TEMP, "new_password": OWN}).status_code == 200
    _login(client, "new@test.local", OWN)
    db.expire_all()
    u = db.scalar(select(User).where(User.email == "new@test.local"))
    assert u.must_change_password is False and u.temp_password_encrypted is None  # nothing left to look up


def test_without_a_temporary_password_the_invitation_flow_is_unchanged(f, admin, db):
    out = _create(f, admin).json()
    assert out["status"] == "invited" and out["has_temp_password"] is False
    codes = set(db.scalars(select(EmailNotificationJob.template_code).where(EmailNotificationJob.user_id == out["id"])))
    assert codes == {"invitation"}


def test_a_weak_temporary_password_is_refused_and_nobody_is_created(f, admin, db):
    r = _create(f, admin, expect=422, temp_password="abc")
    assert "password" in r.json()["detail"].lower()
    assert db.scalar(select(User).where(User.email == "new@test.local")) is None


def test_the_temporary_password_is_emailed_but_not_kept_in_plain_text(f, admin, db):
    out = _create(f, admin, temp_password=TEMP).json()
    jobs = list(db.scalars(select(EmailNotificationJob).where(EmailNotificationJob.user_id == out["id"])))
    assert [j.template_code for j in jobs] == ["temp_password"]  # no activation link as well
    assert jobs[0].to_email == "new@test.local" and TEMP not in str(jobs[0].context)
    tpl = db.scalar(select(EmailTemplate).where(EmailTemplate.code == "temp_password"))
    body = render(tpl.body, send_context(jobs[0].context))
    assert TEMP in body and "new@test.local" in body and "/login" in body and "Nina New" in body
    u = db.get(User, out["id"])
    assert u.temp_password_encrypted and TEMP not in u.temp_password_encrypted
    for row in db.scalars(select(AuditLog)):
        assert TEMP not in f"{row.old_values} {row.new_values}"


def test_administrator_can_look_it_up_until_the_person_changes_it(f, admin, client, db):
    out = _create(f, admin, temp_password=TEMP).json()
    emp = f.user("peer@test.local", "Pia Peer")
    assert f.api("GET", f"/employees/{out['id']}/temp-password", admin, 200).json() == {"temp_password": TEMP}
    f.api("GET", f"/employees/{out['id']}/temp-password", emp, 403)
    assert db.scalar(select(AuditLog.id).where(AuditLog.action == "employee.temp_password_view",
                                               AuditLog.entity_id == str(out["id"]))) is not None
    h = {"Authorization": f"Bearer {_login(client, 'new@test.local', TEMP)['access_token']}"}
    client.post("/api/auth/change-password", headers=h, json={"current_password": TEMP, "new_password": OWN})
    f.api("GET", f"/employees/{out['id']}/temp-password", admin, 404)
    assert f.api("GET", f"/employees/{out['id']}", admin, 200).json()["has_temp_password"] is False


def test_administrator_can_set_a_temporary_password_for_an_existing_person(f, admin, client, db):
    out = _create(f, admin).json()  # invited, never signed in
    r = f.api("POST", f"/employees/{out['id']}/temp-password", admin, 200, json={"temp_password": TEMP}).json()
    assert r["status"] == "active" and r["has_temp_password"] is True
    assert _login(client, "new@test.local", TEMP)["me"]["user"]["must_change_password"] is True
    f.api("POST", f"/employees/{out['id']}/temp-password", admin, 422, json={"temp_password": "abc"})
    emp = f.user("peer@test.local", "Pia Peer")
    f.api("POST", f"/employees/{out['id']}/temp-password", emp, 403, json={"temp_password": TEMP})
    f.api("POST", f"/employees/{admin.id}/temp-password", admin, 400, json={"temp_password": TEMP})  # not your own


def test_deleting_the_person_removes_the_stored_temporary_password(f, admin, db):
    out = _create(f, admin, temp_password=TEMP).json()
    f.api("DELETE", f"/employees/{out['id']}", admin, 200, json={"confirm_name": "Nina New"})
    db.expire_all()
    assert db.get(User, out["id"]).temp_password_encrypted is None
    f.api("GET", f"/employees/{out['id']}/temp-password", admin, 404)

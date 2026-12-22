"""Reported from the live site: a person who registered could never sign in. Sign-in said "Please verify your e-mail
address first", but the server had no working mail delivery, so the verification e-mail never arrived, and the
administrator could not approve them either ("has not verified their e-mail yet").

Verifying by e-mail is only asked for when e-mail can actually be sent, and an administrator's approval always lets a
person in."""
from sqlalchemy import select

from app.models import EmailNotificationJob, EmailProviderSettings, User

from .conftest import PASSWORD

BODY = {"full_name": "Nora New", "email": "nora@test.local", "password": PASSWORD}


def _login(client, expect):
    r = client.post("/api/auth/login", json={"email": BODY["email"], "password": PASSWORD})
    assert r.status_code == expect, r.text
    return r.json()


def test_without_mail_delivery_registration_goes_straight_to_approval(f, admin, client, db):
    assert db.scalar(select(EmailProviderSettings)) is None           # no mail delivery on this server
    r = client.post("/api/auth/register", json=BODY)
    assert r.status_code == 201 and r.json()["status"] == "pending_approval"
    assert "awaiting approval" in _login(client, 403)["detail"]       # an honest message: nothing to verify
    assert db.scalar(select(EmailNotificationJob).where(EmailNotificationJob.template_code == "verify_email")) is None
    req = f.api("GET", "/registrations", admin, 200).json()[0]
    f.api("POST", f"/registrations/{req['id']}/approve", admin, 200, json={})
    assert _login(client, 200)["me"]["user"]["email"] == BODY["email"]


def test_with_mail_delivery_the_address_is_still_verified_first(f, admin, client, db):
    db.add(EmailProviderSettings(host="smtp.test.local", port=587, sender_email="itap@test.local", is_enabled=True))
    db.commit()
    assert client.post("/api/auth/register", json=BODY).json()["status"] == "pending_verification"
    assert "verify your e-mail" in _login(client, 403)["detail"]
    assert db.scalar(select(EmailNotificationJob).where(EmailNotificationJob.template_code == "verify_email")) is not None


def test_an_administrator_can_approve_someone_whose_verification_mail_never_arrived(f, admin, client, db):
    """The accounts already stuck on the live site: registered while verification was demanded."""
    db.add(EmailProviderSettings(host="smtp.test.local", port=587, sender_email="itap@test.local", is_enabled=True))
    db.commit()
    client.post("/api/auth/register", json=BODY)
    _login(client, 403)
    req = next(r for r in f.api("GET", "/registrations", admin, 200).json() if r["email"] == BODY["email"])
    f.api("POST", f"/registrations/{req['id']}/approve", admin, 200, json={})
    u = db.scalar(select(User).where(User.email == BODY["email"]))
    db.refresh(u)
    assert u.status == "active" and u.email_verified is True
    assert _login(client, 200)["me"]["roles"] == ["employee"]


def _verify(client, db):
    from app.core.security import hash_token
    from app.models import EmployeeInvitation
    inv = db.scalar(select(EmployeeInvitation).where(EmployeeInvitation.purpose == "verify_email"))
    inv.token_hash = hash_token("known-token")
    db.commit()
    return client.post("/api/auth/verify-email", json={"token": "known-token"}).json()["status"]


def test_by_default_a_verified_address_is_active_at_once_without_an_administrator(f, admin, client, db):
    db.add(EmailProviderSettings(host="smtp.test.local", port=587, sender_email="talvo@test.local", is_enabled=True))
    db.commit()
    assert client.post("/api/auth/register", json=BODY).json()["status"] == "pending_verification"
    assert _verify(client, db) == "active"
    assert _login(client, 200)["me"]["roles"] == ["employee"]


def test_automatic_activation_never_lets_in_an_unverified_address(f, admin, client, db):
    """With no mail server, or with verification switched off, nobody has proved the address is theirs."""
    f.api("PUT", "/organization/settings", admin, 200, json={"auto_approve_registrations": True})
    assert client.post("/api/auth/register", json=BODY).json()["status"] == "pending_approval"      # no mail server
    f.api("PUT", "/organization/settings", admin, 200, json={"require_email_verification": False})
    other = {**BODY, "email": "second@test.local"}
    assert client.post("/api/auth/register", json=other).json()["status"] == "pending_approval"
    assert db.scalar(select(User.email_verified).where(User.email == "second@test.local")) is False

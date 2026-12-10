"""An account that still has the password it was created with is told to choose its own after signing in."""
from sqlalchemy import select

from app.core.config import settings
from app.models import User
from app.services.bootstrap import bootstrap
from tests.conftest import PASSWORD

NEW = "An0therStrongOne"


def _login(client, email, password=PASSWORD):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def test_ordinary_account_is_not_asked_to_change_its_password(f, client):
    f.user("own@test.local")
    assert _login(client, "own@test.local")["me"]["user"]["must_change_password"] is False


def test_seeded_administrator_must_change_the_default_password(db, client, monkeypatch):
    monkeypatch.setattr(settings, "seed_admin_email", "seed@test.local")
    monkeypatch.setattr(settings, "seed_admin_password", PASSWORD)
    bootstrap(db)
    assert db.scalar(select(User).where(User.email == "seed@test.local")).must_change_password is True
    assert _login(client, "seed@test.local")["me"]["user"]["must_change_password"] is True


def test_changing_the_password_clears_the_flag(f, db, client):
    u = f.user("temp@test.local")
    u.must_change_password = True
    db.commit()
    out = _login(client, "temp@test.local")
    assert out["me"]["user"]["must_change_password"] is True
    h = {"Authorization": f"Bearer {out['access_token']}"}
    r = client.post("/api/auth/change-password", headers=h, json={"current_password": PASSWORD, "new_password": NEW})
    assert r.status_code == 200, r.text
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).json()
    assert me["user"]["must_change_password"] is False
    assert _login(client, "temp@test.local", NEW)["me"]["user"]["must_change_password"] is False


def test_the_new_password_must_differ_from_the_current_one(f, db, client):
    u = f.user("same@test.local")
    u.must_change_password = True
    db.commit()
    h = {"Authorization": f"Bearer {_login(client, 'same@test.local')['access_token']}"}
    r = client.post("/api/auth/change-password", headers=h, json={"current_password": PASSWORD, "new_password": PASSWORD})
    assert r.status_code == 400
    assert "different" in r.json()["detail"].lower()
    db.refresh(u)
    assert u.must_change_password is True


def test_an_existing_administrator_still_on_the_configured_password_is_flagged_at_start(db, monkeypatch):
    monkeypatch.setattr(settings, "seed_admin_email", "old@test.local")
    monkeypatch.setattr(settings, "seed_admin_password", PASSWORD)
    bootstrap(db)
    u = db.scalar(select(User).where(User.email == "old@test.local"))
    u.must_change_password = False  # as left by an installation older than migration 0018
    db.commit()
    bootstrap(db)
    db.refresh(u)
    assert u.must_change_password is True


def test_an_administrator_who_already_chose_a_password_is_left_alone(db, monkeypatch):
    from app.core.security import hash_password
    monkeypatch.setattr(settings, "seed_admin_email", "done@test.local")
    monkeypatch.setattr(settings, "seed_admin_password", PASSWORD)
    bootstrap(db)
    u = db.scalar(select(User).where(User.email == "done@test.local"))
    u.password_hash, u.must_change_password = hash_password(NEW), False
    db.commit()
    bootstrap(db)
    db.refresh(u)
    assert u.must_change_password is False


def test_changing_the_configured_administrator_email_does_not_break_start(db, monkeypatch):
    """Seen on the first server deploy: the e-mail in .env was changed after the first start, and the second
    administrator collided with the first one's employee code, so the application refused to start."""
    from app.models import EmployeeProfile
    monkeypatch.setattr(settings, "seed_admin_password", PASSWORD)
    monkeypatch.setattr(settings, "seed_admin_email", "first@test.local")
    bootstrap(db)
    monkeypatch.setattr(settings, "seed_admin_email", "second@test.local")
    bootstrap(db)
    bootstrap(db)  # and starting again changes nothing
    users = {u.email: u for u in db.scalars(select(User).where(User.email.in_(["first@test.local", "second@test.local"])))}
    assert set(users) == {"first@test.local", "second@test.local"}
    codes = [db.scalar(select(EmployeeProfile.employee_code).where(EmployeeProfile.user_id == u.id)) for u in users.values()]
    assert sorted(codes) == ["ADMIN-001", "ADMIN-002"]

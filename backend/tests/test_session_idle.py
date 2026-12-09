"""Server-side idle timeout: tokens unused for longer than settings.idle_minutes get 401 ``session_idle``; the 8-hour
absolute expiry still applies; users.last_seen_at is written at most once a minute."""
from datetime import datetime, timedelta, timezone

from app.core import clock
from app.core.config import settings
from app.models import User

from .conftest import PASSWORD

T0 = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _login(client, email):
    r = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_idle_token_is_refused_with_session_idle(f, client, monkeypatch):
    monkeypatch.setattr(settings, "idle_minutes", 60)
    f.user("idle@test.local")
    clock.set_now(T0)
    h = _login(client, "idle@test.local")
    r = client.get("/api/auth/me", headers=h)
    assert r.status_code == 200 and r.json()["session"] == {"idle_minutes": 60}
    clock.set_now(T0 + timedelta(minutes=61))
    r = client.get("/api/auth/me", headers=h)
    assert r.status_code == 401 and r.json()["code"] == "session_idle"
    # Signing in again starts a fresh session.
    h2 = _login(client, "idle@test.local")
    assert client.get("/api/auth/me", headers=h2).status_code == 200


def test_activity_keeps_the_session_alive_until_absolute_expiry(f, client, monkeypatch):
    monkeypatch.setattr(settings, "idle_minutes", 60)
    f.user("busy@test.local")
    clock.set_now(T0)
    h = _login(client, "busy@test.local")
    # A request every 50 minutes keeps it alive well past the idle limit ...
    for i in range(1, 9):
        clock.set_now(T0 + timedelta(minutes=50 * i))
        assert client.get("/api/auth/me", headers=h).status_code == 200, i
    # ... but never past the 8-hour absolute expiry.
    clock.set_now(T0 + timedelta(hours=8, minutes=1))
    r = client.get("/api/auth/me", headers=h)
    assert r.status_code == 401 and r.json()["code"] != "session_idle"


def test_last_seen_is_written_at_most_once_a_minute(f, client, db, monkeypatch):
    monkeypatch.setattr(settings, "idle_minutes", 60)
    u = f.user("seen@test.local")
    clock.set_now(T0)
    h = _login(client, "seen@test.local")
    client.get("/api/auth/me", headers=h)
    db.expire_all()
    first = clock.aware(db.get(User, u.id).last_seen_at)
    assert first == T0
    clock.set_now(T0 + timedelta(seconds=30))
    client.get("/api/auth/me", headers=h)
    db.expire_all()
    assert clock.aware(db.get(User, u.id).last_seen_at) == T0  # throttled
    clock.set_now(T0 + timedelta(seconds=90))
    client.get("/api/auth/me", headers=h)
    db.expire_all()
    assert clock.aware(db.get(User, u.id).last_seen_at) == T0 + timedelta(seconds=90)


def test_idle_check_can_be_disabled(f, client, monkeypatch):
    monkeypatch.setattr(settings, "idle_minutes", 0)
    f.user("off@test.local")
    clock.set_now(T0)
    h = _login(client, "off@test.local")
    client.get("/api/auth/me", headers=h)
    clock.set_now(T0 + timedelta(hours=5))
    assert client.get("/api/auth/me", headers=h).status_code == 200


def test_login_response_unchanged(f, client):
    f.user("plain@test.local")
    body = client.post("/api/auth/login", json={"email": "plain@test.local", "password": PASSWORD}).json()
    assert set(body) == {"access_token", "token_type", "me"} and body["token_type"] == "bearer"
    assert "mfa_required" not in body

"""Auth hardening: shared (multi-process) throttling with IP and account limits (S-004), encryption-key policy and
rotation (S-005), server-side logout (S-006), constant-time sign-in and auth audit rows (S-007), API docs off by
default and the 72-byte password limit (S-013)."""
from types import SimpleNamespace

import bcrypt
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core import crypto, rate_limit
from app.core.config import settings
from app.core.exceptions import AppError
from app.database.base import Base
from app.models import AuditLog, EmailProviderSettings

from .conftest import PASSWORD


def _req(ip: str):
    return SimpleNamespace(client=SimpleNamespace(host=ip))


# ---------------------------------------------------------------- S-006 logout, password change

def test_logout_revokes_the_token(f, client):
    u = f.user("leo@test.local")
    tok = client.post("/api/auth/login", json={"email": "leo@test.local", "password": PASSWORD}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert client.get("/api/auth/me", headers=h).status_code == 200
    assert client.post("/api/auth/logout", headers=h).status_code == 200
    assert client.get("/api/auth/me", headers=h).status_code == 401
    assert client.post("/api/auth/logout", headers=h).status_code == 401
    # Changing the password signs out every other session.
    t1 = client.post("/api/auth/login", json={"email": u.email, "password": PASSWORD}).json()["access_token"]
    t2 = client.post("/api/auth/login", json={"email": u.email, "password": PASSWORD}).json()["access_token"]
    new = client.post("/api/auth/change-password", headers={"Authorization": f"Bearer {t1}"},
                      json={"current_password": PASSWORD, "new_password": "An0therStrongOne"}).json()["access_token"]
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {t2}"}).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {new}"}).status_code == 200


# ---------------------------------------------------------------- S-007 audit + constant time

def test_login_audit_rows_never_store_the_password(f, client, db):
    f.user("aud@test.local")
    client.post("/api/auth/login", json={"email": "aud@test.local", "password": "Wr0ngSecretXYZ"})
    client.post("/api/auth/login", json={"email": "ghost@test.local", "password": "Wr0ngSecretXYZ"})
    tok = client.post("/api/auth/login", json={"email": "aud@test.local", "password": PASSWORD}).json()["access_token"]
    client.post("/api/auth/logout", headers={"Authorization": f"Bearer {tok}"})
    db.expire_all()
    logs = list(db.scalars(select(AuditLog).where(AuditLog.action.like("auth.%")).order_by(AuditLog.id)))
    assert [a.action for a in logs][-4:] == ["auth.login_failed", "auth.login_failed", "auth.login", "auth.logout"]
    failed = [a for a in logs if a.action == "auth.login_failed"]
    assert {a.new_values["reason"] for a in failed} == {"bad_credentials", "unknown_account"}
    assert all("Wr0ngSecretXYZ" not in str(a.new_values) for a in logs)


def test_unknown_email_still_runs_bcrypt(f, client, monkeypatch):
    calls = []
    real = bcrypt.checkpw
    monkeypatch.setattr(bcrypt, "checkpw", lambda p, h: calls.append(1) or real(p, h))
    assert client.post("/api/auth/login", json={"email": "nobody@test.local", "password": "Whatever123X"}).status_code == 401
    assert calls == [1]


# ---------------------------------------------------------------- S-013 password length, docs

def test_password_byte_limit(f, client, db):
    from app.core.security import hash_password, verify_password
    long_pw = "Aa1" + "é" * 35  # 73 bytes in UTF-8, only 38 characters
    r = client.post("/api/auth/register", json={"full_name": "X", "email": "x@test.local", "password": long_pw})
    assert r.status_code in (403, 422)  # self-registration may be off; when on, the length is refused
    from app.core.security import validate_password_strength
    with pytest.raises(Exception) as e:
        validate_password_strength(long_pw)
    assert "72 bytes" in str(e.value.detail)
    with pytest.raises(Exception):
        hash_password(long_pw)
    # Hashes created by older bcrypt versions (which truncated at 72 bytes) keep verifying.
    legacy = bcrypt.hashpw(("Ab1" + "x" * 69).encode(), bcrypt.gensalt()).decode()
    assert verify_password("Ab1" + "x" * 69 + "extra", legacy)


def test_api_docs_disabled_by_default(client, monkeypatch):
    from app import main
    assert client.get("/api/openapi.json").status_code == 404
    assert client.get("/api/docs").status_code == 404
    monkeypatch.setenv("ENABLE_API_DOCS", "true")
    assert main.api_docs_enabled()
    assert TestClient(main.create_app()).get("/api/openapi.json").status_code == 200


# ---------------------------------------------------------------- S-004 shared throttle

def test_ip_spraying_and_account_lockout(f, admin, client, db):
    # Password spraying: many accounts from one IP.
    for i in range(rate_limit.IP_FAIL_LIMIT):
        rate_limit.record_login_failure(db, _req("10.0.0.1"), f"victim{i}@test.local")
    db.commit()
    with pytest.raises(AppError) as e:
        rate_limit.check_auth_rate(_req("10.0.0.1"), "login", "fresh@test.local", db=db)
    assert e.value.status_code == 429 and int(e.value.headers["Retry-After"]) >= 1
    rate_limit.check_auth_rate(_req("10.0.0.2"), "login", "fresh@test.local", db=db)  # other IPs unaffected

    # One account attacked from many IPs is cooled down, then an administrator lifts it.
    f.user("target@test.local")
    for i in range(rate_limit.ACCOUNT_FAIL_LIMIT):
        rate_limit.record_login_failure(db, _req(f"192.168.1.{i}"), "target@test.local")
    db.commit()
    with pytest.raises(AppError):
        rate_limit.check_auth_rate(_req("172.16.0.9"), "login", "TARGET@test.local", db=db)
    r = client.post("/api/auth/login", json={"email": "target@test.local", "password": PASSWORD})
    assert r.status_code == 429 and r.json()["code"] == "rate_limited" and "retry-after" in r.headers
    emp = f.user("emp@test.local")
    f.api("POST", "/auth/lockouts/clear", emp, 403, json={"email": "target@test.local"})
    f.api("POST", "/auth/lockouts/clear", admin, 200, json={"email": "target@test.local"})
    assert client.post("/api/auth/login", json={"email": "target@test.local", "password": PASSWORD}).status_code == 200


def test_throttle_is_shared_between_processes(tmp_path):
    """Two engines on one database file stand in for two API processes."""
    url = f"sqlite:///{tmp_path / 'shared.db'}"
    e1, e2 = create_engine(url), create_engine(url)
    Base.metadata.create_all(e1)
    s1, s2 = sessionmaker(bind=e1)(), sessionmaker(bind=e2)()
    try:
        for i in range(rate_limit.AUTH_LIMIT):
            rate_limit.check_auth_rate(_req("1.1.1.1"), "login", "a@test.local", db=s1 if i % 2 else s2)
        with pytest.raises(AppError):
            rate_limit.check_auth_rate(_req("1.1.1.1"), "login", "a@test.local", db=s1)
        with pytest.raises(AppError):
            rate_limit.check_auth_rate(_req("1.1.1.1"), "login", "a@test.local", db=s2)
    finally:
        s1.close()
        s2.close()
        e1.dispose()
        e2.dispose()


# ---------------------------------------------------------------- S-005 encryption key

def test_fresh_install_without_key_refuses_to_start(db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "encryption_key", "")
    monkeypatch.setattr(settings, "evidence_dir", str(tmp_path / "empty"))
    with pytest.raises(crypto.EncryptionKeyMissing):
        crypto.startup_check(db)
    # Existing encrypted data: keep working with the derived key, warn, and surface it.
    db.add(EmailProviderSettings(host="smtp.test.local", sender_email="no-reply@test.local",
                                  password_encrypted=crypto.encrypt_str("smtp-pass")))
    db.commit()
    crypto.startup_check(db)
    assert crypto.key_status(db)["legacy_derived_key_in_use"] is True
    monkeypatch.setattr(settings, "encryption_key", "not-a-fernet-key")
    with pytest.raises(crypto.EncryptionKeyMissing):
        crypto.startup_check(db)


def test_attention_reports_the_key(f, admin, monkeypatch):
    assert f.api("GET", "/system/attention", admin, 200).json()["encryption"]["explicit_key"] is True


def test_rotate_encryption_key(db, monkeypatch, tmp_path):
    from app.integrations.storage import evidence as storage
    monkeypatch.setattr(settings, "evidence_dir", str(tmp_path / "store"))
    monkeypatch.setattr(settings, "encryption_key", "")  # legacy install: data under the derived key
    key = storage.put("learning/1", b"material bytes")
    db.add(EmailProviderSettings(host="smtp.test.local", sender_email="no-reply@test.local",
                                  password_encrypted=crypto.encrypt_str("smtp-pass")))
    db.commit()
    new_key = Fernet.generate_key().decode()

    dry = crypto.rotate_encryption_key(db, crypto.DERIVED, new_key, dry_run=True)
    assert (dry.db_values, dry.files, dry.failures) == (1, 1, [])
    assert storage.get(key) == b"material bytes"  # nothing changed
    bad = crypto.rotate_encryption_key(db, Fernet.generate_key().decode(), new_key, dry_run=False)
    assert bad.failures and storage.get(key) == b"material bytes"  # wrong old key: untouched

    done = crypto.rotate_encryption_key(db, crypto.DERIVED, new_key, dry_run=False)
    assert done.failures == [] and done.files == 1
    monkeypatch.setattr(settings, "encryption_key", new_key)
    assert storage.get(key) == b"material bytes"
    db.expire_all()
    assert crypto.decrypt_str(db.scalar(select(EmailProviderSettings)).password_encrypted) == "smtp-pass"


def test_sign_in_with_the_employee_code_counts_against_the_same_account(f, client, db):
    from sqlalchemy import select

    from app.models import EmployeeProfile
    u = f.user("code@test.local")
    db.scalar(select(EmployeeProfile).where(EmployeeProfile.user_id == u.id)).employee_code = "TV-7"
    db.commit()

    def attempt(name, password=PASSWORD):
        return client.post("/api/auth/login", json={"email": name, "password": password})
    r = attempt(" tv-7 ")
    assert r.status_code == 200 and r.json()["me"]["user"]["email"] == "code@test.local"
    wrong, unknown = attempt("tv-7", "nope"), attempt("nobody", "nope")
    assert wrong.status_code == unknown.status_code == 401 and wrong.json()["detail"] == unknown.json()["detail"]
    for i in range(rate_limit.ACCOUNT_FAIL_LIMIT):
        rate_limit.record_login_failure(db, _req(f"192.168.9.{i}"), "code@test.local")
    db.commit()
    assert attempt("TV-7").status_code == 429      # the code is no way around the account's cool-down

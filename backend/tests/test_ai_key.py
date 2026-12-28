"""The Gemini key administrators enter and replace themselves."""
import json

import pytest
from sqlalchemy import select

from app.core import crypto
from app.integrations.ai import gemini, provider, saved_key
from app.models import AuditLog, SystemSetting

from .test_gemini_provider import _Resp, calls, keys  # noqa: F401

FIRST, SECOND = "test-first-key-0123456789abcd", "test-second-key-0123456789wxyz"


@pytest.fixture()
def put(f, admin):
    return lambda expect=200, **b: f.api("PUT", "/ai/settings", admin, expect, json=b).json()


def test_a_saved_key_is_used_and_replaced_without_ever_being_shown(f, admin, db, client, keys, calls, put, caplog):  # noqa: F811
    keys()
    assert f.api("GET", "/ai/settings", admin, 200).json()["provider"] is None
    out = put(key=f" {FIRST} ")
    assert out["provider"] == "gemini" and out["saved"] and out["ending"] == "abcd" and out["check"]["ok"]
    gemini.complete("s", "p", max_tokens=5, timeout=5)
    assert calls.sent[-1]["headers"]["x-goog-api-key"] == FIRST
    assert put(key=SECOND, model="gemini-test-pro")["model"] == "gemini-test-pro"
    gemini.complete("s", "p", max_tokens=5, timeout=5)
    assert calls.sent[-1]["headers"]["x-goog-api-key"] == SECOND and calls.sent[-1]["json"]["model"] == "gemini-test-pro"
    db.expire_all()
    stored = json.dumps([s.value for s in db.scalars(select(SystemSetting))])
    trail = json.dumps([[a.old_values, a.new_values] for a in db.scalars(select(AuditLog))], default=str)
    shown = f.api("GET", "/ai/settings", admin, 200).text
    for k in (FIRST, SECOND):
        assert all(k not in where for where in (stored, trail, shown, caplog.text, repr(saved_key.current())))
    assert "key_encrypted" not in shown


def test_it_comes_before_the_servers_own_key_and_removing_it_goes_back(f, admin, db, client, keys, calls, put):  # noqa: F811
    keys(anthropic="a-test", gemini_key="g-test")
    assert provider.active() == "anthropic"
    put(key=FIRST)
    assert provider.active() == "gemini" and gemini.credentials()[0] == FIRST
    out = f.api("DELETE", "/ai/settings", admin, 200).json()
    assert out["saved"] is False and out["server_key"] is True and provider.active() == "anthropic"
    assert gemini.credentials()[0] == "g-test"
    f.api("DELETE", "/ai/settings", admin, 409)


def test_a_refused_key_never_replaces_the_working_one(f, admin, db, client, keys, calls, put):  # noqa: F811
    keys()
    put(key=FIRST)
    calls.reply = _Resp({"error": {"message": "API key not valid"}}, code=400)
    r = put(422, key=SECOND)
    assert "did not accept" in r["detail"] and SECOND not in json.dumps(r)
    assert gemini.credentials()[0] == FIRST
    calls.reply = _Resp({"error": {}}, code=404)
    put(422, key=SECOND, model="no-such-model")
    calls.reply = RuntimeError("no internet")                       # not tried is not refused: saved, and said so
    assert put(key=SECOND)["check"]["ok"] is False
    assert gemini.credentials()[0] == SECOND


def test_only_the_model_can_change_and_nonsense_is_refused(f, admin, db, client, keys, calls, put):  # noqa: F811
    keys()
    put(422, model="gemini-test-pro")                                # no key yet
    put(key=FIRST)
    assert put(model="gemini-test-pro")["ending"] == "abcd" and gemini.credentials() == (FIRST, "gemini-test-pro")
    for bad in ("short", "has a space in the middle of it", "x" * 301):
        r = put(422, key=bad)
        assert bad not in json.dumps(r)
    put(422, key=SECOND, model="Bad Model!")


def test_only_administrators_reach_it(f, admin, db, client):
    emp = f.user("e@test.local")
    for method in ("GET", "PUT", "DELETE"):
        f.api(method, "/ai/settings", emp, 403, **({"json": {"key": FIRST}} if method == "PUT" else {}))
    f.api("POST", "/ai/settings/test", emp, 403)
    f.api("POST", "/ai/settings/test", f.user("m@test.local", roles=("recruiter",)), 403)


def test_it_survives_a_change_of_the_encryption_key(f, admin, db, client, keys, calls, put, monkeypatch, tmp_path):  # noqa: F811
    from cryptography.fernet import Fernet
    monkeypatch.setattr(crypto, "_storage_root", lambda: tmp_path)
    monkeypatch.setattr(crypto.settings, "encryption_key", "")
    keys()
    put(key=FIRST)
    assert crypto.encrypted_data_exists(db)
    new = Fernet.generate_key().decode()
    done = crypto.rotate_encryption_key(db, crypto.DERIVED, new, dry_run=False)
    db.commit()
    assert not done.failures and done.db_values == 1
    db.expire_all()
    value = db.scalar(select(SystemSetting.value).where(SystemSetting.key == saved_key.SETTING))
    assert Fernet(new.encode()).decrypt(value["key_encrypted"].encode()).decode() == FIRST

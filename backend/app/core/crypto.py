"""Encryption at rest (Fernet): SMTP password, the saved AI key, proctoring evidence and learning-material files.

Key policy (S-005):
* ENCRYPTION_KEY must be set explicitly for new installations. `startup_check` refuses to boot a fresh install
  (no encrypted data yet) without it.
* Older installations encrypted data with a key derived from SECRET_KEY. When ENCRYPTION_KEY is empty and such data
  exists, the derived key keeps working, a warning is logged at startup and `GET /system/attention` reports it, until
  an operator runs ``python -m app.cli rotate-encryption-key`` and sets ENCRYPTION_KEY.

Keys are never logged or printed.
"""
import base64
import hashlib
import logging
from dataclasses import dataclass, field
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .config import settings

log = logging.getLogger("itap.crypto")
DERIVED = "derived"  # stand-in for "the key derived from SECRET_KEY" in the rotation command


class EncryptionKeyMissing(RuntimeError):
    pass


def derived_key() -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(settings.secret_key.encode()).digest()).decode()


def using_derived_key() -> bool:
    return not (settings.encryption_key or "").strip()


def fernet_for(key: str) -> Fernet:
    key = derived_key() if key == DERIVED else key
    return Fernet(key.encode() if isinstance(key, str) else key)


def _fernet() -> Fernet:
    return fernet_for(DERIVED if using_derived_key() else settings.encryption_key.strip())


def encrypt_bytes(data: bytes) -> bytes:
    return _fernet().encrypt(data)


def decrypt_bytes(data: bytes) -> bytes:
    return _fernet().decrypt(data)


def encrypt_str(value: str) -> str:
    return encrypt_bytes(value.encode()).decode()


def decrypt_str(value: str) -> str:
    return decrypt_bytes(value.encode()).decode()


# ---------------------------------------------------------------- startup policy

def _storage_root() -> Path:
    return Path(settings.evidence_dir)


def _encrypted_files() -> list[Path]:
    root = _storage_root()
    return [p for p in root.rglob("*.bin") if p.is_file()] if root.exists() else []


def _saved_ai_key(db):
    """The settings row that holds the AI key an administrator saved, if there is one."""
    from ..integrations.ai.saved_key import SETTING
    from ..models import SystemSetting
    from sqlalchemy import select
    return db.scalar(select(SystemSetting).where(SystemSetting.key == SETTING))


def encrypted_data_exists(db) -> bool:
    from ..models import EmailProviderSettings
    from sqlalchemy import select
    if db.scalar(select(EmailProviderSettings.id).where(EmailProviderSettings.password_encrypted.is_not(None)).limit(1)):
        return True
    if _saved_ai_key(db) is not None:
        return True
    root = _storage_root()
    return root.exists() and any(p.is_file() for p in root.rglob("*.bin"))


def key_status(db) -> dict:
    """For /system/attention: whether the deprecated SECRET_KEY-derived key is in use."""
    legacy = using_derived_key()
    return {"explicit_key": not legacy, "legacy_derived_key_in_use": legacy and encrypted_data_exists(db),
            "message": ("ENCRYPTION_KEY is not set: encrypted data still uses the key derived from SECRET_KEY. Run "
                        "`python -m app.cli rotate-encryption-key` and set ENCRYPTION_KEY.") if legacy else None}


def startup_check(db) -> None:
    """Refuse a fresh install without ENCRYPTION_KEY; warn when an existing install still uses the derived key."""
    if not using_derived_key():
        try:
            Fernet(settings.encryption_key.strip().encode())
        except (ValueError, TypeError):
            raise EncryptionKeyMissing("ENCRYPTION_KEY is not a valid Fernet key (32 url-safe base64-encoded bytes). "
                                       "Generate one with: python -c \"from cryptography.fernet import Fernet; "
                                       "print(Fernet.generate_key().decode())\"") from None
        return
    if encrypted_data_exists(db):
        log.warning("ENCRYPTION_KEY is not set; existing encrypted data uses the deprecated key derived from SECRET_KEY. "
                    "Set ENCRYPTION_KEY and run `python -m app.cli rotate-encryption-key --old derived` "
                    "(see .env.example).")
        return
    raise EncryptionKeyMissing("ENCRYPTION_KEY is not set. New installations must set it explicitly; generate one with: "
                               "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\"")


# ---------------------------------------------------------------- key rotation

@dataclass
class RotationReport:
    dry_run: bool
    db_values: int = 0
    files: int = 0
    failures: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"dry_run": self.dry_run, "db_values": self.db_values, "files": self.files, "failures": self.failures}


def rotate_encryption_key(db, old_key: str, new_key: str, dry_run: bool = True) -> RotationReport:
    """Re-encrypt every encrypted value with `new_key`. `old_key` may be DERIVED. Everything is decrypted first; if
    anything fails to decrypt with the old key nothing is changed. Database values change in the caller's session
    and are committed here together with the files (files are written to temporary names and renamed only after the
    database commit succeeds). `dry_run` only verifies."""
    from sqlalchemy import select
    from ..models import EmailProviderSettings
    old, new = fernet_for(old_key), fernet_for(new_key)
    rep = RotationReport(dry_run=dry_run)
    db_plain: list[tuple[object, bytes]] = []
    for s in db.scalars(select(EmailProviderSettings).where(EmailProviderSettings.password_encrypted.is_not(None))):
        try:
            db_plain.append((s, old.decrypt(s.password_encrypted.encode())))
        except InvalidToken:
            rep.failures.append(f"email_provider_settings#{s.id}")
    ai_row, ai_plain = _saved_ai_key(db), None
    if ai_row is not None:
        try:
            ai_plain = old.decrypt(ai_row.value["key_encrypted"].encode())
        except InvalidToken:
            rep.failures.append("system_settings#ai.gemini")
    file_plain: list[tuple[Path, bytes]] = []
    for p in _encrypted_files():
        try:
            file_plain.append((p, old.decrypt(p.read_bytes())))
        except InvalidToken:
            rep.failures.append(str(p.relative_to(_storage_root())))
    rep.db_values, rep.files = len(db_plain) + (ai_plain is not None), len(file_plain)
    if dry_run or rep.failures:
        db.rollback()
        return rep
    tmp: list[tuple[Path, Path]] = []
    try:
        for p, data in file_plain:
            t = p.with_suffix(".bin.rotating")
            t.write_bytes(new.encrypt(data))
            tmp.append((t, p))
        for s, data in db_plain:
            s.password_encrypted = new.encrypt(data).decode()
        if ai_plain is not None:
            ai_row.value = {**ai_row.value, "key_encrypted": new.encrypt(ai_plain).decode()}
        db.commit()
    except Exception:
        db.rollback()
        for t, _ in tmp:
            t.unlink(missing_ok=True)
        raise
    for t, p in tmp:
        t.replace(p)
    return rep

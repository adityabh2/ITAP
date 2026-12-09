"""Private evidence storage: files are Fernet-encrypted on a private volume, never web-served
directly. Reads go through an authorised, audited API endpoint."""
import os
import secrets
from pathlib import Path

from ...core.config import settings
from ...core.crypto import decrypt_bytes, encrypt_bytes

MAX_SNAPSHOT_BYTES = 2 * 1024 * 1024
MAX_CHUNK_BYTES = 20 * 1024 * 1024


def _root() -> Path:
    p = Path(settings.evidence_dir)
    p.mkdir(parents=True, exist_ok=True)
    return p


def put(prefix: str, data: bytes) -> str:
    key = f"{prefix}/{secrets.token_hex(16)}.bin"
    path = _root() / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encrypt_bytes(data))
    return key


def get(key: str) -> bytes:
    path = (_root() / key).resolve()
    if _root().resolve() not in path.parents:
        raise FileNotFoundError(key)
    return decrypt_bytes(path.read_bytes())


def delete(key: str) -> None:
    path = (_root() / key).resolve()
    if _root().resolve() in path.parents and path.exists():
        os.remove(path)

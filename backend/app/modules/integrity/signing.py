"""Short-lived signed evidence links.

Token = base64url(JSON payload) + "." + base64url(HMAC-SHA256(key, payload)), key derived from SECRET_KEY for this
single purpose. Payload: purpose, evidence kind and id, the user it was issued to, expiry (60 s, server clock) and a
random nonce. A link is useless to anyone else: it is bound to the issuing user, who must still be active and still
have the evidence in scope when it is opened.
"""
import base64
import hashlib
import hmac
import json
import secrets
from datetime import timedelta

from ...core import clock
from ...core.config import settings

TTL_SECONDS = 60
PURPOSE = "evidence"


class LinkError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _key() -> bytes:
    return hmac.new(settings.secret_key.encode(), b"itap:evidence-link:v1", hashlib.sha256).digest()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign(kind: str, evidence_id: int, user_id: int, ttl: int = TTL_SECONDS) -> tuple[str, str]:
    exp = clock.now() + timedelta(seconds=ttl)
    payload = {"p": PURPOSE, "k": kind, "i": int(evidence_id), "u": int(user_id), "e": int(exp.timestamp()),
               "n": secrets.token_hex(6)}
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    sig = _b64(hmac.new(_key(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}", exp.isoformat()


def verify(token: str) -> dict:
    """Payload of a valid token. Raises LinkError 403 (malformed / tampered) or 410 (expired)."""
    try:
        body, sig = token.split(".", 1)
        expected = _b64(hmac.new(_key(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(expected, sig):
            raise LinkError(403, "Invalid evidence link")
        payload = json.loads(_unb64(body))
    except LinkError:
        raise
    except Exception:  # noqa: BLE001
        raise LinkError(403, "Invalid evidence link")
    if payload.get("p") != PURPOSE or payload.get("k") not in ("snapshot", "recording"):
        raise LinkError(403, "Invalid evidence link")
    if int(payload.get("e", 0)) <= int(clock.now().timestamp()):
        raise LinkError(410, "This evidence link has expired")
    return payload

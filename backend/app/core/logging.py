"""Logging configuration and the request-context middleware.

Every request gets an id (the caller's ``X-Request-ID`` when it is a sane token, otherwise a new one). It is echoed
in the ``X-Request-ID`` response header, added to every log line written while the request is handled, and
included in 500 responses so a user-visible error can be matched to the server log.
"""
import logging
import re
import time
import uuid
from contextvars import ContextVar

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .exceptions import error_body

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
_VALID_ID = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
access_log = logging.getLogger("itap.request")
error_log = logging.getLogger("itap.errors")

LOG_FORMAT = "%(asctime)s %(levelname)s [%(request_id)s] %(name)s %(message)s"


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id"):
            record.request_id = request_id_var.get()
        return True


def configure_logging(level: int | str = logging.INFO) -> None:
    """Idempotent: one stream handler on the root logger with the request id in every line."""
    root = logging.getLogger()
    if not any(getattr(h, "_itap", False) for h in root.handlers):
        handler = logging.StreamHandler()
        handler._itap = True  # type: ignore[attr-defined]
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        handler.addFilter(RequestIdFilter())
        root.addHandler(handler)
    root.setLevel(level)


def new_request_id(incoming: str | None) -> str:
    if incoming and _VALID_ID.match(incoming):
        return incoming
    return uuid.uuid4().hex


class RequestContextMiddleware:
    """Pure ASGI middleware: request id, access log line, and the last-resort 500 handler."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"x-request-id"), None)
        rid = new_request_id(incoming)
        token = request_id_var.set(rid)
        started = time.perf_counter()
        status = {"code": 500, "sent": False}

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                status["code"], status["sent"] = message["status"], True
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"]
                headers.append((b"x-request-id", rid.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:  # noqa: BLE001 - last resort: log the traceback, answer with a generic 500
            error_log.exception("Unhandled error on %s %s", scope.get("method"), scope.get("path"))
            if not status["sent"]:
                import json
                body = json.dumps(error_body("Internal server error", "internal_error", request_id=rid)).encode()
                await send_with_id({"type": "http.response.start", "status": 500,
                                    "headers": [(b"content-type", b"application/json"),
                                                (b"content-length", str(len(body)).encode())]})
                await send_with_id({"type": "http.response.body", "body": body})
        finally:
            access_log.info("%s %s -> %s (%.0f ms)", scope.get("method"), scope.get("path"), status["code"],
                            (time.perf_counter() - started) * 1000)
            request_id_var.reset(token)

"""One error shape for every failure: ``{"detail": <message or list/object>, "code": "<snake_case_code>"}``.

* HTTPException keeps its ``detail`` exactly as raised (the frontend reads ``detail.message`` /
  ``detail.capacity`` on some 409s); ``code`` comes from the exception (``AppError``) or the status.
* Request validation errors stay 422 with FastAPI's field list in ``detail``; code ``validation_error``.
* Database integrity errors (unique / foreign key violations that slipped past the explicit checks) become
  409 ``conflict``.
* Anything else is a 500 ``internal_error`` with a generic message and the request id; the traceback goes to
  the server log only (see ``core.logging.RequestContextMiddleware``).
"""
import logging
from http import HTTPStatus

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("itap.errors")

STATUS_CODES = {
    400: "bad_request", 401: "not_authenticated", 403: "forbidden", 404: "not_found", 405: "method_not_allowed",
    409: "conflict", 410: "gone", 412: "precondition_failed", 413: "payload_too_large", 422: "validation_error",
    429: "rate_limited", 500: "internal_error", 503: "service_unavailable",
}


class AppError(HTTPException):
    """An HTTPException with an explicit machine-readable code."""

    def __init__(self, status_code: int, detail, code: str | None = None, headers: dict | None = None):
        super().__init__(status_code, detail, headers=headers)
        self.code = code


def code_for(status_code: int) -> str:
    if status_code in STATUS_CODES:
        return STATUS_CODES[status_code]
    try:
        return HTTPStatus(status_code).phrase.lower().replace(" ", "_").replace("-", "_").replace("'", "")
    except ValueError:
        return "error"


def error_body(detail, code: str, **extra) -> dict:
    return {"detail": detail, "code": code, **extra}


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = getattr(exc, "code", None) or code_for(exc.status_code)
    return JSONResponse(jsonable_encoder(error_body(exc.detail, code, **(getattr(exc, "extra", None) or {}))),
                        status_code=exc.status_code,
                        headers=getattr(exc, "headers", None))


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(jsonable_encoder(error_body(exc.errors(), "validation_error")), status_code=422)


async def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    log.warning("Integrity error on %s %s: %s", request.method, request.url.path, str(exc.orig)[:300])
    return JSONResponse(error_body("This change conflicts with existing data", "conflict"), status_code=409)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(IntegrityError, integrity_error_handler)

"""Application factory: middleware, exception handlers, the /api router, /api/health and /api/time.

Run with ``uvicorn app.main:app``.
"""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.responses import RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from .api.router import api_router
from .core import clock
from .core.concurrency import RequestLimitMiddleware
from .core.config import settings
from .core.exceptions import register_exception_handlers
from .core.logging import RequestContextMiddleware, configure_logging
from .database import session as db_session
from .database.connection import MAX_REQUESTS


def api_docs_enabled() -> bool:
    """Interactive docs and the OpenAPI schema are off unless ENABLE_API_DOCS=true (S-013)."""
    # Either source turns them on: the setting (environment or .env, read at startup) or the live environment.
    truthy = ("1", "true", "yes", "on")
    return (str(getattr(settings, "enable_api_docs", "")).strip().lower() in truthy
            or os.environ.get("ENABLE_API_DOCS", "").strip().lower() in truthy)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Refuse to boot a fresh install without ENCRYPTION_KEY; warn when the legacy derived key is still in use.
    from .core.crypto import startup_check
    with db_session.SessionLocal() as db:
        startup_check(db)
    yield
    from .integrations.ai import usage
    with db_session.SessionLocal() as db:
        usage.flush(db)


def create_app() -> FastAPI:
    configure_logging()
    docs = api_docs_enabled()
    app = FastAPI(
        title="TALVO API",
        description="TALVO — Talent Assessment & Development Platform. Prove skills. Hire right. Grow teams.",
        version="1.0.0",
        docs_url="/api/docs" if docs else None,
        openapi_url="/api/openapi.json" if docs else None,
        redoc_url="/api/redoc" if docs else None,
        lifespan=lifespan,
    )
    app.add_middleware(RequestLimitMiddleware, limit=MAX_REQUESTS)  # innermost: waiting shows in the request log
    # The request-id middleware sits inside CORS so error responses get CORS headers too.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    register_exception_handlers(app)
    app.include_router(api_router)

    @app.get("/", include_in_schema=False)
    def root():
        """The API port opened in a browser: send people to the web app (the API lives under /api)."""
        return RedirectResponse(settings.frontend_url)

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return Response(status_code=204)

    @app.get("/api/health")
    def health():
        with db_session.SessionLocal() as db:
            db.execute(text("SELECT 1"))
        return {"status": "ok", "server_time": clock.now().isoformat()}

    @app.get("/api/time")
    def server_time():
        """Clients use this to estimate clock offset; the server stays authoritative."""
        return {"server_now": clock.now().isoformat()}

    return app


app = create_app()

"""The SQLAlchemy engine for the configured DATABASE_URL."""
from sqlalchemy import create_engine

from ..core.config import settings

# Requests handled at once (core.concurrency). The pool holds more connections than that because signing in also
# opens a short second session. 40 stays well under PostgreSQL's usual limit of 100, shared with the worker.
MAX_REQUESTS = 30
POOL_SIZE, POOL_OVERFLOW = 10, 30


def make_engine(url: str):
    kwargs = {"pool_pre_ping": True, "pool_size": POOL_SIZE, "max_overflow": POOL_OVERFLOW}
    if url.startswith("sqlite"):
        kwargs = {"connect_args": {"check_same_thread": False}}
    return create_engine(url, **kwargs)


engine = make_engine(settings.database_url)

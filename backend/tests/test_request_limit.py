"""Many people pressing a button at the same moment must wait their turn, not get errors (T-010)."""
import asyncio

import httpx
import pytest
from fastapi import Depends, FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import QueuePool

from app.core.concurrency import RequestLimitMiddleware
from app.database import connection
from app.main import app as real_app

CONNECTIONS = 4


def burst(tmp_path, limit: int | None) -> list[int]:
    """The status of 120 simultaneous requests to an app that uses the database the way the real one does."""
    eng = create_engine(f"sqlite:///{(tmp_path / 'burst.db').as_posix()}", connect_args={"check_same_thread": False},
                        poolclass=QueuePool, pool_size=CONNECTIONS, max_overflow=0, pool_timeout=1)

    def get_db():
        with Session(eng) as db:
            yield db

    def signed_in(db: Session = Depends(get_db)):
        db.execute(text("SELECT 1"))  # takes the connection, then the thread is given back

    app = FastAPI()
    if limit:
        app.add_middleware(RequestLimitMiddleware, limit=limit)

    @app.get("/x", dependencies=[Depends(signed_in)])
    def x(db: Session = Depends(get_db)):
        return db.scalar(text("SELECT 1"))

    async def run():
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://t", timeout=60) as c:
            return [r.status_code for r in await asyncio.gather(*(c.get("/x") for _ in range(120)))]

    try:
        return asyncio.run(run())
    finally:
        eng.dispose()


def test_without_a_limit_a_burst_runs_out_of_connections(tmp_path):
    """Shows the fault is real, so the next test means something."""
    assert 500 in burst(tmp_path, None)


def test_with_the_limit_everyone_in_a_burst_is_served(tmp_path):
    assert burst(tmp_path, CONNECTIONS) == [200] * 120


def test_a_failed_request_gives_its_place_back():
    async def broken(scope, receive, send):
        raise RuntimeError("no")

    async def run():
        m = RequestLimitMiddleware(broken, limit=1)
        for _ in range(3):
            with pytest.raises(RuntimeError):
                await asyncio.wait_for(m({"type": "http"}, None, None), timeout=2)

    asyncio.run(run())


def test_the_application_admits_fewer_requests_than_it_has_connections():
    limits = [m.kwargs["limit"] for m in real_app.user_middleware if m.cls is RequestLimitMiddleware]
    assert limits == [connection.MAX_REQUESTS]
    eng = connection.make_engine("postgresql+psycopg://u@127.0.0.1:1/x")  # never connects
    assert eng.pool.size() + eng.pool._max_overflow > connection.MAX_REQUESTS

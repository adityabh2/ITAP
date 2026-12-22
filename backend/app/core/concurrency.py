"""Keeps the number of requests being handled at once below the number of database connections.

A request takes a connection while it is authorised and keeps it until the answer is sent, but it gives its thread back
in between. Without a limit, a burst (a whole class pressing Start together) fills every thread with requests that
wait for a connection, while the requests that hold the connections wait for a thread: nothing moves until the pool
times out and people get errors. Requests above the limit wait here instead, holding neither."""
import asyncio

from starlette.types import ASGIApp, Receive, Scope, Send


class RequestLimitMiddleware:
    def __init__(self, app: ASGIApp, limit: int):
        self.app = app
        self.limit = limit
        self._loop: asyncio.AbstractEventLoop | None = None
        self._slots: asyncio.Semaphore | None = None

    def _semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._slots is None or self._loop is not loop:  # a semaphore belongs to one event loop
            self._loop, self._slots = loop, asyncio.Semaphore(self.limit)
        return self._slots

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        async with self._semaphore():
            await self.app(scope, receive, send)

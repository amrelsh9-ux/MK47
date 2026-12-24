"""Minimal async client for the Deriv WebSocket API."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Awaitable, Callable

import websockets

log = logging.getLogger("mk47.deriv")


class DerivError(RuntimeError):
    """Raised when Deriv answers a request with an error payload."""

    def __init__(self, message: str, code: str = "") -> None:
        super().__init__(message)
        self.code = code


class TokenBucket:
    """Keeps us inside Deriv's request-rate budget."""

    def __init__(self, rate_per_second: float) -> None:
        self.rate = max(0.5, rate_per_second)
        self.capacity = max(1.0, self.rate)
        self.tokens = self.capacity
        self.updated = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            while True:
                now = time.monotonic()
                self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
                self.updated = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                await asyncio.sleep((1 - self.tokens) / self.rate)


class DerivClient:
    def __init__(self, url: str, token: str = "", rps: float = 4.0) -> None:
        self.url = url
        self.token = token
        self.bucket = TokenBucket(rps)
        self._ws = None
        self._pending: dict[int, asyncio.Future] = {}
        self._streams: dict[int, Callable[[dict], None]] = {}
        self._handlers: dict[str, list[Callable[[dict], None]]] = {}
        self._next_id = 1
        self._reader: asyncio.Task | None = None
        self.authorized = False
        self.account: dict = {}
        self.connected = False

    # -- lifecycle --------------------------------------------------------
    async def connect(self) -> None:
        self._ws = await websockets.connect(self.url, ping_interval=20, max_size=2 ** 23)
        self.connected = True
        self._reader = asyncio.create_task(self._read_loop())
        if self.token:
            # The public market-data channel does not accept `authorize`;
            # execution goes through the REST purchase endpoint instead, so a
            # rejected authorization must not take the market feed down.
            try:
                response = await self.request({"authorize": self.token})
                self.authorized = True
                self.account = response.get("authorize", {})
            except DerivError as exc:
                self.authorized = False
                log.warning("deriv authorize rejected: %s", exc)

    async def close(self) -> None:
        self.connected = False
        if self._reader:
            self._reader.cancel()
        if self._ws is not None:
            await self._ws.close()

    # -- messaging --------------------------------------------------------
    def on(self, msg_type: str, handler: Callable[[dict], None]) -> None:
        self._handlers.setdefault(msg_type, []).append(handler)

    async def request(self, payload: dict, timeout: float = 25.0,
                      stream_handler: Callable[[dict], None] | None = None) -> dict:
        if self._ws is None:
            raise DerivError("not connected")
        await self.bucket.acquire()
        req_id = self._next_id
        self._next_id += 1
        body = dict(payload, req_id=req_id)
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()
        self._pending[req_id] = future
        if stream_handler is not None:
            self._streams[req_id] = stream_handler
        await self._ws.send(json.dumps(body))
        try:
            response = await asyncio.wait_for(future, timeout)
        finally:
            self._pending.pop(req_id, None)
        if "error" in response:
            error = response["error"]
            raise DerivError(error.get("message", "deriv error"), str(error.get("code", "")))
        return response

    async def _read_loop(self) -> None:
        assert self._ws is not None
        try:
            async for raw in self._ws:
                try:
                    message = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                req_id = message.get("req_id")
                if req_id in self._pending:
                    future = self._pending[req_id]
                    if not future.done():
                        future.set_result(message)
                    continue
                if req_id in self._streams:
                    try:
                        self._streams[req_id](message)
                    except Exception:  # a bad handler must not kill the socket
                        log.exception("stream handler failed")
                    continue
                for handler in self._handlers.get(message.get("msg_type", ""), []):
                    try:
                        handler(message)
                    except Exception:
                        log.exception("handler failed")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("deriv socket closed: %s", exc)
        finally:
            self.connected = False
            for future in list(self._pending.values()):
                if not future.done():
                    future.set_exception(DerivError("connection closed"))

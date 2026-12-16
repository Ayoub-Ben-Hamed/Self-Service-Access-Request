"""ASGI middleware: request context and protective limits.

`RequestContextMiddleware` (outermost)
    Gives every request an id (a safe inbound `X-Request-Id`, else a new one), returns it in
    the `X-Request-Id` response header, logs one access line (method, path, status,
    duration; never bodies, headers or query strings) and turns any unhandled exception
    into the standard error shape with status 500, instead of a plain-text page.

`WriteLimitMiddleware`
    Caps writes (POST, PUT, PATCH, DELETE under /api/) per client in a sliding one-minute
    window, and refuses bodies larger than MAX_BODY_BYTES. In memory and per process: a
    restart resets it and several processes do not share it (D-051). The client key is
    the demo identity header when present, else the client address; with real
    authentication it would be the authenticated subject.
"""

import json
import logging
import math
import re
import time
import uuid
from collections import deque
from collections.abc import Callable
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import error_body
from app.logging_setup import request_id_var

log = logging.getLogger("app.access")

REQUEST_ID_HEADER = "X-Request-Id"
_SAFE_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
MAX_BODY_BYTES = 64 * 1024
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
WINDOW_SECONDS = 60.0
MAX_TRACKED_CLIENTS = 10_000


def _header(scope: Scope, name: str) -> str | None:
    wanted = name.lower().encode()
    for key, value in scope.get("headers", []):
        if key == wanted:
            return value.decode("latin-1")
    return None


async def send_error(
    send: Send,
    status: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> None:
    body = json.dumps(error_body(code, message)).encode()
    raw_headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
        *((k.lower().encode(), v.encode()) for k, v in (headers or {}).items()),
    ]
    await send({"type": "http.response.start", "status": status, "headers": raw_headers})
    await send({"type": "http.response.body", "body": body})


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        inbound = _header(scope, REQUEST_ID_HEADER)
        request_id = (
            inbound if inbound and _SAFE_REQUEST_ID.fullmatch(inbound) else uuid.uuid4().hex
        )
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500
        response_started = False

        async def send_with_id(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status = message["status"]
                response_started = True
                message["headers"] = [
                    *message.get("headers", []),
                    (REQUEST_ID_HEADER.lower().encode(), request_id.encode()),
                ]
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            log.exception("Unhandled error on %s %s", scope["method"], scope["path"])
            if response_started:
                raise
            await send_error(
                send_with_id,
                500,
                "internal_error",
                f"Unexpected server error. Quote request id {request_id} when reporting it.",
            )
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 1)
            log.info(
                "%s %s -> %s (%.1f ms)",
                scope["method"],
                scope["path"],
                status,
                duration_ms,
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status,
                    "duration_ms": duration_ms,
                },
            )
            request_id_var.reset(token)


class SlidingWindowLimiter:
    """At most `limit` hits per key in any `window` seconds. Memory is bounded by pruning
    idle keys and by MAX_TRACKED_CLIENTS."""

    def __init__(
        self,
        limit: int,
        window: float = WINDOW_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limit = limit
        self.window = window
        self.clock = clock
        self._hits: dict[str, deque[float]] = {}

    def hit(self, key: str) -> float | None:
        """Record a hit. Returns None if allowed, else the seconds until the next slot."""
        now = self.clock()
        hits = self._hits.get(key)
        if hits is None:
            if len(self._hits) >= MAX_TRACKED_CLIENTS:
                self._prune(now)
            hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return hits[0] + self.window - now
        hits.append(now)
        return None

    def _prune(self, now: float) -> None:
        for key in [k for k, v in self._hits.items() if not v or v[-1] <= now - self.window]:
            del self._hits[key]
        while len(self._hits) >= MAX_TRACKED_CLIENTS:  # all active: drop the oldest key
            del self._hits[next(iter(self._hits))]


def client_key(scope: Scope) -> str:
    identity = _header(scope, "X-Demo-User-Id")
    if identity and identity.isascii() and identity.isdigit() and len(identity) <= 9:
        return f"user:{identity}"
    client: Any = scope.get("client")
    return f"addr:{client[0]}" if client else "addr:unknown"


class WriteLimitMiddleware:
    def __init__(self, app: ASGIApp, limiter: SlidingWindowLimiter | None) -> None:
        self.app = app
        self.limiter = limiter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] not in WRITE_METHODS
            or not scope["path"].startswith("/api/")
        ):
            await self.app(scope, receive, send)
            return

        length = _header(scope, "content-length")
        if length and (not length.isdigit() or int(length) > MAX_BODY_BYTES):
            await send_error(
                send,
                413,
                "payload_too_large",
                f"Request bodies are limited to {MAX_BODY_BYTES} bytes",
            )
            return

        if self.limiter is not None:
            wait = self.limiter.hit(client_key(scope))
            if wait is not None:
                retry_after = max(1, math.ceil(wait))
                log.warning("Write rate limit reached for %s", client_key(scope))
                await send_error(
                    send,
                    429,
                    "rate_limited",
                    f"Too many changes in a short time. Try again in {retry_after} seconds.",
                    {"Retry-After": str(retry_after)},
                )
                return

        await self.app(scope, receive, send)

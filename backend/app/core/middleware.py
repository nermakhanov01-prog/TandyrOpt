from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque

import structlog
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.core.config import get_settings

logger = structlog.get_logger(__name__)


class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        request.state.request_id = request_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
        )
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """Enforces payload byte limits for both Content-Length and chunked transfer bodies."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        settings = get_settings()
        is_upload = "import" in request.url.path or "upload" in request.url.path
        limit = settings.max_upload_body_bytes if is_upload else settings.max_json_body_bytes

        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > limit:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "code": "PAYLOAD_TOO_LARGE",
                            "status": 413,
                            "detail": f"Request payload exceeds limit of {limit} bytes.",
                        },
                    )
            except ValueError:
                return JSONResponse(
                    status_code=400,
                    content={"code": "INVALID_CONTENT_LENGTH", "status": 400, "detail": "Invalid Content-Length."},
                )
        elif request.method in ("POST", "PUT", "PATCH"):
            # Guard chunked bodies without Content-Length header
            total = 0
            chunks: list[bytes] = []
            async for chunk in request.stream():
                total += len(chunk)
                if total > limit:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "code": "PAYLOAD_TOO_LARGE",
                            "status": 413,
                            "detail": f"Request payload exceeds limit of {limit} bytes.",
                        },
                    )
                chunks.append(chunk)
            body_bytes = b"".join(chunks)
            sent = False

            async def _receive() -> dict:
                nonlocal sent
                if not sent:
                    sent = True
                    return {"type": "http.request", "body": body_bytes, "more_body": False}
                return {"type": "http.request", "body": b"", "more_body": False}

            request._receive = _receive  # type: ignore[attr-defined]

        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/v1/customer") or request.url.path.startswith("/order"):
            response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
            response.headers["Cache-Control"] = "no-store"
        return response


class InMemoryRateLimitMiddleware(BaseHTTPMiddleware):
    """Per-IP sliding-window limiter with bounded memory eviction for sensitive auth endpoints."""

    MAX_BUCKETS = 10_000

    def __init__(self, app) -> None:  # type: ignore[no-untyped-def]
        super().__init__(app)
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def reset(self) -> None:
        self._buckets.clear()

    def _evict_if_needed(self, now: float) -> None:
        if len(self._buckets) < self.MAX_BUCKETS:
            return
        stale_keys = [k for k, dq in self._buckets.items() if not dq or (now - dq[-1]) > 300.0]
        for k in stale_keys:
            del self._buckets[k]

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        settings = get_settings()
        if settings.environment == "test" and request.headers.get("x-test-rate-limit") != "1":
            return await call_next(request)

        path = request.url.path
        limit: int | None = None
        window_seconds: float = 60.0

        if path.startswith("/v1/customer/step-up"):
            limit = settings.rate_limit_step_up_per_5min
            window_seconds = 300.0
        elif path.startswith("/v1/customer/session"):
            limit = settings.rate_limit_customer_token_per_min
            window_seconds = 60.0
        elif path.startswith("/v1/auth/login"):
            limit = settings.rate_limit_auth_login_per_min
            window_seconds = 60.0

        if limit is not None:
            now = time.monotonic()
            self._evict_if_needed(now)
            client_ip = request.client.host if request.client else "unknown"
            bucket_key = f"{client_ip}:{path}"
            window_start = now - window_seconds
            dq = self._buckets[bucket_key]
            while dq and dq[0] < window_start:
                dq.popleft()
            if len(dq) >= limit:
                return JSONResponse(
                    status_code=429,
                    content={
                        "code": "RATE_LIMIT_EXCEEDED",
                        "status": 429,
                        "detail": "Too many requests. Please wait before retrying.",
                    },
                )
            dq.append(now)

        return await call_next(request)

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
                pass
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
    """Per-IP sliding-window limiter for sensitive auth and token exchange endpoints."""

    def __init__(self, app) -> None:  # type: ignore[no-untyped-def]
        super().__init__(app)
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def reset(self) -> None:
        self._buckets.clear()

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        settings = get_settings()
        if settings.environment == "test" and request.headers.get("x-test-rate-limit") != "1":
            return await call_next(request)

        path = request.url.path
        limit: int | None = None
        if path.startswith("/v1/customer/session") or path.startswith("/v1/customer/step-up"):
            limit = settings.rate_limit_customer_token_per_min
        elif path.startswith("/v1/auth/login"):
            limit = settings.rate_limit_auth_login_per_min

        if limit is not None:
            client_ip = request.client.host if request.client else "unknown"
            bucket_key = f"{client_ip}:{path}"
            now = time.monotonic()
            window_start = now - 60.0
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

from __future__ import annotations

import logging
import re
import sys
from typing import Any

import structlog

SENSITIVE_KEYS = {
    "authorization",
    "cookie",
    "set-cookie",
    "password",
    "password_hash",
    "token",
    "access_token",
    "refresh_token",
    "raw_token",
    "token_hash",
    "secret",
    "secret_key",
    "csrf_token",
    "x-csrf-token",
    "phone",
    "whatsapp",
    "step_up_pin",
    "pin",
}

ORDER_TOKEN_PATH_RE = re.compile(r"(/order/)([A-Za-z0-9_\-]{8,})")
BEARER_RE = re.compile(r"(Bearer\s+)([A-Za-z0-9\-_\.]+)", re.IGNORECASE)
PHONE_RE = re.compile(r"(\+?\d[\d\s\-]{7,}\d)")


def mask_sensitive_value(value: Any) -> Any:
    if isinstance(value, str):
        masked = ORDER_TOKEN_PATH_RE.sub(r"\1[REDACTED]", value)
        masked = BEARER_RE.sub(r"\1[REDACTED]", masked)
        return masked
    if isinstance(value, dict):
        return scrub_dict(value)
    if isinstance(value, list):
        return [mask_sensitive_value(item) for item in value]
    return value


def scrub_dict(data: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, value in data.items():
        if key.lower() in SENSITIVE_KEYS:
            cleaned[key] = "[REDACTED]"
        else:
            cleaned[key] = mask_sensitive_value(value)
    return cleaned


def pii_scrubber_processor(
    _logger: Any, _method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    return scrub_dict(event_dict)


def configure_logging(log_level: str = "INFO") -> None:
    level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level, force=True)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            pii_scrubber_processor,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )

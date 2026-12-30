from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    admin_customers,
    admin_debts,
    admin_dispatch,
    admin_finance,
    admin_orders,
    admin_pricing,
    admin_production,
    admin_products,
    admin_reports,
    admin_returns,
    admin_tenant,
    auth,
    customer_orders,
    customer_session,
    health,
)
from app.core.config import get_settings
from app.core.database import close_db
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import (
    InMemoryRateLimitMiddleware,
    RequestIdMiddleware,
    RequestSizeLimitMiddleware,
    SecurityHeadersMiddleware,
)

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info(
        "tandyropt_backend_starting",
        environment=settings.environment,
        auth_mode=settings.auth_mode,
    )
    scheduler = None
    if settings.enable_scheduler and settings.environment != "test":
        from app.core.jobs import scheduler_loop

        scheduler = asyncio.create_task(scheduler_loop())
    yield
    if scheduler is not None:
        scheduler.cancel()
        with suppress(asyncio.CancelledError):
            await scheduler
    await close_db()
    logger.info("tandyropt_backend_stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="TandyrOpt v1.0 API",
        version="1.0.0",
        description="Wholesale Bakery Management System — Modular Monolith API",
        lifespan=lifespan,
        docs_url=None if settings.environment == "production" else "/docs",
        redoc_url=None if settings.environment == "production" else "/redoc",
        openapi_url=None if settings.environment == "production" else "/openapi.json",
    )

    # Middlewares (outermost added last)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-CSRF-Token", "Idempotency-Key", "Accept-Language", "X-Tenant-Slug"],
    )
    app.add_middleware(InMemoryRateLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestSizeLimitMiddleware)
    app.add_middleware(RequestIdMiddleware)

    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(admin_products.router)
    app.include_router(admin_customers.router)
    app.include_router(admin_pricing.router)
    app.include_router(admin_orders.router)
    app.include_router(admin_production.router)
    app.include_router(admin_dispatch.admin_router)
    app.include_router(admin_dispatch.driver_router)
    app.include_router(admin_returns.router)
    app.include_router(admin_finance.router)
    app.include_router(admin_debts.router)
    app.include_router(admin_reports.router)
    app.include_router(admin_tenant.router)
    app.include_router(customer_session.router)
    app.include_router(customer_orders.router)

    return app


app = create_app()

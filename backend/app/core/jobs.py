from __future__ import annotations

import asyncio

import structlog
from sqlalchemy import select, text

from app.core.database import get_session_factory
from app.core.models import BackgroundJob
from app.core.timeutil import tenant_today
from app.domains.finance.ar_service import generate_overdue_reminders
from app.domains.tenants.models import Tenant

logger = structlog.get_logger(__name__)
JOB_TYPE = "daily_reminders"


async def run_daily_reminders_once() -> int:
    """Generate the daily contact queue once per tenant and local day."""
    factory = get_session_factory()
    async with factory() as db:
        tenant_ids = list((await db.execute(select(Tenant.id).where(Tenant.is_active.is_(True)))).scalars())
    done = 0
    for tid in tenant_ids:
        async with factory() as db:
            try:
                day = await tenant_today(db, tid)
                key = f"{JOB_TYPE}:{tid}:{day.isoformat()}"
                await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": key})
                exists = (
                    await db.execute(select(BackgroundJob.id).where(BackgroundJob.idempotency_key == key))
                ).first()
                if exists:
                    await db.rollback()
                    continue
                db.add(BackgroundJob(tenant_id=tid, job_type=JOB_TYPE, payload={"date": day.isoformat()},
                                     status="DONE", attempts=1, idempotency_key=key))
                await generate_overdue_reminders(db, tenant_id=tid, include_all=True)
                done += 1
            except Exception as exc:  # keep other tenants running
                await db.rollback()
                logger.warning("daily_reminders_failed", tenant_id=str(tid), error=str(exc))
    return done


async def scheduler_loop(interval_seconds: int = 900) -> None:
    while True:
        try:
            await run_daily_reminders_once()
        except Exception as exc:
            logger.warning("scheduler_failed", error=str(exc))
        await asyncio.sleep(interval_seconds)

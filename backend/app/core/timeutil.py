from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tenants.models import TenantSettings

DEFAULT_TZ = "Asia/Almaty"


async def tenant_tz(db: AsyncSession, tenant_id: uuid.UUID) -> ZoneInfo:
    tz_name = (
        await db.execute(select(TenantSettings.timezone).where(TenantSettings.tenant_id == tenant_id))
    ).scalar_one_or_none()
    return ZoneInfo(tz_name or DEFAULT_TZ)


async def tenant_today(db: AsyncSession, tenant_id: uuid.UUID) -> date:
    return datetime.now(UTC).astimezone(await tenant_tz(db, tenant_id)).date()


def local_day_start(day: date, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, time.min, tzinfo=tz).astimezone(UTC)

from __future__ import annotations

import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.core.types import reject_nulls
from app.domains.audit.service import record_audit_event
from app.domains.tenants.models import Tenant, TenantSettings
from app.domains.tenants.schemas import TenantSettingsResponse, TenantSettingsUpdate


async def get_tenant_settings(db: AsyncSession, tenant_id: uuid.UUID) -> TenantSettingsResponse:
    stmt = (
        select(Tenant)
        .options(selectinload(Tenant.settings))
        .where(Tenant.id == tenant_id)
    )
    tenant = (await db.execute(stmt)).scalar_one_or_none()
    if tenant is None or tenant.settings is None:
        raise AppError("NOT_FOUND", status_code=404)
    s = tenant.settings
    return TenantSettingsResponse(
        tenant_id=tenant.id,
        tenant_slug=tenant.slug,
        tenant_name=tenant.name,
        default_currency=tenant.default_currency,
        timezone=s.timezone,
        order_cutoff_time=s.order_cutoff_time,
        cutoff_lead_days=s.cutoff_lead_days,
        default_credit_policy=s.default_credit_policy,  # type: ignore[arg-type]
        default_delivery_fee=s.default_delivery_fee,
        free_delivery_threshold=s.free_delivery_threshold,
        allow_operator_post_cutoff_edit=s.allow_operator_post_cutoff_edit,
        auto_confirm_cashier_cash=s.auto_confirm_cashier_cash,
        default_locale=s.default_locale,  # type: ignore[arg-type]
        brand_theme=s.brand_theme,
    )


async def update_tenant_settings(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    payload: TenantSettingsUpdate,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> TenantSettingsResponse:
    stmt = select(TenantSettings).where(TenantSettings.tenant_id == tenant_id)
    settings_row = (await db.execute(stmt)).scalar_one_or_none()
    if settings_row is None:
        raise AppError("NOT_FOUND", status_code=404)

    updates = reject_nulls(TenantSettings, payload.model_dump(exclude_unset=True))
    if "timezone" in updates and updates["timezone"] is not None:
        try:
            ZoneInfo(updates["timezone"])
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise AppError(
                "VALIDATION_ERROR",
                status_code=422,
                detail=f"Invalid IANA timezone: {updates['timezone']}",
            ) from exc

    before_state = {k: str(getattr(settings_row, k)) for k in updates}
    for key, value in updates.items():
        setattr(settings_row, key, value)
    after_state = {k: str(getattr(settings_row, k)) for k in updates}

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="tenant.settings.updated",
        entity_type="tenant_settings",
        entity_id=settings_row.id,
        before_state=before_state,
        after_state=after_state,
        request_id=request_id,
    )
    await db.commit()
    return await get_tenant_settings(db, tenant_id)

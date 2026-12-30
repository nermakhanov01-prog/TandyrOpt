from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.types import reject_nulls
from app.core.security import (
    create_csrf_token,
    create_customer_jwt,
    generate_secure_token,
    hash_access_token,
    hash_password,
    verify_password,
)
from app.domains.audit.service import record_audit_event
from app.domains.customers.models import (
    Customer,
    CustomerAccessToken,
    CustomerCreditSettings,
    CustomerGroup,
    CustomerLocation,
)
from app.domains.customers.schemas import (
    CustomerAccessTokenSummary,
    CustomerCreate,
    CustomerGroupCreate,
    CustomerLocationCreate,
    CustomerLocationResponse,
    CustomerLocationUpdate,
    CustomerResponse,
    CustomerSessionResponse,
    CustomerUpdate,
    IssueAccessLinkResponse,
    normalize_phone,
)
from app.domains.dispatch.models import Route
from app.domains.products.schemas import quantize_money
from app.domains.tenants.models import Tenant, TenantSettings

CREDIT_MANAGER_ROLES = {"OWNER", "ADMIN", "ACCOUNTANT"}


async def _check_routes(db: AsyncSession, tenant_id: uuid.UUID, route_ids) -> None:
    ids = {r for r in route_ids if r is not None}
    if not ids:
        return
    found = set((await db.execute(select(Route.id).where(Route.tenant_id == tenant_id, Route.id.in_(ids)))).scalars())
    if found != ids:
        raise AppError("NOT_FOUND", status_code=404, detail="Route not found")


async def _serialize_customer(db: AsyncSession, customer: Customer) -> CustomerResponse:
    token = (
        await db.execute(
            select(CustomerAccessToken)
            .where(
                CustomerAccessToken.tenant_id == customer.tenant_id,
                CustomerAccessToken.customer_id == customer.id,
                CustomerAccessToken.revoked_at.is_(None),
            )
            .order_by(CustomerAccessToken.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    resp = CustomerResponse.model_validate(customer)
    resp.has_step_up_pin = bool(customer.step_up_pin_hash)
    resp.active_token = CustomerAccessTokenSummary.model_validate(token) if token else None
    return resp


async def list_customer_groups(db: AsyncSession, *, tenant_id: uuid.UUID) -> list[CustomerGroup]:
    stmt = (
        select(CustomerGroup)
        .where(CustomerGroup.tenant_id == tenant_id, CustomerGroup.is_active.is_(True))
        .order_by(CustomerGroup.name_ru.asc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def create_customer_group(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    payload: CustomerGroupCreate,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> CustomerGroup:
    group = CustomerGroup(
        tenant_id=tenant_id,
        code=payload.code.strip().lower(),
        name_ru=payload.name_ru.strip(),
        name_kk=payload.name_kk.strip(),
    )
    db.add(group)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("DUPLICATE_SLUG", status_code=409) from exc

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="customer_group.created",
        entity_type="customer_group",
        entity_id=group.id,
        after_state={"code": group.code, "name_ru": group.name_ru},
        request_id=request_id,
    )
    await db.commit()
    await db.refresh(group)
    return group


async def list_customers(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    search: str | None = None,
    district: str | None = None,
    include_archived: bool = False,
) -> list[CustomerResponse]:
    stmt = (
        select(Customer)
        .options(selectinload(Customer.locations), selectinload(Customer.credit_settings))
        .where(Customer.tenant_id == tenant_id)
    )
    if not include_archived:
        stmt = stmt.where(Customer.archived_at.is_(None), Customer.is_active.is_(True))
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Customer.shop_name.ilike(pattern),
                Customer.contact_person.ilike(pattern),
                Customer.phone.ilike(pattern),
            )
        )
    if district:
        stmt = stmt.join(
            CustomerLocation,
            (CustomerLocation.tenant_id == Customer.tenant_id)
            & (CustomerLocation.customer_id == Customer.id),
        ).where(CustomerLocation.district.ilike(f"%{district.strip()}%"))

    stmt = stmt.order_by(Customer.shop_name.asc()).distinct()
    customers = list((await db.execute(stmt)).scalars().all())
    tokens: dict[uuid.UUID, CustomerAccessToken] = {}
    if customers:
        for t in (
            await db.execute(
                select(CustomerAccessToken)
                .where(
                    CustomerAccessToken.tenant_id == tenant_id,
                    CustomerAccessToken.customer_id.in_([c.id for c in customers]),
                    CustomerAccessToken.revoked_at.is_(None),
                )
                .order_by(CustomerAccessToken.created_at.asc())
            )
        ).scalars():
            tokens[t.customer_id] = t
    out = []
    for c in customers:
        resp = CustomerResponse.model_validate(c)
        resp.has_step_up_pin = bool(c.step_up_pin_hash)
        tok = tokens.get(c.id)
        resp.active_token = CustomerAccessTokenSummary.model_validate(tok) if tok else None
        out.append(resp)
    return out


async def get_customer(
    db: AsyncSession, *, tenant_id: uuid.UUID, customer_id: uuid.UUID
) -> Customer:
    stmt = (
        select(Customer)
        .options(selectinload(Customer.locations), selectinload(Customer.credit_settings))
        .where(Customer.tenant_id == tenant_id, Customer.id == customer_id)
    )
    customer = (await db.execute(stmt)).scalar_one_or_none()
    if customer is None:
        raise AppError("CUSTOMER_NOT_FOUND", status_code=404)
    return customer


async def get_customer_response(
    db: AsyncSession, *, tenant_id: uuid.UUID, customer_id: uuid.UUID
) -> CustomerResponse:
    customer = await get_customer(db, tenant_id=tenant_id, customer_id=customer_id)
    return await _serialize_customer(db, customer)


async def create_customer(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    payload: CustomerCreate,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> CustomerResponse:
    if payload.customer_group_id is not None:
        grp = (
            await db.execute(
                select(CustomerGroup.id).where(
                    CustomerGroup.tenant_id == tenant_id,
                    CustomerGroup.id == payload.customer_group_id,
                )
            )
        ).scalar_one_or_none()
        if grp is None:
            raise AppError("NOT_FOUND", status_code=404, detail="Customer group not found.")

    await _check_routes(db, tenant_id, [payload.default_route_id, *(loc.route_id for loc in payload.locations)])
    cs = payload.credit_settings
    default_policy = (
        await db.execute(select(TenantSettings.default_credit_policy).where(TenantSettings.tenant_id == tenant_id))
    ).scalar_one_or_none() or "WARN_ONLY"
    policy = cs.credit_policy.value if "credit_policy" in cs.model_fields_set else default_policy
    if actor_role not in CREDIT_MANAGER_ROLES and (
        cs.credit_limit > 0
        or policy != default_policy
        or cs.return_credit_policy.value != "APPROVAL_REQUIRED"
    ):
        raise AppError("FORBIDDEN", status_code=403, detail="Only managers can set credit terms")
    effective_term_days = cs.payment_term_days if cs.payment_term_days != 0 else payload.payment_term_days

    customer = Customer(
        tenant_id=tenant_id,
        customer_group_id=payload.customer_group_id,
        shop_name=payload.shop_name.strip(),
        legal_name=payload.legal_name.strip() if payload.legal_name else None,
        contact_person=payload.contact_person.strip(),
        phone=payload.phone.strip(),
        phone_normalized=normalize_phone(payload.phone),
        whatsapp=payload.whatsapp.strip() if payload.whatsapp else payload.phone.strip(),
        payment_type=payload.payment_type.value,
        allowed_payment_methods=payload.allowed_payment_methods,
        payment_term_days=effective_term_days,
        default_route_id=payload.default_route_id,
        preferred_delivery_time=payload.preferred_delivery_time,
        cooperation_start_date=payload.cooperation_start_date,
        comment=payload.comment,
        locale=payload.locale,
        step_up_pin_hash=hash_password(payload.step_up_pin) if payload.step_up_pin else None,
    )
    db.add(customer)
    await db.flush()

    has_primary = any(loc.is_primary for loc in payload.locations)
    for idx, loc in enumerate(payload.locations):
        db.add(
            CustomerLocation(
                tenant_id=tenant_id,
                customer_id=customer.id,
                label=loc.label.strip(),
                address=loc.address.strip(),
                district=loc.district.strip() if loc.district else None,
                latitude=loc.latitude,
                longitude=loc.longitude,
                route_id=loc.route_id or payload.default_route_id,
                preferred_delivery_time=loc.preferred_delivery_time or payload.preferred_delivery_time,
                is_primary=loc.is_primary or (not has_primary and idx == 0),
            )
        )

    db.add(
        CustomerCreditSettings(
            tenant_id=tenant_id,
            customer_id=customer.id,
            credit_limit=quantize_money(cs.credit_limit),
            payment_term_days=effective_term_days,
            credit_policy=policy,
            returns_allowed=cs.returns_allowed,
            return_credit_policy=cs.return_credit_policy.value,
        )
    )

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="customer.created",
        entity_type="customer",
        entity_id=customer.id,
        after_state={"shop_name": customer.shop_name, "locations_count": len(payload.locations)},
        request_id=request_id,
    )
    await db.commit()
    return await get_customer_response(db, tenant_id=tenant_id, customer_id=customer.id)


async def update_customer(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    payload: CustomerUpdate,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> CustomerResponse:
    await db.execute(
        select(Customer.id).where(Customer.tenant_id == tenant_id, Customer.id == customer_id).with_for_update()
    )
    customer = await get_customer(db, tenant_id=tenant_id, customer_id=customer_id)
    updates = payload.model_dump(exclude_unset=True)

    credit_input = updates.pop("credit_settings", None)
    step_up_pin = updates.pop("step_up_pin", None)
    reject_nulls(Customer, updates)
    await _check_routes(db, tenant_id, [updates.get("default_route_id")])
    if actor_role not in CREDIT_MANAGER_ROLES:
        term_changed = "payment_term_days" in updates and updates["payment_term_days"] != customer.payment_term_days
        if credit_input or term_changed:
            raise AppError("FORBIDDEN", status_code=403, detail="Only managers can change credit terms")

    if "customer_group_id" in updates and updates["customer_group_id"] is not None:
        grp = (
            await db.execute(
                select(CustomerGroup.id).where(
                    CustomerGroup.tenant_id == tenant_id,
                    CustomerGroup.id == updates["customer_group_id"],
                )
            )
        ).scalar_one_or_none()
        if grp is None:
            raise AppError("NOT_FOUND", status_code=404, detail="Customer group not found.")

    before = {k: str(getattr(customer, k)) for k in updates if hasattr(customer, k)}
    for key, value in updates.items():
        if key == "phone" and value is not None:
            customer.phone = value.strip()
            customer.phone_normalized = normalize_phone(value)
        elif key == "payment_type" and value is not None:
            customer.payment_type = value.value if hasattr(value, "value") else value
        elif isinstance(value, str):
            setattr(customer, key, value.strip())
        else:
            setattr(customer, key, value)

    if step_up_pin is not None:
        customer.step_up_pin_hash = hash_password(step_up_pin)

    credit_after: dict[str, str] = {}
    if credit_input and customer.credit_settings is not None:
        cs_row = customer.credit_settings
        for key, value in credit_input.items():
            value = value.value if hasattr(value, "value") else value
            if key == "credit_limit":
                value = quantize_money(value)
            before[f"credit.{key}"] = str(getattr(cs_row, key))
            setattr(cs_row, key, value)
            credit_after[f"credit.{key}"] = str(value)
        customer.payment_term_days = cs_row.payment_term_days
    elif "payment_term_days" in updates and customer.credit_settings is not None:
        customer.credit_settings.payment_term_days = customer.payment_term_days

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="customer.updated",
        entity_type="customer",
        entity_id=customer.id,
        before_state=before,
        after_state={**{k: str(v) for k, v in updates.items()}, **credit_after},
        request_id=request_id,
    )
    await db.commit()
    return await get_customer_response(db, tenant_id=tenant_id, customer_id=customer.id)


async def add_customer_location(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    payload: CustomerLocationCreate,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> CustomerLocation:
    customer = await get_customer(db, tenant_id=tenant_id, customer_id=customer_id)
    await _check_routes(db, tenant_id, [payload.route_id])
    if payload.is_primary:
        for existing in customer.locations:
            existing.is_primary = False

    loc = CustomerLocation(
        tenant_id=tenant_id,
        customer_id=customer.id,
        label=payload.label.strip(),
        address=payload.address.strip(),
        district=payload.district.strip() if payload.district else None,
        latitude=payload.latitude,
        longitude=payload.longitude,
        route_id=payload.route_id,
        preferred_delivery_time=payload.preferred_delivery_time,
        is_primary=payload.is_primary,
    )
    db.add(loc)
    await db.flush()

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="customer_location.created",
        entity_type="customer_location",
        entity_id=loc.id,
        after_state={"customer_id": str(customer.id), "label": loc.label},
        request_id=request_id,
    )
    await db.commit()
    await db.refresh(loc)
    return loc


async def update_customer_location(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    location_id: uuid.UUID,
    payload: CustomerLocationUpdate,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> CustomerLocation:
    loc = (
        await db.execute(
            select(CustomerLocation).where(
                CustomerLocation.tenant_id == tenant_id,
                CustomerLocation.customer_id == customer_id,
                CustomerLocation.id == location_id,
            )
        )
    ).scalar_one_or_none()
    if loc is None:
        raise AppError("NOT_FOUND", status_code=404)

    updates = reject_nulls(CustomerLocation, payload.model_dump(exclude_unset=True))
    await _check_routes(db, tenant_id, [updates.get("route_id")])
    if updates.get("is_primary") is True:
        siblings = (
            await db.execute(
                select(CustomerLocation).where(
                    CustomerLocation.tenant_id == tenant_id,
                    CustomerLocation.customer_id == customer_id,
                    CustomerLocation.id != location_id,
                )
            )
        ).scalars().all()
        for sibling in siblings:
            sibling.is_primary = False
    for key, value in updates.items():
        setattr(loc, key, value.strip() if isinstance(value, str) else value)

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="customer_location.updated",
        entity_type="customer_location",
        entity_id=loc.id,
        after_state={k: str(v) for k, v in updates.items()},
        request_id=request_id,
    )
    await db.commit()
    await db.refresh(loc)
    return loc


async def issue_customer_access_link(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    expires_in_days: int | None,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> IssueAccessLinkResponse:
    customer = await get_customer(db, tenant_id=tenant_id, customer_id=customer_id)
    settings = get_settings()
    now = datetime.now(UTC)

    # Revoke any previously active personal links for this customer (clean reissue)
    existing_tokens = (
        await db.execute(
            select(CustomerAccessToken).where(
                CustomerAccessToken.tenant_id == tenant_id,
                CustomerAccessToken.customer_id == customer.id,
                CustomerAccessToken.revoked_at.is_(None),
            )
        )
    ).scalars().all()
    for tok in existing_tokens:
        tok.revoked_at = now
        tok.revoked_reason = "reissued"

    raw_token = generate_secure_token(32)
    token_hash = hash_access_token(raw_token, settings.token_pepper)
    expires_at = now + timedelta(days=expires_in_days) if expires_in_days else None

    new_token = CustomerAccessToken(
        tenant_id=tenant_id,
        customer_id=customer.id,
        token_hash=token_hash,
        token_prefix=raw_token[:6],
        created_by_user_id=actor_user_id,
        expires_at=expires_at,
    )
    db.add(new_token)
    await db.flush()

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="customer_access_link.issued",
        entity_type="customer_access_token",
        entity_id=new_token.id,
        after_state={
            "customer_id": str(customer.id),
            "token_prefix": new_token.token_prefix,
            "revoked_previous_count": len(existing_tokens),
        },
        request_id=request_id,
    )
    await db.commit()

    base = settings.app_public_url.rstrip("/")
    return IssueAccessLinkResponse(
        token_id=new_token.id,
        token_prefix=new_token.token_prefix,
        personal_url=f"{base}/order/{raw_token}",
        raw_token=raw_token,
        expires_at=expires_at,
    )


async def revoke_customer_access_links(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    reason: str | None,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> int:
    await get_customer(db, tenant_id=tenant_id, customer_id=customer_id)
    now = datetime.now(UTC)
    active_tokens = (
        await db.execute(
            select(CustomerAccessToken).where(
                CustomerAccessToken.tenant_id == tenant_id,
                CustomerAccessToken.customer_id == customer_id,
                CustomerAccessToken.revoked_at.is_(None),
            )
        )
    ).scalars().all()
    for tok in active_tokens:
        tok.revoked_at = now
        tok.revoked_reason = reason or "manual_revoke"

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="customer_access_link.revoked",
        entity_type="customer",
        entity_id=customer_id,
        reason=reason,
        after_state={"revoked_count": len(active_tokens)},
        request_id=request_id,
    )
    await db.commit()
    return len(active_tokens)


async def exchange_personal_link_token(
    db: AsyncSession,
    *,
    raw_token: str,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> tuple[str, str, CustomerSessionResponse]:
    settings = get_settings()
    token_hash = hash_access_token(raw_token.strip(), settings.token_pepper)
    now = datetime.now(UTC)

    stmt = (
        select(CustomerAccessToken, Customer, Tenant)
        .join(
            Customer,
            (Customer.tenant_id == CustomerAccessToken.tenant_id)
            & (Customer.id == CustomerAccessToken.customer_id),
        )
        .join(Tenant, Tenant.id == CustomerAccessToken.tenant_id)
        .options(selectinload(Customer.locations))
        .where(CustomerAccessToken.token_hash == token_hash)
    )
    row = (await db.execute(stmt)).first()
    if row is None:
        raise AppError("INVALID_ACCESS_LINK", status_code=401)

    token_row, customer, tenant = row
    if (
        token_row.revoked_at is not None
        or (token_row.expires_at is not None and token_row.expires_at <= now)
        or not customer.is_active
        or customer.archived_at is not None
        or not tenant.is_active
    ):
        raise AppError("INVALID_ACCESS_LINK", status_code=401)

    token_row.last_used_at = now
    session_jwt = create_customer_jwt(
        customer_id=str(customer.id),
        tenant_id=str(tenant.id),
        token_id=str(token_row.id),
        step_up_until=None,
        settings=settings,
    )
    csrf_token = create_csrf_token(str(customer.id), settings)

    await record_audit_event(
        db,
        tenant_id=tenant.id,
        actor_user_id=None,
        actor_type="CUSTOMER",
        actor_role="CUSTOMER",
        action="customer.session.created",
        entity_type="customer_access_token",
        entity_id=token_row.id,
        ip_address=ip_address,
        request_id=request_id,
    )
    await db.commit()

    active_locations = [
        CustomerLocationResponse.model_validate(loc)
        for loc in customer.locations
        if loc.is_active and loc.archived_at is None
    ]
    return (
        session_jwt,
        csrf_token,
        CustomerSessionResponse(
            customer_id=customer.id,
            tenant_id=tenant.id,
            tenant_name=tenant.name,
            shop_name=customer.shop_name,
            contact_person=customer.contact_person,
            allowed_payment_methods=list(customer.allowed_payment_methods),
            preferred_delivery_time=customer.preferred_delivery_time,
            locations=active_locations,
            step_up_verified=False,
            csrf_token=csrf_token,
        ),
    )


async def verify_customer_step_up_pin(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    token_id: uuid.UUID,
    pin: str,
) -> tuple[str, datetime]:
    customer = await get_customer(db, tenant_id=tenant_id, customer_id=customer_id)
    if not customer.step_up_pin_hash or not verify_password(pin, customer.step_up_pin_hash):
        raise AppError("INVALID_STEP_UP_PIN", status_code=401)

    settings = get_settings()
    step_up_until = datetime.now(UTC) + timedelta(minutes=15)
    upgraded_jwt = create_customer_jwt(
        customer_id=str(customer.id),
        tenant_id=str(tenant_id),
        token_id=str(token_id),
        step_up_until=int(step_up_until.timestamp()),
        settings=settings,
    )
    return upgraded_jwt, step_up_until

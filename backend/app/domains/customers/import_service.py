from __future__ import annotations

import csv
import io
import uuid
import zipfile
from decimal import Decimal, InvalidOperation

import openpyxl
from openpyxl.utils.exceptions import InvalidFileException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.types import MAX_MONEY
from app.domains.audit.service import record_audit_event
from app.domains.customers.models import (
    CreditPolicy,
    Customer,
    CustomerCreditSettings,
    CustomerLocation,
    PaymentType,
    ReturnCreditPolicy,
)
from app.domains.tenants.models import TenantSettings
from app.domains.customers.schemas import (
    ImportCommitRequest,
    ImportCommitResponse,
    ImportPreviewResponse,
    ImportRowPreview,
    normalize_phone,
)
from app.domains.products.schemas import quantize_money

MAX_IMPORT_ROWS = 2000

COLUMN_ALIASES = {
    "shop_name": {"shop_name", "название магазина", "магазин", "shop", "дүкен атауы"},
    "contact_person": {"contact_person", "контактное лицо", "контакт", "байланыс тұлғасы"},
    "phone": {"phone", "телефон", "тел"},
    "whatsapp": {"whatsapp", "ватсап"},
    "address": {"address", "адрес", "адрес доставки", "мекенжай"},
    "district": {"district", "район", "аудан"},
    "payment_type": {"payment_type", "тип оплаты", "төлем түрі"},
    "payment_term_days": {"payment_term_days", "отсрочка", "отсрочка платежа"},
    "credit_limit": {"credit_limit", "кредитный лимит", "лимит"},
}


def _map_headers(raw_headers: list[str]) -> dict[str, int]:
    mapped: dict[str, int] = {}
    for idx, h in enumerate(raw_headers):
        clean = (h or "").strip().lower().lstrip("\ufeff")
        for canonical, aliases in COLUMN_ALIASES.items():
            if clean in aliases and canonical not in mapped:
                mapped[canonical] = idx
    return mapped


def _parse_raw_table(filename: str, content: bytes) -> tuple[list[str], list[list[str]]]:
    lower_name = filename.lower()
    if lower_name.endswith(".xlsx"):
        try:
            wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except (zipfile.BadZipFile, InvalidFileException, KeyError, ValueError) as exc:
            raise AppError(
                "VALIDATION_ERROR",
                status_code=422,
                detail="Corrupt or unreadable .xlsx file.",
            ) from exc
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        try:
            header_row = next(rows_iter)
        except StopIteration:
            return [], []
        headers = [str(c or "").strip() for c in header_row]
        data_rows: list[list[str]] = []
        for idx, r in enumerate(rows_iter):
            if idx >= MAX_IMPORT_ROWS:
                raise AppError(
                    "VALIDATION_ERROR",
                    status_code=422,
                    detail=f"Import exceeds maximum of {MAX_IMPORT_ROWS} rows.",
                )
            data_rows.append([str(c or "").strip() for c in r])
        wb.close()
        return headers, data_rows

    if lower_name.endswith(".csv"):
        text_data = content.decode("utf-8-sig", errors="replace")
        sample = text_data[:2048]
        delimiter = ";" if sample.count(";") > sample.count(",") else ","
        reader = csv.reader(io.StringIO(text_data), delimiter=delimiter)
        all_rows = list(reader)
        if not all_rows:
            return [], []
        if len(all_rows) - 1 > MAX_IMPORT_ROWS:
            raise AppError(
                "VALIDATION_ERROR",
                status_code=422,
                detail=f"Import exceeds maximum of {MAX_IMPORT_ROWS} rows.",
            )
        return all_rows[0], all_rows[1:]

    raise AppError("VALIDATION_ERROR", status_code=422, detail="Only .csv and .xlsx files are supported.")


async def preview_customer_import(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    filename: str,
    content: bytes,
) -> ImportPreviewResponse:
    headers, data_rows = _parse_raw_table(filename, content)
    col_map = _map_headers(headers)

    required_cols = ("shop_name", "contact_person", "phone", "address")
    missing = [c for c in required_cols if c not in col_map]
    if missing:
        raise AppError(
            "VALIDATION_ERROR",
            status_code=422,
            detail=f"Missing required columns: {', '.join(missing)}",
        )

    existing_rows = (
        await db.execute(
            select(Customer.phone_normalized, Customer.shop_name).where(
                Customer.tenant_id == tenant_id
            )
        )
    ).all()
    existing_phones = {r[0] for r in existing_rows}
    existing_shops = {r[1].strip().lower() for r in existing_rows}

    seen_phones: set[str] = set()
    seen_shops: set[str] = set()
    previews: list[ImportRowPreview] = []
    valid_count = 0
    dup_count = 0
    err_count = 0

    def cell(row: list[str], key: str) -> str:
        idx = col_map.get(key)
        if idx is None or idx >= len(row):
            return ""
        return row[idx].strip()

    for idx, row in enumerate(data_rows, start=2):
        if not any(v.strip() for v in row):
            continue

        shop_name = cell(row, "shop_name")
        contact_person = cell(row, "contact_person")
        phone = cell(row, "phone")
        whatsapp = cell(row, "whatsapp") or phone
        address = cell(row, "address")
        district = cell(row, "district") or None
        raw_payment_type = (cell(row, "payment_type") or "CASH").upper()
        raw_term = cell(row, "payment_term_days") or "0"
        raw_limit = cell(row, "credit_limit") or "0"

        norm_phone = normalize_phone(phone)
        norm_shop = shop_name.lower()

        error_reason: str | None = None
        if not shop_name or not contact_person or not address:
            error_reason = "Missing shop_name, contact_person, or address."
        elif len(norm_phone) < 10:
            error_reason = "Invalid phone number (min 10 digits)."
        elif raw_payment_type not in {p.value for p in PaymentType}:
            error_reason = f"Invalid payment_type: {raw_payment_type}"

        try:
            term_days = int(raw_term)
            if term_days < 0 or term_days > 365:
                error_reason = "payment_term_days must be between 0 and 365."
        except ValueError:
            term_days = 0
            error_reason = "payment_term_days must be an integer."

        try:
            limit_val = quantize_money(Decimal(raw_limit.replace(",", ".")))
            if limit_val < 0:
                error_reason = "credit_limit must be >= 0."
        except InvalidOperation:
            limit_val = Decimal("0.00")
            error_reason = "credit_limit must be numeric."

        if error_reason:
            err_count += 1
            status = "ERROR"
            reason = error_reason
        elif norm_phone in existing_phones or norm_shop in existing_shops:
            dup_count += 1
            status = "DUPLICATE_EXISTING"
            reason = "Customer with same phone or shop_name already exists."
        elif norm_phone in seen_phones or norm_shop in seen_shops:
            dup_count += 1
            status = "DUPLICATE_IN_FILE"
            reason = "Duplicate phone or shop_name inside uploaded file."
        else:
            valid_count += 1
            status = "VALID"
            reason = None
            seen_phones.add(norm_phone)
            seen_shops.add(norm_shop)

        previews.append(
            ImportRowPreview(
                row_number=idx,
                status=status,
                reason=reason,
                shop_name=shop_name,
                contact_person=contact_person,
                phone=phone,
                whatsapp=whatsapp,
                address=address,
                district=district,
                payment_type=raw_payment_type if raw_payment_type in {p.value for p in PaymentType} else "CASH",
                payment_term_days=term_days,
                credit_limit=f"{limit_val:.2f}",
            )
        )

    return ImportPreviewResponse(
        total_rows=len(previews),
        valid_rows=valid_count,
        duplicate_rows=dup_count,
        error_rows=err_count,
        rows=previews,
    )


async def commit_customer_import(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    payload: ImportCommitRequest,
    actor_user_id: uuid.UUID,
    actor_role: str,
    request_id: str | None = None,
) -> ImportCommitResponse:
    existing_phones = set(
        (
            await db.execute(
                select(Customer.phone_normalized).where(Customer.tenant_id == tenant_id)
            )
        )
        .scalars()
        .all()
    )

    default_policy = (
        await db.execute(select(TenantSettings.default_credit_policy).where(TenantSettings.tenant_id == tenant_id))
    ).scalar_one_or_none() or CreditPolicy.WARN_ONLY.value
    created_ids: list[uuid.UUID] = []
    skipped = 0

    for row in payload.rows:
        if row.status == "ERROR":
            skipped += 1
            continue
        if payload.skip_duplicates and row.status in ("DUPLICATE_EXISTING", "DUPLICATE_IN_FILE"):
            skipped += 1
            continue
        if not row.shop_name or not row.contact_person or not row.phone or not row.address:
            skipped += 1
            continue
        norm_phone = normalize_phone(row.phone)
        if payload.skip_duplicates and norm_phone in existing_phones:
            skipped += 1
            continue

        try:
            limit = Decimal(row.credit_limit)
        except InvalidOperation as exc:
            raise AppError("VALIDATION_ERROR", status_code=422, detail=f"Row {row.row_number}: bad credit_limit") from exc
        if (
            not limit.is_finite() or limit < 0 or limit > MAX_MONEY
            or not 0 <= row.payment_term_days <= 365
            or row.payment_type not in {t.value for t in PaymentType}
            or not 10 <= len(norm_phone) <= 24
            or len(row.shop_name) > 200 or len(row.contact_person) > 200
            or len(row.phone) > 32 or len(row.whatsapp or "") > 32 or len(row.district or "") > 120
        ):
            raise AppError("VALIDATION_ERROR", status_code=422, detail=f"Row {row.row_number}: invalid values")
        customer = Customer(
            tenant_id=tenant_id,
            shop_name=row.shop_name.strip(),
            contact_person=row.contact_person.strip(),
            phone=row.phone.strip(),
            phone_normalized=norm_phone,
            whatsapp=(row.whatsapp or row.phone).strip(),
            payment_type=row.payment_type,
            allowed_payment_methods=["CASH", "BANK_TRANSFER", "QR"],
            payment_term_days=row.payment_term_days,
        )
        db.add(customer)
        await db.flush()

        db.add(
            CustomerLocation(
                tenant_id=tenant_id,
                customer_id=customer.id,
                label="Основная точка",
                address=row.address.strip(),
                district=row.district,
                is_primary=True,
            )
        )
        db.add(
            CustomerCreditSettings(
                tenant_id=tenant_id,
                customer_id=customer.id,
                credit_limit=quantize_money(Decimal(row.credit_limit)),
                payment_term_days=row.payment_term_days,
                credit_policy=default_policy,
                returns_allowed=True,
                return_credit_policy=ReturnCreditPolicy.APPROVAL_REQUIRED.value,
            )
        )
        existing_phones.add(norm_phone)
        created_ids.append(customer.id)

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_type="STAFF",
        actor_role=actor_role,
        action="customers.imported",
        entity_type="customer",
        after_state={"created_count": len(created_ids), "skipped_count": skipped},
        request_id=request_id,
    )
    await db.commit()
    return ImportCommitResponse(
        created_count=len(created_ids),
        skipped_count=skipped,
        created_customer_ids=created_ids,
    )

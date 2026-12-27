# TandyrOpt v1.0 — Domain Model & Database Schema Specification

## 1. Schema Conventions & Integrity Guarantees

- **Primary Keys:** `UUID` (`gen_random_uuid()` / UUIDv4 or UUIDv7) on every entity — never sequential integer IDs exposed externally.
- **Tenant Isolation:** Every tenant-owned table includes `tenant_id UUID NOT NULL REFERENCES tenants(id)`, `UNIQUE (tenant_id, id)`, and **composite foreign keys** `(tenant_id, fk_id) REFERENCES parent(tenant_id, id)`.
- **Monetary Values:** `NUMERIC(14, 2)` (KZT, 2 decimal places; Python `Decimal`, `ROUND_HALF_UP`).
- **Quantities:** `NUMERIC(12, 3)` (supports `KG` up to gram precision; `CHECK` constraint enforces integer values for `PIECE` and `PACK` units at application & DB level).
- **Timestamps vs Business Dates:** All audit/event timestamps are `TIMESTAMPTZ` (UTC). Business dates (`delivery_date`, `production_date`, `operation_date`, `due_date`) are `DATE` computed in `tenant_settings.timezone`.
- **Soft Archiving:** Reference catalogs (`products`, `product_categories`, `customers`, `customer_locations`, `drivers`, `vehicles`, `routes`) use `is_active BOOLEAN` + `archived_at TIMESTAMPTZ` — never hard-deleted once referenced by historical orders or financial records.

---

## 2. Complete Table Catalog (All 39 Spec Tables + Supporting Operational Tables)

### 2.1 Tenant & Identity

1. **`tenants`**
   - `id UUID PK`, `slug VARCHAR(64) UNIQUE NOT NULL`, `name VARCHAR(200) NOT NULL`, `default_currency CHAR(3) DEFAULT 'KZT'`, `is_active BOOLEAN DEFAULT true`, `created_at TIMESTAMPTZ`, `updated_at TIMESTAMPTZ`.
2. **`tenant_settings`**
   - `id UUID PK`, `tenant_id UUID UNIQUE NOT NULL REFERENCES tenants(id)`, `timezone VARCHAR(64) NOT NULL DEFAULT 'Asia/Almaty'`, `order_cutoff_time TIME NOT NULL DEFAULT '21:00:00'`, `cutoff_lead_days SMALLINT NOT NULL DEFAULT 1`, `default_credit_policy VARCHAR(32) NOT NULL DEFAULT 'WARN_ONLY'` (`WARN_ONLY`, `REQUIRE_MANAGER_APPROVAL`, `BLOCK_ORDER`), `default_delivery_fee NUMERIC(14,2) DEFAULT 0`, `free_delivery_threshold NUMERIC(14,2)`, `allow_operator_post_cutoff_edit BOOLEAN DEFAULT false`, `default_locale VARCHAR(5) DEFAULT 'ru'`, `brand_theme JSONB`, `updated_at TIMESTAMPTZ`.
3. **`users`** *(supports standalone auth and maps `external_subject_id` from existing Auth Service)*
   - `id UUID PK`, `email VARCHAR(255) UNIQUE NOT NULL`, `phone VARCHAR(32)`, `full_name VARCHAR(200) NOT NULL`, `password_hash TEXT` (Argon2id, nullable for external-only users), `external_subject_id VARCHAR(255) UNIQUE`, `is_active BOOLEAN DEFAULT true`, `created_at TIMESTAMPTZ`, `updated_at TIMESTAMPTZ`.
4. **`tenant_memberships`**
   - `id UUID PK`, `tenant_id UUID NOT NULL REFERENCES tenants(id)`, `user_id UUID NOT NULL REFERENCES users(id)`, `role VARCHAR(32) NOT NULL CHECK (role IN ('OWNER','ADMIN','OPERATOR','BAKER','DRIVER','ACCOUNTANT'))`, `is_active BOOLEAN DEFAULT true`, `permissions_override JSONB`, `created_at TIMESTAMPTZ`, `UNIQUE (tenant_id, user_id)`, `UNIQUE (tenant_id, id)`.

### 2.2 Customers & Access Security

5. **`customer_groups`**
   - `id UUID PK`, `tenant_id UUID NOT NULL`, `code VARCHAR(64) NOT NULL`, `name_ru VARCHAR(150) NOT NULL`, `name_kk VARCHAR(150) NOT NULL`, `default_price_list_id UUID`, `is_active BOOLEAN DEFAULT true`, `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, code)`.
6. **`customers`** *(NOTE: **NO** mutable `balance` column! Balance is derived strictly from `financial_ledger`.)*
   - `id UUID PK`, `tenant_id UUID NOT NULL`, `customer_group_id UUID`, `shop_name VARCHAR(200) NOT NULL`, `legal_name VARCHAR(250)`, `contact_person VARCHAR(200) NOT NULL`, `phone VARCHAR(32) NOT NULL`, `whatsapp VARCHAR(32)`, `payment_type VARCHAR(32) NOT NULL CHECK (payment_type IN ('CASH','BANK_TRANSFER','QR','INVOICE','MIXED'))`, `allowed_payment_methods JSONB NOT NULL`, `payment_term_days SMALLINT NOT NULL DEFAULT 0 CHECK (payment_term_days >= 0)`, `price_list_id UUID`, `default_route_id UUID`, `preferred_delivery_time VARCHAR(64)`, `is_active BOOLEAN DEFAULT true`, `archived_at TIMESTAMPTZ`, `cooperation_start_date DATE`, `comment TEXT`, `step_up_pin_hash TEXT`, `created_at TIMESTAMPTZ`, `updated_at TIMESTAMPTZ`.
   - `UNIQUE (tenant_id, id)`, composite FKs to `customer_groups`, `price_lists`, `routes`.
7. **`customer_locations`** *(supports multiple retail outlets per wholesale customer)*
   - `id UUID PK`, `tenant_id UUID NOT NULL`, `customer_id UUID NOT NULL`, `label VARCHAR(150) NOT NULL`, `address TEXT NOT NULL`, `district VARCHAR(120)`, `latitude NUMERIC(9,6)`, `longitude NUMERIC(9,6)`, `route_id UUID`, `preferred_delivery_time VARCHAR(64)`, `is_primary BOOLEAN DEFAULT false`, `is_active BOOLEAN DEFAULT true`, `archived_at TIMESTAMPTZ`, `UNIQUE (tenant_id, id)`.
8. **`customer_credit_settings`**
   - `id UUID PK`, `tenant_id UUID NOT NULL`, `customer_id UUID NOT NULL`, `credit_limit NUMERIC(14,2) NOT NULL DEFAULT 0 CHECK (credit_limit >= 0)`, `payment_term_days SMALLINT NOT NULL DEFAULT 0 CHECK (payment_term_days >= 0)`, `credit_policy VARCHAR(32) NOT NULL DEFAULT 'WARN_ONLY' CHECK (credit_policy IN ('WARN_ONLY','REQUIRE_MANAGER_APPROVAL','BLOCK_ORDER'))`, `returns_allowed BOOLEAN DEFAULT true`, `return_credit_policy VARCHAR(32) DEFAULT 'APPROVAL_REQUIRED'` (`AUTO_ON_DELIVERY`, `APPROVAL_REQUIRED`, `NO_FINANCIAL_RETURN`), `override_until TIMESTAMPTZ`, `override_reason TEXT`, `override_by_user_id UUID`, `updated_at TIMESTAMPTZ`, `UNIQUE (tenant_id, customer_id)`.
9. **`customer_access_tokens`**
   - `id UUID PK`, `tenant_id UUID NOT NULL`, `customer_id UUID NOT NULL`, `token_hash CHAR(64) UNIQUE NOT NULL`, `token_prefix VARCHAR(8) NOT NULL` *(non-sensitive display hint only)*, `created_by_user_id UUID`, `created_at TIMESTAMPTZ NOT NULL`, `expires_at TIMESTAMPTZ`, `last_used_at TIMESTAMPTZ`, `revoked_at TIMESTAMPTZ`, `revoked_reason TEXT`.

### 2.3 Product Catalog & Pricing

10. **`product_categories`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `slug VARCHAR(64) NOT NULL`, `name_ru VARCHAR(150) NOT NULL`, `name_kk VARCHAR(150) NOT NULL`, `sort_order INTEGER NOT NULL DEFAULT 0`, `is_active BOOLEAN DEFAULT true`, `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, slug)`.
11. **`products`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `category_id UUID NOT NULL`, `sku VARCHAR(64) NOT NULL`, `name_ru VARCHAR(200) NOT NULL`, `name_kk VARCHAR(200) NOT NULL`, `description_ru TEXT`, `description_kk TEXT`, `image_url TEXT`, `unit VARCHAR(16) NOT NULL CHECK (unit IN ('PIECE','PACK','KG'))`, `qty_precision SMALLINT NOT NULL DEFAULT 0 CHECK (qty_precision BETWEEN 0 AND 3)`, `base_price NUMERIC(14,2) NOT NULL CHECK (base_price >= 0)`, `cost_price NUMERIC(14,2) CHECK (cost_price IS NULL OR cost_price >= 0)`, `min_order_qty NUMERIC(12,3) NOT NULL DEFAULT 1 CHECK (min_order_qty > 0)`, `qty_step NUMERIC(12,3) NOT NULL DEFAULT 1 CHECK (qty_step > 0)`, `default_reserve_type VARCHAR(16) DEFAULT 'FIXED'` (`FIXED`, `PERCENT`), `default_reserve_value NUMERIC(12,3) DEFAULT 0 CHECK (default_reserve_value >= 0)`, `is_active BOOLEAN DEFAULT true`, `archived_at TIMESTAMPTZ`, `sort_order INTEGER NOT NULL DEFAULT 0`, `created_at TIMESTAMPTZ`, `updated_at TIMESTAMPTZ`.
    - `CHECK ((unit IN ('PIECE','PACK') AND qty_precision = 0 AND min_order_qty = TRUNC(min_order_qty) AND qty_step = TRUNC(qty_step)) OR unit = 'KG')`.
    - `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, sku)`.
12. **`price_lists`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `code VARCHAR(64) NOT NULL`, `name VARCHAR(150) NOT NULL`, `version INTEGER NOT NULL DEFAULT 1`, `valid_from TIMESTAMPTZ`, `valid_to TIMESTAMPTZ`, `volume_discount_tiers JSONB` *(e.g. `[{"min_total": 50000, "percent": "3.00"}]`)*, `fixed_discount_amount NUMERIC(14,2) DEFAULT 0 CHECK (fixed_discount_amount >= 0)`, `discount_priority VARCHAR(32) DEFAULT 'BEST_SINGLE'` (`VOLUME_ONLY`, `FIXED_ONLY`, `BEST_SINGLE`), `delivery_fee NUMERIC(14,2) DEFAULT 0 CHECK (delivery_fee >= 0)`, `free_delivery_threshold NUMERIC(14,2)`, `is_active BOOLEAN DEFAULT true`, `created_at TIMESTAMPTZ`, `updated_at TIMESTAMPTZ`, `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, code)`.
13. **`price_list_items`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `price_list_id UUID NOT NULL`, `product_id UUID NOT NULL`, `unit_price NUMERIC(14,2) NOT NULL CHECK (unit_price >= 0)`, `updated_at TIMESTAMPTZ`, `UNIQUE (tenant_id, price_list_id, product_id)`.
14. **`customer_prices`** *(Priority 1 individual customer price override)*
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `customer_id UUID NOT NULL`, `product_id UUID NOT NULL`, `unit_price NUMERIC(14,2) NOT NULL CHECK (unit_price >= 0)`, `valid_from TIMESTAMPTZ`, `valid_to TIMESTAMPTZ`, `version INTEGER NOT NULL DEFAULT 1`, `updated_by_user_id UUID`, `updated_at TIMESTAMPTZ`, `UNIQUE (tenant_id, customer_id, product_id)`.
15. **`order_quotes`** *(Supporting table for server-calculated quote versioning & expiry)*
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `customer_id UUID NOT NULL`, `pricing_version VARCHAR(64) NOT NULL`, `items_snapshot JSONB NOT NULL`, `subtotal_amount NUMERIC(14,2) NOT NULL`, `discount_amount NUMERIC(14,2) NOT NULL`, `delivery_fee NUMERIC(14,2) NOT NULL`, `total_amount NUMERIC(14,2) NOT NULL`, `currency CHAR(3) NOT NULL DEFAULT 'KZT'`, `expires_at TIMESTAMPTZ NOT NULL`, `consumed_by_order_id UUID`, `created_at TIMESTAMPTZ NOT NULL`.

### 2.4 Orders & Revisions

16. **`orders`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `order_number VARCHAR(32) NOT NULL`, `customer_id UUID NOT NULL`, `customer_location_id UUID NOT NULL`, `route_id UUID`, `status VARCHAR(32) NOT NULL CHECK (status IN ('DRAFT','SUBMITTED','CONFIRMED','IN_PRODUCTION','READY','DISPATCHED','PARTIALLY_DELIVERED','DELIVERED','CANCELLED'))`, `payment_status VARCHAR(32) NOT NULL DEFAULT 'UNPAID' CHECK (payment_status IN ('UNPAID','PARTIALLY_PAID','PAID','OVERPAID'))`, `payment_method VARCHAR(32) NOT NULL`, `order_business_date DATE NOT NULL`, `production_date DATE NOT NULL`, `delivery_date DATE NOT NULL`, `shift_id UUID`, `preferred_delivery_time VARCHAR(64)`, `comment TEXT`, `pricing_version VARCHAR(64) NOT NULL`, `quote_id UUID`, `subtotal_amount NUMERIC(14,2) NOT NULL`, `discount_amount NUMERIC(14,2) NOT NULL DEFAULT 0`, `delivery_fee NUMERIC(14,2) NOT NULL DEFAULT 0`, `total_amount NUMERIC(14,2) NOT NULL`, `currency CHAR(3) NOT NULL DEFAULT 'KZT'`, `revision_number INTEGER NOT NULL DEFAULT 1`, `is_post_cutoff_modified BOOLEAN DEFAULT false`, `requires_credit_approval BOOLEAN DEFAULT false`, `credit_approved_by_user_id UUID`, `cancellation_reason TEXT`, `source VARCHAR(24) NOT NULL CHECK (source IN ('CUSTOMER_LINK','ADMIN_MANUAL','REPEAT_ORDER'))`, `created_by_user_id UUID`, `idempotency_key VARCHAR(128)`, `submitted_at TIMESTAMPTZ`, `confirmed_at TIMESTAMPTZ`, `created_at TIMESTAMPTZ NOT NULL`, `updated_at TIMESTAMPTZ NOT NULL`.
    - `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, order_number)`, `UNIQUE (tenant_id, idempotency_key)` (partial `WHERE idempotency_key IS NOT NULL`).
17. **`order_items`** *(Immutable price & name snapshot at order time)*
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `order_id UUID NOT NULL`, `product_id UUID NOT NULL`, `product_sku_snapshot VARCHAR(64) NOT NULL`, `product_name_ru_snapshot VARCHAR(200) NOT NULL`, `product_name_kk_snapshot VARCHAR(200) NOT NULL`, `unit_snapshot VARCHAR(16) NOT NULL`, `ordered_qty NUMERIC(12,3) NOT NULL CHECK (ordered_qty > 0)`, `allocated_qty NUMERIC(12,3)` *(populated during shortage allocation)*, `unit_price NUMERIC(14,2) NOT NULL CHECK (unit_price >= 0)`, `discount_amount NUMERIC(14,2) NOT NULL DEFAULT 0`, `line_total NUMERIC(14,2) NOT NULL CHECK (line_total >= 0)`, `price_source VARCHAR(32) NOT NULL` (`CUSTOMER_PRICE`, `GROUP_PRICE_LIST`, `BASE_PRICE`), `cost_price_snapshot NUMERIC(14,2)`, `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, order_id, product_id)`.
18. **`order_status_history`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `order_id UUID NOT NULL`, `from_status VARCHAR(32)`, `to_status VARCHAR(32) NOT NULL`, `changed_by_user_id UUID`, `actor_type VARCHAR(16) NOT NULL` (`STAFF`, `CUSTOMER`, `SYSTEM`), `reason TEXT`, `created_at TIMESTAMPTZ NOT NULL`.
19. **`order_revisions`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `order_id UUID NOT NULL`, `revision_number INTEGER NOT NULL`, `is_post_cutoff BOOLEAN NOT NULL DEFAULT false`, `changed_by_user_id UUID`, `reason TEXT`, `diff_payload JSONB NOT NULL`, `snapshot_payload JSONB NOT NULL`, `created_at TIMESTAMPTZ NOT NULL`, `UNIQUE (tenant_id, order_id, revision_number)`.

### 2.5 Production Planning, Batches & Inventory

20. **`production_shifts`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `name VARCHAR(120) NOT NULL`, `production_date DATE NOT NULL`, `delivery_date DATE NOT NULL`, `planned_start_at TIMESTAMPTZ NOT NULL`, `planned_end_at TIMESTAMPTZ NOT NULL`, `actual_start_at TIMESTAMPTZ`, `actual_end_at TIMESTAMPTZ`, `status VARCHAR(24) NOT NULL CHECK (status IN ('SCHEDULED','IN_PROGRESS','COMPLETED','CLOSED'))`, `started_by_user_id UUID`, `completed_by_user_id UUID`, `notes TEXT`, `UNIQUE (tenant_id, id)`.
21. **`production_plans`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `shift_id UUID NOT NULL`, `production_date DATE NOT NULL`, `delivery_date DATE NOT NULL`, `revision_number INTEGER NOT NULL DEFAULT 1`, `status VARCHAR(24) NOT NULL CHECK (status IN ('DRAFT','ACTIVE','IN_PRODUCTION','COMPLETED','ARCHIVED'))`, `included_order_ids JSONB NOT NULL` *(enforces anti-duplication across plans via join/constraint)*, `created_by_user_id UUID`, `created_at TIMESTAMPTZ NOT NULL`, `updated_at TIMESTAMPTZ NOT NULL`, `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, shift_id, revision_number)`.
    - Plus link constraint/index ensuring each `order_id` belongs to at most one active production plan for a delivery date (`production_plan_order_links` with `UNIQUE (tenant_id, order_id)` on active plans).
22. **`production_plan_items`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `plan_id UUID NOT NULL`, `product_id UUID NOT NULL`, `ordered_qty NUMERIC(12,3) NOT NULL CHECK (ordered_qty >= 0)`, `reserve_type VARCHAR(16) NOT NULL`, `reserve_value NUMERIC(12,3) NOT NULL DEFAULT 0`, `reserve_qty NUMERIC(12,3) NOT NULL CHECK (reserve_qty >= 0)`, `manual_adjustment_qty NUMERIC(12,3) NOT NULL DEFAULT 0`, `planned_qty NUMERIC(12,3) NOT NULL CHECK (planned_qty >= 0)`, `previous_revision_planned_qty NUMERIC(12,3)`, `produced_qty NUMERIC(12,3) NOT NULL DEFAULT 0`, `defect_qty NUMERIC(12,3) NOT NULL DEFAULT 0`, `good_qty NUMERIC(12,3) NOT NULL DEFAULT 0`, `shortage_qty NUMERIC(12,3) NOT NULL DEFAULT 0`, `surplus_qty NUMERIC(12,3) NOT NULL DEFAULT 0`, `UNIQUE (tenant_id, plan_id, product_id)`.
23. **`production_batches`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `shift_id UUID NOT NULL`, `plan_id UUID NOT NULL`, `product_id UUID NOT NULL`, `produced_qty NUMERIC(12,3) NOT NULL CHECK (produced_qty >= 0)`, `defect_qty NUMERIC(12,3) NOT NULL DEFAULT 0 CHECK (defect_qty >= 0 AND defect_qty <= produced_qty)`, `good_qty NUMERIC(12,3) GENERATED ALWAYS AS (produced_qty - defect_qty) STORED`, `recorded_by_user_id UUID NOT NULL`, `comment TEXT`, `idempotency_key VARCHAR(128)`, `recorded_at TIMESTAMPTZ NOT NULL`.
24. **`inventory_movements`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `product_id UUID NOT NULL`, `production_date DATE NOT NULL`, `movement_type VARCHAR(32) NOT NULL CHECK (movement_type IN ('PRODUCTION_GOOD','PRODUCTION_DEFECT','DISPATCH_OUT','DISPATCH_RETURN_UNSOLD_DAMAGED','MANUAL_ADJUSTMENT','WRITE_OFF'))`, `qty_delta NUMERIC(12,3) NOT NULL`, `reference_type VARCHAR(32) NOT NULL`, `reference_id UUID NOT NULL`, `reason TEXT`, `created_by_user_id UUID NOT NULL`, `created_at TIMESTAMPTZ NOT NULL`.
    - *Key invariant:* Prior-delivery customer returns do **NOT** create positive `PRODUCTION_GOOD` stock movements.

### 2.6 Dispatch, Routes & Delivery

25. **`drivers`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `user_id UUID NOT NULL`, `full_name VARCHAR(200) NOT NULL`, `phone VARCHAR(32) NOT NULL`, `license_number VARCHAR(64)`, `default_vehicle_id UUID`, `is_active BOOLEAN DEFAULT true`, `archived_at TIMESTAMPTZ`, `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, user_id)`.
26. **`vehicles`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `plate_number VARCHAR(32) NOT NULL`, `model VARCHAR(120)`, `capacity_units INTEGER`, `is_active BOOLEAN DEFAULT true`, `archived_at TIMESTAMPTZ`, `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, plate_number)`.
27. **`routes`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `code VARCHAR(32) NOT NULL`, `name_ru VARCHAR(150) NOT NULL`, `name_kk VARCHAR(150) NOT NULL`, `default_driver_id UUID`, `default_vehicle_id UUID`, `is_active BOOLEAN DEFAULT true`, `archived_at TIMESTAMPTZ`, `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, code)`.
28. **`route_stops`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `route_id UUID NOT NULL`, `customer_location_id UUID NOT NULL`, `stop_order INTEGER NOT NULL CHECK (stop_order > 0)`, `UNIQUE (tenant_id, route_id, customer_location_id)`, `UNIQUE (tenant_id, route_id, stop_order)`.
29. **`dispatches`** *(Daily route assignment & load sheet)*
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `dispatch_number VARCHAR(32) NOT NULL`, `delivery_date DATE NOT NULL`, `route_id UUID NOT NULL`, `driver_id UUID NOT NULL`, `vehicle_id UUID`, `status VARCHAR(24) NOT NULL CHECK (status IN ('PLANNED','LOADING','DISPATCHED','IN_PROGRESS','COMPLETED','CANCELLED'))`, `dispatched_at TIMESTAMPTZ`, `completed_at TIMESTAMPTZ`, `created_by_user_id UUID NOT NULL`, `created_at TIMESTAMPTZ NOT NULL`, `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, dispatch_number)`.
30. **`dispatch_items`** *(Links order items to exactly one active dispatch — prevents double route assignment)*
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `dispatch_id UUID NOT NULL`, `order_id UUID NOT NULL`, `order_item_id UUID NOT NULL`, `product_id UUID NOT NULL`, `planned_load_qty NUMERIC(12,3) NOT NULL CHECK (planned_load_qty > 0)`, `actual_loaded_qty NUMERIC(12,3) NOT NULL CHECK (actual_loaded_qty >= 0)`, `UNIQUE (tenant_id, id)`.
    - Partial unique index on `(tenant_id, order_item_id)` where dispatch is not `CANCELLED` (or sum check across split dispatches `<= allocated_qty`) prevents assigning the same order quantity to two routes.
31. **`deliveries`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `dispatch_id UUID NOT NULL`, `order_id UUID NOT NULL`, `customer_id UUID NOT NULL`, `customer_location_id UUID NOT NULL`, `driver_id UUID NOT NULL`, `delivery_date DATE NOT NULL`, `outcome VARCHAR(32) NOT NULL CHECK (outcome IN ('DELIVERED_FULL','DELIVERED_PARTIAL','SHOP_CLOSED','CUSTOMER_REFUSED'))`, `delivered_amount NUMERIC(14,2) NOT NULL CHECK (delivered_amount >= 0)`, `comment TEXT`, `confirmed_at TIMESTAMPTZ NOT NULL`, `idempotency_key VARCHAR(128) NOT NULL`, `ledger_entry_id UUID`, `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, order_id)` *(prevents duplicate delivery confirmation for the same order)*, `UNIQUE (tenant_id, idempotency_key)`.
32. **`delivery_items`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `delivery_id UUID NOT NULL`, `order_item_id UUID NOT NULL`, `product_id UUID NOT NULL`, `loaded_qty NUMERIC(12,3) NOT NULL`, `delivered_qty NUMERIC(12,3) NOT NULL CHECK (delivered_qty >= 0 AND delivered_qty <= loaded_qty)`, `unit_price_snapshot NUMERIC(14,2) NOT NULL`, `line_amount NUMERIC(14,2) NOT NULL CHECK (line_amount >= 0)`, `UNIQUE (tenant_id, delivery_id, order_item_id)`.

### 2.7 Returns

33. **`returns`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `return_number VARCHAR(32) NOT NULL`, `customer_id UUID NOT NULL`, `delivery_id UUID NOT NULL`, `return_type VARCHAR(32) NOT NULL CHECK (return_type IN ('CURRENT_DELIVERY','PRIOR_DELIVERY'))`, `reason VARCHAR(32) NOT NULL CHECK (reason IN ('REFUSED','DEFECT','EXPIRED','UNSOLD_AGREED','OTHER'))`, `condition VARCHAR(32) NOT NULL CHECK (condition IN ('INTACT','DAMAGED','EXPIRED','SPOILED'))`, `requires_financial_credit BOOLEAN NOT NULL DEFAULT true`, `financial_status VARCHAR(24) NOT NULL CHECK (financial_status IN ('NOT_APPLICABLE','PENDING_APPROVAL','APPROVED','REJECTED','CREDITED'))`, `total_credit_amount NUMERIC(14,2) NOT NULL DEFAULT 0 CHECK (total_credit_amount >= 0)`, `recorded_by_user_id UUID NOT NULL`, `approved_by_user_id UUID`, `ledger_entry_id UUID`, `comment TEXT`, `idempotency_key VARCHAR(128) NOT NULL`, `created_at TIMESTAMPTZ NOT NULL`, `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, return_number)`, `UNIQUE (tenant_id, idempotency_key)`.
34. **`return_items`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `return_id UUID NOT NULL`, `delivery_item_id UUID NOT NULL`, `product_id UUID NOT NULL`, `qty NUMERIC(12,3) NOT NULL CHECK (qty > 0)`, `unit_price_snapshot NUMERIC(14,2) NOT NULL`, `line_credit_amount NUMERIC(14,2) NOT NULL CHECK (line_credit_amount >= 0)`.
    - *Service + Lock Guard:* Under `FOR UPDATE` lock on `delivery_items`, verify `SUM(existing_non_rejected_return_items.qty) + new_qty <= delivery_item.delivered_qty`.

### 2.8 Financial Ledger, Payments & Cash Custody

35. **`financial_ledger`** *(Append-only immutable register — DB trigger blocks `UPDATE` and `DELETE`)*
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `customer_id UUID NOT NULL`, `operation_type VARCHAR(32) NOT NULL CHECK (operation_type IN ('OPENING_BALANCE','DELIVERY_CHARGE','PAYMENT','RETURN_CREDIT','DISCOUNT_CREDIT','REFUND','ADJUSTMENT','REVERSAL'))`, `direction SMALLINT NOT NULL CHECK (direction IN (1, -1))` *(`+1` increases receivable/debt, `-1` decreases receivable/debt)*, `amount NUMERIC(14,2) NOT NULL CHECK (amount > 0)`, `signed_amount NUMERIC(14,2) GENERATED ALWAYS AS (amount * direction) STORED`, `currency CHAR(3) NOT NULL DEFAULT 'KZT'`, `operation_date DATE NOT NULL`, `due_date DATE` *(populated for receivable-increasing charges)*, `registered_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `order_id UUID`, `delivery_id UUID`, `payment_id UUID`, `return_id UUID`, `reversed_entry_id UUID`, `actor_user_id UUID NOT NULL`, `reason TEXT NOT NULL`, `idempotency_key VARCHAR(128) NOT NULL`, `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, idempotency_key)`.
    - Partial unique index `UNIQUE (tenant_id, reversed_entry_id) WHERE reversed_entry_id IS NOT NULL` prevents double reversal.
    - Partial unique index `UNIQUE (tenant_id, delivery_id) WHERE operation_type = 'DELIVERY_CHARGE' AND delivery_id IS NOT NULL` prevents double delivery billing.
    - Partial unique index `UNIQUE (tenant_id, return_id) WHERE operation_type = 'RETURN_CREDIT' AND return_id IS NOT NULL` prevents double return credit.
    - Partial unique index `UNIQUE (tenant_id, payment_id) WHERE operation_type = 'PAYMENT' AND payment_id IS NOT NULL` prevents double payment posting.
36. **`payments`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `payment_number VARCHAR(32) NOT NULL`, `customer_id UUID NOT NULL`, `delivery_id UUID`, `order_id UUID`, `method VARCHAR(32) NOT NULL CHECK (method IN ('CASH','BANK_TRANSFER','QR','BANK_ACCOUNT','OTHER'))`, `amount NUMERIC(14,2) NOT NULL CHECK (amount > 0)`, `currency CHAR(3) NOT NULL DEFAULT 'KZT'`, `status VARCHAR(24) NOT NULL CHECK (status IN ('PENDING','CONFIRMED','REJECTED','REVERSED'))`, `payment_date DATE NOT NULL`, `document_number VARCHAR(120)`, `comment TEXT`, `received_by_user_id UUID NOT NULL`, `driver_id UUID`, `confirmed_by_user_id UUID`, `confirmed_at TIMESTAMPTZ`, `rejected_reason TEXT`, `ledger_entry_id UUID`, `idempotency_key VARCHAR(128) NOT NULL`, `created_at TIMESTAMPTZ NOT NULL`, `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, payment_number)`, `UNIQUE (tenant_id, idempotency_key)`.
37. **`payment_allocations`** *(FIFO or explicit allocation of credits against specific receivable charges)*
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `customer_id UUID NOT NULL`, `credit_ledger_entry_id UUID NOT NULL` (`PAYMENT` or `RETURN_CREDIT` or `DISCOUNT_CREDIT`), `charge_ledger_entry_id UUID NOT NULL` (`DELIVERY_CHARGE` or positive `OPENING_BALANCE`), `allocated_amount NUMERIC(14,2) NOT NULL CHECK (allocated_amount > 0)`, `allocation_mode VARCHAR(16) NOT NULL CHECK (allocation_mode IN ('FIFO','EXPLICIT'))`, `is_active BOOLEAN NOT NULL DEFAULT true`, `created_by_user_id UUID NOT NULL`, `created_at TIMESTAMPTZ NOT NULL`.
38. **`cash_collections`** *(Stage 2 of cash flow: cash physically held by driver)*
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `payment_id UUID NOT NULL`, `driver_id UUID NOT NULL`, `dispatch_id UUID`, `amount NUMERIC(14,2) NOT NULL CHECK (amount > 0)`, `status VARCHAR(24) NOT NULL CHECK (status IN ('HELD_BY_DRIVER','HANDOVER_PENDING','HANDED_OVER','DISCREPANCY'))`, `handover_id UUID`, `collected_at TIMESTAMPTZ NOT NULL`, `UNIQUE (tenant_id, payment_id)`.
39. **`cash_handovers`** *(Stage 3 of cash flow: driver surrendering cash to cashier — **NEVER touches customer debt**)*
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `handover_number VARCHAR(32) NOT NULL`, `driver_id UUID NOT NULL`, `expected_amount NUMERIC(14,2) NOT NULL`, `handed_amount NUMERIC(14,2) NOT NULL CHECK (handed_amount >= 0)`, `discrepancy_amount NUMERIC(14,2) GENERATED ALWAYS AS (handed_amount - expected_amount) STORED`, `status VARCHAR(24) NOT NULL CHECK (status IN ('SUBMITTED','CONFIRMED','DISPUTED'))`, `confirmed_by_user_id UUID`, `confirmed_at TIMESTAMPTZ`, `comment TEXT`, `idempotency_key VARCHAR(128) NOT NULL`, `created_at TIMESTAMPTZ NOT NULL`, `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, idempotency_key)`.

### 2.9 Operations, Notifications, Jobs & Audit

40. **`notifications`**
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `customer_id UUID`, `category VARCHAR(32) NOT NULL CHECK (category IN ('NO_ORDER','PAYMENT_DUE_SOON','OVERDUE_DEBT','CREDIT_LIMIT_EXCEEDED','SYSTEM'))`, `channel VARCHAR(24) NOT NULL CHECK (channel IN ('WHATSAPP_LINK','IN_APP','EMAIL'))`, `locale VARCHAR(5) NOT NULL DEFAULT 'ru'`, `rendered_message TEXT NOT NULL`, `wa_link TEXT`, `status VARCHAR(24) NOT NULL DEFAULT 'GENERATED'` (`GENERATED`, `LINK_OPENED`, `LOGGED_CONTACTED`, `DISMISSED`), `actor_user_id UUID`, `created_at TIMESTAMPTZ NOT NULL`.
    - *Important:* `LINK_OPENED` explicitly means staff clicked `wa.me`, **NOT** verified delivery of a WhatsApp message.
41. **`background_jobs`**
    - `id UUID PK`, `tenant_id UUID`, `job_type VARCHAR(64) NOT NULL`, `payload JSONB NOT NULL`, `status VARCHAR(24) NOT NULL CHECK (status IN ('PENDING','RUNNING','COMPLETED','FAILED','DEAD_LETTER'))`, `attempts SMALLINT NOT NULL DEFAULT 0`, `max_attempts SMALLINT NOT NULL DEFAULT 5`, `run_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `locked_at TIMESTAMPTZ`, `locked_by VARCHAR(128)`, `last_error TEXT`, `idempotency_key VARCHAR(128)`, `created_at TIMESTAMPTZ NOT NULL`, `updated_at TIMESTAMPTZ NOT NULL`.
42. **`audit_logs`** *(Append-only)*
    - `id UUID PK`, `tenant_id UUID`, `actor_user_id UUID`, `actor_type VARCHAR(16) NOT NULL` (`STAFF`, `CUSTOMER`, `SYSTEM`), `actor_role VARCHAR(32)`, `action VARCHAR(80) NOT NULL`, `entity_type VARCHAR(64) NOT NULL`, `entity_id UUID`, `before_state JSONB`, `after_state JSONB`, `reason TEXT`, `ip_address INET`, `request_id VARCHAR(64)`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
43. **`idempotency_keys`** *(HTTP-level response replay guard)*
    - `id UUID PK`, `tenant_id UUID NOT NULL`, `key VARCHAR(128) NOT NULL`, `endpoint VARCHAR(128) NOT NULL`, `request_hash CHAR(64) NOT NULL`, `response_status SMALLINT`, `response_body JSONB`, `created_at TIMESTAMPTZ NOT NULL`, `expires_at TIMESTAMPTZ NOT NULL`, `UNIQUE (tenant_id, endpoint, key)`.

---

## 3. Explicit Order State Machine

Order fulfillment status is strictly decoupled from `payment_status`.

```text
DRAFT ──► SUBMITTED ──► CONFIRMED ──► IN_PRODUCTION ──► READY ──► DISPATCHED ──┬──► DELIVERED
  │           │             │               │             │           │        └──► PARTIALLY_DELIVERED
  └───────────┴─────────────┴───────────────┴─────────────┴───────────┴──► CANCELLED (with guards & reason)
```

| From | To | Allowed Actors | Guards / Side Effects |
|---|---|---|---|
| `DRAFT` | `SUBMITTED` | `CUSTOMER`, Staff | Valid items, active products, valid quote, pre-cutoff (for customer), credit check |
| `DRAFT` | `CANCELLED` | `CUSTOMER`, Staff | Reason optional |
| `SUBMITTED` | `CONFIRMED` | `OWNER`, `ADMIN`, `OPERATOR` | Credit approval if `requires_credit_approval=true`; auto-confirmed option per tenant setting |
| `SUBMITTED` | `CANCELLED` | `CUSTOMER` (pre-cutoff), Staff | Mandatory reason for staff |
| `CONFIRMED` | `IN_PRODUCTION` | `SYSTEM` (plan lock), `OWNER`, `ADMIN`, `BAKER` | Included in active `production_plan` |
| `CONFIRMED` | `CANCELLED` | `OWNER`, `ADMIN`, `OPERATOR` | Mandatory reason; triggers new production plan revision if already planned |
| `IN_PRODUCTION` | `READY` | `BAKER`, `ADMIN`, `OWNER` | Production shift/batch recorded; shortage allocated if `good_qty < ordered_qty` |
| `READY` | `DISPATCHED` | `OWNER`, `ADMIN`, `OPERATOR` | Assigned to active dispatch with stock check |
| `DISPATCHED` | `DELIVERED` | `DRIVER` (own route), `ADMIN`, `OWNER` | `delivered_qty == loaded_qty` for all items; posts `DELIVERY_CHARGE` to ledger |
| `DISPATCHED` | `PARTIALLY_DELIVERED` | `DRIVER` (own route), `ADMIN`, `OWNER` | `0 < sum(delivered_qty) < sum(loaded_qty)`; posts `DELIVERY_CHARGE` ONLY for `delivered_qty` |
| `DISPATCHED` | `CANCELLED` | `DRIVER` (`CUSTOMER_REFUSED`/`SHOP_CLOSED` finalized by manager), `ADMIN`, `OWNER` | Zero delivered quantity; zero `DELIVERY_CHARGE` |

---

## 4. Key Query Indexes (Tuned for 12-Month Load Profile)

Target load: 100 customers, 50 products, 10 drivers, 10,000 units/day, 365 days (~36,500 orders/year, ~250k order items, ~100k ledger rows):

- `orders (tenant_id, delivery_date, status)` — daily order management & production plan aggregation
- `orders (tenant_id, customer_id, created_at DESC)` — previous order repeat & customer order history
- `financial_ledger (tenant_id, customer_id, operation_date, id)` — customer statement & balance sum
- `financial_ledger (tenant_id, due_date) WHERE direction = 1` — overdue aging scan
- `payment_allocations (tenant_id, charge_ledger_entry_id) WHERE is_active = true` — unpaid charge calculation
- `dispatches (tenant_id, driver_id, delivery_date)` — driver "today's routes" query
- `background_jobs (status, run_at) WHERE status = 'PENDING'` — `SKIP LOCKED` worker poll
- `audit_logs (tenant_id, created_at DESC)` & `(tenant_id, entity_type, entity_id)` — audit trail lookup

---

## 5. Frontend Customer Order State Model (Spec §12)

Component tree:
`OrderContainer` -> `OrderHeader`, `OrderProgress`, `RepeatOrderButton`, `ProductCatalog` (`ProductCard`, `QuantityStepper`), `DeliveryDateSelector`, `PaymentMethodSelector`, `OrderConfirmation`, `OrderSummary`, `OrderNavigation`, `OrderSuccess`.

State contract:
- Single centralized `useReducer` / typed state store matching `OrderState` (`schemaVersion`, `activeStep`, `items`, `deliveryDate`, `deliveryAddressId`, `paymentMethod`, `comment`, `quote`, `status`, `errors`).
- **Derived values are NOT duplicated** (item counts, line summaries come from `items` + server `quote`).
- **Stale quote invalidation:** Any mutation to `items`, `deliveryDate`, or `paymentMethod` immediately clears `quote` and increments a monotonic `quoteRequestSeq`; out-of-order API responses with `seq < currentSeq` are discarded.
- **Draft recovery:** Non-sensitive draft (`schemaVersion`, `activeStep`, `items`, `deliveryDate`, `deliveryAddressId`, `paymentMethod`, `comment`) persists in `sessionStorage` keyed by non-PII opaque customer session ID — **never** storing access tokens, balances, or financial data in `localStorage`.

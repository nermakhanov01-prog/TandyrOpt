# TandyrOpt v1.0 — Financial Rules, Pricing & Ledger Invariants

> **Authority:** This document is the binding financial specification for TandyrOpt v1.0. Any code or test that violates an invariant below is a **critical defect**. Target unit/integration coverage for all rules in this document: **>= 95%** (combined with property/negative/concurrency proofs).

---

## 1. Monetary Arithmetic & Precision Rules

1. **Currency:** Default `KZT` (stored explicitly on orders, quotes, payments, and ledger entries).
2. **Data Types:**
   - Backend Python: `decimal.Decimal` everywhere. **Never** use `float` for prices, quantities, discounts, delivery fees, balances, or aging calculations.
   - PostgreSQL: `NUMERIC(14, 2)` for money, `NUMERIC(12, 3)` for quantities.
   - JSON API Transport: Monetary and quantity amounts are serialized as **decimal strings** (e.g., `"52000.00"`, `"100"`, `"2.500"`) to prevent IEEE-754 precision loss in JavaScript.
3. **Rounding:** `ROUND_HALF_UP` to `0.01` (`Decimal("0.01")`) on every line total, discount, delivery charge, and proportional partial-delivery allocation.
4. **Server-Side Authority:** All prices, discounts, delivery fees, and totals are calculated exclusively on the backend. Frontend displays server quotes and snapshots only.

---

## 2. Pricing Engine Rules

### 2.1 Unit Price Precedence (Strictly Ordered)
For `(tenant_id, customer_id, product_id)` at evaluation timestamp `T`:
1. **Individual Customer Price** (`customer_prices`, active at `T`).
2. **Customer Group / Assigned Price List** (`price_list_items` via `customers.price_list_id` or `customer_groups.default_price_list_id`, active at `T`).
3. **Product Base Wholesale Price** (`products.base_price`).

### 2.2 Discount Precedence & Anti-Stacking Rule
To eliminate accidental double-discounting:
- Each active price list defines `discount_priority`:
  - `VOLUME_ONLY`: apply highest eligible volume tier `%` on `items_subtotal`.
  - `FIXED_ONLY`: apply `fixed_discount_amount` (capped at `items_subtotal`).
  - `BEST_SINGLE` (default): evaluate eligible volume discount and fixed discount independently and apply **only the single larger discount**, never both.
- Total allowed discount can **never** exceed `items_subtotal` (`0 <= discount_amount <= items_subtotal`).

### 2.3 Delivery Fee Rule
- If `free_delivery_threshold IS NOT NULL` and `items_subtotal >= free_delivery_threshold`: `delivery_fee = Decimal("0.00")`.
- Otherwise: `delivery_fee = price_list.delivery_fee` (or `tenant_settings.default_delivery_fee` if no price list override).

### 2.4 Order Total Formula
```text
line_total     = round_half_up(quantity * unit_price, 0.01)
items_subtotal = sum(line_total for all items)
order_total    = items_subtotal + delivery_fee - allowed_discount
```
*(Invariant: `order_total >= 0.00`.)*

### 2.5 Quote Versioning & Historical Price Immutability
- `POST /v1/customer/quotes` generates a `pricing_version` hash (covering active customer prices, group price list version, product base prices, and delivery rules) and an `order_quotes` record expiring in 15 minutes.
- On `POST /v1/customer/orders`, backend verifies the quote is unexpired and `pricing_version` still matches current effective prices. If prices changed between quote and submit, backend rejects with HTTP `409 Conflict` (`STALE_PRICE_QUOTE`) and returns fresh pricing so the buyer never confirms a stale price silently.
- Upon order save, `order_items` persists immutable snapshots (`product_name_ru_snapshot`, `product_name_kk_snapshot`, `unit_price`, `discount_amount`, `line_total`, `pricing_version`). Subsequent price-list edits **never** alter historical orders, deliveries, or returns.

---

## 3. Financial Ledger Invariants (Single Source of Truth)

### 3.1 Core Rule: No Mutable Balance Field
- There is **no** `customers.balance` column.
- Current customer receivable (debt) is always defined as:
```text
current_debt(tenant_id, customer_id) =
    SUM(financial_ledger.signed_amount)
    WHERE tenant_id = :tenant_id AND customer_id = :customer_id
```
Where `signed_amount = amount * direction`:
- `direction = +1` **increases** customer debt (receivable owed to bakery).
- `direction = -1` **decreases** customer debt (credit / payment / return).
- **Positive balance (`> 0`):** Customer owes money to the bakery (Receivable).
- **Zero balance (`= 0`):** Settled.
- **Negative balance (`< 0`):** Customer overpayment / **Advance (Prepayment)** held by the bakery.

### 3.2 Operation Types & Exact Accounting Triggers

| Operation Type | Direction | Trigger Condition | Idempotency Anchor |
|---|:---:|---|---|
| `OPENING_BALANCE` | `+1` or `-1` | Explicit documented onboarding balance entry (`OWNER`/`ACCOUNTANT`) | `(tenant_id, idempotency_key)` |
| `DELIVERY_CHARGE` | `+1` | **ONLY** upon confirmed actual delivery (`DELIVERED_FULL` or `DELIVERED_PARTIAL`). **Orders NEVER post debt.** | Unique `(tenant_id, delivery_id)` |
| `PAYMENT` | `-1` | **ONLY** when `payments.status` transitions to `CONFIRMED`. `PENDING` or `REJECTED` payments post **nothing**. | Unique `(tenant_id, payment_id)` |
| `RETURN_CREDIT` | `-1` | **ONLY** when a return with `requires_financial_credit=true` reaches `APPROVED`/`CREDITED`. | Unique `(tenant_id, return_id)` |
| `DISCOUNT_CREDIT` | `-1` | Post-delivery credit memo approved by `OWNER`/`ACCOUNTANT` | `(tenant_id, idempotency_key)` |
| `REFUND` | `+1` | Returning customer advance money back to customer (`OWNER`/`ACCOUNTANT`) | `(tenant_id, idempotency_key)` |
| `ADJUSTMENT` | `+1` or `-1` | Authorized manual correction with mandatory `reason` + audit log (`OWNER`/`ACCOUNTANT`) | `(tenant_id, idempotency_key)` |
| `REVERSAL` | `-1 * orig.direction` | Cancelling a posted ledger row; references `reversed_entry_id` | Unique `(tenant_id, reversed_entry_id)` |

### 3.3 Immutability & Error Correction
- A PostgreSQL trigger `prevent_financial_ledger_mutation` blocks **all** `UPDATE` and `DELETE` statements on `financial_ledger`.
- Mistakes are corrected exclusively by:
  1. Posting a `REVERSAL` entry (`amount = original.amount`, `direction = -original.direction`, `reversed_entry_id = original.id`), AND
  2. Posting a new correct ledger entry with a fresh `idempotency_key` and mandatory `reason`.

### 3.4 Partial Delivery Billing Rule
When an order of 100 units is partially delivered (e.g., 70 units accepted by the shop):
- `delivered_items_subtotal = SUM(round_half_up(delivered_qty * order_item.unit_price, 0.01))`.
- If the order had a proportional order-level discount: `delivered_discount = round_half_up(order.discount_amount * (delivered_items_subtotal / order.subtotal_amount), 0.01)`.
- `delivery_fee` applies if `delivered_qty > 0` and `delivered_items_subtotal < free_delivery_threshold` (using the order's snapped delivery fee rule; `0.00` if `SHOP_CLOSED` or `CUSTOMER_REFUSED` with `0` delivered).
- `DELIVERY_CHARGE = delivered_items_subtotal + applicable_delivery_fee - delivered_discount`.
- **Result:** The customer is billed **strictly** for actually delivered and accepted goods.

### 3.5 Worked Reference Example (Spec §21)
1. `OPENING_BALANCE`: `+45,000.00 KZT` (`direction = +1`) -> Balance: `45,000.00`
2. `DELIVERY_CHARGE`: `+30,000.00 KZT` (`direction = +1`) -> Balance: `75,000.00`
3. `PAYMENT` (confirmed): `-20,000.00 KZT` (`direction = -1`) -> Balance: `55,000.00`
4. `RETURN_CREDIT` (approved): `-3,000.00 KZT` (`direction = -1`) -> **Final Balance: `52,000.00 KZT`**

*Overpayment example:* If customer then pays `60,000.00 KZT` (confirmed):
- `PAYMENT`: `-60,000.00 KZT` -> Balance: `-8,000.00 KZT` (displayed as **Debt: `0.00 KZT`**, **Advance / Prepayment: `8,000.00 KZT`**).

---

## 4. Returns Financial Rules

1. Every return item must reference a real `delivery_item_id` belonging to the same `(tenant_id, customer_id)`.
2. Cumulative return guard (checked under row lock):
   ```text
   SUM(non_rejected return_items.qty for delivery_item_id) + new_return_qty <= delivery_item.delivered_qty
   ```
   Violations are rejected with HTTP `422 Unprocessable Entity` (`RETURN_QTY_EXCEEDS_DELIVERED`).
3. Return unit price is **locked** to `delivery_item.unit_price_snapshot` (never today's updated price list).
4. Financial credit (`RETURN_CREDIT`) is posted **only** if customer's return policy allows it AND return is approved; unique constraint `(tenant_id, return_id)` guarantees a return can never be credited twice.
5. Returning previously delivered goods (`PRIOR_DELIVERY`) **never** adds positive sellable finished-goods inventory.

---

## 5. Three-Stage Cash Separation Model (Payments & Driver Custody)

Customer settlement and internal driver cash custody are strictly separate domains:

1. **Stage 1 — Customer Payment Registration (`payments`):**
   - Driver or staff registers payment (`PENDING`). Screenshot of bank/QR transfer is informational only — **never** auto-confirms receipt of funds.
   - Authorized role (`OWNER` or `ACCOUNTANT`, or configurable auto-confirm policy if explicitly enabled by owner for cash at cashier desk) transitions payment `PENDING -> CONFIRMED`.
   - Exactly **one** `financial_ledger` row (`PAYMENT`, `direction = -1`) is posted atomically. Customer debt decreases **once**.
2. **Stage 2 — Driver Cash Custody (`cash_collections`):**
   - If `payment.method == 'CASH'` and `driver_id IS NOT NULL`, a `cash_collections` record is created with `status = 'HELD_BY_DRIVER'`.
   - Dashboard metric **"Наличные у водителей" (Cash with Drivers)** = `SUM(cash_collections.amount WHERE status IN ('HELD_BY_DRIVER', 'HANDOVER_PENDING'))`.
3. **Stage 3 — Driver Cash Handover to Cashier (`cash_handovers`):**
   - Driver submits end-of-route cash handover; `ACCOUNTANT`/`OWNER` verifies and confirms actual cash received (recording any shortage/discrepancy against the driver handover, NOT the customer).
   - `cash_collections.status` moves to `HANDED_OVER`.
   - **CRITICAL INVARIANT:** Confirming a `cash_handover` **NEVER** writes to `financial_ledger` and **NEVER** alters customer debt.

---

## 6. FIFO Allocation, Overdue Aging & Credit Control

### 6.1 Receivable Obligations & Due Dates
- Every positive receivable charge (`DELIVERY_CHARGE` and positive `OPENING_BALANCE`) carries:
  - `operation_date = delivery_date` (or opening balance date)
  - `due_date = operation_date + customer_credit_settings.payment_term_days`
- Credits (`PAYMENT`, `RETURN_CREDIT`, `DISCOUNT_CREDIT`, negative `OPENING_BALANCE`) are allocated against open charges with remaining unpaid balance `> 0`:
  - **Default policy (`FIFO`):** Ordered by `(due_date ASC, operation_date ASC, registered_at ASC, id ASC)`.
  - **Explicit allocation (`EXPLICIT`):** Permitted for `OWNER`/`ACCOUNTANT` when customer pays a specific delivery/invoice; any remainder falls back to FIFO or becomes unallocated advance.
- Reversing a payment or charge deactivates affected `payment_allocations` and deterministically recomputes FIFO allocations under the customer lock.

### 6.2 Overdue Calculation & Aging Buckets
Evaluated against `today_local` in `tenant_settings.timezone`:
- For each open charge with `remaining_unpaid > 0`:
  - `days_overdue = (today_local - charge.due_date).days`
  - Bucket assignment:
    - `days_overdue <= 0` -> `NOT_DUE`
    - `1 <= days_overdue <= 7` -> `OVERDUE_1_7`
    - `8 <= days_overdue <= 14` -> `OVERDUE_8_14`
    - `15 <= days_overdue <= 30` -> `OVERDUE_15_30`
    - `days_overdue >= 31` -> `OVERDUE_31_PLUS`
- `overdue_amount` = sum of `remaining_unpaid` across all 4 overdue buckets (`days_overdue >= 1`).
- `available_credit = max(Decimal("0.00"), credit_limit - max(Decimal("0.00"), current_debt))`.

### 6.3 Credit Control Enforcement on New Orders
Let `projected_debt = current_debt + new_order_total`.
- **Rule 1 (Respect Agreed Terms):** Having `current_debt > 0` does **NOT** trigger a block if `projected_debt <= credit_limit` (or `credit_limit == 0` with cash-on-delivery policy) and no overdue block rule is breached.
- **Rule 2 (Limit Exceeded — `credit_limit > 0` and `projected_debt > credit_limit`):**
  - `WARN_ONLY`: Allow order, attach warning flag for staff.
  - `REQUIRE_MANAGER_APPROVAL`: Save order as `SUBMITTED` with `requires_credit_approval = true`; cannot transition to `CONFIRMED` until `OWNER`/`ADMIN`/`ACCOUNTANT` approves (audited).
  - `BLOCK_ORDER`: Reject order creation with HTTP `409 Conflict` (`CREDIT_LIMIT_EXCEEDED`), unless an active audited `override_until > now()` exists on `customer_credit_settings`.

---

## 7. Concurrency, Atomicity & Reporting Integrity

1. **Row-Level Locking:** Every mutation to `financial_ledger`, `payment_allocations`, `payments` confirmation, or `returns` credit acquires `SELECT id FROM customers WHERE tenant_id = :t AND id = :c FOR UPDATE` first. This serializes concurrent financial operations per customer without deadlocks across customers.
2. **Transaction Boundary:** Delivery confirmation + `DELIVERY_CHARGE` ledger post + FIFO credit absorption (if customer has existing advance!) happen in **one** PostgreSQL transaction.
3. **Strict Reporting Separation:**
   - **Ordered Value** = sum of confirmed/submitted `orders.total_amount`.
   - **Delivered Value** = sum of confirmed `deliveries.delivered_amount` (net of approved `RETURN_CREDIT` shown separately).
   - **Collected Payments** = sum of `CONFIRMED` `payments.amount`.
   - These three metrics are **never** merged into a single ambiguous "Revenue" number.
   - **Cost & Margin:** Only displayed when `cost_price_snapshot IS NOT NULL` for items in scope, explicitly labeled **"Расчетная валовая маржа (управленческая)" / "Есептік жалпы маржа"** — never presented as net accounting profit.

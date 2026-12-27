# TandyrOpt v1.0 — Financial Integrity Report

## 1. Ledger Immutability (Database-Enforced)
- **Mechanism:** PostgreSQL trigger `trg_prevent_financial_ledger_mutation` (`BEFORE UPDATE OR DELETE ON financial_ledger`) calls `prevent_financial_ledger_mutation()` raising `financial_ledger is append-only; UPDATE and DELETE are forbidden`.
- **Verified By:**
  - `test_neg_03_direct_sql_ledger_update_and_delete_blocked` — direct SQL `UPDATE` and `DELETE` both raise PostgreSQL `RaiseError` and are rolled back.
  - `make verify-backup-restore` — confirmed trigger survives `pg_dump -Fc` -> `pg_restore` intact.

## 2. Concurrency & Lost-Update Prevention
- **Mechanism:** `_lock_customer_and_get_tail()` acquires a row-level PostgreSQL `SELECT ... FOR UPDATE` lock on `customers.id` before computing `entry_seq = last_seq + 1` and `balance_after = last_balance + amount_signed`.
- **Verified By:**
  - `test_stage8_financial_ledger.py` — 10-way concurrent `asyncio.gather` posting on the same customer produced strictly monotonic `entry_seq` 1..N with exact final balance.
  - `tests/load/run_load_test.py` — 50 concurrent customers verified `ledger_balance_mismatches: 0`.

## 3. Financial Module Test Coverage (Target >= 95%)

| Financial Module | Statements | Missed | Coverage | Status |
|---|---|---|---|---|
| `app/domains/returns/service.py` | 91 | 0 | **100%** | PASS |
| `app/domains/finance/service.py` | 178 | 2 | **99%** | PASS |
| `app/domains/finance/ar_service.py` | 152 | 3 | **98%** | PASS |
| `app/domains/reports/service.py` | 144 | 6 | **96%** | PASS |
| `app/domains/pricing/service.py` | 293 | 15 | **95%** | PASS |
| `app/domains/finance/models.py` | 113 | 0 | **100%** | PASS |
| `app/domains/finance/schemas.py` | 97 | 0 | **100%** | PASS |
| `app/domains/orders/state_machine.py` | 41 | 0 | **100%** | PASS |

## 4. Key Accounting Invariants Verified
1. **Ordered != Delivered != Collected:** Owner dashboard and `owner_daily` report compute each metric from its distinct source (`orders`, `deliveries`, `payments`, `financial_ledger`).
2. **Rounding:** All monetary calculations use `Decimal` with `ROUND_HALF_UP` to 2 decimal places (`KZT`), zero floating-point arithmetic.
3. **Double-Posting Protection:** Partial unique indexes enforce at most one `DELIVERY_CHARGE` per `delivery_id`, one `RETURN_CREDIT` per `return_id`, one `PAYMENT` per `payment_id`, and one `REVERSAL` per `reversed_entry_id`.
4. **3-Stage Cash Custody:** `record_cash_handover()` reconciles physical cash (`WITH_DRIVER` -> `HANDED_OVER` / `DISCREPANCY`) and **never** writes to `financial_ledger`.
5. **Non-Restocking Prior Returns:** `PRIOR_DELIVERY` return approvals post `RETURN_CREDIT` to `financial_ledger` and strictly never create positive `InventoryMovement` rows.

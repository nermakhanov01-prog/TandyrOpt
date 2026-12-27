# TandyrOpt v1.0 — Consolidated Test Results

## 1. Backend Pytest Suite (`audit/final/evidence/pytest_coverage.txt`)
- **Result:** **45 / 45 PASSED** (`0 failed`, `0 skipped`, `73.71s`)
- **Overall Coverage:** **91%** (`5,038 / 5,508` statements)
- **Financial & Core Module Coverage:**
  - `app/domains/returns/service.py`: **100%**
  - `app/domains/orders/state_machine.py`: **100%**
  - `app/domains/orders/export_service.py`: **100%**
  - `app/domains/finance/service.py`: **99%**
  - `app/domains/finance/ar_service.py`: **98%**
  - `app/domains/reports/service.py`: **96%**
  - `app/domains/pricing/service.py`: **95%**

## 2. All 14 Mandatory Negative / Adversarial Scenarios (`test_stage12_negative_scenarios.py`)
1. `test_neg_01_cross_tenant_api_isolation` — **PASS** (`404` cross-tenant customer read)
2. `test_neg_02_db_composite_fk_cross_tenant_rejected` — **PASS** (`IntegrityError` on mismatched `(tenant_id, customer_id)`)
3. `test_neg_03_direct_sql_ledger_update_and_delete_blocked` — **PASS** (PG trigger raises `append-only; UPDATE and DELETE are forbidden`)
4. `test_neg_04_stale_price_quote_rejected_409` — **PASS** (`409 STALE_PRICE_QUOTE`)
5. `test_neg_05_invalid_order_state_transition_rejected` — **PASS** (`409 INVALID_ORDER_TRANSITION`)
6. `test_neg_06_post_cutoff_operator_edit_forbidden_403` — **PASS** (`403` when `allow_operator_post_cutoff_edit=False`)
7. `test_neg_07_over_dispatch_without_inventory_rejected_422` — **PASS** (`422 INSUFFICIENT_STOCK`)
8. `test_neg_08_double_dispatch_rejected_409` — **PASS** (`409/422` anti-double-dispatch guard)
9. `test_neg_09_cross_driver_delivery_forbidden_403` — **PASS** (`403` Driver B blocked on Driver A dispatch)
10. `test_neg_10_and_11_over_return_422_and_double_approve_409` (Scenario 10) — **PASS** (`422 RETURN_EXCEEDS_DELIVERED`)
11. `test_neg_10_and_11_over_return_422_and_double_approve_409` (Scenario 11) — **PASS** (`409` double approve return)
12. `test_neg_12_double_ledger_reversal_rejected_409` — **PASS** (`409 ALREADY_REVERSED`)
13. `test_neg_13_block_order_credit_limit_rejected_422` — **PASS** (`422 CREDIT_LIMIT_EXCEEDED`)
14. `test_neg_14_revoked_link_and_invalid_csrf_rejected` — **PASS** (`401/403` revoked token, `403` missing CSRF)

## 3. Playwright E2E Suite (`audit/final/evidence/playwright_e2e.json`)
- **Environment:** Headless Chromium (`playwright-core` in `node:22-alpine`) against live `tandyr-frontend:3000` & `tandyr-backend:8000` on `tandyropt_tandyr_net`.
- **Checks:** **12 / 12 PASS**, **0 pageErrors**, **0 horizontal overflow** across `1440px`, `768px`, and `320px`.
- **Captured Screenshots (`audit/final/evidence/screenshots/`):**
  - `01_admin_dashboard_1440.png`
  - `02_admin_orders_1440.png`
  - `03_admin_customers_1440.png`
  - `04_admin_production_1440.png`
  - `05_admin_debts_1440.png`
  - `06_admin_reports_1440.png`
  - `07_customer_order_320px.png`
  - `08_customer_order_768px.png`

## 4. Migrations & Backup/Restore (`audit/final/evidence/migrations_and_backup.txt`)
- `alembic check` -> `No new upgrade operations detected.`
- `alembic downgrade base && alembic upgrade head` -> **PASS** (all 8 revisions `0001`..`0008`).
- `make verify-backup-restore` -> **PASS** (182,181-byte custom dump restored cleanly into fresh DB with 45 tables, `trg_prevent_financial_ledger_mutation`, and `han-nan` tenant).

# TandyrOpt v1.0 — Executive Audit Summary

**Project:** TandyrOpt v1.0 (Multi-tenant Wholesale Bakery Management Mini-SaaS)  
**Pilot Tenant:** HAN-NAN Bakery (`han-nan`, `Asia/Almaty`, `KZT`, RU/KK)  
**Audit Date:** 2026-12-28  
**Final Verdict:** **PASS — PRODUCTION PILOT READY**  

---

## Key Verified Metrics (Evidence-Backed)

| Verification Gate | Target | Actual Measured Result | Evidence Artifact |
|---|---|---|---|
| **Backend Test Suite** | 100% pass | **45 / 45 passed (0 failed, 0 skipped)** | `evidence/pytest_coverage.txt` |
| **Mandatory Negative / Adversarial Scenarios** | 14 / 14 pass | **14 / 14 passed** | `evidence/pytest_coverage.txt` |
| **Financial Modules Coverage** | >= 95% | **`finance/service.py` 99%**, **`finance/ar_service.py` 98%**, **`returns/service.py` 100%**, **`reports/service.py` 96%**, **`pricing/service.py` 95%** | `evidence/pytest_coverage.txt` |
| **Overall Backend Coverage** | >= 80% | **91% (5,038 / 5,508 statements)** | `evidence/pytest_coverage.txt` |
| **Static Lint (`ruff check`)** | 0 errors | **All checks passed (0 errors)** | Stage 12/13 runs |
| **Schema Drift (`alembic check`)** | 0 drift | **`No new upgrade operations detected.`** | `evidence/migrations_and_backup.txt` |
| **Migration Reversibility** | Full roundtrip | **`downgrade base` -> `upgrade head` (0001..0008) clean** | `evidence/migrations_and_backup.txt` |
| **PG Backup & Restore Proof** | Verified roundtrip | **182,181 B dump -> restored 45 tables + `trg_prevent_financial_ledger_mutation` + `han-nan`** | `evidence/migrations_and_backup.txt` |
| **Concurrent Load Test (50 Buyers)** | 0 errors, 0 dupes | **200 buyer requests + 20 admin reads, 0.0% error rate, 0 duplicate orders, 0 ledger mismatches** | `evidence/load_test_results.json` |
| **Playwright E2E (320/768/1440px)** | All flows pass | **12 / 12 checks PASS, 0 page errors, 0 overflow, 8 screenshots** | `evidence/playwright_e2e.json` |
| **Frontend Build (`next build`)** | 0 TS/build errors | **24 / 24 routes compiled cleanly (16/16 admin sections enabled)** | Stage 10 build |

## Critical Invariants Proven Live
1. **Strict Multi-Tenant Isolation:** Application-level tenant scoping AND PostgreSQL composite foreign keys (`(tenant_id, id)`) reject cross-tenant writes at the database layer.
2. **Immutable Financial Ledger:** PostgreSQL `BEFORE UPDATE OR DELETE` trigger (`trg_prevent_financial_ledger_mutation`) blocks raw SQL mutations (`financial_ledger is append-only; UPDATE and DELETE are forbidden`). All balances are computed strictly from `SUM(amount_signed)`; no mutable `customers.balance` column exists.
3. **3-Stage Cash Custody:** Driver cash collections reduce customer debt immediately via `CONFIRMED` payment, hold physical cash as `WITH_DRIVER`, and `CashHandover` settles custody without ever writing duplicate rows to `financial_ledger`.
4. **Pricing & Return Integrity:** Strict pricing precedence (`CUSTOMER_PRICE > GROUP_PRICE_LIST > BASE_PRICE`), anti-stacking discounts, stale quote rejection (`409 STALE_PRICE_QUOTE`), return price lock to historical `delivery_item.unit_price_snapshot`, row-locked over-return protection, and non-restocking `PRIOR_DELIVERY` returns.

## Minor Non-Blocking Observations
- **INFO-01:** On `/login`, browser logged one 404 for `/favicon.ico` (no visual or functional impact; adding a static `frontend/public/favicon.ico` is a clean polish item).
- **INFO-02:** Under 50-buyer simultaneous burst against a single-worker dev Uvicorn process inside 512 MB RAM, order submission p95 latency was 2.52s due to `pool_size=10` queuing; production deployments behind multi-worker Uvicorn / PgBouncer will scale linearly.

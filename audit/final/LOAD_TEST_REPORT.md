# TandyrOpt v1.0 — Load Test Report

**Test Script:** `backend/tests/load/run_load_test.py`  
**Raw Evidence:** `audit/final/evidence/load_test_results.json`  
**Target Database:** Isolated `tandyropt_test` (PostgreSQL 16.6, `mem_limit: 512m`)  
**Workload:**
- Seeded high-volume tenant: **50 wholesale shops**, **10 products**, **200 historical `financial_ledger` rows** (seed time: `3.29s`).
- Concurrent Burst: **50 simultaneous buyers** (`asyncio.gather`) executing `POST /v1/customer/session` -> `POST /v1/customer/quotes` -> `POST /v1/customer/orders` -> immediate duplicate replay with identical `Idempotency-Key` (**200 buyer requests** in `7.287s`).
- Concurrent Admin Reads: **20 simultaneous requests** across `/v1/admin/dashboard` (10) and `/v1/admin/debts/aging` (10).

## Measured Results

| Metric | Measured Value | Target | Status |
|---|---|---|---|
| Concurrent Buyers | 50 | >= 50 | PASS |
| Total Buyer Requests | 200 | 200 | PASS |
| Buyer Throughput | **27.45 req/s** | — | MEASURED |
| Error Count / Rate | **0 / 0.0%** | 0% | PASS |
| Quote Latency (p50 / p95 / p99) | **1573.5 ms / 2065.4 ms / 2081.6 ms** | — | MEASURED |
| Order Submit Latency (p50 / p95 / p99) | **1799.2 ms / 2522.8 ms / 2806.1 ms** | — | MEASURED |
| Idempotent Replay Latency (p50 / p95 / p99) | **657.9 ms / 1464.3 ms / 1496.0 ms** | — | MEASURED |
| Admin Dashboard & AR Aging (p50 / p95 / p99) | **1340.5 ms / 1365.2 ms / 1365.5 ms** | — | MEASURED |
| Expected vs Actual Unique Orders | **50 / 50 (0 duplicates)** | 0 duplicates | PASS |
| Ledger Customers Checked / Mismatches | **50 / 0 mismatches** | 0 mismatches | PASS |

## Capacity Observation
All 50 concurrent buyer sessions + duplicate idempotency bursts completed with **0 errors, 0 duplicate orders, and 0 financial balance discrepancies** inside a constrained single-worker `512 MB` container (`pool_size=10`). Latency scales inversely with `pool_size` and worker count; for >100 simultaneous shops, deploying 2–4 Uvicorn workers with `pool_size=20` or PgBouncer is recommended.

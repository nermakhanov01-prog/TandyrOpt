# TandyrOpt v1.0 — Executive Audit Summary

**Pilot tenant:** HAN-NAN Bakery (`han-nan`, `Asia/Almaty`, `KZT`, RU/KK)  
**Audit date:** 2026-12-28  
**Code state:** uncommitted remediation on top of `a9da623`  
**Verdict:** **PARTIAL — ready for a supervised pilot**

The previous version of this audit reported the project as production pilot ready. A later review found that claim was wrong: several financial rules were violated, the business cycle could not be completed in the UI, and the E2E and load tests were far narrower than specified. This revision replaces that audit after remediation.

## Measured results

| Gate | Result | Evidence |
|---|---|---|
| Backend tests | 60 / 60 passed | `evidence/pytest_coverage.txt` |
| Mandatory negative scenarios | 14 / 14 passed | `evidence/pytest_coverage.txt` |
| Financial module coverage (target >= 95%) | 96–99% | `FINANCIAL_INTEGRITY_REPORT.md` |
| Overall backend coverage | 94% | `evidence/pytest_coverage.txt` |
| Ruff | clean | `evidence/ruff.txt` |
| Frontend typecheck, lint, tests | clean, 15 / 15 passed | `evidence/frontend_tests.txt` |
| Playwright business cycle | 22 / 22 steps, 95 viewport checks | `evidence/playwright_e2e.json` |
| Load test | 973 requests, 0 errors, 100 / 100 orders delivered and paid | `evidence/load_test_results.json` |
| Migrations and backup/restore | no drift, roundtrip and restore verified | `evidence/migrations_and_backup.txt` |

## Open findings

- **SEC-01 (MEDIUM)** Rate limiting depends on a correctly configured reverse proxy. Client IP is taken from X-Forwarded-For when the peer is in TRUSTED_PROXIES. Next.js forwards a client-supplied header unchanged, so production must sit behind a reverse proxy that appends the real client address. The limiter is in-process memory, so each of the 2 workers keeps its own counters.
- **SEC-02 (LOW)** npm audit reports advisories in bundled PostCSS and Zod 3. PostCSS bundled with Next.js 15.5.31 is used at build time on project-owned CSS. Zod 3 is used only in the browser login form. Fixes require major upgrades (Next 16, Zod 4).
- **PERF-01 (MEDIUM)** AR aging reads the full ledger history of indebted customers. With 41,600 ledger entries and 8 concurrent dashboard/aging requests, p95 was about 2.0 s.
- **OPS-01 (LOW)** Several lists are capped without UI pagination. Payments and ledger show the latest 200, returns 500, production plans 60, dispatches 100, and order exports 500 rows. Unsettled cash collections are always included.
- **OPS-02 (LOW)** Downgrading migration 0009 is refused once new statuses are in use. Rows with the new statuses cannot be represented in revision 0008, so the downgrade aborts atomically.
- **UI-01 (LOW)** Some server messages and export headers remain in one language. Backend error details, report export headers and the audit log action codes are not localized. Explicit payment allocation is available through the API only; the UI offers FIFO and per-order payment.
- **PROC-01 (INFO)** Self-audit of uncommitted changes. This audit was produced by the same agent that implemented the remediation. The remediation is in the working tree on top of commit a9da623 and has not been committed.

## Before going live

1. Review and commit the remediation.
2. Put the stack behind a TLS reverse proxy that sets `X-Forwarded-For`.
3. Create the real tenant with `make bootstrap-tenant` instead of the demo seed.
4. Run one supervised working day with HAN-NAN staff.

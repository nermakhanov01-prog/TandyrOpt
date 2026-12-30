# TandyrOpt v1.0 — Test Results

## Backend
- `make test-backend`: 60 passed, 0 failed. Coverage 94% (6,120 of 6,534 statements).
- All 14 mandatory negative scenarios pass (`tests/integration/test_stage12_negative_scenarios.py`).
- 14 remediation regression tests in `tests/integration/test_remediation.py`.
- Tests refuse to run outside `tandyropt_test`.

## Frontend
- `make test-frontend`: typecheck and ESLint clean, 15 Vitest tests passed.

## Playwright E2E
`frontend/e2e/full_flow.mjs` drives the real UI for customer, owner, admin, operator, baker, driver and accountant against an isolated stack with its own database. Reproduce with `make e2e`.

1. setup: manager creates customer with route and credit limit — PASS
2. personal link opens customer portal — PASS
3. setup: customer places a first order — PASS
4. customer repeats previous order — PASS
5. customer edits quantity and submits — PASS
6. customer edits the submitted order from history — PASS
7. manager confirms order — PASS
8. production plan is generated — PASS
9. baker records output and completes shift — PASS
10. dispatch is created for the route — PASS
11. driver delivers while offline and the queue syncs — PASS
12. driver collects partial cash payment — PASS
13. accountant confirms payment and receives cash — PASS
14. debt is recalculated — PASS
15. return is registered and approved — PASS
16. ledger adjustment and reversal — PASS
17. customer sees statement behind PIN — PASS
18. daily report and exports — PASS
19. manual multi-line order and settings save — PASS
20. role-based navigation and locale persistence — PASS
21. responsive layouts 320px–1440px — PASS
22. no page errors or unexpected HTTP failures — PASS

- Page errors: 0. Unexpected HTTP errors: 0.
- One console error, `ERR_INTERNET_DISCONNECTED`, is expected from the deliberate offline driver step.
- 95 viewport checks across 19 routes at 320, 375, 768, 1024 and 1440 px with no horizontal overflow.

Screenshots in `evidence/screenshots/`:
- `01_customer_portal.png`
- `02_customer_order_success.png`
- `03_manager_order.png`
- `04_production_plan.png`
- `05_baker_workspace.png`
- `06_dispatch.png`
- `07_driver_offline_queue.png`
- `08_driver_cash.png`
- `09_payments.png`
- `10_debts.png`
- `11_returns.png`
- `12_ledger.png`
- `13_customer_statement.png`
- `14_daily_report.png`
- `15_dashboard.png`
- `16_admin_320.png`
- `17_customer_320.png`

## Migrations and backup
- `alembic check`: no new upgrade operations.
- Empty schema: upgrade head, downgrade base, upgrade head succeeded.
- Downgrade of a populated 0009 database is refused atomically.
- Backup restored into a fresh database with 45 tables, the ledger trigger and the `han-nan` tenant.
- Restoring over the live database without confirmation is refused.

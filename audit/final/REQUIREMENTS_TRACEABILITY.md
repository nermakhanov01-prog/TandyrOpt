# TandyrOpt v1.0 — Requirements Traceability Matrix

| ID | Requirement | Implementation Reference | Verification Evidence | Status |
|---|---|---|---|---|
| REQ-01 | Multi-tenant strict isolation (API + DB) | `app/core/deps.py`, composite FKs in migrations `0001`..`0009` | `test_neg_01_cross_tenant_api_isolation`, `test_neg_02_db_composite_fk_cross_tenant_rejected` | PASS |
| REQ-02 | Dual-mode Auth & 7-Role RBAC | `app/core/security.py`, `app/domains/auth/` | `test_auth_csrf_localization_and_rbac`, `test_external_auth_service_rs256_jwks_verification` | PASS |
| REQ-03 | RU/KK Bilingual Localization | `app/domains/localization/catalog.py`, `frontend/lib/i18n.tsx` | `test_whatsapp_reminder_url_ru_and_kk`, Playwright E2E | PARTIAL |
| REQ-04 | Product Catalog & Unit Precision (PIECE/PACK/KG) | `app/domains/products/` | `test_piece_and_pack_reject_fractional_quantities`, `test_kg_supports_configured_decimal_precision` | PASS |
| REQ-05 | Multi-location Customers & CSV/XLSX Import | `app/domains/customers/service.py`, `import_service.py` | `test_csv_and_xlsx_import_preview_duplicates_and_commit` | PASS |
| REQ-06 | HMAC Personal Access Links, Revocation & Step-up PIN | `app/domains/customers/service.py`, `app/api/customer_session.py` | `test_customer_multi_location_personal_link_revocation_and_step_up`, `test_neg_14_revoked_link_and_invalid_csrf_rejected` | PASS |
| REQ-07 | Pricing Precedence & Anti-Stacking Discounts | `app/domains/pricing/service.py` | `test_pricing_precedence_stale_quote_idempotency_repeat_and_edit`, `test_discount_best_single_never_stacks_and_rounds_half_up` | PASS |
| REQ-08 | Versioned Quotes (`409 STALE_PRICE_QUOTE`) & Idempotent Orders | `app/domains/orders/service.py` | `test_neg_04_stale_price_quote_rejected_409`, 50-buyer Load Test (0 dupes) | PASS |
| REQ-09 | Explicit Order State Machine & Night-Shift `Asia/Almaty` Rollover | `app/domains/orders/state_machine.py` | `test_order_state_machine_valid_and_invalid_transitions`, `test_night_shift_rollover_across_midnight_asia_almaty`, `test_neg_05` | PASS |
| REQ-10 | Post-Cutoff Edit Guard, Revisions, Missing Shops & Exports | `app/domains/orders/admin_service.py`, `export_service.py` | `test_admin_orders_manual_confirm_cancel_post_cutoff_missing_shops_and_exports`, `test_neg_06` | PASS |
| REQ-11 | Production Planning, Batches (`good_qty`), Shortage Allocation | `app/domains/production/service.py`, migration `0004` | `test_production_plan_aggregation_revisions_batches_shortage_and_pdf` | PASS |
| REQ-12 | Dispatch Stock Guard, Anti-Double-Dispatch, Driver Scope & Offline Queue | `app/domains/dispatch/service.py`, `frontend/app/driver/page.tsx`, `frontend/features/driver/offlineQueue.ts` | `test_neg_07`, `test_neg_08`, `test_neg_09`, `test_dispatch_stock_guard_double_assign_driver_scope_partial_delivery_and_idempotency` | PASS |
| REQ-13 | Returns Price Lock, Over-Return Guard, No Prior Restock | `app/domains/returns/service.py` | `test_neg_10_and_11_over_return_422_and_double_approve_409`, `test_returns_price_lock_over_return_guard_double_approve_and_no_prior_restock` | PASS |
| REQ-14 | Immutable Financial Ledger (PG Trigger), FIFO/Explicit Payments, Reversals | `app/domains/finance/service.py`, migration `0007` | `test_neg_03`, `test_neg_12`, `test_financial_ledger_immutability_trigger_full_lifecycle_cash_custody_reversal_and_concurrency` | PASS |
| REQ-15 | 3-Stage Cash Custody (No Double Ledger Posting) | `record_driver_cash_collection`, `record_cash_handover` | `test_finance_service_complete_branch_coverage`, `test_stage8_financial_ledger.py` | PASS |
| REQ-16 | FIFO AR Aging (5 Buckets), Credit Control & WhatsApp Reminders | `app/domains/finance/ar_service.py` | `test_aging_bucket_exact_day_boundaries`, `test_neg_13`, `test_ar_service_complete_branch_coverage` | PASS |
| REQ-17 | Owner Dashboard, All 10 Reports (XLSX/PDF/CSV), 16 Admin Sections | `app/domains/reports/service.py`, `frontend/app/admin/**` | `test_owner_dashboard_all_10_reports_exports_staff_and_audit`, Playwright E2E | PASS |
| REQ-18 | Production Hardening & Verified PG Backup/Restore | `docker-compose.prod.yml`, `scripts/backup_db.sh`, `scripts/restore_db.sh` | `evidence/migrations_and_backup.txt` | PARTIAL |
| REQ-19 | Full business cycle in UI | `frontend/app/**`, `frontend/features/**` | `evidence/playwright_e2e.json` | PASS |
| REQ-20 | Load profile from Stage 12 | `backend/tests/load/run_load_test.py` | `evidence/load_test_results.json` | PASS |
| REQ-21 | Remediation regressions | migration `0009_remediation` | `tests/integration/test_remediation.py` | PASS |

REQ-03 is partial because some server messages and export headers are not localized. REQ-18 is partial because a real TLS deployment behind a reverse proxy was not performed.

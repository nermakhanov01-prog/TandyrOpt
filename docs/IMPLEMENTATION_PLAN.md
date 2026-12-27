# TandyrOpt v1.0 — Stage-by-Stage Implementation Plan

Each stage follows the strict delivery protocol (Spec §36): implemented features, created/modified files, architectural decisions, automated test evidence, issues found, remaining items, and local git commit SHA (no automatic push).

---

## Stage 0 — Environment Gate & Architecture Blueprint *(Current Stage)*
- **Deliverables:**
  - `docs/ENVIRONMENT_GATE.md`
  - `docs/ARCHITECTURE.md`
  - `docs/DOMAIN_MODEL.md`
  - `docs/FINANCIAL_RULES.md`
  - `docs/IMPLEMENTATION_PLAN.md`
  - `.gitignore`, `.env.example`, `README.md`, git repo initialized.
- **Exit Gate:** User reviews Environment Gate findings (iCloud Drive directory & 15 GiB free disk) and confirms target working path before resource-heavy builds begin.

---

## Stage 1 — Platform Core, Auth/RBAC, Localization & Product Catalog
- **Scope (Spec §4, §5, §7, §8, §30):**
  - FastAPI application skeleton, structured JSON logging with PII scrubber, `/health/live`, `/health/ready`, request size & rate-limit middlewares, RFC 7807 error format.
  - Docker base Compose (`tandyr-postgres` on `127.0.0.1:5435`, `tandyr-backend` on `:8020`, `tandyr-frontend` on `:3020` Next.js 15 TypeScript strict + Tailwind + shadcn/ui + RU/KK localization).
  - Alembic migration #001: `tenants`, `tenant_settings`, `users`, `tenant_memberships`, `audit_logs`, `idempotency_keys`, `background_jobs`, `product_categories`, `products`.
  - Dual-mode Auth (`local` Argon2id + HttpOnly cookies + CSRF; `external` RS256 JWKS adapter for `services-auth-backend-1`).
  - RBAC decorator/dependency for all 7 roles + tenant isolation middleware.
  - Product Catalog CRUD (`GET/POST/PATCH /v1/admin/products`, categories, archive, PIECE/PACK integer guard, KG `Decimal` precision, RU/KK names).
  - Separate pilot seed script `backend/seeds/han_nan_seed.py` (never bundled in migrations) for HAN-NAN products & demo staff.
- **Verification:** Unit + integration tests for RBAC, tenant isolation, PIECE/KG validation, JWKS verification mock/live, `/health/*`.

---

## Stage 2 — Customer Management, Multi-Location, Import & Personal Access Links
- **Scope (Spec §9, §10):**
  - Alembic migration #002: `customer_groups`, `customers`, `customer_locations`, `customer_credit_settings`, `customer_access_tokens`.
  - Customer CRUD with multiple retail locations, payment terms, credit settings (strictly NO mutable `balance` field).
  - CSV/XLSX import pipeline with dry-run preview, column validation, and duplicate detection (by phone/shop name/address).
  - Cryptographically secure personal link generation (`secrets.token_urlsafe(32)`, SHA-256 hash storage), revocation & reissue.
  - `POST /v1/customer/session` token exchange -> scoped HttpOnly cookie, URL scrub, `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex, nofollow`, brute-force rate limiting, step-up verification endpoint for financial history.
- **Verification:** Integration & negative tests for token revocation, brute-force throttling, cross-customer/cross-tenant link access denial, CSV/XLSX duplicate preview.

---

## Stage 3 — Pricing Engine & Mobile-First Customer Ordering UI
- **Scope (Spec §11, §12, §13, §29, §30):**
  - Alembic migration #003: `price_lists`, `price_list_items`, `customer_prices`, `order_quotes`, `orders`, `order_items`, `order_status_history`, `order_revisions`.
  - Pricing Engine service: Customer price -> Group price list -> Base price; deterministic non-stacking discounts; delivery fee + free-delivery threshold; versioned expiring quotes (`POST /v1/customer/quotes`).
  - Customer API: `GET /v1/customer/catalog`, `GET /v1/customer/previous-order`, `GET /v1/customer/orders`, `POST /v1/customer/orders` (with `Idempotency-Key`, stale-quote rejection `409`, transactional snapshot save), `PATCH /v1/customer/orders/{id}`.
  - Mobile-first HAN-NAN Customer Ordering UI (`/order`): warm cream (`#FAF5EE`), dark espresso brown (`#3B2618`), amber accents (`#D97706`), all 14 Spec §12 components (`OrderContainer` .. `OrderNavigation`), quick `+10/+50/+100` buttons, one-click Repeat Previous Order, 3-step flow (Products -> Delivery Terms -> Confirm), sticky order summary, RU/KK switcher preserving state, sessionStorage draft recovery without secrets, `prefers-reduced-motion` support.
- **Verification:** Unit tests for every pricing/discount/rounding rule; integration tests for stale quotes, idempotent double-submit, repeat order; component tests for `OrderState` race-condition protection.

---

## Stage 4 — Order Management, State Machine & Cutoff / Night-Shift Engine
- **Scope (Spec §14, §15):**
  - Explicit Order State Machine (`DRAFT`..`DELIVERED`/`CANCELLED`) with guarded transitions, `order_status_history`, decoupled `payment_status`.
  - Cutoff time engine in `Asia/Almaty` separating `order_business_date`, `production_date`, `delivery_date`, and night-shift rollover across midnight.
  - Admin Order Management API & UI (`/admin/orders`): date/route/status/shop filters, manual order creation, pre-cutoff edits, post-cutoff authorized edits with mandatory reason + `order_revisions` + audit log, cancellation with reason, "Shops without orders today" list, XLSX & PDF exports.
- **Verification:** Unit tests for cutoff boundary (20:59:59 vs 21:00:00 `Asia/Almaty`), midnight rollover, invalid state transitions; integration tests for post-cutoff customer block vs audited manager override.

---

## Stage 5 — Production Planning & Production Accounting (Baker Workspace)
- **Scope (Spec §16, §17):**
  - Alembic migration #004: `production_shifts`, `production_plans`, `production_plan_items`, `production_batches`, `inventory_movements`.
  - Auto-aggregation of confirmed orders per `delivery_date` & `shift_id` (excluding `CANCELLED`, anti-duplication guarantee), per-product fixed/% reserve + manual adjustments, plan revisioning on post-cutoff order changes with visible diffs, printable production sheet (PDF / print CSS).
  - Production Accounting: shift start/end, batch recording (`produced_qty`, `defect_qty`, `good_qty`), shortage/surplus calculation, explicit manager shortage allocation across orders (never auto-cutting customers silently), inventory movements.
  - Tablet-first Baker UI (`/production`): oversized numerals, minimal text, high contrast, quick batch entry, revision alert banner.
- **Verification:** Unit & integration tests for plan aggregation, reserve calculation, revision deltas, shortage allocation enforcement, anti-double-plan guard.

---

## Stage 6 — Dispatch, Routes & Mobile-First Driver Interface
- **Scope (Spec §18, §19):**
  - Alembic migration #005: `drivers`, `vehicles`, `routes`, `route_stops`, `dispatches`, `dispatch_items`, `deliveries`, `delivery_items`.
  - Reference CRUD for drivers, vehicles, routes, ordered stops.
  - Dispatch & Load Sheet creation: anti-double-assignment of order quantities across routes, stock availability check against `inventory_movements` (blocks over-dispatch without documented inventory adjustment), printable load sheet.
  - Driver API (`/v1/driver/*`): today's routes (strictly scoped to authenticated driver), delivery confirmation (`DELIVERED_FULL`, `DELIVERED_PARTIAL`, `SHOP_CLOSED`, `CUSTOMER_REFUSED`), cash payment & return capture, route completion.
  - Mobile-first Driver UI (`/driver`): large touch targets, call & map/navigator links, bounded IndexedDB offline queue with visible sync indicator and idempotent replay.
- **Verification:** Integration & negative tests for driver accessing another driver's route (`403/404`), over-dispatch rejection, duplicate delivery confirmation idempotency, partial delivery qty cap.

---

## Stage 7 — Returns Management
- **Scope (Spec §20):**
  - Alembic migration #006: `returns`, `return_items`.
  - Support for current-delivery and prior-delivery returns (`REFUSED`, `DEFECT`, `EXPIRED`, `UNSOLD_AGREED`), product condition, original delivery price snapshot, cumulative returned-qty lock guard (`SUM(returned) <= delivered_qty`), approval workflow for financial credit, strict rule that prior-delivery returns never increment sellable stock.
  - Admin Returns console & Driver return registration flow.
- **Verification:** Negative tests for returning more than delivered, double-crediting a return, stock non-restocking on prior-delivery return.

---

## Stage 8 — Financial Ledger, Payments & 3-Stage Cash Custody
- **Scope (Spec §21, §22):**
  - Alembic migration #007: `financial_ledger` (with PostgreSQL `BEFORE UPDATE OR DELETE` immutability trigger!), `payments`, `payment_allocations`, `cash_collections`, `cash_handovers`.
  - Complete `FinancialLedgerService` with customer row locking (`SELECT ... FOR UPDATE`), all 8 operation types (`OPENING_BALANCE`..`REVERSAL`), idempotency anchors, reversal + corrective entry workflow.
  - Wire delivery confirmation -> `DELIVERY_CHARGE` and approved return -> `RETURN_CREDIT`.
  - Payment registration (`PENDING`) -> confirmation (`CONFIRMED` -> posts `PAYMENT` once) / rejection / reversal.
  - Driver cash custody (`cash_collections`) & cashier handover (`cash_handovers`) strictly isolated from customer debt.
- **Verification:** Unit, integration, negative & concurrency tests (parallel `asyncio.gather` payments/deliveries/reversals) proving zero double charges, zero double payments, immutable DB trigger, handover non-duplication. Target coverage **>= 95%**.

---

## Stage 9 — Accounts Receivable, FIFO Aging, Credit Control & Reminders
- **Scope (Spec §23, §24):**
  - Alembic migration #008: `notifications`.
  - FIFO (and authorized explicit) allocation engine into `payment_allocations`, deterministic recomputation on reversal.
  - Overdue aging calculator (`NOT_DUE`, `OVERDUE_1_7`, `OVERDUE_8_14`, `OVERDUE_15_30`, `OVERDUE_31_PLUS`), available credit, earliest unpaid delivery, next due date.
  - Wire Credit Control enforcement (`WARN_ONLY`, `REQUIRE_MANAGER_APPROVAL`, `BLOCK_ORDER`, audited overrides) into Order creation.
  - "Needs Contact" ("Требуется связаться") dashboard & RU/KK WhatsApp `wa.me` link templates (non-ordering shops, due soon, overdue, limit exceeded) + background job for daily reminder queue generation.
- **Verification:** Unit tests for FIFO, partial payments, advances/overpayments, exact aging bucket boundaries (day 0, 1, 7, 8, 14, 15, 30, 31), credit limit policies & non-blocking within terms.

---

## Stage 10 — Complete Admin Panel (16 Sections) & Reporting Suite
- **Scope (Spec §25, §26):**
  - Complete all 16 Admin sections (`/admin/*`): Dashboard, Orders, Customers, Products, Pricing, Production, Dispatches, Routes, Drivers, Returns, Payments, Accounts Receivable, Reports, Staff, Settings, Audit Log.
  - Owner Dashboard with strictly separated financial metrics (Ordered Value vs Delivered Value vs Collected Payments, Total AR, Overdue AR, Cash with Drivers, Non-ordering shops, Production Plan vs Actual).
  - All 10 Reports (Owner Daily, Customers, Products, Routes, Drivers, Returns, Payments, Debt/Aging, Management Reconciliation Act / Акт управленческой сверки, Order History) with period/entity filters and XLSX, PDF, CSV exports.
  - Cost/margin visibility gated strictly on valid cost data and labeled as estimated gross margin.
- **Verification:** Integration tests for every report calculation against ledger ground truth, export file integrity checks (parse generated XLSX/CSV/PDF), RBAC protection on financial exports.

---

## Stage 11 — Docker Hardening & Operations
- **Scope (Spec §32):**
  - Hardened multi-stage Dockerfiles (`docker/backend.Dockerfile`, `docker/frontend.Dockerfile`), non-root users, graceful shutdown (`SIGTERM`), healthchecks, memory/CPU limits, `docker-compose.yml` (dev) & `docker-compose.prod.yml` (PostgreSQL not exposed publicly, production fail-fast enabled).
  - Operational scripts & `Makefile`: `up`, `down`, `migrate`, `seed-han-nan`, `backup`, `restore`, `test`.
- **Verification:** Clean `docker compose up -d --build`, live healthchecks, backup & restore round-trip verification on fresh volume.

---

## Stage 12 — Full Verification: Unit, Integration, Negative, Playwright E2E & Load Tests
- **Scope (Spec §33, §34):**
  - Financial logic coverage report verified **>= 95%**.
  - All 14 mandatory negative scenarios automated and passing.
  - Full 15-step Playwright E2E scenario (personal link -> repeat -> edit -> confirm -> manager -> production plan -> baker -> route -> driver delivery & partial payment -> accountant confirm -> debt recalc -> return -> daily report -> mobile 320px–1440px viewport checks).
  - Load test suite (`backend/tests/load/`): 100 customers, 50 products, 10 drivers, 10,000 units/day, 50 concurrent buyers, 12 months historical data — measuring real p50/p95/p99 latency and verifying zero lost or duplicate operations.

---

## Stage 13 — Independent Final Audit & Evidence Package
- **Scope (Spec §35):**
  - Produce `audit/final/` (`EXECUTIVE_SUMMARY.md`, `FINAL_AUDIT_REPORT.md`, `REQUIREMENTS_TRACEABILITY.md`, `FINANCIAL_INTEGRITY_REPORT.md`, `SECURITY_REPORT.md`, `LOAD_TEST_REPORT.md`, `TEST_RESULTS.md`, `FINDINGS.json`, `evidence/*`) with real test logs, coverage reports, screenshots, API evidence, Docker build logs, DB restore proof, tenant isolation proof, and verified Git SHA.
  - Honest `PASS` / `PARTIAL` / `FAIL` / `BLOCKED` grading — never claiming Production Ready if any critical requirement remains unverified.

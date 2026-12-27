# TandyrOpt v1.0 — System Architecture

## 1. Architectural Vision & Guiding Principles

**TandyrOpt** is a multi-tenant Mini-SaaS modular monolith for automating wholesale bakeries, food production workshops, and perishable-goods manufacturers operating on daily night-shift production and morning route-delivery cycles.

- **Pilot Tenant:** Bakery **HAN-NAN** (`Asia/Almaty`, currency `KZT`, ~3,000–4,000 units/night across wholesale retail outlets).
- **Multi-Tenant by Design:** Any new enterprise is onboarded via tenant configuration (`tenants`, `tenant_settings`, `tenant_memberships`) with zero source-code changes.
- **Modular Monolith:** Single deployable FastAPI backend organized into strict domain modules with documented service interfaces; no premature microservice split.
- **Deterministic Core:** Zero LLM, AI Gateway, or paid third-party APIs anywhere in ordering, pricing, production planning, delivery, or financial ledger paths.
- **Financial Truthfulness:** Append-only `financial_ledger` is the single source of truth for accounts receivable. Every mutation is atomic, idempotent, auditable, and concurrency-safe.

---

## 2. Technology Stack (Pinned Targets)

### 2.1 Backend (`backend/`)
- **Runtime:** Python `3.12`
- **Web Framework:** FastAPI `0.115.x` + Uvicorn (`--workers` tuned for container RAM)
- **ORM & Migrations:** SQLAlchemy `2.0.x` (async engine with `asyncpg` + sync Alembic migrations with `psycopg`)
- **Validation & Schemas:** Pydantic `2.10.x` + `pydantic-settings`
- **Database:** PostgreSQL `16.6-alpine` (reuses locally cached image)
- **Auth & Crypto:** `PyJWT[crypto]` (RS256 JWKS verification + HS256/RS256 local sessions), `argon2-cffi` (Argon2id password hashing), `httpx` (JWKS fetch with caching)
- **Exports & Imports:** `openpyxl` (XLSX import/export), `weasyprint` or `reportlab` (PDF order/production/reconciliation sheets — `reportlab` preferred for minimal alpine/slim footprint and deterministic Cyrillic/Kazakh TTF rendering via DejaVu Sans)
- **Logging:** `structlog` (JSON structured logs with mandatory PII & token scrubber)
- **Testing:** `pytest`, `pytest-asyncio`, `pytest-cov`, `httpx` (`ASGITransport`), `factory-boy` / deterministic fixtures

### 2.2 Frontend (`frontend/`)
- **Runtime / Build:** Node `22-alpine` (standalone Next.js output for lean production Docker image)
- **Framework:** Next.js `15.x` (App Router), React `19.x`, TypeScript `5.x` (`"strict": true`, `noUncheckedIndexedAccess: true`)
- **Styling & UI:** Tailwind CSS `3.4.x` + `shadcn/ui` primitives (Radix UI) + `lucide-react`
- **Forms & Validation:** `react-hook-form` + `@hookform/resolvers` + `zod`
- **Data Fetching:** `@tanstack/react-query` v5
- **Animations:** `motion` (`motion/react`) honoring `prefers-reduced-motion`
- **i18n:** Custom strongly-typed `ru` / `kk` dictionary provider stored in React context + cookie (switching language never resets in-progress order/form state)
- **Testing:** Vitest + React Testing Library (unit/component), Playwright (E2E mobile & desktop)

### 2.3 Infrastructure & Background Jobs
- **Containers:** `tandyr-frontend`, `tandyr-backend`, `tandyr-postgres`, `tandyr-worker`
- **Background Jobs:** PostgreSQL-backed job queue (`background_jobs` table polled via `SELECT ... FOR UPDATE SKIP LOCKED`) executed by `tandyr-worker`.
  - *Why PostgreSQL instead of Redis/Celery:* Eliminates an extra broker container (saving RAM on the 3.82 GiB Docker VM), guarantees transactional outbox semantics (enqueue job inside the same DB transaction as business state change), and supports retries, exponential backoff, dead-letter inspection, and full persistence across restarts.

---

## 3. Container & Network Topology

```text
                    ┌──────────────────────────────────────────┐
                    │       Browser / Tablet / Mobile          │
                    │  Customer (/order) │ Admin │ Baker │ Driver
                    └────────────────────┬─────────────────────┘
                                         │ HTTP(S) :3020 (dev)
                    ┌────────────────────▼─────────────────────┐
                    │       tandyr-frontend (Next.js 15)       │
                    │    Non-root user · Standalone · 512MiB   │
                    │   Same-origin proxy /api -> backend      │
                    └────────────────────┬─────────────────────┘
                                         │ Internal tandyr_net
                    ┌────────────────────▼─────────────────────┐
                    │       tandyr-backend (FastAPI / Py3.12)  │
                    │    Non-root user · /health/* · 512MiB    │
                    └──────┬─────────────────────────────┬─────┘
                           │                             │ Optional JWKS
           ┌───────────────▼───────────────┐   ┌─────────▼────────────────┐
           │ tandyr-postgres (PG 16.6)     │   │ Existing Auth Service    │
           │ Persistent volume · 512MiB    │   │ (services-auth-backend)  │
           │ No public port in prod        │   │ GET /.well-known/jwks    │
           └───────────────▲───────────────┘   └──────────────────────────┘
                           │ SKIP LOCKED
           ┌───────────────┴───────────────┐
           │  tandyr-worker (Py3.12)       │
           │  Async jobs · Reminders · 256M│
           └───────────────────────────────┘
```

**Same-Origin Proxy Pattern:**  
Next.js proxies `/api/v1/*` to `tandyr-backend:8000/v1/*` so HttpOnly auth cookies (both staff and customer sessions) operate on a single origin with `SameSite=Lax`, avoiding cross-origin cookie pitfalls and keeping tokens completely inaccessible to browser JavaScript.

---

## 4. Modular Monolith & 17 Domain Modules

All business logic lives inside `backend/app/domains/`. Modules interact **only** through explicit Python service interfaces (typed Pydantic DTOs / dataclasses) — never by reaching across modules to mutate another module's tables directly.

| # | Domain Module | Package Path | Core Responsibilities | Allowed Dependencies |
|---|---|---|---|---|
| 1 | **Tenant Management** | `domains/tenants` | Tenants, settings, timezone, cutoff config, credit policy defaults | `core` |
| 2 | **Authentication & RBAC** | `domains/auth` | Staff auth (local + Auth Service JWKS), RBAC permissions, customer link token exchange & sessions | `tenants`, `audit` |
| 3 | **Audit** | `domains/audit` | Append-only audit log for critical state, price, cutoff, finance & security events | `core` |
| 4 | **Localization** | `domains/localization` | RU/KK message catalogs, localized error formatting, WhatsApp templates | `core` |
| 5 | **Product Catalog** | `domains/products` | Categories, SKUs, units (`PIECE`, `PACK`, `KG`), min qty, step qty, archive | `tenants`, `audit` |
| 6 | **Customer Management** | `domains/customers` | Shops, multiple locations, groups, payment terms, credit settings, CSV/XLSX import, personal link tokens | `tenants`, `audit` |
| 7 | **Pricing Engine** | `domains/pricing` | Price lists, customer prices, non-stacking discount rules, delivery fees, versioned server quotes | `products`, `customers`, `tenants` |
| 8 | **Order Engine** | `domains/orders` | Order creation/repeat/edit, explicit state machine, cutoff enforcement, revisions, snapshots | `customers`, `products`, `pricing`, `tenants`, `audit`, `finance (read credit)` |
| 9 | **Production Planning** | `domains/production` | Night-shift definitions, auto-aggregation of confirmed orders, reserve rules, plan revisions & diffs | `orders`, `products`, `tenants`, `audit` |
| 10 | **Production Accounting** | `domains/production` | Production batches, produced/defect/good quantities, shortage allocation, inventory movements | `production`, `orders`, `audit` |
| 11 | **Dispatch Management** | `domains/delivery` | Drivers, vehicles, routes, route stops, load sheets, anti-over-dispatch stock checks | `orders`, `production (inventory)`, `customers`, `audit` |
| 12 | **Delivery Management** | `domains/delivery` | Actual delivery confirmation (full/partial/closed/refused), triggers ledger charge | `delivery`, `orders`, `finance`, `audit` |
| 13 | **Returns Management** | `domains/returns` | Delivery-time & prior-delivery returns, qty caps, condition tracking, optional financial credit | `delivery`, `orders`, `products`, `finance`, `audit` |
| 14 | **Financial Ledger** | `domains/finance` | Immutable ledger, payments lifecycle, 3-stage cash flow (customer -> driver -> cashier), reversals | `customers`, `tenants`, `audit` |
| 15 | **Debt Management** | `domains/finance` | FIFO allocation, aging buckets (`NOT_DUE`..`31+`), credit limit checks & overrides | `finance`, `customers`, `audit` |
| 16 | **Notifications** | `domains/notifications` | "Needs Contact" queue, `wa.me` template generation (RU/KK), background job hooks, future WABA adapter | `customers`, `orders`, `finance`, `localization` |
| 17 | **Analytics & Reporting** | `domains/analytics` | Owner dashboard (strictly separated metrics), 10 operational/financial reports, XLSX/PDF/CSV exports | Read-only queries across domains |

---

## 5. Multi-Tenancy & Tenant Isolation Strategy

Defense-in-depth across three layers:

1. **Database Structural Enforcement (Hardest Barrier):**
   - Every tenant-scoped table has `tenant_id UUID NOT NULL REFERENCES tenants(id)`.
   - Every tenant-scoped table declares `UNIQUE (tenant_id, id)`.
   - All foreign keys between tenant-scoped tables use **composite foreign keys** `FOREIGN KEY (tenant_id, child_fk_id) REFERENCES parent(tenant_id, id)`.
   - Result: Even a buggy application query **cannot physically link** a customer from Tenant A to an order, route, price, or ledger entry of Tenant B.
2. **Application Context & Scoped Repositories:**
   - FastAPI dependency injects immutable `RequestPrincipal(tenant_id, actor_id, role, customer_id?)`.
   - Repository base helpers always require `tenant_id` explicitly as the first parameter and filter every `SELECT`, `UPDATE`, and `DELETE` by `Model.tenant_id == tenant_id`.
   - Object lookups return `404 Not Found` (not `403`) on cross-tenant UUID probes to prevent tenant enumeration / IDOR leakage.
3. **Automated Cross-Tenant Security Tests:**
   - Dedicated integration test suite verifies Tenant A cannot read, mutate, export, or reference Tenant B's customers, orders, routes, payments, ledger entries, or access tokens.

---

## 6. Authentication, RBAC & Personal Link Security

### 6.1 Staff Authentication (Dual-Mode Adapter)
Configured via `AUTH_MODE`:
- `local` (default for standalone & self-contained Docker): Staff authenticate against `users` + `tenant_memberships` using Argon2id password hashes; backend issues signed short-lived access token + refresh/session token in `HttpOnly; SameSite=Lax; Secure(in prod)` cookies + CSRF double-submit token for mutating endpoints.
- `external` (existing `Auth_Service` integration): Backend fetches RS256 public keys from `AUTH_SERVICE_JWKS_URL` (e.g., `http://services-auth-backend-1:8000/.well-known/jwks.json`), validates `RS256` signature only, `iss`, `aud`, `exp`, `sub`, `sid`, `jti`, and maps `sub` to `tenant_memberships.external_subject_id`.
- `hybrid`: Accepts both `Auth_Service` RS256 tokens and local sessions during pilot rollout.

### 6.2 Customer Personal Links (`/order/{secure_token}`)
- Token generation: `secrets.token_urlsafe(32)` (256 bits entropy). Raw token is returned **once** on creation/reissue and **never stored** in plaintext or logged.
- Storage: `customer_access_tokens.token_hash = SHA-256(pepper + raw_token)` (indexed unique).
- Exchange flow:
  1. Customer opens `https://.../order/{secure_token}`.
  2. Next.js server/client immediately posts the token over HTTPS to `POST /v1/customer/session` (rate-limited by IP + sliding window against brute-force).
  3. Backend validates token hash, `revoked_at IS NULL`, `expires_at`, active customer & active tenant, and sets a strictly scoped `HttpOnly; SameSite=Lax` cookie `tandyr_cust_session` bound to `(tenant_id, customer_id, token_id)`.
  4. Frontend immediately replaces browser URL to `/order` via `window.history.replaceState` so the raw token never lingers in history, Referer headers, screenshots, or third-party scripts.
- Headers on all `/order*` responses:
  - `Referrer-Policy: no-referrer`
  - `X-Robots-Tag: noindex, nofollow, noarchive`
  - `Cache-Control: no-store`
  - Strict CSP prohibiting third-party analytics scripts.
- **Step-up Verification for Financial History / Balance:** Viewing detailed ledger/balance from the customer portal requires an additional verification factor (customer PIN / manager-issued 6-digit code with short TTL and strict attempt throttling) before unlocking `/v1/customer/balance`.

### 6.3 Role Permission Matrix (7 Roles)

| Capability | OWNER | ADMIN | OPERATOR | BAKER | DRIVER | ACCOUNTANT | CUSTOMER |
|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| Tenant settings & staff management | RW | - | - | - | - | - | - |
| Audit log viewer | R | - | - | - | - | R (finance) | - |
| Products & categories | RW | RW | R | R | R | R | R (active) |
| Pricing & customer tariffs | RW | RW* | R | - | - | R | R (own) |
| Customers & personal links | RW | RW | RW (limited) | - | R (route stops) | R | R (own) |
| Orders (view / create / edit) | RW | RW | RW | R (plan) | R (assigned) | R | RW (own, pre-cutoff) |
| Post-cutoff order override | Y | Y | Y (if permitted) | - | - | - | N |
| Production plans & batches | RW | RW | R | RW | - | - | - |
| Shortage order allocation | Y | Y | Y | N | - | - | - |
| Routes, drivers & dispatches | RW | RW | R | - | R (own routes) | - | - |
| Deliveries & driver returns | RW | RW | R | - | RW (own routes) | R | - |
| Register payment received | Y | Y | Y | - | Y (own routes) | Y | - |
| Confirm/Reject/Reverse payment | Y | - | - | - | N | Y | - |
| Ledger adjustments & reconciliation | Y | - | - | - | N | Y | - |
| Cash handover confirmation | Y | - | - | - | Submit only | Y | - |
| Debt & credit overrides | Y | Y (within limit) | - | - | - | Y | Step-up own balance |
| Reports & exports | All | Operational | Orders | Plan print | - | Financial | - |

*\*ADMIN pricing changes can be constrained by tenant settings (e.g., max discount %).*

---

## 7. Night-Shift & Business-Date Architecture

Bakeries operate across midnight. Mixing UTC timestamps with local calendar dates causes catastrophic order/production mismatches. Therefore:

1. **All timestamps** (`created_at`, `submitted_at`, `delivered_at`, `confirmed_at`) are stored in PostgreSQL as `TIMESTAMPTZ` in **UTC**.
2. **All business dates** are explicit `DATE` columns computed in the tenant's configured IANA timezone (`tenant_settings.timezone`, default `Asia/Almaty`):
   - `order_business_date`: Local date when the order was placed.
   - `production_date`: Local date identifying the production shift sheet (e.g. night of `2026-12-27` -> `2026-12-28` carries `production_date = 2026-12-27`, `starts_at_local = 22:00`, `ends_at_local = 06:00+1d`).
   - `delivery_date`: Local morning date when goods reach retail stores (e.g. `2026-12-28`).
   - `shift_id`: Explicit FK to `production_shifts`.
3. **Cutoff Enforcement (`Asia/Almaty`):**
   - Tenant configures `order_cutoff_time` (default `21:00`) and `cutoff_lead_days` (default `1` day before `delivery_date`).
   - Example: For `delivery_date = 2026-12-28`, cutoff instant is `2026-12-27 21:00:00+05:00` (`2026-12-27T16:00:00Z`).
   - Before cutoff: Customer may create/modify their order freely.
   - At/after cutoff: Customer edits return HTTP `409 Conflict` (`ORDER_CUTOFF_PASSED`). Authorized staff (`OWNER`/`ADMIN`/permitted `OPERATOR`) may apply a post-cutoff edit with mandatory `reason`, which:
     1. Writes an `order_revisions` snapshot + `audit_logs` record.
     2. Increments the active `production_plans.revision_number` and records delta quantities so bakers immediately see the updated target.

---

## 8. Driver Mobile Offline-Resilience Architecture

Drivers deliver early morning in areas with spotty LTE/3G coverage.

- **Bounded Operation Queue:** Stored in browser `IndexedDB` (capped at 100 pending mutations; contains ONLY operational payloads + UUIDv4 `idempotency_key`, **never** auth tokens or full customer financial histories).
- **Visible Sync Bar:** Persistent mobile status indicator (`Synced`, `N pending — Syncing...`, `Offline — Saved locally`, `Needs attention`).
- **Safe Replay:** When network returns (`online` event + periodic backoff retry), queued operations replay strictly in FIFO order with their original `Idempotency-Key` header.
- **Server Finality:** Backend persists `(tenant_id, idempotency_key)` atomically with the delivery/return/payment record. Replayed requests return the original committed response without duplicating deliveries, returns, or payments. UI visibly marks items as `Pending Sync` until server `200/201` confirmation arrives.

---

## 9. API Design & Security Controls

### 9.1 Endpoint Namespaces
- `POST /v1/auth/*` — Staff login, logout, refresh, me, CSRF token.
- `POST /v1/customer/session`, `POST /v1/customer/step-up` — Personal link exchange & financial step-up.
- `/v1/customer/*` — `GET /catalog`, `GET /previous-order`, `GET /orders`, `POST /quotes`, `POST /orders`, `PATCH /orders/{id}`, `GET /balance` (step-up gated).
- `/v1/admin/*` — `dashboard`, `customers`, `products`, `pricing`, `orders`, `production-plans`, `production-batches`, `routes`, `drivers`, `vehicles`, `dispatches`, `returns`, `payments`, `cash-handovers`, `debts`, `customers/{id}/ledger`, `notifications`, `reports`, `users`, `settings`, `audit-logs`.
- `/v1/driver/*` — `GET /routes/today`, `GET /routes/{id}`, `POST /deliveries`, `POST /returns`, `POST /payments`, `POST /cash-handovers`, `POST /routes/{id}/complete`.
- `/health/live`, `/health/ready` — Liveness (process up) & readiness (PostgreSQL connectivity verified).

### 9.2 Cross-Cutting Security Controls
- **Request Size Limit:** Middleware caps standard JSON payloads at `1 MiB` (CSV/XLSX upload routes explicitly capped at `10 MiB`).
- **Rate Limiting:** Per-IP + per-principal sliding-window limiter (strictest on `/v1/customer/session`, `/v1/auth/login`, `/v1/customer/step-up`).
- **Idempotency:** Required `Idempotency-Key` header on all order creation, delivery confirmation, return registration, payment registration/confirmation, and ledger adjustment endpoints.
- **Log Masking:** Structlog processor automatically redacts `authorization`, `cookie`, `token`, `password`, `phone`, `whatsapp`, and raw URLs containing `/order/`.
- **Production Fail-Fast:** Startup validator aborts boot if `ENVIRONMENT=production` and any secret is default/weak, `DEBUG=true`, `CORS_ORIGINS=*`, or DB TLS/credentials are misconfigured.
- **Kazakhstan Personal Data Compliance Pre-Production Checklist:** Documented data inventory (contact name, phone, WhatsApp, shop address), lawful basis (B2B contract fulfillment), data minimization, retention policy, localization/hosting verification in Republic of Kazakhstan prior to production go-live.

---

## 10. Project Directory Structure

```text
TandyrOpt/
├── frontend/
│   ├── app/
│   │   ├── order/           # Mobile-first customer ordering flow (HAN-NAN themed)
│   │   ├── admin/           # 16-section staff/owner admin panel
│   │   ├── production/      # Tablet-first baker & production manager workspace
│   │   ├── driver/          # Mobile-first offline-resilient driver workspace
│   │   └── login/           # Staff login
│   ├── components/          # Shared UI (shadcn/ui primitives, layout, locale switcher)
│   ├── features/            # Domain UI modules (order, catalog, production, delivery, finance, reports)
│   ├── hooks/               # Typed React Query & offline sync hooks
│   ├── lib/                 # API client, decimal formatters, i18n, IndexedDB queue
│   ├── types/               # Strict TypeScript API & state types
│   ├── locales/             # ru.json, kk.json
│   └── tests/               # Vitest unit/component & Playwright E2E
├── backend/
│   ├── app/
│   │   ├── api/             # FastAPI routers (/v1/customer, /v1/admin, /v1/driver, /health)
│   │   ├── core/            # Config, DB, security, middleware, logging, idempotency, worker
│   │   ├── domains/
│   │   │   ├── tenants/
│   │   │   ├── auth/
│   │   │   ├── audit/
│   │   │   ├── localization/
│   │   │   ├── customers/
│   │   │   ├── products/
│   │   │   ├── pricing/
│   │   │   ├── orders/
│   │   │   ├── production/
│   │   │   ├── delivery/
│   │   │   ├── returns/
│   │   │   ├── finance/
│   │   │   ├── notifications/
│   │   │   └── analytics/
│   │   └── integrations/    # Auth Service JWKS client, WhatsApp wa.me builder, future WABA stub
│   ├── migrations/          # Alembic migrations
│   ├── seeds/               # Separate pilot/demo seed scripts (strictly outside production migrations)
│   └── tests/               # unit/, integration/, negative/, load/
├── docker/                  # Multi-stage Dockerfiles & operational scripts (backup/restore)
├── docs/                    # Stage 0 architecture, domain, financial & implementation docs
├── audit/                   # Stage 13 independent audit & evidence
├── docker-compose.yml       # Base / dev stack
├── docker-compose.prod.yml  # Hardened production override
├── .env.example
└── README.md
```

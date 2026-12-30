# TandyrOpt v1.0 — Security Report

## Authentication and sessions
- Argon2id password hashing; HttpOnly SameSite=Lax cookies; separate CSRF tokens for staff and customers.
- Staff sessions refresh automatically; logout and password changes bump `session_version`, revoking issued tokens.
- Customer links are stored as peppered HMAC-SHA256 hashes and can be revoked. The customer statement requires a PIN step-up.

## Authorization
- Seven roles. ADMIN cannot create or modify OWNER, ADMIN or ACCOUNTANT accounts.
- Financial confirmation is limited to OWNER and ACCOUNTANT.
- Cost prices are visible only to OWNER, ADMIN and ACCOUNTANT; reports are limited to the same roles.
- Drivers see only their own dispatches.
- Tenant isolation is enforced in queries and by composite foreign keys.

## Input and output
- Money and quantity bounds, request id validation, and mapping of database integrity and data errors to 409/422.
- CSV and XLSX cells that look like formulas are escaped.

## Infrastructure
- `docker-compose.prod.yml` hides PostgreSQL, binds backend and frontend to 127.0.0.1, uses a read-only filesystem and the runtime image without test dependencies.
- Demo seed refuses to run in production.

## Remaining risks
- Rate limiting relies on a trusted reverse proxy and is per process (SEC-01).
- Dependency advisories in bundled PostCSS and Zod 3 (SEC-02), see `evidence/npm_audit.json`.
- No external penetration test was performed.

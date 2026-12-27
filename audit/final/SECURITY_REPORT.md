# TandyrOpt v1.0 — Security Audit Report

## 1. Authentication & Session Security
- **Password Hashing:** Argon2id (`argon2-cffi`) verified via `test_argon2_jwt_and_csrf_roundtrip`.
- **Dual-Mode Auth:** Local HS256 JWT in `HttpOnly; SameSite=Lax` cookies AND external RS256 JWKS verification (`test_external_auth_service_rs256_jwks_verification`).
- **Split CSRF Protection:** Separate CSRF cookies (`tandyr_staff_csrf` and `tandyr_cust_csrf`) validated on all state-changing endpoints (`POST/PUT/PATCH/DELETE`), including logout (`test_hardening_dual_csrf_corrupt_xlsx_phone_validation_and_logout_csrf`, `test_neg_14_revoked_link_and_invalid_csrf_rejected`).
- **Personal Access Links:** 32-byte CSPRNG tokens stored only as peppered HMAC-SHA256 hashes (`TOKEN_PEPPER`). Live revocation immediately invalidates access (`401/403`), verified in `test_neg_14`.
- **Rate Limiting & Body Cap:** Sliding-window brute-force rate limiter (`test_customer_tenant_isolation_and_bruteforce_rate_limit`) and streamed request body size cap returning `413`.

## 2. Authorization & Tenant Isolation
- **7-Role RBAC:** `OWNER`, `ADMIN`, `OPERATOR`, `BAKER`, `DRIVER`, `ACCOUNTANT`, `CUSTOMER`.
- **Driver Scope:** Drivers can strictly view and confirm only dispatches/orders assigned to their own `driver_id`; cross-driver confirmation returns `403` (`test_neg_09_cross_driver_delivery_forbidden_403`).
- **Post-Cutoff Protection:** Operators cannot edit orders past cutoff when `allow_operator_post_cutoff_edit=False` (`test_neg_06_post_cutoff_operator_edit_forbidden_403`).
- **Defense-in-Depth Tenant Isolation:** Enforced both in FastAPI dependencies (`test_neg_01`) and at PostgreSQL schema level via composite foreign keys (`test_neg_02`).

## 3. Infrastructure & Container Hardening (`docker-compose.prod.yml`)
- **Non-Root Containers:** Backend runs as UID `1001` (`tandyr`), frontend runs as non-root `nextjs`.
- **Production Overlay:** PostgreSQL host port mapping removed (`ports: !reset []`), `read_only: true` root filesystems with `/tmp` tmpfs on backend/frontend, `security_opt: ["no-new-privileges:true"]`, fail-fast secret validation (`test_production_fail_fast_rejects_insecure_config`), and PII/token scrubber in structured logs (`test_log_pii_scrubber_masks_secrets_and_order_tokens`).

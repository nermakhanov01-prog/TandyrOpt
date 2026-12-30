# TandyrOpt v1.0 — Final Audit Report

**Scope:** `backend/`, `frontend/`, `docker/`, `scripts/`, compose files.  
**Code state:** uncommitted remediation on top of `a9da623`.  
**Auditor:** the implementing agent (self-audit).

## 1. What was remediated

### Finance
- One allocation planner (`finance/allocation.py`) drives persisted allocations and AR aging, so advances and return credits settle later charges and reversals reallocate.
- Payments are created `PENDING`; only OWNER and ACCOUNTANT confirm, reject, adjust or reverse.
- Delivery and dispatch states can only be reached through the dispatch workflow, which posts the charge.
- Credit control applies to customer orders, manual orders and edits; credit approval and limit changes are restricted; temporary overrides are supported.
- Returns respect the customer return policy and the order discount.
- The customer row is locked before any financial write.
- `DISCOUNT_CREDIT`, `REFUND`, `ADJUSTMENT`, payment rejection and order payment status were added.
- Business dates use the tenant time zone.

### Operations
- Order edits keep item snapshots and totals consistent; quotes are mandatory for customer orders.
- Dispatch, delivery and stock checks were tightened; dispatches complete when all stops are handled.
- Row locks and advisory locks serialize order, plan and stock changes.
- Routes and default drivers are used; tenant default credit policy is applied.

### Interface
- The whole cycle is available in the UI: orders, production, dispatch, driver delivery and cash, returns, payments, ledger, cash handover, debts, reports, staff and settings.
- Each role lands in its own workspace; the admin menu works on phones.
- The driver workspace has a bounded IndexedDB offline queue with automatic sync.
- Next.js was upgraded to 15.5.31 with a lock file.

### Security and infrastructure
- Refresh sessions and session revocation, restricted staff role assignment, hidden cost prices, formula-safe exports.
- Production compose overlay fixed, runtime backend image without tests, automatic migrations, guarded restore, tenant bootstrap command.

## 2. Verification

See `TEST_RESULTS.md`, `LOAD_TEST_REPORT.md`, `FINANCIAL_INTEGRITY_REPORT.md` and `SECURITY_REPORT.md`.

## 3. Limitations of this audit

- The audit is a self-assessment.
- Production deployment with TLS and a real reverse proxy was not performed; the production image was only smoke-tested with a read-only filesystem.
- External auth service integration was covered by unit tests only.

## 4. Conclusion

No known critical or high defects remain. The system is suitable for a supervised pilot once the open items in `FINDINGS.json` are accepted.

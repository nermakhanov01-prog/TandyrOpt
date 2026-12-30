# TandyrOpt v1.0 — Financial Integrity Report

## 1. Ledger
- `financial_ledger` is append-only, enforced by trigger `trg_prevent_financial_ledger_mutation` (`test_neg_03`). The trigger survives backup and restore.
- Balances are derived from ledger entries. Every write locks the customer row first.
- Partial unique indexes prevent duplicate delivery charges, return credits, payments and reversals.

## 2. Allocation
- `finance/allocation.py` computes allocations for both persistence and aging.
- Explicit allocations are validated against open charges; the remainder goes FIFO by due date.
- Advances and credits are applied to later charges; a reversal triggers reallocation (`test_advance_covers_later_charge_and_reversal_reallocates`).
- Order `payment_status` is derived from allocations.

## 3. Authority
- Payments default to `PENDING`. Confirmation, rejection, manual adjustments and reversals require OWNER or ACCOUNTANT.
- A driver can record cash only for customers on their own dispatch, and that cash stays pending until confirmed.
- Cash handover settles custody and never writes to the ledger.

## 4. Credit and returns
- Credit policies are enforced on create and edit for both customer and staff orders.
- Return credit is proportional to the discounted order amount and follows the customer's return policy.

## 5. Coverage

| Module | Statements | Missed | Coverage |
|---|---|---|---|
| `app/domains/finance/service.py` | 322 | 6 | 98% |
| `app/domains/finance/allocation.py` | 90 | 1 | 99% |
| `app/domains/finance/ar_service.py` | 196 | 1 | 99% |
| `app/domains/returns/service.py` | 117 | 5 | 96% |
| `app/domains/pricing/service.py` | 294 | 2 | 99% |
| `app/domains/reports/service.py` | 158 | 1 | 99% |
| `app/domains/orders/state_machine.py` | 43 | 0 | 100% |

## 6. Load integrity
After 100 orders, 100 deliveries and 100 confirmed payments on top of 41,600 historical ledger entries, ledger tail mismatches were 0.

# TandyrOpt v1.0 — Load Test Report

**Script:** `backend/tests/load/run_load_test.py` (`make load-test`)  
**Evidence:** `evidence/load_test_results.json`  
**Environment:** isolated `tandyropt_test`, uvicorn 2 workers in a 512 MB container, PostgreSQL 16.6 in 512 MB.

## Profile
- 100 customers, 50 products, 10 drivers
- 365 days of history: 36500 orders and 41600 ledger entries
- Two waves of 50 concurrent buyers, 10000 units for the day
- Full day cycle: confirm, produce, dispatch, deliver, collect cash, confirm payments

## Results
973 requests, 0 errors.

| Operation | n | p50 ms | p95 ms | p99 ms |
|---|---|---|---|---|
| customer_session | 100 | 593.1 | 1612.6 | 2117.9 |
| catalog | 100 | 243.0 | 510.8 | 593.1 |
| quote | 100 | 336.8 | 634.4 | 716.4 |
| order_create | 100 | 699.4 | 1336.6 | 1419.3 |
| order_replay | 100 | 141.1 | 471.1 | 563.9 |
| order_confirm | 100 | 146.4 | 217.9 | 247.5 |
| plan_generate | 1 | 146.2 | 146.2 | 146.2 |
| batch | 50 | 13.5 | 21.0 | 25.0 |
| plan_complete | 1 | 47.4 | 47.4 | 47.4 |
| dispatch_create | 10 | 328.3 | 804.9 | 804.9 |
| delivery_confirm | 100 | 318.0 | 477.0 | 541.9 |
| cash_collect | 100 | 81.0 | 254.1 | 298.7 |
| payments_list | 1 | 10.9 | 10.9 | 10.9 |
| payment_confirm | 100 | 250.9 | 870.3 | 1301.5 |
| dashboard | 4 | 1891.3 | 2018.6 | 2018.6 |
| ar_aging | 4 | 1897.2 | 2010.7 | 2010.7 |
| orders_list | 1 | 32.7 | 32.7 | 32.7 |
| report_year_orders | 1 | 230.1 | 230.1 | 230.1 |

## Integrity
| Check | Value |
|---|---|
| expected_orders | 100 |
| created_orders | 100 |
| delivered_orders | 100 |
| confirmed_payments | 100 |
| ledger_tail_mismatches | 0 |

## Observations
- Dashboard and AR aging are the slowest reads because aging walks the ledger history of indebted customers.
- Rate limiting is disabled in the test environment.

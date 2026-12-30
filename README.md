# TandyrOpt v1.0 — Wholesale Bakery Management System

Multi-tenant Mini-SaaS platform for automating wholesale bakeries and food production workshops (pilot client: **HAN-NAN**, `Asia/Almaty`, `KZT`).

## Project Status

- All 13 stages are implemented and the post-review remediation is applied. See [audit/final/EXECUTIVE_SUMMARY.md](audit/final/EXECUTIVE_SUMMARY.md) for the current status and open findings.

## Usage

```bash
make up                 # build and start; migrations run automatically
make seed               # demo HAN-NAN data (development only)
make test               # backend tests on tandyropt_test
make test-frontend      # typecheck, lint and unit tests
make e2e                # Playwright business cycle on an isolated stack
make load-test          # load profile on tandyropt_test
make bootstrap-tenant SLUG=my-bakery NAME="My Bakery" EMAIL=owner@example.kz
```

Production: `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build` behind a TLS reverse proxy that sets `X-Forwarded-For`.

## Documentation

- [Environment Gate Report](docs/ENVIRONMENT_GATE.md)
- [System Architecture](docs/ARCHITECTURE.md)
- [Domain Model & Database Schema](docs/DOMAIN_MODEL.md)
- [Financial Rules & Ledger Invariants](docs/FINANCIAL_RULES.md)
- [Implementation Plan (Stages 0–13)](docs/IMPLEMENTATION_PLAN.md)

## Assigned Local Ports (Conflict-Free)

| Service | Host Port (Dev) | Container Port |
|---|---:|---:|
| Frontend (`tandyr-frontend`) | `3020` | `3000` |
| Backend (`tandyr-backend`) | `8020` | `8000` |
| PostgreSQL (`tandyr-postgres`) | `127.0.0.1:5435` | `5432` |

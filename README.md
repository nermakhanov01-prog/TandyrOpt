# TandyrOpt v1.0 — Wholesale Bakery Management System

Multi-tenant Mini-SaaS platform for automating wholesale bakeries and food production workshops (pilot client: **HAN-NAN**, `Asia/Almaty`, `KZT`).

## Project Status

- **Stage 0 (Environment Gate, Architecture, Domain Model, Financial Rules & Implementation Plan):** Complete — awaiting Environment Gate directory confirmation before Stage 1 resource-heavy builds.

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

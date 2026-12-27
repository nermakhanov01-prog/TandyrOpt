# Stage 0 — Environment Gate Report (TandyrOpt v1.0)

**Date:** 2026-12-27 (UTC+5 / `Asia/Almaty`)  
**Target Directory Requested:** `/Users/a/Desktop/Projects/TandyrOpt`  
**Active Working Directory (Relocated per Gate Approval):** `/Users/a/Developer/Projects/TandyrOpt` (outside iCloud Drive)  
**Gate Verdict:** **PASSED (RESOLVED)** — Relocated outside iCloud Drive to `/Users/a/Developer/Projects/TandyrOpt`; frontend & Playwright toolchain approved to run strictly inside Docker (`node:22-alpine`); non-conflicting ports `3020` / `8020` / `5435` assigned; `postgres:16.6-alpine` reused to preserve disk headroom.

---

## 1. Executive Summary of Gate Checks

| # | Gate Check | Observed State | Severity | Status |
|---|---|---|---|---|
| 1 | Working Directory | `/Users/a/Desktop/Projects/TandyrOpt` exists (empty; initialized git `main`) | **CRITICAL** (inside iCloud) | **ACTION REQUIRED** |
| 2 | Disk Space | `15 GiB` available / `233 GiB` total (`93%` used on `/System/Volumes/Data`) | **HIGH** | **WARNING** |
| 3 | Docker & Docker Compose | Docker `29.9.3`, Compose `v5.7.1`, Daemon healthy (`3.82 GiB` VM RAM, 8 CPUs) | **INFO** | **PASS** (with mem limits) |
| 4 | Python, Node.js & Git | Git `2.39.5`, Python `3.12.16` (via `uv 0.13.13`), **Node.js / npm NOT installed on host** | **MEDIUM** | **PARTIAL** (Docker Node ready) |
| 5 | Port Conflicts | Ports `3001`, `3010`, `5000`, `5434`, `7000`, `8000`, `8001`, `8010`, `8025`, `8083`, `8090` are **occupied** | **MEDIUM** | **RESOLVED BY DESIGN** |
| 6 | Existing Services & Configs | 13 running containers (`lightcrm-*`, `services-*`); `Auth_Service` live on `:8001` (`/.well-known/jwks.json` verified) | **INFO** | **PASS** (no destructive changes) |
| 7 | iCloud Drive Isolation | **FAIL:** `/Users/a/Desktop` has `FXICloudDriveDesktop = 1` and is symlinked into `~/Library/Mobile Documents/com~apple~CloudDocs/Desktop`. Confirmed live macOS iCloud error (`Unknown system error -11`) when reading `/Users/a/Desktop/Projects/Services/docker-compose.yml`. | **CRITICAL** | **FAIL** |
| 8 | Local Build & Test Feasibility | Python backend unit tests can run locally via `uv` + Python `3.12`; Frontend builds, Postgres integration tests, and Playwright E2E require Docker containers (or host Node install) | **MEDIUM** | **CONDITIONAL PASS** |

---

## 2. Detailed Audit Evidence

### 2.1 Host Hardware & OS

- **OS:** macOS (`darwin 24.6.0`), architecture `x86_64`
- **CPU:** 8 logical cores (`hw.ncpu = 8`)
- **Host RAM:** `8 GiB` (`8,589,934,592` bytes)
- **Docker Desktop VM:** `3.82 GiB` RAM (`MemTotal = 4,101,181,440` bytes), `8` vCPUs

### 2.2 Working Directory & iCloud Drive Check (CRITICAL)

Verification commands and observed output:

```text
$ defaults read com.apple.finder FXICloudDriveDesktop
1

$ ls -la "/Users/a/Library/Mobile Documents/com~apple~CloudDocs/Desktop"
lrwxr-xr-x@ 1 a staff 16 Dec 23 2023 .../Desktop -> /Users/a/Desktop

$ ls -la /Users/a/Developer/Projects
AI_Media_Studio  (directory already exists outside iCloud Drive!)
```

**Observed Real-World Failure:**  
During read-only inspection of `/Users/a/Desktop/Projects/Services/docker-compose.yml`, macOS returned `Unknown system error -11` (iCloud dataless/evicted file I/O fault). Furthermore, `Services/Auth_Service/README.md` explicitly documents prior Desktop iCloud I/O issues with Docker mounts.

**Risk of keeping full development artifacts (`node_modules`, `.venv`, `.git`, build caches) in `/Users/a/Desktop/Projects/TandyrOpt`:**
- `.git/objects` index locks and duplicate conflict files (`file 2`) during rapid commits or builds.
- Slow/failing Docker bind mounts on iCloud-managed directories.
- Unnecessary iCloud upload/sync thrashing of tens of thousands of `node_modules` / `.next` / `.venv` files.

**Recommended Resolution (requires user approval before moving):**
1. **Option A (Recommended):** Move the project working tree to `~/Developer/Projects/TandyrOpt` (non-iCloud local SSD), matching Spec §3.
2. **Option B:** Keep source code in `/Users/a/Desktop/Projects/TandyrOpt`, keep all heavy build artifacts (`node_modules`, `.next`, `.venv`, PostgreSQL data) strictly inside Docker named volumes (no host `node_modules`/`.venv`), accepting minor `.git` sync risk.

### 2.3 Disk Space & Docker Storage Audit (HIGH)

```text
Filesystem      Size    Used   Avail Capacity Mounted on
/dev/disk1s1   233Gi   199Gi    15Gi    93%   /System/Volumes/Data
```

Docker storage breakdown (`docker system df` — read-only, nothing deleted):

| Type | Total | Active | Size | Reclaimable |
|---|---:|---:|---:|---:|
| Images | 15 | 13 | `3.688 GB` | `25.75 kB (0%)` |
| Containers | 14 | 13 | `3.379 MB` | `4.096 kB (0%)` |
| Local Volumes | 14 | 10 | `1.014 GB` | `165.9 MB (16%)` |
| Build Cache | 131 | 0 | `4.97 GB` | `2.769 GB` |

**Capacity Budget Analysis:**
- Estimated footprint of TandyrOpt Docker images + volumes:
  - `postgres:16.6-alpine` (already cached locally! `0 MB` extra download!)
  - `tandyr-backend` (Python 3.12-slim + FastAPI/SQLAlchemy/WeasyPrint/OpenPyXL): ~`350–450 MB`
  - `tandyr-frontend` (Node 22-alpine multi-stage Next.js standalone): ~`250–350 MB` (build stage ~`600 MB`)
  - Playwright E2E image (if pulled in Stage 12): ~`1.5–2.0 GB`
- Total additional disk required: ~`2.5–3.5 GB` (with Playwright) or ~`1.2 GB` (without Playwright).
- With `15 GiB` currently free, staying disciplined (multi-stage alpine/slim images, reusing `postgres:16.6-alpine`, avoiding duplicate host `node_modules`) is mandatory.
- **Policy:** No existing Docker images, volumes, containers, or build cache were deleted. User may optionally run `docker builder prune` later if disk drops below `10 GiB`.

### 2.4 Installed Toolchains

| Tool | Location | Version | Assessment |
|---|---|---|---|
| `git` | `/usr/bin/git` | `2.39.5` | Ready (note: `git config user.name` / `user.email` not set globally; set repo-local config or ask user) |
| `python3` (system) | `/usr/bin/python3` | `3.9.6` | Too old for project target |
| `python3.12` | `/Users/a/.local/bin/python3.12` | `3.12.16` | **Ready** (managed by `uv`) |
| `uv` | `/Users/a/.local/bin/uv` | `0.13.13` | **Ready** |
| `node` / `npm` / `pnpm` | Not found in PATH / nvm / brew | — | **Missing on host** -> use Docker `node:22-alpine` or install Node 22 LTS |
| `docker` | `/Users/a/.docker/bin/docker` | `29.9.3` | **Ready** |
| `docker compose` | Docker CLI plugin | `v5.7.1` | **Ready** |
| Playwright browsers | `~/Library/Caches/ms-playwright` | Not found | Run via official Playwright container in Stage 12 |

### 2.5 Active Services, Memory & Port Allocation Map

Currently running containers (`docker stats --no-stream` total: `~850 MiB / 3.82 GiB` Docker VM RAM):

| Container | Host Port(s) | RAM Usage / Limit | Notes |
|---|---|---|---|
| `lightcrm-frontend` | `3010->3000` | `56.6 MiB / 512 MiB` | Active |
| `lightcrm-backend` | `8010->8000` | `113.0 MiB / 512 MiB` | Active |
| `lightcrm-postgres` | `127.0.0.1:5434->5432` | `37.0 MiB / 512 MiB` | Active (`postgres:16.6-alpine`) |
| `services-auth-frontend-1` | `3001->8080` | `7.3 MiB / 3.82 GiB` | Existing Auth UI |
| `services-auth-backend-1` | `8001->8000` | `67.4 MiB / 1 GiB` | **Existing Auth Service (JWKS verified)** |
| `services-ai-gateway-1` | `8000->8000` | `83.4 MiB / 2 GiB` | **Occupies port 8000** |
| `services-ai-memory-1` | `8090->8090` | `239.1 MiB / 2 GiB` | Active |
| `services-audio-transcription-1` | `8083->8083` | `74.2 MiB / 3.82 GiB` | Active |
| `services-mailpit-1` | `1025`, `8025` | `14.8 MiB / 3.82 GiB` | Local SMTP test sink |
| `services-auth-postgres-1` | internal `5432` | `36.6 MiB / 1 GiB` | Active |
| `services-memory-postgres-1` | internal `5432` | `79.8 MiB / 1 GiB` | Active |
| `services-auth-valkey-1` | internal `6379` | `8.0 MiB / 3.82 GiB` | Active |
| `services-auth-email-worker-1` | internal `8000` | `29.7 MiB / 3.82 GiB` | Active |

**TandyrOpt Port Assignment (Zero Conflicts):**

| Service | Container Port | Host Port (Dev) | Host Port (Prod) | Memory Limit |
|---|---:|---:|---:|---:|
| `tandyr-frontend` | `3000` | `3020` | Behind reverse proxy (`127.0.0.1:3020`) | `512 MiB` |
| `tandyr-backend` | `8000` | `8020` | Behind reverse proxy (`127.0.0.1:8020`) | `512 MiB` |
| `tandyr-postgres` | `5432` | `127.0.0.1:5435` | **Not exposed to host** | `512 MiB` |
| `tandyr-worker` | — | — | — | `256 MiB` |

Total additional Docker RAM ceiling: `~1.8 GiB` max (typical steady-state `~250–350 MiB`), safely fitting inside the `~2.97 GiB` free Docker VM headroom.

### 2.6 Existing Auth Service Verification

- Endpoint checked: `GET http://127.0.0.1:8001/.well-known/jwks.json` -> HTTP `200 OK`, returned valid RS256 public JWK (`kid: "services-local-key-1"`, `alg: "RS256"`, `use: "sig"`).
- Docker network discovered: `services_net` (`bridge`).
- Integration contract confirmed from `Services/Auth_Service/INTEGRATION_GUIDE.md`:
  - REST login: `POST /v1/auth/login`
  - Token verification: RS256 via `GET /.well-known/jwks.json`, validating `iss`, `aud`, `exp`, `sub`, `sid`, `jti`.
  - Browser convention: HttpOnly cookies, never storing tokens in `localStorage`.

---

## 3. Gate Decision & Pre-Stage-1 Action Items

1. **STOP before heavy builds** until directory decision is confirmed:
   - Strongly recommended to relocate to `~/Developer/Projects/TandyrOpt` (outside iCloud Drive) before installing dependencies or running Docker Compose builds.
2. **Reuse `postgres:16.6-alpine`** already present in the local Docker daemon to conserve disk space and bandwidth.
3. **Run frontend toolchain inside `node:22-alpine` Docker container** (unless user prefers installing Node 22 LTS on host).
4. **Never touch or remove** existing `lightcrm-*` or `services-*` containers, volumes, or networks.

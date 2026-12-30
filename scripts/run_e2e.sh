#!/usr/bin/env bash
# Runs the Playwright business-cycle E2E against an isolated stack and a throwaway database.
set -euo pipefail
cd "$(dirname "$0")/.."

OUT="${OUT:-$(mktemp -d)}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
NET=tandyr_e2e_run
DB=tandyropt_e2e_run
USER_="${POSTGRES_USER:-tandyropt}"
PASS="${POSTGRES_PASSWORD:-change_me_local_dev_only}"
PG="$(docker compose ps -q tandyr-postgres)"
PROJECT="$(docker compose config --format json | python3 -c 'import json,sys;print(json.load(sys.stdin)["name"])')"

psql_admin() { docker exec "$PG" psql -v ON_ERROR_STOP=1 -U "$USER_" -d postgres -qc "$1"; }
cleanup() {
  docker rm -f tandyr-e2e-run-backend tandyr-e2e-run-frontend >/dev/null 2>&1 || true
  docker network disconnect "$NET" "$PG" >/dev/null 2>&1 || true
  docker network rm "$NET" >/dev/null 2>&1 || true
  psql_admin "DROP DATABASE IF EXISTS $DB WITH (FORCE);" >/dev/null 2>&1 || true
}
trap cleanup EXIT
cleanup

psql_admin "CREATE DATABASE $DB OWNER \"$USER_\";"
docker network create "$NET" >/dev/null
docker network connect "$NET" "$PG"

docker run -d --name tandyr-e2e-run-backend --network "$NET" --network-alias tandyr-backend -m 512m \
  -e ENVIRONMENT=test -e ENABLE_SCHEDULER=false -e COOKIE_SECURE=false \
  -e APP_PUBLIC_URL=http://tandyr-e2e-run-frontend:3000 -e CORS_ORIGINS=http://tandyr-e2e-run-frontend:3000 \
  -e DATABASE_URL="postgresql+asyncpg://$USER_:$PASS@tandyr-postgres:5432/$DB" \
  -e DATABASE_SYNC_URL="postgresql+psycopg://$USER_:$PASS@tandyr-postgres:5432/$DB" \
  "$PROJECT-tandyr-backend" \
  sh -c 'alembic upgrade head && python -m seeds.han_nan_seed && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers' >/dev/null
for _ in $(seq 60); do docker exec tandyr-e2e-run-backend curl -fsS http://127.0.0.1:8000/health/ready >/dev/null 2>&1 && break; sleep 1; done
docker exec tandyr-e2e-run-backend curl -fsS http://127.0.0.1:8000/health/ready >/dev/null

docker run -d --name tandyr-e2e-run-frontend --network "$NET" -m 512m "$PROJECT-tandyr-frontend" >/dev/null
for _ in $(seq 30); do docker exec tandyr-e2e-run-frontend wget -qO /dev/null http://127.0.0.1:3000/ 2>/dev/null && break; sleep 1; done

status=0
docker run --rm --network "$NET" -m 1g --shm-size 512m \
  -v "$PWD/frontend/e2e:/e2e:ro" -v "$OUT:/evidence" \
  -e BASE_URL=http://tandyr-e2e-run-frontend:3000 -e SCREENSHOT_DIR=/evidence/screenshots \
  -e PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium-browser \
  node:22-alpine sh -c 'apk add --no-cache chromium nss freetype harfbuzz ca-certificates ttf-freefont >/dev/null 2>&1 && mkdir -p /tmp/pw && npm --prefix /tmp/pw install --no-save --no-audit --no-fund playwright-core >/dev/null 2>&1 && cp /e2e/full_flow.mjs /tmp/pw/ && node /tmp/pw/full_flow.mjs' \
  > "$OUT/playwright_e2e.json" || status=$?
echo "E2E evidence: $OUT"
exit "$status"

#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
DB_NAME="${POSTGRES_DB:-tandyropt}"
DB_USER="${POSTGRES_USER:-tandyropt}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${1:-${BACKUP_DIR}/tandyropt_${TIMESTAMP}.dump}"

mkdir -p "$(dirname "$OUT_FILE")"
docker compose exec -T tandyr-postgres pg_dump -U "$DB_USER" -d "$DB_NAME" -Fc > "$OUT_FILE"
echo "Backup written: $OUT_FILE ($(wc -c < "$OUT_FILE") bytes)"

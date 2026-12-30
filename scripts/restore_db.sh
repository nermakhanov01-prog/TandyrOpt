#!/usr/bin/env bash
set -euo pipefail

DUMP_FILE="${1:-}"
TARGET_DB="${2:-}"
DB_USER="${POSTGRES_USER:-tandyropt}"
LIVE_DB="${POSTGRES_DB:-tandyropt}"

if [ -z "$DUMP_FILE" ] || [ -z "$TARGET_DB" ]; then
  echo "Usage: restore_db.sh <dump_file> <target_db>" >&2
  echo "To overwrite the live database set CONFIRM_RESTORE=<target_db>." >&2
  exit 2
fi
if ! [[ "$TARGET_DB" =~ ^[a-z_][a-z0-9_]{0,62}$ ]]; then
  echo "ERROR: invalid database name: $TARGET_DB" >&2
  exit 2
fi
if [ ! -s "$DUMP_FILE" ]; then
  echo "ERROR: dump file missing or empty: $DUMP_FILE" >&2
  exit 1
fi

psql_admin() { docker compose exec -T tandyr-postgres psql -v ON_ERROR_STOP=1 -U "$DB_USER" -d postgres "$@"; }

if [ "$(head -c 5 "$DUMP_FILE")" != "PGDMP" ]; then
  echo "ERROR: $DUMP_FILE is not a pg_dump custom-format archive" >&2
  exit 1
fi

EXISTS="$(psql_admin -tAc "SELECT 1 FROM pg_database WHERE datname = '$TARGET_DB'")"
if [ "$EXISTS" = "1" ] || [ "$TARGET_DB" = "$LIVE_DB" ]; then
  if [ "${CONFIRM_RESTORE:-}" != "$TARGET_DB" ]; then
    echo "ERROR: refusing to overwrite existing database '$TARGET_DB'. Set CONFIRM_RESTORE=$TARGET_DB to proceed." >&2
    exit 3
  fi
  if [ "$EXISTS" = "1" ]; then
    SAFETY="${BACKUP_DIR:-./backups}/pre_restore_${TARGET_DB}_$(date -u +%Y%m%dT%H%M%SZ).dump"
    mkdir -p "$(dirname "$SAFETY")"
    docker compose exec -T tandyr-postgres pg_dump -U "$DB_USER" -d "$TARGET_DB" -Fc > "$SAFETY"
    echo "Safety backup written: $SAFETY"
  fi
fi

if [ "$EXISTS" != "1" ]; then
  psql_admin -c "CREATE DATABASE \"$TARGET_DB\" OWNER \"$DB_USER\""
fi

docker compose exec -T tandyr-postgres pg_restore -U "$DB_USER" -d "$TARGET_DB" \
  --clean --if-exists --no-owner --single-transaction --exit-on-error < "$DUMP_FILE"
echo "Restore complete into database: $TARGET_DB"

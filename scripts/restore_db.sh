#!/usr/bin/env bash
set -euo pipefail

DUMP_FILE="${1:?Usage: restore_db.sh <dump_file> [target_db]}"
TARGET_DB="${2:-${POSTGRES_DB:-tandyropt}}"
DB_USER="${POSTGRES_USER:-tandyropt}"

if [ ! -f "$DUMP_FILE" ]; then
  echo "ERROR: Dump file not found: $DUMP_FILE" >&2
  exit 1
fi

printf "SELECT 'CREATE DATABASE %s OWNER %s' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '%s')\\gexec\n" \
  "$TARGET_DB" "$DB_USER" "$TARGET_DB" \
  | docker compose exec -T tandyr-postgres psql -U "$DB_USER" -d postgres
docker compose exec -T tandyr-postgres pg_restore -U "$DB_USER" -d "$TARGET_DB" --clean --if-exists --no-owner < "$DUMP_FILE"
echo "Restore complete into database: $TARGET_DB"

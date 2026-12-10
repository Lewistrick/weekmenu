#!/bin/sh
# One-way snapshot sync: production Weekmenu Postgres -> test Postgres.
#
# Runs in the compose "db-sync" service (see docker-compose.test.yml). It only
# reads from the source database. The target is left alone when it already has
# user data, unless FORCE_SYNC=1 is set.
#
# Source settings (all optional, read from .env when present):
#   PROD_DB_HOST (default weekmenu-postgres-1)
#   PROD_DB_PORT (default 5432)
#   PROD_DB_NAME (default weekmenu)
#   PROD_DB_USER (default weekmenu)
#   PROD_DB_PASSWORD (default POSTGRES_PASSWORD)
#
# Target settings:
#   TARGET_HOST (default postgres), TARGET_PORT (default 5432)
#   TARGET_DB / TARGET_USER (default POSTGRES_DB / POSTGRES_USER)
#   POSTGRES_PASSWORD (required)

set -eu

SOURCE_HOST="${PROD_DB_HOST:-weekmenu-postgres-1}"
SOURCE_PORT="${PROD_DB_PORT:-5432}"
SOURCE_DB="${PROD_DB_NAME:-weekmenu}"
SOURCE_USER="${PROD_DB_USER:-weekmenu}"
SOURCE_PASSWORD="${PROD_DB_PASSWORD:-${POSTGRES_PASSWORD:-}}"

TARGET_HOST="${TARGET_HOST:-postgres}"
TARGET_PORT="${TARGET_PORT:-5432}"
TARGET_DB="${TARGET_DB:-${POSTGRES_DB:-weekmenu}}"
TARGET_USER="${TARGET_USER:-${POSTGRES_USER:-weekmenu}}"
TARGET_PASSWORD="${POSTGRES_PASSWORD:-}"
FORCE_SYNC="${FORCE_SYNC:-0}"

if [ -z "$SOURCE_PASSWORD" ] || [ -z "$TARGET_PASSWORD" ]; then
  echo "Database passwords are not set (POSTGRES_PASSWORD / PROD_DB_PASSWORD)." >&2
  exit 1
fi

if [ "$SOURCE_HOST" = "$TARGET_HOST" ] && [ "$SOURCE_PORT" = "$TARGET_PORT" ] && [ "$SOURCE_DB" = "$TARGET_DB" ]; then
  echo "Refusing to sync a database into itself." >&2
  exit 1
fi

dump_file="/tmp/weekmenu-sync.dump"
trap 'rm -f "$dump_file"' EXIT

export PGPASSWORD="$TARGET_PASSWORD"

attempt=0
until psql -h "$TARGET_HOST" -p "$TARGET_PORT" -U "$TARGET_USER" -d postgres -Atc 'select 1' >/dev/null 2>&1; do
  attempt=$((attempt + 1))
  if [ "$attempt" -ge 30 ]; then
    echo "Target database is not ready: $TARGET_HOST:$TARGET_PORT" >&2
    exit 1
  fi
  sleep 1
done

if [ "$FORCE_SYNC" != "1" ]; then
  has_user_table="$(psql -h "$TARGET_HOST" -p "$TARGET_PORT" -U "$TARGET_USER" -d "$TARGET_DB" -Atc "select to_regclass('public.\"user\"') is not null" 2>/dev/null || true)"
  if [ "$has_user_table" = "t" ]; then
    user_count="$(psql -h "$TARGET_HOST" -p "$TARGET_PORT" -U "$TARGET_USER" -d "$TARGET_DB" -Atc 'select count(*) from "user"' 2>/dev/null || echo 0)"
    if [ "${user_count:-0}" -gt 0 ]; then
      echo "Target database already has data; skipping sync."
      exit 0
    fi
  fi
fi

echo "Dumping $SOURCE_DB from $SOURCE_HOST:$SOURCE_PORT"
export PGPASSWORD="$SOURCE_PASSWORD"
pg_dump -h "$SOURCE_HOST" -p "$SOURCE_PORT" -U "$SOURCE_USER" -Fc "$SOURCE_DB" > "$dump_file"

echo "Replacing $TARGET_DB on $TARGET_HOST:$TARGET_PORT"
export PGPASSWORD="$TARGET_PASSWORD"
dropdb -h "$TARGET_HOST" -p "$TARGET_PORT" -U "$TARGET_USER" --force --if-exists "$TARGET_DB"
createdb -h "$TARGET_HOST" -p "$TARGET_PORT" -U "$TARGET_USER" -O "$TARGET_USER" "$TARGET_DB"
pg_restore -h "$TARGET_HOST" -p "$TARGET_PORT" -U "$TARGET_USER" -d "$TARGET_DB" \
  --no-owner --no-acl < "$dump_file"

echo "Sync complete."

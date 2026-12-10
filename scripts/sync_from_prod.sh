#!/usr/bin/env bash
# One-way snapshot sync: production Weekmenu DB -> weekmenu-test DB.
#
# Uses pg_dump/pg_restore inside the running Postgres containers, so it never
# reads either project's .env file (including the database password). Production
# is only read from; the test database is replaced with the snapshot.
#
# Test-created data is lost when this runs. The test app is stopped during the
# restore and started again afterwards.
#
# Usage:
#   scripts/sync_from_prod.sh          # asks for confirmation
#   scripts/sync_from_prod.sh --yes    # non-interactive (cron/systemd)
#
# Optional environment overrides:
#   SOURCE_PROJECT=weekmenu TARGET_PROJECT=weekmenu-test TMP_DIR=/tmp/opencode

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEST_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
COMPOSE_FILE="$TEST_DIR/docker-compose.yml"

SOURCE_PROJECT="${SOURCE_PROJECT:-weekmenu}"
TARGET_PROJECT="${TARGET_PROJECT:-weekmenu-test}"
TMP_DIR="${TMP_DIR:-/tmp/opencode}"

ASSUME_YES=0
APP_STOPPED=0
DUMP_FILE=""

usage() {
  sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'
}

for arg in "$@"; do
  case "$arg" in
    -y|--yes) ASSUME_YES=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $arg" >&2; usage >&2; exit 2 ;;
  esac
done

find_container() {
  local project="$1" service="$2"
  docker ps -q \
    --filter "label=com.docker.compose.project=$project" \
    --filter "label=com.docker.compose.service=$service" | head -n1
}

container_env() {
  local container="$1" name="$2" fallback="$3"
  docker exec "$container" sh -c "printf '%s' \"\${$name:-$fallback}\""
}

mkdir -p "$TMP_DIR"

# Prevent overlapping runs (e.g. a manual sync while a timer fires).
LOCK_FILE="$TMP_DIR/weekmenu-test-sync.lock"
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  echo "Another sync is already running (lock: $LOCK_FILE)." >&2
  exit 1
fi

SOURCE_CONTAINER="$(find_container "$SOURCE_PROJECT" postgres)"
TARGET_CONTAINER="$(find_container "$TARGET_PROJECT" postgres)"

if [[ -z "$SOURCE_CONTAINER" || -z "$TARGET_CONTAINER" ]]; then
  echo "Could not find both Postgres containers:" >&2
  echo "  source: project=$SOURCE_PROJECT service=postgres" >&2
  echo "  target: project=$TARGET_PROJECT service=postgres" >&2
  echo "Are both stacks running?" >&2
  exit 1
fi

if [[ "$SOURCE_CONTAINER" == "$TARGET_CONTAINER" ]]; then
  echo "Refusing to sync a database into itself." >&2
  exit 1
fi

SOURCE_USER="$(container_env "$SOURCE_CONTAINER" POSTGRES_USER weekmenu)"
SOURCE_DB="$(container_env "$SOURCE_CONTAINER" POSTGRES_DB weekmenu)"
TARGET_USER="$(container_env "$TARGET_CONTAINER" POSTGRES_USER weekmenu)"
TARGET_DB="$(container_env "$TARGET_CONTAINER" POSTGRES_DB weekmenu)"

echo "==> Source: $SOURCE_PROJECT/$SOURCE_DB -> target: $TARGET_PROJECT/$TARGET_DB"

if [[ "$ASSUME_YES" -eq 0 ]]; then
  if [[ ! -t 0 ]]; then
    echo "Refusing to replace the test DB non-interactively without --yes." >&2
    exit 1
  fi
  read -r -p "Replace $TARGET_PROJECT database '$TARGET_DB' with a snapshot of $SOURCE_PROJECT? [y/N] " reply
  [[ "$reply" =~ ^[Yy]$ ]] || { echo "Aborted."; exit 0; }
fi

DUMP_FILE="$(mktemp "$TMP_DIR/weekmenu-sync.XXXXXX.dump")"

cleanup() {
  local status=$?
  trap - EXIT
  rm -f "$DUMP_FILE"
  if [[ "$APP_STOPPED" -eq 1 ]]; then
    echo "==> Starting test app"
    docker compose -f "$COMPOSE_FILE" -p "$TARGET_PROJECT" start app >/dev/null || true
  fi
  exit "$status"
}
trap cleanup EXIT

echo "==> Dumping $SOURCE_PROJECT ($SOURCE_DB)"
docker exec "$SOURCE_CONTAINER" pg_dump -U "$SOURCE_USER" -Fc "$SOURCE_DB" > "$DUMP_FILE"

if [[ ! -s "$DUMP_FILE" ]]; then
  echo "Dump is empty; aborting." >&2
  exit 1
fi

echo "==> Stopping test app"
docker compose -f "$COMPOSE_FILE" -p "$TARGET_PROJECT" stop app
APP_STOPPED=1

echo "==> Replacing $TARGET_PROJECT database ($TARGET_DB)"
docker exec "$TARGET_CONTAINER" dropdb -U "$TARGET_USER" --force --if-exists "$TARGET_DB"
docker exec "$TARGET_CONTAINER" createdb -U "$TARGET_USER" -O "$TARGET_USER" "$TARGET_DB"

echo "==> Restoring snapshot"
docker exec -i "$TARGET_CONTAINER" pg_restore -U "$TARGET_USER" -d "$TARGET_DB" \
  --no-owner --no-acl < "$DUMP_FILE"

echo "==> Starting test app"
docker compose -f "$COMPOSE_FILE" -p "$TARGET_PROJECT" start app
APP_STOPPED=0

echo "Done. https://lewistrick.com/weekmenu-test/"

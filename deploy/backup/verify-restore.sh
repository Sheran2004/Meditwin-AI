#!/bin/sh
# Restore drill: restores the newest backup into a scratch database, checks it, and removes the scratch database.
# Run it monthly and after any change to backups. A backup you have never restored is only a hope.
set -eu
: "${PGHOST:?}" "${PGUSER:?}" "${PGPASSWORD:?}" "${BACKUP_PASSPHRASE:?}"
DIR="${BACKUP_DIR:-/backups}"
LATEST="$(ls -1t "$DIR"/db-*.dump.enc 2>/dev/null | head -1 || true)"
[ -n "$LATEST" ] || { echo "no backup found in $DIR"; exit 2; }
SCRATCH="restore_drill_$(date -u +%Y%m%d%H%M%S)"
MAINT="${MAINT_DB:-postgres}"
psql -d "$MAINT" -v ON_ERROR_STOP=1 -qc "CREATE DATABASE $SCRATCH"
cleanup() { psql -d "$MAINT" -qc "DROP DATABASE IF EXISTS $SCRATCH" >/dev/null 2>&1 || true; }
trap cleanup EXIT
"$(dirname "$0")/restore.sh" "$LATEST" "$SCRATCH"
TABLES="$(psql -d "$SCRATCH" -Atc "select count(*) from information_schema.tables where table_schema='public'")"
USERS="$(psql -d "$SCRATCH" -Atc "select count(*) from users")"
ORGS="$(psql -d "$SCRATCH" -Atc "select count(*) from organizations")"
REV="$(psql -d "$SCRATCH" -Atc "select version_num from alembic_version")"
[ "$TABLES" -ge 20 ] && [ "$ORGS" -ge 1 ] || { echo "DRILL FAILED: tables=$TABLES organisations=$ORGS"; exit 4; }
echo "DRILL OK: $(basename "$LATEST") -> $TABLES tables, $USERS users, $ORGS organisations, schema version $REV"

#!/bin/sh
# Restore a database backup into a database. Usage:
#   restore.sh /backups/db-YYYYmmdd-HHMMSS.dump.enc <target-database>
# The target must already exist (createdb) and should be empty. Never restore over a live database you still need.
set -eu
umask 077
: "${PGHOST:?}" "${PGUSER:?}" "${PGPASSWORD:?}" "${BACKUP_PASSPHRASE:?}"
[ $# -eq 2 ] || { echo "usage: $0 <db-backup.dump.enc> <target-database>"; exit 2; }
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:BACKUP_PASSPHRASE -in "$1" -out "$TMP/db.dump" || { echo "Could not decrypt: wrong passphrase or damaged file"; exit 3; }
pg_restore --no-owner --no-privileges --exit-on-error --dbname="$2" "$TMP/db.dump"
echo "restored $1 into $2"

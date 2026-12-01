#!/bin/sh
# Encrypted backup of the database and the uploaded files. Run by loop.sh, or by hand:
#   docker compose -f docker-compose.prod.yml exec backup /scripts/backup.sh
set -eu
umask 077
: "${PGHOST:?}" "${PGUSER:?}" "${PGPASSWORD:?}" "${PGDATABASE:?}" "${BACKUP_PASSPHRASE:?}"
DIR="${BACKUP_DIR:-/backups}"
FILES="${STORAGE_DIR:-/storage}"
STAMP="$(date -u +%Y%m%d-%H%M%S)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$DIR"

enc() { openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:BACKUP_PASSPHRASE "$@"; }

pg_dump --format=custom --no-owner --no-privileges --file="$TMP/db.dump" "$PGDATABASE"
enc -in "$TMP/db.dump" -out "$DIR/db-$STAMP.dump.enc"

if [ -d "$FILES" ]; then
  tar -C "$FILES" -czf "$TMP/files.tar.gz" .
  enc -in "$TMP/files.tar.gz" -out "$DIR/files-$STAMP.tar.gz.enc"
fi

( cd "$DIR" && sha256sum db-"$STAMP".dump.enc files-"$STAMP".tar.gz.enc 2>/dev/null > "sums-$STAMP.txt" || true )

if [ -n "${S3_BUCKET:-}" ]; then
  for f in "$DIR"/db-"$STAMP".dump.enc "$DIR"/files-"$STAMP".tar.gz.enc "$DIR"/sums-"$STAMP".txt; do
    [ -f "$f" ] || continue
    aws s3 cp "$f" "s3://$S3_BUCKET/${S3_PREFIX:-meditwin}/$(basename "$f")" --only-show-errors ${S3_ENDPOINT:+--endpoint-url "$S3_ENDPOINT"}
  done
  echo "uploaded to s3://$S3_BUCKET/${S3_PREFIX:-meditwin}/"
fi

find "$DIR" -type f -mtime +"${KEEP_DAYS:-14}" -delete
echo "backup $STAMP ok: $(ls -1 "$DIR" | grep -c "$STAMP") files, $(du -sh "$DIR" | cut -f1) kept locally"
[ -n "${BACKUP_PING_URL:-}" ] && wget -q -O /dev/null "$BACKUP_PING_URL" || true

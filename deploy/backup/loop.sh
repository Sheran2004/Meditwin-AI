#!/bin/sh
# Runs a backup now and then every BACKUP_INTERVAL_HOURS. A failed backup is logged and retried next round.
INTERVAL=$(( ${BACKUP_INTERVAL_HOURS:-24} * 3600 ))
while true; do
  /scripts/backup.sh || echo "BACKUP FAILED at $(date -u)" >&2
  sleep "$INTERVAL"
done

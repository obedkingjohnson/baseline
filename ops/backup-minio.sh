#!/bin/sh
# Object store backup: mirrors every MinIO bucket (uploads, reports, scripts)
# to /backups/minio every BACKUP_INTERVAL_HOURS. The mirror never removes
# objects, so an accidental delete in MinIO can be recovered; objects already
# expire in MinIO itself (13-month upload retention), so prune the copy
# offsite to match. Usage: backup-minio.sh [once]
set -eu
INTERVAL_H="${BACKUP_INTERVAL_HOURS:-24}"
D=/backups/minio
log() { echo "$(date -u +%FT%TZ) minio-backup: $*"; }
mkdir -p "$D"
until mc alias set src "http://${MINIO_HOST:-minio}:9000" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null 2>&1; do
  log "waiting for MinIO"; sleep 10
done
run() {
  # The MinIO image has no grep, sed or find; keep to mc and shell built-ins.
  mc mirror --quiet --overwrite --preserve src "$D" >/dev/null
  date -u +%s > "$D/.last_success"
  log "mirrored $(mc ls --recursive "$D" | wc -l) files (includes .last_success)"
}
if [ "${1:-}" = once ]; then run; exit 0; fi
while :; do
  # The MinIO image has no find(1): the last run is stored as epoch seconds.
  last=$(cat "$D/.last_success" 2>/dev/null || echo 0)
  if [ $(( $(date -u +%s) - last )) -ge $((INTERVAL_H * 3600)) ]; then
    run || log "MINIO BACKUP FAILED"
  fi
  sleep 300
done

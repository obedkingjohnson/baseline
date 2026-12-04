#!/bin/sh
# Database and object-store backups (NFR-7.3-3/4: RTO 4 h, RPO 15 min).
#
#   physical  pg_basebackup (tar, gzip, WAL included) every BACKUP_INTERVAL_HOURS.
#             With the continuous WAL archive this allows point-in-time
#             restore to any moment after the oldest kept base backup.
#   logical   pg_dump -Fc of each database and the role globals, same cadence.
#   retention BACKUP_RETENTION_DAYS (default 7; at least BACKUP_KEEP_MIN base
#             backups are always kept); archived WAL older than the oldest kept
#             base backup is removed with pg_archivecleanup. Expired backups
#             are pruned before each new backup as well as after it, so a
#             failed backup can no longer stop the clean-up.
#   disk      a new backup is skipped, with a log line, while less than
#             BACKUP_MIN_FREE_PCT (default 15) percent of the disk is free.
#
# Usage: backup.sh          run forever
#        backup.sh once     one backup now, then exit (for tests and ops)
set -eu
B=/backups
INTERVAL_H="${BACKUP_INTERVAL_HOURS:-24}"
KEEP_DAYS="${BACKUP_RETENTION_DAYS:-7}"
KEEP_MIN="${BACKUP_KEEP_MIN:-2}"
MIN_FREE_PCT="${BACKUP_MIN_FREE_PCT:-15}"
HOSTS="${BASELINE_DB_HOSTS:-timescaledb,timescaledb-replica}"
export PGPASSWORD="$POSTGRES_PASSWORD" PGUSER="${POSTGRES_USER:-baseline_admin}"
CONN="host=$HOSTS target_session_attrs=read-write connect_timeout=5"
umask 077
log() { echo "$(date -u +%FT%TZ) backup: $*"; }

run_backup() {
  ts=$(date -u +%Y%m%dT%H%M%SZ)
  work="$B/base/.$ts"; mkdir -p "$work" "$B/logical/$ts"
  log "physical backup $ts"
  pg_basebackup -d "$CONN dbname=postgres" -D "$work" -Ft -z -X stream --checkpoint=fast
  mv "$work" "$B/base/$ts"
  log "logical backup $ts"
  for db in "${POSTGRES_DB:-baseline_metadata}" "${METRICS_DB:-baseline_metrics}"; do
    pg_dump -d "$CONN dbname=$db" -Fc -f "$B/logical/$ts/$db.dump"
  done
  pg_dumpall -d "$CONN dbname=postgres" --globals-only -f "$B/logical/$ts/globals.sql"
  date -u +%FT%TZ > "$B/last_success"
  echo "$ts" > "$B/latest"
  prune
  log "done $ts ($(du -sh "$B/base/$ts" | cut -f1) physical)"
}

free_pct() {
  df -P "$B" | awk 'NR == 2 { printf "%d", $4 * 100 / $2 }'
}

prune() {
  # Leftovers of interrupted runs: hidden work folders and logical dumps
  # without a matching base backup, once they are a day old.
  find "$B/base" -mindepth 1 -maxdepth 1 -name '.*' -mmin +1440 -exec rm -rf {} + 2>/dev/null || true
  for d in $(ls -1 "$B/logical" 2>/dev/null); do
    if [ ! -d "$B/base/$d" ] && [ -n "$(find "$B/logical/$d" -maxdepth 0 -mmin +1440)" ]; then
      log "removing orphan logical backup $d"; rm -rf "$B/logical/$d"
    fi
  done
  kept=$(ls -1 "$B/base" | grep -v '^\.' | sort | wc -l)
  for d in $(ls -1 "$B/base" | grep -v '^\.' | sort); do
    [ "$kept" -le "$KEEP_MIN" ] && break
    if [ -n "$(find "$B/base/$d" -maxdepth 0 -mtime +"$KEEP_DAYS")" ]; then
      log "removing expired backup $d"; rm -rf "$B/base/$d" "$B/logical/$d"; kept=$((kept - 1))
    fi
  done
  oldest=$(ls -1 "$B/base" | grep -v '^\.' | sort | head -1)
  [ -n "$oldest" ] || return 0
  wal=$(tar -xzOf "$B/base/$oldest/base.tar.gz" backup_label 2>/dev/null \
        | sed -n 's/^START WAL LOCATION: .*(file \([0-9A-F]*\)).*/\1/p')
  [ -n "$wal" ] && pg_archivecleanup /wal-archive "$wal" && log "WAL archive trimmed before $wal"
  return 0
}

due() {
  [ -f "$B/last_success" ] || return 0
  [ -n "$(find "$B/last_success" -mmin +$((INTERVAL_H * 60)))" ]
}

guarded_backup() {
  prune || log "prune failed"
  pct=$(free_pct)
  if [ "${pct:-0}" -lt "$MIN_FREE_PCT" ]; then
    log "BACKUP SKIPPED: only ${pct}% of the disk is free (minimum ${MIN_FREE_PCT}%)"
    return 1
  fi
  run_backup
}

mkdir -p "$B/base" "$B/logical"
if [ "${1:-}" = once ]; then guarded_backup; exit 0; fi
until pg_isready -q -d "$CONN"; do log "waiting for database"; sleep 10; done
prune || log "prune failed"
while :; do
  if due; then guarded_backup || log "BACKUP FAILED"; fi
  sleep 300
done

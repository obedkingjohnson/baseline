#!/bin/sh
# Restore the database from a base backup plus archived WAL (RTO target 4 h).
#
#   scripts/restore-db.sh latest                         newest backup, replay all WAL
#   scripts/restore-db.sh 20261013T205113Z "2026-10-13 20:55:00+00"   point in time
#
# Stops the application and both database nodes, replaces the primary's data
# directory, replays WAL up to the target, promotes, re-clones the standby and
# starts everything again. DESTRUCTIVE for the current database contents.
set -eu
cd "$(dirname "$0")/.."
. scripts/baseline-compose.sh
NAME="${1:?usage: restore-db.sh <backup|latest> [target time]}"
TARGET="${2:-}"
if [ "$NAME" = latest ]; then
  NAME=$(dc run --rm --no-deps -T --entrypoint cat pg-backup /backups/latest | tr -d '\r\n')
fi
echo "restore: backup $NAME${TARGET:+, target $TARGET} (project $PROJECT)"
if [ "${BASELINE_RESTORE_YES:-}" != 1 ]; then
  printf 'This replaces the current database. Type RESTORE to continue: '
  read -r ok; [ "$ok" = RESTORE ] || { echo aborted; exit 1; }
fi
dc stop $APP_SERVICES pg-failover pg-backup timescaledb-replica timescaledb
dc run --rm --no-deps -T -e NAME="$NAME" -e TARGET="$TARGET" \
  -v "${PROJECT}_backups:/backups:ro" --entrypoint sh timescaledb -euc '
  b="/backups/base/$NAME"
  [ -f "$b/base.tar.gz" ] || { echo "restore: no backup $b" >&2; exit 1; }
  find "$PGDATA" -mindepth 1 -delete
  tar -xzf "$b/base.tar.gz" -C "$PGDATA"
  mkdir -p "$PGDATA/pg_wal"
  [ -f "$b/pg_wal.tar.gz" ] && tar -xzf "$b/pg_wal.tar.gz" -C "$PGDATA/pg_wal"
  rm -f "$PGDATA/standby.signal"
  touch "$PGDATA/recovery.signal"
  {
    echo "restore_command = '\''cp /wal-archive/%f %p'\''"
    echo "recovery_target_action = '\''promote'\''"
    echo "recovery_target_timeline = '\''latest'\''"
    [ -n "$TARGET" ] && echo "recovery_target_time = '\''$TARGET'\''"
  } >> "$PGDATA/postgresql.auto.conf"
  chown -R postgres:postgres "$PGDATA"; chmod 700 "$PGDATA"
  rm -f /failover/promoted
  echo "restore: data directory prepared"'
# The standby must be re-cloned from the restored primary.
dc rm -sf timescaledb-replica >/dev/null
docker volume rm -f "${PROJECT}_timescaledb_replica_data" >/dev/null
dc up -d timescaledb
primary_open() { [ "$(psql_on timescaledb 'select pg_is_in_recovery()')" = f ]; }
wait_for 600 "recovery to finish" primary_open
# Remove the recovery settings so a later restart does not repeat them.
psql_on timescaledb "ALTER SYSTEM RESET recovery_target_time" >/dev/null 2>&1 || true
dc up -d
echo "restore: complete; the standby is re-cloning in the background"

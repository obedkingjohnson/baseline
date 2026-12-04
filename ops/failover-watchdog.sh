#!/bin/sh
# Automatic database failover (NFR-7.3-5).
#
# Checks the primary every FAILOVER_CHECK_SECONDS. When it has been
# unreachable for FAILOVER_AFTER_SECONDS and the standby is healthy and still
# in recovery, it writes the fence file (which stops and blocks the old
# primary) and promotes the standby. The services connect with
# target_session_attrs=read-write over both hosts, so they move to the new
# primary on their next connection. It promotes at most once; scripts/failback.sh
# restores the normal layout.
set -u
P="${BASELINE_PRIMARY_HOST:-timescaledb}"
R="${BASELINE_REPLICA_HOST:-timescaledb-replica}"
EVERY="${FAILOVER_CHECK_SECONDS:-5}"
AFTER="${FAILOVER_AFTER_SECONDS:-30}"
FENCE=/failover/promoted
HEART=/tmp/watchdog.heartbeat
export PGPASSWORD="$POSTGRES_PASSWORD" PGUSER="${POSTGRES_USER:-baseline_admin}" PGDATABASE=postgres PGCONNECT_TIMEOUT=3
log() { echo "$(date -u +%FT%TZ) failover: $*"; }

ensure_role() {
  # Existing installs predate the replication role: create or update it.
  [ -n "${REPLICATION_PASSWORD:-}" ] || return 0
  psql -h "$P" -qAt -v ON_ERROR_STOP=1 -v pw="$REPLICATION_PASSWORD" >/dev/null <<'SQL'
SELECT format('CREATE ROLE replicator WITH LOGIN REPLICATION PASSWORD %L', :'pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'replicator') \gexec
SELECT format('ALTER ROLE replicator WITH LOGIN REPLICATION PASSWORD %L', :'pw') \gexec
SQL
}

in_recovery() { [ "$(psql -h "$1" -qAtc 'select pg_is_in_recovery()' 2>/dev/null)" = t ]; }

if [ ! -f "$FENCE" ]; then
  until pg_isready -q -h "$P"; do log "waiting for primary $P"; sleep "$EVERY"; done
  ensure_role && log "replication role ready" || log "could not ensure replication role"
fi

down=0
while :; do
  touch "$HEART"
  if [ -f "$FENCE" ]; then
    sleep "$EVERY"; continue
  fi
  if pg_isready -q -h "$P" && [ "$(psql -h "$P" -qAtc 'select 1' 2>/dev/null)" = 1 ]; then
    down=0
  else
    down=$((down + EVERY))
    log "primary $P not responding for ${down}s"
    if [ "$down" -ge "$AFTER" ]; then
      if pg_isready -q -h "$R" && in_recovery "$R"; then
        printf 'promoted %s at %s after primary %s was down %ss\nnode=%s\n' \
          "$R" "$(date -u +%FT%TZ)" "$P" "$down" "$R" > "$FENCE.tmp" && mv "$FENCE.tmp" "$FENCE"
        if psql -h "$R" -qAtc 'select pg_promote(true, 60)' | grep -q t; then
          log "PROMOTED $R to primary; $P is fenced"
        else
          log "promotion of $R FAILED; manual action needed"
        fi
      else
        log "standby $R not available for promotion"
      fi
    fi
  fi
  sleep "$EVERY"
done

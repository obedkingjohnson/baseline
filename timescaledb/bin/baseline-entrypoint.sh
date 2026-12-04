#!/bin/sh
# Entry point for both database nodes. BASELINE_PG_ROLE=primary (default) or replica.
#
# primary  Runs the stock TimescaleDB entrypoint. Refuses to start, and stops
#          itself if already running, once the failover watchdog has promoted
#          the standby (fence file /failover/promoted). This prevents two
#          writable primaries after a failover.
# replica  On an empty data directory, clones the primary with pg_basebackup
#          and starts as a streaming hot standby (standby.signal).
set -eu
ROLE="${BASELINE_PG_ROLE:-primary}"
PRIMARY_HOST="${BASELINE_PRIMARY_HOST:-timescaledb}"
FENCE=/failover/promoted
CONF=/etc/postgresql/postgresql.conf

mkdir -p /wal-archive /failover "$PGDATA"
chown postgres:postgres /wal-archive "$PGDATA"
chmod 700 "$PGDATA"
chmod 1777 /failover

ensure_hba() {
  # Existing data directories predate replication: add the line if missing.
  hba="$PGDATA/pg_hba.conf"
  if [ -f "$hba" ] && ! grep -q "^host replication all" "$hba"; then
    echo "host replication all all scram-sha-256" >> "$hba"
  fi
}

if [ "$ROLE" = primary ]; then
  if [ -f "$FENCE" ] && ! grep -q "^node=$(hostname)\$" "$FENCE"; then
    echo "postgres: FENCED. The standby was promoted ($(head -1 "$FENCE"))." >&2
    echo "postgres: this node must not accept writes. Run scripts/failback.sh to rebuild it." >&2
    exec sleep 2147483647
  fi
  ensure_hba
  # Fence watcher: if a promotion happens while this node is alive (for
  # example it hung and then recovered), stop it at once.
  (
    while sleep 2; do
      if [ -f "$FENCE" ] && ! grep -q "^node=$(hostname)\$" "$FENCE"; then
        echo "postgres: fence file appeared, stopping this primary" >&2
        gosu postgres pg_ctl -D "$PGDATA" stop -m immediate >/dev/null 2>&1 || true
        exit 0
      fi
    done
  ) &
  exec docker-entrypoint.sh postgres -c config_file="$CONF"
fi

# ---- replica ---------------------------------------------------------------
if [ ! -s "$PGDATA/PG_VERSION" ]; then
  echo "replica: cloning $PRIMARY_HOST with pg_basebackup"
  export PGPASSWORD="$REPLICATION_PASSWORD"
  until gosu postgres pg_isready -q -h "$PRIMARY_HOST" -t 3; do sleep 3; done
  clone() {
    # The slot may survive from an earlier standby, so retry without -C.
    find "$PGDATA" -mindepth 1 -delete
    gosu postgres pg_basebackup -h "$PRIMARY_HOST" -U replicator -D "$PGDATA" \
      -X stream -R -S baseline_replica -C --checkpoint=fast 2>/tmp/bb.err && return 0
    find "$PGDATA" -mindepth 1 -delete
    gosu postgres pg_basebackup -h "$PRIMARY_HOST" -U replicator -D "$PGDATA" \
      -X stream -R -S baseline_replica --checkpoint=fast 2>>/tmp/bb.err
  }
  n=0
  until clone; do
    n=$((n + 1)); echo "replica: base backup not ready yet (attempt $n), retrying" >&2
    tail -2 /tmp/bb.err >&2 || true
    sleep 5
  done
  unset PGPASSWORD
  echo "replica: clone complete"
fi
ensure_hba
exec gosu postgres postgres -c config_file="$CONF"

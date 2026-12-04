#!/bin/sh
# Return to the normal layout after an automatic failover.
#
# After pg-failover promotes timescaledb-replica, the old primary is fenced.
# This script: re-clones the old primary as a standby of the promoted node,
# stops the application briefly, switches the primary role back with no data
# loss (clean shutdown of the promoted node, then promotion), clears the
# fence and re-clones the standby. Expect a few minutes of downtime.
set -eu
cd "$(dirname "$0")/.."
. scripts/baseline-compose.sh
r_primary() { [ "$(psql_on timescaledb-replica 'select pg_is_in_recovery()')" = f ]; }
r_primary || { echo "failback: timescaledb-replica is not the primary; nothing to do" >&2; exit 1; }
echo "failback: 1/5 re-cloning timescaledb from timescaledb-replica"
dc stop pg-failover timescaledb
dc rm -f timescaledb >/dev/null
docker volume rm -f "${PROJECT}_timescaledb_data" >/dev/null
BASELINE_TIMESCALEDB_ROLE=replica BASELINE_TIMESCALEDB_UPSTREAM=timescaledb-replica dc up -d --no-deps timescaledb
streaming() { [ "$(psql_on timescaledb-replica "select count(*) from pg_stat_replication where state = 'streaming'")" -ge 1 ]; }
wait_for 900 "timescaledb to stream from the replica" streaming
echo "failback: 2/5 stopping the application"
dc stop $APP_SERVICES pg-backup
echo "failback: 3/5 clean shutdown of the promoted node (flushes all WAL to timescaledb)"
dc stop timescaledb-replica
echo "failback: 4/5 promoting timescaledb and clearing the fence"
psql_on timescaledb "select pg_promote(true, 60)" >/dev/null
dc run --rm --no-deps -T --entrypoint rm pg-failover -f /failover/promoted
dc up -d --no-deps timescaledb   # back to the primary role
echo "failback: 5/5 re-cloning the standby and starting everything"
dc rm -sf timescaledb-replica >/dev/null
docker volume rm -f "${PROJECT}_timescaledb_replica_data" >/dev/null
dc up -d
echo "failback: complete"

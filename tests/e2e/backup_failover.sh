#!/bin/sh
# End-to-end test of backups, point-in-time restore, automatic failover,
# fencing and failback. DESTRUCTIVE: run it only on a throwaway stack, e.g.
#   BASELINE_COMPOSE="docker compose -p baseline-e2e --env-file .env.e2e" sh tests/e2e/backup_failover.sh
set -eu
cd "$(dirname "$0")/../.."
. scripts/baseline-compose.sh
export BASELINE_COMPOSE BASELINE_RESTORE_YES=1
pass=0; fail=0
check() { if eval "$2"; then echo "PASS $1"; pass=$((pass + 1)); else echo "FAIL $1"; fail=$((fail + 1)); fi; }
sql() { dc exec -T "$1" sh -c 'psql -U "$POSTGRES_USER" -d baseline_metadata -qAtc "$0"' "$2"; }
app_sql() { # through the application's own multi-host connection string, as baseline_app
  dc exec -T core-service python -c '
import asyncio, os, sys
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
async def m():
    e = create_async_engine(os.environ["DATABASE_URL"])
    async with e.connect() as c:
        print((await c.execute(text(sys.argv[1]))).scalar())
    await e.dispose()
asyncio.run(m())' "$1"
}

echo "== backup and point-in-time restore"
sql timescaledb "create table if not exists baseline_probe(v text, at timestamptz default now())" >/dev/null
dc exec -T pg-backup /bin/sh /ops/backup.sh once >/dev/null 2>&1
check "base backup written" '[ -n "$(dc exec -T pg-backup cat /backups/latest)" ]'
sql timescaledb "insert into baseline_probe(v) values ('before')" >/dev/null
sleep 2; T=$(sql timescaledb "select now()"); sleep 2
sql timescaledb "insert into baseline_probe(v) values ('after')" >/dev/null
sql timescaledb "select pg_switch_wal()" >/dev/null; sleep 5
scripts/restore-db.sh latest "$T" >/tmp/baseline-restore.log 2>&1 || { tail -20 /tmp/baseline-restore.log; exit 1; }
check "PITR keeps rows before the target" '[ "$(sql timescaledb "select count(*) from baseline_probe where v = '\''before'\''")" = 1 ]'
check "PITR drops rows after the target" '[ "$(sql timescaledb "select count(*) from baseline_probe where v = '\''after'\''")" = 0 ]'
streaming() { [ "$(dc exec -T timescaledb sh -c 'psql -U "$POSTGRES_USER" -d postgres -qAtc "select count(*) from pg_stat_replication where state = '\''streaming'\''"')" -ge 1 ]; }
wait_for 300 "standby re-clone" streaming
check "standby streaming after restore" streaming
wait_for 180 "core-service" sh -c "$BASELINE_COMPOSE exec -T core-service python -c 'import urllib.request; urllib.request.urlopen(\"http://localhost:8002/health\")'"
check "application reads the restored database" '[ "$(app_sql "select pg_is_in_recovery()")" = False ]'

echo "== automatic failover"
sql timescaledb "insert into baseline_probe(v) values ('replicated')" >/dev/null; sleep 3
start=$(date +%s)
docker stop baseline-timescaledb >/dev/null
promoted() { [ "$(dc exec -T timescaledb-replica sh -c 'psql -U "$POSTGRES_USER" -d postgres -qAtc "select pg_is_in_recovery()"')" = f ]; }
wait_for 180 "promotion" promoted || true
took=$(( $(date +%s) - start ))
check "standby promoted automatically (${took}s)" promoted
check "fence file written" 'dc exec -T pg-failover test -f /failover/promoted'
check "committed data survived failover" '[ "$(sql timescaledb-replica "select count(*) from baseline_probe where v = '\''replicated'\''")" = 1 ]'
check "application writes go to the new primary" '[ "$(app_sql "select not pg_is_in_recovery() and inet_server_port() = 5432")" = True ]'
check "application can write" '[ "$(app_sql "select txid_current() > 0")" = True ]'
docker start baseline-timescaledb >/dev/null; sleep 15
check "old primary stays fenced (no connections)" '! dc exec -T timescaledb pg_isready -q'
check "old primary logs the fence" 'docker logs --tail 20 baseline-timescaledb 2>&1 | grep -q FENCED'

echo "== failback"
scripts/failback.sh >/tmp/baseline-failback.log 2>&1 || { tail -20 /tmp/baseline-failback.log; exit 1; }
primary_ok() { [ "$(dc exec -T timescaledb sh -c 'psql -U "$POSTGRES_USER" -d postgres -qAtc "select pg_is_in_recovery()"')" = f ]; }
check "timescaledb is primary again" primary_ok
wait_for 300 "standby re-clone after failback" streaming
check "standby streaming after failback" streaming
check "no data lost across failover and failback" '[ "$(sql timescaledb "select count(*) from baseline_probe")" = 2 ]'
check "fence cleared" '! dc exec -T pg-failover test -f /failover/promoted'
sql timescaledb "drop table baseline_probe" >/dev/null
echo "$pass passed, $fail failed"
[ "$fail" = 0 ]

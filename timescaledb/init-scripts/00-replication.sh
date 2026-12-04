#!/bin/sh
# First start only: replication role used by the standby and pg_basebackup.
set -eu
if [ -z "${REPLICATION_PASSWORD:-}" ]; then
  echo "REPLICATION_PASSWORD is not set; standby replication disabled" >&2
  exit 0
fi
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -v pw="$REPLICATION_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE replicator WITH LOGIN REPLICATION PASSWORD %L', :'pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'replicator') \gexec
SQL
grep -q "^host replication all" "$PGDATA/pg_hba.conf" \
  || echo "host replication all all scram-sha-256" >> "$PGDATA/pg_hba.conf"

# Sourced by the ops scripts. BASELINE_COMPOSE selects the stack, for example
#   BASELINE_COMPOSE="docker compose -p baseline-e2e --env-file .env.e2e" scripts/failback.sh
BASELINE_COMPOSE="${BASELINE_COMPOSE:-docker compose}"
dc() { $BASELINE_COMPOSE "$@"; }
PROJECT=$(dc config 2>/dev/null | sed -n 's/^name: //p' | head -1)
[ -n "$PROJECT" ] || { echo "cannot read the compose project name" >&2; exit 1; }
APP_SERVICES="auth-service core-service upload-service analytics-service alert-service report-service celery-worker celery-beat"
psql_on() { # psql_on <service> <sql>
  dc exec -T "$1" sh -c 'psql -U "$POSTGRES_USER" -d postgres -qAtc "$0"' "$2"
}
wait_for() { # wait_for <seconds> <description> <command...>
  t=$1; d=$2; shift 2; i=0
  until "$@" >/dev/null 2>&1; do
    i=$((i + 2)); [ $i -ge "$t" ] && { echo "timed out waiting for $d" >&2; return 1; }
    sleep 2
  done
}

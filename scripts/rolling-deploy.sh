#!/bin/sh
# Zero-downtime rolling deploy of the application services.
#
#   scripts/rolling-deploy.sh                  # all app services
#   scripts/rolling-deploy.sh auth-service     # just one
#   BASELINE_COMPOSE="docker compose -p baseline-e2e --env-file .env.e2e" scripts/rolling-deploy.sh
#
# For each HTTP service it starts a surge copy with the same network aliases,
# waits until it is healthy (Kong re-resolves DNS every 10 s and balances
# across both), recreates the real container on the new image, waits for it,
# then removes the surge copy. Celery containers are recreated in place: they
# only pull jobs from Redis, and unacknowledged jobs are redelivered.
# Migrations run first, so every schema change must be backward compatible
# with the running code (expand, deploy, then contract in a later release).
set -eu
cd "$(dirname "$0")/.."
. scripts/baseline-compose.sh

HTTP="auth-service core-service upload-service analytics-service alert-service report-service"
TARGETS="${*:-$APP_SERVICES}"
DNS_SETTLE="${DNS_SETTLE:-15}"

health() { docker inspect -f '{{.State.Health.Status}}' "$1" 2>/dev/null || echo missing; }
wait_healthy() { # wait_healthy <container>
  i=0
  while [ "$(health "$1")" != healthy ]; do
    i=$((i + 2))
    [ $i -ge 180 ] && { echo "$1 did not become healthy" >&2; return 1; }
    sleep 2
  done
}
cid() { dc ps -q "$1" | head -1; }

echo "== building images"
dc build $TARGETS
echo "== running migrations"
for m in $(dc config --services | grep -- '-migrate$'); do
  dc up --no-deps --exit-code-from "$m" "$m" >/dev/null
done

for s in $TARGETS; do
  case " $HTTP " in
    *" $s "*)
      surge="${PROJECT}-${s}-surge"
      echo "== $s: starting surge copy"
      docker rm -f "$surge" >/dev/null 2>&1 || true
      dc run -d --no-deps --use-aliases --name "$surge" "$s" >/dev/null
      wait_healthy "$surge"
      sleep "$DNS_SETTLE"
      echo "== $s: replacing"
      dc up -d --no-deps --force-recreate "$s" >/dev/null
      wait_healthy "$(cid "$s")"
      sleep "$DNS_SETTLE"
      docker stop -t 30 "$surge" >/dev/null && docker rm "$surge" >/dev/null
      ;;
    *)
      echo "== $s: recreating"
      dc up -d --no-deps --force-recreate "$s" >/dev/null
      ;;
  esac
done
echo "== done"
dc ps

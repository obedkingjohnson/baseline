#!/bin/bash
# Idempotent: sets the kibana_system password and creates least-privilege
# users for Filebeat (write baseline-logs-*) and Grafana (read-only).
set -euo pipefail
ES=http://elasticsearch:9200
AUTH=(-u "elastic:${ELASTIC_PASSWORD}")
J=(-H "Content-Type: application/json")

# Wait for a yellow cluster: the security index can answer 503 for a while
# after the node itself is up.
until curl -fsS "${AUTH[@]}" "$ES/_cluster/health?wait_for_status=yellow&timeout=5s" >/dev/null; do sleep 3; done

# Retry each call so a brief 503 during start-up does not fail the job.
es() { local n=0; until curl -fsS "$@" >/dev/null; do n=$((n+1)); [ "$n" -ge 20 ] && return 1; sleep 3; done; }

es "${AUTH[@]}" "${J[@]}" -X POST "$ES/_security/user/kibana_system/_password" \
  -d "{\"password\":\"${KIBANA_PASSWORD}\"}"

es "${AUTH[@]}" "${J[@]}" -X PUT "$ES/_security/role/baseline_logs_writer" -d '{
  "cluster": ["monitor", "read_ilm", "manage_ilm", "manage_index_templates", "read_pipeline"],
  "indices": [{"names": ["baseline-logs*"], "privileges": ["create_doc", "create_index", "view_index_metadata", "manage", "auto_configure"]}]
}'
es "${AUTH[@]}" "${J[@]}" -X PUT "$ES/_security/role/baseline_logs_reader" -d '{
  "indices": [{"names": ["baseline-logs*"], "privileges": ["read", "view_index_metadata"]}]
}'

es "${AUTH[@]}" "${J[@]}" -X PUT "$ES/_security/user/filebeat_writer" \
  -d "{\"password\":\"${FILEBEAT_PASSWORD}\",\"roles\":[\"baseline_logs_writer\"]}"
es "${AUTH[@]}" "${J[@]}" -X PUT "$ES/_security/user/grafana_reader" \
  -d "{\"password\":\"${GRAFANA_ES_PASSWORD}\",\"roles\":[\"baseline_logs_reader\"]}"

# Log retention: each day's baseline-logs-YYYY.MM.DD (a data stream with one
# backing index, or a plain index) is deleted LOG_RETENTION_DAYS after it was
# created; ILM removes the whole data stream with its last backing index.
# Filebeat attaches new indices to this policy through its index template
# (filebeat.yml); existing ones are attached here. Not fatal, so a cluster that is briefly read-only (disk flood stage)
# does not stop Kibana and Filebeat from starting.
DAYS="${LOG_RETENTION_DAYS:-14}"
case "$DAYS" in ''|*[!0-9]*) echo "elasticsearch-setup: LOG_RETENTION_DAYS must be a whole number" >&2; exit 1 ;; esac
es "${AUTH[@]}" "${J[@]}" -X PUT "$ES/_ilm/policy/baseline-logs-retention" -d "{
  \"policy\": {\"phases\": {\"hot\": {\"actions\": {}}, \"delete\": {\"min_age\": \"${DAYS}d\", \"actions\": {\"delete\": {}}}}}
}" || echo "elasticsearch-setup: WARNING could not create the log retention policy" >&2
curl -fsS "${AUTH[@]}" "${J[@]}" -X PUT "$ES/baseline-logs-*,.ds-baseline-logs-*/_settings?allow_no_indices=true&expand_wildcards=open,hidden" \
  -d '{"index.lifecycle.name": "baseline-logs-retention"}' >/dev/null \
  || echo "elasticsearch-setup: WARNING could not attach existing log indices to the retention policy" >&2

echo "elasticsearch-setup: users configured, log retention ${DAYS} days"

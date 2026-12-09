# Public API

The browser uses the same routes. A personal API key from Settings, Security exchanges for a short-lived access token:

```
POST /api/v1/auth/api-keys/token
X-API-Key: bl_key_...
```

Send `Authorization: Bearer <access token>` on the calls below. Clients only see their own rows.

## Live metrics

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/live/fleet` | Current status of each asset |
| GET | `/api/v1/live/assets/{id}?preset=1h&metric=cpu.used_pct` | Series. Presets: 15m, 1h, 6h, 24h, 7d, 30d. `from` and `to` are ISO timestamps |
| GET | `/api/v1/live/retention` | Raw and rollup retention, platform administrators |
| PUT | `/api/v1/live/retention` | Change retention |

## Dashboards

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/live/dashboards/templates` | Fleet, Linux, Windows, AIX/VIOS |
| GET | `/api/v1/live/dashboards` | Saved dashboards |
| POST | `/api/v1/live/dashboards` | Create, optionally from `template_key` |
| PUT | `/api/v1/live/dashboards/{id}` | Replace the document |
| POST | `/api/v1/live/dashboards/import` | Import a JSON document |
| DELETE | `/api/v1/live/dashboards/{id}` | Delete |

## Discovery, checks, logs

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/live/discovery` | Scan a network of at most 32 addresses |
| POST | `/api/v1/live/discovery/agent` | Record listeners an agent reported |
| POST | `/api/v1/live/discovery/{id}/approve` | Create the asset |
| POST | `/api/v1/live/checks` | Add a check |
| POST | `/api/v1/live/checks/{id}/run` | Run it now |
| GET | `/api/v1/live/logs?q=` | Search log lines |

## Metric alerts

| Method | Path | Purpose |
|---|---|---|
| GET, POST | `/api/v1/alerts/metric-rules` | List or create a rule |
| GET | `/api/v1/alerts/metric-states` | Firing and resolved history |
| POST | `/api/v1/alerts/metric-states/{id}/ack` | Acknowledge |
| POST | `/api/v1/alerts/metric-silences` | Silence a scope |

## Intelligence

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/live/intelligence/assets/{id}?metric=cpu.used_pct` | Anomalies, disk forecast, explanation |

## Grafana and OpenTelemetry

Prometheus-compatible reads, with the same bearer token:

```
GET /api/v1/prom/api/v1/query?query=cpu.used_pct
GET /api/v1/prom/api/v1/query_range?query=rate(cpu.used_pct[5m])
```

Remote write and OTLP are separate. They use `Authorization: Bearer $REMOTE_WRITE_TOKEN` and `X-Asset-Id`, not a user token.

```
POST /api/v1/live/write
POST /api/v1/live/otlp/v1/metrics
```

Agent collection stays on `/api/v1/collect` with `X-Asset-Credential` or `X-Enrolment-Token`.

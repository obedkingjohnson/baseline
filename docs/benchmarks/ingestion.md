# Ingestion benchmark

Run on 2026-10-13 on Obed Johnson's Mac (Apple Silicon, Docker Desktop), against the TimescaleDB test container, 50,000 readings across 50 assets and 5 metrics:

    python scripts/bench_ingest.py postgresql://USER:PW@127.0.0.1:55432/DB 50000

| Write path | Rows | Seconds | Rows per second |
|---|---:|---:|---:|
| one INSERT per row (before) | 50,000 | 67.71 | 738 |
| batched executemany, 1000 per chunk (now) | 50,000 | 0.82 | 61,251 |
| COPY (upper bound) | 50,000 | 0.11 | 445,733 |

Batching gives roughly an 83x improvement. COPY is faster still, but it cannot do `ON CONFLICT DO NOTHING`, which ingest relies on to make agent retries idempotent, so it is not used.

## Where the write path is used

Readings reach analytics-service through `POST /api/v1/health/internal/readings`. It is an internal route: callers authenticate with `X-Internal-Token`, and Kong blocks `/api/v1/internal` paths, so agents and browsers cannot call it directly. Today upload-service calls it after it parses an upload (`services/upload-service/app/services/metrics_bridge.py`).

Both modes below use the batched write measured above (`services/analytics-service/app/services/ingest.py`, `CHUNK = 1000` rows per round trip).

## Queued mode

The route takes `mode=sync` (the default) or `mode=queue`.

- `mode=sync` writes the readings before it answers `{"stored": n}`.
- `mode=queue` pushes the batch onto the Redis list `ingest:readings` and answers 202 `{"queued": n}` at once. When the list already holds 1,000,000 batches (`MAX_QUEUE`, a constant in `ingest.py`), it answers 503 with `Retry-After: 5` instead, so producers back off rather than the database falling over.

A drainer in analytics-service empties the queue. It runs when `INGEST_QUEUE_ENABLED` is `true` (the default), pops up to 200 batches at a time, groups them by asset and writes them with the batched path. If a write fails, the batches go back on the front of the list in their original order and the drainer retries after two seconds. `INGEST_QUEUE_ENABLED` only controls the drainer; it does not change the default mode of the route.

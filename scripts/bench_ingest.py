#!/usr/bin/env python3
"""Metric ingestion benchmark.

Compares the old write path (one INSERT per reading) with the batched path
used by analytics-service now (prepared statement, executemany, chunks of
1000) on a real TimescaleDB, inside a scratch schema that is dropped
afterwards. Usage:

    python scripts/bench_ingest.py postgresql://user:pw@host:port/db [rows]

Use a throwaway database (for example the ``make test`` container).
"""

import asyncio
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

import asyncpg

SCHEMA = "bench_ingest"
SQL = (f"INSERT INTO {SCHEMA}.metric_readings (time, asset_id, metric_name, value, unit)"
       " VALUES ($1,$2,$3,$4,$5) ON CONFLICT DO NOTHING")


def rows(n: int, assets: int = 50):
    ids = [uuid.uuid4() for _ in range(assets)]
    t0 = datetime.now(timezone.utc)
    names = ("cpu", "memory", "disk", "network_in", "network_out")
    return [(t0 - timedelta(seconds=i // (assets * len(names))), ids[i % assets], names[(i // assets) % len(names)],
             float(i % 100), "%") for i in range(n)]


async def setup(c):
    await c.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE; CREATE SCHEMA {SCHEMA}")
    await c.execute(f"""CREATE TABLE {SCHEMA}.metric_readings (
        time timestamptz NOT NULL, asset_id uuid NOT NULL, metric_name varchar(32) NOT NULL,
        value double precision NOT NULL, unit text, PRIMARY KEY (time, asset_id, metric_name))""")
    try:
        await c.execute(f"SELECT create_hypertable('{SCHEMA}.metric_readings', 'time', chunk_time_interval => interval '1 day')")
    except Exception:
        pass  # plain PostgreSQL works too


async def run(url: str, n: int):
    c = await asyncpg.connect(url)
    results = []
    try:
        for label, fn in (("one INSERT per row (before)", per_row), ("batched executemany, 1000 per chunk (now)", batched),
                          ("COPY (upper bound)", copy)):
            await setup(c)
            data = rows(n)
            t = time.perf_counter()
            await fn(c, data)
            dt = time.perf_counter() - t
            got = await c.fetchval(f"SELECT count(*) FROM {SCHEMA}.metric_readings")
            results.append((label, n, dt, n / dt, got))
    finally:
        await c.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await c.close()
    return results


async def per_row(c, data):
    for r in data:
        async with c.transaction():
            await c.execute(SQL, *r)


async def batched(c, data):
    for i in range(0, len(data), 1000):
        async with c.transaction():
            await c.executemany(SQL, data[i:i + 1000])


async def copy(c, data):
    await c.copy_records_to_table("metric_readings", schema_name=SCHEMA, records=data,
                                  columns=["time", "asset_id", "metric_name", "value", "unit"])


def main():
    url = sys.argv[1]
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 50_000
    res = asyncio.run(run(url.replace("+asyncpg", ""), n))
    print(f"| Write path | Rows | Seconds | Rows per second |\n|---|---:|---:|---:|")
    for label, rows_, dt, rps, got in res:
        assert got == rows_, (label, got)
        print(f"| {label} | {rows_:,} | {dt:.2f} | {rps:,.0f} |")


if __name__ == "__main__":
    main()

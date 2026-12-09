"""Resolution and the live schema script stay safe to run twice."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from services.shared.live_schema import apply, choose_resolution, split_sql


class _Conn:
    def __init__(self):
        self.calls = []

    async def execute(self, statement, params=None):
        self.calls.append((str(statement), params))


def test_resolution_follows_the_range_and_steps_up_when_raw_data_is_gone():
    now = datetime(2026, 12, 9, tzinfo=timezone.utc)
    assert choose_resolution(now - timedelta(hours=1), now, now=now) == "raw"
    assert choose_resolution(now - timedelta(hours=12), now, now=now) == "5m"
    assert choose_resolution(now - timedelta(days=20), now, now=now) == "1h"
    assert choose_resolution(now - timedelta(days=30), now, now=now, requested="raw") == "5m"
    assert choose_resolution(now - timedelta(days=120), now, now=now, requested="5m") == "1h"
    assert choose_resolution(now - timedelta(minutes=15), now, now=now, requested="1h") == "1h"
    with pytest.raises(ValueError):
        choose_resolution(now, now, now=now)


def test_sql_splitter_keeps_function_bodies_together():
    parts = split_sql("SELECT 1;\nCREATE FUNCTION f() RETURNS int AS $$\nBEGIN\n RETURN 1;\nEND\n$$ LANGUAGE plpgsql;\nSELECT 2;")
    assert len(parts) == 3
    assert "RETURN 1;" in parts[1]
    tagged = split_sql("CREATE FUNCTION f() RETURNS int AS $fn$\nBEGIN\n RETURN 1;\nEND\n$fn$ LANGUAGE plpgsql;\nSELECT 2;")
    assert len(tagged) == 2
    assert "RETURN 1;" in tagged[0]
    assert parts[2] == "SELECT 2"


def test_apply_issues_hypertables_rollups_and_retention():
    conn = _Conn()
    asyncio.run(apply(conn, raw_days=14, rollup_5m_days=90, rollup_1h_days=395))
    joined = "\n".join(sql for sql, _params in conn.calls)
    assert "create_hypertable" in joined
    assert "live_samples_5m" in joined
    assert "live_samples_1h_v" in joined
    assert "baseline_set_live_retention" in joined
    params = [params for _sql, params in conn.calls if params]
    assert params[-1] == {"raw": 14, "five": 90, "hour": 395}

"""Seasonal anomalies, disk forecast, and the rule-based explanation."""

from datetime import datetime, timedelta, timezone

from app.services.intelligence import days_until_full, explain, find_anomalies


def test_anomaly_and_forecast_and_rules():
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    repeated = []
    for week in range(3):
        moment = start + timedelta(weeks=week)
        repeated.append((moment, 10.0))
    repeated.append((start + timedelta(weeks=3), 90.0))
    found = find_anomalies(repeated, sensitivity=1.0)
    assert found[-1]["value"] == 90.0
    growing = [(start + timedelta(days=index), 50 + index * 5) for index in range(5)]
    remaining = days_until_full(growing)
    assert remaining is not None and remaining > 0
    assert days_until_full([(start, 10.0), (start + timedelta(days=1), 9.0)]) is None
    text = explain("cpu.used_pct", value=95)
    assert text["source"] == "rules"
    assert "CPU" in text["text"]
    assert "95.0" in text["text"]

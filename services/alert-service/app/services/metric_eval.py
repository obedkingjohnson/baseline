"""Pure decisions for metric alert rules.

A threshold fires only after every sample in the duration window breaches.
A rate rule compares the change per minute across that window. An offline
rule fires when the agent has not checked in for the duration. An open
firing row suppresses a second notification for the same rule, asset and series.
"""

from __future__ import annotations

from datetime import datetime, timedelta

OPS = {
    "gt": lambda value, threshold: value > threshold,
    "gte": lambda value, threshold: value >= threshold,
    "lt": lambda value, threshold: value < threshold,
    "lte": lambda value, threshold: value <= threshold,
    "eq": lambda value, threshold: value == threshold,
}


def _window(points: list[tuple[datetime, float]], duration: int, now: datetime):
    start = now - timedelta(seconds=max(duration, 0))
    return [point for point in points if start <= point[0] <= now]


def threshold_breach(points, operator: str, threshold: float, duration: int, now: datetime) -> tuple[bool, float | None]:
    op = OPS.get(operator)
    if op is None or threshold is None:
        return False, None
    in_window = _window(points, duration, now)
    if not in_window:
        return False, points[-1][1] if points else None
    last = in_window[-1][1]
    if any(not op(value, threshold) for _time, value in in_window):
        return False, last
    if duration <= 0:
        return True, last
    started = now - timedelta(seconds=duration)
    slack = timedelta(seconds=max(duration * 0.05, 20))
    if in_window[0][0] > started + slack:
        return False, last
    return True, last


def rate_breach(points, operator: str, threshold: float, duration: int, now: datetime) -> tuple[bool, float | None]:
    op = OPS.get(operator)
    if op is None or threshold is None:
        return False, None
    in_window = _window(points, duration, now)
    if len(in_window) < 2:
        return False, in_window[-1][1] if in_window else None
    minutes = (in_window[-1][0] - in_window[0][0]).total_seconds() / 60
    if minutes <= 0:
        return False, in_window[-1][1]
    rate = (in_window[-1][1] - in_window[0][1]) / minutes
    return op(rate, threshold), rate


def offline_breach(last_seen: datetime | None, duration: int, now: datetime) -> tuple[bool, float | None]:
    if last_seen is None:
        return True, None
    if last_seen.tzinfo is None and now.tzinfo is not None:
        last_seen = last_seen.replace(tzinfo=now.tzinfo)
    age = (now - last_seen).total_seconds()
    return age >= max(duration, 0), age


def is_silenced(rule_id, asset_id, client_id, silences, now: datetime) -> bool:
    for silence in silences:
        if silence["starts_at"] > now or silence["ends_at"] <= now:
            continue
        if silence.get("rule_id") and str(silence["rule_id"]) != str(rule_id):
            continue
        if silence.get("asset_id") and str(silence["asset_id"]) != str(asset_id):
            continue
        if silence.get("client_id") and str(silence["client_id"]) != str(client_id):
            continue
        return True
    return False


def decide(kind: str, *, points, operator: str, threshold, duration: int, now: datetime,
           last_seen: datetime | None, firing: bool) -> tuple[str, float | None]:
    if kind == "offline":
        breach, value = offline_breach(last_seen, duration, now)
    elif kind == "rate":
        breach, value = rate_breach(points, operator, threshold, duration, now)
    else:
        breach, value = threshold_breach(points, operator, threshold, duration, now)
    if breach and not firing:
        return "fire", value
    if not breach and firing:
        return "resolve", value
    return "noop", value

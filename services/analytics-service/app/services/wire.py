"""Prometheus remote write, OTLP JSON, and a small PromQL subset.

Remote write is snappy-compressed protobuf. The decoder is the block format
Prometheus sends, and only the fields Baseline stores: labels and samples.
"""

from __future__ import annotations

import json
import math
import struct
from datetime import datetime, timedelta, timezone


def _uvarint(buf: bytes, index: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while index < len(buf):
        byte = buf[index]
        index += 1
        value |= (byte & 0x7F) << shift
        if byte < 128:
            return value, index
        shift += 7
        if shift > 70:
            raise ValueError("The snappy length is not valid.")
    raise ValueError("The payload ended inside a length.")


def snappy_decompress(data: bytes) -> bytes:
    """Decompress a raw snappy block (not the framed stream)."""
    if not data:
        raise ValueError("The compressed payload is empty.")
    length, index = _uvarint(data, 0)
    if length > 8_000_000:
        raise ValueError("The uncompressed payload is too large.")
    out = bytearray()
    while index < len(data):
        tag = data[index]
        index += 1
        kind = tag & 3
        if kind == 0:
            size = tag >> 2
            if size < 60:
                literal = size + 1
            else:
                extra = size - 59
                if index + extra > len(data):
                    raise ValueError("The literal length is truncated.")
                literal = int.from_bytes(data[index:index + extra], "little") + 1
                index += extra
            if index + literal > len(data):
                raise ValueError("The literal is truncated.")
            out += data[index:index + literal]
            index += literal
        else:
            if kind == 1:
                if index >= len(data):
                    raise ValueError("The copy is truncated.")
                length_copy = ((tag >> 2) & 7) + 4
                offset = ((tag & 0xE0) << 3) | data[index]
                index += 1
            elif kind == 2:
                if index + 2 > len(data):
                    raise ValueError("The copy is truncated.")
                length_copy = (tag >> 2) + 1
                offset = int.from_bytes(data[index:index + 2], "little")
                index += 2
            else:
                if index + 4 > len(data):
                    raise ValueError("The copy is truncated.")
                length_copy = (tag >> 2) + 1
                offset = int.from_bytes(data[index:index + 4], "little")
                index += 4
            if offset == 0 or offset > len(out):
                raise ValueError("The copy offset is not valid.")
            for _ in range(length_copy):
                out.append(out[-offset])
    if len(out) != length:
        raise ValueError("The uncompressed length does not match.")
    return bytes(out)


def snappy_compress(data: bytes) -> bytes:
    """Literal-only block. Enough to round-trip and to accept our own tests."""
    header = bytearray()
    length = len(data)
    while True:
        header.append((length & 0x7F) | (0x80 if length > 127 else 0))
        length >>= 7
        if length == 0:
            break
    body = bytearray()
    offset = 0
    while offset < len(data):
        chunk = data[offset:offset + 65536]
        size = len(chunk) - 1
        if size < 60:
            body.append(size << 2)
        else:
            extra = size.to_bytes(2, "little")
            body.append(61 << 2)
            body += extra
        body += chunk
        offset += len(chunk)
    return bytes(header + body)


def _varint(buf: bytes, index: int) -> tuple[int, int]:
    return _uvarint(buf, index)


def protobuf_fields(payload: bytes) -> list[tuple[int, int, bytes | int]]:
    """Return (field number, wire type, value) for one protobuf message."""
    fields = []
    index = 0
    while index < len(payload):
        key, index = _varint(payload, index)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, index = _varint(payload, index)
        elif wire == 1:
            value = payload[index:index + 8]
            index += 8
        elif wire == 2:
            size, index = _varint(payload, index)
            value = payload[index:index + size]
            index += size
        elif wire == 5:
            value = payload[index:index + 4]
            index += 4
        else:
            raise ValueError("The protobuf wire type is not supported.")
        fields.append((number, wire, value))
    return fields


def decode_remote_write(payload: bytes) -> list[dict]:
    """Samples from a WriteRequest. Each item is name, labels, time, value."""
    samples = []
    for number, _wire, value in protobuf_fields(payload):
        if number != 1 or not isinstance(value, (bytes, bytearray)):
            continue
        labels: dict[str, str] = {}
        points: list[tuple[datetime, float]] = []
        for field, wire, inner in protobuf_fields(value):
            if field == 1 and isinstance(inner, (bytes, bytearray)):
                name = ""
                text = ""
                for part, _part_wire, raw in protobuf_fields(inner):
                    if isinstance(raw, (bytes, bytearray)):
                        decoded = raw.decode("utf-8", errors="replace")
                        if part == 1:
                            name = decoded
                        elif part == 2:
                            text = decoded
                if name:
                    labels[name] = text
            elif field == 2 and isinstance(inner, (bytes, bytearray)):
                instant = None
                number_value = None
                for part, part_wire, raw in protobuf_fields(inner):
                    if part == 1 and part_wire == 1 and isinstance(raw, (bytes, bytearray)) and len(raw) == 8:
                        number_value = struct.unpack("<d", raw)[0]
                    elif part == 2 and isinstance(raw, int):
                        instant = datetime.fromtimestamp(raw / 1000, tz=timezone.utc)
                if instant is not None and number_value is not None and math.isfinite(number_value):
                    points.append((instant, number_value))
        metric = labels.get("__name__", "remote.sample")
        for instant, number_value in points:
            samples.append({"name": metric[:128], "labels": {k: v for k, v in labels.items() if k != "__name__"},
                            "time": instant, "value": number_value})
    return samples


def decode_otlp_json(payload: bytes) -> list[dict]:
    """OTLP/HTTP JSON metrics into the same sample shape as remote write."""
    try:
        document = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("The OTLP body is not JSON.") from exc
    samples = []
    for resource in document.get("resourceMetrics") or []:
        attributes = _attrs((resource.get("resource") or {}).get("attributes"))
        for scope in resource.get("scopeMetrics") or []:
            for metric in scope.get("metrics") or []:
                name = str(metric.get("name") or "otlp.metric")[:128]
                data = metric.get("gauge") or metric.get("sum") or {}
                for point in data.get("dataPoints") or []:
                    value = point.get("asDouble", point.get("asInt"))
                    if value is None:
                        continue
                    nanos = int(point.get("timeUnixNano") or 0)
                    instant = datetime.fromtimestamp(nanos / 1_000_000_000, tz=timezone.utc) if nanos else datetime.now(timezone.utc)
                    labels = {**attributes, **_attrs(point.get("attributes"))}
                    samples.append({"name": name, "labels": labels, "time": instant, "value": float(value)})
    return samples


def _attrs(items) -> dict[str, str]:
    found = {}
    for item in items or []:
        key = str(item.get("key") or "")
        value = item.get("value") or {}
        text = value.get("stringValue")
        if key and text is not None:
            found[key[:64]] = str(text)[:120]
    return found


def series_key(labels: dict) -> str:
    parts = [f"{key}={labels[key]}" for key in sorted(labels) if labels[key] not in (None, "")]
    text = ",".join(parts)
    if len(text) <= 160:
        return text
    import hashlib
    return "h:" + hashlib.sha256(text.encode()).hexdigest()[:32]


def parse_promql(expression: str) -> dict:
    """A subset Grafana uses for a simple graph: a selector, optionally wrapped in rate or avg_over_time."""
    text = (expression or "").strip()
    window = None
    func = None
    if text.startswith("rate(") or text.startswith("avg_over_time("):
        func = "rate" if text.startswith("rate(") else "avg_over_time"
        inner = text[text.find("(") + 1:text.rfind(")")]
        if "[" not in inner:
            raise ValueError("The range function needs a window such as [5m].")
        selector, _, span = inner.partition("[")
        window = _window_seconds(span.rstrip("]"))
        text = selector.strip()
    else:
        selector = text
    if "{" in selector:
        name, _, matcher = selector.partition("{")
        labels = _matchers(matcher.rstrip("}"))
    else:
        name, labels = selector, {}
    name = name.strip()
    if not name:
        raise ValueError("The query needs a metric name.")
    return {"name": name, "labels": labels, "func": func, "window": window}


def _matchers(text: str) -> dict[str, str]:
    found = {}
    for part in text.split(","):
        if "=" not in part:
            continue
        key, _, value = part.partition("=")
        found[key.strip()] = value.strip().strip('"').strip("'")
    return found


def _window_seconds(text: str) -> int:
    text = text.strip()
    unit = text[-1:]
    try:
        number = int(text[:-1] or "0")
    except ValueError as exc:
        raise ValueError("The range window is not a duration.") from exc
    scale = {"s": 1, "m": 60, "h": 3600, "d": 86400}.get(unit)
    if not scale:
        raise ValueError("The range window is not a duration.")
    return number * scale


def apply_promql(parsed: dict, points: list[tuple[datetime, float]], end: datetime) -> list[tuple[datetime, float]]:
    """Reduce raw points the way the small function set expects."""
    if not parsed.get("func"):
        return points
    window = timedelta(seconds=parsed["window"] or 60)
    start = end - window
    inside = [(instant, value) for instant, value in points if start <= instant <= end]
    if parsed["func"] == "avg_over_time" and inside:
        average = sum(value for _instant, value in inside) / len(inside)
        return [(end, average)]
    if parsed["func"] == "rate" and len(inside) >= 2:
        seconds = (inside[-1][0] - inside[0][0]).total_seconds()
        if seconds > 0:
            return [(end, (inside[-1][1] - inside[0][1]) / seconds)]
    return []

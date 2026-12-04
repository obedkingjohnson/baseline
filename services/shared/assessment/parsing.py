"""Small parsers shared by the rulebook checks.

Command output is kept as text. These helpers pull the labels the rulebook
names. They accept the abbreviated sample blocks as well as ordinary AIX output.
"""
from __future__ import annotations

import re
from typing import Iterable


_UNIT = {"K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4}


def tunable_number(value: object) -> float | None:
    """An AIX tunable token. ``16K`` is 16384 and ``1M`` is 1048576.

    ``8E-1`` and ``32K-1`` are range limits, not current values, and stay unset.
    """
    if value is None:
        return None
    text = str(value).strip().strip('"').replace(",", "")
    match = re.fullmatch(r"(-?\d+(?:\.\d+)?)([KMGT])?", text, re.I)
    if not match:
        return None
    return float(match.group(1)) * _UNIT.get((match.group(2) or "").upper(), 1)


def num(value: object) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "").replace("%", "").replace("–", "-")
    if not text or text in {"-", "UNKNOWN"}:
        return None
    try:
        return float(text)
    except ValueError:
        match = re.match(r"(-?\d+(?:\.\d+)?)\b", text)
        return float(match.group(1)) if match else None


def ints_in(text: str) -> list[int]:
    return [int(n.replace(",", "")) for n in re.findall(r"-?\d[\d,]*", text)]


def colon_map(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        if key:
            out[key.lower()] = value.strip()
    return out


def lsattr_map(text: str) -> dict[str, str]:
    """First two columns of lsattr -El: name and value."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and re.match(r"^[A-Za-z_][\w.]*$", parts[0]):
            out[parts[0]] = parts[1]
    return out


def labeled(text: str, label: str) -> str | None:
    match = re.search(rf"{re.escape(label)}\s*[:=]\s*(\S+)", text, re.I)
    if match:
        return match.group(1)
    match = re.search(rf"{re.escape(label)}\s+(\S+)", text, re.I)
    return match.group(1) if match else None


def generation(text: str) -> int | None:
    match = re.search(r"POWER\s*[_ ]?\s*(\d+)", text, re.I)
    return int(match.group(1)) if match else None


def blankish(text: str) -> bool:
    body = "\n".join(
        line for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#####") and line.strip() != "(no output)"
    )
    return not body.strip()


def table_rows(text: str, header_pred) -> list[list[str]]:
    """Numeric rows that follow a header line selected by header_pred."""
    lines = text.splitlines()
    header_at = None
    for i, line in enumerate(lines):
        if header_pred(line):
            header_at = i
            break
    if header_at is None:
        return []
    rows = []
    for line in lines[header_at + 1:]:
        if not line.strip() or "<-" in line and "AVG" in line:
            continue
        nums = re.findall(r"-?\d+(?:\.\d+)?", line)
        if len(nums) >= 4:
            rows.append(nums)
        elif rows:
            break
    return rows


def kv_numbers(text: str) -> dict[str, float]:
    """Pull 'name 1.5' and 'name=1.5' pairs. Later occurrences win."""
    out: dict[str, float] = {}
    for match in re.finditer(
        r"([A-Za-z%][A-Za-z0-9_%./+-]{0,40})\s*[=:]\s*(-?\d[\d,]*(?:\.\d+)?[KMGT]?)",
        text,
    ):
        value = tunable_number(match.group(2))
        if value is not None:
            out[match.group(1).lower()] = value
    for match in re.finditer(
        r"\b([A-Za-z%][A-Za-z0-9_%./+-]{0,40})\s+(-?\d[\d,]*(?:\.\d+)?[KMGT]?)",
        text,
    ):
        key = match.group(1).lower()
        value = tunable_number(match.group(2))
        if value is not None and key not in {"the", "a", "of"}:
            out.setdefault(key, value)
    return out


def grade_counter(value: float, moderate_from: int, critical_from: int) -> str:
    if value <= 0:
        return "Pass"
    if value >= critical_from:
        return "Critical"
    if value >= moderate_from:
        return "Moderate"
    return "Low"


def counter_band(value: float, moderate_from: int, critical_from: int) -> str:
    if value <= 0:
        return "0"
    if value >= critical_from:
        return f">= {critical_from}"
    if value >= moderate_from:
        return f"{moderate_from} - {critical_from - 1}"
    return f"1 - {moderate_from - 1}"


def mean(values: Iterable[float]) -> float:
    vals = list(values)
    return sum(vals) / len(vals) if vals else 0.0


_ERRPT_TYPE = {"PERM": "P", "TEMP": "T", "PEND": "P", "INFO": "I", "UNKN": "U", "PERF": "P"}
_ERRPT_CLASS = {
    "H": "H", "S": "S", "O": "O", "U": "U",
    "HARDWARE": "H", "SOFTWARE": "S", "OPERATOR": "O", "UNDETERMINED": "U",
}


def errpt_rows(text: str) -> list[tuple[str, str, str, str, str, str]]:
    """Summary lines and ``errpt -a`` detail blocks, as (id, timestamp, type, class, resource, description)."""
    rows: list[tuple[str, str, str, str, str, str]] = []
    for line in text.splitlines():
        match = re.match(r"\s*([0-9A-F]{8})\s+(\d{10})\s+([A-Z])\s+([A-Z])\s+(\S+)\s+(.*)", line.strip())
        if match:
            rows.append(match.groups())
    if rows:
        return rows
    blocks = re.split(r"\n(?=LABEL:)", text)
    for block in blocks:
        ident = re.search(r"Identifier:\s*([0-9A-F]{8})", block, re.I)
        if not ident:
            continue
        typ_raw = (re.search(r"Type:\s*(\S+)", block, re.I).group(1) if re.search(r"Type:\s*(\S+)", block, re.I) else "")
        cls_raw = (re.search(r"Class:\s*(\S+)", block, re.I).group(1) if re.search(r"Class:\s*(\S+)", block, re.I) else "")
        resource = re.search(r"Resource Name:\s*(\S+)", block, re.I)
        when = re.search(r"Date/Time:\s*(.+)", block, re.I)
        desc_match = re.search(r"Description\s*\n(.*)", block, re.I | re.S)
        desc = (desc_match.group(1).strip().splitlines()[0] if desc_match else "")
        typ = _ERRPT_TYPE.get(typ_raw.upper(), typ_raw[:1].upper())
        cls = _ERRPT_CLASS.get(cls_raw.upper(), cls_raw[:1].upper())
        if "PEND" in desc.upper() or typ_raw.upper() == "PEND":
            desc = f"PEND {desc}".strip()
        rows.append((ident.group(1), re.sub(r"\D", "", when.group(1) if when else "")[:10] or "0000000000", typ, cls, resource.group(1) if resource else "unknown", desc))
    return rows


def multipath_entries(text: str) -> list[tuple[str, str, str]]:
    """(state, disk, parent) from lspath, colon output, or an lsmpio table in any column order."""
    found: list[tuple[str, str, str]] = []
    for match in re.finditer(r"(Enabled|Failed|Missing|Disabled)\s*:\s*(hdisk\S+)\s*:\s*\d+\s*:\s*(\S+)", text, re.I):
        found.append((match.group(1), match.group(2), match.group(3)))
    if found:
        return found
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    header_at = None
    for i, line in enumerate(lines):
        cells = [c.lower() for c in re.split(r"\s{2,}|\t+|\s+", line.strip()) if c]
        if "status" in cells and any(name in cells for name in ("name", "device", "disk", "hdisk")):
            header_at = i
            break
    if header_at is not None:
        header = [c.lower() for c in re.split(r"\s+", lines[header_at].strip())]
        for line in lines[header_at + 1:]:
            parts = re.split(r"\s+", line.strip())
            if len(parts) < len(header):
                continue
            rec = dict(zip(header, parts))
            state = rec.get("status") or rec.get("state") or ""
            disk = rec.get("name") or rec.get("device") or rec.get("disk") or ""
            parent = rec.get("parent") or rec.get("adapter") or rec.get("connection") or ""
            if re.match(r"hdisk", disk, re.I) and state:
                found.append((state, disk, parent or "unknown"))
        if found:
            return found
    for line in lines:
        match = re.match(r"(Enabled|Failed|Missing|Disabled)\s+(hdisk\S+)\s+(\S+)", line.strip(), re.I)
        if match:
            found.append((match.group(1), match.group(2), match.group(3)))
    if found:
        return found
    disk = None
    for line in lines:
        named = re.match(r"(hdisk\S+)\s*$", line.strip())
        if named:
            disk = named.group(1)
            continue
        match = re.match(r"(Enabled|Failed|Missing|Disabled)\s+(\S+)", line.strip(), re.I)
        if match and disk:
            found.append((match.group(1), disk, match.group(2)))
    return found


def disks_with_no_paths(text: str) -> list[str]:
    """Disks the capture names as having no path records at all."""
    named = re.findall(r"(hdisk\d+)\s+paths?\s*[:=]\s*0\b", text, re.I)
    named += re.findall(r"(hdisk\d+)\s*\n\s*(?:no paths|none)\b", text, re.I)
    return named


def mpio_error_windows(text: str) -> dict[str, float] | None:
    """Last-10 / 60 / 24 / total counters. A header row may list them in any order."""
    def _peak(pattern: str) -> float | None:
        found = [num(raw) for raw in re.findall(pattern, text)]
        found = [value for value in found if value is not None]
        return max(found) if found else None

    windows = {
        "10": _peak(r"Last 10 Minutes:\s*(\d+)"),
        "60": _peak(r"Last 60 Minutes:\s*(\d+)"),
        "24": _peak(r"Last 24 Hours:\s*(\d+)"),
        "total": _peak(r"Total Errors:\s*(\d+)"),
    }
    if any(value is not None for value in windows.values()):
        return {key: value or 0 for key, value in windows.items()}
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if not re.search(r"10", line) or not re.search(r"minute|hour|total", line, re.I):
            continue
        labels = re.split(r"\s{2,}", line.strip())
        if len(labels) < 2 or i + 1 >= len(lines):
            continue
        values = re.findall(r"\d+", lines[i + 1])
        if len(values) < len(labels):
            continue
        mapped = {"10": 0.0, "60": 0.0, "24": 0.0, "total": 0.0}
        seen = False
        for label, raw in zip(labels, values):
            low = label.lower()
            if "10" in low and "minute" in low:
                mapped["10"] = float(raw)
                seen = True
            elif "60" in low:
                mapped["60"] = float(raw)
                seen = True
            elif "24" in low:
                mapped["24"] = float(raw)
                seen = True
            elif "total" in low:
                mapped["total"] = float(raw)
                seen = True
        if seen:
            return mapped
    return None


_IOSTAT_ALIAS = {
    "%tm_act": "tm", "tm_act": "tm", "%tm": "tm", "kbps": "kbps", "tps": "tps",
    "rps": "rps", "avgserv": "serv", "avg_serv": "serv", "serv": "serv", "avg": "serv",
    "maxserv": "maxserv", "max_serv": "maxserv", "max": "maxserv", "avgtime": "avgtime", "avg_time": "avgtime",
    "sqfull": "sqfull", "sq_full": "sqfull", "fail": "fail", "failures": "fail",
}


def _iostat_tokens(line: str) -> list[str]:
    raw = [tok for tok in re.split(r"\s+", line.strip()) if tok]
    tokens: list[str] = []
    index = 0
    while index < len(raw):
        if raw[index] == "%" and index + 1 < len(raw):
            tokens.append("%" + raw[index + 1])
            index += 2
            continue
        tokens.append(re.sub(r"[^a-z0-9%_]", "", raw[index].lower()))
        index += 1
    return [token for token in tokens if token]


def _iostat_header_map(line: str) -> dict[str, int]:
    tokens = _iostat_tokens(line)
    # "Disks:" is a stanza label. "Disk" is the name column the hdisk token replaces.
    label = 1 if tokens and tokens[0] == "disks" else 0
    disk_at = next((i for i, token in enumerate(tokens) if token in {"disk", "hdisk", "name"}), -1)
    mapped: dict[str, int] = {}
    for index, token in enumerate(tokens):
        key = _IOSTAT_ALIAS.get(token)
        if not key or key in mapped:
            continue
        if disk_at >= 0:
            mapped[key] = index - (disk_at + 1)
        else:
            mapped[key] = index - label
    return {key: index for key, index in mapped.items() if index >= 0}


def iostat_rows(text: str) -> list[list[float]]:
    """Eight condensed columns: tm, tps, rps, serv, maxserv, avgtime, sqfull, fail.

    Accepts the short sample line and a full ``iostat -DRTl`` report whose
    headers name the columns in any order, including the read/write and queue sections.
    """
    named = any(len(_iostat_header_map(line)) >= 2 for line in text.splitlines())
    extended = "xfer:" in text or re.search(r"(?m)^\s*(?:read|write|queue)\s*:", text) is not None
    if not named and not extended:
        condensed: list[list[float]] = []
        for line in text.splitlines():
            match = re.search(r"hdisk\d+\s+((?:-?\d+(?:\.\d+)?\s+){7,}\d+(?:\.\d+)?)", line)
            if not match:
                continue
            nums = [float(n) for n in match.group(1).split()]
            if len(nums) >= 8:
                condensed.append(nums[:8])
        return condensed
    disks: dict[str, dict[str, float]] = {}
    lines = text.splitlines()
    header: dict[str, int] | None = None
    section = ""
    pending_disk = ""
    pending_section = ""

    def _apply_extended(disk_name: str, kind: str, nums: list[float]) -> None:
        if not disk_name or not nums:
            return
        disk = disks.setdefault(disk_name, {})
        if kind == "xfer":
            disk["tm"] = nums[0]
            if len(nums) > 2:
                disk["tps"] = nums[2]
        elif kind == "read":
            disk["rps"] = nums[0]
            if len(nums) > 1:
                disk["serv"] = nums[1]
            if len(nums) > 3:
                disk["maxserv"] = nums[3]
            if len(nums) > 5:
                disk["fail"] = nums[5]
        elif kind == "queue":
            disk["avgtime"] = nums[0]
            if len(nums) > 5:
                disk["sqfull"] = nums[5]

    for line in lines:
        labeled = re.search(r"\b(xfer|read|write|queue)\s*:", line, re.I)
        disk_name = re.search(r"\b(hdisk\d+)\b", line)
        if disk_name and labeled:
            pending_disk = disk_name.group(1)
            pending_section = labeled.group(1).lower()
            nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", line[labeled.end():])]
            if nums:
                _apply_extended(pending_disk, pending_section, nums)
                pending_section = ""
            continue
        if labeled and pending_disk and "hdisk" not in line.lower():
            pending_section = labeled.group(1).lower()
            nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", line[labeled.end():])]
            if nums:
                _apply_extended(pending_disk, pending_section, nums)
                pending_section = ""
            continue
        if pending_disk and pending_section and "hdisk" not in line.lower() and re.match(r"\s*-?\d", line):
            nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", line)]
            _apply_extended(pending_disk, pending_section, nums)
            pending_section = ""
            continue
        if re.search(r"\bread\b", line, re.I) and "hdisk" not in line.lower() and re.search(r"\bwrite\b|\bavg\b", line, re.I):
            section = "read"
            header = None
            continue
        if re.search(r"\bqueue\b", line, re.I) and "hdisk" not in line.lower():
            section = "queue"
            header = None
            continue
        mapped = _iostat_header_map(line)
        if len(mapped) >= 2 and "hdisk" not in line.lower():
            header = mapped
            continue
        named = re.search(r"(hdisk\d+)", line)
        if not named:
            continue
        nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", line[named.end():])]
        disk = disks.setdefault(named.group(1), {})
        if header:
            for key, index in header.items():
                # A combined read/write header repeats avg/max/fail. The first avg is the read service time.
                if key in disk and key in {"serv", "maxserv", "fail"}:
                    continue
                if index < len(nums):
                    disk[key] = nums[index]
            continue
        if section == "read" and nums:
            disk.setdefault("rps", nums[0])
            if len(nums) > 1:
                disk.setdefault("serv", nums[1])
            if len(nums) > 3:
                disk.setdefault("maxserv", nums[3])
        elif section == "queue" and len(nums) >= 6:
            disk.setdefault("avgtime", nums[0])
            disk.setdefault("sqfull", nums[5])
        elif section == "" and len(nums) >= 3 and "tm" not in disk:
            # %tm_act Kbps tps on the first extended stanza, header already consumed above.
            pass
    rows = []
    for disk in disks.values():
        if "serv" not in disk and "sqfull" not in disk and "tm" not in disk:
            continue
        rows.append([
            disk.get("tm", 0.0), disk.get("tps", 0.0), disk.get("rps", 0.0), disk.get("serv", 0.0),
            disk.get("maxserv", 0.0), disk.get("avgtime", 0.0), disk.get("sqfull", 0.0), disk.get("fail", 0.0),
        ])
    return rows

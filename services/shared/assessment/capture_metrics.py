"""Performance metrics read straight from a raw AIX command capture.

A JSON collector archive carries ``categories.<key>.metrics`` with named,
unit-bearing values such as ``cpu_processor.idle_percent``. A raw capture
(Appendix A or aix-snapit) holds the same command output, so this module
reads those figures from the command sections and returns them in the same
shape. Every metric carries its value, unit and, where a band exists, the
warning and critical thresholds the Performance page shows as tiles.

Only values the capture really contains are returned. A missing command
leaves its metrics out instead of reporting zero.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from services.shared.assessment.parsing import mean, num
from services.shared.health_catalog import INVENTORY_METRICS
from services.shared.health_scoring import classify, metric_score, order_thresholds

# Stored on parsed_metrics so a backfill can find captures graded before this existed.
CAPTURE_METRICS_VERSION = 1

# Bands for metrics the health catalogue does not list. Catalogue metrics use
# the catalogue values below so a Thresholds tab default and this agree.
_BANDS: dict[str, tuple[float, float, str]] = {
    # key: (warning, critical, direction)
    "utilization_percent": (80, 90, "above"),
    "user_percent": (80, 90, "above"),
    "system_percent": (30, 50, "above"),
    "idle_percent": (20, 10, "below"),
    "wait_percent": (10, 20, "above"),
    "entitlement_consumption_percent": (85, 95, "above"),
    "hypervisor_percent": (10, 20, "above"),
    "memory_used_percent": (85, 95, "above"),
    "virtual_memory_percent": (90, 98, "above"),
    "paging_space_used_percent": (80, 90, "above"),
    "page_outs": (50, 100, "above"),
    "page_ins": (50, 100, "above"),
    "capacity_percent": (80, 90, "above"),
    "inode_used_percent": (80, 90, "above"),
    "max_disk_utilization_percent": (80, 95, "above"),
    "read_latency_ms": (15, 30, "above"),
    "write_latency_ms": (15, 30, "above"),
    "missing_physical_volumes": (1, 2, "above"),
    "stale_partitions": (1, 10, "above"),
    "failed_paths": (1, 2, "above"),
    "missing_paths": (1, 2, "above"),
    "fc_errors": (1, 10, "above"),
    "error_percent": (1, 5, "above"),
    "drop_percent": (1, 5, "above"),
    "failed_services": (1, 2, "above"),
    "boot_age_days": (180, 365, "above"),
    "failed_devices": (1, 2, "above"),
    "hardware_errors": (1, 3, "above"),
    "failed_compliance_checks": (1, 3, "above"),
    "security_findings": (1, 3, "above"),
}

# Figures that are evidence rather than pressure. They show as Informational.
_INFORMATIONAL = set(INVENTORY_METRICS) | {
    "run_queue", "context_switches", "entitled_capacity", "online_virtual_cpus",
    "physical_cpu_consumed", "free_memory_mb", "paging_space_total_mb", "filesystem_count",
    "volume_group_count", "fc_adapter_count", "interface_count", "active_subsystems",
    "device_count",
}

_UNITS = {
    "load_average_1m": "", "load_average_5m": "", "load_average_15m": "",
    "logical_cpu_count": "count", "run_queue": "threads", "context_switches": "per sec",
    "entitled_capacity": "cores", "online_virtual_cpus": "count", "physical_cpu_consumed": "cores",
    "total_memory_mb": "MB", "free_memory_mb": "MB", "paging_space_total_mb": "MB",
    "page_ins": "pages/s", "page_outs": "pages/s", "read_latency_ms": "ms", "write_latency_ms": "ms",
    "boot_age_days": "days", "uptime_days": "days", "aggregate_iops": "IO/s",
}


def _unit(key: str) -> str:
    if key in _UNITS:
        return _UNITS[key]
    if key.endswith("_percent"):
        return "%"
    if key.endswith(("_count", "_paths", "_volumes", "_partitions", "_errors", "_services",
                     "_devices", "_checks", "_findings", "_subsystems")):
        return "count"
    return ""


def _lines(text: str) -> list[str]:
    """Lines with leftover prompt marks removed (``# hdisk0 ...``)."""
    return [re.sub(r"^(?:[#>$] ?)+(?=\S)", "", line) for line in (text or "").splitlines()]


def _number(token: str) -> float | None:
    """A numeric column, including AIX ``1.2K`` / ``3.4M`` suffixes."""
    text = token.strip().replace(",", "")
    match = re.fullmatch(r"(-?\d+(?:\.\d+)?)([KMGT])?", text, re.I)
    if not match:
        return None
    factor = {"K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}.get((match.group(2) or "").upper(), 1)
    return float(match.group(1)) * factor


def _round(value: float, places: int = 2) -> float | int:
    rounded = round(float(value), places)
    return int(rounded) if rounded == int(rounded) else rounded


# ---------------------------------------------------------------------------
# Section readers
# ---------------------------------------------------------------------------

def _vmstat(text: str) -> dict[str, float]:
    """Averages of the vmstat interval rows (first row is since boot and is skipped)."""
    lines = [ln for ln in _lines(text) if ln.strip()]
    header_i = next((i for i, ln in enumerate(lines)
                     if re.search(r"\br\b", ln) and re.search(r"\bus\b", ln) and re.search(r"\bid\b", ln)
                     and not re.match(r"\s*\d", ln)), None)
    if header_i is None:
        return {}
    names: list[str] = []
    seen_sy = 0
    header = re.split(r"\s+", lines[header_i].strip())
    for item in header:
        if item == "sy":
            seen_sy += 1
            names.append("syscall" if seen_sy == 1 and "cs" in header else "sy")
        else:
            names.append(item)
    rows = []
    for ln in lines[header_i + 1:]:
        if not re.match(r"\s*\d", ln):
            continue
        # vmstat -t ends with an hh:mm:ss stamp that the hr/mi/se header names.
        tokens = [tok for tok in ln.split() if ":" not in tok]
        values = [_number(tok) for tok in tokens]
        stamp = 3 if names[-3:] == ["hr", "mi", "se"] and len(values) == len(names) - 3 else 0
        needed = len(names) - stamp
        if len(values) < needed - 1 or any(v is None for v in values[:needed - 1]):
            continue
        rows.append([v for v in values if v is not None])
    if not rows:
        return {}
    data = rows[1:] if len(rows) > 1 else rows
    out: dict[str, float] = {}
    for name in ("r", "b", "pi", "po", "cs", "us", "sy", "id", "wa", "ec", "pc"):
        if name not in names:
            continue
        idx = names.index(name)
        values = [r[idx] for r in data if len(r) > idx]
        if values:
            out[name] = mean(values)
    return out


def _lparstat_series(text: str) -> dict[str, float]:
    """Averages of the ``lparstat 5 12`` interval rows, keyed by header name."""
    lines = _lines(text)
    out: dict[str, list[float]] = {}
    header: list[str] | None = None
    for ln in lines:
        stripped = ln.strip()
        if "%user" in stripped and "%sys" in stripped:
            header = [h.lstrip("%") for h in stripped.split()]
            continue
        if header is None or not stripped or stripped.startswith("-"):
            continue
        tokens = stripped.split()
        values = [_number(tok) for tok in tokens]
        if len(values) != len(header) or any(v is None for v in values):
            header = None if not re.match(r"\s*-?\d", stripped) else header
            continue
        for name, value in zip(header, values):
            out.setdefault(name, []).append(float(value))
    return {name: mean(values) for name, values in out.items() if values}


def _lparstat_info(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for ln in _lines(text):
        if ":" not in ln:
            continue
        key, value = ln.split(":", 1)
        key = key.strip().lower()
        if key and key not in fields:
            fields[key] = value.strip()
    return fields


def _uptime(text: str) -> tuple[list[float], float | None]:
    loads: list[float] = []
    match = re.search(r"load averages?:\s*([\d.]+),?\s+([\d.]+),?\s+([\d.]+)", text or "")
    if match:
        loads = [float(match.group(i)) for i in (1, 2, 3)]
    days = 0.0
    found = False
    up = re.search(r"\bup\s+(.*?),\s*\d+\s+users?", text or "")
    span = up.group(1) if up else ""
    day = re.search(r"(\d+)\s+days?", span)
    if day:
        days += float(day.group(1))
        found = True
    clock = re.search(r"(\d+):(\d+)", span)
    if clock:
        days += (int(clock.group(1)) * 60 + int(clock.group(2))) / 1440
        found = True
    hrs = re.search(r"(\d+)\s+hrs?", span)
    if hrs:
        days += int(hrs.group(1)) / 24
        found = True
    mins = re.search(r"(\d+)\s+mins?", span)
    if mins:
        days += int(mins.group(1)) / 1440
        found = True
    return loads, (days if found else None)


def _svmon(text: str) -> dict[str, float]:
    match = re.search(r"^\s*memory\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", text or "", re.M)
    if not match:
        return {}
    size, inuse, free, _pin, virtual = (float(match.group(i)) for i in range(1, 6))
    return {"size": size, "inuse": inuse, "free": free, "virtual": virtual}


def _lsps(text: str) -> tuple[float | None, float | None]:
    match = re.search(r"Total Paging Space\s+Percent Used\s+([\d.]+)\s*(MB|GB)\s+(\d+(?:\.\d+)?)%", text or "", re.I)
    if match:
        total = float(match.group(1)) * (1024 if match.group(2).upper() == "GB" else 1)
        return total, float(match.group(3))
    total = used = 0.0
    for amount, unit, pct in re.findall(r"(\d+(?:\.\d+)?)(MB|GB)\s+(\d+(?:\.\d+)?)\s+yes", text or "", re.I):
        megabytes = float(amount) * (1024 if unit.upper() == "GB" else 1)
        total += megabytes
        used += megabytes * float(pct) / 100
    if total:
        return total, used / total * 100
    return None, None


def _df(text: str) -> tuple[list[float], list[float]]:
    """%Used and %Iused per mount point. ``df -tk`` and ``df -k`` both list a mount once."""
    used_by: dict[str, float] = {}
    inodes_by: dict[str, float] = {}
    lines = _lines(text)
    header: list[str] | None = None
    for ln in lines:
        if "Filesystem" in ln and "%Used" in ln:
            header = ln.split()
            continue
        if header is None:
            continue
        parts = ln.split()
        if len(parts) < 4 or not parts[0].startswith("/"):
            continue
        # "Mounted on" is two header words but one value.
        cols = header[:-1] if header[-1] == "on" else header
        if len(parts) != len(cols):
            continue
        row = dict(zip(cols, parts))
        mount = parts[-1]
        pct = num(row.get("%Used"))
        if pct is not None:
            used_by[mount] = pct
        ipct = num(row.get("%Iused"))
        if ipct is not None:
            inodes_by[mount] = ipct
    return list(used_by.values()), list(inodes_by.values())


def _iostat(text: str) -> dict[str, dict[str, list[float]]]:
    """Per-hdisk series from ``iostat -DRTl`` one-line-per-disk reports."""
    disks: dict[str, dict[str, list[float]]] = {}
    for ln in _lines(text):
        parts = ln.split()
        if not parts or not re.fullmatch(r"hdisk\d+", parts[0]):
            continue
        values = [_number(tok) for tok in parts[1:] if ":" not in tok]
        if len(values) < 23 or any(v is None for v in values[:23]):
            continue
        disk = disks.setdefault(parts[0], {"tm": [], "tps": [], "read": [], "write": []})
        disk["tm"].append(values[0])
        disk["tps"].append(values[2])
        disk["read"].append(values[6])
        disk["write"].append(values[12])
    return disks


def _entstat(text: str) -> dict[str, float]:
    totals = {"packets": 0.0, "errors": 0.0, "drops": 0.0}
    found = False
    for ln in _lines(text):
        for label, value in re.findall(r"(Packets|Transmit Errors|Receive Errors|Packets Dropped)\s*:\s*(\d+)", ln):
            found = True
            if label == "Packets":
                totals["packets"] += float(value)
            elif label == "Packets Dropped":
                totals["drops"] += float(value)
            else:
                totals["errors"] += float(value)
    return totals if found else {}


_FC_ERRORS = re.compile(
    r"^\s*(Error Frames|Dumped Frames|Link Failure Count|Loss of Sync Count|Loss of Signal|"
    r"Primitive Seq Protocol Error Count|Invalid Tx Word Count|Invalid CRC Count|"
    r"No DMA Resource Count|No Adapter Elements Count|No Command Resource Count)\s*:\s*(-?\d+)",
    re.I,
)


def _fcstat(text: str) -> tuple[int, float | None]:
    adapters = set(re.findall(r"STATISTICS REPORT:\s*(\S+)", text or "", re.I))
    total = 0.0
    counted = False
    for ln in _lines(text):
        match = _FC_ERRORS.match(ln)
        if not match:
            continue
        value = float(match.group(2))
        if value < 0:
            # -1 is "not supported" on a virtual FC client, not an error count.
            continue
        total += value
        counted = True
    return len(adapters), (total if counted else None)


def _lspath(text: str) -> dict[str, int]:
    counts = {"total": 0, "failed": 0, "missing": 0}
    for ln in _lines(text):
        match = re.match(r"\s*(Enabled|Disabled|Failed|Defined|Missing|Detected)\b[:\s]+(\S+)", ln)
        if not match:
            continue
        counts["total"] += 1
        state = match.group(1).lower()
        if state == "failed":
            counts["failed"] += 1
        elif state == "missing":
            counts["missing"] += 1
    return counts


# ---------------------------------------------------------------------------
# Assembly
# ---------------------------------------------------------------------------

def _metric(key: str, value: Any, *, warning: float | None = None, critical: float | None = None,
            direction: str | None = None, label: str | None = None) -> dict[str, Any]:
    """One schema-v2 metric with its built-in band, graded the way apply_thresholds grades it."""
    band = _BANDS.get(key)
    if warning is None and critical is None and band:
        warning, critical, direction = band
    record: dict[str, Any] = {
        "label": label or key.replace("_", " ").title(),
        "value": value,
        "unit": _unit(key),
        "source": "capture",
    }
    if warning is not None and critical is not None:
        record["threshold_warning"] = warning
        record["threshold_critical"] = critical
        record["threshold_direction"] = direction or "above"
        record["threshold_source"] = "collector"
    return grade_metric(key, record)


def grade_metric(key: str, record: dict[str, Any], configured: dict | None = None) -> dict[str, Any]:
    """Severity, score and tiles for one capture metric.

    ``configured`` is a Thresholds tab entry for this metric. It wins over the
    built-in band, the same precedence the JSON path uses.
    """
    cfg = configured or {}
    if key in _INFORMATIONAL and not cfg:
        for field in ("threshold_warning", "threshold_critical", "threshold_direction", "threshold_source", "score"):
            record.pop(field, None)
        record["severity"] = "informational"
        return record
    if cfg.get("enabled", True) is False:
        record["severity"] = "not_assessed"
        record.pop("score", None)
        return record
    warning = cfg.get("warning_threshold", record.get("threshold_warning"))
    critical = cfg.get("critical_threshold", record.get("threshold_critical"))
    low = cfg.get("low_threshold", record.get("threshold_low"))
    direction = cfg.get("direction", record.get("threshold_direction") or "above")
    direction = direction if direction in ("above", "below") else "above"
    value = record.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or warning is None or critical is None:
        record.setdefault("severity", "informational")
        return record
    warning, critical = order_thresholds(float(warning), float(critical), direction)
    low_value = float(low) if isinstance(low, (int, float)) and not isinstance(low, bool) else None
    record.update({
        "severity": classify(float(value), warning, critical, direction, low_value),
        "score": metric_score(float(value), warning, critical, direction),
        "threshold_warning": _round(warning),
        "threshold_critical": _round(critical),
        "threshold_low": low_value,
        "threshold_direction": direction,
        "threshold_source": cfg.get("origin") or record.get("threshold_source") or "collector",
    })
    return record


def _count_failing(checks: Iterable, ids: set[str] | None = None, prefix: str | None = None,
                   grades: frozenset[str] | None = None) -> tuple[int, bool]:
    """Issues at a failing grade in the matching collected checks, and whether any were collected."""
    failing = grades or frozenset({"Critical", "Moderate"})
    count = 0
    collected = False
    for check in checks:
        if ids is not None and check.check_id not in ids:
            continue
        if prefix is not None and not check.check_id.startswith(prefix):
            continue
        if not check.collected:
            continue
        collected = True
        count += sum(1 for item in check.issues if item.grade.value in failing)
    return count, collected


def extract_capture_metrics(sections: dict[str, str], checks: Iterable = (), fail_grades=None) -> dict[str, dict[str, dict]]:
    """``{category_key: {metric_key: metric}}`` for every figure the capture holds."""
    sections = sections or {}
    checks = list(checks or [])
    out: dict[str, dict[str, dict]] = {}

    def put(category: str, key: str, value: Any, **kwargs) -> None:
        if value is None:
            return
        if isinstance(value, float):
            value = _round(value)
        out.setdefault(category, {})[key] = _metric(key, value, **kwargs)

    info = _lparstat_info(sections.get("C30", ""))
    lpar = _lparstat_series(sections.get("C31", ""))
    vm = _vmstat(sections.get("C32", ""))
    lcpu_match = re.search(r"lcpu=(\d+)", "\n".join(sections.get(k, "") for k in ("C31", "C32", "C33", "C68")))
    lcpu = float(lcpu_match.group(1)) if lcpu_match else None

    # CPU / Processor. vmstat first, lparstat as the fallback for the split.
    user = vm.get("us", lpar.get("user"))
    system = vm.get("sy", lpar.get("sys"))
    wait = vm.get("wa", lpar.get("wait"))
    idle = vm.get("id", lpar.get("idle"))
    put("cpu_processor", "user_percent", user)
    put("cpu_processor", "system_percent", system)
    put("cpu_processor", "wait_percent", wait)
    put("cpu_processor", "idle_percent", idle)
    if user is not None and system is not None:
        put("cpu_processor", "utilization_percent", user + system)
    # uptime is filed under C09 (with who -b); older captures used C03.
    loads, boot_days = _uptime("\n".join(sections.get(k, "") for k in ("C09", "C03", "C01")))
    if loads:
        # A load average is only pressure relative to the logical CPUs.
        bands = {"warning": lcpu, "critical": lcpu * 2, "direction": "above"} if lcpu else {}
        put("cpu_processor", "load_average_1m", loads[0], **bands)
        put("cpu_processor", "load_average_5m", loads[1], **bands)
        put("cpu_processor", "load_average_15m", loads[2], **bands)
    put("cpu_processor", "logical_cpu_count", lcpu)
    put("cpu_processor", "run_queue", vm.get("r"))
    put("cpu_processor", "context_switches", vm.get("cs"))

    # Virtualization / LPAR.
    put("virtualization_vios_lpar", "entitlement_consumption_percent", lpar.get("entc", vm.get("ec")))
    put("virtualization_vios_lpar", "physical_cpu_consumed", lpar.get("physc", vm.get("pc")))
    put("virtualization_vios_lpar", "entitled_capacity", num(info.get("entitled capacity")))
    put("virtualization_vios_lpar", "online_virtual_cpus", num(info.get("online virtual cpus")))
    hyp = _lparstat_series(sections.get("C31", "").split("lparstat -h", 1)[-1]) if "hypv" in sections.get("C31", "") else {}
    put("virtualization_vios_lpar", "hypervisor_percent", hyp.get("hypv"))

    # Memory.
    svmon = _svmon(sections.get("C40", ""))
    online_mb = num((info.get("online memory") or "").replace("MB", ""))
    if svmon and svmon["size"]:
        put("memory", "memory_used_percent", svmon["inuse"] / svmon["size"] * 100)
        put("memory", "total_memory_mb", svmon["size"] * 4 / 1024)
        put("memory", "free_memory_mb", svmon["free"] * 4 / 1024)
    elif online_mb is not None:
        put("memory", "total_memory_mb", online_mb)

    # Paging / Swap.
    total_mb, used_pct = _lsps(sections.get("C41", ""))
    put("paging_swap", "paging_space_used_percent", used_pct)
    put("paging_swap", "paging_space_total_mb", total_mb)
    put("paging_swap", "page_ins", vm.get("pi"))
    put("paging_swap", "page_outs", vm.get("po"))

    # Filesystem.
    used, inodes = _df(sections.get("C13", ""))
    if used:
        put("filesystem", "capacity_percent", max(used))
        put("filesystem", "filesystem_count", len(used))
    if inodes:
        put("filesystem", "inode_used_percent", max(inodes))

    # Disk / Storage Performance.
    disks = _iostat(sections.get("C68", ""))
    if disks:
        put("disk_storage_performance", "read_latency_ms", max(mean(d["read"]) for d in disks.values()))
        put("disk_storage_performance", "write_latency_ms", max(mean(d["write"]) for d in disks.values()))
        put("disk_storage_performance", "max_disk_utilization_percent", max(mean(d["tm"]) for d in disks.values()))
        put("disk_storage_performance", "aggregate_iops", sum(mean(d["tps"]) for d in disks.values()))
        put("disk_storage_performance", "drive_count", len(disks))

    # LVM / Storage Configuration.
    lvm_text = "\n".join(sections.get(k, "") for k in ("C61", "C62"))
    if lvm_text.strip():
        groups = re.findall(r"VOLUME GROUP:\s*(\S+)", lvm_text)
        stale = [float(v) for v in re.findall(r"STALE PPs:\s*(\d+)", lvm_text)]
        missing = len(re.findall(r"^\s*hdisk\d+\s+(?:missing|removed)\b", lvm_text, re.M | re.I))
        if groups:
            put("lvm_storage_configuration", "volume_group_count", len(set(groups)))
        if stale:
            put("lvm_storage_configuration", "stale_partitions", sum(stale))
        if groups or re.search(r"PV_NAME", lvm_text):
            put("lvm_storage_configuration", "missing_physical_volumes", missing)

    # MPIO / Multipathing.
    paths = _lspath(sections.get("C63", ""))
    if paths["total"]:
        put("mpio_multipathing", "path_count", paths["total"])
        put("mpio_multipathing", "failed_paths", paths["failed"])
        put("mpio_multipathing", "missing_paths", paths["missing"])

    # Fibre Channel / SAN.
    adapters, fc_errors = _fcstat(sections.get("C67", ""))
    if adapters:
        put("fibre_channel_san", "fc_adapter_count", adapters)
    put("fibre_channel_san", "fc_errors", fc_errors)

    # Network.
    interfaces = re.findall(r"^\s*(?:[#>] ?)*(\w+\d*):\s*flags=\S*<([^>]*)>", sections.get("C50", ""), re.M)
    if interfaces:
        put("network", "interface_count", sum(1 for _name, flags in interfaces if "UP" in flags.split(",")))
    ent = _entstat(sections.get("C52", ""))
    if ent and ent["packets"]:
        put("network", "error_percent", ent["errors"] / ent["packets"] * 100)
        put("network", "drop_percent", ent["drops"] / ent["packets"] * 100)

    # Processes / Services.
    lssrc = sections.get("C12", "")
    if lssrc.strip():
        states = re.findall(r"^\s*\S+(?:\s+\S+)*?\s+(active|inoperative)\s*$", lssrc, re.M)
        if states:
            put("processes_services", "active_subsystems", sum(1 for s in states if s == "active"))
    failed, seen = _count_failing(checks, ids={"OS-09"}, grades=fail_grades)
    if seen:
        put("processes_services", "failed_services", failed)

    # OS / System / Boot.
    put("os_system_boot", "boot_age_days", boot_days)

    # Hardware / Devices.
    lsdev = sections.get("C15", "")
    if lsdev.strip():
        rows = re.findall(r"^\s*(\S+)\s+(Available|Defined|Stopped)\b", lsdev, re.M)
        if rows:
            put("hardware_devices", "device_count", sum(1 for _n, state in rows if state == "Available"))
    failed, seen = _count_failing(checks, ids={"OS-12"}, grades=frozenset({"Critical", "Moderate", "Low"}))
    if seen:
        put("hardware_devices", "failed_devices", failed)
    errpt = sections.get("C11", "")
    if errpt.strip():
        hardware = {
            (ident, resource)
            for ident, typ, cls, resource in re.findall(
                r"^\s*([0-9A-F]{8})\s+\d{10}\s+([PTUI])\s+([HSOU])\s+(\S+)", errpt, re.M)
            if typ == "P" and cls == "H"
        }
        put("hardware_devices", "hardware_errors", len(hardware))

    # Configuration / Tuning / Compliance.
    failed, seen = _count_failing(checks, ids={"OS-07", "CPU-11", "MEM-11", "NET-07", "DSK-13"}, grades=fail_grades)
    if seen:
        put("configuration_tuning_compliance", "failed_compliance_checks", failed)

    # Licensing / Security.
    failed, seen = _count_failing(checks, prefix="SEC-", grades=fail_grades)
    if seen:
        put("licensing_security", "security_findings", failed)
    return out


def apply_capture_policy(parsed: dict | None, configured: dict | None) -> dict | None:
    """Re-grade the capture metrics with the asset's Thresholds tab policy.

    ``configured`` is ``resolve_policy(...)["metrics"]``, keyed by
    ``(category, metric)``. Rulebook cards keep their rulebook grade, and the
    headline score is not touched: a raw capture is scored by the rulebook.
    """
    if not isinstance(parsed, dict) or not configured:
        return parsed
    for category_key, category in (parsed.get("categories") or {}).items():
        metrics = category.get("metrics") if isinstance(category, dict) else None
        if not isinstance(metrics, dict):
            continue
        for metric_key, record in metrics.items():
            if not isinstance(record, dict) or record.get("source") != "capture":
                continue
            entry = configured.get((category_key, metric_key))
            if entry:
                grade_metric(metric_key, record, entry)
    return parsed


async def load_capture_policy(session: Any, asset_id: str | None, os_level: str | None = None) -> dict:
    """Thresholds tab entries for one asset, or an empty dict when none apply or the lookup fails."""
    if not asset_id:
        return {}
    from sqlalchemy import text as sql

    from services.shared.health_scoring import resolve_system_type
    from services.shared.threshold_policy import resolve_policy

    try:
        async with session.begin_nested():
            row = (await session.execute(sql(
                "SELECT tenant_id::text AS tenant_id, os_version FROM assets WHERE id = :id"
            ), {"id": asset_id})).mappings().first()
            if row is None:
                return {}
            resolved = await resolve_policy(
                session,
                asset_id=str(asset_id),
                tenant_id=row["tenant_id"],
                system_type=resolve_system_type("AIX", row["os_version"], os_level),
                os_version=row["os_version"],
            )
    except Exception:
        return {}
    return resolved.get("metrics") or {}

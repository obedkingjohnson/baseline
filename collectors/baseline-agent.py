#!/usr/bin/env python3
"""Baseline automatic collection agent.

One file, standard library only, so a host that already has Python for the
manual script can run it. Scheduled mode downloads the script package from
Baseline, runs it, and posts the report. Always-on mode samples a few
metrics on a short interval, keeps them on disk when the network is down,
and retries with backoff.

When live monitoring is enabled for the asset, the same process also
collects CPU, memory, swap, disk, filesystem, network, load, top processes
and uptime. It gzips a batch and posts it with the per-asset credential.
Linux, AIX, VIOS and Windows each use the tools that ship with the OS.

Windows runs the process from Task Scheduler as SYSTEM, which is the service
wrapper a Python script can use without a second binary. Linux uses systemd.
AIX and VIOS use an rc script.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import platform
import shutil
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

AGENT_VERSION = "1.1.0"
MAX_BACKOFF = 300
MAX_LIVE_SPOOL = 480


def require_https(url: str) -> str:
    cleaned = (url or "").rstrip("/")
    if not cleaned.startswith("https://"):
        raise SystemExit("The server address must use HTTPS.")
    return cleaned


def backoff_seconds(failures: int) -> int:
    if failures < 1:
        return 1
    return min(MAX_BACKOFF, 2 ** (failures - 1))


def hostname() -> str:
    return socket.gethostname().split(".")[0][:255] or "host"


def machine_id(state_dir: Path) -> str:
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
                value, _ = winreg.QueryValueEx(key, "MachineGuid")
                if value:
                    return str(value)[:64]
        except Exception:
            pass
    for candidate in (Path("/etc/machine-id"), Path("/var/lib/dbus/machine-id")):
        try:
            text = candidate.read_text(encoding="utf-8").strip()
        except OSError:
            text = ""
        if text:
            return text[:64]
    remembered = state_dir / "machine-id"
    if remembered.is_file():
        return remembered.read_text(encoding="utf-8").strip()[:64]
    import uuid
    value = uuid.uuid4().hex
    state_dir.mkdir(parents=True, exist_ok=True)
    remembered.write_text(value, encoding="utf-8")
    return value


def sample_metrics() -> list[dict]:
    """A small sample. The full grade still uses the uploaded script package."""
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    points = []
    cpu = _cpu_percent()
    if cpu is not None:
        points.append({"name": "cpu.used_pct", "value": round(cpu, 2), "unit": "%", "time": now})
    memory = _memory_percent()
    if memory is not None:
        points.append({"name": "mem.used_pct", "value": round(memory, 2), "unit": "%", "time": now})
    try:
        usage = shutil.disk_usage(Path.home().anchor or "/")
        used = (usage.used / usage.total) * 100 if usage.total else 0
        points.append({"name": "disk.used_pct", "value": round(used, 2), "unit": "%", "time": now})
    except OSError:
        pass
    try:
        load = os.getloadavg()[0]
        points.append({"name": "load.1m", "value": round(float(load), 2), "unit": "", "time": now})
    except (AttributeError, OSError):
        pass
    return points


def _cpu_percent() -> float | None:
    stat = Path("/proc/stat")
    if not stat.is_file():
        return None
    def read():
        parts = stat.read_text(encoding="utf-8").splitlines()[0].split()[1:]
        numbers = [int(part) for part in parts]
        idle = numbers[3] + (numbers[4] if len(numbers) > 4 else 0)
        return idle, sum(numbers)
    idle1, total1 = read()
    time.sleep(0.2)
    idle2, total2 = read()
    delta = total2 - total1
    if delta <= 0:
        return None
    return (1 - ((idle2 - idle1) / delta)) * 100


def _memory_percent() -> float | None:
    info = Path("/proc/meminfo")
    if info.is_file():
        values = {}
        for line in info.read_text(encoding="utf-8").splitlines():
            key, _, rest = line.partition(":")
            values[key] = int(rest.strip().split()[0])
        total = values.get("MemTotal") or 0
        available = values.get("MemAvailable") or 0
        if total:
            return ((total - available) / total) * 100
    return None


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def host_kind() -> str:
    """linux, windows, aix, or vios. VIOS is AIX with the ioscli tree."""
    forced = os.environ.get("BASELINE_HOST_KIND", "").strip().lower()
    if forced in ("linux", "windows", "aix", "vios"):
        return forced
    system = platform.system().lower()
    if system == "windows" or os.name == "nt":
        return "windows"
    if system == "aix":
        if Path("/usr/ios/cli/ioscli").exists():
            return "vios"
        return "aix"
    return "linux"


def os_family() -> str:
    kind = host_kind()
    if kind == "windows":
        return "windows"
    if kind in ("aix", "vios"):
        return kind
    return "linux"


def clamp_interval(value, default: int = 15) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(5, number)


def series_key(labels: dict | None) -> str:
    if not labels:
        return ""
    parts = []
    for key in sorted(labels):
        value = labels.get(key)
        if value is None or value == "":
            continue
        parts.append(f"{key}={value}")
    text = ",".join(parts)
    if len(text) <= 160:
        return text
    import hashlib
    return "h:" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def counter_rate(previous, current, elapsed: float):
    if previous is None or elapsed <= 0:
        return None
    try:
        delta = float(current) - float(previous)
    except (TypeError, ValueError):
        return None
    if delta < 0:
        return None
    return delta / elapsed


def _metric(name: str, value, unit: str, labels: dict | None = None) -> dict | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    point = {"name": name, "value": round(number, 4), "unit": unit, "series": series_key(labels)}
    return point


def _add(points: list, name: str, value, unit: str, labels: dict | None = None) -> None:
    point = _metric(name, value, unit, labels)
    if point is not None:
        points.append(point)


def load_counters(state: Path) -> dict:
    path = state / "counters.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_counters(state: Path, data: dict) -> None:
    path = state / "counters.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _cpu_from_stat(first: str, second: str):
    def totals(text: str):
        for line in text.splitlines():
            if line.startswith("cpu "):
                numbers = [int(part) for part in line.split()[1:] if part.isdigit() or part.lstrip("-").isdigit()]
                if len(numbers) < 4:
                    return None
                idle = numbers[3] + (numbers[4] if len(numbers) > 4 else 0)
                return idle, sum(numbers)
        return None
    left = totals(first)
    right = totals(second)
    if not left or not right:
        return None
    delta = right[1] - left[1]
    if delta <= 0:
        return None
    return (1 - ((right[0] - left[0]) / delta)) * 100


def _meminfo(text: str) -> dict:
    values = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        bits = rest.strip().split()
        if bits and bits[0].isdigit():
            values[key] = int(bits[0])
    return values


def _diskstats(text: str) -> dict:
    devices = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 14:
            continue
        name = parts[2]
        if name.startswith("loop") or name.startswith("ram"):
            continue
        try:
            devices[name] = {
                "reads": int(parts[3]),
                "read_sectors": int(parts[5]),
                "writes": int(parts[7]),
                "write_sectors": int(parts[9]),
            }
        except ValueError:
            continue
    return devices


def _netdev(text: str) -> dict:
    devices = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        name, _, rest = line.partition(":")
        name = name.strip()
        if not name or name == "face":
            continue
        parts = rest.split()
        if len(parts) < 12:
            continue
        try:
            devices[name] = {
                "rx_bytes": int(parts[0]),
                "rx_errors": int(parts[2]),
                "tx_bytes": int(parts[8]),
                "tx_errors": int(parts[10]),
            }
        except ValueError:
            continue
    return devices


def _loadavg(text: str) -> list[float]:
    parts = text.split()
    found = []
    for part in parts[:3]:
        try:
            found.append(float(part))
        except ValueError:
            return []
    return found


def _uptime_seconds(text: str):
    part = text.split()
    if not part:
        return None
    try:
        return float(part[0])
    except ValueError:
        return None


def _proc_stat_line(text: str) -> tuple[int, str, int, int] | None:
    start = text.find("(")
    end = text.rfind(")")
    if start < 0 or end < start:
        return None
    try:
        pid = int(text[:start].strip())
    except ValueError:
        return None
    name = text[start + 1:end][:128] or "process"
    fields = text[end + 2:].split()
    if len(fields) < 22:
        return None
    try:
        ticks = int(fields[11]) + int(fields[12])
        rss_pages = int(fields[21])
    except ValueError:
        return None
    return pid, name, ticks, rss_pages


def rates_from_counters(previous: dict, current: dict, elapsed: float, *, sector_bytes: int = 512) -> list[dict]:
    """Turn two counter snapshots into per-second series."""
    points = []
    prev_disk = previous.get("disk") or {}
    for name, row in (current.get("disk") or {}).items():
        before = prev_disk.get(name) or {}
        labels = {"device": name}
        _add(points, "disk.read_bps", _scale(counter_rate(before.get("read_sectors"), row.get("read_sectors"), elapsed), sector_bytes), "B/s", labels)
        _add(points, "disk.write_bps", _scale(counter_rate(before.get("write_sectors"), row.get("write_sectors"), elapsed), sector_bytes), "B/s", labels)
        _add(points, "disk.read_iops", counter_rate(before.get("reads"), row.get("reads"), elapsed), "io/s", labels)
        _add(points, "disk.write_iops", counter_rate(before.get("writes"), row.get("writes"), elapsed), "io/s", labels)
    prev_net = previous.get("net") or {}
    for name, row in (current.get("net") or {}).items():
        before = prev_net.get(name) or {}
        labels = {"iface": name}
        _add(points, "net.rx_bps", counter_rate(before.get("rx_bytes"), row.get("rx_bytes"), elapsed), "B/s", labels)
        _add(points, "net.tx_bps", counter_rate(before.get("tx_bytes"), row.get("tx_bytes"), elapsed), "B/s", labels)
        _add(points, "net.rx_errors", counter_rate(before.get("rx_errors"), row.get("rx_errors"), elapsed), "err/s", labels)
        _add(points, "net.tx_errors", counter_rate(before.get("tx_errors"), row.get("tx_errors"), elapsed), "err/s", labels)
    return points


def _scale(rate, factor: float):
    if rate is None:
        return None
    return rate * factor


def filesystem_points(mounts: list[dict]) -> list[dict]:
    points = []
    fullest = None
    for row in mounts:
        mount = str(row.get("mount") or "")
        total = float(row.get("total") or 0)
        used = float(row.get("used") or 0)
        if total <= 0 or not mount:
            continue
        pct = (used / total) * 100
        labels = {"mount": mount[:120]}
        _add(points, "fs.used_pct", pct, "%", labels)
        _add(points, "fs.used_bytes", used, "B", labels)
        _add(points, "fs.total_bytes", total, "B", labels)
        if fullest is None or pct > fullest:
            fullest = pct
    _add(points, "disk.used_pct", fullest, "%")
    return points


def top_processes(rows: list[dict], limit: int = 8) -> list[dict]:
    ranked = sorted(rows, key=lambda row: float(row.get("cpu_pct") or 0), reverse=True)[:limit]
    cleaned = []
    for row in ranked:
        name = str(row.get("name") or "process")[:128]
        try:
            pid = int(row.get("pid") or 0)
        except (TypeError, ValueError):
            pid = 0
        cleaned.append({
            "name": name,
            "pid": pid,
            "cpu_pct": round(float(row.get("cpu_pct") or 0), 3),
            "mem_pct": round(float(row.get("mem_pct") or 0), 3),
            "rss_bytes": round(float(row.get("rss_bytes") or 0), 1),
        })
    return cleaned


def assemble_sample(metrics: list[dict], processes: list[dict], when: str | None = None) -> dict:
    return {"time": when or _now_iso(), "metrics": [row for row in metrics if row], "processes": top_processes(processes)}


def parse_linux(stat1: str, stat2: str, meminfo: str, disk1: str, disk2: str, net1: str, net2: str,
                loadavg: str, uptime: str, mounts: list[dict], processes: list[dict], elapsed: float) -> dict:
    points = []
    _add(points, "cpu.used_pct", _cpu_from_stat(stat1, stat2), "%")
    memory = _meminfo(meminfo)
    total = memory.get("MemTotal") or 0
    available = memory.get("MemAvailable") or 0
    if total:
        _add(points, "mem.used_pct", ((total - available) / total) * 100, "%")
        _add(points, "mem.used_bytes", (total - available) * 1024, "B")
        _add(points, "mem.total_bytes", total * 1024, "B")
    swap_total = memory.get("SwapTotal") or 0
    swap_free = memory.get("SwapFree") or 0
    if swap_total:
        _add(points, "swap.used_pct", ((swap_total - swap_free) / swap_total) * 100, "%")
        _add(points, "swap.used_bytes", (swap_total - swap_free) * 1024, "B")
        _add(points, "swap.total_bytes", swap_total * 1024, "B")
    loads = _loadavg(loadavg)
    for name, value in zip(("load.1m", "load.5m", "load.15m"), loads):
        _add(points, name, value, "")
    _add(points, "uptime.seconds", _uptime_seconds(uptime), "s")
    points.extend(filesystem_points(mounts))
    previous = {"disk": _diskstats(disk1), "net": _netdev(net1)}
    current = {"disk": _diskstats(disk2), "net": _netdev(net2)}
    points.extend(rates_from_counters(previous, current, elapsed))
    return assemble_sample(points, processes)


_SKIP_FS = {
    "proc", "sysfs", "devtmpfs", "tmpfs", "devpts", "cgroup", "cgroup2", "pstore",
    "bpf", "tracefs", "securityfs", "debugfs", "configfs", "fusectl", "mqueue",
    "hugetlbfs", "autofs", "nsfs", "overlay", "squashfs", "ramfs",
}


def linux_mounts() -> list[dict]:
    rows = []
    mounts = Path("/proc/mounts")
    if not mounts.is_file():
        usage = _disk_usage("/")
        return [usage] if usage else []
    seen = set()
    for line in mounts.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        mount, fstype = parts[1], parts[2]
        if fstype in _SKIP_FS or mount in seen or not mount.startswith("/"):
            continue
        seen.add(mount)
        usage = _disk_usage(mount)
        if usage:
            rows.append(usage)
    return rows


def _disk_usage(mount: str) -> dict | None:
    try:
        usage = shutil.disk_usage(mount)
    except OSError:
        return None
    if not usage.total:
        return None
    return {"mount": mount, "total": usage.total, "used": usage.used}


def linux_processes(previous: dict, elapsed: float) -> list[dict]:
    hz = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
    try:
        page = os.sysconf("SC_PAGE_SIZE")
    except (ValueError, OSError, AttributeError):
        page = 4096
    memory = _meminfo(Path("/proc/meminfo").read_text(encoding="utf-8")) if Path("/proc/meminfo").is_file() else {}
    total = (memory.get("MemTotal") or 0) * 1024
    prior = previous.get("proc") or {}
    rows = []
    current = {}
    proc = Path("/proc")
    if not proc.is_dir():
        return []
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            text = (entry / "stat").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        parsed = _proc_stat_line(text)
        if parsed is None:
            continue
        pid, name, ticks, rss_pages = parsed
        current[str(pid)] = ticks
        rate = counter_rate(prior.get(str(pid)), ticks, elapsed)
        cpu = (rate / hz) * 100 if rate is not None and hz else 0
        rss = rss_pages * page
        mem = (rss / total) * 100 if total else 0
        rows.append({"pid": pid, "name": name, "cpu_pct": cpu, "mem_pct": mem, "rss_bytes": rss})
    previous["proc"] = current
    return rows


def collect_linux(state: Path) -> dict:
    def read(path: str) -> str:
        file = Path(path)
        if not file.is_file():
            return ""
        return file.read_text(encoding="utf-8", errors="replace")
    stat1 = read("/proc/stat")
    time.sleep(0.2)
    stat2 = read("/proc/stat")
    counters = load_counters(state)
    elapsed = time.time() - float(counters.get("at") or (time.time() - 0.2))
    if elapsed <= 0:
        elapsed = 0.2
    disk_now = read("/proc/diskstats")
    net_now = read("/proc/net/dev")
    sample = parse_linux(
        stat1, stat2, read("/proc/meminfo"), counters.get("disk_text") or disk_now, disk_now,
        counters.get("net_text") or net_now, net_now, read("/proc/loadavg"), read("/proc/uptime"),
        linux_mounts(), linux_processes(counters, elapsed), elapsed,
    )
    counters["at"] = time.time()
    counters["disk_text"] = disk_now
    counters["net_text"] = net_now
    save_counters(state, counters)
    return sample


def _table_rows(text: str) -> tuple[list[str], list[list[str]]]:
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return [], []
    header = lines[0].split()
    rows = [line.split() for line in lines[1:] if line.split()]
    return header, rows


def parse_aix(vmstat: str, lsps: str, df: str, iostat: str, netstat: str, uptime: str, ps: str) -> dict:
    """Parse the command output AIX and VIOS both provide."""
    points = []
    header: list[str] = []
    last: list[str] = []
    for line in vmstat.splitlines():
        cells = line.split()
        if "us" in cells and "sy" in cells and "id" in cells:
            header = cells
            continue
        if header and cells and cells[0].lstrip("-").isdigit():
            last = cells
    if header and last:
        mapped = dict(zip(header, last))
        try:
            _add(points, "cpu.used_pct", float(mapped.get("us", 0)) + float(mapped.get("sy", 0)), "%")
        except ValueError:
            pass
    for line in lsps.splitlines():
        if "%" in line and any(char.isdigit() for char in line):
            bits = line.replace("%", " ").split()
            numbers = []
            for bit in bits:
                try:
                    numbers.append(float(bit))
                except ValueError:
                    continue
            if numbers:
                _add(points, "swap.used_pct", numbers[-1], "%")
                break
    mounts = []
    for line in df.splitlines():
        parts = line.split()
        if len(parts) < 6 or not parts[-1].startswith("/"):
            continue
        try:
            total = float(parts[-5]) * 1024
            used = float(parts[-4]) * 1024
        except ValueError:
            continue
        mounts.append({"mount": parts[-1], "total": total, "used": used})
    points.extend(filesystem_points(mounts))
    header, rows = _table_rows(iostat)
    for row in rows:
        if len(row) < 2:
            continue
        device = row[0]
        if device.lower() in header or not device.startswith("hdisk"):
            continue
        mapped = dict(zip(header, row))
        labels = {"device": device}
        for key, metric, unit in (("Kbps", "disk.read_bps", "B/s"), ("tps", "disk.read_iops", "io/s")):
            if key in mapped:
                try:
                    value = float(mapped[key])
                except ValueError:
                    continue
                if key == "Kbps":
                    value *= 1024
                _add(points, metric, value, unit, labels)
    for line in netstat.splitlines():
        parts = line.split()
        if len(parts) < 7 or parts[0] in ("Name", "name"):
            continue
        if not parts[0][:1].isalpha():
            continue
        labels = {"iface": parts[0]}
        try:
            _add(points, "net.rx_errors", float(parts[5]), "count", labels)
            _add(points, "net.tx_errors", float(parts[7]) if len(parts) > 7 else 0, "count", labels)
        except ValueError:
            continue
    loads = []
    if "load average" in uptime:
        tail = uptime.split("load average", 1)[-1].replace(":", " ")
        for part in tail.replace(",", " ").split():
            try:
                loads.append(float(part))
            except ValueError:
                continue
    for name, value in zip(("load.1m", "load.5m", "load.15m"), loads[:3]):
        _add(points, name, value, "")
    uptime_value = None
    if "days" in uptime or "day" in uptime:
        try:
            uptime_value = float(uptime.split("day")[0].split()[-1]) * 86400
        except ValueError:
            uptime_value = None
    _add(points, "uptime.seconds", uptime_value, "s")
    processes = []
    for line in ps.splitlines()[1:]:
        parts = line.split(None, 4)
        if len(parts) < 5:
            continue
        try:
            processes.append({
                "pid": int(float(parts[0])),
                "cpu_pct": float(parts[1]),
                "mem_pct": float(parts[2]),
                "rss_bytes": float(parts[3]) * 1024,
                "name": parts[4],
            })
        except ValueError:
            continue
    return assemble_sample(points, processes)


def _run_text(command: list[str], timeout: int = 8) -> str:
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return completed.stdout or ""


def collect_aix(state: Path, kind: str) -> dict:
    del state, kind
    return parse_aix(
        _run_text(["vmstat", "1", "2"]),
        _run_text(["lsps", "-s"]),
        _run_text(["df", "-kP"]),
        _run_text(["iostat"]),
        _run_text(["netstat", "-in"]),
        _run_text(["uptime"]),
        _run_text(["ps", "-eo", "pid,pcpu,pmem,rss,comm"]),
    )


def _wmic_csv(text: str) -> list[dict]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        return []
    header = [part.strip() for part in lines[0].split(",")]
    rows = []
    for line in lines[1:]:
        values = [part.strip() for part in line.split(",")]
        if len(values) < len(header):
            continue
        rows.append(dict(zip(header, values)))
    return rows


def parse_windows(cpu: str, memory: str, disks: str, io: str, network: str, processes: str, uptime_seconds) -> dict:
    points = []
    for row in _wmic_csv(cpu):
        if "LoadPercentage" in row:
            _add(points, "cpu.used_pct", row.get("LoadPercentage"), "%")
            break
    memory_rows = _wmic_csv(memory)
    if memory_rows:
        row = memory_rows[0]
        try:
            total = float(row.get("TotalVisibleMemorySize") or 0) * 1024
            free = float(row.get("FreePhysicalMemory") or 0) * 1024
        except ValueError:
            total = free = 0
        if total:
            _add(points, "mem.total_bytes", total, "B")
            _add(points, "mem.used_bytes", total - free, "B")
            _add(points, "mem.used_pct", ((total - free) / total) * 100, "%")
        try:
            swap_total = float(row.get("TotalVirtualMemorySize") or 0) * 1024
            swap_free = float(row.get("FreeVirtualMemory") or 0) * 1024
        except ValueError:
            swap_total = 0
            swap_free = 0
        paging = max(swap_total - total, 0) if total else 0
        paging_free = max(swap_free - free, 0) if total else 0
        if paging:
            used = max(paging - paging_free, 0)
            _add(points, "swap.total_bytes", paging, "B")
            _add(points, "swap.used_bytes", used, "B")
            _add(points, "swap.used_pct", (used / paging) * 100, "%")
    mounts = []
    for row in _wmic_csv(disks):
        try:
            total = float(row.get("Size") or 0)
            free = float(row.get("FreeSpace") or 0)
        except ValueError:
            continue
        if total <= 0:
            continue
        mounts.append({"mount": row.get("DeviceID") or row.get("Name") or "disk", "total": total, "used": total - free})
    points.extend(filesystem_points(mounts))
    for row in _wmic_csv(io):
        name = row.get("Name") or ""
        if not name or name.endswith("Total"):
            continue
        labels = {"device": name.replace(" ", "")[:32]}
        _add(points, "disk.read_bps", row.get("DiskReadBytesPersec"), "B/s", labels)
        _add(points, "disk.write_bps", row.get("DiskWriteBytesPersec"), "B/s", labels)
    for row in _wmic_csv(network):
        name = row.get("Name") or ""
        if not name:
            continue
        labels = {"iface": name[:64]}
        _add(points, "net.rx_bps", row.get("BytesReceivedPersec"), "B/s", labels)
        _add(points, "net.tx_bps", row.get("BytesSentPersec"), "B/s", labels)
        _add(points, "net.rx_errors", row.get("PacketsReceivedErrors"), "count", labels)
        _add(points, "net.tx_errors", row.get("PacketsOutboundErrors"), "count", labels)
    _add(points, "uptime.seconds", uptime_seconds, "s")
    procs = []
    for row in _wmic_csv(processes):
        try:
            procs.append({
                "pid": int(float(row.get("ProcessId") or 0)),
                "name": row.get("Name") or "process",
                "cpu_pct": float(row.get("PercentProcessorTime") or 0),
                "mem_pct": 0,
                "rss_bytes": float(row.get("WorkingSetSize") or 0),
            })
        except ValueError:
            continue
    return assemble_sample(points, procs)


def collect_windows(state: Path) -> dict:
    del state
    uptime = None
    try:
        import ctypes
        uptime = ctypes.windll.kernel32.GetTickCount64() / 1000
    except Exception:
        uptime = None
    return parse_windows(
        _run_text(["wmic", "cpu", "get", "LoadPercentage", "/format:csv"]),
        _run_text(["wmic", "OS", "get", "FreePhysicalMemory,TotalVisibleMemorySize,FreeVirtualMemory,TotalVirtualMemorySize", "/format:csv"]),
        _run_text(["wmic", "logicaldisk", "where", "DriveType=3", "get", "DeviceID,FreeSpace,Size", "/format:csv"]),
        _run_text(["wmic", "path", "Win32_PerfFormattedData_PerfDisk_LogicalDisk", "get", "Name,DiskReadBytesPersec,DiskWriteBytesPersec", "/format:csv"]),
        _run_text(["wmic", "path", "Win32_PerfFormattedData_Tcpip_NetworkInterface", "get", "Name,BytesReceivedPersec,BytesSentPersec,PacketsReceivedErrors,PacketsOutboundErrors", "/format:csv"]),
        _run_text(["wmic", "process", "get", "Name,ProcessId,WorkingSetSize,PercentProcessorTime", "/format:csv"]),
        uptime,
    )


def collect_live_sample(state: Path) -> dict:
    kind = host_kind()
    try:
        if kind == "windows":
            return collect_windows(state)
        if kind in ("aix", "vios"):
            return collect_aix(state, kind)
        return collect_linux(state)
    except Exception:
        return assemble_sample([], [])


def gzip_json(payload: dict) -> bytes:
    return gzip.compress(json.dumps(payload).encode("utf-8"))


def post_gzip(url: str, payload: dict, credential: str, *, insecure: bool, timeout: int = 30) -> tuple[int, dict]:
    require_https(url)
    data = gzip_json(payload)
    request = urllib.request.Request(
        url, data=data, method="POST",
        headers={
            "Content-Type": "application/json",
            "Content-Encoding": "gzip",
            "X-Asset-Credential": credential,
            "X-Agent-Version": AGENT_VERSION,
            "User-Agent": f"baseline-agent/{AGENT_VERSION}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=_ssl_context(insecure)) as response:
            body = response.read().decode("utf-8")
            return response.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = {}
        return exc.code, parsed if isinstance(parsed, dict) else {}
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, {}


def apply_server_live(config: dict, body: dict) -> bool:
    if not isinstance(body, dict) or "live_enabled" not in body:
        return False
    changed = False
    enabled = bool(body.get("live_enabled"))
    if bool(config.get("live_enabled")) != enabled:
        config["live_enabled"] = enabled
        changed = True
    if body.get("live_interval_seconds"):
        interval = clamp_interval(body.get("live_interval_seconds"))
        if int(config.get("live_interval_seconds") or 0) != interval:
            config["live_interval_seconds"] = interval
            changed = True
    return changed


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def append_jsonl(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def _ssl_context(insecure: bool) -> ssl.SSLContext:
    context = ssl.create_default_context()
    if insecure:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    return context


def post_json(url: str, payload: dict, credential: str, *, insecure: bool, timeout: int = 30) -> tuple[int, dict]:
    require_https(url)
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Asset-Credential": credential,
            "X-Agent-Version": AGENT_VERSION,
            "User-Agent": f"baseline-agent/{AGENT_VERSION}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=_ssl_context(insecure)) as response:
            body = response.read().decode("utf-8")
            return response.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        return exc.code, {}


def post_bytes(url: str, payload: bytes, credential: str, filename: str, *, insecure: bool) -> int:
    require_https(url)
    boundary = "baselineagentboundary"
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    request = urllib.request.Request(
        url, data=head + payload + tail, method="POST",
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "X-Asset-Credential": credential,
            "X-Agent-Version": AGENT_VERSION,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=120, context=_ssl_context(insecure)) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


def safe_extract(archive: bytes, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    from io import BytesIO
    with zipfile.ZipFile(BytesIO(archive)) as bundle:
        for info in bundle.infolist():
            name = info.filename
            if name.startswith("/") or ".." in Path(name).parts:
                raise ValueError("The script package contains an unsafe path.")
            target = (dest / name).resolve()
            if not str(target).startswith(str(dest.resolve())):
                raise ValueError("The script package contains an unsafe path.")
        bundle.extractall(dest)
    for path in dest.rglob("*"):
        if path.suffix.lower() in {".sh", ".py", ".ps1"}:
            path.chmod(path.stat().st_mode | 0o111)


def run_package(archive: bytes, work: Path) -> bytes:
    """Run the script package and return the report it produced."""
    if work.exists():
        shutil.rmtree(work)
    safe_extract(archive, work)
    output = work / "out"
    output.mkdir()
    env = dict(os.environ)
    env["BASELINE_OUTPUT_DIR"] = str(output)
    entry = _entry(work)
    if entry is None:
        raise RuntimeError("The script package has no run.sh, run.ps1, or single script.")
    if entry.suffix.lower() == ".ps1":
        command = ["powershell", "-NoProfile", "-File", str(entry)]
    elif entry.suffix.lower() == ".py":
        command = [sys.executable, str(entry)]
    else:
        command = ["bash", str(entry)]
    completed = subprocess.run(command, cwd=work, env=env, capture_output=True, timeout=1200, check=False)
    report = _newest_report(output) or _newest_report(work)
    if report is not None and report.is_file() and report.stat().st_size:
        return report.read_bytes()
    text = completed.stdout.decode("utf-8", errors="replace").strip()
    if text.startswith("{") or text.startswith("["):
        return text.encode("utf-8")
    raise RuntimeError(completed.stderr.decode("utf-8", errors="replace")[:400] or "The script produced no report.")


def _entry(work: Path) -> Path | None:
    preferred = "run.ps1" if os.name == "nt" else "run.sh"
    matches = list(work.rglob(preferred))
    if matches:
        return matches[0]
    scripts = [path for path in work.rglob("*") if path.suffix.lower() in {".sh", ".py", ".ps1"} and path.is_file()]
    if len(scripts) == 1:
        return scripts[0]
    return None


def _newest_report(folder: Path) -> Path | None:
    found = []
    for path in folder.rglob("*"):
        if not path.is_file():
            continue
        name = path.name.lower()
        if name.endswith((".zip", ".tar.gz", ".tgz", ".json", ".txt")):
            found.append(path)
    if not found:
        return None
    return max(found, key=lambda path: path.stat().st_mtime)


def load_config(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_config(path: Path, config: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def enrol(args: argparse.Namespace) -> None:
    origin = require_https(args.url)
    state = Path(args.config).parent
    body = {
        "hostname": hostname(),
        "machine_id": machine_id(state),
        "mode": args.mode,
        "os": os_family(),
        "agent_version": AGENT_VERSION,
        "os_version": platform.platform()[:255],
    }
    request = urllib.request.Request(
        origin + "/api/v1/collect/enrol",
        data=json.dumps(body).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "X-Enrolment-Token": args.token},
    )
    try:
        with urllib.request.urlopen(request, timeout=60, context=_ssl_context(args.insecure)) as response:
            result = json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise SystemExit(f"Enrolment was rejected ({exc.code}). {detail}") from exc
    write_config(Path(args.config), {
        "url": origin,
        "credential": result["credential"],
        "mode": result["mode"],
        "interval": int(result["interval_seconds"]),
        "asset_id": result["asset_id"],
        "insecure_tls": bool(args.insecure),
        "live_enabled": bool(result.get("live_enabled")),
        "live_interval_seconds": clamp_interval(result.get("live_interval_seconds") or 15),
    })
    print(f"enrolled {result['asset_id']}")


def _download_package(config: dict, dest: Path) -> bytes:
    request = urllib.request.Request(
        config["url"] + "/api/v1/collect/package?os=" + ("windows" if os.name == "nt" else "linux"),
        headers={"X-Asset-Credential": config["credential"]},
    )
    with urllib.request.urlopen(request, timeout=120, context=_ssl_context(config.get("insecure_tls"))) as response:
        data = response.read()
    dest.write_bytes(data)
    return data


def once(args: argparse.Namespace) -> None:
    config = load_config(Path(args.config))
    require_https(config["url"])
    state = Path(args.config).parent
    package = _download_package(config, state / "package.zip")
    report = run_package(package, state / "work")
    status = post_bytes(
        config["url"] + "/api/v1/collect/report", report, config["credential"],
        "report.json" if report[:1] in (b"{", b"[") else "report.bin",
        insecure=bool(config.get("insecure_tls")),
    )
    if status >= 300:
        spool = state / "report.bin"
        spool.write_bytes(report)
        raise SystemExit(f"Report was not accepted ({status}). It is saved for the next run.")
    print("report accepted")


def _heartbeat(config: dict, config_path: Path) -> None:
    status, body = post_json(
        config["url"] + "/api/v1/collect/metrics",
        {"version": AGENT_VERSION, "heartbeat": True, "points": sample_metrics()},
        config["credential"],
        insecure=bool(config.get("insecure_tls")),
    )
    if status < 300 and apply_server_live(config, body):
        write_config(config_path, config)


def run_loop(args: argparse.Namespace) -> None:
    config_path = Path(args.config)
    failures = 0
    last_heartbeat = 0.0
    while True:
        config = load_config(config_path)
        require_https(config["url"])
        state = config_path.parent
        heartbeat_every = max(5, int(config.get("interval") or 60))
        if config.get("live_enabled"):
            spool = state / "live-spool.jsonl"
            pending = read_jsonl(spool)
            pending.append(collect_live_sample(state))
            if len(pending) > MAX_LIVE_SPOOL:
                pending = pending[-MAX_LIVE_SPOOL:]
            status, body = post_gzip(
                config["url"] + "/api/v1/collect/live",
                {"version": AGENT_VERSION, "samples": pending},
                config["credential"],
                insecure=bool(config.get("insecure_tls")),
            )
            if status and status < 300:
                if spool.exists():
                    spool.unlink()
                failures = 0
                if apply_server_live(config, body):
                    write_config(config_path, config)
                sleep_for = clamp_interval(config.get("live_interval_seconds") or 15) if config.get("live_enabled") else heartbeat_every
            else:
                write_jsonl(spool, pending)
                failures += 1
                sleep_for = backoff_seconds(failures)
            if time.time() - last_heartbeat >= heartbeat_every:
                _heartbeat(config, config_path)
                last_heartbeat = time.time()
            time.sleep(sleep_for)
            continue
        spool = state / "spool.jsonl"
        pending = read_jsonl(spool)
        current = {"version": AGENT_VERSION, "heartbeat": True, "points": sample_metrics()}
        batch = pending + [current]
        ok = True
        for payload in batch:
            status, body = post_json(
                config["url"] + "/api/v1/collect/metrics", payload, config["credential"],
                insecure=bool(config.get("insecure_tls")),
            )
            if status >= 300 or status == 0:
                ok = False
                break
            if apply_server_live(config, body):
                write_config(config_path, config)
        if ok:
            if spool.exists():
                spool.unlink()
            failures = 0
            time.sleep(heartbeat_every)
        else:
            append_jsonl(spool, current)
            failures += 1
            time.sleep(backoff_seconds(failures))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Baseline automatic collection agent")
    sub = parser.add_subparsers(dest="command", required=True)
    enrol_parser = sub.add_parser("enrol")
    enrol_parser.add_argument("--url", required=True)
    enrol_parser.add_argument("--token", required=True)
    enrol_parser.add_argument("--mode", required=True, choices=("scheduled", "always_on"))
    enrol_parser.add_argument("--config", required=True)
    enrol_parser.add_argument("--insecure", action="store_true")
    once_parser = sub.add_parser("once")
    once_parser.add_argument("--config", required=True)
    run_parser = sub.add_parser("run")
    run_parser.add_argument("--config", required=True)
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "enrol":
        enrol(args)
    elif args.command == "once":
        once(args)
    else:
        run_loop(args)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Baseline automatic collection agent.

One file, standard library only, so a host that already has Python for the
manual script can run it. Scheduled mode downloads the script package from
Baseline, runs it, and posts the report. Always-on mode samples a few
metrics on a short interval, keeps them on disk when the network is down,
and retries with backoff.

Windows runs the process from Task Scheduler as SYSTEM, which is the service
wrapper a Python script can use without a second binary. Linux uses systemd.
"""

from __future__ import annotations

import argparse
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

AGENT_VERSION = "1.0.0"
MAX_BACKOFF = 300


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
        "os": "windows" if os.name == "nt" else "linux",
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


def run_loop(args: argparse.Namespace) -> None:
    config = load_config(Path(args.config))
    require_https(config["url"])
    state = Path(args.config).parent
    spool = state / "spool.jsonl"
    failures = 0
    interval = max(5, int(config.get("interval") or 60))
    while True:
        pending = read_jsonl(spool)
        current = {
            "version": AGENT_VERSION,
            "heartbeat": True,
            "points": sample_metrics(),
        }
        batch = pending + [current]
        ok = True
        for payload in batch:
            status, _body = post_json(
                config["url"] + "/api/v1/collect/metrics", payload, config["credential"],
                insecure=bool(config.get("insecure_tls")),
            )
            if status >= 300:
                ok = False
                break
        if ok:
            if spool.exists():
                spool.unlink()
            failures = 0
            time.sleep(interval)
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

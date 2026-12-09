"""Install and uninstall scripts for Linux and Windows.

The enrolment token is embedded only in the install script that was just
requested. It is not written to the agent config. The asset credential is.
"""

from __future__ import annotations

import base64
import os
from pathlib import Path

_AGENT_RELATIVE = Path("collectors") / "baseline-agent.py"


def find_collector(start: Path) -> Path | None:
    """Walk ancestors for collectors/baseline-agent.py.

    The repo keeps the file at the checkout root. The image copies it to
    /app/collectors while this module lives at /app/app/services. Indexing
    a fixed parent raises IndexError on the shorter container path.
    """
    here = start.resolve()
    for parent in here.parents:
        candidate = parent / _AGENT_RELATIVE
        if candidate.is_file():
            return candidate
    return None


def collector_path() -> Path | None:
    """BASELINE_COLLECTOR_PATH wins when it is set. Otherwise search upward."""
    override = os.environ.get("BASELINE_COLLECTOR_PATH", "").strip()
    if override:
        path = Path(override)
        return path if path.is_file() else None
    return find_collector(Path(__file__))


def agent_bytes() -> bytes:
    path = collector_path()
    if path is None:
        raise FileNotFoundError("baseline-agent.py is not installed on this server")
    return path.read_bytes()


def _b64() -> str:
    return base64.b64encode(agent_bytes()).decode("ascii")


def linux_install(origin: str, token: str, mode: str, *, insecure: bool) -> str:
    flag = " --insecure" if insecure else ""
    return f"""#!/bin/bash
set -euo pipefail
ORIGIN="{origin}"
TOKEN="{token}"
MODE="{mode}"
case "$ORIGIN" in
  https://*) ;;
  *) echo "The server address must use HTTPS." >&2; exit 1 ;;
esac
command -v python3 >/dev/null || {{ echo "Python 3 is required." >&2; exit 1; }}
install -d -m 0750 /var/lib/baseline-agent
install -d -m 0755 /opt/baseline-agent
python3 -c 'import base64,pathlib; pathlib.Path("/opt/baseline-agent/baseline-agent.py").write_bytes(base64.b64decode("{_b64()}"))'
chmod 0755 /opt/baseline-agent/baseline-agent.py
python3 /opt/baseline-agent/baseline-agent.py enrol --url "$ORIGIN" --token "$TOKEN" --mode "$MODE" --config /var/lib/baseline-agent/config.json{flag}
chmod 0600 /var/lib/baseline-agent/config.json
INTERVAL=$(python3 -c 'import json; print(json.load(open("/var/lib/baseline-agent/config.json"))["interval"])')
if [ "$MODE" = "scheduled" ]; then
  cat > /etc/systemd/system/baseline-agent.service <<UNIT
[Unit]
Description=Baseline scheduled collection
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /opt/baseline-agent/baseline-agent.py once --config /var/lib/baseline-agent/config.json
UNIT
  cat > /etc/systemd/system/baseline-agent.timer <<UNIT
[Unit]
Description=Baseline scheduled collection timer
[Timer]
OnBootSec=2min
OnUnitActiveSec=${{INTERVAL}}
AccuracySec=1min
Persistent=true
[Install]
WantedBy=timers.target
UNIT
  systemctl daemon-reload
  systemctl enable --now baseline-agent.timer
else
  cat > /etc/systemd/system/baseline-agent.service <<UNIT
[Unit]
Description=Baseline always-on agent
After=network-online.target
[Service]
ExecStart=/usr/bin/python3 /opt/baseline-agent/baseline-agent.py run --config /var/lib/baseline-agent/config.json
Restart=always
RestartSec=5
[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
  systemctl enable --now baseline-agent.service
fi
echo "Baseline automatic collection is installed."
"""


def linux_uninstall() -> str:
    return """#!/bin/bash
set -euo pipefail
systemctl disable --now baseline-agent.timer >/dev/null 2>&1 || true
systemctl disable --now baseline-agent.service >/dev/null 2>&1 || true
rm -f /etc/systemd/system/baseline-agent.service /etc/systemd/system/baseline-agent.timer
systemctl daemon-reload || true
rm -rf /opt/baseline-agent /var/lib/baseline-agent
echo "Baseline automatic collection is removed."
"""


def windows_install(origin: str, token: str, mode: str, *, insecure: bool) -> str:
    flag = " --insecure" if insecure else ""
    script = r"""$ErrorActionPreference = 'Stop'
$Origin = '@@ORIGIN@@'
$Token = '@@TOKEN@@'
$Mode = '@@MODE@@'
if (-not $Origin.StartsWith('https://')) { throw 'The server address must use HTTPS.' }
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) { $python = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $python) { throw 'Python 3 is required.' }
$root = Join-Path $env:ProgramData 'BaselineAgent'
New-Item -ItemType Directory -Force -Path $root | Out-Null
$agent = Join-Path $root 'baseline-agent.py'
[IO.File]::WriteAllBytes($agent, [Convert]::FromBase64String('@@B64@@'))
& $python.Source $agent enrol --url $Origin --token $Token --mode $Mode --config (Join-Path $root 'config.json')@@FLAG@@
icacls $root /inheritance:r /grant:r 'SYSTEM:(OI)(CI)F' 'Administrators:(OI)(CI)F' | Out-Null
$exe = $python.Source
$verb = 'run'
if ($Mode -eq 'scheduled') { $verb = 'once' }
$arg = '"' + $agent + '" ' + $verb + ' --config "' + (Join-Path $root 'config.json') + '"'
$action = New-ScheduledTaskAction -Execute $exe -Argument $arg
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable
if ($Mode -eq 'scheduled') {
  $interval = (Get-Content (Join-Path $root 'config.json') | ConvertFrom-Json).interval
  $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Seconds $interval) -RepetitionDuration ([TimeSpan]::MaxValue)
}
Register-ScheduledTask -TaskName 'BaselineAgent' -Action $action -Trigger $trigger -Settings $settings -User 'SYSTEM' -RunLevel Highest -Force | Out-Null
if ($Mode -ne 'scheduled') { Start-ScheduledTask -TaskName 'BaselineAgent' }
Write-Output 'Baseline automatic collection is installed.'
"""
    return (script.replace("@@ORIGIN@@", origin).replace("@@TOKEN@@", token)
            .replace("@@MODE@@", mode).replace("@@B64@@", _b64()).replace("@@FLAG@@", flag))


def aix_install(origin: str, token: str, mode: str, *, insecure: bool, vios: bool = False) -> str:
    """AIX and VIOS have no systemd. The rc script starts the same Python agent."""
    flag = " --insecure" if insecure else ""
    note = "Run this from oem_setup_env on VIOS." if vios else "Run this as root."
    return f"""#!/bin/ksh
# {note}
set -e
ORIGIN="{origin}"
TOKEN="{token}"
MODE="{mode}"
case "$ORIGIN" in
  https://*) ;;
  *) echo "The server address must use HTTPS." >&2; exit 1 ;;
esac
command -v python3 >/dev/null 2>&1 || {{ echo "Python 3 is required." >&2; exit 1; }}
mkdir -p /var/lib/baseline-agent /opt/baseline-agent
chmod 0750 /var/lib/baseline-agent
python3 -c 'import base64,pathlib; pathlib.Path("/opt/baseline-agent/baseline-agent.py").write_bytes(base64.b64decode("{_b64()}"))'
chmod 0755 /opt/baseline-agent/baseline-agent.py
python3 /opt/baseline-agent/baseline-agent.py enrol --url "$ORIGIN" --token "$TOKEN" --mode "$MODE" --config /var/lib/baseline-agent/config.json{flag}
chmod 0600 /var/lib/baseline-agent/config.json
if [ "$MODE" = "scheduled" ]; then
  cat > /etc/rc.baseline-agent <<'RC'
#!/bin/ksh
/usr/bin/python3 /opt/baseline-agent/baseline-agent.py once --config /var/lib/baseline-agent/config.json
RC
else
  cat > /etc/rc.baseline-agent <<'RC'
#!/bin/ksh
nohup /usr/bin/python3 /opt/baseline-agent/baseline-agent.py run --config /var/lib/baseline-agent/config.json >>/var/lib/baseline-agent/agent.log 2>&1 &
RC
fi
chmod 0755 /etc/rc.baseline-agent
grep -q baseline-agent /etc/inittab 2>/dev/null || echo "blagent:2:once:/etc/rc.baseline-agent >/dev/null 2>&1" >> /etc/inittab
/etc/rc.baseline-agent
echo "Baseline automatic collection is installed."
"""


def aix_uninstall() -> str:
    return """#!/bin/ksh
set -e
ps -ef | awk '/baseline-agent.py/ && !/awk/ {print $2}' | while read pid; do kill "$pid" 2>/dev/null || true; done
grep -v baseline-agent /etc/inittab > /tmp/inittab.baseline 2>/dev/null && cat /tmp/inittab.baseline > /etc/inittab || true
rm -f /tmp/inittab.baseline /etc/rc.baseline-agent
rm -rf /opt/baseline-agent /var/lib/baseline-agent
echo "Baseline automatic collection is removed."
"""


def windows_uninstall() -> str:
    return """$ErrorActionPreference = 'Continue'
Unregister-ScheduledTask -TaskName 'BaselineAgent' -Confirm:$false -ErrorAction SilentlyContinue
$root = Join-Path $env:ProgramData 'BaselineAgent'
if (Test-Path $root) { Remove-Item -Recurse -Force $root }
Write-Output 'Baseline automatic collection is removed.'
"""

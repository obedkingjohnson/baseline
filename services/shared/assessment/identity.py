"""Match a raw command capture to the asset it came from.

Hand-run captures are not named ``machine-id-YYYYMMDDTHHMMSSZ``. The hostname
and machine id are read from the command output (uname, hostname, lsattr),
and the collection time from a date line when one is present. The filename
pattern fills only the fields the output did not contain.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from services.shared.assessment.detect import labeled_sections


_UNAME = re.compile(r"\bAIX\s+(\S+)\s+\d+\s+\d+\s+([0-9A-Fa-f]{8,16})\b")
_SYSTEMID = re.compile(r"(?i)\bsystemid\s+(?:IBM,)?([0-9A-Fa-f]{8,16})\b")
_HOSTNAME_LINE = re.compile(
    r"(?im)^hostname\s*[:=]?\s+([A-Za-z0-9][A-Za-z0-9._-]{0,63})\s*$"
)
_DATE1 = re.compile(
    r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+"
    r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+"
    r"(\d{1,2})\s+(\d{2}:\d{2}:\d{2})\s+\S+\s+(\d{4})"
)
_ISO = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})")
_STAMP = re.compile(r"\b(20\d{2})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z\b")
_FILENAME = re.compile(r"^(?P<machine_id>.+)-(?P<timestamp>\d{8}T\d{6}Z)(?:\..+)?$")
_OSLEVEL = re.compile(r"\b(\d{4}-\d{2}-\d{2}-\d{4})\b")
_IOSLEVEL = re.compile(r"\b(\d+\.\d+\.\d+(?:\.\d+)?)\b")
_HOST_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _sections(text: str) -> list[tuple[str, str]]:
    return labeled_sections(text)


def _first_host(body: str) -> str | None:
    for line in body.splitlines():
        token = line.strip().split()[0] if line.strip() else ""
        if token.lower() in {"", "hostname", "uname", "#"}:
            continue
        if _HOST_TOKEN.match(token):
            return token
    return None


def plausible_collected_at(value) -> datetime | None:
    """A collection time the product can trust.

    Unix values below 1e11 are seconds; larger numbers are milliseconds.
    Years before 1990 (a misread epoch or an AIX clock that parsed as 1972)
    and years more than one ahead are rejected so the caller can fall back
    to the upload time.
    """
    if value is None or value == "":
        return None
    parsed: datetime | None = None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, (int, float)) or (isinstance(value, str) and value.replace(".", "", 1).isdigit()):
        number = float(value)
        seconds = number / 1000.0 if number >= 100_000_000_000 else number
        parsed = datetime.fromtimestamp(seconds, tz=timezone.utc)
    else:
        text = str(value).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            parsed = None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    year = parsed.astimezone(timezone.utc).year
    if year < 1990 or year > datetime.now(timezone.utc).year + 1:
        return None
    return parsed.astimezone(timezone.utc)


def choose_collected_at(*candidates) -> datetime | None:
    """First plausible collection time. Later candidates are fallbacks."""
    for value in candidates:
        parsed = plausible_collected_at(value)
        if parsed is not None:
            return parsed
    return None


def _stamp(parsed: datetime) -> str | None:
    if plausible_collected_at(parsed) is None:
        return None
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clock(text: str) -> str | None:
    dated = _DATE1.search(text)
    if dated:
        try:
            parsed = datetime.strptime(
                f"{dated.group(1)} {dated.group(2)} {dated.group(3)} {dated.group(4)}",
                "%b %d %H:%M:%S %Y",
            )
            stamped = _stamp(parsed.replace(tzinfo=timezone.utc))
            if stamped:
                return stamped
        except ValueError:
            pass
    iso = _ISO.search(text)
    if iso:
        stamped = _stamp(datetime(
            int(iso.group(1)), int(iso.group(2)), int(iso.group(3)),
            int(iso.group(4)), int(iso.group(5)), int(iso.group(6)),
            tzinfo=timezone.utc,
        ))
        if stamped:
            return stamped
    stamp = _STAMP.search(text)
    if stamp:
        stamped = _stamp(datetime(
            int(stamp.group(1)), int(stamp.group(2)), int(stamp.group(3)),
            int(stamp.group(4)), int(stamp.group(5)), int(stamp.group(6)),
            tzinfo=timezone.utc,
        ))
        if stamped:
            return stamped
    return None


def _from_contents(text: str) -> dict:
    hostname = None
    machine_id = None
    collected_at = None
    for label, body in _sections(text):
        if "uname" in label or _UNAME.search(body):
            found = _UNAME.search(body)
            if found:
                hostname = hostname or found.group(1)
                machine_id = machine_id or found.group(2).upper()
        if "hostname" in label and "uname" not in label:
            hostname = hostname or _first_host(body)
        if "lsattr" in label or "systemid" in body.lower():
            found = _SYSTEMID.search(body)
            if found and not machine_id:
                machine_id = found.group(1).upper()
        if collected_at is None and ("date" in label or _DATE1.search(body) or _ISO.search(body)):
            collected_at = _clock(body)
    if not hostname or not machine_id:
        found = _UNAME.search(text)
        if found:
            hostname = hostname or found.group(1)
            machine_id = machine_id or found.group(2).upper()
    if not machine_id:
        found = _SYSTEMID.search(text)
        if found:
            machine_id = found.group(1).upper()
    if not hostname:
        found = _HOSTNAME_LINE.search(text)
        if found:
            hostname = found.group(1)
    if collected_at is None:
        collected_at = _clock(text[:4000])
    return {"hostname": hostname, "machine_id": machine_id, "collected_at": collected_at}


def _from_filename(filename: str) -> dict:
    name = (filename or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    match = _FILENAME.match(name)
    if not match:
        return {"hostname": None, "machine_id": None, "collected_at": None}
    stamp = match.group("timestamp")
    collected = _clock(stamp)
    return {"hostname": None, "machine_id": match.group("machine_id"), "collected_at": collected}


def os_level_from(text: str) -> str | None:
    """AIX ``oslevel -s`` (7200-05-07-2538) or a VIOS ``ioslevel`` (4.1.0.10)."""
    for label, body in _sections(text or ""):
        if "oslevel" in label:
            found = _OSLEVEL.search(body)
            if found:
                return found.group(1)
        if "ioslevel" in label:
            found = _IOSLEVEL.search(body)
            if found:
                return found.group(1)
    found = _OSLEVEL.search(text or "")
    return found.group(1) if found else None


def identify_capture(filename: str, text: str) -> dict:
    """Identity for one capture. Contents win; the filename fills the gaps.

    ``source`` is ``contents``, ``filename``, ``contents+filename``, or None
    when the caller has to ask which asset the file belongs to.
    """
    contents = _from_contents(text or "")
    named = _from_filename(filename)
    used_contents = False
    used_filename = False
    merged = {"hostname": None, "machine_id": None, "collected_at": None}
    for key in merged:
        if contents[key]:
            merged[key] = contents[key]
            used_contents = True
        elif named[key]:
            merged[key] = named[key]
            used_filename = True
    if used_contents and used_filename:
        source = "contents+filename"
    elif used_contents:
        source = "contents"
    elif used_filename:
        source = "filename"
    else:
        source = None
    merged["source"] = source
    return merged

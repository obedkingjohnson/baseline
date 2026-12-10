"""Split an aix-snapit capture into the rulebook's Cnn / Vnn sections.

A block is a command, a banner, then the output::

    uname -a
    ################################
    AIX host 2 7 00AABBCCDDEE

Banners are a line of ``#`` or ``*`` (at least ten). ``entstat`` and
``errpt -a`` use a line of ``-`` instead. The same characters also appear
inside command output (``/etc/profile``, ``errpt -a`` record separators,
``vmo -L`` rules). A banner starts a block only when the previous line is
a command. Once a capture has at least one banner, a later command written
with no banner (``netstat -s``, ``iostat -D``, ``errpt``) is a block too.
"""
from __future__ import annotations

import re


_BANNER = re.compile(r"^\s*([#*-])\1{9,}\s*$")
_STANZA = re.compile(r"(?m)^(schedo|vmo|ioo|no|nfso)\s*:\s*$")
# A command with no banner. An lsattr row such as "iostat false ..." is not one:
# the arguments are flags (``iostat -D``) or the line is only the command.
_BARE = re.compile(
    r"^(?:"
    r"date|uname(?:\s+-a)?|hostname|uptime|who(?:\s+-b)?|oslevel(?:\s+-s)?|ioslevel|mount|lspv|lspath"
    r"|errpt(?:\s+-a)?"
    r"|(?:iostat|netstat|vmstat|mpstat|lparstat|svmon|df|no|vmo|ioo|schedo|entstat|lsvg|lssrc|ifconfig)"
    r"(?:\s+-\S+)*"
    r")$"
)

# First token of a line that aix-snapit prints as a command. Output that
# merely mentions one of these words does not start a block unless the
# whole line is the command.
_TOKENS = frozenset({
    "alog", "audit", "bootinfo", "bootlist", "cat", "clfindres", "cllsif",
    "cltopinfo", "date", "df", "emgr", "entstat", "errpt", "fcstat",
    "fget_config", "hostname", "ifconfig", "instfix", "iostat", "ioo",
    "ioscli", "ioslevel", "lparstat", "lppchk", "lsattr", "lscfg", "lsconf",
    "lsdev", "lsdevinfo", "lslv", "lslicense", "lsmcode", "lsmap", "lsmpio",
    "lsnports", "lspath", "lsps", "lspv", "lsslot", "lssrad", "lssrc", "lssec",
    "lsuser", "lsvg", "lvmo", "mount", "mpstat", "netstat", "nfso", "no",
    "odmget", "oslevel", "powermt", "prtconf", "route", "sar", "schedo",
    "svmon", "sysdumpdev", "ulimit", "uname", "uptime", "vmstat", "vmo",
    "vxdmpadm", "who", "whoami",
})


def _command_line(line: str) -> str | None:
    text = " ".join(line.strip().split())
    if not text or text.startswith("#") or len(text) > 300:
        return None
    token = text.split()[0]
    base = token.rsplit("/", 1)[-1]
    if base in _TOKENS or token in _TOKENS:
        return text
    return None


def _next_content(lines: list[str], start: int) -> int:
    index = start
    while index < len(lines) and not lines[index].strip():
        index += 1
    return index


def _delimited(lines: list[str]) -> list[tuple[int, int]]:
    """(command line index, first output line) for banner-delimited commands."""
    found = []
    for index, line in enumerate(lines):
        if _command_line(line) is None:
            continue
        banner = _next_content(lines, index + 1)
        if banner < len(lines) and _BANNER.match(lines[banner]):
            found.append((index, banner + 1))
    return found


def is_snapit(text: str) -> bool:
    """True when the text is an aix-snapit capture rather than prose or JSON."""
    return bool(_delimited((text or "").splitlines()))


def iter_blocks(text: str) -> list[tuple[str, str]]:
    """``(command, output)`` in file order. Empty when this is not snapit."""
    lines = (text or "").splitlines()
    return [
        (command, "\n".join(lines[body_at:end]).strip())
        for command, _command_at, body_at, end in iter_block_spans(lines)
    ]


def iter_block_spans(lines: list[str]) -> list[tuple[str, int, int, int]]:
    """``(command, command line, first output line, end)`` as 0-based line indexes."""
    delimited = _delimited(lines)
    if not delimited:
        return []
    taken = {index for index, _body in delimited}
    bare: list[tuple[int, int]] = []
    for index, line in enumerate(lines):
        if index in taken:
            continue
        command = _command_line(line)
        if command is None or not _BARE.match(command):
            continue
        banner = _next_content(lines, index + 1)
        if banner < len(lines) and _BANNER.match(lines[banner]):
            continue
        bare.append((index, index + 1))
    starts = sorted(delimited + bare)
    spans = []
    for position, (command_at, body_at) in enumerate(starts):
        end = starts[position + 1][0] if position + 1 < len(starts) else len(lines)
        spans.append((_command_line(lines[command_at]) or "", command_at, body_at, end))
    return spans


def command_ids(command: str) -> list[str]:
    """Rulebook section ids whose checks read this command. ``TUNABLES`` is expanded later."""
    low = " ".join(command.lower().split())
    if re.search(r"\|\s*wc\b", low):
        return []
    ids: list[str] = []

    def add(*names: str) -> None:
        for name in names:
            if name not in ids:
                ids.append(name)

    if low.startswith("date"):
        add("C01")
    elif low.startswith("uname"):
        add("C02")
    elif low.startswith("hostname"):
        add("C03")
    elif low.startswith("who") or low.startswith("uptime"):
        add("C09")
    elif low.startswith("oslevel") or low.startswith("instfix"):
        add("C04")
    elif low.startswith("bootinfo") or low.startswith("bootlist"):
        add("C05")
    elif low.startswith("lppchk"):
        add("C06")
    elif low.startswith("lsmcode"):
        add("C07")
    elif low.startswith("sysdumpdev"):
        add("C08")
    elif low.startswith("lslv"):
        if re.search(r"sysdumpdev|dump dev", low) or (re.search(r"\blg_dump", low) and "-l" not in low.split()):
            add("C08")
        else:
            add("C62")
    elif low.startswith("lsattr"):
        if re.search(r"\bsys0\b", low):
            add("C10")
        if re.search(r"\bhdisk", low):
            add("C64")
        if re.search(r"\bfscsi", low):
            add("C66")
        elif re.search(r"\bfcs", low):
            add("C67")
        if re.search(r"\bent\d", low):
            add("C51")
        elif re.search(r"\ben\d", low):
            add("C50")
    elif low.startswith("ulimit"):
        add("C18")
    elif low.startswith("errpt"):
        add("C11")
    elif low.startswith("lssrc"):
        add("C12")
    elif low.startswith("df"):
        add("C13")
    elif low.startswith("mount") or "filesystems" in low:
        add("C14")
    elif low.split()[0].rsplit("/", 1)[-1] == "lsdev":
        add("C15")
    elif low.startswith("prtconf") or low.startswith("lsconf"):
        add("C16")
    elif "ntp.conf" in low:
        add("C19")
    elif low.startswith("lparstat"):
        add("C30" if "-i" in low.split() else "C31")
    elif low.startswith("vmstat"):
        flags = set(low.split())
        add("C44" if "-v" in flags or "-s" in flags else "C32")
    elif low.startswith("mpstat") and "-d" in low.split():
        add("C33")
    elif low.startswith("schedo"):
        add("C34")
    elif low.startswith("svmon"):
        # The page-size rows share column names with vmo -L. Keep them on the
        # memory commands and let vmo own the tunable section.
        add("C40", "C41")
    elif low.startswith("lsps"):
        add("C41")
    elif low.startswith("vmo"):
        add("C42")
    elif low.startswith("lssrad"):
        add("C43")
    elif low.startswith("ifconfig"):
        add("C50")
    elif low.startswith("entstat"):
        add("C52", "V07")
    elif low.startswith("netstat"):
        flags = set(low.split())
        if "-m" in flags:
            add("C53")
        elif "-s" in flags:
            add("C54")
        elif "-r" in flags or "route" in low:
            add("C58")
    elif low == "no" or low.startswith("no "):
        add("C55")
    elif "/etc/hosts" in low:
        add("C56")
    elif "resolv.conf" in low:
        add("C57")
    elif "netsvc.conf" in low or low.startswith("route"):
        add("C58")
    elif low.startswith("lspv"):
        add("C60")
    elif low.startswith("lsvg"):
        # ``lsvg -o | lsvg -il`` lists LVs, ``lsvg -o | lsvg -ip`` lists PVs.
        flags = [token for token in low.split() if token.startswith("-") and token != "-o"]
        add("C62" if any("l" in token for token in flags) else "C61")
    elif low.startswith("lspath"):
        add("C63")
    elif low.startswith("lsmpio"):
        add("C65")
    elif low.startswith("fcstat"):
        add("C67")
    elif low.startswith("iostat"):
        add("C68")
    elif low.startswith("ioo"):
        add("C69")
    elif low.startswith("lvmo"):
        add("C70")
    elif low.startswith("powermt"):
        add("C71")
    elif low.startswith("lssec") or "/etc/security/user" in low:
        add("C80", "C83")
    elif low.startswith("lsuser"):
        add("C81")
    elif "sshd_config" in low:
        add("C82")
    elif "login.cfg" in low:
        add("C83")
    elif "inetd.conf" in low:
        add("C84")
    elif "/etc/profile" in low or "/etc/environment" in low or "$path" in low or low.startswith("umask"):
        add("C85")
    elif "syslog.conf" in low or low.startswith("audit") or "/etc/security/audit" in low:
        add("C86")
    elif "cron.allow" in low or "cron.deny" in low or "at.allow" in low:
        add("C87")
    elif low.startswith("kdb") and "mempsum" in low:
        add("C45")
    elif low.startswith("ioslevel"):
        add("V01")
    elif "lsmap" in low and "npiv" in low:
        add("V06")
    elif "lsmap" in low:
        add("V05")
    elif "lsnports" in low:
        add("V06")
    elif "tunables/nextboot" in low or "tunables/lastboot" in low:
        add("TUNABLES")
    return ids


def _tunable_stanzas(body: str) -> list[tuple[str, str]]:
    parts = _STANZA.split(body)
    if len(parts) < 3:
        return []
    mapping = {"schedo": ("C34",), "vmo": ("C42",), "ioo": ("C69",), "no": ("C55",), "nfso": ("C55",)}
    found: list[tuple[str, str]] = []
    pairs = iter(parts[1:])
    for name, stanza in zip(pairs, pairs):
        for command_id in mapping.get(name, ()):
            found.append((command_id, stanza.strip()))
    return found


def snapit_sections(text: str) -> dict[str, str]:
    """Map Cnn / Vnn ids to the concatenated output of every matching command."""
    grouped: dict[str, list[str]] = {}
    for command, body in iter_blocks(text):
        ids = command_ids(command)
        pieces = _tunable_stanzas(body) if ids == ["TUNABLES"] else [(command_id, body) for command_id in ids]
        for command_id, piece in pieces:
            if piece.strip():
                grouped.setdefault(command_id, []).append(piece.strip())
    return {key: "\n".join(parts).strip() for key, parts in grouped.items()}

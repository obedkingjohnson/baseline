"""Tell a collector tar.gz from a raw command-output file.

Raw output is either an Appendix A capture split by ``##### [Cnn]`` /
``##### [Vnn]`` markers, or an aix-snapit capture whose blocks are a
command line, a ``#`` / ``*`` / ``-`` banner, and the output. The collector
archive is gzip (tar.gz / tgz) and holds the diagnostic JSON.
"""
from __future__ import annotations

import gzip
import io
import re
import tarfile
import zipfile


MARKER = re.compile(r"^#####\s*\[([CV]\d+)\]\s*(.*)$", re.M)
# A capture pasted into an interactive shell keeps the shell's prompts: the
# root prompt ``# `` (or ``$ ``) in front of each command's first output line,
# extra ``# `` for commands that printed nothing, and the continuation prompt
# ``> `` inside for / if / while loops. ``# # > > > ##### [C66] ...``
_PROMPTED_MARKER = re.compile(r"^((?:[#$>] ?)+?)\s*(#####\s*\[[A-Z]+\d*\].*)$")
_LEAD_PROMPTS = re.compile(r"^(?:[#$] )*(?:> ?)+")
GZIP_MAGIC = b"\x1f\x8b"

KIND_ARCHIVE = "collector_archive"
KIND_RAW = "raw_command_output"


def normalize_capture(text: str) -> str:
    """Remove shell prompt residue from a capture pasted into a terminal.

    The line count never changes, so line numbers still point into the raw
    upload. A clean capture comes back unchanged.

    * A marker line keeps only ``##### [Cnn] command``.
    * When the marker carried a root prompt and no loop prompt, the next line
      is that command's first output line and starts with the same prompt.
      One ``# `` is removed, plus any further ``# ... > `` prompt run.
      Output that really starts with ``#`` (``# @(#)48`` in ntp.conf) keeps it.
    """
    if not text or "#####" not in text:
        return text or ""
    lines = text.split("\n")
    changed = False
    for index, line in enumerate(lines):
        match = _PROMPTED_MARKER.match(line.rstrip("\r"))
        if not match:
            continue
        prefix = match.group(1).replace(" ", "")
        lines[index] = match.group(2) + ("\r" if line.endswith("\r") else "")
        changed = True
        if ">" in prefix or index + 1 >= len(lines):
            continue
        following = lines[index + 1]
        if _PROMPTED_MARKER.match(following.rstrip("\r")) or following.startswith("#####"):
            continue
        ps1 = prefix[0] + " "
        if following.startswith(ps1):
            rest = following[len(ps1):]
            lines[index + 1] = _LEAD_PROMPTS.sub("", rest, count=1)
        elif following.rstrip("\r") == prefix[0]:
            lines[index + 1] = ""
    return "\n".join(lines) if changed else text


def has_command_capture(text: str) -> bool:
    """True for Appendix A markers or an aix-snapit command banner."""
    text = normalize_capture(text or "")
    if MARKER.search(text or ""):
        return True
    from services.shared.assessment.snapit import is_snapit
    return is_snapit(text or "")


def looks_like_raw(payload: bytes | str) -> bool:
    if isinstance(payload, bytes):
        if payload.startswith(GZIP_MAGIC):
            return False
        text = payload.decode("utf-8", errors="replace")
    else:
        text = payload
    return has_command_capture(text)


def detect_input(filename: str, payload: bytes, explicit: str | None = None) -> str:
    """Return ``collector_archive`` or ``raw_command_output``.

    ``explicit`` is the uploader's choice: ``auto`` (or empty), ``raw`` or
    ``archive``. An explicit choice wins. Auto uses the gzip magic and the
    marker lines, then the filename.
    """
    choice = (explicit or "auto").strip().lower()
    if choice in {"raw", "raw_command_output", "command", "commands"}:
        return KIND_RAW
    if choice in {"archive", "collector", "collector_archive", "targz", "tar.gz"}:
        return KIND_ARCHIVE
    if payload.startswith(GZIP_MAGIC):
        return KIND_ARCHIVE
    name = (filename or "").lower().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if name.endswith(".tar.gz") or name.endswith(".tgz") or name.endswith(".gz") or name.endswith(".zip"):
        return KIND_ARCHIVE
    if opens_as_tar(payload) or zipfile.is_zipfile(io.BytesIO(payload)):
        return KIND_ARCHIVE
    # Customer captures keep whatever name they were saved under, including
    # dotted names such as aix-snapit.host_date and names with no extension.
    # The parsers report not-collected per check when markers are absent.
    return KIND_RAW


def labeled_sections(text: str) -> list[tuple[str, str]]:
    """``(command label, body)`` for Appendix A markers or an aix-snapit capture."""
    text = normalize_capture(text or "")
    matches = list(MARKER.finditer(text or ""))
    if matches:
        found: list[tuple[str, str]] = []
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            found.append(((match.group(2) or "").lower(), text[match.end():end]))
        return found
    from services.shared.assessment.snapit import iter_blocks
    return [(command.lower(), body) for command, body in iter_blocks(text or "")]


def marker_section_ids(marker_id: str, label: str) -> list[str]:
    """Catalog ids for one ``##### [Cnn] command`` block.

    Collector scripts do not all number Appendix A the same way. The localhost
    and labhost captures put ``vmstat -v`` under C69, ``ioo`` under C70,
    ``lvmo`` under C74, ``netstat -s`` under C53 and ``/etc/inetd.conf`` under
    C85, where the catalog reads C44, C69, C70, C54 and C84. The command on
    the marker line is the reliable part, so a recognised command is filed
    under the ids the catalog reads it from (the same table aix-snapit uses).
    An unrecognised command keeps the number on the marker.
    """
    from services.shared.assessment.snapit import command_ids

    ids = command_ids(label or "") if (label or "").strip() else []
    if not ids or ids == ["TUNABLES"]:
        return [marker_id]
    return ids


def split_markers(text: str) -> dict[str, str]:
    """Map command id (C13, V01) to the concatenated body of its blocks.

    Appendix A markers win when they are present. An aix-snapit capture is
    mapped onto the same ids from the command that introduced each block.
    """
    text = normalize_capture(text or "")
    matches = list(MARKER.finditer(text))
    if matches:
        sections: dict[str, list[str]] = {}
        for index, match in enumerate(matches):
            start = match.end()
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            for section_id in marker_section_ids(match.group(1), match.group(2)):
                sections.setdefault(section_id, []).append(text[start:end].strip())
        return {key: "\n".join(parts).strip() for key, parts in sections.items()}
    from services.shared.assessment.snapit import snapit_sections
    return snapit_sections(text)


def _marked_text(data: bytes) -> str:
    """Plain command text, or the same text after one gzip layer."""
    if data.startswith(GZIP_MAGIC):
        try:
            data = gzip.decompress(data)
        except OSError:
            return ""
    text = data.decode("utf-8", errors="replace")
    return text if has_command_capture(text) else ""


def opens_as_tar(payload: bytes) -> bool:
    try:
        with tarfile.open(fileobj=io.BytesIO(payload), mode="r:*") as tar:
            tar.getmembers()
        return True
    except tarfile.TarError:
        return False


def _tar_command_text(payload: bytes) -> str:
    chunks: list[str] = []
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:*") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            name = member.name
            if "/._" in name or name.split("/")[-1].startswith("._") or "__MACOSX" in name:
                continue
            extracted = tar.extractfile(member)
            if extracted is None:
                continue
            found = _marked_text(extracted.read())
            if found:
                chunks.append(found)
    return "\n".join(chunks)


def recover_collection(payload: bytes) -> str:
    """Raw command text stored as the upload, or '' when the file is JSON only.

    A ``.tar.gz`` starts with gzip magic, but gunzipping it yields the tar
    itself, not the command files. Open the archive first and read every
    member, including nested paths and a gzipped member. A lone gzip of the
    command text is accepted only when the bytes are not a tar.
    """
    if not payload:
        return ""
    if opens_as_tar(payload):
        return _tar_command_text(payload)
    direct = _marked_text(payload)
    if direct:
        return direct
    if zipfile.is_zipfile(io.BytesIO(payload)):
        chunks = []
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            for name in archive.namelist():
                base = name.split("/")[-1]
                if not base or base.startswith("._") or "__MACOSX" in name:
                    continue
                found = _marked_text(archive.read(name))
                if found:
                    chunks.append(found)
        return "\n".join(chunks)
    return ""


def text_from_archive(payload: bytes) -> str:
    """Pull any archive member that already contains ##### markers.

    Some collectors drop the raw capture next to the JSON. When they do,
    the rulebook grades that text. A JSON-only archive returns an empty string.
    """
    try:
        with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as tar:
            chunks: list[str] = []
            for member in tar.getmembers():
                if not member.isfile():
                    continue
                name = member.name.lower()
                if name.endswith(".json") or "/._" in name or name.split("/")[-1].startswith("._"):
                    continue
                extracted = tar.extractfile(member)
                if extracted is None:
                    continue
                data = extracted.read()
                decoded = data.decode("utf-8", errors="replace")
                if has_command_capture(decoded):
                    chunks.append(decoded)
            return "\n".join(chunks)
    except tarfile.TarError:
        return ""

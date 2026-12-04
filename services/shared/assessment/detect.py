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
GZIP_MAGIC = b"\x1f\x8b"

KIND_ARCHIVE = "collector_archive"
KIND_RAW = "raw_command_output"


def has_command_capture(text: str) -> bool:
    """True for Appendix A markers or an aix-snapit command banner."""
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
    matches = list(MARKER.finditer(text or ""))
    if matches:
        found: list[tuple[str, str]] = []
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            found.append(((match.group(2) or "").lower(), text[match.end():end]))
        return found
    from services.shared.assessment.snapit import iter_blocks
    return [(command.lower(), body) for command, body in iter_blocks(text or "")]


def split_markers(text: str) -> dict[str, str]:
    """Map command id (C13, V01) to the concatenated body of its blocks.

    Appendix A markers win when they are present. An aix-snapit capture is
    mapped onto the same ids from the command that introduced each block.
    """
    matches = list(MARKER.finditer(text))
    if matches:
        sections: dict[str, list[str]] = {}
        for index, match in enumerate(matches):
            start = match.end()
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            sections.setdefault(match.group(1), []).append(text[start:end].strip())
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

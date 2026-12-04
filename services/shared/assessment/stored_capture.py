"""Find the raw capture that belongs to an upload, including older stored files.

Historical analyses kept the threshold score in the database and left the
command text in the uploaded object. That object is ``bucket/key`` in the
object store, or an absolute path when the store is the NFS mount
``/mnt/nfs_data``. Splitting an absolute path on the first slash made the
bucket empty, so the file was never opened.
"""
from __future__ import annotations

import os
from collections.abc import Callable

from services.shared.assessment.detect import (
    KIND_ARCHIVE,
    KIND_RAW,
    detect_input,
    has_command_capture,
    recover_collection,
)
from services.shared.assessment.engine import assess
from services.shared.assessment.present import to_analysis_result

NFS_ROOTS = ("/mnt/nfs_data", "/data")


def split_object_location(path: str) -> tuple:
    """``('file', absolute)`` or ``('object', bucket, key)`` or ``('missing',)``."""
    if not path:
        return ("missing",)
    if path.startswith("/"):
        return ("file", path)
    bucket, sep, key = path.partition("/")
    if not sep or not bucket or not key:
        return ("missing",)
    return ("object", bucket, key)


def read_stored_upload(path: str | None, download: Callable[[str, str], bytes] | None = None) -> bytes | None:
    """Bytes of the uploaded file, or None when storage does not have it."""
    kind, *rest = split_object_location(path or "")
    if kind == "file":
        file_path = rest[0]
        if os.path.isfile(file_path):
            with open(file_path, "rb") as handle:
                return handle.read()
        return None
    if kind != "object":
        return None
    bucket, key = rest
    for root in NFS_ROOTS:
        candidate = os.path.join(root, bucket, key)
        if os.path.isfile(candidate):
            with open(candidate, "rb") as handle:
                return handle.read()
    if download is None:
        return None
    try:
        return download(bucket, key)
    except Exception:
        return None


def should_regrade_collection(collection: str | None, parsed: dict | None, input_kind: str | None) -> bool:
    """True when stored text is a command capture that exclusions should regrade.

    A JSON collector analysis keeps its parsed metrics. A section that happens
    to contain command markers is not a raw capture, and exclusions recalculate
    that row from the stored metrics instead.
    """
    text = (collection or "").strip()
    metrics = parsed if isinstance(parsed, dict) else {}
    assessment = metrics.get("assessment") if isinstance(metrics.get("assessment"), dict) else {}
    kind = (input_kind or "collector_archive").strip()
    if assessment.get("score_model") and has_command_capture(text):
        return True
    if kind == "raw_command_output" and has_command_capture(text):
        return True
    categories = metrics.get("categories")
    if isinstance(categories, dict) and categories and not assessment.get("score_model"):
        return False
    if not has_command_capture(text):
        return False
    if text[0] in '{["':
        return False
    return True


def plan_file_rescore(payload: bytes | None, raw_sections: dict | None, filename: str,
                      explicit: str | None, config) -> dict | None:
    """Rulebook result for a stored raw file, or None for a JSON-only archive.

    ``payload`` is the original upload. ``raw_sections`` is what the old
    analysis saved. A JSON archive that does not contain command markers
    stays None so its threshold score is left alone.
    """
    sections = raw_sections if isinstance(raw_sections, dict) else {}
    stored = str(sections.get("collection") or "")
    kind = KIND_RAW
    text = ""
    if payload:
        detected = detect_input(filename or "", payload, explicit)
        if detected == KIND_ARCHIVE:
            text = recover_collection(payload)
            if not text.strip():
                return None
            kind = KIND_RAW if payload[:2] == b"\x1f\x8b" and not opens_as_tar(payload) else KIND_ARCHIVE
        else:
            text = payload.decode("utf-8", errors="replace")
            kind = KIND_RAW
    elif has_command_capture(stored):
        text = stored
        kind = KIND_RAW
    if not text.strip() or not has_command_capture(text):
        return None
    result = to_analysis_result(assess(text, config), input_kind=kind)
    result["raw_sections"] = {"collection": text}
    return result


def opens_as_tar(payload: bytes) -> bool:
    from services.shared.assessment.detect import opens_as_tar as _opens
    return _opens(payload)

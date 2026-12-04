"""Eye-icon preview: tar.gz JSON, raw JSON, and plain command captures."""
import gzip
import io
import json
import tarfile
import time

import pytest

from app.services import json_analysis as ja


def _targz(payload: dict, member: str = "report.json") -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        body = json.dumps(payload).encode()
        info = tarfile.TarInfo(member)
        info.size = len(body)
        tar.addfile(info, io.BytesIO(body))
    return buf.getvalue()


DIAGNOSTIC = {
    "schema_version": "1.0",
    "machine": {"hostname": "aix-lab-01", "id": "adc", "os": "aix"},
    "summary": {"overall_status": "healthy"},
}

SNAP = (
    "##### [C01] uname -a\n"
    "AIX aix-lab-01 1 7 00AABBCCDDEE\n"
    "##### [C13] oslevel -s\n"
    "7200-05-03-2148\n"
)


def test_preview_targz_and_tgz_return_extracted_json():
    archive = _targz(DIAGNOSTIC)
    assert archive[:2] == b"\x1f\x8b"
    preview = ja.preview_stored_bytes(archive)
    assert preview == {"format": "json", "content": DIAGNOSTIC}
    # .tgz is the same gzip tar; the bytes, not the name, decide the format.
    assert ja.preview_stored_bytes(archive)["content"]["machine"]["hostname"] == "aix-lab-01"


def test_archive_without_json_still_raises():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        body = b"not json"
        info = tarfile.TarInfo("note.txt")
        info.size = len(body)
        tar.addfile(info, io.BytesIO(body))
    with pytest.raises(ja.TarGzExtractionError, match="does not contain a .json"):
        ja.preview_stored_bytes(buf.getvalue())


def test_archive_with_invalid_json_still_raises():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        body = b"{not json"
        info = tarfile.TarInfo("report.json")
        info.size = len(body)
        tar.addfile(info, io.BytesIO(body))
    with pytest.raises(ja.TarGzExtractionError, match="not valid JSON"):
        ja.preview_stored_bytes(buf.getvalue())


def test_raw_json_and_plain_captures_skip_tar(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("raw files must not be opened as tar.gz")

    monkeypatch.setattr(ja.tarfile, "open", boom)

    raw_json = b'\xef\xbb\xbf\n{"schema_version":"1.0","machine":{"hostname":"json-host"}}\n'
    parsed = ja.preview_stored_bytes(raw_json)
    assert parsed["format"] == "json"
    assert parsed["content"]["machine"]["hostname"] == "json-host"

    assert ja.preview_stored_bytes(b"[1, 2]") == {"format": "json", "content": [1, 2]}

    plain = ja.preview_stored_bytes(SNAP.encode())
    assert plain == {"format": "text", "content": SNAP}

    broken = ja.preview_stored_bytes(b"{this is not json, just a note\n")
    assert broken["format"] == "text"
    assert broken["content"].startswith("{this is not json")

    replaced = ja.preview_stored_bytes("##### [C01] line\n".encode() + b"\xff\xfe" + b"\nstill here\n")
    assert replaced["format"] == "text"
    assert "\ufffd" in replaced["content"]
    assert "still here" in replaced["content"]

    assert ja.preview_stored_bytes(b"") == {"format": "text", "content": ""}


def test_gzip_wrapped_text_is_previewed_as_text():
    blob = gzip.compress(SNAP.encode())
    preview = ja.preview_stored_bytes(blob)
    assert preview == {"format": "text", "content": SNAP}


def test_gzip_of_a_tar_that_will_not_open_keeps_the_archive_error():
    inner = bytearray(300)
    inner[257:262] = b"ustar"
    blob = gzip.compress(bytes(inner))
    with pytest.raises(ja.TarGzExtractionError, match="Failed to open archive as tar.gz"):
        ja.preview_stored_bytes(blob)


def test_truncated_gzip_header_keeps_the_archive_error():
    with pytest.raises(ja.TarGzExtractionError, match="Failed to open archive as tar.gz"):
        ja.preview_stored_bytes(b"\x1f\x8bnot-a-real-gzip")


def test_large_raw_capture_previews_without_opening_tar(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("a plain capture must not be opened as tar.gz")

    monkeypatch.setattr(ja.tarfile, "open", boom)
    line = "##### [C01] snapit\n" + ("metric 12 34\n" * 10)
    raw = line * ((5 * 1024 * 1024) // len(line) + 1)
    assert len(raw) >= 5 * 1024 * 1024
    started = time.perf_counter()
    preview = ja.preview_stored_bytes(raw.encode())
    elapsed = time.perf_counter() - started
    assert preview["format"] == "text"
    assert preview["content"] == raw
    assert len(preview["content"]) == len(raw)
    assert elapsed < 3

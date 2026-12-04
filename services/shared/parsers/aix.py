"""AIX capture parser.

Appendix A captures (``##### [Cnn]`` / ``##### [Vnn]``) are read first.
An aix-snapit capture that uses ``####`` section dividers is the fallback.
A collector ``.tar.gz`` of JSON is recognised and left for the JSON path
when it has no command text.
"""
from __future__ import annotations

from typing import Any

from services.shared.assessment.config import config_from_payload
from services.shared.assessment.detect import (
    KIND_ARCHIVE,
    detect_input,
    has_command_capture,
    recover_collection,
)
from services.shared.assessment.engine import assess
from services.shared.assessment.present import to_analysis_result
from services.shared.assessment.snapit import is_snapit


class AixParser:
    platform = "aix"
    label = "IBM AIX and VIOS"

    def detect(self, filename: str, payload: bytes) -> bool:
        kind = detect_input(filename, payload or b"", None)
        if kind == KIND_ARCHIVE:
            text = recover_collection(payload or b"")
            return bool(text.strip()) and (has_command_capture(text) or is_snapit(text))
        text = (payload or b"").decode("utf-8", errors="replace")
        return has_command_capture(text) or is_snapit(text) or "aix" in (filename or "").lower()

    def parse(self, filename: str, payload: bytes, *, config: Any = None) -> dict:
        kind = detect_input(filename, payload or b"", None)
        if kind == KIND_ARCHIVE:
            text = recover_collection(payload or b"")
        else:
            text = (payload or b"").decode("utf-8", errors="replace")
            kind = "raw_command_output"
        if not text.strip():
            return {}
        graded = assess(text, config or config_from_payload({}))
        result = to_analysis_result(graded, input_kind=kind, filename_machine_id="")
        result["raw_sections"] = {"collection": text}
        result["platform"] = self.platform
        return result

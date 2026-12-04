"""Parser plugin contract.

A platform parser decides whether a capture belongs to it and turns the
bytes into the analysis document the rest of Baseline already stores.
"""
from __future__ import annotations

from typing import Any, Protocol


class CaptureParser(Protocol):
    platform: str
    label: str

    def detect(self, filename: str, payload: bytes) -> bool:
        """True when this parser should handle the upload."""

    def parse(self, filename: str, payload: bytes, *, config: Any = None) -> dict:
        """Return an analysis result, or an empty dict when nothing was graded."""

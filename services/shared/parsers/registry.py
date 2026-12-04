"""In-process registry of capture parsers."""
from __future__ import annotations

from typing import Iterable

from services.shared.parsers.base import CaptureParser

_PARSERS: list[CaptureParser] = []


def register(parser: CaptureParser) -> CaptureParser:
    if any(existing.platform == parser.platform for existing in _PARSERS):
        raise ValueError(f"A parser for {parser.platform} is already registered.")
    _PARSERS.append(parser)
    return parser


def clear() -> None:
    _PARSERS.clear()


def parsers() -> list[CaptureParser]:
    _ensure_builtins()
    return list(_PARSERS)


def get_parser(platform: str) -> CaptureParser:
    for parser in parsers():
        if parser.platform == platform:
            return parser
    raise KeyError(platform)


def detect_parser(filename: str, payload: bytes) -> CaptureParser | None:
    for parser in parsers():
        if parser.detect(filename, payload):
            return parser
    return None


def list_platforms() -> list[dict[str, str]]:
    return [{"platform": parser.platform, "label": parser.label} for parser in parsers()]


def _ensure_builtins() -> None:
    if _PARSERS:
        return
    from services.shared.parsers.aix import AixParser

    register(AixParser())


def install(extra: Iterable[CaptureParser] = ()) -> None:
    """Register built-ins, then any extra parsers a deployment added."""
    _ensure_builtins()
    for parser in extra:
        if not any(existing.platform == parser.platform for existing in _PARSERS):
            register(parser)

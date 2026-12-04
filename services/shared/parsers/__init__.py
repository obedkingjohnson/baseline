"""Capture parsers.

AIX ships today. Register another platform with ``register`` and it will be
offered on upload. See docs/parsers.md.
"""
from services.shared.parsers.aix import AixParser
from services.shared.parsers.base import CaptureParser
from services.shared.parsers.registry import (
    detect_parser,
    get_parser,
    install,
    list_platforms,
    parsers,
    register,
)

# Names kept so older notes that mention the parser package still import.
BaseParser = AixParser
auto_detect = detect_parser

__all__ = [
    "AixParser",
    "BaseParser",
    "CaptureParser",
    "auto_detect",
    "detect_parser",
    "get_parser",
    "install",
    "list_platforms",
    "parsers",
    "register",
]

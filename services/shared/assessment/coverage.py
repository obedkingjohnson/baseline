"""Which lines of a raw capture fed no graded check ("Unread lines").

The file is cut into command sections exactly as the grader cuts it:
``##### [Cnn] command`` markers for an Appendix A capture, command banners
for aix-snapit. A section counts as read when at least one check that reads
its section id was collected (graded from it). Everything else is unread:

* text before the first command, or after ``##### [END]``;
* a command no rulebook check reads (``lslicense``, ``vfcstat``, ``audit config``);
* a command whose checks could not grade it (the output was empty or in a
  layout the handler did not recognise, so the check stayed Not collected).

Line numbers are 1-based and point into the stored upload text, which is the
same text shown under Raw Command Output. Blank lines at the edges of a block
are trimmed and are never counted as unread.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from services.shared.assessment.catalog import COMMANDS_FOR
from services.shared.assessment.detect import marker_section_ids, normalize_capture

_ANY_MARKER = re.compile(r"^#####\s*\[([A-Z]+\d*)\]\s*(.*)$")
_TUNABLE_IDS = ("C34", "C42", "C69", "C55")
_READ_BY_CATALOG = frozenset(section for sections in COMMANDS_FOR.values() for section in sections)

MAX_BLOCK_LINES = 400
MAX_STORED_LINES = 4000

REASON_OUTSIDE = "Outside any command section."
REASON_UNUSED = "No rulebook check reads this command."
REASON_UNPARSED = "The checks that read this command could not grade this output."


def _sections_appendix(lines: list[str]) -> list[tuple[int, int, str, list[str]]]:
    """``(start, end, label, ids)`` per marker. ``end`` is exclusive."""
    marks = []
    for index, line in enumerate(lines):
        match = _ANY_MARKER.match(line.rstrip("\r"))
        if match:
            marker_id, label = match.group(1), match.group(2).strip()
            ids = marker_section_ids(marker_id, label) if re.fullmatch(r"[CV]\d+", marker_id) else []
            marks.append((index, f"[{marker_id}] {label}".strip(), ids))
    sections = []
    for position, (start, label, ids) in enumerate(marks):
        end = marks[position + 1][0] if position + 1 < len(marks) else len(lines)
        sections.append((start, end, label, ids))
    return sections


def _sections_snapit(lines: list[str]) -> list[tuple[int, int, str, list[str]]]:
    from services.shared.assessment.snapit import command_ids, iter_block_spans

    sections = []
    for command, command_at, _body_at, end in iter_block_spans(lines):
        ids = command_ids(command)
        if ids == ["TUNABLES"]:
            ids = list(_TUNABLE_IDS)
        sections.append((command_at, end, command, ids))
    return sections


def unread_summary(text: str, collected_check_ids: Iterable[str]) -> dict[str, Any]:
    """``{total_lines, unread_lines, blocks: [{start, end, count, command, reason, text}]}``."""
    raw = text or ""
    raw_lines = raw.split("\n")
    if raw_lines and raw_lines[-1] == "":
        raw_lines.pop()
    lines = normalize_capture(raw).split("\n")[: len(raw_lines)]
    consumed: set[str] = set()
    for check_id in collected_check_ids:
        consumed.update(COMMANDS_FOR.get(check_id, ()))

    sections = _sections_appendix(lines)
    if not sections:
        sections = _sections_snapit(lines)

    # owner[i] is the section index for line i, or -1 outside every section.
    owner = [-1] * len(lines)
    for number, (start, end, _label, _ids) in enumerate(sections):
        for index in range(start, end):
            owner[index] = number
    # After an [END] marker nothing is a command section.
    section_read = []
    section_reason = []
    for start, end, label, ids in sections:
        if label.startswith("[END]"):
            section_read.append(False)
            section_reason.append(REASON_OUTSIDE)
        elif any(section in consumed for section in ids):
            section_read.append(True)
            section_reason.append("")
        elif any(section in _READ_BY_CATALOG for section in ids):
            section_read.append(False)
            section_reason.append(REASON_UNPARSED)
        else:
            section_read.append(False)
            section_reason.append(REASON_UNUSED)

    blocks: list[dict[str, Any]] = []
    unread_lines = 0
    stored = 0
    index = 0
    while index < len(lines):
        number = owner[index]
        is_read = number >= 0 and section_read[number]
        if is_read or not lines[index].strip():
            index += 1
            continue
        start = index
        while index < len(lines) and owner[index] == number and not (number >= 0 and section_read[number]):
            index += 1
        end = index
        while end > start and not lines[end - 1].strip():
            end -= 1
        count = end - start
        unread_lines += count
        keep = max(0, min(count, MAX_BLOCK_LINES, MAX_STORED_LINES - stored))
        stored += keep
        body = [line.rstrip("\r") for line in raw_lines[start:start + keep]]
        blocks.append({
            "start": start + 1,
            "end": end,
            "count": count,
            "command": sections[number][2] if number >= 0 else None,
            "reason": section_reason[number] if number >= 0 else REASON_OUTSIDE,
            "text": "\n".join(body),
            "truncated": keep < count,
        })
    return {"total_lines": len(raw_lines), "unread_lines": unread_lines, "blocks": blocks}

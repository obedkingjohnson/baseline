"""Rulebook grades and roll-up.

Critical beats Moderate beats Low beats Pass. Info never changes a result.
Not collected is not a failure and does not change a result.
"""
from __future__ import annotations

from enum import Enum
from typing import Iterable


class Grade(str, Enum):
    CRITICAL = "Critical"
    MODERATE = "Moderate"
    LOW = "Low"
    PASS = "Pass"
    INFO = "Info"
    NOT_COLLECTED = "Not collected"


# Higher is worse. Info and Not collected sit below Pass so they never win
# a roll-up that also contains a real grade.
_RANK = {
    Grade.CRITICAL: 5,
    Grade.MODERATE: 4,
    Grade.LOW: 3,
    Grade.PASS: 2,
    Grade.INFO: 1,
    Grade.NOT_COLLECTED: 0,
}

_AFFECTING = (Grade.CRITICAL, Grade.MODERATE, Grade.LOW, Grade.PASS)


def rollup(grades: Iterable[Grade | str]) -> Grade:
    """Highest affecting grade. Info alone stays Info. Nothing collected stays Not collected."""
    parsed = [_as_grade(g) for g in grades]
    affecting = [g for g in parsed if g in _AFFECTING]
    if affecting:
        return max(affecting, key=lambda g: _RANK[g])
    if any(g is Grade.INFO for g in parsed):
        return Grade.INFO
    return Grade.NOT_COLLECTED


def _as_grade(value: Grade | str) -> Grade:
    if isinstance(value, Grade):
        return value
    return Grade(str(value))


def status_for(grade: Grade | str) -> str:
    """Map a rulebook grade onto the platform's existing status vocabulary.

    Low and Pass are healthy: they do not fail the percentage. Moderate is
    the existing warning band. The numeric score is not derived from this
    label; see scoring.health_percent.
    """
    grade = _as_grade(grade)
    if grade is Grade.CRITICAL:
        return "critical"
    if grade is Grade.MODERATE:
        return "warning"
    if grade in (Grade.LOW, Grade.PASS):
        return "healthy"
    if grade is Grade.INFO:
        return "informational"
    return "not_assessed"

"""Collected-only, equal-weight health percentage.

Only checks that were actually collected and graded (not Info, not
not-collected) are in the denominator. Each of those checks counts once,
whatever its category and however far past a threshold it sits. A check
fails when its grade is in the configured fail set. The default fail set
is Critical and Moderate: Low and Pass count as collected passes, Info is
excluded, and a disabled check is excluded while its stored grade is kept.
"""
from __future__ import annotations

from typing import Iterable, Sequence

from services.shared.assessment.grades import Grade


DEFAULT_FAIL_GRADES = frozenset({Grade.CRITICAL.value, Grade.MODERATE.value})
DEFAULT_ALERT_GRADES = frozenset({Grade.CRITICAL.value, Grade.MODERATE.value})


def _grade_name(grade: Grade | str) -> str:
    return grade.value if isinstance(grade, Grade) else str(grade)


def health_percent(
    checks: Sequence,
    *,
    fail_grades: Iterable[str] | None = None,
) -> int | None:
    """Return 0-100, or None when nothing collected counts.

    ``checks`` are objects with ``grade``, ``collected``, ``info_only`` and
    ``enabled`` (missing ``enabled`` means the check is enabled).
    """
    failing = {_grade_name(g) for g in (fail_grades if fail_grades is not None else DEFAULT_FAIL_GRADES)}
    counted = []
    for check in checks:
        if not getattr(check, "enabled", True):
            continue
        if not getattr(check, "collected", False):
            continue
        if getattr(check, "info_only", False):
            continue
        name = _grade_name(check.grade)
        if name in (Grade.INFO.value, Grade.NOT_COLLECTED.value):
            continue
        counted.append(name)
    if not counted:
        return None
    bad = sum(1 for name in counted if name in failing)
    return int(round(100 * (len(counted) - bad) / len(counted)))


def counted_totals(checks: Sequence, *, fail_grades: Iterable[str] | None = None) -> dict:
    failing = {_grade_name(g) for g in (fail_grades if fail_grades is not None else DEFAULT_FAIL_GRADES)}
    collected = 0
    bad = 0
    disabled = 0
    for check in checks:
        if not getattr(check, "enabled", True):
            disabled += 1
            continue
        if not getattr(check, "collected", False) or getattr(check, "info_only", False):
            continue
        name = _grade_name(check.grade)
        if name in (Grade.INFO.value, Grade.NOT_COLLECTED.value):
            continue
        collected += 1
        if name in failing:
            bad += 1
    return {"collected": collected, "failing": bad, "disabled": disabled}

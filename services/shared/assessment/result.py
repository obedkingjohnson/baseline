"""One check's graded outcome."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from services.shared.assessment.catalog import BY_ID
from services.shared.assessment.grades import Grade, rollup


@dataclass
class Issue:
    check_id: str
    object: str
    attribute: str
    value: Any
    grade: Grade
    band: str
    interpretation: str
    action: str
    evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "object": self.object,
            "attribute": self.attribute,
            "value": self.value,
            "grade": self.grade.value,
            "band": self.band,
            "interpretation": self.interpretation,
            "action": self.action,
            "evidence": list(self.evidence),
        }


@dataclass
class CheckResult:
    check_id: str
    title: str
    category: str
    grade: Grade
    collected: bool
    info_only: bool
    enabled: bool
    issues: list[Issue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "title": self.title,
            "category": self.category,
            "grade": self.grade.value,
            "collected": self.collected,
            "info_only": self.info_only,
            "enabled": self.enabled,
            "issues": [i.to_dict() for i in self.issues],
        }


def issue(check_id: str, obj: str, attribute: str, value: Any, grade: Grade, band: str,
          interpretation: str, action: str, evidence: list[str] | None = None) -> Issue:
    return Issue(check_id, obj, attribute, value, grade, band, interpretation, action, evidence or [])


def finish(check_id: str, issues: list[Issue], *, collected: bool = True, enabled: bool = True) -> CheckResult:
    meta = BY_ID[check_id]
    info_only = bool(meta["info_only"])
    if not collected:
        grade = Grade.NOT_COLLECTED
    elif info_only:
        grade = Grade.INFO if issues else Grade.NOT_COLLECTED
    else:
        grade = rollup(i.grade for i in issues) if issues else Grade.PASS
    return CheckResult(
        check_id=check_id,
        title=meta["title"],
        category=meta["category"],
        grade=grade,
        collected=collected,
        info_only=info_only,
        enabled=enabled,
        issues=issues,
    )


def missing(check_id: str, reason: str) -> CheckResult:
    return finish(check_id, [issue(
        check_id, "host", "collection", reason, Grade.INFO, "not collected",
        "Command output was not in this upload.", "Re-run the collection for this check.",
        [reason],
    )], collected=False)

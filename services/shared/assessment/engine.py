"""Run the rulebook over one host collection."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
import re

from services.shared.assessment.catalog import CHECKS, COMMANDS_FOR
from services.shared.assessment.config import AssessmentConfig
from services.shared.assessment.detect import normalize_capture, split_markers
from services.shared.assessment.grades import Grade, rollup
from services.shared.assessment.identity import identify_capture, os_level_from
from services.shared.assessment.handlers import HANDLERS
from services.shared.assessment.result import CheckResult, missing
from services.shared.assessment.scoring import counted_totals, health_percent


@dataclass
class Assessment:
    checks: list[CheckResult]
    config: AssessmentConfig
    identity: dict = field(default_factory=dict)
    # Raw lines that fed no graded check. See coverage.unread_summary.
    unread: dict | None = None
    # Command id -> output, kept so the Performance page can read every figure.
    sections: dict = field(default_factory=dict)

    def visible(self) -> list[CheckResult]:
        """Enabled checks. Disabled checks stay on ``checks`` so they can be restored."""
        return [check for check in self.checks if check.enabled and self.config.is_enabled(check.check_id)]

    @property
    def score(self) -> int | None:
        return health_percent(self.visible(), fail_grades=self.config.fail_grades)

    @property
    def host_grade(self) -> Grade:
        return rollup(check.grade for check in self.visible() if check.collected)

    def categories(self) -> dict[str, Grade]:
        grouped: dict[str, list[Grade]] = {}
        for check in self.visible():
            grouped.setdefault(check.category, []).append(check.grade if check.collected else Grade.NOT_COLLECTED)
        return {name: rollup(grades) for name, grades in grouped.items()}

    def totals(self) -> dict:
        return counted_totals(self.checks, fail_grades=self.config.fail_grades)


def _text_for(check_id: str, sections: dict[str, str], whole: str) -> str:
    parts = [sections[cmd] for cmd in COMMANDS_FOR[check_id] if sections.get(cmd)]
    if parts:
        return "\n".join(parts)
    # A single-check sample has no markers. Grade it only when the caller
    # passed that check's own text through evaluate_check.
    return ""


def _identity(text: str) -> dict:
    from services.shared.assessment.ip_address import format_ip_addresses, ip_addresses_from

    found = identify_capture("", text)
    return {
        "hostname": found["hostname"],
        "machine_id": found["machine_id"],
        "collected_at": found["collected_at"],
        "os_level": os_level_from(text),
        "ip_address": format_ip_addresses(ip_addresses_from(text)),
    }


def _collected_on(text: str, fallback: date | None) -> date | None:
    match = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if match and "oslevel" not in text[max(0, match.start() - 20):match.start()]:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return fallback
    parsed = re.search(
        r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{1,2}).{1,12}(\d{4})",
        text,
    )
    if parsed:
        try:
            return datetime.strptime(f"{parsed.group(1)} {parsed.group(2)} {parsed.group(3)}", "%b %d %Y").date()
        except ValueError:
            return fallback
    return fallback


def assess(text: str, config: AssessmentConfig | None = None) -> Assessment:
    """Grade a full capture.

    Appendix A blocks are split on ``##### [Cnn]`` markers. An aix-snapit
    capture is split on its command banners and mapped onto those same ids.

    A check whose commands are absent is Not collected. It is excluded from
    the percentage and does not fail the host.
    """
    cfg = config or AssessmentConfig()
    raw_text = text or ""
    text = normalize_capture(raw_text)
    sections = split_markers(text)
    if cfg.assessed_on is None:
        cfg.assessed_on = _collected_on(text, None)
    checks: list[CheckResult] = []
    for spec in CHECKS:
        blob = _text_for(spec["id"], sections, text)
        if not blob.strip():
            result = missing(spec["id"], "command output not in this collection")
        else:
            result = HANDLERS[spec["id"]](blob, cfg)
        result.enabled = cfg.is_enabled(spec["id"])
        checks.append(result)
    from services.shared.assessment.coverage import unread_summary

    unread = unread_summary(raw_text, [check.check_id for check in checks if check.collected])
    return Assessment(checks=checks, config=cfg, identity=_identity(text), unread=unread, sections=sections)


def evaluate_check(check_id: str, text: str, config: AssessmentConfig | None = None) -> CheckResult:
    """Grade one check from its own sample or command output."""
    cfg = config or AssessmentConfig()
    result = HANDLERS[check_id](text, cfg)
    result.enabled = cfg.is_enabled(check_id)
    return result

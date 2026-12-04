"""AIX and VIOS health assessment, rulebook v4.1."""

from services.shared.assessment.config import RULEBOOK_VERSION, AssessmentConfig, config_from_payload
from services.shared.assessment.detect import KIND_ARCHIVE, KIND_RAW, detect_input, looks_like_raw
from services.shared.assessment.engine import Assessment, assess, evaluate_check
from services.shared.assessment.identity import identify_capture
from services.shared.assessment.present import alert_findings, to_analysis_result
from services.shared.assessment.scoring import health_percent

__all__ = [
    "RULEBOOK_VERSION",
    "Assessment",
    "AssessmentConfig",
    "KIND_ARCHIVE",
    "KIND_RAW",
    "alert_findings",
    "assess",
    "config_from_payload",
    "detect_input",
    "evaluate_check",
    "health_percent",
    "identify_capture",
    "looks_like_raw",
    "to_analysis_result",
]

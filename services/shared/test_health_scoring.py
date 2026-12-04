"""Checks for metric scoring and threshold re-evaluation."""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

from services.shared.health_scoring import (  # noqa: E402
    health_grade,
    health_grade_from,
    health_grade_label,
    align_score,
    asset_score,
    canonical_severity,
    classify,
    grade_word,
    metric_score,
    resolve_metric_severity,
    score_excluding,
    resolve_system_type,
    severity_for_score,
    worst_severity,
)

_EVALUATOR_PATH = (
    Path(__file__).resolve().parents[1]
    / "upload-service"
    / "app"
    / "services"
    / "threshold_evaluator.py"
)


def _load_evaluator():
    spec = importlib.util.spec_from_file_location("threshold_evaluator", _EVALUATOR_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


apply_thresholds = _load_evaluator().apply_thresholds


class ScoringTests(unittest.TestCase):
    def test_canonical_labels(self):
        self.assertEqual(canonical_severity("high"), "warning")
        self.assertEqual(canonical_severity("FAILED"), "critical")
        self.assertEqual(canonical_severity("informational"), "informational")
        self.assertEqual(canonical_severity("UNKNOWN"), "not_assessed")
        self.assertEqual(canonical_severity(""), "not_assessed")
        self.assertEqual(canonical_severity("online"), "healthy")
        self.assertEqual(canonical_severity("moderate"), "warning")
        self.assertEqual(canonical_severity("low"), "healthy")

    def test_resolve_metric_severity_keeps_the_check_grade(self):
        checks = [{
            "check_name": "load_average_1m",
            "status": "warning",
            "message": "Load Average 1m is 36.06 load and was reported warning.",
            "details": {"category": "cpu_processor", "metric": "load_average_1m"},
        }]
        self.assertEqual(
            resolve_metric_severity(
                {"value": 36.06, "unit": "load", "severity": "not_assessed"},
                checks, "cpu_processor", "load_average_1m",
            ),
            "warning",
        )
        self.assertEqual(
            resolve_metric_severity(
                {"value": 92.4, "unit": "percent", "severity": "not_assessed", "grade": "Moderate"},
                [], "disk_storage_performance", "max_disk_utilization_percent",
            ),
            "warning",
        )
        self.assertEqual(
            resolve_metric_severity(
                {"value": 41.44, "unit": "load", "severity": "warning"},
                checks, "cpu_processor", "load_average_5m",
            ),
            "warning",
        )
        self.assertEqual(
            resolve_metric_severity(
                {"value": 47.83, "severity": "not_assessed"},
                checks, "cpu_processor", "load_average_15m",
            ),
            "not_assessed",
        )
        self.assertEqual(
            resolve_metric_severity({"severity": "informational"}, checks, "cpu_processor", "logical_cpu_count"),
            "informational",
        )

    def test_health_grade_keeps_low_and_maps_legacy_labels(self):
        self.assertEqual(health_grade("warning"), "moderate")
        self.assertEqual(health_grade("healthy"), "pass")
        self.assertEqual(health_grade("ok"), "pass")
        self.assertEqual(health_grade("low"), "low")
        self.assertEqual(health_grade("Moderate"), "moderate")
        self.assertEqual(health_grade("Pass"), "pass")
        self.assertEqual(health_grade_from("healthy", "Low"), "low")
        self.assertEqual(health_grade_from("warning", None), "moderate")
        self.assertEqual(health_grade_from("critical", "Pass"), "pass")
        self.assertEqual(health_grade_from("", "Not collected"), "not_assessed")
        self.assertEqual(health_grade_label("warning"), "Moderate")
        self.assertEqual(health_grade_label("low"), "Low")
        self.assertEqual(health_grade_label("not_assessed", empty="No data"), "No data")

    def test_above_bands_agree_with_classification(self):
        for value in (0, 40, 79, 80, 90, 95, 120):
            severity = classify(value, 80, 95, "above")
            score = metric_score(value, 80, 95, "above")
            self.assertEqual(severity_for_score(score), severity, f"value {value} score {score}")

    def test_below_has_a_healthy_gradient(self):
        just_healthy = metric_score(41, 40, 20, "below")
        very_healthy = metric_score(80, 40, 20, "below")
        warning = metric_score(30, 40, 20, "below")
        critical = metric_score(10, 40, 20, "below")
        self.assertGreater(very_healthy, just_healthy)
        self.assertGreaterEqual(just_healthy, 70)
        self.assertLess(just_healthy, 100)
        self.assertEqual(severity_for_score(warning), "warning")
        self.assertEqual(severity_for_score(critical), "critical")

    def test_inverted_thresholds_are_ordered_before_scoring(self):
        self.assertEqual(classify(80, 90, 70, "above"), "warning")
        score = metric_score(80, 90, 70, "above")
        self.assertEqual(severity_for_score(score), "warning")

    def test_gates_classify_the_score_without_moving_it(self):
        self.assertEqual(align_score(92, "critical", 70, 40), 92)
        self.assertEqual(align_score(69, "warning", 50, 40), 69)
        self.assertEqual(severity_for_score(69, 70, 40, 85), "warning")
        self.assertEqual(severity_for_score(69, 50, 40, 85), "low")
        self.assertEqual(severity_for_score(90, 70, 40, 85), "healthy")
        self.assertEqual(severity_for_score(30, 70, 40, 85), "critical")

    def test_worst_severity_ignores_unassessed(self):
        self.assertEqual(worst_severity(["not_assessed", "healthy", "high"]), "warning")
        self.assertEqual(worst_severity(["info", ""]), "not_assessed")

    def test_exclusions_drop_moderate_metrics_from_the_headline(self):
        parsed = {
            "categories": {
                "cpu_processor": {"metrics": {
                    "wait_percent": {"value": 7, "score": 55, "severity": "warning"},
                    "load_average_1m": {"value": 36.06, "score": 50, "severity": "warning"},
                    "utilization_percent": {"value": 10, "score": 92, "severity": "healthy"},
                }},
                "disk_storage_performance": {"metrics": {
                    "max_disk_utilization_percent": {"value": 92.4, "score": 48, "severity": "warning"},
                }},
            },
            "overall_score_evaluation": {"warning_below": 70, "critical_below": 40},
        }
        full_score, full_status = score_excluding(parsed, set(), set())
        self.assertEqual(full_status, "warning")
        self.assertLessEqual(full_score, 69)
        kept_score, kept_status = score_excluding(
            parsed,
            {"disk_storage_performance"},
            {"cpu_processor:wait_percent", "cpu_processor:load_average_1m"},
        )
        self.assertEqual(kept_status, "healthy")
        self.assertGreaterEqual(kept_score, 70)
        kept_again, kept_status_again = score_excluding(
            {
                "categories": {"cpu_processor": {"metrics": {
                    "wait_percent": {"score": 69, "severity": "warning"},
                }}},
                "overall_score_evaluation": {"low_below": 85, "warning_below": 50, "critical_below": 40},
            },
            set(),
            set(),
        )
        self.assertEqual((kept_again, kept_status_again), (69, "low"))
        self.assertEqual(grade_word("warning"), "Moderate")
        self.assertEqual(grade_word("critical"), "Critical")

    def test_moderate_checks_without_a_number_are_not_a_pass(self):
        """The JSON archive in production: five Moderate checks and a healthy metric."""
        parsed = {
            "categories": {
                "cpu_processor": {"metrics": {
                    "wait_percent": {"value": 7, "unit": "%", "severity": "moderate"},
                    "load_average_1m": {"value": 36.06, "severity": "moderate"},
                    "load_average_5m": {"value": 41.44, "severity": "warning"},
                    "load_average_15m": {"value": 47.83, "severity": "warning"},
                }},
                "disk_storage_performance": {"metrics": {
                    "max_disk_utilization_percent": {"value": 92.4, "unit": "%", "severity": "moderate"},
                }},
                "memory": {"metrics": {
                    "memory_used_percent": {"value": 10, "score": 100, "severity": "healthy"},
                }},
            },
            "overall_score_evaluation": {"low_below": 85, "warning_below": 50, "critical_below": 40},
        }
        full_score, full_status = score_excluding(parsed, set(), set())
        self.assertEqual(full_score, 69)
        self.assertNotEqual(full_score, 100)
        self.assertEqual(full_status, "low")
        partial_score, partial_status = score_excluding(
            parsed,
            set(),
            {"cpu_processor:load_average_5m", "cpu_processor:load_average_15m", "disk_storage_performance:max_disk_utilization_percent"},
        )
        self.assertEqual((partial_score, partial_status), (69, "low"))
        cleared_score, cleared_status = score_excluding(
            parsed,
            {"disk_storage_performance"},
            {
                "cpu_processor:wait_percent",
                "cpu_processor:load_average_1m",
                "cpu_processor:load_average_5m",
                "cpu_processor:load_average_15m",
            },
        )
        self.assertEqual((cleared_score, cleared_status), (100, "healthy"))
        # A stored 100 does not survive. The JSON asset headline is the checks.
        own_score, own_status = asset_score(parsed, [], [], 100, "healthy")
        self.assertEqual((own_score, own_status), (69, "low"))
        self.assertEqual(grade_word("low"), "Low")

    def test_system_type_matches_settings_keys(self):
        self.assertEqual(resolve_system_type("IBM AIX", "AIX 7.2"), "AIX")
        self.assertEqual(resolve_system_type("Linux", "Red Hat Enterprise Linux 9"), "RHEL")
        self.assertEqual(resolve_system_type("linux", "Ubuntu 22.04"), "UBUNTU")


class ThresholdApplicationTests(unittest.TestCase):
    def test_headline_score_follows_the_worst_metric_not_the_collector(self):
        result = {
            "overall_health_score": 100,
            "overall_status": "healthy",
            "findings": [],
            "parsed_metrics": {
                "categories": {
                    "cpu_processor": {
                        "status": "healthy",
                        "metrics": {
                            "cpu_utilisation": {
                                "value": 96,
                                "unit": "%",
                                "threshold_warning": 80,
                                "threshold_critical": 95,
                                "threshold_direction": "above",
                                "severity": "healthy",
                            },
                            "logical_cpu_count": {
                                "value": 64,
                                "threshold_warning": 80,
                                "threshold_critical": 90,
                                "severity": "critical",
                            },
                        },
                    }
                },
                "groups": [{
                    "group_name": "cpu_processor",
                    "severity": "healthy",
                    "metrics": [{"metric_name": "cpu_utilisation"}, {"metric_name": "logical_cpu_count"}],
                }],
            },
        }
        updated = apply_thresholds(result, {"metrics": {}, "overall_warning_score": 70, "overall_critical_score": 40})
        self.assertEqual(updated["overall_status"], "critical")
        self.assertLess(updated["overall_health_score"], 40)
        self.assertEqual(updated["parsed_metrics"]["categories"]["cpu_processor"]["metrics"]["logical_cpu_count"]["severity"], "informational")
        self.assertNotIn("score", updated["parsed_metrics"]["categories"]["cpu_processor"]["metrics"]["logical_cpu_count"])
        self.assertEqual(updated["parsed_metrics"]["categories"]["cpu_processor"]["status"], "critical")
        self.assertTrue(any(f["metric"] == "cpu_utilisation" for f in updated["findings"]))
        self.assertFalse(any(f["metric"] == "overall_health_score" for f in updated["findings"]))

    def test_config_finding_without_a_number_uses_its_band_and_is_not_clamped(self):
        result = {
            "overall_health_score": 100,
            "findings": [{"type": "ssh_root", "severity": "high", "message": "Root login is enabled"}],
            "parsed_metrics": {"categories": {}, "groups": []},
        }
        updated = apply_thresholds(result, {"metrics": {}, "overall_low_score": 85, "overall_warning_score": 70, "overall_critical_score": 40})
        self.assertEqual(updated["overall_health_score"], 69)
        self.assertNotEqual(updated["overall_health_score"], 100)
        self.assertEqual(updated["overall_status"], "warning")
        self.assertEqual(updated["findings"][0]["severity"], "warning")
        lowered = apply_thresholds(result, {"metrics": {}, "overall_low_score": 85, "overall_warning_score": 50, "overall_critical_score": 40})
        self.assertEqual(lowered["overall_health_score"], 69)
        self.assertNotEqual(lowered["overall_health_score"], 49)
        self.assertEqual(lowered["overall_status"], "low")

    def test_lowering_moderate_gate_regrades_without_clamping_the_score(self):
        """A 69 scored under Moderate below 70 stays 69 and becomes Low at Moderate below 50."""
        result = {
            "overall_health_score": 100,
            "overall_status": "healthy",
            "findings": [],
            "parsed_metrics": {
                "categories": {
                    "cpu_processor": {"metrics": {
                        "wait_percent": {
                            "value": 20,
                            "unit": "%",
                            "threshold_warning": 20,
                            "threshold_critical": 40,
                            "threshold_direction": "above",
                        },
                    }},
                },
            },
        }
        defaults = {"metrics": {}, "overall_low_score": 85, "overall_warning_score": 70, "overall_critical_score": 40}
        current = apply_thresholds(result, defaults)
        self.assertEqual(current["overall_health_score"], 69)
        self.assertEqual(current["overall_status"], "warning")
        lowered = apply_thresholds(result, {**defaults, "overall_warning_score": 50})
        self.assertEqual(lowered["overall_health_score"], 69)
        self.assertNotEqual(lowered["overall_health_score"], 49)
        self.assertEqual(lowered["overall_status"], "low")
        self.assertEqual(lowered["parsed_metrics"]["overall_score_evaluation"]["warning_below"], 50)
        self.assertEqual(lowered["parsed_metrics"]["overall_score_evaluation"]["low_below"], 85)

    def test_moderate_metrics_without_thresholds_do_not_score_100(self):
        result = {
            "overall_health_score": 100,
            "overall_status": "healthy",
            "findings": [],
            "parsed_metrics": {"categories": {
                "cpu_processor": {"metrics": {
                    "wait_percent": {"value": 7, "unit": "%", "severity": "moderate"},
                    "load_average_1m": {"value": 36.06, "severity": "moderate"},
                    "load_average_5m": {"value": 41.44, "severity": "warning"},
                    "load_average_15m": {"value": 47.83, "severity": "warning"},
                }},
                "disk_storage_performance": {"metrics": {
                    "max_disk_utilization_percent": {"value": 92.4, "unit": "%", "severity": "moderate"},
                }},
            }},
        }
        gates = {"metrics": {}, "overall_low_score": 85, "overall_warning_score": 50, "overall_critical_score": 40}
        updated = apply_thresholds(result, gates)
        self.assertEqual(updated["overall_health_score"], 69)
        self.assertNotEqual(updated["overall_health_score"], 49)
        self.assertEqual(updated["overall_status"], "low")
        wait = updated["parsed_metrics"]["categories"]["cpu_processor"]["metrics"]["wait_percent"]
        self.assertEqual(wait["score"], 69.0)
        self.assertEqual(wait["severity"], "warning")
        self.assertTrue(any(check["status"] == "warning" for check in updated["health_checks"]))

    def test_informational_finding_does_not_become_an_alert_or_a_healthy_score_drop(self):
        result = {
            "overall_health_score": 10,
            "findings": [{"type": "note", "severity": "info", "message": "Collection completed"}],
            "parsed_metrics": {"categories": {
                "memory": {"metrics": {"memory_used_pct": {"value": 10, "threshold_warning": 80, "threshold_critical": 90, "unit": "%"}}}
            }},
        }
        updated = apply_thresholds(result, {"metrics": {}})
        self.assertEqual(updated["findings"], [])
        self.assertEqual(updated["overall_status"], "healthy")
        self.assertGreaterEqual(updated["overall_health_score"], 70)

    def test_not_assessed_metric_keeps_the_health_check_grade(self):
        """Load Average 1m and max disk stay Moderate when the metric severity was wiped.

        The 5-minute load already stores warning. Page outs have no grade at all.
        A matched check is applied once, and an informational metric is not promoted.
        """
        result = {
            "findings": [
                {
                    "type": "load_average_1m",
                    "category": "cpu_processor",
                    "severity": "warning",
                    "message": "Load Average 1m is 36.06 load and was reported warning.",
                },
                {
                    "type": "collector_note",
                    "category": "cpu_processor",
                    "severity": "critical",
                    "message": "Collector Note is bad",
                },
            ],
            "parsed_metrics": {"categories": {
                "cpu_processor": {"metrics": {
                    "load_average_1m": {"value": 36.06, "unit": "load", "severity": "not_assessed"},
                    "load_average_5m": {"value": 41.44, "unit": "load", "severity": "warning"},
                    "load_average_15m": {"value": 47.83, "unit": "load", "severity": "not_assessed"},
                    "page_outs": {"value": 12, "unit": "pages/s"},
                    "collector_note": {"value": "see log", "severity": "informational"},
                }},
                "disk_storage_performance": {"metrics": {
                    "max_disk_utilization_percent": {
                        "value": 92.4, "unit": "percent", "severity": "not_assessed", "grade": "Moderate",
                    },
                }},
            }},
        }
        updated = apply_thresholds(result, {
            "metrics": {},
            "overall_low_score": 85,
            "overall_warning_score": 70,
            "overall_critical_score": 40,
        })
        cpu = updated["parsed_metrics"]["categories"]["cpu_processor"]["metrics"]
        self.assertEqual(cpu["load_average_1m"]["severity"], "warning")
        self.assertEqual(cpu["load_average_5m"]["severity"], "warning")
        self.assertEqual(cpu["load_average_15m"]["severity"], "not_assessed")
        self.assertEqual(cpu["page_outs"]["severity"], "not_assessed")
        self.assertEqual(cpu["collector_note"]["severity"], "informational")
        disk = updated["parsed_metrics"]["categories"]["disk_storage_performance"]["metrics"]
        self.assertEqual(disk["max_disk_utilization_percent"]["severity"], "warning")
        load_checks = [check for check in updated["health_checks"] if check.get("check_name") == "load_average_1m"]
        self.assertEqual(len(load_checks), 1)
        self.assertEqual(load_checks[0]["status"], "warning")
        self.assertEqual(updated["overall_health_score"], 69)
        self.assertNotEqual(updated["overall_health_score"], 39)
        messages = " ".join(
            finding.get("message", "")
            for finding in updated["parsed_metrics"]["categories"]["cpu_processor"]["findings"]
        )
        self.assertNotIn("Collector Note", messages)

    def test_disabled_metric_is_not_graded_from_a_stale_collector_severity(self):
        result = {
            "overall_health_score": 20,
            "findings": [{
                "category": "cpu_processor",
                "metric": "cpu_utilisation",
                "value": 10,
                "severity": "critical",
                "message": "stale",
            }],
            "parsed_metrics": {"categories": {
                "cpu_processor": {"status": "critical", "metrics": {
                    "cpu_utilisation": {"value": 10, "severity": "critical", "threshold_warning": 80, "threshold_critical": 95}
                }}
            }},
        }
        policy = {"metrics": {("cpu_processor", "cpu_utilisation"): {"enabled": False, "warning_threshold": 80, "critical_threshold": 95}}}
        updated = apply_thresholds(result, policy)
        self.assertEqual(updated["parsed_metrics"]["categories"]["cpu_processor"]["status"], "not_assessed")
        self.assertEqual(updated["findings"], [])
        self.assertEqual(updated["overall_status"], "healthy")

    def test_non_numeric_critical_metric_sets_its_category(self):
        result = {
            "findings": [],
            "parsed_metrics": {"categories": {
                "hardware_devices": {"metrics": {
                    "adapter_state": {"value": "Defined", "severity": "critical"},
                }}
            }},
        }
        updated = apply_thresholds(result, {"metrics": {}})
        cat = updated["parsed_metrics"]["categories"]["hardware_devices"]
        self.assertEqual(cat["metrics"]["adapter_state"]["value"], "Defined")
        self.assertEqual(cat["status"], "critical")
        self.assertEqual(updated["overall_health_score"], 39)
        self.assertNotEqual(updated["overall_health_score"], 100)
        self.assertEqual(updated["overall_status"], "critical")

    def test_collector_finding_is_counted_in_its_category(self):
        result = {
            "findings": [{
                "category": "filesystem",
                "severity": "critical",
                "message": "errpt: filesystem full",
            }],
            "parsed_metrics": {"categories": {"filesystem": {"metrics": {}}}},
        }
        updated = apply_thresholds(result, {"metrics": {}})
        cat = updated["parsed_metrics"]["categories"]["filesystem"]
        self.assertEqual(cat["status"], "critical")
        self.assertTrue(any("errpt" in f["message"] for f in cat["findings"]))

    def test_inventory_only_category_is_not_healthy(self):
        result = {
            "findings": [],
            "parsed_metrics": {"categories": {
                "memory": {"metrics": {"configured_memory_mb": {"value": 512000, "severity": "healthy"}}}
            }},
        }
        updated = apply_thresholds(result, {"metrics": {}})
        cat = updated["parsed_metrics"]["categories"]["memory"]
        self.assertEqual(cat["metrics"]["configured_memory_mb"]["severity"], "informational")
        self.assertEqual(cat["status"], "not_assessed")
        self.assertEqual(updated["overall_status"], "healthy")

    def test_alias_key_uses_canonical_thresholds(self):
        result = {
            "findings": [],
            "parsed_metrics": {"categories": {
                "cpu": {"metrics": {"utilization_percent": {"value": 96, "unit": "%"}}}
            }},
        }
        policy = {"metrics": {("cpu_processor", "utilization_percent"): {
            "warning_threshold": 80, "critical_threshold": 90, "direction": "above", "origin": "tenant_default",
        }}}
        updated = apply_thresholds(result, policy)
        cat = updated["parsed_metrics"]["categories"]["cpu_processor"]
        self.assertNotIn("cpu", updated["parsed_metrics"]["categories"])
        self.assertEqual(cat["status"], "critical")
        self.assertEqual(cat["metrics"]["utilization_percent"]["threshold_source"], "tenant_default")

    def test_plain_metric_value_is_kept_in_groups(self):
        from datetime import datetime, timezone

        path = Path(__file__).resolve().parents[1] / "upload-service" / "app" / "services" / "json_analysis.py"
        spec = importlib.util.spec_from_file_location("json_analysis", path)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        parse_diagnostic_json = module.parse_diagnostic_json

        payload = {
            "schema_version": "2",
            "machine": {"os": "AIX", "hostname": "p1"},
            "summary": {},
            "findings": [],
            "categories": {"cpu": {"status": "not_assessed", "metrics": {
                "state": "Available",
                "utilization_percent": {"value": 10, "unit": "%"},
            }}},
        }
        parsed = parse_diagnostic_json(payload, "p1", datetime(2026, 10, 1, tzinfo=timezone.utc))
        group = parsed["parsed_metrics"]["groups"][0]
        self.assertEqual(group["group_name"], "cpu_processor")
        names = {row["metric_name"] for row in group["metrics"]}
        self.assertEqual(names, {"state", "utilization_percent"})

    def test_estate_headline_is_the_worst_score(self):
        from services.shared.health_catalog import catalogue_payload, summarise_scores

        summary = summarise_scores([82, 40, None])
        self.assertEqual(summary["worst_score"], 40)
        self.assertEqual(summary["average_score"], 61.0)
        self.assertEqual(summary["count"], 2)
        payload = catalogue_payload()
        self.assertEqual(len(payload["categories"]), 16)
        self.assertEqual(payload["aliases"]["cpu"], "cpu_processor")
        self.assertIn("logical_cpu_count", payload["inventory_metrics"])

    def test_default_branding_does_not_change_the_report_header(self):
        from services.shared.branding import brand_css, normalise_branding

        branding = normalise_branding(None, "client")
        self.assertTrue(branding["using_default"])
        self.assertEqual(brand_css(branding), "")
        self.assertEqual(brand_css({"primary_color": "#112233", "accent_color": "#445566"}),
                         ".hero{background:#112233;border-bottom-color:#445566}.meta strong{color:#445566}.bar>span{background:#445566}")

    def test_estate_summary_keeps_one_point_per_asset_per_day(self):
        from services.shared.estate_summary import build_estate_summary

        summary = build_estate_summary(
            [{"id": "a1", "hostname": "host", "tenant_id": "c1"}],
            [
                {"asset_id": "a1", "upload_id": "u1", "overall_health_score": 90, "overall_status": "healthy",
                 "parsed_metrics": {"date": "2026-10-01T01:00:00Z", "categories": {"cpu": {"status": "healthy", "metrics": {}}}},
                 "health_checks": [], "completed_at": None},
                {"asset_id": "a1", "upload_id": "u2", "overall_health_score": 30, "overall_status": "critical",
                 "parsed_metrics": {"date": "2026-10-01T09:00:00Z", "categories": {"cpu": {"status": "critical", "metrics": {}}}},
                 "health_checks": [{"severity": "critical", "message": "CPU saturated", "details": {"category": "cpu"}}],
                 "completed_at": None},
            ],
        )
        asset = summary["assets"][0]
        self.assertEqual(asset["overall_score"], 30)
        self.assertEqual(len(asset["history"]), 1)
        self.assertEqual(asset["history"][0]["score"], 30)
        self.assertIn("cpu_processor", asset["categories"])
        self.assertEqual(summary["worst_score"], 30)
        self.assertEqual(asset["health_grade"], "critical")

    def test_estate_summary_keeps_moderate_and_low_apart(self):
        from services.shared.estate_summary import build_estate_summary

        summary = build_estate_summary(
            [
                {"id": "a1", "hostname": "low-host", "tenant_id": "c1"},
                {"id": "a2", "hostname": "legacy-host", "tenant_id": "c1"},
            ],
            [
                {"asset_id": "a1", "upload_id": "u1", "overall_health_score": 80, "overall_status": "healthy",
                 "parsed_metrics": {"date": "2026-10-02T00:00:00Z", "assessment": {"host_grade": "Low"},
                                    "categories": {"cpu": {"status": "healthy", "rulebook_grade": "Low", "metrics": {}}}},
                 "health_checks": [], "completed_at": None},
                {"asset_id": "a2", "upload_id": "u2", "overall_health_score": 60, "overall_status": "warning",
                 "parsed_metrics": {"date": "2026-10-02T00:00:00Z",
                                    "categories": {"memory": {"status": "warning", "metrics": {}}}},
                 "health_checks": [], "completed_at": None},
            ],
        )
        by_id = {item["id"]: item for item in summary["assets"]}
        self.assertEqual(by_id["a1"]["health_grade"], "low")
        self.assertEqual(by_id["a1"]["categories"]["cpu_processor"]["display_grade"], "low")
        self.assertEqual(by_id["a2"]["health_grade"], "moderate")
        self.assertEqual(by_id["a2"]["categories"]["memory"]["display_grade"], "moderate")


if __name__ == "__main__":
    unittest.main()

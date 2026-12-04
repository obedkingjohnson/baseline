"""Historical JSON uploads move onto the collected-only percentage when they can."""
from __future__ import annotations

import unittest

from services.shared.assessment.config import config_from_payload
from services.shared.assessment.engine import evaluate_check
from services.shared.assessment.grades import Grade
from services.shared.assessment.json_rescore import plan_json_rescore, rescore_archived_row


class JsonRescoreTests(unittest.TestCase):
    def test_a_per_asset_site_input_overrides_the_global_default(self):
        text = "auditing off\nauth.info\n"
        base = evaluate_check("SEC-12", text, config_from_payload({"site": {"regulated_system": False}}))
        asset = evaluate_check("SEC-12", text, config_from_payload({"site": {"regulated_system": False}}, asset_inputs={"regulated_system": True}))
        self.assertIs(base.grade, Grade.PASS)
        self.assertIs(asset.grade, Grade.MODERATE)
        cleared = evaluate_check("SEC-12", text, config_from_payload({"site": {"regulated_system": True}}, asset_inputs={"regulated_system": False}))
        self.assertIs(cleared.grade, Grade.PASS)

    def test_findings_become_an_equal_weight_percentage(self):
        parsed = {"summary": {"overall_status": "critical"}, "hostname": "host-a"}
        checks = [
            {"check_name": "disk", "status": "critical"},
            {"check_name": "cpu", "status": "healthy"},
            {"check_name": "note", "status": "info"},
        ]
        planned = plan_json_rescore(39, parsed, checks)
        self.assertIsNotNone(planned)
        self.assertEqual(planned["overall_health_score"], 50)
        self.assertEqual(planned["overall_status"], "critical")
        self.assertEqual(planned["parsed_metrics"]["collector_score"], 39)
        self.assertEqual(planned["parsed_metrics"]["hostname"], "host-a")
        self.assertEqual(planned["parsed_metrics"]["assessment"]["score_model"], "collected_equal_weight")

    def test_a_second_pass_keeps_the_original_score_and_the_same_percentage(self):
        first = plan_json_rescore(39, {"hostname": "host-a"}, [{"status": "warning"}, {"status": "low"}])
        second = plan_json_rescore(first["overall_health_score"], first["parsed_metrics"], [{"status": "warning"}, {"status": "low"}])
        self.assertEqual(second["overall_health_score"], 50)
        self.assertEqual(second["parsed_metrics"]["collector_score"], 39)
        self.assertEqual(second["overall_status"], "warning")

    def test_info_only_and_empty_rows_keep_the_old_score(self):
        self.assertIsNone(plan_json_rescore(80, {}, [{"status": "info"}]))
        self.assertIsNone(plan_json_rescore(80, {}, []))

    def test_category_metrics_count_when_there_are_no_findings(self):
        parsed = {"categories": {"disk": {"metrics": {"queue": {"severity": "critical"}, "idle": {"severity": "healthy"}}}}}
        planned = plan_json_rescore(12, parsed, [])
        self.assertEqual(planned["overall_health_score"], 50)

    def test_raw_captures_and_rulebook_collections_are_not_rewritten(self):
        self.assertIsNone(rescore_archived_row({
            "input_kind": "raw_command_output",
            "overall_health_score": 40,
            "parsed_metrics": {},
            "health_checks": [{"status": "critical"}],
            "raw_sections": {},
        }))
        self.assertIsNone(rescore_archived_row({
            "input_kind": "collector_archive",
            "overall_health_score": 40,
            "parsed_metrics": {},
            "health_checks": [{"status": "critical"}],
            "raw_sections": {"collection": "##### [C02]\nuname\n"},
        }))

    def test_a_json_row_is_rewritten_without_dropping_its_checks(self):
        planned = rescore_archived_row({
            "input_kind": "collector_archive",
            "overall_health_score": 69,
            "parsed_metrics": {"hostname": "kept"},
            "health_checks": [{"status": "healthy"}, {"status": "healthy"}, {"status": "critical"}],
            "raw_sections": {"summary": "{}"},
        })
        self.assertEqual(planned["overall_health_score"], 67)
        self.assertEqual(planned["parsed_metrics"]["hostname"], "kept")

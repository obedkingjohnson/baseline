"""Workspace customisation: grades, templates, YAML and variable copy."""
import unittest

from services.shared.organisation import (
    DEFAULT_GRADES,
    default_report_template,
    loads_document,
    normalise_grades,
    normalise_notifications,
    normalise_onboarding,
    normalise_workspace,
    public_workspace,
    render_report_preview,
    render_variables,
    yaml_dumps,
    yaml_loads,
)
from services.shared.assessment.config import default_settings_payload


class OrganisationTests(unittest.TestCase):
    def test_workspace_rejects_bad_colour_and_keeps_logos_optional(self):
        saved = normalise_workspace({"product_name": "Northwind", "primary_color": "blue", "logo_light_data_uri": ""})
        self.assertEqual(saved["product_name"], "Northwind")
        self.assertEqual(saved["primary_color"], "#171717")
        self.assertIsNone(saved["logo_light_data_uri"])
        public = public_workspace(saved)
        self.assertNotIn("email_footer", public)
        self.assertEqual(public["product_name"], "Northwind")

    def test_unscored_grades_stay_unscored(self):
        grades = normalise_grades([
            {"key": "Critical", "label": "Severe", "color": "#111111", "scored": True},
            {"key": "Informational", "label": "Note", "color": "#222222", "scored": True},
            {"key": "Not assessed", "label": "Skipped", "scored": True},
            {"key": "Made up", "label": "No", "scored": True},
        ])
        by_key = {row["key"]: row for row in grades}
        self.assertEqual(by_key["Critical"]["label"], "Severe")
        self.assertFalse(by_key["Informational"]["scored"])
        self.assertFalse(by_key["Not assessed"]["scored"])
        self.assertEqual([row["key"] for row in grades], [row["key"] for row in DEFAULT_GRADES])

    def test_variables_and_preview(self):
        self.assertEqual(render_variables("Hello {{ client_name }}", {"client_name": "Northwind"}), "Hello Northwind")
        html = render_report_preview(default_report_template(), {"client_name": "Northwind", "score": "88"})
        self.assertIn("Northwind", html)
        self.assertIn("88", html)
        self.assertNotIn("\u2014", html)

    def test_yaml_roundtrip_matches_json(self):
        payload = {"name": "Platform default", "definition": default_settings_payload()}
        parsed = yaml_loads(yaml_dumps(payload))
        self.assertEqual(parsed["name"], "Platform default")
        self.assertEqual(parsed["definition"]["fail_grades"], ["Critical", "Moderate"])
        self.assertEqual(loads_document(yaml_dumps(payload))["definition"]["site"]["min_ntp_servers"], 1)

    def test_notifications_and_onboarding_fill_gaps(self):
        notes = normalise_notifications({"sms": {"alert_body": "{{asset}} needs a look"}})
        self.assertIn("{{asset}}", notes["sms"]["alert_body"])
        self.assertIn("{{product_name}}", notes["email"]["alert_subject"])
        state = normalise_onboarding({"steps": {"branding": True}}, signals={"client": True})
        self.assertTrue(state["steps"]["branding"])
        self.assertTrue(state["steps"]["client"])
        self.assertFalse(state["steps"]["upload"])


if __name__ == "__main__":
    unittest.main()

"""A hand-run capture is matched from its contents, then from its filename."""
from __future__ import annotations

import unittest

from services.shared.assessment.engine import assess
from services.shared.assessment.identity import choose_collected_at, identify_capture, os_level_from
from services.shared.assessment.present import fill_capture_identity


UNAME = """##### [C01] date
Tue Apr 22 17:16:44 GMT 2025

##### [C02] uname -a
AIX aix-lab-01 2 7 00AABBCCDDEE
"""

LSATTR = """##### [C03] hostname
aix-lab-01

##### [C10] lsattr -El sys0
systemid IBM,00AABBCCDDEE System ID True
"""


class IdentifyCaptureTests(unittest.TestCase):
    def test_uname_and_date_sections(self):
        found = identify_capture("tuesday-notes.txt", UNAME)
        self.assertEqual(found["hostname"], "aix-lab-01")
        self.assertEqual(found["machine_id"], "00AABBCCDDEE")
        self.assertEqual(found["collected_at"], "2025-04-22T17:16:44Z")
        self.assertEqual(found["source"], "contents")

    def test_hostname_and_lsattr_systemid(self):
        found = identify_capture("capture", LSATTR)
        self.assertEqual(found["hostname"], "aix-lab-01")
        self.assertEqual(found["machine_id"], "00AABBCCDDEE")
        self.assertEqual(found["source"], "contents")

    def test_filename_fills_only_what_the_output_omits(self):
        text = "##### [C03] hostname\naix-lab-01\n"
        found = identify_capture("00AABBCCDDEE-20261120T120000Z", text)
        self.assertEqual(found["hostname"], "aix-lab-01")
        self.assertEqual(found["machine_id"], "00AABBCCDDEE")
        self.assertEqual(found["collected_at"], "2026-11-20T12:00:00Z")
        self.assertEqual(found["source"], "contents+filename")

    def test_contents_win_over_a_different_filename(self):
        found = identify_capture("OTHERHOST-20260101T000000Z.tar.gz", UNAME)
        self.assertEqual(found["hostname"], "aix-lab-01")
        self.assertEqual(found["machine_id"], "00AABBCCDDEE")
        self.assertEqual(found["collected_at"], "2025-04-22T17:16:44Z")
        self.assertEqual(found["source"], "contents")

    def test_filename_pattern_when_the_output_has_no_identity(self):
        found = identify_capture("00AABBCCDDEE-20261120T120000Z.tar.gz", "not a capture")
        self.assertEqual(found["machine_id"], "00AABBCCDDEE")
        self.assertEqual(found["collected_at"], "2026-11-20T12:00:00Z")
        self.assertIsNone(found["hostname"])
        self.assertEqual(found["source"], "filename")

    def test_arbitrary_name_with_no_identity_asks_the_user(self):
        found = identify_capture("tuesday-notes.txt", "df output only\n/dev/hd4 2%\n")
        self.assertIsNone(found["hostname"])
        self.assertIsNone(found["machine_id"])
        self.assertIsNone(found["collected_at"])

    def test_a_1972_date_is_rejected_and_the_upload_time_is_used(self):
        text = "##### [C01] date\nTue May 30 08:17:00 GMT 1972\n"
        found = identify_capture("AIX-LAB-19720530T081700Z", text)
        self.assertIsNone(found["collected_at"])
        chosen = choose_collected_at(found["collected_at"], "1972-05-30T08:17:00Z", "2026-11-27T08:17:00Z")
        self.assertEqual(chosen.year, 2026)
        self.assertEqual(chosen.month, 11)

    def test_oslevel_is_read_from_the_capture(self):
        text = UNAME + "\n##### [C04] oslevel -s\n7200-05-01-2038\n"
        self.assertEqual(os_level_from(text), "7200-05-01-2038")
        identity = assess(text).identity
        self.assertEqual(identity["os_level"], "7200-05-01-2038")

    def test_asset_fills_hostname_and_machine_id_when_the_capture_has_neither(self):
        filled = fill_capture_identity(
            {"os_type": "AIX"},
            {"collection": "##### [V07] entstat\nState: PRIMARY\n"},
            {"hostname": "vios-a", "machine_id": "00AABBCCDDEE"},
        )
        self.assertEqual(filled["hostname"], "vios-a")
        self.assertEqual(filled["machine_id"], "00AABBCCDDEE")

    def test_assessment_identity_reads_the_same_uname_line(self):
        identity = assess(UNAME).identity
        self.assertEqual(identity["hostname"], "aix-lab-01")
        self.assertEqual(identity["machine_id"], "00AABBCCDDEE")


if __name__ == "__main__":
    unittest.main()

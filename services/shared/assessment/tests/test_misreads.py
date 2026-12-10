"""Misreads found while checking the localhost and labhost captures."""
from __future__ import annotations

from pathlib import Path
import unittest

from services.shared.assessment.engine import assess, evaluate_check
from services.shared.assessment.grades import Grade
from services.shared.assessment.present import to_analysis_result

CLEAN = (Path(__file__).parent / "fixtures" / "appendix_a_clean_localhost.txt").read_text()

ERRPT = """IDENTIFIER TIMESTAMP  T C RESOURCE_NAME  DESCRIPTION
DE84C4DB   1203161726 I O ConfigRM       IBM.ConfigRM daemon has started.
DE84C4DB   1203161726 I O ConfigRM       IBM.ConfigRM daemon has started.
BFE4C025   1203161726 P H sysplanar0     UNDETERMINED ERROR
9DBCFDEE   1203161726 T O errdemon       ERROR LOGGING TURNED ON
"""


class ErrptTests(unittest.TestCase):
    def test_info_entries_are_not_graded(self) -> None:
        result = evaluate_check("OS-08", ERRPT)
        self.assertIs(result.grade, Grade.CRITICAL)
        self.assertNotIn("ConfigRM", {issue.object for issue in result.issues})

    def test_entry_value_reads_as_words(self) -> None:
        values = {issue.value for issue in evaluate_check("OS-08", ERRPT).issues}
        self.assertIn("BFE4C025 PERM hardware: UNDETERMINED ERROR", values)
        self.assertIn("9DBCFDEE TEMP operator: ERROR LOGGING TURNED ON", values)


class MetricKeyTests(unittest.TestCase):
    def test_same_attribute_on_several_objects_is_kept(self) -> None:
        result = to_analysis_result(assess(CLEAN), input_kind="raw_command_output")
        metrics = result["parsed_metrics"]["categories"]["os_system_boot"]["metrics"]
        errors = [key for key in metrics if metrics[key].get("check_id") == "OS-08" and key.endswith("_error")]
        # The PERM hardware entry used to be overwritten by the errdemon notice.
        self.assertIn("sysplanar0_error", errors)
        self.assertTrue(all(metrics[key]["label"] for key in errors))
        self.assertEqual(metrics["sysplanar0_error"]["grade"], "Critical")

    def test_object_and_attribute_name_the_card(self) -> None:
        result = to_analysis_result(assess(CLEAN), input_kind="raw_command_output")
        metrics = result["parsed_metrics"]["categories"]["processes_services"]["metrics"]
        status = [key for key, value in metrics.items() if value.get("check_id") == "OS-09"]
        self.assertTrue(status and all(key.endswith("_status") for key in status), status)


class FibreChannelTests(unittest.TestCase):
    def test_counter_inside_an_identifier_is_ignored(self) -> None:
        text = "FIBRE CHANNEL STATISTICS REPORT: fcs0\nNo DMA Resource Count: 0\nglobal_blocked_io_count = 117\n"
        result = evaluate_check("DSK-09", text)
        self.assertEqual({issue.attribute for issue in result.issues}, {"No DMA Resource Count"})
        self.assertEqual({issue.object for issue in result.issues}, {"fcs0"})


class TunableSentinelTests(unittest.TestCase):
    HEADER = "NAME                      CUR    DEF    BOOT   MIN    MAX    UNIT           TYPE\n"

    def test_minus_one_default_is_not_a_change(self) -> None:
        text = self.HEADER + "cached_routes             0      -1     -1     -1     1      numeric           D\n"
        self.assertIs(evaluate_check("NET-07", text).grade, Grade.PASS)

    def test_bosboot_zero_default_is_computed(self) -> None:
        text = self.HEADER + "##Restricted tunables\nrelalias_nlocks           192    0      0      0      2G     numeric           B\n"
        self.assertIs(evaluate_check("MEM-11", text).grade, Grade.PASS)

    def test_real_change_still_grades(self) -> None:
        text = self.HEADER + "poolbuckets               7      1      1      1      20     numeric           D\n"
        self.assertIs(evaluate_check("NET-07", text).grade, Grade.LOW)


if __name__ == "__main__":
    unittest.main()


class MarkerNumberingTests(unittest.TestCase):
    """Collectors number Appendix A differently. The command decides the section."""

    def test_command_on_the_marker_wins(self) -> None:
        from services.shared.assessment.detect import split_markers
        text = (
            "##### [C69] vmstat -v\n 12 pending disk I/Os blocked with no pbuf\n"
            "##### [C70] ioo -F -a\n j2_maxPageReadAhead = 128\n"
            "##### [C74] lvmo -a -v rootvg\nvgname = rootvg\n"
            "##### [C53] netstat -s\ntcp:\n"
            "##### [C54] netstat -m\nBy size inuse\n"
            "##### [C44] kdb mempsum\nMEMP VMP\n"
            "##### [C08] lslv $(sysdumpdev -l | awk '/^primary/{print $2}')\nLOGICAL VOLUME: lg_dumplv\n"
            "##### [C62] lsvg -o | lsvg -il\nrootvg:\n"
            "##### [C77] vfcstat -d fcs0 -f tunables\nnot available\n"
        )
        sections = split_markers(text)
        self.assertIn("pending disk I/Os", sections["C44"])
        self.assertIn("j2_maxPageReadAhead", sections["C69"])
        self.assertIn("vgname", sections["C70"])
        self.assertIn("tcp:", sections["C54"])
        self.assertIn("By size", sections["C53"])
        self.assertIn("MEMP", sections["C45"])
        self.assertIn("lg_dumplv", sections["C08"])
        self.assertIn("rootvg:", sections["C62"])
        # An unrecognised command keeps the number on the marker.
        self.assertIn("not available", sections["C77"])

    def test_every_lvmo_volume_group_is_graded(self) -> None:
        text = "vgname = testvg\npervg_blocked_io_count = 0\nvgname = rootvg\npervg_blocked_io_count = 121\n"
        self.assertEqual({issue.object for issue in evaluate_check("DSK-16", text).issues}, {"testvg", "rootvg"})

    def test_netstat_m_uses_the_header_columns(self) -> None:
        text = ("By size           inuse     calls failed   delayed    free   hiwat   freed\n"
                "64                  747     14361      0        11     149    7864       0\n")
        issue = evaluate_check("NET-05", text).issues[0]
        self.assertEqual(issue.value, 11)

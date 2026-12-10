"""Unread lines: raw text that fed no graded check."""
from __future__ import annotations

from pathlib import Path
import unittest

from services.shared.assessment.coverage import REASON_OUTSIDE, REASON_UNPARSED, REASON_UNUSED, unread_summary
from services.shared.assessment.engine import assess
from services.shared.assessment.present import to_analysis_result

FIXTURES = Path(__file__).parent / "fixtures"


class UnreadSummaryTests(unittest.TestCase):
    def test_sections_and_reasons(self) -> None:
        text = (
            "preamble line\n"            # 1 outside
            "##### [C01] date\n"         # 2
            "Thu Dec  3 17:17:44 CST 2026\n"
            "##### [C77] vfcstat -d fcs0\n"  # 4 no check reads C77
            "vfcstat not available\n"
            "\n"
            "##### [C65] lsmpio -are\n"  # 7 read by DSK-07, not collected
            "garbage\n"
            "##### [END] collection complete\n"
            "Thu Dec  3 17:20:00 CST 2026\n"
        )
        summary = unread_summary(text, ["OS-01"])
        self.assertEqual(summary["total_lines"], 10)
        spans = [(block["start"], block["end"], block["reason"]) for block in summary["blocks"]]
        self.assertEqual(spans, [
            (1, 1, REASON_OUTSIDE),
            (4, 5, REASON_UNUSED),
            (7, 8, REASON_UNPARSED),
            (9, 10, REASON_OUTSIDE),
        ])
        self.assertEqual(summary["unread_lines"], 7)
        self.assertEqual(summary["blocks"][1]["text"], "##### [C77] vfcstat -d fcs0\nvfcstat not available")

    def test_line_numbers_follow_the_raw_upload(self) -> None:
        text = "# # ##### [C01] date\n# Thu Jul 20 19:11:06 CDT 1972\n# ##### [C77] vfcstat\n# n/a\n"
        block = unread_summary(text, ["OS-01"])["blocks"][0]
        self.assertEqual((block["start"], block["end"]), (3, 4))
        self.assertEqual(block["text"], "# ##### [C77] vfcstat\n# n/a")

    def test_long_blocks_are_shortened(self) -> None:
        text = "##### [C77] vfcstat\n" + "x\n" * 1000
        block = unread_summary(text, [])["blocks"][0]
        self.assertEqual(block["count"], 1001)
        self.assertTrue(block["truncated"])
        self.assertEqual(len(block["text"].splitlines()), 400)

    def test_stored_with_the_analysis(self) -> None:
        text = (FIXTURES / "appendix_a_terminal_paste_labhost.txt").read_text()
        unread = to_analysis_result(assess(text), input_kind="raw_command_output")["parsed_metrics"]["assessment"]["unread"]
        self.assertEqual(unread["total_lines"], 6565)
        self.assertLess(unread["unread_lines"], 100)
        commands = {block["command"] for block in unread["blocks"]}
        self.assertIn("[C75] PowerPath not installed", commands)

    def test_snapit_capture(self) -> None:
        text = "uname -a\n################################\nAIX h 2 7 X\n\nlslicense\n################################\nMaximum number of fixed licenses is 2.\n"
        summary = unread_summary(text, ["OS-01"])
        self.assertEqual([(b["start"], b["end"]) for b in summary["blocks"]], [(5, 7)])


if __name__ == "__main__":
    unittest.main()

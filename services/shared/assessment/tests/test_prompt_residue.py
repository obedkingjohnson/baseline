"""Appendix A captures pasted into an interactive root shell.

The labhost fixture was collected by pasting the collector into a terminal,
so every marker line starts with the shell prompt (``# ##### [C02] uname -a``,
``# > > > ##### [C61] lsvg rootvg``) and only the markers printed inside a
loop on its second pass start at column 0. Before the normaliser only those
nine markers were read and the upload graded 5 checks at 100%.
"""
from __future__ import annotations

from pathlib import Path
import unittest

from services.shared.assessment.detect import MARKER, normalize_capture, split_markers
from services.shared.assessment.engine import assess

FIXTURES = Path(__file__).parent / "fixtures"
PASTED = (FIXTURES / "appendix_a_terminal_paste_labhost.txt").read_text()
CLEAN = (FIXTURES / "appendix_a_clean_localhost.txt").read_text()


def _collected(text: str) -> set[str]:
    return {check.check_id for check in assess(text).visible() if check.collected}


class PromptResidueTests(unittest.TestCase):
    def test_raw_file_has_prompted_markers(self) -> None:
        self.assertEqual(len(MARKER.findall(PASTED)), 9)

    def test_normaliser_recovers_every_marker(self) -> None:
        fixed = normalize_capture(PASTED)
        self.assertEqual(len(MARKER.findall(fixed)), 107)
        self.assertEqual(fixed.count("\n"), PASTED.count("\n"))

    def test_first_output_line_loses_prompt(self) -> None:
        lines = normalize_capture(PASTED).splitlines()
        self.assertEqual(lines[1], "Thu Jul 20 19:11:06 CDT 1972")
        self.assertEqual(lines[3], "AIX labhost 2 7 00F9B6A14C00")
        self.assertTrue(lines[115].startswith("LOGICAL VOLUME:"))
        # Real comment lines in a cat'd file keep their own leading hash.
        self.assertTrue(lines[3262].startswith("# @(#)48"))

    def test_clean_capture_is_untouched(self) -> None:
        self.assertIs(normalize_capture(CLEAN), CLEAN)

    def test_short_inline_sample(self) -> None:
        text = "# # ##### [C01] date\n# Thu Jul 20 19:11:06 CDT 1972\n# ##### [C02] uname -a\n# AIX h 2 7 X\n"
        sections = split_markers(text)
        self.assertEqual(sections["C01"], "Thu Jul 20 19:11:06 CDT 1972")
        self.assertEqual(sections["C02"], "AIX h 2 7 X")

    def test_pasted_capture_grades_like_a_clean_one(self) -> None:
        pasted = _collected(PASTED)
        clean = _collected(CLEAN)
        # Was 5 (labhost) and 51 (localhost) before the fixes.
        self.assertEqual(len(pasted), 62)
        self.assertEqual(len(clean), 62)
        self.assertNotEqual(assess(PASTED).score, 100)


if __name__ == "__main__":
    unittest.main()

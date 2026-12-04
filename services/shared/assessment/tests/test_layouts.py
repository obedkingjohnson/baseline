"""Alternate Appendix A layouts that used to come back Not collected."""
from __future__ import annotations

import unittest

from services.shared.assessment.config import AssessmentConfig
from services.shared.assessment.engine import evaluate_check
from services.shared.assessment.grades import Grade


def grade(check_id: str, text: str) -> Grade:
    return evaluate_check(check_id, text, AssessmentConfig()).grade


class LayoutTests(unittest.TestCase):
    def test_errpt_detail_block(self):
        text = """LABEL:          ABEND
Identifier:     A924A5FC
Date/Time:      Tue Apr 22 17:16:44 GMT 2025
Type:           PERM
Class:          S
Resource Name:  SYSPROC
Description
SOFTWARE PROGRAM ABNORMALLY TERMINATED
"""
        self.assertIs(grade("OS-08", text), Grade.MODERATE)

    def test_errpt_detail_hardware_is_critical(self):
        text = """LABEL:          DISK
Identifier:     DE3B8540
Date/Time:      Tue Apr 22 17:16:44 GMT 2025
Type:           PERM
Class:          H
Resource Name:  hdisk5
Description
DISK OPERATION ERROR
"""
        self.assertIs(grade("OS-08", text), Grade.CRITICAL)

    def test_lsmpio_columns_in_a_different_order(self):
        text = """Status     Parent   Name     Path
Enabled    fscsi0   hdisk5   0
Enabled    fscsi1   hdisk5   1
Failed     fscsi2   hdisk5   2
"""
        self.assertIs(grade("DSK-05", text), Grade.LOW)

    def test_lspath_indented_under_the_disk(self):
        text = """hdisk8
    Enabled fscsi0
    Enabled fscsi1
"""
        self.assertIs(grade("DSK-05", text), Grade.PASS)

    def test_disk_with_no_path_records_is_critical(self):
        text = "hdisk9 paths: 0\n"
        self.assertIs(grade("DSK-05", text), Grade.CRITICAL)

    def test_lsmpio_error_header_in_any_order(self):
        text = """Total Errors    Last 24 Hours    Last 60 Minutes    Last 10 Minutes
0               0                0                  4
"""
        self.assertIs(grade("DSK-07", text), Grade.CRITICAL)

    def test_iostat_drtl_sections(self):
        text = """System configuration: lcpu=4 drives=1

Disks:        % tm_act     Kbps      tps    Kb_read   Kb_wrtn
hdisk3           12.5      100.0     20.0     40.0      60.0

Disks:        read
                rps    avg    min    max   time   fail
hdisk3          10.0   12.0   0.1    20.0  0.2    0

Disks:        queue
           avgtime  mintime  maxtime  avgwqsz  avgsqsz  sqfull
hdisk3       0.4      0.0      8.0      0.1      0.0       0
"""
        result = evaluate_check("DSK-10", text, AssessmentConfig())
        self.assertTrue(result.collected, result.grade.value)
        self.assertIs(result.grade, Grade.MODERATE)

    def test_iostat_header_column_order(self):
        text = """Disk  sqfull  fail  avgtime  maxserv  serv  rps  tps  %tm_act
hdisk1  0  0  0.2  4  12.5  8  10  5
"""
        result = evaluate_check("DSK-10", text, AssessmentConfig())
        self.assertTrue(result.collected)
        self.assertIs(result.grade, Grade.MODERATE)

    def test_whitespace_lspath(self):
        text = "Enabled hdisk1 fscsi0\nEnabled hdisk1 fscsi1\n"
        self.assertIs(grade("DSK-05", text), Grade.PASS)

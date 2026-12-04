"""VIOS pair checks use the linked partner's capture and stay Not collected without one."""
from __future__ import annotations

import unittest

from services.shared.assessment.catalog import PAIR_CHECKS
from services.shared.assessment.config import AssessmentConfig
from services.shared.assessment.engine import evaluate_check
from services.shared.assessment.grades import Grade


LOCAL = {
    "VIO-05": "vhost0 U9080 0x00000037\nVTD vtscsi0\nStatus Available\nBacking device hdisk12\n",
    "VIO-06": "vfchost0 Status:LOGGED_IN\nfabric 1 64 58 2048\n",
    "VIO-07": "State: PRIMARY\n",
    "VIO-09": "VIOS lsattr num_cmd_elems 2048 max_xfer_size 0x100000\nClient a lsattr num_cmd_elems 512 max_xfer_size 0x100000\n",
    "VIO-10": "Physical Port Link Status: Up\n",
    "VIO-11": "CRC Errors: 0\n",
    "VIO-12": "Packets Dropped: 0\n",
}

WORSE = {
    "VIO-05": "Status Defined\nVTD vtscsi1\nBacking device hdisk1\n",
    "VIO-06": "vfchost1 Status:NOT_LOGGED_IN\n",
    "VIO-07": "State: LIMBO\n",
    "VIO-09": "Client b lsattr num_cmd_elems 4096 max_xfer_size 0x200000\n",
    "VIO-10": "Physical Port Link Status: Down\n",
    "VIO-11": "CRC Errors: 5000\n",
    "VIO-12": "Packets Dropped: 5000\n",
}


class PairTests(unittest.TestCase):
    def test_every_pair_check_is_uncollected_without_a_partner(self):
        for check_id in sorted(PAIR_CHECKS):
            result = evaluate_check(check_id, LOCAL[check_id], AssessmentConfig())
            self.assertFalse(result.collected, check_id)
            self.assertIs(result.grade, Grade.NOT_COLLECTED, check_id)

    def test_a_linked_partner_is_graded_with_the_local_capture(self):
        expected = {
            "VIO-05": Grade.CRITICAL,
            "VIO-06": Grade.CRITICAL,
            "VIO-07": Grade.CRITICAL,
            "VIO-09": Grade.MODERATE,
            "VIO-10": Grade.MODERATE,
            "VIO-11": Grade.MODERATE,
            "VIO-12": Grade.MODERATE,
        }
        for check_id, grade in expected.items():
            result = evaluate_check(check_id, LOCAL[check_id], AssessmentConfig(partner_text=WORSE[check_id]))
            self.assertIs(result.grade, grade, f"{check_id}: {[(i.attribute, i.grade.value) for i in result.issues]}")

    def test_single_vios_checks_do_not_need_a_partner(self):
        result = evaluate_check("VIO-03", "rules\n", AssessmentConfig())
        self.assertTrue(result.collected)
        self.assertIs(result.grade, Grade.PASS)

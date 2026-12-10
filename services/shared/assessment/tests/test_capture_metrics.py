"""A raw capture fills the Performance page like a JSON collector archive.

The JSON archive carries ``categories.<key>.metrics`` with named figures
(``cpu_processor.idle_percent``), units and thresholds. A raw capture holds
the same command output, so it must produce the same metric names, units and
threshold tiles, plus every rulebook value including the ones that pass.
"""
from __future__ import annotations

from pathlib import Path
import unittest

from services.shared.assessment.capture_metrics import (
    CAPTURE_METRICS_VERSION,
    _df,
    _uptime,
    _vmstat,
    apply_capture_policy,
    extract_capture_metrics,
)
from services.shared.assessment.engine import assess
from services.shared.assessment.present import rule_metric_key, to_analysis_result
from services.shared.health_catalog import CATEGORY_KEYS

FIXTURES = Path(__file__).parent / "fixtures"
LABHOST = (FIXTURES / "appendix_a_terminal_paste_labhost.txt").read_text()
LOCALHOST = (FIXTURES / "appendix_a_clean_localhost.txt").read_text()

# The CPU / Processor cards a .tar.gz JSON archive shows.
JSON_CPU_METRICS = {
    "idle_percent", "user_percent", "wait_percent", "system_percent",
    "load_average_1m", "load_average_5m", "load_average_15m",
    "logical_cpu_count", "utilization_percent",
}


def _categories(text: str) -> dict:
    return to_analysis_result(assess(text), input_kind="raw_command_output")["parsed_metrics"]["categories"]


class RawCaptureBreadthTests(unittest.TestCase):
    def test_every_collected_category_has_cards(self) -> None:
        categories = _categories(LABHOST)
        empty = [key for key in CATEGORY_KEYS if key != "cluster_powerha" and not categories.get(key, {}).get("metrics")]
        self.assertEqual(empty, [])

    def test_cpu_carries_the_json_archive_metrics(self) -> None:
        for text in (LABHOST, LOCALHOST):
            cpu = _categories(text)["cpu_processor"]["metrics"]
            self.assertTrue(JSON_CPU_METRICS <= set(cpu), JSON_CPU_METRICS - set(cpu))
            self.assertEqual(cpu["idle_percent"]["unit"], "%")
        self.assertEqual(_categories(LABHOST)["cpu_processor"]["metrics"]["load_average_1m"]["value"], 3)

    def test_named_figures_have_units_and_tiles(self) -> None:
        categories = _categories(LABHOST)
        expected = {
            "cpu_processor": ("utilization_percent", "%", 80, 90),
            "memory": ("memory_used_percent", "%", 85, 95),
            "paging_swap": ("paging_space_used_percent", "%", 80, 90),
            "filesystem": ("capacity_percent", "%", 80, 90),
            "disk_storage_performance": ("read_latency_ms", "ms", 15, 30),
            "mpio_multipathing": ("failed_paths", "count", 1, 2),
            "fibre_channel_san": ("fc_errors", "count", 1, 10),
            "network": ("error_percent", "%", 1, 5),
            "virtualization_vios_lpar": ("entitlement_consumption_percent", "%", 85, 95),
            "os_system_boot": ("boot_age_days", "days", 180, 365),
            "hardware_devices": ("failed_devices", "count", 1, 2),
        }
        for category, (key, unit, warning, critical) in expected.items():
            metric = categories[category]["metrics"][key]
            self.assertEqual(metric["unit"], unit, key)
            self.assertEqual(metric["threshold_warning"], warning, key)
            self.assertEqual(metric["threshold_critical"], critical, key)
            self.assertIsNotNone(metric["score"], key)
            self.assertIn(metric["severity"], ("healthy", "low", "warning", "critical"), key)

    def test_passing_values_are_kept(self) -> None:
        cpu = _categories(LABHOST)["cpu_processor"]["metrics"]
        # CPU-02 passes. It used to send nothing, so CPU showed "No data collected".
        self.assertEqual(cpu["vp_ec"]["grade"], "Pass")
        self.assertEqual(cpu["vp_ec"]["threshold_warning"], 3.0)
        self.assertEqual(cpu["physical_cpu_percent"]["unit"], "%")
        self.assertEqual(cpu["idle_percent"]["severity"], "healthy")

    def test_inventory_is_informational(self) -> None:
        cpu = _categories(LABHOST)["cpu_processor"]["metrics"]
        self.assertEqual(cpu["logical_cpu_count"]["value"], 4)
        self.assertEqual(cpu["logical_cpu_count"]["severity"], "informational")
        self.assertNotIn("threshold_warning", cpu["logical_cpu_count"])

    def test_error_log_text_is_kept_whole(self) -> None:
        metrics = _categories(LABHOST)["os_system_boot"]["metrics"]
        self.assertEqual(metrics["sysplanar0_error"]["value"], "BFE4C025 PERM hardware: UNDETERMINED ERROR")
        self.assertEqual(metrics["errdemon_error"]["value"], "192AC071 TEMP operator: ERROR LOGGING TURNED OFF")

    def test_score_and_checks_are_unchanged(self) -> None:
        assessment = assess(LABHOST)
        result = to_analysis_result(assessment, input_kind="raw_command_output")
        self.assertEqual(result["overall_health_score"], assessment.score)
        self.assertEqual(result["parsed_metrics"]["assessment"]["host_grade"], "Critical")
        # Health checks are still only the failing rulebook issues.
        failing = sum(
            1 for check in assessment.visible() for item in check.issues
            if item.grade.value in ("Critical", "Moderate", "Low")
        )
        self.assertEqual(len(result["health_checks"]), failing)
        self.assertEqual(result["parsed_metrics"]["capture_metrics"], CAPTURE_METRICS_VERSION)

    def test_missing_commands_add_nothing(self) -> None:
        found = extract_capture_metrics({"C13": "Filesystem 1024-blocks Free %Used Iused %Iused Mounted on\n/dev/hd4 98304 48788 51% 3033 22% /\n"})
        self.assertEqual(set(found), {"filesystem"})
        self.assertEqual(found["filesystem"]["capacity_percent"]["value"], 51)


class ReaderTests(unittest.TestCase):
    def test_vmstat_time_stamp_columns(self) -> None:
        text = (
            "  r   b   p        avm        fre    fi    fo    pi    po    fr     sr    in     sy    cs us sy id wa    pc    ec hr mi se\n"
            "  9   0   0     620881    1547131     0     1     0     0     0      0    34    154   255 50 10 30 10  0.01   0.9 19:13:34\n"
            "  4   0   0     620883    1547128     0     0     2     4     0      0     0     21   184 40 20 30 10  0.00   0.3 19:13:39\n"
        )
        values = _vmstat(text)
        self.assertEqual(values["us"], 40)
        self.assertEqual(values["sy"], 20)
        self.assertEqual(values["po"], 4)
        self.assertEqual(values["r"], 4)

    def test_df_lists_a_mount_once(self) -> None:
        text = (
            "Filesystem    1024-blocks      Used      Free %Used Mounted on\n"
            "/dev/hd4            98304     49516     48788   51% /\n"
            "Filesystem    1024-blocks      Free %Used    Iused %Iused Mounted on\n"
            "/dev/hd4            98304     48788   51%     3033    22% /\n"
        )
        used, inodes = _df(text)
        self.assertEqual(used, [51.0])
        self.assertEqual(inodes, [22.0])

    def test_uptime_days(self) -> None:
        loads, days = _uptime("  05:16PM   up 243 days,   4:40,  1 user,  load average: 9.79, 9.27, 9.22")
        self.assertEqual(loads, [9.79, 9.27, 9.22])
        self.assertAlmostEqual(days, 243 + 280 / 1440)
        self.assertEqual(_uptime("no clock here"), ([], None))

    def test_rule_keys(self) -> None:
        self.assertEqual(rule_metric_key("/usr", "%Used"), "usr_used_percent")
        self.assertEqual(rule_metric_key("/", "%Used"), "root_used_percent")
        self.assertEqual(rule_metric_key("LPAR", "VP:EC"), "vp_ec")
        self.assertEqual(rule_metric_key("LPAR", "AVG us+sy"), "avg_us_plus_sy")


class PolicyTests(unittest.TestCase):
    def test_thresholds_tab_entry_regrades_a_capture_metric_only(self) -> None:
        result = to_analysis_result(assess(LABHOST), input_kind="raw_command_output")
        parsed = result["parsed_metrics"]
        before_rule = dict(parsed["categories"]["filesystem"]["metrics"]["usr_used_percent"])
        apply_capture_policy(parsed, {
            ("filesystem", "capacity_percent"): {"warning_threshold": 95, "critical_threshold": 98, "origin": "asset_override"},
            ("filesystem", "usr_used_percent"): {"warning_threshold": 1, "critical_threshold": 2},
            ("memory", "memory_used_percent"): {"enabled": False},
        })
        capacity = parsed["categories"]["filesystem"]["metrics"]["capacity_percent"]
        self.assertEqual((capacity["threshold_warning"], capacity["threshold_critical"]), (95, 98))
        self.assertEqual(capacity["severity"], "healthy")
        self.assertEqual(capacity["threshold_source"], "asset_override")
        self.assertEqual(parsed["categories"]["filesystem"]["metrics"]["usr_used_percent"], before_rule)
        self.assertEqual(parsed["categories"]["memory"]["metrics"]["memory_used_percent"]["severity"], "not_assessed")
        self.assertEqual(result["overall_health_score"], assess(LABHOST).score)

    def test_empty_policy_is_a_no_op(self) -> None:
        parsed = {"categories": {"cpu_processor": {"metrics": {"idle_percent": {"value": 5, "source": "capture"}}}}}
        self.assertIs(apply_capture_policy(parsed, {}), parsed)
        self.assertIsNone(apply_capture_policy(None, {("a", "b"): {}}))


if __name__ == "__main__":
    unittest.main()

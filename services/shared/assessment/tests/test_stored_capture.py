"""A collector tar.gz that holds command text is a raw capture, not JSON-only."""
from __future__ import annotations

import gzip
import io
import json
import tarfile
import unittest

from services.shared.assessment.config import config_from_payload
from services.shared.assessment.detect import recover_collection
from services.shared.assessment.stored_capture import (
    plan_file_rescore,
    should_regrade_collection,
    split_object_location,
)

RAW = """##### [C13] df -k
Filesystem    1024-blocks      Free %Used    Iused %Iused Mounted on
/dev/hd4          6291456   6212368    2%     3871     1% /
"""


def _tar_gz(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, payload in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    return buffer.getvalue()


class StoredCaptureTests(unittest.TestCase):
    def test_an_absolute_nfs_path_is_not_split_into_an_empty_bucket(self):
        path = "/mnt/nfs_data/uploads/00AABBCCDDEE-19720530T081700Z.tar.gz"
        self.assertEqual(split_object_location(path), ("file", path))
        self.assertEqual(split_object_location("uploads/2026/file.tar.gz"), ("object", "uploads", "2026/file.tar.gz"))

    def test_json_metrics_are_not_regraded_even_when_a_section_contains_markers(self):
        parsed = {"categories": {"cpu_processor": {"metrics": {"wait_percent": {"score": 40, "severity": "warning"}}}}}
        quoted = '"##### [C01] date\\nTue Jan 1 00:00:00 GMT 2026"'
        self.assertFalse(should_regrade_collection(quoted, parsed, "collector_archive"))
        self.assertFalse(should_regrade_collection("##### [C01] date\n", parsed, "collector_archive"))
        self.assertTrue(should_regrade_collection(
            "##### [C13] df\n",
            {"assessment": {"score_model": "collected_equal_weight"}},
            "collector_archive",
        ))
        self.assertTrue(should_regrade_collection("##### [C02] uname\n", {}, "raw_command_output"))
        self.assertFalse(should_regrade_collection("", parsed, "collector_archive"))

    def test_a_tar_gz_with_command_text_is_reassessed_and_json_only_is_not(self):
        config = config_from_payload({})
        archive = _tar_gz({
            "diagnostic.json": json.dumps({"summary": {"overall_status": "warning"}}).encode(),
            "00AABBCCDDEE-19720530T081700Z.txt": RAW.encode(),
        })
        self.assertIn("##### [C13]", recover_collection(archive))
        planned = plan_file_rescore(archive, {"summary": "{}"}, "00AABBCCDDEE-19720530T081700Z.tar.gz", None, config)
        self.assertIsNotNone(planned)
        self.assertNotEqual(planned["overall_health_score"], 67)
        self.assertIn("##### [C13]", planned["raw_sections"]["collection"])
        self.assertEqual(planned["parsed_metrics"]["assessment"]["score_model"], "collected_equal_weight")

        json_only = _tar_gz({"diagnostic.json": b'{"summary": {"overall_status": "warning"}}'})
        self.assertIsNone(plan_file_rescore(json_only, {"summary": "{}"}, "host-19720530T081700Z.tar.gz", None, config))

        gzip_only = gzip.compress(RAW.encode())
        gzipped = plan_file_rescore(gzip_only, {}, "00AABBCCDDEE-19720530T081700Z.gz", None, config)
        self.assertIsNotNone(gzipped)
        self.assertNotEqual(gzipped["overall_health_score"], 67)

    def test_a_full_capture_spread_across_nested_files_assesses_every_area(self):
        import gzip as gzip_mod
        from services.shared.assessment.catalog import BY_ID
        from services.shared.assessment.tests.test_rulebook import SAMPLES

        groups = {"aix/os/base.txt": [], "aix/cpu/cpu.txt": [], "nested/memory/mem.txt": [], "disk/lvm.txt": [], "net/sec/vios.txt": []}
        for check_id, (body, _grade) in SAMPLES.items():
            command = BY_ID[check_id]["commands"][0]
            block = f"##### [{command}] {check_id}\n{body}\n"
            if check_id.startswith("CPU"):
                groups["aix/cpu/cpu.txt"].append(block)
            elif check_id.startswith("MEM"):
                groups["nested/memory/mem.txt"].append(block)
            elif check_id.startswith("DSK"):
                groups["disk/lvm.txt"].append(block)
            elif check_id.startswith(("NET", "SEC", "VIO")):
                groups["net/sec/vios.txt"].append(block)
            else:
                groups["aix/os/base.txt"].append(block)
        members = {name: "".join(parts).encode() for name, parts in groups.items()}
        members["aix/os/base.txt.gz"] = gzip_mod.compress(members.pop("aix/os/base.txt"))
        archive = _tar_gz(members)
        text = recover_collection(archive)
        self.assertIn("##### [C13]", text)
        self.assertIn("##### [C30]", text)
        self.assertIn("##### [C41]", text)
        self.assertIn("##### [V07]", text)
        planned = plan_file_rescore(archive, {"summary": "{}"}, "00AABBCCDDEE-19720530T081700Z.tar.gz", None, config_from_payload({}))
        assessed = {
            key for key, value in planned["parsed_metrics"]["categories"].items()
            if value.get("coverage") != "none" and value.get("status") not in ("not_assessed", "unknown")
        }
        for key in (
            "cpu_processor", "memory", "paging_swap", "filesystem", "lvm_storage_configuration",
            "fibre_channel_san", "network", "processes_services", "virtualization_vios_lpar",
            "os_system_boot", "hardware_devices", "configuration_tuning_compliance", "licensing_security",
        ):
            self.assertIn(key, assessed, key)


if __name__ == "__main__":
    unittest.main()

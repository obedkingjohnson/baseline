"""aix-snapit raw captures: command, then a hash/star/dash banner, then output.

Appendix A files keep ``##### [Cnn]`` markers. aix-snapit does not. These
tests use short sanitized blocks, not a customer capture.
"""
from __future__ import annotations

import io
import tarfile
import unittest

from services.shared.assessment.config import AssessmentConfig
from services.shared.assessment.detect import (
    looks_like_raw,
    recover_collection,
    split_markers,
)
from services.shared.assessment.engine import assess, evaluate_check
from services.shared.assessment.grades import Grade
from services.shared.assessment.identity import identify_capture, os_level_from
from services.shared.assessment.stored_capture import plan_file_rescore, should_regrade_collection


HASH = "################################"
STAR = "********************************"
DASH = "-------------------------------------------------------------"


def _block(command: str, body: str, banner: str = HASH) -> str:
    return f"{command}\n{banner}\n{body.rstrip()}\n\n"


SNAP = "".join([
    _block("date", "Tue Apr 22 17:16:44 GMT 2025"),
    _block("uname -a", "AIX aix-lab-01 2 7 00AABBCCDDEE"),
    _block("who -b", "   .        system boot Aug 22 12:36"),
    _block("oslevel -s", "7200-05-01-2038"),
    _block("instfix -i |grep ML", "    All filesets for 7200-05_AIX_ML were found."),
    _block("bootinfo -b", "hdisk3\n\n################################\n"),
    _block("bootlist -m normal -o", "hdisk3 blv=hd5 pathid=0\nhdisk3 blv=hd5 pathid=1"),
    _block("df -tk", """Filesystem    1024-blocks      Used      Free %Used Mounted on
/dev/hd4          6291456     79088   6212368    2% /
/dev/hd9var       4194304   4000000    194304   96% /var"""),
    _block("lparstat -i", """Type                                       : Shared-SMT-8
Mode                                       : Uncapped
Entitled Capacity                          : 1.00
Online Virtual CPUs                        : 4
Maximum Virtual CPUs                       : 6
Maximum Capacity                           : 6.00
Online Memory                              : 102400 MB
Maximum Memory                             : 153600 MB
Variable Capacity Weight                   : 128
Active CPUs in Pool                        : 126
Physical CPU Percentage                    : 25.00%
Entitled Capacity of Pool                  : 7290
Maximum Capacity of Pool                   : 12600"""),
    _block("lsps -s", "Total Paging Space   Percent Used\n      33280MB               1%"),
    _block("svmon -G", "memory     26214400    18893107     7321293     5762776    15994535     Ded"),
])


class SnapitSplitTests(unittest.TestCase):
    def test_hash_delimited_commands_map_onto_rulebook_sections(self):
        sections = split_markers(SNAP)
        self.assertIn("00AABBCCDDEE", sections["C02"])
        self.assertIn("7200-05-01-2038", sections["C04"])
        self.assertIn("All filesets for 7200-05", sections["C04"])
        self.assertIn("hdisk3", sections["C05"])
        self.assertIn("pathid=1", sections["C05"])
        self.assertIn("96% /var", sections["C13"])
        self.assertIn("Shared-SMT-8", sections["C30"])
        self.assertIn("33280MB", sections["C41"])
        self.assertIn("15994535", sections["C40"])
        self.assertNotIn("hdisk3", sections.get("C02", ""))

    def test_star_banner_and_entstat_dash_banner(self):
        text = (
            _block("uname -a", "AIX host 2 7 00AABBCCDDEE", STAR)
            + "entstat\n"
            + DASH
            + "\nETHERNET STATISTICS (ent0) :\nTransmit Errors: 0\nReceive Errors: 0\n"
            + "#########################\n"
            + "-------------------------------------------------------------\n"
            + "ETHERNET STATISTICS (ent1) :\nTransmit Errors: 4\n"
            + "#########################\n"
            + "\nnetstat -s\n"
            + "4384278472 packets sent\n"
            + "228296387 data packets (297429024316 bytes) retransmitted\n"
        )
        sections = split_markers(text)
        self.assertIn("ent0", sections["C52"])
        self.assertIn("ent1", sections["C52"])
        self.assertNotIn("packets sent", sections["C52"])
        self.assertIn("retransmitted", sections["C54"])

    def test_errpt_detail_dashes_stay_inside_the_errpt_block(self):
        text = (
            _block("errpt", "A924A5FC   0419210925 P S SYSPROC        SOFTWARE PROGRAM ABNORMALLY TERMINATED")
            + "errpt -a\n"
            + ("-" * 75)
            + "\nLABEL:          CORE_DUMP\nIDENTIFIER:     A924A5FC\n"
            + ("-" * 75)
            + "\nToo many stack elements.\n"
            + ("-" * 75)
            + "\nLABEL:          SC_DISK_PCM_ERR9\nDescription\nPATH HAS RECOVERED\n"
        )
        sections = split_markers(text)
        self.assertIn("CORE_DUMP", sections["C11"])
        self.assertIn("PATH HAS RECOVERED", sections["C11"])
        self.assertIn("A924A5FC", sections["C11"])
        self.assertNotIn("C12", sections)

    def test_stray_hash_between_boot_commands_does_not_steal_the_disk(self):
        text = (
            "bootinfo -b\n"
            + HASH
            + "\nhdisk3\n\n################################\n\n"
            + "bootinfo -r\n"
            + HASH
            + "\n100 GB\n"
        )
        sections = split_markers(text)
        self.assertIn("hdisk3", sections["C05"])
        self.assertIn("100 GB", sections["C05"])

    def test_bare_commands_without_a_banner_still_split(self):
        text = (
            _block("date", "Tue Apr 22 17:16:44 GMT 2025")
            + "netstat -D\n\nSource Ipkts Opkts\n"
            + "iostat -D\n\nhdisk1          xfer:  %tm_act      bps      tps\n"
            + "                          0.2     26.3K     2.5\n"
            + "errpt\nIDENTIFIER TIMESTAMP  T C RESOURCE_NAME  DESCRIPTION\n"
        )
        sections = split_markers(text)
        self.assertIn("Apr 22", sections["C01"])
        self.assertNotIn("Source Ipkts", sections["C01"])
        self.assertIn("%tm_act", sections["C68"])
        self.assertNotIn("Source Ipkts", sections["C68"])
        self.assertIn("IDENTIFIER", sections["C11"])
        self.assertNotIn("IDENTIFIER", sections["C68"])

    def test_appendix_a_markers_are_unchanged(self):
        text = """##### [C04] oslevel -s
7200-05-01-2038
##### [C13] df -k
Filesystem 1024-blocks Free %Used Iused %Iused Mounted on
/dev/hd4 100 50 2% 10 1% /
##### [V01] ioslevel
3.1.4.21
"""
        sections = split_markers(text)
        self.assertEqual(set(sections), {"C04", "C13", "V01"})
        self.assertIn("7200-05-01-2038", sections["C04"])
        self.assertNotIn("#####", sections["C13"])

    def test_an_lsattr_iostat_row_is_not_an_iostat_command(self):
        text = _block(
            "lsattr -El sys0",
            "iostat          false     Continuously maintain DISK I/O history              True\n"
            "maxuproc        16480     Maximum number of PROCESSES",
        )
        text += "iostat -D\n\nhdisk1          xfer:  %tm_act      bps      tps\n 0.2 26.3K 2.5\n"
        sections = split_markers(text)
        self.assertIn("maxuproc", sections["C10"])
        self.assertIn("iostat", sections["C10"])
        self.assertNotIn("maxuproc", sections["C68"])
        self.assertIn("%tm_act", sections["C68"])

    def test_lspath_maps_to_the_multipath_section(self):
        text = _block("lspath", "Enabled hdisk0 fscsi0\nEnabled hdisk0 fscsi1\nMissing hdisk4 fscsi2")
        sections = split_markers(text)
        self.assertIn("Missing hdisk4", sections["C63"])

    def test_profile_banner_inside_output_is_not_a_new_command(self):
        text = _block("cat /etc/profile", "PATH=/usr/bin\n################################################################\n# System wide profile\n")
        text += _block("uname -a", "AIX host 2 7 00AABBCCDDEE")
        sections = split_markers(text)
        self.assertIn("System wide profile", sections["C85"])
        self.assertIn("00AABBCCDDEE", sections["C02"])

    def test_looks_like_raw_and_archive_members(self):
        self.assertTrue(looks_like_raw(SNAP))
        self.assertFalse(looks_like_raw(b"hostname\naix-lab-01\n"))
        self.assertTrue(looks_like_raw(b"##### [C02] uname -a\nAIX host 2 7 00AABBCCDDEE\n"))
        buf = io.BytesIO()
        payload = SNAP.encode()
        with tarfile.open(fileobj=buf, mode="w:gz") as archive:
            info = tarfile.TarInfo("snap/aix-snapit.txt")
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
        recovered = recover_collection(buf.getvalue())
        self.assertIn("uname -a", recovered)
        self.assertIn("00AABBCCDDEE", recovered)


class SnapitAssessmentTests(unittest.TestCase):
    def test_identity_and_a_real_score(self):
        result = assess(SNAP, AssessmentConfig())
        self.assertEqual(result.identity["hostname"], "aix-lab-01")
        self.assertEqual(result.identity["machine_id"], "00AABBCCDDEE")
        self.assertEqual(result.identity["os_level"], "7200-05-01-2038")
        self.assertEqual(result.identity["collected_at"], "2025-04-22T17:16:44Z")
        grades = {check.check_id: check for check in result.checks}
        self.assertTrue(grades["OS-02"].collected)
        self.assertTrue(grades["OS-10"].collected)
        self.assertIs(grades["OS-10"].grade, Grade.CRITICAL)
        self.assertTrue(grades["CPU-01"].collected)
        self.assertTrue(grades["MEM-02"].collected)
        self.assertTrue(grades["MEM-05"].collected)
        self.assertIsNotNone(result.score)
        self.assertGreater(result.score, 0)
        self.assertEqual(identify_capture("aix-snapit.host", SNAP)["machine_id"], "00AABBCCDDEE")
        self.assertEqual(os_level_from(SNAP), "7200-05-01-2038")

    def test_mpstat_d_reads_named_affinity_columns(self):
        text = """cpu     cs    ics  bound rq push S3pull S3grd S0rd S1rd S2rd S3rd S4rd S5rd ilcs vlcs S3hrd S4hrd S5hrd %nsp
ALL 278552791178 5668343019 2 29 672 0 0 68.6 21.7 0.0 9.7 2.5 1.5 1906066295 19962687793 100.0 0.4 0.6 0
"""
        cpu08 = evaluate_check("CPU-08", text, AssessmentConfig())
        cpu09 = evaluate_check("CPU-09", text, AssessmentConfig())
        self.assertTrue(cpu08.collected, cpu08.summary if hasattr(cpu08, "summary") else cpu08)
        remote = next(issue for issue in cpu08.issues if issue.attribute == "AVG remote")
        self.assertEqual(remote.value, 4.0)
        self.assertTrue(cpu09.collected)
        ratio = cpu09.issues[0].value
        self.assertLess(ratio, 15)
        self.assertGreater(ratio, 5)

    def test_short_mpstat_sample_still_grades(self):
        text = """cpu  S0rd  S1rd  S2rd  S3rd  S4rd  S5rd  S3hrd  S4hrd  S5hrd
ALL  70.1  18.0   0.0   9.8   2.1   0.0   98.5    1.5    0.0
"""
        result = evaluate_check("CPU-08", text, AssessmentConfig())
        remote = next(issue for issue in result.issues if issue.attribute == "AVG remote")
        self.assertEqual(remote.value, 2.1)

    def test_lsps_summary_is_paging_usage(self):
        text = "Total Paging Space   Percent Used\n      33280MB               12%\n"
        result = evaluate_check("MEM-05", text, AssessmentConfig())
        self.assertTrue(result.collected)
        used = next(issue for issue in result.issues if issue.attribute == "used %")
        self.assertEqual(used.value, 12.0)
        size = next(issue for issue in result.issues if issue.attribute == "size GB")
        self.assertEqual(size.value, 32.5)

    def test_svmon_paging_line_still_wins(self):
        text = "pg space    8519680       63774\n"
        result = evaluate_check("MEM-05", text, AssessmentConfig())
        self.assertTrue(result.collected)
        used = next(issue for issue in result.issues if issue.attribute == "used %")
        self.assertLess(used.value, 2)

    def test_iostat_d_numbers_are_on_the_following_line(self):
        text = """hdisk1          xfer:  %tm_act      bps      tps      bread      bwrtn
                          0.2     26.3K     2.5        4.0K      22.3K
                read:      rps  avgserv  minserv  maxserv   timeouts      fails
                          0.1      1.1      0.4      9.8           0          0
               write:      wps  avgserv  minserv  maxserv   timeouts      fails
                          2.4      1.1      0.5      3.5           0          0
               queue:  avgtime  mintime  maxtime  avgwqsz    avgsqsz     sqfull
                          0.0      0.0      0.2      0.0        0.0         0.0
"""
        result = evaluate_check("DSK-10", text, AssessmentConfig())
        self.assertTrue(result.collected)
        serv = next(issue for issue in result.issues if "serv" in issue.attribute)
        self.assertLess(serv.value, 5)

    def test_tunable_suffixes_and_wrapped_names(self):
        network = """sb_max                    16K    1M     16K    4K     8E-1   byte              D
tcp_sendspace             262144 262144 262144 4096 8000000 byte C
"""
        result = evaluate_check("NET-07", network, AssessmentConfig())
        self.assertTrue(result.collected)
        sb = next(issue for issue in result.issues if issue.object == "sb_max")
        self.assertEqual(sb.value, 16 * 1024)
        wrapped = """j2_dynamicBufferPreallocation
                          8      16     16     0      256    16K slabs         D
"""
        ioo = evaluate_check("DSK-13", wrapped, AssessmentConfig())
        self.assertTrue(ioo.collected)
        prealloc = next(issue for issue in ioo.issues if issue.object == "j2_dynamicBufferPreallocation" and issue.attribute == "CUR")
        self.assertEqual(prealloc.value, 8)

    def test_lspv_state_stays_on_its_own_line(self):
        text = """hdisk0  00c13ff85c6e670f  rootvg  active
hdisk6  00c13fd8426e6f9f  FCUBSDBG_FG1_NSD1
hdisk7  00c13fd8426e7162  FCUBSDBG_FG2_NSD1
"""
        result = evaluate_check("DSK-01", text, AssessmentConfig())
        self.assertIs(result.grade, Grade.PASS)

    def test_zero_stale_counters_are_not_stale_logical_volumes(self):
        text = "STALE PPs:          0                      BB POLICY:      relocatable\nhd4 jfs2 12 24 2 open/syncd /\n"
        result = evaluate_check("DSK-03", text, AssessmentConfig())
        self.assertIs(result.grade, Grade.PASS)

    def test_minperm_percentage_is_not_the_page_count(self):
        text = """minperm%                  3      3      3      1      100    %% memory         D
maxperm%                  90     90     90     1      100    %% memory         D
maxclient%                90     90     90     1      100    %% memory         D
minperm = "760301"              # STATIC (never restored)
"""
        result = evaluate_check("MEM-07", text, AssessmentConfig())
        self.assertIs(result.grade, Grade.PASS)

    def test_a_restricted_legend_does_not_mark_every_tunable(self):
        text = """R = Restricted
clean_partial_conns       1      0      1      0      1      boolean           D
"""
        result = evaluate_check("NET-07", text, AssessmentConfig())
        self.assertTrue(result.collected)
        self.assertTrue(all(issue.band != "restricted" for issue in result.issues))

    def test_commented_tmout_is_not_a_configured_timeout(self):
        text = "# TMOUT=120\nPATH=/usr/bin:/etc\n"
        result = evaluate_check("SEC-09", text, AssessmentConfig())
        self.assertTrue(result.collected)
        tmout = next(issue for issue in result.issues if issue.attribute == "TMOUT")
        self.assertEqual(tmout.value, "unset")

    def test_nameserver_output_without_a_routing_table_does_not_invent_a_missing_route(self):
        text = "nameserver 10.20.1.53\nnameserver 10.20.1.54\nhosts = local, bind\n"
        result = evaluate_check("NET-08", text, AssessmentConfig())
        self.assertTrue(result.collected)
        self.assertFalse(any(issue.attribute == "default route" and issue.grade is Grade.MODERATE for issue in result.issues))

    def test_rescore_accepts_snapit_text(self):
        self.assertTrue(should_regrade_collection(SNAP, {}, "raw_command_output"))
        planned = plan_file_rescore(SNAP.encode(), {}, "aix-snapit.txt", None, AssessmentConfig())
        self.assertIsNotNone(planned)
        self.assertGreater(planned["overall_health_score"], 0)
        self.assertFalse(should_regrade_collection("hostname\naix-lab-01\n", {}, "raw_command_output"))


if __name__ == "__main__":
    unittest.main()

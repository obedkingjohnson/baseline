"""Sample-result grades, collected-only scoring, raw detection and alert toggles.

Expected grades are the check roll-up (Critical > Moderate > Low > Pass).
Info never replaces a Pass. Where the sample sentence and the printed output
disagree, the assertion follows the rules and the note next to the sample
says how that was resolved.
"""
from __future__ import annotations

from datetime import date
import gzip
import io
import unittest

from services.shared.assessment.catalog import CHECK_IDS, PAIR_CHECKS
from services.shared.assessment.config import DEFAULT_SITE, AssessmentConfig
from services.shared.assessment.detect import KIND_ARCHIVE, KIND_RAW, detect_input
from services.shared.assessment.engine import assess, evaluate_check
from services.shared.assessment.grades import Grade
from services.shared.assessment.handlers import HANDLERS
from services.shared.assessment.present import alert_findings
from services.shared.assessment.result import CheckResult
from services.shared.assessment.scoring import health_percent


# Printed sample output, plus the worked-example lines a sample block omits
# (DSK-08 high water marks, DSK-09 field example, DSK-13's related counter).
SAMPLES: dict[str, tuple[str, Grade]] = {
"OS-01": ("""Tue Apr 22 17:16:44 GMT 2025
AIX aix-lab-01 2 7 00AABBCCDDEE
Processor Type: PowerPC_POWER9
Processor Implementation Mode: POWER 9
         .        system boot  Aug 22 12:36
  05:16PM   up 243 days,   4:40,  1 user,  load average: 9.79, 9.27, 9.22
""", Grade.PASS),  # sample sentence says Info for the displays; rule 7 is Pass and Info does not roll up
"OS-02": ("""7200-05-01-2038
    All filesets for 7200-05_AIX_ML were found.
""", Grade.LOW),
"OS-03": ("""hdisk3
hdisk3 blv=hd5 pathid=0
hdisk3 blv=hd5 pathid=1
hdisk3 blv=hd5 pathid=2
hdisk3 blv=hd5 pathid=3
hdisk7          00c13ff85d1a2b3c                    altinst_rootvg
hdisk3          00c13ff85c6e670f                    rootvg          active
""", Grade.PASS),
"OS-04": ("(no output)\n", Grade.PASS),
"OS-05": ("""sys0!system:VH950_111 (t) VH950_092 (p) VH950_111 (t)
fcs4!7710322577107501.070200a5
""", Grade.INFO),
"OS-06": ("""primary              /dev/lg_dumplv
secondary            /dev/sysdumpnull
always allow dump    FALSE
Estimated dump size in bytes: 1879048192
PP SIZE:         512 megabyte(s)
PPs:             4
""", Grade.LOW),
"OS-07": ("""autorestart     true      Automatically REBOOT OS after a crash
iostat          false     Continuously maintain DISK I/O history
maxuproc        16480     Maximum number of PROCESSES
""", Grade.LOW),  # sample sentence only mentions autorestart Pass; iostat=false is Low and wins the roll-up
"OS-08": ("""IDENTIFIER TIMESTAMP  T C RESOURCE_NAME  DESCRIPTION
A924A5FC   0419210925 P S SYSPROC        SOFTWARE PROGRAM ABNORMALLY TERMINATED
F31FFAC3   0413000225 I H hdisk5         PATH HAS RECOVERED
DE3B8540   0412233825 P H hdisk5         PATH HAS FAILED
""", Grade.MODERATE),
"OS-09": (""" syslogd    ras      3801478  active
 xntpd      tcpip             inoperative
 ctrmc      rsct     6488442  active
""", Grade.MODERATE),
"OS-10": ("""Filesystem    1024-blocks      Free %Used    Iused %Iused Mounted on
/dev/hd4          6291456   6212368    2%     3871     1% /
/dev/hd9var       4194304    209715   95%     2915     6% /var
""", Grade.CRITICAL),
"OS-11": ("""/etc/filesystems:  /usr/app:  dev = /dev/applv  vfs = jfs2  mount = true
mount:  /dev/applv  /usr/app  jfs2  Aug 22 12:36 rw,log=INLINE
""", Grade.PASS),
"OS-12": ("""fcs0     Available C2-T1      Virtual Fibre Channel Client Adapter
hd1      Defined              Logical volume
hdisk9   Available   C5-T1-01   MPIO IBM 2076 FC Disk
""", Grade.PASS),
"OS-14": ("""server 10.20.1.10
server 10.20.1.11
driftfile /etc/ntp.drift
""", Grade.PASS),
"CPU-01": ("""Type                       : Shared-SMT-8
Mode                       : Uncapped
Variable Capacity Weight   : 128
""", Grade.PASS),
"CPU-02": ("""Entitled Capacity          : 1.00
Online Virtual CPUs        : 4
Active CPUs in Pool        : 126
""", Grade.MODERATE),
"CPU-03": ("Physical CPU Percentage    : 25.00%\n", Grade.LOW),
"CPU-04": ("""Online Virtual CPUs        : 4
Maximum Virtual CPUs       : 6
Entitled Capacity          : 1.00
Maximum Capacity           : 6.00
""", Grade.PASS),
"CPU-05": ("""Entitled Capacity of Pool      : 7290
Maximum Capacity of Pool       : 12600
Active Physical CPUs in system : 160
""", Grade.PASS),
"CPU-06": ("""%user  %sys  %wait  %idle physc %entc  lbusy   app  vcsw phint
 57.0  18.0    0.0   25.0  2.00 100.0   40.2 10.31 17226    12
 55.0  18.0    0.0   27.0  2.00  99.9   38.5 10.40 16433    11
 55.0  21.0    0.0   24.0  1.99  99.7   39.1 10.62 15676     9
 54.0  15.0    0.0   31.0  2.00 100.0   35.0 10.28 14263    10
 55.0  13.0    0.0   32.0  2.00  99.8   33.6 10.55 14614     8
""", Grade.LOW),
"CPU-07": ("""System configuration: lcpu=24 mem=307200MB ent=2.00
  r  b  p   w      avm       fre  fi  fo  pi  po  fr  sr    in     sy     cs us sy id wa    pc    ec
  3  0  0   0 40812345  26860011   0   2   0   0   0   0   410  12001   5210 20  5 75  0  0.80  40.1
 16  0  0   0 40839010  26836743   0  44   0   0   0   0  1142  65062  17226 57 18 25  0  2.00 100.0
 14  0  0   2 40856494  26819258   0   0   0   0   0   0   920  52686  16433 55 18 27  0  2.00  99.9
 17  1  0  12 40865613  26810139   0   0   0   0   0   0   918  67505  15676 55 21 24  0  1.99  99.7
 12  0  0   0 40863112  26812640   0   0   0   0   0   0   555  39431  14263 54 15 31  0  2.00 100.0
 13  0  0   0 40862977  26812548   0 223   0   0   0   0   557  54682  14614 55 13 32  0  2.00  99.8
""", Grade.LOW),
"CPU-08": ("""cpu  S0rd  S1rd  S2rd  S3rd  S4rd  S5rd  S3hrd  S4hrd  S5hrd
ALL  70.1  18.0   0.0   9.8   2.1   0.0   98.5    1.5    0.0
ALL  68.0  18.9   0.0   9.5   3.4   0.2   97.9    2.0    0.1
ALL  69.5  18.4   0.0   9.6   2.5   0.0   98.3    1.7    0.0
""", Grade.PASS),
"CPU-09": ("""cpu   ilcs  vlcs
ALL  120   900
ALL  140  1000
ALL  100  1100
""", Grade.LOW),
"CPU-10": ("""%user %sys %wait %idle physc %entc lbusy   app  vcsw phint %hypv hcalls
 55.0 18.0   0.0  27.0  2.00  99.9  38.5 10.40 16433    11   4.1   9821
 56.0 17.0   0.0  27.0  2.00  99.8  37.9 10.51 15910    10   5.3  10233
 54.0 19.0   0.0  27.0  2.00  99.9  39.0 10.33 16120    12   3.9   9655
 55.0 18.0   0.0  27.0  2.00 100.0  41.2 10.20 17801    14  12.6  15402
 55.0 17.0   0.0  28.0  2.00  99.7  36.8 10.62 15377     9   4.6   9988
""", Grade.PASS),
"CPU-11": ("""NAME                 CUR    DEF    BOOT   MIN   MAX    UNIT     TYPE
vpm_xvcpus           0      0      0      -1    8    processors  D
vpm_throughput_mode  2      2      2      0     8      mode     D
""", Grade.PASS),
"MEM-01": ("""Online Memory              : 102400 MB
Maximum Memory             : 153600 MB
""", Grade.PASS),
"MEM-02": ("memory     26214400    18893107     7321293     5762776    15994535     Ded\n", Grade.PASS),
"MEM-03": ("memory  26214400 pin 5762776\nmaxpin% = 90\n", Grade.PASS),
"MEM-04": ("L  16 MB          -        0       0       0        0\n", Grade.PASS),
"MEM-05": ("""pg space    8519680       63774
npswarn = 4096   npskill = 1024
""", Grade.PASS),
"MEM-06": ("""  r  b      avm       fre  fi  fo  pi  po   fr    sr
  3  0 40812345  26860011   0   2   2   5    0     0
 16  0 40839010  26836743   0  44   0   0  120   300
 14  0 40856494  26819258   0   0   4  12  300  1500
 17  1 40865613  26810139   0   0   0   0   80   200
 12  0 40863112  26812640   0   0   0   0   90   250
 13  0 40862977  26812548   0 223   0   0  110   260
""", Grade.MODERATE),
"MEM-07": ("minperm% 3\nmaxperm% 90\nmaxclient% 90\nnumclient% 11.5\n", Grade.PASS),
"MEM-08": ("50302 paging space page outs\n", Grade.INFO),
"MEM-09": ("REF1   SRAD        MEM      CPU\n          0   49152.00   0-15\n          1   53248.00   16-31\n", Grade.PASS),
"MEM-10": (""" 000  00    2 ---   27.9GB  ---- 9.6%   27.9GB  1.7GB  1.1MB 24.0%
 003  02    3 ---    2.7GB  ---- 0.9%    2.7GB 240.4MB 0.2MB  9.4%
 005  04    4 ---   35.0GB  ---- 12.0%  35.0GB 31.5GB  9.1MB  3.2%
""", Grade.LOW),
"MEM-11": ("""minfree              960    960    960    8     200    4KB  D
maxfree              1088   1088   1088   16    300    4KB  D
kernel_heap_psize    65536  65536  65536  4096  8000   bytes B
lgpg_size            0      0      0      0     16     MB   D
lgpg_regions         0      0      0      0     16     count D
##Restricted tunables
strict_maxclient     1      1      1      0     1      boolean D
""", Grade.PASS),
"NET-01": ("""en0: flags=1e084863<UP,BROADCAST,NOTRAILERS,RUNNING,SIMPLEX,MULTICAST>
        inet 10.20.1.50 netmask 0xffffff00 broadcast 10.20.1.255
""", Grade.PASS),
"NET-02": ("en0: state up mtu 9000 mtu_bypass on\n", Grade.INFO),
"NET-03": ("""ETHERNET STATISTICS (ent0) :
Transmit Errors: 0
Receive Errors: 0
Packets Dropped: 0
Bad Packets: 0
CRC Errors: 0
""", Grade.PASS),
"NET-04": ("""Hypervisor Send Failures: 0
Hypervisor Receive Failures: 0
  Tiny         512    2048       612
""", Grade.LOW),  # zero failures would Pass; Tiny Max Allocated 612 > Min 512 is Low and wins
"NET-05": ("By size   inuse   calls  failed  delayed  free  hiwat  freed\n", Grade.PASS),
"NET-06": ("48211443 packets sent\n1210 data packets (512 bytes) retransmitted\n", Grade.LOW),
"NET-07": ("""tcp_sendspace        16384  16384  16384  4096  8000  byte C
tcp_recvspace        16384  16384  16384  4096  8000  byte C
sb_max               1048576 1048576 1048576 4096 8000 byte D
rfc1323              0      0      0      0     1     boolean C
use_isno             1      1      1      0     1     boolean D
en0: tcp_sendspace 524288 tcp_recvspace 524288 rfc1323 1
""", Grade.PASS),
"NET-08": ("""/etc/hosts:        10.20.1.50  aix-lab-01
nameserver 10.20.1.53
hosts = local, bind
default  10.20.1.1  UG  en0
""", Grade.LOW),
"DSK-01": ("""hdisk0   00c13ff85c6e670f   rootvg   active
hdisk1   00c13fd865e0135b   appvg    active
hdisk9   00c13fd8e3a2f1b0   None
""", Grade.PASS),
"DSK-02": ("""VOLUME GROUP: rootvg
TOTAL PPs: 438 (224256 megabytes)   FREE PPs: 19 (9728 megabytes)
TOTAL PVs: 2   STALE PVs: 0   STALE PPs: 0   ACTIVE PVs: 2
""", Grade.LOW),
"DSK-03": ("hd9var    jfs2     8    8    1  open/stale     /var\n", Grade.CRITICAL),
"DSK-04": ("hdisk1    active     1599        599\n", Grade.PASS),
"DSK-05": ("""Enabled:hdisk5:1:fscsi0:50050768102603c7
Enabled:hdisk5:2:fscsi1:50050768102603c8
Failed:hdisk5:3:fscsi2:50050768102603c9
Missing:hdisk7:0:fscsi3:50050768102603ca
""", Grade.LOW),
"DSK-06": ("algorithm shortest_queue\nhcheck_interval 60\nreserve_policy no_reserve\nqueue_depth 32\n", Grade.PASS),
"DSK-07": ("""Last 10 Minutes:  0
Last 60 Minutes:  0
Last 24 Hours:    0
Total Errors:     0
""", Grade.PASS),
"DSK-08": ("""fscsi0 dyntrk yes
fcs0 num_cmd_elems 200 max_xfer_size 0x100000
active HWM 230
pending HWM 12
""", Grade.MODERATE),  # printed sample omits the fcstat high water marks; they come from the worked example
"DSK-09": ("No Command Resource Count: 1884185\n", Grade.CRITICAL),
"DSK-10": ("""#1   hdisk1     30.0  140   120     0.6      6.1      0.4       8      0     0
#2   hdisk1      2.0    3     0     0.0      0.0      0.0       0      0     0
#3   hdisk1     48.0  230   200     0.8      9.8      0.9      25      0     0
#4   hdisk1     41.0  205   180     0.7      7.5      0.6      14      0     0
#5   hdisk1     35.0  170   150     0.5      5.0      0.3       6      0     0
""", Grade.MODERATE),
"DSK-11": ("""0 pending disk I/Os blocked with no pbuf
0 paging space I/Os blocked with no psbuf
0 filesystem I/Os blocked with no fsbuf
0 client filesystem I/Os blocked with no fsbuf
27859 external pager filesystem I/Os blocked with no fsbuf
""", Grade.MODERATE),
"DSK-13": ("""27859 external pager filesystem I/Os blocked with no fsbuf
j2_dynamicBufferPreallocation   16     16     16     0     256    slabs  D
j2_nBufferPerPagerDevice        512    512    512    512   2000   bufs   M
""", Grade.LOW),
"DSK-16": ("vgname = datavg\npervg_blocked_io_count = 1342\n", Grade.MODERATE),
"DSK-18": ("""Pseudo name=hdiskpower0
state=alive
  0  fscsi0       hdisk10     FA 1d:04  active  alive      0      0
  1  fscsi1       hdisk20     FA 2d:04  active  alive      0      0
  2  fscsi1       hdisk30     FA 3d:04  active  dead       0      3
""", Grade.MODERATE),  # sample sentence grades Errors 3 as Low; a dead path is Moderate and wins
"SEC-01": ("default minlen=0 minalpha=0 minother=0 mindiff=0 maxrepeats=8 maxage=0 loginretries=0\n", Grade.CRITICAL),
"SEC-02": ("""root    id=0   rlogin=true  sugroups=ALL
admin2  id=0
PermitRootLogin yes
""", Grade.CRITICAL),
"SEC-03": ("usw pwd_algorithm=ssha256\ndefault logindisable=0 logininterval=0 loginreenable=0 logindelay=0\n", Grade.LOW),
"SEC-05": ("telnet  stream tcp6 nowait root /usr/sbin/telnetd telnetd -a\nftp stream tcp nowait root /usr/sbin/ftpd ftpd\nshell stream tcp nowait root /usr/sbin/rshd rshd\n", Grade.MODERATE),
"SEC-09": ("umask=22\nPATH=/usr/bin:/etc:/usr/sbin:.\n(no TMOUT)\n", Grade.MODERATE),
"SEC-10": ("""bcastping = 0
clean_partial_conns = 0
ipforwarding = 1
ipignoreredirects = 0
ipsendredirects = 1
ipsrcrouteforward = 1
tcp_tcpsecure = 0
""", Grade.MODERATE),
"SEC-12": ("auditing off\n*.info /var/adm/syslog/syslog.log rotate size 10m files 4\n", Grade.MODERATE),
"SEC-14": ("ls: /var/adm/cron/cron.allow: No such file or directory\n", Grade.LOW),
"VIO-01": ("3.1.4.31\n", Grade.CRITICAL),
"VIO-03": ("devParam.adapter/vdevice/IBM,l-lan:min_buf_small 512 | 4096\n", Grade.LOW),
"VIO-05": ("vhost0    U9080.M9S.13FD8-V1-C11      0x00000037\nVTD vtscsi0\nStatus                Available\nBacking device        hdisk12\n", Grade.PASS),
"VIO-06": ("vfchost0 Status:LOGGED_IN\nname  physloc  fabric  tports  aports  swwpns  awwpns\nfcs0  loc           1      64      58    2048    2032\n", Grade.PASS),
"VIO-07": ("ETHERNET STATISTICS (ent8) :\n    State: PRIMARY\n", Grade.PASS),
"VIO-09": ("""VIOS   lsattr -El fcs0:   num_cmd_elems 2048   max_xfer_size 0x100000
Client appsrv01  lsattr -El fcs0:   num_cmd_elems 1024   max_xfer_size 0x100000
Client appsrv02  lsattr -El fcs0:   num_cmd_elems 1024   max_xfer_size 0x100000
Client dbsrv01   lsattr -El fcs0:   num_cmd_elems 1024   max_xfer_size 0x100000
""", Grade.LOW),
"VIO-10": ("Physical Port Link Status: Up\n", Grade.PASS),
"VIO-11": ("CRC Errors: 0\n", Grade.PASS),
"VIO-12": ("Packets Dropped: 0\nPackets Dropped: 0\n", Grade.PASS),
}


def _config(check_id: str) -> AssessmentConfig:
    site = dict(DEFAULT_SITE)
    assessed = None
    if check_id == "SEC-12":
        site["regulated_system"] = True
    if check_id == "VIO-01":
        assessed = date(2026, 11, 20)
    return AssessmentConfig(site=site, assessed_on=assessed)


class SampleGradeTests(unittest.TestCase):
    def test_every_check_has_a_sample(self):
        self.assertEqual(set(SAMPLES), set(CHECK_IDS))
        self.assertEqual(set(HANDLERS), set(CHECK_IDS))

    def test_sample_grades(self):
        failures = []
        for check_id, (text, expected) in SAMPLES.items():
            config = _config(check_id)
            if check_id in PAIR_CHECKS:
                config.partner_text = text
            result = evaluate_check(check_id, text, config)
            if result.grade is not expected:
                failures.append(f"{check_id}: got {result.grade.value}, expected {expected.value}; issues={[(i.attribute, i.grade.value, i.value) for i in result.issues]}")
        self.assertEqual(failures, [])


class ScoringTests(unittest.TestCase):
    def _check(self, check_id: str, grade: Grade, *, collected=True, info_only=False, enabled=True) -> CheckResult:
        return CheckResult(check_id, check_id, "CPU", grade, collected, info_only, enabled, [])

    def test_one_failure_in_a_hundred_is_99(self):
        checks = [self._check(f"C{i}", Grade.PASS) for i in range(99)]
        checks.append(self._check("bad", Grade.MODERATE))
        self.assertEqual(health_percent(checks), 99)

    def test_uncollected_checks_are_not_the_denominator(self):
        checks = [self._check(f"C{i}", Grade.PASS) for i in range(50)]
        checks += [self._check(f"M{i}", Grade.NOT_COLLECTED, collected=False) for i in range(50)]
        self.assertEqual(health_percent(checks), 100)

    def test_low_passes_and_info_is_excluded(self):
        checks = [
            self._check("a", Grade.LOW),
            self._check("b", Grade.PASS),
            self._check("c", Grade.INFO, info_only=True),
            self._check("d", Grade.CRITICAL),
        ]
        self.assertEqual(health_percent(checks), 67)

    def test_one_filesystem_warning_among_healthy_checks_is_not_67(self):
        """AIX-LAB's old 67 was a threshold score. One warning among many passes is the high 90s."""
        checks = [self._check(f"P{i}", Grade.PASS) for i in range(32)]
        checks.append(self._check("OS-10", Grade.MODERATE))
        checks += [self._check(f"N{i}", Grade.NOT_COLLECTED, collected=False) for i in range(8)]
        score = health_percent(checks)
        self.assertGreaterEqual(score, 90)
        self.assertNotEqual(score, 67)

    def test_excluding_the_critical_category_restores_a_perfect_score(self):
        from services.shared.assessment.config import config_from_payload
        from services.shared.assessment.engine import Assessment
        from services.shared.assessment.grades import status_for
        from services.shared.assessment.result import CheckResult
        checks = [CheckResult(f"P{i}", f"P{i}", "CPU", Grade.PASS, True, False, True, []) for i in range(99)]
        checks.append(CheckResult("SEC-01", "SEC-01", "Security", Grade.CRITICAL, True, False, True, []))
        included = config_from_payload({}, asset_inputs={})
        for check in checks:
            check.enabled = included.is_enabled(check.check_id)
        first = Assessment(checks=checks, config=included)
        self.assertEqual(first.score, 99)
        self.assertEqual(first.host_grade, Grade.CRITICAL)
        excluded = config_from_payload({}, asset_inputs={"excluded_categories": ["licensing_security"]})
        for check in checks:
            check.enabled = excluded.is_enabled(check.check_id)
        second = Assessment(checks=checks, config=excluded)
        self.assertEqual(second.score, 100)
        self.assertEqual(second.host_grade, Grade.PASS)
        self.assertEqual(status_for(second.host_grade), "healthy")
        restored = config_from_payload({}, asset_inputs={"excluded_categories": []})
        for check in checks:
            check.enabled = restored.is_enabled(check.check_id)
        third = Assessment(checks=checks, config=restored)
        self.assertEqual(third.score, 99)
        self.assertEqual(third.host_grade, Grade.CRITICAL)
        self.assertTrue(restored.is_enabled("SEC-01"))
        self.assertFalse(excluded.is_enabled("SEC-01"))

    def test_disabled_check_drops_out_and_restores(self):
        kept = [self._check("a", Grade.PASS), self._check("b", Grade.MODERATE)]
        self.assertEqual(health_percent(kept), 50)
        hidden = [self._check("a", Grade.PASS), self._check("b", Grade.MODERATE, enabled=False)]
        self.assertEqual(health_percent(hidden), 100)
        restored = [self._check("a", Grade.PASS), self._check("b", Grade.MODERATE, enabled=True)]
        self.assertEqual(health_percent(restored), 50)

    def test_fail_grades_are_configurable(self):
        checks = [self._check("a", Grade.LOW), self._check("b", Grade.PASS)]
        self.assertEqual(health_percent(checks), 100)
        self.assertEqual(health_percent(checks, fail_grades={"Low"}), 50)


class DetectionTests(unittest.TestCase):
    def test_markers_without_an_extension_are_raw(self):
        payload = b"##### [C02] uname -a\nAIX host 2 7 00AABBCCDDEE\n"
        self.assertEqual(detect_input("collector-output", payload, "auto"), KIND_RAW)

    def test_gzip_is_the_collector_archive(self):
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
            gz.write(b"not a tar, still gzip")
        self.assertEqual(detect_input("host-20261120T120000Z.tar.gz", buf.getvalue(), "auto"), KIND_ARCHIVE)

    def test_explicit_choice_wins(self):
        payload = b"##### [C01] date\nTue Apr 22 17:16:44 GMT 2025\n"
        self.assertEqual(detect_input("notes.txt", payload, "archive"), KIND_ARCHIVE)
        self.assertEqual(detect_input("host.tar.gz", b"\x1f\x8brest", "raw"), KIND_RAW)

    def test_marked_capture_round_trip(self):
        text = """##### [C04] oslevel -s
7200-05-01-2038
All filesets for 7200-05_AIX_ML were found.
##### [C13] df -k
Filesystem 1024-blocks Free %Used Iused %Iused Mounted on
/dev/hd4 100 50 2% 10 1% /
##### [C12] lssrc -a
xntpd tcpip inoperative
syslogd ras 1 active
ctrmc rsct 2 active
"""
        result = assess(text, AssessmentConfig())
        grades = {check.check_id: check.grade for check in result.checks}
        self.assertEqual(grades["OS-02"], Grade.LOW)
        self.assertEqual(grades["OS-10"], Grade.PASS)
        self.assertEqual(grades["OS-09"], Grade.MODERATE)
        self.assertEqual(grades["OS-01"], Grade.NOT_COLLECTED)
        # Low counts as a pass. One Moderate out of the three collected checks.
        self.assertEqual(result.score, 67)


class AlertToggleTests(unittest.TestCase):
    def test_critical_and_moderate_alert_until_toggled_off(self):
        text = SAMPLES["OS-10"][0]
        assessment_checks = [evaluate_check("OS-10", text)]
        from services.shared.assessment.engine import Assessment
        cfg = AssessmentConfig()
        assessment = Assessment(assessment_checks, cfg)
        grades = {item["grade"] for item in alert_findings(assessment)}
        self.assertEqual(grades, {"Critical"})
        cfg.alert_grades = frozenset({"Low"})
        self.assertEqual(alert_findings(assessment), [])
        cfg.alert_grades = frozenset()
        self.assertEqual(alert_findings(assessment), [])

    def test_moderate_toggle(self):
        from services.shared.assessment.engine import Assessment
        check = evaluate_check("OS-09", SAMPLES["OS-09"][0])
        cfg = AssessmentConfig(alert_grades=frozenset({"Moderate"}))
        self.assertTrue(alert_findings(Assessment([check], cfg)))
        cfg.alert_grades = frozenset({"Critical"})
        self.assertEqual(alert_findings(Assessment([check], cfg)), [])


class ThresholdOverrideTests(unittest.TestCase):
    def test_raising_the_critical_filesystem_boundary(self):
        text = SAMPLES["OS-10"][0]
        default = evaluate_check("OS-10", text)
        self.assertEqual(default.grade, Grade.CRITICAL)
        overridden = evaluate_check("OS-10", text, AssessmentConfig(thresholds={"OS-10": {"pct_used": {"critical": 99}}}))
        self.assertEqual(overridden.grade, Grade.MODERATE)
        reset = evaluate_check("OS-10", text, AssessmentConfig(thresholds={}))
        self.assertEqual(reset.grade, Grade.CRITICAL)


if __name__ == "__main__":
    unittest.main()

"""Values just below, on, and just above every numeric Moderate and Critical boundary.

The boundary is the first value that enters that grade. A higher-is-worse
band uses >=. A lower-is-worse band uses <=. Counter bands are 1,000 and
100,000. SEC-01 is the exception written in the rulebook: minlen below 8
is Critical, and 8 itself is not.
"""
from __future__ import annotations

import unittest

from services.shared.assessment.catalog import CHECKS
from services.shared.assessment.config import AssessmentConfig
from services.shared.assessment.engine import evaluate_check
from services.shared.assessment.grades import Grade


def _grade(check_id: str, text: str, **kwargs) -> Grade:
    return evaluate_check(check_id, text, AssessmentConfig(**kwargs)).grade


def _dump(pct: float) -> str:
    estimated = int(pct / 100 * 1000 * 1024 * 1024)
    return (
        "primary              /dev/lg_dumplv\n"
        "always allow dump    TRUE\n"
        f"Estimated dump size in bytes: {estimated}\n"
        "PP SIZE:         1 megabyte(s)\n"
        "PPs:             1000\n"
    )


def _repeats(count: int) -> str:
    lines = ["IDENTIFIER TIMESTAMP  T C RESOURCE_NAME  DESCRIPTION"]
    for i in range(count):
        lines.append(f"A924A5FC   04192109{i:02d} T S SYSPROC        SOFTWARE PROGRAM")
    return "\n".join(lines) + "\n"


def _fs(used: float, iused: float = 1, mount: str = "/") -> str:
    return (
        "Filesystem 1024-blocks Free %Used Iused %Iused Mounted on\n"
        f"/dev/hd4 100 50 {used:g}% 10 {iused:g}% {mount}\n"
    )


def _lparstat(user: float, sys: float, entc: float, app: float) -> str:
    return (
        "%user  %sys  %wait  %idle physc %entc  lbusy   app  vcsw phint\n"
        f" {user:g}  {sys:g}  0.0  20.0  1.00  {entc:g}  10.0  {app:g}  1  1\n"
    )


def _vmstat(us: float, sy: float, us2: float | None = None, sy2: float | None = None) -> str:
    def row(u, s):
        return f"1  0  0  0  100  100  0  0  0  0  0  0  10  10  10  {u:g}  {s:g}  50  0  1.0  40"
    body = "System configuration: lcpu=8\n r  b  p  w  avm  fre  fi  fo  pi  po  fr  sr  in  sy  cs  us  sy  id  wa  pc  ec\n"
    body += row(0, 0) + "\n" + row(us, sy) + "\n"
    if us2 is not None:
        body += row(us2, sy2 or 0) + "\n"
    return body


def _remote(value: float) -> str:
    half = value / 2
    return f"ALL 0 0 0 0 {half:g} {half:g} 0 {half:g} {half:g}\n"


def _ilcs(ratio: float) -> str:
    left = int(round(ratio * 10))
    right = 1000 - left
    return f"ALL {left} {right}\n"


def _svmon(pct: float) -> str:
    return f"memory 10000 0 0 0 {pct * 100:g}\n"


def _pin(pct: float) -> str:
    return f"memory 10000 0 0 {pct * 100:g} 1000\nmaxpin% = 90\n"


def _paging(used: float) -> str:
    size = 7864320  # 30 GB at 4 KB pages, so the size band stays Pass
    inuse = int(round(used / 100 * size))
    return f"pg space    {size}       {inuse}\n"


def _paging_rate(rate: float) -> str:
    return f" r  b  pi  po\n 0  0  0  0\n 0  0  {rate:g}  0\n"


def _pool(pct: float) -> str:
    return f"pool1 {1:g}GB 0.5GB {pct / 100:g}GB\n"


def _counter_block(label: str, value: float, prelude: str = "") -> str:
    return f"{prelude}{label}: {value:g}\n"


def _net_mbuf(value: float) -> str:
    # Real netstat -m column order: size, inuse, calls, failed, delayed, ...
    return f"By size           inuse     calls failed   delayed    free   hiwat   freed\n64 2 100 {value:g} 0 0 0 0\n"


def _retransmit(pct: float) -> str:
    sent = 10000
    retr = int(round(pct / 100 * sent))
    return f"{sent} packets sent\n{retr} data packets (512 bytes) retransmitted\n"


def _margin(margin: float) -> str:
    elems = int(round(margin * 100))
    return f"dyntrk yes\nmax_xfer_size 0x100000\nnum_cmd_elems {elems}\nactive HWM 100\npending HWM 0\n"


def _iostat(serv: float = 1, sq: float = 0, tm: float = 1) -> str:
    return f"hdisk0 {tm:g} 1 1 {serv:g} 1 0 {sq:g} 0\n"


def _blocked(value: float) -> str:
    return f"{value:g} pending disk I/Os blocked with no pbuf\n"


def _lvmo(value: float) -> str:
    return f"vgname = datavg\npervg_blocked_io_count = {value:g}\n"


def _power(value: float) -> str:
    return f"Pseudo name=hdiskpower0\nactive alive 1 {value:g}\n"


def _sec(minlen: float) -> str:
    return (
        f"minlen={minlen:g}\nmaxage=12\nloginretries=3\nminalpha=2\nminother=2\n"
        "mindiff=4\nhistsize=20\npwdwarntime=5\nmaxrepeats=2\n"
    )


def _vios_load(load: float) -> str:
    client = int(round(load / 100 * 10000))
    return (
        "VIOS lsattr -El fcs0: num_cmd_elems 10000 max_xfer_size 0x100000\n"
        f"Client appsrv lsattr -El fcs0: num_cmd_elems {client} max_xfer_size 0x100000\n"
    )


# (check, key, points). points are (value builder already applied in the table of texts).
class BandEdgeTests(unittest.TestCase):
    def test_every_numeric_threshold_is_covered(self):
        covered = {
            "OS-06.dump_fit", "OS-08.temp_repeats", "OS-10.pct_used", "OS-10.pct_iused",
            "CPU-02.vp_ec", "CPU-06.busy", "CPU-06.entc", "CPU-06.app", "CPU-07.ussy",
            "CPU-08.remote", "CPU-09.ilcs", "MEM-02.virtual_pct", "MEM-03.pin_gap",
            "MEM-05.paging_used", "MEM-06.paging_rate", "MEM-10.pool_free",
            "NET-03.counter", "NET-04.counter", "NET-05.counter", "NET-06.retransmit",
            "DSK-08.command_margin", "DSK-09.counter", "DSK-10.serv_ms", "DSK-10.sqfull",
            "DSK-11.counter", "DSK-16.counter", "DSK-18.counter", "SEC-01.minlen",
            "VIO-09.client_load", "VIO-11.counter", "VIO-12.counter",
        }
        missing = []
        for spec in CHECKS:
            for item in spec["thresholds"]:
                if item["moderate"] is None and item["critical"] is None:
                    continue
                key = f"{spec['id']}.{item['key']}"
                if key not in covered:
                    missing.append(key)
        self.assertEqual(missing, [])

    def _expect(self, check_id: str, text: str, expected: Grade, **kwargs):
        got = _grade(check_id, text, **kwargs)
        self.assertIs(got, expected, f"{check_id}: got {got.value}, expected {expected.value}")

    def test_os_and_cpu_edges(self):
        self._expect("OS-06", _dump(99.9), Grade.LOW)
        self._expect("OS-06", _dump(100.0), Grade.MODERATE)
        self._expect("OS-06", _dump(100.1), Grade.MODERATE)
        self._expect("OS-08", _repeats(2), Grade.PASS)
        self._expect("OS-08", _repeats(3), Grade.MODERATE)
        self._expect("OS-08", _repeats(4), Grade.MODERATE)
        self._expect("OS-10", _fs(79.9), Grade.PASS)
        self._expect("OS-10", _fs(80.0), Grade.LOW)
        self._expect("OS-10", _fs(89.9), Grade.LOW)
        self._expect("OS-10", _fs(90.0), Grade.MODERATE)
        self._expect("OS-10", _fs(94.9), Grade.MODERATE)
        self._expect("OS-10", _fs(95.0), Grade.CRITICAL)
        self._expect("OS-10", _fs(95.1), Grade.CRITICAL)
        self._expect("OS-10", _fs(10, 89.9), Grade.PASS)
        self._expect("OS-10", _fs(10, 90.0), Grade.MODERATE)
        self._expect("OS-10", _fs(10, 94.9), Grade.MODERATE)
        self._expect("OS-10", _fs(10, 95.0), Grade.CRITICAL)
        self._expect("CPU-02", "Entitled Capacity : 100\nOnline Virtual CPUs : 299\n", Grade.LOW)
        self._expect("CPU-02", "Entitled Capacity : 100\nOnline Virtual CPUs : 300\n", Grade.MODERATE)
        self._expect("CPU-02", "Entitled Capacity : 100\nOnline Virtual CPUs : 301\n", Grade.MODERATE)
        self._expect("CPU-06", _lparstat(79.9, 0, 10, 5), Grade.PASS)
        self._expect("CPU-06", _lparstat(80.0, 0, 10, 5), Grade.MODERATE)
        self._expect("CPU-06", _lparstat(89.9, 0, 10, 5), Grade.MODERATE)
        self._expect("CPU-06", _lparstat(90.0, 0, 10, 5), Grade.CRITICAL)
        self._expect("CPU-06", _lparstat(90.1, 0, 10, 5), Grade.CRITICAL)
        self._expect("CPU-06", _lparstat(10, 0, 75.0, 5), Grade.PASS)
        self._expect("CPU-06", _lparstat(10, 0, 75.1, 5), Grade.LOW)
        self._expect("CPU-06", _lparstat(10, 0, 75.2, 5), Grade.LOW)
        self._expect("CPU-06", _lparstat(10, 0, 10, 1.1), Grade.PASS)
        self._expect("CPU-06", _lparstat(10, 0, 10, 1.0), Grade.MODERATE)
        self._expect("CPU-06", _lparstat(10, 0, 10, 0.9), Grade.MODERATE)
        self._expect("CPU-07", _vmstat(89.9, 0), Grade.PASS)
        self._expect("CPU-07", _vmstat(90.0, 0), Grade.CRITICAL)
        self._expect("CPU-07", _vmstat(90.1, 0), Grade.CRITICAL)
        self._expect("CPU-07", _vmstat(50, 0, 90, 0), Grade.MODERATE)
        self._expect("CPU-08", _remote(9.9), Grade.PASS)
        self._expect("CPU-08", _remote(10.0), Grade.MODERATE)
        self._expect("CPU-08", _remote(14.9), Grade.MODERATE)
        self._expect("CPU-08", _remote(15.0), Grade.CRITICAL)
        self._expect("CPU-08", _remote(15.1), Grade.CRITICAL)
        self._expect("CPU-09", _ilcs(19.9), Grade.LOW)
        self._expect("CPU-09", _ilcs(20.0), Grade.MODERATE)
        self._expect("CPU-09", _ilcs(20.1), Grade.MODERATE)
        self._expect("CPU-09", _ilcs(29.9), Grade.MODERATE)
        self._expect("CPU-09", _ilcs(30.0), Grade.CRITICAL)
        self._expect("CPU-09", _ilcs(30.1), Grade.CRITICAL)

    def test_memory_network_and_disk_edges(self):
        self._expect("MEM-02", _svmon(79.9), Grade.PASS)
        self._expect("MEM-02", _svmon(80.0), Grade.LOW)
        self._expect("MEM-02", _svmon(89.9), Grade.LOW)
        self._expect("MEM-02", _svmon(90.0), Grade.MODERATE)
        self._expect("MEM-02", _svmon(97.9), Grade.MODERATE)
        self._expect("MEM-02", _svmon(98.0), Grade.CRITICAL)
        self._expect("MEM-02", _svmon(98.1), Grade.CRITICAL)
        self._expect("MEM-03", _pin(79.9), Grade.PASS)
        self._expect("MEM-03", _pin(80.0), Grade.MODERATE)
        self._expect("MEM-03", _pin(89.9), Grade.MODERATE)
        self._expect("MEM-03", _pin(90.0), Grade.CRITICAL)
        self._expect("MEM-03", _pin(90.1), Grade.CRITICAL)
        self._expect("MEM-05", _paging(19.9), Grade.PASS)
        self._expect("MEM-05", _paging(20.0), Grade.MODERATE)
        self._expect("MEM-05", _paging(20.1), Grade.MODERATE)
        self._expect("MEM-06", _paging_rate(0.9), Grade.LOW)
        self._expect("MEM-06", _paging_rate(1.0), Grade.MODERATE)
        self._expect("MEM-06", _paging_rate(99.9), Grade.MODERATE)
        self._expect("MEM-06", _paging_rate(100.0), Grade.CRITICAL)
        self._expect("MEM-06", _paging_rate(100.1), Grade.CRITICAL)
        self._expect("MEM-10", _pool(4.1), Grade.LOW)
        self._expect("MEM-10", _pool(4.0), Grade.MODERATE)
        self._expect("MEM-10", _pool(3.9), Grade.MODERATE)
        partner = {"partner_text": "partner linked\n"}
        for check, text_of in (
            ("NET-03", lambda v: _counter_block("Transmit Errors", v, "ETHERNET STATISTICS (ent0)\n")),
            ("NET-04", lambda v: _counter_block("Hypervisor Receive Failures", v)),
            ("NET-05", _net_mbuf),
            ("DSK-09", lambda v: _counter_block("CRC Errors", v, "fcs0\n")),
            ("DSK-11", _blocked),
            ("DSK-16", _lvmo),
            ("DSK-18", _power),
            ("VIO-11", lambda v: _counter_block("CRC Errors", v)),
            ("VIO-12", lambda v: _counter_block("Packets Dropped", v)),
        ):
            extra = partner if check.startswith("VIO-") else {}
            self._expect(check, text_of(0), Grade.PASS, **extra)
            self._expect(check, text_of(999), Grade.LOW, **extra)
            self._expect(check, text_of(1000), Grade.MODERATE, **extra)
            self._expect(check, text_of(1001), Grade.MODERATE, **extra)
            self._expect(check, text_of(99999), Grade.MODERATE, **extra)
            self._expect(check, text_of(100000), Grade.CRITICAL, **extra)
            self._expect(check, text_of(100001), Grade.CRITICAL, **extra)
        self._expect("NET-06", _retransmit(0.9), Grade.LOW)
        self._expect("NET-06", _retransmit(1.0), Grade.MODERATE)
        self._expect("NET-06", _retransmit(1.1), Grade.MODERATE)
        self._expect("DSK-08", _margin(1.01), Grade.LOW)
        self._expect("DSK-08", _margin(1.00), Grade.MODERATE)
        self._expect("DSK-08", _margin(0.99), Grade.MODERATE)
        self._expect("DSK-10", _iostat(serv=9.9), Grade.PASS)
        self._expect("DSK-10", _iostat(serv=10.0), Grade.MODERATE)
        self._expect("DSK-10", _iostat(serv=19.9), Grade.MODERATE)
        self._expect("DSK-10", _iostat(serv=20.0), Grade.CRITICAL)
        self._expect("DSK-10", _iostat(serv=20.1), Grade.CRITICAL)
        self._expect("DSK-10", _iostat(sq=9.9), Grade.PASS)
        self._expect("DSK-10", _iostat(sq=10.0), Grade.MODERATE)
        self._expect("DSK-10", _iostat(sq=99.9), Grade.MODERATE)
        self._expect("DSK-10", _iostat(sq=100.0), Grade.CRITICAL)
        self._expect("DSK-10", _iostat(sq=100.1), Grade.CRITICAL)

    def test_security_and_vios_edges(self):
        self._expect("SEC-01", _sec(7.9), Grade.CRITICAL)
        self._expect("SEC-01", _sec(8.0), Grade.PASS)
        self._expect("SEC-01", _sec(8.1), Grade.PASS)
        self._expect("VIO-09", _vios_load(99.9), Grade.PASS, partner_text="partner linked\n")
        self._expect("VIO-09", _vios_load(100.0), Grade.LOW, partner_text="partner linked\n")
        self._expect("VIO-09", _vios_load(100.1), Grade.LOW, partner_text="partner linked\n")

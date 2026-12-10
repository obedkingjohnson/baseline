"""IP addresses read from uploaded diagnostic captures."""
from __future__ import annotations

import unittest
from pathlib import Path

from services.shared.assessment.engine import assess
from services.shared.assessment.ip_address import format_ip_addresses, ip_addresses_from, primary_ip_from
from services.shared.assessment.present import fill_capture_identity, to_analysis_result

FIXTURES = Path(__file__).parent / "fixtures"

AIX_MULTI = """##### [C02] lsconf
System Model: IBM,8286-42A

Network Information
	Host Name: aix01
	IP Address: 10.5.5.5
	Sub Netmask: 255.255.255.0

##### [C50] ifconfig -a
en0: flags=1e084863,814c0<UP,BROADCAST,RUNNING,SIMPLEX,MULTICAST>
	inet 10.5.5.5 netmask 0xffffff00 broadcast 10.5.5.255
en1: flags=1e084863,814c0<UP,BROADCAST,RUNNING,SIMPLEX,MULTICAST>
	inet 192.168.50.20 netmask 0xffffff00 broadcast 192.168.50.255
en2: flags=1e084863,814c0<UP,BROADCAST,RUNNING,SIMPLEX,MULTICAST>
	inet 169.254.10.10 netmask 0xffff0000
lo0: flags=e08084b,c0<UP,BROADCAST,LOOPBACK,RUNNING>
	inet 127.0.0.1 netmask 0xff000000 broadcast 127.255.255.255
	inet6 ::1%1/64
"""

AIX_ODM_ONLY = """##### [C16] lsdevinfo
en0:
	netaddr = "172.20.1.9"
lo0:
	netaddr = "127.0.0.1"
"""

SNAPIT = """prtconf
--------------------------------------------------------------------------
Network Information
	Host Name: aix01
	IP Address: 10.5.5.5
ifconfig -a
--------------------------------------------------------------------------
en0: flags=1e084863,814c0<UP,BROADCAST,RUNNING>
	inet 10.5.5.6 netmask 0xffffff00
lo0: flags=e08084b,c0<UP,LOOPBACK,RUNNING>
	inet 127.0.0.1 netmask 0xff000000
"""

LINUX_IP = """$ ip -4 addr
1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536 qdisc noqueue state UNKNOWN group default qlen 1000
    inet 127.0.0.1/8 scope host lo
2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc fq_codel state UP group default qlen 1000
    inet 10.20.30.40/24 brd 10.20.30.255 scope global eth0
3: eth1: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc fq_codel state UP group default qlen 1000
    inet 172.16.0.9/16 brd 172.16.255.255 scope global eth1
"""

LINUX_IFCONFIG = """eth0      Link encap:Ethernet  HWaddr 00:11:22:33:44:55
          inet addr:192.168.1.5  Bcast:192.168.1.255  Mask:255.255.255.0
lo        Link encap:Local Loopback
          inet addr:127.0.0.1  Mask:255.0.0.0
"""

WINDOWS = """Windows IP Configuration

Ethernet adapter Ethernet:
   IPv4 Address. . . . . . . . . . . : 10.1.2.3(Preferred)
   Subnet Mask . . . . . . . . . . . : 255.255.255.0
"""


class IpAddressTests(unittest.TestCase):
    def test_repo_aix_fixtures(self):
        clean = (FIXTURES / "appendix_a_clean_localhost.txt").read_text(errors="replace")
        pasted = (FIXTURES / "appendix_a_terminal_paste_labhost.txt").read_text(errors="replace")
        self.assertEqual(ip_addresses_from(clean), ["192.168.8.45"])
        self.assertEqual(ip_addresses_from(pasted), ["192.168.8.254"])

    def test_primary_is_the_reported_address_and_others_follow(self):
        self.assertEqual(ip_addresses_from(AIX_MULTI), ["10.5.5.5", "192.168.50.20"])
        self.assertEqual(primary_ip_from(AIX_MULTI), "10.5.5.5")
        self.assertEqual(format_ip_addresses(ip_addresses_from(AIX_MULTI)), "10.5.5.5, 192.168.50.20")

    def test_odm_netaddr_skips_loopback_device(self):
        self.assertEqual(ip_addresses_from(AIX_ODM_ONLY), ["172.20.1.9"])

    def test_snapit_capture(self):
        self.assertEqual(ip_addresses_from(SNAPIT), ["10.5.5.5", "10.5.5.6"])

    def test_linux_ip_addr(self):
        self.assertEqual(ip_addresses_from(LINUX_IP), ["10.20.30.40", "172.16.0.9"])

    def test_linux_old_ifconfig(self):
        self.assertEqual(ip_addresses_from(LINUX_IFCONFIG), ["192.168.1.5"])

    def test_windows_ipconfig(self):
        self.assertEqual(ip_addresses_from(WINDOWS), ["10.1.2.3"])

    def test_no_address(self):
        self.assertEqual(ip_addresses_from("##### [C01] date\nFri Dec 4 12:00:00 GMT 2026\n"), [])
        self.assertIsNone(primary_ip_from(""))
        self.assertIsNone(format_ip_addresses([]))

    def test_analysis_result_and_stored_capture_carry_the_ip(self):
        result = to_analysis_result(assess(AIX_MULTI), input_kind="raw_command_output")
        self.assertEqual(result["parsed_metrics"]["ip_address"], "10.5.5.5, 192.168.50.20")
        filled = fill_capture_identity({}, {"collection": AIX_MULTI})
        self.assertEqual(filled["ip_address"], "10.5.5.5, 192.168.50.20")


if __name__ == "__main__":
    unittest.main()

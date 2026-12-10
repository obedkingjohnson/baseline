"""IP addresses of the host, read from an uploaded diagnostic capture.

AIX captures carry the address in several places: ``ifconfig -a`` (``inet``
lines under each interface), ``lsconf`` / ``prtconf`` ("Network Information",
``IP Address:``), ``lsattr -El en0`` and the ODM (``netaddr``). Linux captures
use ``ip addr`` / ``ip -4 addr`` (``inet 10.0.0.5/24``) or the older
``ifconfig`` (``inet addr:10.0.0.5``); Windows ``ipconfig`` prints
``IPv4 Address. . . : 10.0.0.5``. Loopback (127/8), link-local (169.254/16)
and 0.0.0.0 are skipped. The primary address is the one the system itself
reports (lsconf / prtconf Network Information); otherwise the first
non-loopback interface address in file order. Every other non-loopback
address follows the primary.
"""
from __future__ import annotations

import ipaddress
import re

from services.shared.assessment.detect import labeled_sections


_IPV4 = r"(\d{1,3}(?:\.\d{1,3}){3})"
_CONFIG_IP = re.compile(r"(?im)^\s*IP Address:\s*" + _IPV4 + r"\s*$")
_IFACE_HEADER = re.compile(r"^\s*(?:\d+:\s+)?([A-Za-z][A-Za-z0-9_.\-]*?)(?:@\S+)?:\s+.*?(?:flags=|<)")
_INET = re.compile(r"^\s*inet(?:\s+addr:)?\s*" + _IPV4 + r"(?:/\d+)?\b")
_NETADDR = re.compile(r"(?i)^\s*netaddr\s*(?:=|\s)\s*\"?" + _IPV4 + r"\"?")
_WINDOWS_IP = re.compile(r"(?i)IPv4 Address[ .]*:\s*" + _IPV4)
_ODM_NAME = re.compile(r'^\s*name\s*=\s*"([^"]+)"')


def _usable(value: str) -> str | None:
    try:
        address = ipaddress.IPv4Address(value)
    except ValueError:
        return None
    if address.is_loopback or address.is_link_local or address.is_unspecified or address.is_multicast:
        return None
    return str(address)


def _is_loopback_iface(name: str) -> bool:
    return name.lower().startswith("lo")


def _interface_addresses(body: str) -> list[str]:
    """``inet`` addresses per interface block (ifconfig -a, ip addr)."""
    found: list[str] = []
    current = ""
    for line in body.splitlines():
        header = _IFACE_HEADER.match(line)
        if header:
            current = header.group(1)
            continue
        inet = _INET.match(line)
        if inet and not _is_loopback_iface(current):
            address = _usable(inet.group(1))
            if address:
                found.append(address)
    return found


def _netaddr_addresses(body: str) -> list[str]:
    """``netaddr`` from lsattr -El enX or odmget CuAt, skipping loopback devices."""
    found: list[str] = []
    device = ""
    for line in body.splitlines():
        odm = _ODM_NAME.match(line)
        if odm:
            device = odm.group(1)
        attr = _NETADDR.match(line)
        if attr and not _is_loopback_iface(device):
            address = _usable(attr.group(1))
            if address:
                found.append(address)
    return found


def _netstat_in_addresses(body: str) -> list[str]:
    """``netstat -in``: Name Mtu Network Address ...; Address is IPv4 on inet rows."""
    found: list[str] = []
    for line in body.splitlines():
        parts = line.split()
        if len(parts) < 4 or not re.match(r"^[A-Za-z]", parts[0]) or _is_loopback_iface(parts[0]):
            continue
        if parts[2].startswith("link#"):
            continue
        address = _usable(parts[3]) if re.fullmatch(_IPV4, parts[3]) else None
        if address:
            found.append(address)
    return found


def ip_addresses_from(text: str) -> list[str]:
    """All non-loopback IPv4 addresses of the host, primary first."""
    reported: list[str] = []
    interfaces: list[str] = []
    configured: list[str] = []
    for label, body in labeled_sections(text or ""):
        low = label.lower()
        if "lsconf" in low or "prtconf" in low:
            for match in _CONFIG_IP.finditer(body):
                address = _usable(match.group(1))
                if address:
                    reported.append(address)
        if "ifconfig" in low or re.search(r"\bip\b.*\baddr", low) or low.strip().startswith("ip a"):
            interfaces.extend(_interface_addresses(body))
        if "netstat -in" in low or "netstat -i" in low:
            interfaces.extend(_netstat_in_addresses(body))
        if "lsattr" in low or "odmget" in low or "lsdevinfo" in low:
            configured.extend(_netaddr_addresses(body))
        if "ipconfig" in low:
            for match in _WINDOWS_IP.finditer(body):
                address = _usable(match.group(1))
                if address:
                    configured.append(address)
    if not (reported or interfaces or configured):
        # A hand-run capture without section markers: read the whole text.
        whole = text or ""
        for match in _CONFIG_IP.finditer(whole):
            address = _usable(match.group(1))
            if address:
                reported.append(address)
        interfaces.extend(_interface_addresses(whole))
        for match in _WINDOWS_IP.finditer(whole):
            address = _usable(match.group(1))
            if address:
                configured.append(address)
    ordered: list[str] = []
    for address in reported + interfaces + configured:
        if address not in ordered:
            ordered.append(address)
    return ordered


def primary_ip_from(text: str) -> str | None:
    addresses = ip_addresses_from(text)
    return addresses[0] if addresses else None


def format_ip_addresses(addresses: list[str]) -> str | None:
    """Primary first, compact: ``192.168.8.45`` or ``192.168.8.45, 10.0.0.7``."""
    cleaned = [a for a in addresses if a]
    return ", ".join(cleaned) if cleaned else None

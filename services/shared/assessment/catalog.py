"""Rulebook v4.1 check index.

Built from the rulebook text (IBM AIX & VIOS Health Assessment Guide v4.1,
7 November 2026). The machine-readable JSON shipped with the guide is not
used. Bands live with the graders so a sample result and its rule cannot drift.
"""
from __future__ import annotations

from typing import Any


def _c(cid: str, title: str, category: str, commands: list[str], *, info_only: bool = False,
       thresholds: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "id": cid,
        "title": title,
        "category": category,
        "commands": commands,
        "info_only": info_only,
        "thresholds": thresholds or [],
    }


# direction "above": a higher number is worse. "below": a lower number is worse.
# moderate / critical are the first values that enter that grade (None = the rulebook has no such band).
_T = dict

CHECKS: list[dict[str, Any]] = [
    _c("OS-01", "System identity, hardware and uptime", "OS Base", ["C01", "C02", "C03", "C09", "C16"]),
    _c("OS-02", "AIX technology level and service pack", "OS Base", ["C04"]),
    _c("OS-03", "Boot disk and boot list", "OS Base", ["C05", "C60"], thresholds=[
        _T(key="boot_paths", label="Boot path count", direction="below", moderate=None, critical=None),
    ]),
    _c("OS-04", "Fileset integrity", "OS Base", ["C06"]),
    _c("OS-05", "System and adapter firmware", "OS Base", ["C07"], info_only=True),
    _c("OS-06", "System dump device", "OS Base", ["C08"], thresholds=[
        _T(key="dump_fit", label="Dump fit %", direction="above", moderate=100, critical=None),
    ]),
    _c("OS-07", "System (sys0) attributes", "OS Base", ["C10", "C18"]),
    _c("OS-08", "Error log", "OS Base", ["C11"], thresholds=[
        _T(key="temp_repeats", label="TEMP repeats", direction="above", moderate=3, critical=None),
    ]),
    _c("OS-09", "Core subsystems", "OS Base", ["C12"]),
    _c("OS-10", "Filesystem space and inodes", "OS Base", ["C13"], thresholds=[
        _T(key="pct_used", label="Filesystem %Used", direction="above", moderate=90, critical=95),
        _T(key="pct_iused", label="Filesystem %Iused", direction="above", moderate=90, critical=95),
    ]),
    _c("OS-11", "Filesystems mounted as configured", "OS Base", ["C14"]),
    _c("OS-12", "Device states", "OS Base", ["C15"]),
    _c("OS-14", "Time source configuration", "OS Base", ["C19"]),
    _c("CPU-01", "Partition type, mode and weight", "CPU", ["C30"]),
    _c("CPU-02", "Virtual processors vs entitled capacity", "CPU", ["C30"], thresholds=[
        _T(key="vp_ec", label="VP:EC ratio", direction="above", moderate=3.0, critical=None),
    ]),
    _c("CPU-03", "Physical CPU Percentage", "CPU", ["C30"]),
    _c("CPU-04", "CPU growth headroom (DLPAR)", "CPU", ["C30"]),
    _c("CPU-05", "Shared pool context", "CPU", ["C30"]),
    _c("CPU-06", "Entitlement consumption", "CPU", ["C31"], thresholds=[
        _T(key="busy", label="AVG busy %", direction="above", moderate=80, critical=90),
        _T(key="entc", label="AVG %entc (uncapped Low from)", direction="above", moderate=75.1, critical=None),
        _T(key="app", label="MIN app cores", direction="below", moderate=1.0, critical=None),
    ]),
    _c("CPU-07", "CPU load and run queue", "CPU", ["C32"], thresholds=[
        _T(key="ussy", label="AVG us+sy %", direction="above", moderate=90, critical=90),
    ]),
    _c("CPU-08", "Processor and memory affinity", "CPU", ["C33"], thresholds=[
        _T(key="remote", label="AVG remote %", direction="above", moderate=10, critical=15),
    ]),
    _c("CPU-09", "Involuntary context switches", "CPU", ["C33"], thresholds=[
        _T(key="ilcs", label="ilcs ratio %", direction="above", moderate=20, critical=30),
    ]),
    _c("CPU-10", "Hypervisor overhead", "CPU", ["C31"]),
    _c("CPU-11", "Scheduler tunables (schedo)", "CPU", ["C34"]),
    _c("MEM-01", "LPAR memory configuration", "Memory", ["C30"]),
    _c("MEM-02", "Memory commitment (svmon)", "Memory", ["C40"], thresholds=[
        _T(key="virtual_pct", label="Virtual %", direction="above", moderate=90, critical=98),
    ]),
    _c("MEM-03", "Pinned memory", "Memory", ["C40"], thresholds=[
        _T(key="pin_gap", label="Points below maxpin%", direction="below", moderate=10, critical=0),
    ]),
    _c("MEM-04", "Large page pool", "Memory", ["C42"]),
    _c("MEM-05", "Paging space usage", "Memory", ["C41"], thresholds=[
        _T(key="paging_used", label="Paging used %", direction="above", moderate=20, critical=None),
    ]),
    _c("MEM-06", "Paging activity", "Memory", ["C32"], thresholds=[
        _T(key="paging_rate", label="AVG paging pages/s", direction="above", moderate=1, critical=100),
    ]),
    _c("MEM-07", "File cache and free list", "Memory", ["C42", "C44"]),
    _c("MEM-08", "Paging-space page-outs", "Memory", ["C44"]),
    _c("MEM-09", "Memory / CPU affinity domains", "Memory", ["C43"]),
    _c("MEM-10", "Memory pools", "Memory", ["C45"], thresholds=[
        _T(key="pool_free", label="Lowest pool % free", direction="below", moderate=4, critical=None),
    ]),
    _c("MEM-11", "VMM tunables (vmo)", "Memory", ["C42"]),
    _c("NET-01", "Interface state", "Network I/O", ["C50", "C51"]),
    _c("NET-02", "Interface attributes", "Network I/O", ["C50", "C51"], info_only=True),
    _c("NET-03", "Adapter error counters", "Network I/O", ["C52"], thresholds=[
        _T(key="counter", label="Error counter", direction="above", moderate=1000, critical=100000),
    ]),
    _c("NET-04", "Virtual Ethernet buffers", "Network I/O", ["C52"], thresholds=[
        _T(key="counter", label="Hypervisor failure counter", direction="above", moderate=1000, critical=100000),
    ]),
    _c("NET-05", "Network memory", "Network I/O", ["C53"], thresholds=[
        _T(key="counter", label="failed + delayed", direction="above", moderate=1000, critical=100000),
    ]),
    _c("NET-06", "TCP retransmissions", "Network I/O", ["C54"], thresholds=[
        _T(key="retransmit", label="Retransmit %", direction="above", moderate=1, critical=None),
    ]),
    _c("NET-07", "Network tunables (no)", "Network I/O", ["C55", "C50"]),
    _c("NET-08", "Name resolution and routing", "Network I/O", ["C56", "C57", "C58"]),
    _c("DSK-01", "Physical volumes", "Disk I/O", ["C60"]),
    _c("DSK-02", "Volume group health", "Disk I/O", ["C61"], thresholds=[
        _T(key="free_pct", label="VG free %", direction="below", moderate=None, critical=None),
    ]),
    _c("DSK-03", "Logical volume state", "Disk I/O", ["C62"]),
    _c("DSK-04", "Disk state inside VGs", "Disk I/O", ["C61"]),
    _c("DSK-05", "Multipath status", "Disk I/O", ["C63"]),
    _c("DSK-06", "Disk attributes", "Disk I/O", ["C64", "C15"]),
    _c("DSK-07", "MPIO error statistics", "Disk I/O", ["C65"]),
    _c("DSK-08", "FC protocol and adapter attributes", "Disk I/O", ["C66", "C67"], thresholds=[
        _T(key="command_margin", label="Command margin", direction="below", moderate=1.0, critical=None),
    ]),
    _c("DSK-09", "FC adapter statistics", "Disk I/O", ["C67"], thresholds=[
        _T(key="counter", label="FC counter", direction="above", moderate=1000, critical=100000),
    ]),
    _c("DSK-10", "Disk latency and queueing", "Disk I/O", ["C68"], thresholds=[
        _T(key="serv_ms", label="AVG service ms", direction="above", moderate=10, critical=20),
        _T(key="sqfull", label="AVG sqfull", direction="above", moderate=10, critical=100),
    ]),
    _c("DSK-11", "Blocked I/O buffers", "Disk I/O", ["C44"], thresholds=[
        _T(key="counter", label="Blocked I/O counter", direction="above", moderate=1000, critical=100000),
    ]),
    _c("DSK-13", "I/O tunables (ioo)", "Disk I/O", ["C69"]),
    _c("DSK-16", "LVM physical buffers per VG", "Disk I/O", ["C70"], thresholds=[
        _T(key="counter", label="pervg_blocked_io_count", direction="above", moderate=1000, critical=100000),
    ]),
    _c("DSK-18", "PowerPath path state", "Disk I/O", ["C71"], thresholds=[
        _T(key="counter", label="Path errors", direction="above", moderate=1000, critical=100000),
    ]),
    _c("SEC-01", "Password policy", "Security", ["C80", "C91"], thresholds=[
        _T(key="minlen", label="minlen Critical below", direction="below", moderate=8, critical=8),
    ]),
    _c("SEC-02", "Per-user overrides and root access", "Security", ["C81", "C82"]),
    _c("SEC-03", "Login controls and password hashing", "Security", ["C83", "C80"]),
    _c("SEC-05", "Clear-text and legacy services", "Security", ["C84"]),
    _c("SEC-09", "Umask, PATH and idle timeout", "Security", ["C85"]),
    _c("SEC-10", "Network hardening options", "Security", ["C55"]),
    _c("SEC-12", "Auditing and logging", "Security", ["C86", "C12"]),
    _c("SEC-14", "cron / at access", "Security", ["C87"]),
    _c("VIO-01", "VIOS level", "VIOS", ["V01"]),
    _c("VIO-03", "Device settings vs IBM default rules", "VIOS", ["V03"]),
    _c("VIO-05", "Virtual SCSI mappings", "VIOS", ["V05"]),
    _c("VIO-06", "NPIV (virtual FC)", "VIOS", ["V06"]),
    _c("VIO-07", "Shared Ethernet Adapter state", "VIOS", ["V07"]),
    _c("VIO-09", "VIOS physical FC vs NPIV clients", "VIOS", ["V09"], thresholds=[
        _T(key="client_load", label="Client load %", direction="above", moderate=100, critical=None),
    ]),
    _c("VIO-10", "SEA physical port link status", "VIOS", ["V10"]),
    _c("VIO-11", "SEA physical adapter CRC errors", "VIOS", ["C52"], thresholds=[
        _T(key="counter", label="CRC errors", direction="above", moderate=1000, critical=100000),
    ]),
    _c("VIO-12", "SEA dropped packets", "VIOS", ["C52"], thresholds=[
        _T(key="counter", label="Dropped packets", direction="above", moderate=1000, critical=100000),
    ]),
]

BY_ID = {c["id"]: c for c in CHECKS}
CHECK_IDS = tuple(BY_ID)

# Checks that compare the two VIOS in a redundant pair. Graded only when a partner is linked.
PAIR_CHECKS = frozenset({"VIO-05", "VIO-06", "VIO-07", "VIO-09", "VIO-10", "VIO-11", "VIO-12"})

CATEGORY_KEYS = {
    "OS Base": "os_system_boot",
    "CPU": "cpu_processor",
    "Memory": "memory",
    "Network I/O": "network",
    "Disk I/O": "disk_storage_performance",
    "Security": "licensing_security",
    "VIOS": "virtualization_vios_lpar",
}

# The overview has a chip per collected area. Several rulebook checks share
# "OS Base" or "Disk I/O" but belong on a more specific chip.
_UI_CATEGORY = {
    "OS-07": "configuration_tuning_compliance",
    "OS-09": "processes_services",
    "OS-10": "filesystem",
    "OS-11": "filesystem",
    "OS-12": "hardware_devices",
    "CPU-11": "configuration_tuning_compliance",
    "MEM-05": "paging_swap",
    "MEM-06": "paging_swap",
    "MEM-08": "paging_swap",
    "MEM-11": "configuration_tuning_compliance",
    "NET-07": "configuration_tuning_compliance",
    "DSK-02": "lvm_storage_configuration",
    "DSK-03": "lvm_storage_configuration",
    "DSK-04": "lvm_storage_configuration",
    "DSK-05": "mpio_multipathing",
    "DSK-07": "mpio_multipathing",
    "DSK-08": "fibre_channel_san",
    "DSK-09": "fibre_channel_san",
    "DSK-13": "configuration_tuning_compliance",
    "DSK-16": "lvm_storage_configuration",
    "DSK-18": "mpio_multipathing",
}


def ui_category(check_id: str, category: str) -> str:
    return _UI_CATEGORY.get(check_id) or CATEGORY_KEYS.get(category, category)

# Commands each check reads. Used to decide "not collected" when splitting a full capture.
COMMANDS_FOR = {c["id"]: tuple(c["commands"]) for c in CHECKS}

"""Single catalogue of health categories, aliases and inventory metrics.

The frontend keeps a matching copy in ``frontend/src/config/healthCatalog.ts``
for the first paint. Scoring, reports and threshold lookup all use this module
so a collector key such as ``cpu`` is the same category as ``cpu_processor``.
"""
from __future__ import annotations

from typing import Any

# Capacity and identity counters are evidence, not health pressure. They must
# not be compared with an 80/90 threshold, and they must not mark a category Healthy.
INVENTORY_METRICS = frozenset({
    "configured_memory_mb",
    "total_memory_mb",
    "total_memory",
    "active_virtual_memory_pages",
    "free_memory_pages",
    "logical_cpu_count",
    "drive_count",
    "path_count",
    "reported_path_count",
    "aggregate_iops",
    "aggregate_throughput_mb_s",
    "process_count",
    "thread_count",
    "uptime_days",
    "logged_in_users",
})

# Short remediation lines for catalogue metrics. Used only when a collected
# metric is already warning or critical. Uncollected data gets no advice.
REMEDIATION = {
    "utilization_percent": "Identify the busiest processes and confirm whether the workload or the LPAR entitlement should change.",
    "wait_percent": "High I/O wait usually means storage latency. Check the disk and paging categories before adding CPU.",
    "load_average_1m": "Compare the run queue with the logical CPU count and look for a stuck or runaway process.",
    "memory_used_percent": "Identify the largest processes and confirm whether the workload needs more memory.",
    "paging_space_used_percent": "Add paging space or investigate which processes are driving memory pressure.",
    "page_outs": "Sustained page-outs mean memory pressure. Review memory use before treating this as a disk fault.",
    "capacity_percent": "Free space on this filesystem, or extend it, before it reaches the critical level.",
    "max_disk_utilization_percent": "Find the busy disks and the processes waiting on them.",
    "read_latency_ms": "Check path health and the storage array before treating this as an operating-system fault.",
    "write_latency_ms": "Check path health and the storage array before treating this as an operating-system fault.",
    "missing_physical_volumes": "A missing physical volume puts the volume group at risk. Confirm the disk and its paths.",
    "failed_paths": "Restore the failed path. A single remaining path is a resilience risk.",
    "missing_paths": "Restore the missing path so the disk is not running without a backup route.",
    "fc_errors": "Check the adapter, the switch port and the cable for the fibre-channel errors.",
    "error_percent": "Check the interface, the cable and the switch port for the network errors.",
    "drop_percent": "Packet drops point at congestion or a buffer shortage on the interface.",
    "failed_services": "Restart or repair the failed service and confirm it stays up.",
    "failed_nodes": "A failed cluster node needs to rejoin before the next failover is safe.",
    "entitlement_consumption_percent": "The LPAR is using more than its entitlement. Confirm the workload or raise the entitlement.",
    "boot_age_days": "Plan a maintenance reboot. A long uptime delays kernel and firmware fixes.",
    "failed_devices": "Replace or re-enable the failed device and confirm the error log is clear.",
    "failed_compliance_checks": "Review the failed tuning or compliance checks and correct the drift.",
    "security_findings": "Review the security findings and close the ones that are still open.",
}

CATEGORIES: tuple[dict[str, Any], ...] = (
    {"key": "cpu_processor", "label": "CPU / Processor", "short_label": "CPU",
     "description": "Processor utilisation, load, run queues and scheduling.",
     "metrics": (
         {"key": "utilization_percent", "label": "CPU utilisation", "unit": "%", "warning": 80, "critical": 90, "direction": "above"},
         {"key": "wait_percent", "label": "I/O wait", "unit": "%", "warning": 10, "critical": 20, "direction": "above"},
         {"key": "load_average_1m", "label": "1-minute load average", "unit": "", "warning": 80, "critical": 100, "direction": "above"},
     )},
    {"key": "memory", "label": "Memory", "short_label": "Memory",
     "description": "Physical and virtual memory pressure and availability.",
     "metrics": (
         {"key": "memory_used_percent", "label": "Memory used", "unit": "%", "warning": 85, "critical": 95, "direction": "above"},
     )},
    {"key": "paging_swap", "label": "Paging / Swap", "short_label": "Paging",
     "description": "Paging-space consumption and paging activity.",
     "metrics": (
         {"key": "paging_space_used_percent", "label": "Paging space used", "unit": "%", "warning": 80, "critical": 90, "direction": "above"},
         {"key": "page_outs", "label": "Page outs", "unit": "pages/s", "warning": 50, "critical": 100, "direction": "above"},
     )},
    {"key": "filesystem", "label": "Filesystem", "short_label": "FS",
     "description": "Filesystem capacity, mount state and utilisation.",
     "metrics": (
         {"key": "capacity_percent", "label": "Filesystem capacity used", "unit": "%", "warning": 80, "critical": 90, "direction": "above"},
     )},
    {"key": "disk_storage_performance", "label": "Disk / Storage Performance", "short_label": "Disk",
     "description": "IOPS, latency, throughput, utilisation and queues.",
     "metrics": (
         {"key": "max_disk_utilization_percent", "label": "Max disk utilisation", "unit": "%", "warning": 80, "critical": 95, "direction": "above"},
         {"key": "read_latency_ms", "label": "Read latency", "unit": "ms", "warning": 15, "critical": 30, "direction": "above"},
         {"key": "write_latency_ms", "label": "Write latency", "unit": "ms", "warning": 15, "critical": 30, "direction": "above"},
     )},
    {"key": "lvm_storage_configuration", "label": "LVM / Storage Configuration", "short_label": "LVM",
     "description": "Physical volumes, volume groups and logical volumes.",
     "metrics": (
         {"key": "missing_physical_volumes", "label": "Missing physical volumes", "unit": "count", "warning": 1, "critical": 2, "direction": "above"},
     )},
    {"key": "mpio_multipathing", "label": "MPIO / Multipathing", "short_label": "MPIO",
     "description": "Path availability, failures and multipath resilience.",
     "metrics": (
         {"key": "failed_paths", "label": "Failed paths", "unit": "count", "warning": 1, "critical": 2, "direction": "above"},
         {"key": "missing_paths", "label": "Missing paths", "unit": "count", "warning": 1, "critical": 2, "direction": "above"},
     )},
    {"key": "fibre_channel_san", "label": "Fibre Channel / SAN", "short_label": "FC/SAN",
     "description": "FC adapter state, link state and SAN connectivity.",
     "metrics": (
         {"key": "fc_errors", "label": "FC errors", "unit": "count", "warning": 1, "critical": 10, "direction": "above"},
     )},
    {"key": "network", "label": "Network", "short_label": "Network",
     "description": "Interface state, traffic, errors, drops and connectivity.",
     "metrics": (
         {"key": "error_percent", "label": "Network error rate", "unit": "%", "warning": 1, "critical": 5, "direction": "above"},
         {"key": "drop_percent", "label": "Packet drop rate", "unit": "%", "warning": 1, "critical": 5, "direction": "above"},
     )},
    {"key": "processes_services", "label": "Processes / Services", "short_label": "Services",
     "description": "Process state, service availability and workload.",
     "metrics": (
         {"key": "failed_services", "label": "Failed services", "unit": "count", "warning": 1, "critical": 2, "direction": "above"},
     )},
    {"key": "cluster_powerha", "label": "Cluster / PowerHA", "short_label": "PowerHA",
     "description": "Cluster state, nodes, resources and failover readiness.",
     "metrics": (
         {"key": "failed_nodes", "label": "Failed cluster nodes", "unit": "count", "warning": 1, "critical": 1, "direction": "above"},
     )},
    {"key": "virtualization_vios_lpar", "label": "Virtualization / VIOS / LPAR", "short_label": "VIOS/LPAR",
     "description": "LPAR entitlement, virtual resources and VIOS mappings.",
     "metrics": (
         {"key": "entitlement_consumption_percent", "label": "Entitlement consumption", "unit": "%", "warning": 85, "critical": 95, "direction": "above"},
     )},
    {"key": "os_system_boot", "label": "OS / System / Boot", "short_label": "OS/Boot",
     "description": "Operating system, uptime, boot and system identity.",
     "metrics": (
         {"key": "boot_age_days", "label": "Boot age", "unit": "days", "warning": 180, "critical": 365, "direction": "above"},
     )},
    {"key": "hardware_devices", "label": "Hardware / Devices", "short_label": "Hardware",
     "description": "Physical devices, adapters, slots and hardware state.",
     "metrics": (
         {"key": "failed_devices", "label": "Failed devices", "unit": "count", "warning": 1, "critical": 2, "direction": "above"},
     )},
    {"key": "configuration_tuning_compliance", "label": "Configuration / Tuning / Compliance", "short_label": "Config",
     "description": "Tunables, configuration drift and compliance checks.",
     "metrics": (
         {"key": "failed_compliance_checks", "label": "Failed compliance checks", "unit": "count", "warning": 1, "critical": 3, "direction": "above"},
     )},
    {"key": "licensing_security", "label": "Licensing / Security", "short_label": "Security",
     "description": "Licensing state and security-related configuration.",
     "metrics": (
         {"key": "security_findings", "label": "Security findings", "unit": "count", "warning": 1, "critical": 3, "direction": "above"},
     )},
)

CATEGORY_LABELS = {c["key"]: c["label"] for c in CATEGORIES}
CATEGORY_KEYS = tuple(CATEGORY_LABELS)

LEGACY_ALIASES = {
    "cpu": "cpu_processor", "processor": "cpu_processor",
    "paging": "paging_swap", "swap": "paging_swap",
    "filesystems": "filesystem",
    "disk": "disk_storage_performance", "storage": "disk_storage_performance",
    "lvm": "lvm_storage_configuration",
    "mpio": "mpio_multipathing",
    "fibre_channel": "fibre_channel_san", "san": "fibre_channel_san",
    "services": "processes_services", "processes": "processes_services",
    "cluster": "cluster_powerha", "powerha": "cluster_powerha",
    "vios": "virtualization_vios_lpar", "lpar": "virtualization_vios_lpar",
    "system": "os_system_boot", "boot": "os_system_boot", "os": "os_system_boot",
    "hardware": "hardware_devices",
    "configuration": "configuration_tuning_compliance", "tuning": "configuration_tuning_compliance",
    "licensing": "licensing_security", "security": "licensing_security",
}


def normalize_category_key(key: str | None) -> str:
    """Map a collector or legacy key onto the canonical category key.

    Unknown keys are kept, lowercased, so they can be shown under Other
    instead of being dropped.
    """
    text = str(key or "").strip()
    if not text:
        return ""
    if text in CATEGORY_LABELS:
        return text
    folded = text.lower().replace("-", "_").replace(" ", "_")
    if folded in CATEGORY_LABELS:
        return folded
    return LEGACY_ALIASES.get(folded, folded)


def category_label(key: str | None) -> str:
    canon = normalize_category_key(key)
    if canon in CATEGORY_LABELS:
        return CATEGORY_LABELS[canon]
    if not canon:
        return "Other"
    return canon.replace("_", " ").title()


def remediation_for(metric_key: str | None, collector_text: str | None = None) -> str:
    """Collector text wins. Otherwise the catalogue line, or an empty string."""
    text = str(collector_text or "").strip()
    if text:
        return text
    return REMEDIATION.get(str(metric_key or ""), "")


def canonical_categories(categories: dict | None) -> dict:
    """Merge alias keys into the canonical category, keeping unknown keys."""
    out: dict = {}
    for raw_key, category in (categories or {}).items():
        canon = normalize_category_key(str(raw_key))
        if not canon:
            continue
        incoming = category if isinstance(category, dict) else {
            "metrics": {}, "status": "not_assessed", "coverage": "partial", "value": category,
        }
        current = out.get(canon)
        if current is None:
            copied = dict(incoming)
            metrics = copied.get("metrics")
            copied["metrics"] = dict(metrics) if isinstance(metrics, dict) else {}
            findings = copied.get("findings")
            copied["findings"] = list(findings) if isinstance(findings, list) else []
            out[canon] = copied
            continue
        metrics = incoming.get("metrics")
        if isinstance(metrics, dict):
            current.setdefault("metrics", {}).update(metrics)
        findings = incoming.get("findings")
        if isinstance(findings, list) and findings:
            current.setdefault("findings", []).extend(findings)
        if not current.get("status") and incoming.get("status"):
            current["status"] = incoming.get("status")
    return out


def catalogue_payload() -> dict:
    """JSON the settings API serves to the frontend."""
    categories = []
    for cat in CATEGORIES:
        categories.append({
            "key": cat["key"],
            "label": cat["label"],
            "short_label": cat["short_label"],
            "description": cat["description"],
            "metrics": [
                {
                    "key": m["key"],
                    "label": m["label"],
                    "unit": m["unit"],
                    "warning": m["warning"],
                    "critical": m["critical"],
                    "direction": m["direction"],
                    "remediation": REMEDIATION.get(m["key"], ""),
                }
                for m in cat["metrics"]
            ],
        })
    return {
        "categories": categories,
        "aliases": dict(LEGACY_ALIASES),
        "inventory_metrics": sorted(INVENTORY_METRICS),
    }


def summarise_scores(scores: list) -> dict:
    """Estate headline is the worst score. The average is a secondary figure."""
    values = []
    for score in scores:
        if score is None:
            continue
        try:
            values.append(float(score))
        except (TypeError, ValueError):
            continue
    if not values:
        return {"worst_score": None, "average_score": None, "count": 0}
    average = round(sum(values) / len(values), 1)
    return {"worst_score": min(values), "average_score": average, "count": len(values)}

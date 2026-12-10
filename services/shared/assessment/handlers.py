"""Graders for the 74 rulebook checks.

Each function reads the sample-shaped command text for one check and returns
the rolled-up grade. Numeric Moderate and Critical boundaries come from the
rulebook unless the assessment config overrides them.
"""
from __future__ import annotations

import re
from datetime import date

from services.shared.assessment.catalog import PAIR_CHECKS
from services.shared.assessment.config import AssessmentConfig
from services.shared.assessment.grades import Grade
from services.shared.assessment.parsing import (
    blankish,
    colon_map,
    counter_band,
    disks_with_no_paths,
    errpt_rows,
    generation,
    grade_counter,
    iostat_rows,
    kv_numbers,
    lsattr_map,
    mean,
    mpio_error_windows,
    multipath_entries,
    num,
    tunable_number,
)
from services.shared.assessment.result import CheckResult, finish, issue, missing

G = Grade


def _g(check: str, obj: str, attr: str, value, grade: Grade, band: str, interpretation: str, action: str, evidence=None):
    return issue(check, obj, attr, value, grade, band, interpretation, action, evidence)


def _counter(check: str, obj: str, attr: str, value: float, cfg: AssessmentConfig, interpretation: str, action: str, evidence=None):
    moderate_from, critical_from = cfg.counter_bounds(check)
    name = grade_counter(value, moderate_from, critical_from)
    return _g(check, obj, attr, value, Grade(name), counter_band(value, moderate_from, critical_from),
              interpretation, action, evidence)


def _above(value: float, *, low: float | None, moderate: float | None, critical: float | None,
           low_incl: bool = True, mod_incl: bool = True, crit_incl: bool = True) -> Grade | None:
    """Return the worst band a higher-is-worse value enters, or None to let the caller decide Pass."""
    if critical is not None and (value >= critical if crit_incl else value > critical):
        return G.CRITICAL
    if moderate is not None and (value >= moderate if mod_incl else value > moderate):
        return G.MODERATE
    if low is not None and (value >= low if low_incl else value > low):
        return G.LOW
    return None


# ---------------------------------------------------------------------------
# OS Base
# ---------------------------------------------------------------------------

def os_01(text: str, cfg: AssessmentConfig) -> CheckResult:
    if blankish(text):
        return missing("OS-01", "uname / lsconf output missing")
    hw = generation(re.search(r"Processor Type:\s*(\S+)", text).group(0) if re.search(r"Processor Type:", text) else "")
    mode_line = re.search(r"Processor Implementation Mode:\s*(.+)", text)
    mode = generation(mode_line.group(1)) if mode_line else None
    issues = [_g("OS-01", "LPAR", "identity", "collected", G.INFO, "display", "Identifies the system.", "None.")]
    if hw is not None and mode is not None and mode < hw:
        issues.append(_g("OS-01", "LPAR", "processor mode", f"{mode} < {hw}", G.LOW, "older mode",
                         "LPAR not using all processor features of the server.", "Confirm the mode is intended."))
    elif hw is not None and mode is not None:
        issues.append(_g("OS-01", "LPAR", "processor mode", f"{mode} = {hw}", G.PASS, "same generation",
                         "LPAR uses the processor features of the server.", "None."))
    if re.search(r"\bup\b", text):
        issues.append(_g("OS-01", "LPAR", "uptime", "collected", G.INFO, "display", "Uptime.", "None."))
    return finish("OS-01", issues)


def os_02(text: str, cfg: AssessmentConfig) -> CheckResult:
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})-(\d{4})", text)
    if not match:
        return missing("OS-02", "oslevel -s output missing")
    rel, tl, sp, build = (int(match.group(i)) for i in range(1, 5))
    installed = match.group(0)
    recommended = (cfg.site.get("recommended_os") or {}).get(f"{rel}") or (cfg.site.get("recommended_os") or {}).get(str(rel))
    issues = []
    if rel < 7200:
        issues.append(_g("OS-02", "OS level", "release", installed, G.CRITICAL, "< 7200",
                         "Release is end of support.", "Upgrade to 7.2 or 7.3."))
    elif recommended:
        rrel, rtl, rsp, rbuild = (int(x) for x in re.match(r"(\d{4})-(\d{2})-(\d{2})-(\d{4})", recommended).groups())
        if tl < rtl:
            issues.append(_g("OS-02", "OS level", "TL", installed, G.MODERATE, f"TL < {rtl:02d}",
                             "Technology level behind.", "Upgrade to the recommended TL."))
        elif sp < rsp:
            issues.append(_g("OS-02", "OS level", "SP", installed, G.LOW, f"SP < {rsp:02d}",
                             "Service pack behind.", "Apply the recommended SP."))
        elif build < rbuild and tl == rtl and sp == rsp:
            issues.append(_g("OS-02", "OS level", "build", installed, G.LOW, "older build",
                             "Older build of the same SP.", "Apply the recommended build."))
        else:
            issues.append(_g("OS-02", "OS level", "level", installed, G.PASS, ">= recommended",
                             "OS at or above recommended level.", "None."))
    if re.search(r"Not all filesets", text, re.I):
        issues.append(_g("OS-02", "OS level", "filesets", "incomplete", G.MODERATE, "ML incomplete",
                         "Partially updated system.", "Update down-level filesets."))
    return finish("OS-02", issues)


def os_03(text: str, cfg: AssessmentConfig) -> CheckResult:
    if blankish(text):
        return missing("OS-03", "bootlist output missing")
    issues = []
    paths = len(re.findall(r"pathid=", text))
    blv = "blv=hd5" in text
    alt = bool(re.search(r"alt_?rootvg|altinst_rootvg", text))
    # A commented "(no output)" case in the same block is not an empty grep.
    if not blv:
        issues.append(_g("OS-03", "boot", "blv", "missing", G.CRITICAL, "no blv=hd5",
                         "System will not boot unattended.", "Set the boot list."))
    if paths == 1:
        issues.append(_g("OS-03", "boot", "boot path count", 1, G.LOW, "1",
                         "One failed path prevents boot.", "Add paths."))
    elif paths >= 2:
        issues.append(_g("OS-03", "boot", "boot path count", paths, G.PASS, ">= 2",
                         "Boot survives one path failure.", "None."))
    rootvg = re.findall(r"(hdisk\d+)\s+\S+\s+rootvg", text)
    boot_disks = set(re.findall(r"(hdisk\d+)\s+blv=", text))
    if len(rootvg) >= 2 and len(boot_disks) == 1:
        issues.append(_g("OS-03", "boot", "boot list", "single disk", G.MODERATE, "one boot disk",
                         "Loss of that disk stops boot.", "Add the second rootvg disk."))
    if not alt:
        issues.append(_g("OS-03", "boot", "alternate rootvg", "absent", G.LOW, "no alt_rootvg",
                         "No backup rootvg.", "Create one with alt_disk_copy."))
    if blv and paths >= 2 and alt and not any(i.grade in (G.CRITICAL, G.MODERATE) for i in issues):
        issues.append(_g("OS-03", "boot", "boot configuration", "ok", G.PASS, "pass",
                         "Boot configuration OK.", "None."))
    return finish("OS-03", issues)


def os_04(text: str, cfg: AssessmentConfig) -> CheckResult:
    body = "\n".join(line for line in text.splitlines() if line.strip() and line.strip() != "(no output)" and not line.startswith("#####"))
    if not body.strip():
        return finish("OS-04", [_g("OS-04", "filesets", "lppchk", "empty", G.PASS, "no output",
                                   "Filesets consistent.", "None.")])
    issues = []
    if re.search(r"/usr/bin|/usr/sbin|/etc/security|/usr/lib/security", body):
        issues.append(_g("OS-04", "filesets", "lppchk -c", "security path", G.CRITICAL, "security file",
                         "Possible tampering.", "Compare with install media."))
    elif re.search(r"lppchk -v", text) or not re.search(r"lppchk -c", text):
        issues.append(_g("OS-04", "filesets", "lppchk", "output", G.MODERATE, "lppchk output",
                         "Fileset state problem.", "Fix the listed filesets."))
    else:
        issues.append(_g("OS-04", "filesets", "lppchk -c", "other", G.LOW, "checksum",
                         "Files changed after install.", "Review."))
    return finish("OS-04", issues)


def os_05(text: str, cfg: AssessmentConfig) -> CheckResult:
    if blankish(text):
        return missing("OS-05", "lsmcode output missing")
    return finish("OS-05", [_g("OS-05", "firmware", "levels", "collected", G.INFO, "display",
                               "Firmware recorded.", "None.")])


def os_06(text: str, cfg: AssessmentConfig) -> CheckResult:
    if blankish(text):
        return missing("OS-06", "sysdumpdev output missing")
    issues = []
    primary = re.search(r"primary\s+(\S+)", text, re.I)
    primary_dev = primary.group(1) if primary else ""
    if primary_dev.endswith("sysdumpnull"):
        issues.append(_g("OS-06", primary_dev, "primary", primary_dev, G.MODERATE, "sysdumpnull",
                         "A crash leaves no dump.", "Create a dump LV."))
    allow = re.search(r"always allow dump\s+(\S+)", text, re.I)
    if allow and allow.group(1).upper() == "FALSE":
        issues.append(_g("OS-06", primary_dev or "dump", "always allow dump", "FALSE", G.LOW, "= FALSE",
                         "Hung system cannot be force-dumped.", "sysdumpdev -K."))
    estimated = num(re.search(r"Estimated dump size in bytes:\s*(\d+)", text).group(1)) if re.search(r"Estimated dump size", text) else None
    pps = num(re.search(r"PPs:\s*(\d+)", text).group(1)) if re.search(r"PPs:", text) else None
    pp_mb = num(re.search(r"PP SIZE:\s*(\d+)", text).group(1)) if re.search(r"PP SIZE:", text) else None
    if estimated and pps and pp_mb:
        lv_bytes = pps * pp_mb * 1024 * 1024
        fit = estimated / lv_bytes * 100
        moderate_at = cfg.boundary("OS-06", "dump_fit", "moderate", 100)
        if moderate_at is not None and fit >= moderate_at:
            grade, band = G.MODERATE, f">= {moderate_at:g} %"
        elif fit > 80:
            grade, band = G.LOW, "80.1 - 100 %"
        else:
            grade, band = G.PASS, "<= 80 %"
        issues.append(_g("OS-06", primary_dev or "dump", "dump fit %", round(fit, 1), grade, band,
                         "Dump fit.", "extendlv the dump LV." if grade is not G.PASS else "None."))
    if not any(i.grade in (G.LOW, G.MODERATE, G.CRITICAL) for i in issues):
        issues.append(_g("OS-06", "dump", "configuration", "ok", G.PASS, "pass", "Dump configuration OK.", "None."))
    return finish("OS-06", issues)


def os_07(text: str, cfg: AssessmentConfig) -> CheckResult:
    attrs = lsattr_map(text)
    if "autorestart" not in attrs and "maxuproc" not in attrs:
        return missing("OS-07", "lsattr sys0 output missing")
    issues = []
    if attrs.get("autorestart") == "false":
        issues.append(_g("OS-07", "sys0", "autorestart", "false", G.LOW, "= false",
                         "Server stays down after a crash.", "chdev autorestart=true."))
    if attrs.get("iostat") == "false":
        issues.append(_g("OS-07", "sys0", "iostat", "false", G.LOW, "= false",
                         "Disk utilisation history incomplete.", "chdev iostat=true."))
    minimum = cfg.site.get("maxuproc_minimum")
    if minimum is not None and num(attrs.get("maxuproc")) is not None and num(attrs.get("maxuproc")) < float(minimum):
        issues.append(_g("OS-07", "sys0", "maxuproc", attrs.get("maxuproc"), G.LOW, "below requirement",
                         "Application may fail to fork.", "Raise maxuproc."))
    if not issues:
        issues.append(_g("OS-07", "sys0", "attributes", "ok", G.PASS, "pass", "Healthy.", "None."))
    return finish("OS-07", issues)


_ERRPT_TYPE_NAME = {"P": "PERM", "T": "TEMP", "I": "INFO", "U": "UNKN"}
_ERRPT_CLASS_NAME = {"H": "hardware", "S": "software", "O": "operator", "U": "undetermined"}


def _errpt_label(ident: str, typ: str, cls: str, desc: str) -> str:
    """``BFE4C025 PERM hardware: UNDETERMINED ERROR`` rather than ``BFE4C025 P H``."""
    kind = " ".join(part for part in (_ERRPT_TYPE_NAME.get(typ, typ), _ERRPT_CLASS_NAME.get(cls, cls)) if part)
    text = " ".join((desc or "").split())
    return f"{ident} {kind}: {text}" if text else f"{ident} {kind}"


def os_08(text: str, cfg: AssessmentConfig) -> CheckResult:
    rows = errpt_rows(text)
    if not rows and "IDENTIFIER" not in text and "errpt" not in text.lower() and "LABEL:" not in text and not re.search(r"[0-9A-F]{8}", text):
        return missing("OS-08", "errpt output missing")
    issues = []
    repeats: dict[tuple, int] = {}
    failed: dict[str, str] = {}
    recovered: dict[str, str] = {}
    seen_entries: set[tuple[str, str]] = set()
    for ident, ts, typ, cls, resource, desc in rows:
        first = (ident, resource) not in seen_entries
        seen_entries.add((ident, resource))
        if typ == "T":
            repeats[(ident, resource)] = repeats.get((ident, resource), 0) + 1
        if "PATH HAS FAILED" in desc:
            failed[resource] = ts
        if "PATH HAS RECOVERED" in desc:
            recovered[resource] = ts
        if "PEND" in desc or typ == "P" and "PEND" in desc:
            issues.append(_g("OS-08", resource, "type", "PEND", G.CRITICAL, "PEND", "Loss of availability imminent.", "Open a hardware call."))
        elif typ == "P" and cls == "H" and "PATH HAS FAILED" not in desc:
            issues.append(_g("OS-08", resource, "error", _errpt_label(ident, typ, cls, desc), G.CRITICAL, "PERM hardware",
                             "Permanent hardware failure.", "Check redundancy."))
        elif typ == "P" and cls == "S":
            issues.append(_g("OS-08", resource, "error", _errpt_label(ident, typ, cls, desc), G.MODERATE, "PERM software",
                             "Program crash / core dump.", "Find the core file."))
        elif first and typ != "I" and (typ == "U" or cls in {"O", "U"}):
            # INFO entries (ConfigRM, RMCdaemon start-up notices) are not faults.
            # Each identifier on a resource is reported once; repeats of a TEMP
            # entry are graded by the repeat rule below.
            issues.append(_g("OS-08", resource, "error", _errpt_label(ident, typ, cls, desc), G.LOW, "unclassified",
                             "Unclassified entry.", "Review detail."))
    for resource, ts in failed.items():
        if resource not in recovered or recovered[resource] < ts:
            issues.append(_g("OS-08", resource, "path", "failed", G.CRITICAL, "unrecovered path",
                             "Disk path still down.", "Check lspath."))
    moderate_at = cfg.boundary("OS-08", "temp_repeats", "moderate", 3) or 3
    for (ident, resource), count in repeats.items():
        if count >= moderate_at:
            issues.append(_g("OS-08", resource, "TEMP repeats", count, G.MODERATE, f">= {moderate_at:g}",
                             "Recurring transient error.", "Trend the resource."))
    if not issues:
        issues.append(_g("OS-08", "errpt", "window", "clean", G.PASS, "no entries", "Error log clean.", "None."))
    return finish("OS-08", issues)


def os_09(text: str, cfg: AssessmentConfig) -> CheckResult:
    status = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] in {"syslogd", "xntpd", "ctrmc", "sshd", "ntpd", "chronyd"}:
            status[parts[0]] = parts[-1].lower()
    if not status:
        return missing("OS-09", "lssrc output missing")
    issues = []
    for name, label in (("syslogd", "logging"), ("xntpd", "time sync"), ("ctrmc", "RMC")):
        state = status.get(name, "missing")
        if name == "xntpd" and "ntpd" in status:
            state = status["ntpd"]
        if name == "xntpd" and "chronyd" in status and status["chronyd"] == "active":
            state = "active"
        if state != "active":
            issues.append(_g("OS-09", name, "status", state, G.MODERATE, "not active",
                             f"{label} is not running.", f"startsrc -s {name}."))
    if not issues:
        issues.append(_g("OS-09", "subsystems", "status", "active", G.PASS, "active", "Core subsystems active.", "None."))
    return finish("OS-09", issues)


def _fs_grade(pct: float, moderate_at: float, critical_at: float, rootvg: bool) -> Grade:
    if pct >= critical_at and rootvg:
        return G.CRITICAL
    if pct >= critical_at:
        return G.MODERATE
    if pct >= moderate_at:
        return G.MODERATE
    if pct >= 80 and moderate_at > 80:
        return G.LOW
    if pct >= 90 and moderate_at <= 90:
        return G.MODERATE
    return G.PASS if pct < 80 else G.LOW


def os_10(text: str, cfg: AssessmentConfig) -> CheckResult:
    rows = []
    for line in text.splitlines():
        match = re.search(r"(\d+(?:\.\d+)?)%\s+(\d+)\s+(\d+(?:\.\d+)?)%\s+(\S+)\s*$", line.strip())
        if match:
            rows.append((float(match.group(1)), float(match.group(3)), match.group(4)))
            continue
        match = re.search(r"(\d+(?:\.\d+)?)%\s+(\S+)\s*$", line.strip())
        if match and "Filesystem" not in line:
            rows.append((float(match.group(1)), 0.0, match.group(2)))
    if not rows:
        return missing("OS-10", "df output missing")
    root = set(cfg.site.get("rootvg_filesystems") or ["/", "/var", "/tmp"])
    used_mod = cfg.boundary("OS-10", "pct_used", "moderate", 90) or 90
    used_crit = cfg.boundary("OS-10", "pct_used", "critical", 95) or 95
    i_mod = cfg.boundary("OS-10", "pct_iused", "moderate", 90) or 90
    i_crit = cfg.boundary("OS-10", "pct_iused", "critical", 95) or 95
    issues = []
    for used, iused, mount in rows:
        grade = _fs_grade(used, used_mod, used_crit, mount in root)
        # Inodes have no Low band in the rulebook: under 90 is Pass.
        if iused >= i_crit and mount in root:
            igrade = G.CRITICAL
        elif iused >= i_mod:
            igrade = G.MODERATE
        else:
            igrade = G.PASS
        if grade is not G.PASS:
            issues.append(_g("OS-10", mount, "%Used", used, grade, f"{used:g}%", "Filesystem space.", "Clean up or extend."))
        if igrade is not G.PASS:
            issues.append(_g("OS-10", mount, "%Iused", iused, igrade, f"{iused:g}%", "Inodes.", "Remove small files or extend."))
        if grade is G.PASS and igrade is G.PASS:
            issues.append(_g("OS-10", mount, "%Used", used, G.PASS, f"{used:g}%", "Space normal.", "None."))
    return finish("OS-10", issues)


def os_11(text: str, cfg: AssessmentConfig) -> CheckResult:
    wanted = re.findall(r"(/\S+)\s*:\s*dev\s*=", text)
    if not wanted:
        wanted = re.findall(r"^\s*(/\S+):\s*$", text, re.M)
        wanted = [w for w in wanted if re.search(rf"{re.escape(w)}:[\s\S]{{0,200}}mount\s*=\s*true", text)]
    mounted = set(re.findall(r"\s(/\S+)", text))
    # The short sample puts the mount point on the filesystems line and again on mount.
    if not wanted:
        return missing("OS-11", "/etc/filesystems output missing")
    issues = []
    for mount in wanted:
        if mount not in text.split("mount:", 1)[-1] and mount not in mounted:
            issues.append(_g("OS-11", mount, "mounted", "no", G.MODERATE, "mount = true not mounted",
                             "Application data not available.", "Mount it."))
    if not issues:
        issues.append(_g("OS-11", "filesystems", "mounted", "yes", G.PASS, "all mounted", "All mounted.", "None."))
    return finish("OS-11", issues)


def os_12(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "Defined" not in text and "Available" not in text:
        return missing("OS-12", "lsdev output missing")
    issues = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 3 or parts[1] not in {"Defined", "Available", "Stopped"}:
            continue
        name, state, desc = parts[0], parts[1], " ".join(parts[2:])
        if state != "Defined":
            continue
        if re.search(r"logical volume|volume group", desc, re.I) or re.match(r"hd\d", name):
            continue
        if name.startswith(("fcs", "ent", "fscsi", "vscsi")):
            issues.append(_g("OS-12", name, "state", "Defined", G.MODERATE, "adapter Defined",
                             "Lost I/O or network path.", "cfgmgr."))
        elif name.startswith("hdisk"):
            issues.append(_g("OS-12", name, "state", "Defined", G.LOW, "hdisk Defined",
                             "Stale definition or LUN removed.", "Confirm with storage."))
    if not issues:
        issues.append(_g("OS-12", "devices", "state", "ok", G.PASS, "no adapter or hdisk Defined",
                         "Only LVs and VGs show Defined.", "None."))
    return finish("OS-12", issues)


def os_14(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "server" not in text.lower() and "ntp" not in text.lower() and blankish(text):
        return missing("OS-14", "ntp.conf missing")
    count = len(re.findall(r"(?m)^\s*server\s+\S+", text))
    minimum = int(cfg.site.get("min_ntp_servers") or 1)
    grade = G.PASS if count >= minimum else G.LOW
    return finish("OS-14", [_g("OS-14", "ntp", "server lines", count, grade, f"{count}",
                               "Time source configured." if grade is G.PASS else "No time source.",
                               "None." if grade is G.PASS else "Configure an NTP server.")])


# ---------------------------------------------------------------------------
# CPU
# ---------------------------------------------------------------------------

def _lpar(text: str) -> dict[str, str]:
    return colon_map(text)


def cpu_01(text: str, cfg: AssessmentConfig) -> CheckResult:
    fields = _lpar(text)
    if "type" not in fields and "mode" not in fields:
        return missing("CPU-01", "lparstat -i output missing")
    kind = fields.get("type", "")
    mode = fields.get("mode", "")
    weight = num(fields.get("variable capacity weight"))
    issues = []
    if mode.lower().startswith("uncapped") and weight == 0:
        issues.append(_g("CPU-01", "LPAR", "weight", 0, G.LOW, "weight 0", "Behaves as capped.", "Set a non-zero weight."))
    if re.search(r"SMT-1\b|Dedicated$|Shared$", kind) and "SMT-" not in kind or kind.endswith("SMT-1"):
        issues.append(_g("CPU-01", "LPAR", "SMT", kind, G.LOW, "SMT off", "Lower throughput per core.", "Consider SMT8."))
    if kind.lower().startswith("dedicated") and mode.lower().startswith("capped") and not cfg.site.get("dedicated_keep_idle"):
        issues.append(_g("CPU-01", "LPAR", "mode", "Dedicated Capped", G.LOW, "not donating",
                         "Idle cycles are not donated.", "Allow processor sharing."))
    if not issues:
        issues.append(_g("CPU-01", "LPAR", "mode", mode or kind, G.PASS, "pass", "Healthy.", "None."))
    return finish("CPU-01", issues)


def cpu_02(text: str, cfg: AssessmentConfig) -> CheckResult:
    fields = _lpar(text)
    ec = num(fields.get("entitled capacity"))
    vp = num(fields.get("online virtual cpus"))
    pool = num(fields.get("active cpus in pool"))
    if ec is None or vp is None:
        # Shared sample blocks for several CPU checks are concatenated. Require the pair.
        return missing("CPU-02", "entitled capacity or virtual CPUs missing")
    ratio = vp / ec if ec else 0
    moderate_at = cfg.boundary("CPU-02", "vp_ec", "moderate", 3.0) or 3.0
    critical_at = cfg.boundary("CPU-02", "vp_ec", "critical", None)
    issues = []
    if critical_at is not None and ratio >= critical_at:
        grade, band = G.CRITICAL, f">= {critical_at:g}"
    elif ratio >= moderate_at:
        grade, band = G.MODERATE, f">= {moderate_at:g}"
    elif ratio > 2:
        grade, band = G.LOW, "2.01 - 3.0"
    else:
        grade, band = G.PASS, "<= 2.0"
    issues.append(_g("CPU-02", "LPAR", "VP:EC", round(ratio, 2), grade, band,
                     "Virtual processors versus entitlement.", "Raise EC or reduce VPs." if grade is not G.PASS else "None."))
    if pool is not None and vp > pool:
        issues.append(_g("CPU-02", "LPAR", "VP vs pool", f"{vp:g} > {pool:g}", G.MODERATE, "VP > pool",
                         "VPs beyond pool size.", "Reduce VPs."))
    return finish("CPU-02", issues)


def cpu_03(text: str, cfg: AssessmentConfig) -> CheckResult:
    fields = _lpar(text)
    pct = num((fields.get("physical cpu percentage") or "").replace("%", ""))
    if pct is None:
        ec = num(fields.get("entitled capacity"))
        vp = num(fields.get("online virtual cpus"))
        pct = (ec / vp * 100) if ec and vp else None
    if pct is None:
        return missing("CPU-03", "Physical CPU Percentage missing")
    if pct >= 50:
        grade, band = G.PASS, ">= 50 %"
    elif pct >= 33:
        grade, band = G.LOW, "33 - 49.9 %"
    else:
        grade, band = G.LOW, "< 33 %"
    return finish("CPU-03", [_g("CPU-03", "LPAR", "Physical CPU %", round(pct, 2), grade, band,
                                "Entitlement per virtual processor.", "Fix through CPU-02." if grade is G.LOW else "None.")])


def cpu_04(text: str, cfg: AssessmentConfig) -> CheckResult:
    fields = _lpar(text)
    online = num(fields.get("online virtual cpus"))
    maximum = num(fields.get("maximum virtual cpus"))
    ec = num(fields.get("entitled capacity"))
    max_ec = num(fields.get("maximum capacity"))
    if online is None or maximum is None:
        return missing("CPU-04", "virtual CPU maximum missing")
    growth = (maximum - online) / online * 100 if online else 0
    headroom = (max_ec - ec) if max_ec is not None and ec is not None else None
    issues = []
    if growth >= 25:
        issues.append(_g("CPU-04", "LPAR", "VP growth %", round(growth, 1), G.PASS, ">= 25 %", "Room to add CPU.", "None."))
    elif growth > 0:
        issues.append(_g("CPU-04", "LPAR", "VP growth %", round(growth, 1), G.LOW, "1 - 24 %", "Little room to grow.", "Review the profile maximum."))
    else:
        issues.append(_g("CPU-04", "LPAR", "VP growth %", 0, G.LOW, "0 %", "VPs cannot be added online.", "Raise Maximum Virtual CPUs."))
    if headroom is not None:
        issues.append(_g("CPU-04", "LPAR", "EC headroom", round(headroom, 2), G.PASS if headroom > 0 else G.LOW,
                        "> 0" if headroom > 0 else "0", "Entitlement headroom.", "None." if headroom > 0 else "Raise Maximum Capacity."))
    return finish("CPU-04", issues)


def cpu_05(text: str, cfg: AssessmentConfig) -> CheckResult:
    fields = _lpar(text)
    pool = fields.get("entitled capacity of pool", "")
    maximum = fields.get("maximum capacity of pool", "")
    if pool.strip() in {"", "-"} or maximum.strip() in {"", "-"}:
        if "pool" not in text.lower():
            return missing("CPU-05", "pool fields missing")
        return finish("CPU-05", [_g("CPU-05", "pool", "fields", "-", G.LOW, "unavailable",
                                   "Pool metrics unavailable.", "Enable performance information collection.")])
    pct = (num(pool) or 0) / (num(maximum) or 1) * 100
    issues = [_g("CPU-05", "pool", "pool entitled %", round(pct, 1), G.INFO, "< 85 %" if pct < 85 else ">= 85 %",
                 "Pool entitlement context.", "None."),
              _g("CPU-05", "pool", "fields", "populated", G.PASS, "populated", "Pool metrics available.", "None.")]
    return finish("CPU-05", issues)


def _series(text: str, header_token: str) -> tuple[list[str], list[list[float]]]:
    lines = text.splitlines()
    header = None
    start = 0
    for i, line in enumerate(lines):
        if header_token in line and not re.search(r"\d+\.\d+", line.split(header_token)[-1][:8] if False else ""):
            if header_token in line and re.search(r"[A-Za-z%]", line) and not re.match(r"\s*\d", line):
                header = re.split(r"\s+", line.strip())
                start = i + 1
                break
    rows = []
    if header is None:
        return [], rows
    for line in lines[start:]:
        if not line.strip() or line.strip().startswith("#") or "AVG" in line or "<-" in line and "since boot" in line:
            continue
        nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", line)]
        if len(nums) >= max(4, len(header) - 2):
            rows.append(nums)
    return header, rows


def cpu_06(text: str, cfg: AssessmentConfig) -> CheckResult:
    header, rows = _series(text, "%user")
    if not rows:
        return missing("CPU-06", "lparstat interval output missing")
    # Drop a trailing summary row already filtered. Columns follow the header when counts match.
    def col(name: str, fallback: int) -> int:
        for i, item in enumerate(header):
            if item.lower().lstrip("%") == name:
                return i
        return fallback
    user_i, sys_i, ent_i, app_i = col("user", 0), col("sys", 1), col("entc", 5), col("app", 7)
    busy = [r[user_i] + r[sys_i] for r in rows if len(r) > sys_i]
    entc = [r[ent_i] for r in rows if len(r) > ent_i]
    apps = [r[app_i] for r in rows if len(r) > app_i]
    avg_busy = mean(busy)
    avg_ent = mean(entc)
    min_app = min(apps) if apps else 0
    capped = bool(re.search(r"Mode\s*:\s*Capped", text, re.I))
    busy_mod = cfg.boundary("CPU-06", "busy", "moderate", 80) or 80
    busy_crit = cfg.boundary("CPU-06", "busy", "critical", 90) or 90
    ent_low = cfg.boundary("CPU-06", "entc", "moderate", 75.1) or 75.1
    app_mod = cfg.boundary("CPU-06", "app", "moderate", 1.0) or 1.0
    issues = []
    if avg_busy >= busy_crit:
        issues.append(_g("CPU-06", "LPAR", "AVG busy", round(avg_busy, 1), G.CRITICAL, f">= {busy_crit:g}", "CPU saturated.", "Add CPU."))
    elif avg_busy >= busy_mod:
        issues.append(_g("CPU-06", "LPAR", "AVG busy", round(avg_busy, 1), G.MODERATE, f"{busy_mod:g} - {busy_crit:g}", "High load.", "Plan capacity."))
    else:
        issues.append(_g("CPU-06", "LPAR", "AVG busy", round(avg_busy, 1), G.PASS, f"< {busy_mod:g}", "Normal load.", "None."))
    if capped and avg_ent >= 99:
        issues.append(_g("CPU-06", "LPAR", "AVG %entc", round(avg_ent, 1), G.CRITICAL, ">= 99 capped", "Starved at its cap.", "Increase EC."))
    elif avg_ent >= ent_low or avg_ent >= 100:
        issues.append(_g("CPU-06", "LPAR", "AVG %entc", round(avg_ent, 1), G.LOW, "above 75", "Above IBM 75% guidance.", "Plan an EC increase."))
    else:
        issues.append(_g("CPU-06", "LPAR", "AVG %entc", round(avg_ent, 1), G.PASS, "<= 75", "Within guidance.", "None."))
    if min_app <= app_mod:
        issues.append(_g("CPU-06", "LPAR", "MIN app", round(min_app, 2), G.MODERATE, f"< {app_mod:g}", "Pool exhausted.", "Rebalance the pool."))
    else:
        issues.append(_g("CPU-06", "LPAR", "MIN app", round(min_app, 2), G.PASS, f">= {app_mod:g}", "Pool has idle cores.", "None."))
    return finish("CPU-06", issues)


def cpu_07(text: str, cfg: AssessmentConfig) -> CheckResult:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    header_i = next((i for i, ln in enumerate(lines) if re.search(r"\br\b", ln) and "us" in ln and "ec" in ln and not re.match(r"\s*\d", ln)), None)
    if header_i is None:
        return missing("CPU-07", "vmstat output missing")
    header = re.split(r"\s+", lines[header_i].strip())
    # vmstat prints syscall 'sy' and CPU 'sy'. The CPU one is the later column.
    names = []
    sy_seen = 0
    for item in header:
        if item == "sy":
            sy_seen += 1
            names.append("syscall" if sy_seen == 1 and "cs" in header else "sy")
        else:
            names.append(item)
    rows = []
    for ln in lines[header_i + 1:]:
        if "since boot" in ln and rows:
            continue
        nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", ln)]
        if len(nums) >= len(names) - 1:
            rows.append(nums[:len(names)] if len(nums) >= len(names) else nums)
    if len(rows) < 2:
        return missing("CPU-07", "vmstat series missing")
    data = rows[1:]  # first report is since boot
    lcpu = num(re.search(r"lcpu=(\d+)", text).group(1)) if re.search(r"lcpu=(\d+)", text) else None

    def avg(name: str) -> float:
        idx = names.index(name)
        return mean(r[idx] for r in data if len(r) > idx)

    def peak(name: str, fn) -> float:
        idx = names.index(name)
        return fn(r[idx] for r in data if len(r) > idx)

    ussy = [r[names.index("us")] + r[names.index("sy")] for r in data]
    idwa = [r[names.index("id")] + r[names.index("wa")] for r in data]
    avg_ussy, max_ussy = mean(ussy), max(ussy)
    avg_id, min_id = mean(idwa), min(idwa)
    crit_at = cfg.boundary("CPU-07", "ussy", "critical", 90) or 90
    issues = []
    if avg_ussy >= crit_at:
        issues.append(_g("CPU-07", "LPAR", "AVG us+sy", round(avg_ussy, 1), G.CRITICAL, f">= {crit_at:g}", "CPU saturated.", "Add CPU."))
    elif max_ussy >= crit_at:
        issues.append(_g("CPU-07", "LPAR", "MAX us+sy", round(max_ussy, 1), G.MODERATE, f"MAX >= {crit_at:g}", "Recurring CPU peaks.", "Review peaks."))
    else:
        issues.append(_g("CPU-07", "LPAR", "AVG us+sy", round(avg_ussy, 1), G.PASS, f"< {crit_at:g}", "No CPU saturation.", "None."))
    if avg_id <= 10:
        issues.append(_g("CPU-07", "LPAR", "AVG id+wa", round(avg_id, 1), G.CRITICAL, "<= 10", "No free CPU.", "Add CPU."))
    elif min_id <= 10:
        issues.append(_g("CPU-07", "LPAR", "MIN id+wa", round(min_id, 1), G.MODERATE, "MIN <= 10", "Headroom exhausted at peaks.", "Review peaks."))
    else:
        issues.append(_g("CPU-07", "LPAR", "AVG id+wa", round(avg_id, 1), G.PASS, "> 10", "Free CPU available.", "None."))
    if lcpu:
        ratio = avg("r") / lcpu * 100
        if ratio > 100:
            issues.append(_g("CPU-07", "LPAR", "run-queue ratio", round(ratio, 1), G.MODERATE, "> 100 %", "More runnable threads than CPUs.", "Review EC."))
        else:
            issues.append(_g("CPU-07", "LPAR", "run-queue ratio", round(ratio, 1), G.PASS, "<= 100 %", "Run queue fits.", "None."))
    for name in ("b", "p", "w"):
        if name not in names:
            continue
        value = avg(name)
        grade = G.PASS if value < 1 else G.LOW if value < 100 else G.MODERATE if value < 1000 else G.CRITICAL
        issues.append(_g("CPU-07", "LPAR", f"AVG {name}", round(value, 1), grade, f"{value:g}", "Threads queued.", "Check disk checks." if grade is not G.PASS else "None."))
        issues.append(_g("CPU-07", "LPAR", f"MAX {name}", round(peak(name, max), 1), G.INFO, "peak", "Peak shown for context.", "None."))
    if "ec" in names:
        issues.append(_g("CPU-07", "LPAR", "AVG ec", round(avg("ec"), 1), G.PASS if avg("ec") <= 100 else G.MODERATE,
                       "<= 100" if avg("ec") <= 100 else "> 100", "Entitlement consumed.", "None."))
    return finish("CPU-07", issues)


def _mpstat_all(text: str) -> list[dict[str, float]]:
    """One dict per ``ALL`` row, keyed by the ``mpstat -d`` header."""
    header: list[str] = []
    rows = []
    for line in text.splitlines():
        cells = [cell for cell in re.split(r"\s+", line.strip()) if cell]
        if not cells:
            continue
        if cells[0].lower() == "cpu" and ("S4rd" in cells or "ilcs" in cells):
            header = cells
            continue
        if cells[0] != "ALL" or len(header) < 2:
            continue
        nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", line)]
        columns = header[1:]
        if len(nums) < len(columns):
            continue
        rows.append(dict(zip(columns, nums[:len(columns)])))
    return rows


def cpu_08(text: str, cfg: AssessmentConfig) -> CheckResult:
    remotes, homes = [], []
    named = _mpstat_all(text)
    for row in named:
        if "S4rd" in row and "S5rd" in row:
            remotes.append(row["S4rd"] + row["S5rd"])
            homes.append(row.get("S4hrd", 0) + row.get("S5hrd", 0))
    if not remotes and "S4rd" not in text:
        for line in text.splitlines():
            if not line.strip().startswith("ALL"):
                continue
            nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", line)]
            if len(nums) >= 9:
                remotes.append(nums[4] + nums[5])
                homes.append(nums[7] + nums[8])
    if not remotes:
        return missing("CPU-08", "mpstat -d output missing")
    mod_at = cfg.boundary("CPU-08", "remote", "moderate", 10) or 10
    crit_at = cfg.boundary("CPU-08", "remote", "critical", 15) or 15
    issues = []
    for label, value in (("AVG remote", mean(remotes)), ("AVG home-remote", mean(homes))):
        if value >= crit_at:
            grade, band = G.CRITICAL, f">= {crit_at:g} %"
        elif value >= mod_at:
            grade, band = G.MODERATE, f"{mod_at:g} - {crit_at:g} %"
        else:
            grade, band = G.PASS, f"< {mod_at:g} %"
        issues.append(_g("CPU-08", "LPAR", label, round(value, 1), grade, band, "Dispatch affinity.", "Review placement." if grade is not G.PASS else "None."))
    return finish("CPU-08", issues)


def cpu_09(text: str, cfg: AssessmentConfig) -> CheckResult:
    ilcs = vlcs = 0.0
    found = False
    named = _mpstat_all(text)
    if any("ilcs" in row and "vlcs" in row for row in named):
        for row in named:
            if "ilcs" in row and "vlcs" in row:
                ilcs += row["ilcs"]
                vlcs += row["vlcs"]
                found = True
    else:
        for line in text.splitlines():
            if not line.strip().startswith("ALL"):
                continue
            nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", line)]
            if len(nums) >= 2:
                ilcs += nums[-2]
                vlcs += nums[-1]
                found = True
    if not found or (ilcs + vlcs) == 0:
        return missing("CPU-09", "mpstat ilcs output missing")
    ratio = ilcs / (ilcs + vlcs) * 100
    mod_at = cfg.boundary("CPU-09", "ilcs", "moderate", 20) or 20
    crit_at = cfg.boundary("CPU-09", "ilcs", "critical", 30) or 30
    if ratio >= crit_at:
        grade, band = G.CRITICAL, f">= {crit_at:g} %"
    elif ratio >= mod_at:
        grade, band = G.MODERATE, f">= {mod_at:g} - {crit_at:g} %"
    elif ratio > 10:
        grade, band = G.LOW, "> 10 - 20 %"
    else:
        grade, band = G.PASS, "<= 10 %"
    return finish("CPU-09", [_g("CPU-09", "LPAR", "ilcs ratio", round(ratio, 1), grade, band,
                                "Involuntary context switches.", "Review EC." if grade is not G.PASS else "None.")])


def cpu_10(text: str, cfg: AssessmentConfig) -> CheckResult:
    header, rows = _series(text, "%hypv")
    if not rows:
        return missing("CPU-10", "lparstat %hypv output missing")
    idx = next((i for i, name in enumerate(header) if "hypv" in name), len(header) - 2)
    values = [r[idx] for r in rows if len(r) > idx]
    avg, peak = mean(values), max(values)
    issues = []
    if avg > 10:
        issues.append(_g("CPU-10", "LPAR", "AVG %hypv", round(avg, 1), G.LOW, "> 10 %", "High hypervisor overhead.", "Check VP over-allocation."))
    else:
        issues.append(_g("CPU-10", "LPAR", "AVG %hypv", round(avg, 1), G.PASS, "<= 10 %", "Normal virtualisation overhead.", "None."))
        if peak > 10:
            issues.append(_g("CPU-10", "LPAR", "MAX %hypv", round(peak, 1), G.INFO, "> 10 %", "Short peak only.", "Correlate with DLPAR."))
    return finish("CPU-10", issues)


def _tunable_rows(text: str) -> list[tuple[str, float, float, float, bool]]:
    """CUR / DEF / BOOT rows from ``vmo -L`` and ``name = "value"`` stanzas.

    A long name is printed on its own line and the numbers follow, indented.
    ``K`` and ``M`` suffixes are 1024-based. A trailing ``R`` marks a restricted tunable.
    """
    rows = []
    restricted = False
    pending = ""
    for raw in text.splitlines():
        # ``##Restricted tunables`` starts the restricted section. A legend
        # line such as ``R = Restricted`` does not.
        if re.search(r"restricted tunables", raw, re.I):
            restricted = True
            pending = ""
            continue
        if not raw.strip() or raw.strip().startswith("#") or set(raw.strip()) <= {"-"}:
            pending = ""
            continue
        if pending and re.match(r"^\s+-?\d", raw):
            line = f"{pending} {raw.strip()}"
            pending = ""
        else:
            line = raw
            if re.fullmatch(r"[A-Za-z%][\w%]*", raw.strip()) and not raw[:1].isspace():
                pending = raw.strip()
                continue
            pending = ""
        stanza = re.match(
            r'^\s*([A-Za-z%][\w%]*)\s*=\s*"?(-?\d+(?:\.\d+)?[KMGT]?)"?\s*(?:#\s*(.*))?$',
            line,
        )
        if stanza:
            cur = tunable_number(stanza.group(2))
            if cur is None:
                continue
            # A nextboot/lastboot stanza is the booted value, not a CUR/DEF/BOOT table.
            default = boot = cur
            rows.append((stanza.group(1), cur, default, boot, restricted))
            continue
        parts = line.split()
        if len(parts) < 4:
            continue
        kind = parts[-1] if parts[-1] in {"D", "B", "R", "S", "M", "C", "I"} else ""
        cur, default, boot = tunable_number(parts[1]), tunable_number(parts[2]), tunable_number(parts[3])
        if cur is None or default is None or boot is None:
            continue
        # -1 in DEF or BOOT is AIX's "computed at boot / not set" sentinel
        # (vmm_klock_mode 2 -1 -1, cached_routes 0 -1 -1). It is not a
        # different value, so it must not read as CUR != DEF or CUR != BOOT.
        if default == -1 and cur != -1:
            default = cur
        if boot == -1 and cur != -1:
            boot = cur
        # A bosboot (B) tunable left at 0 is sized by AIX at boot, and CUR
        # shows the computed value (kernel_heap_psize 64K 0 0, relalias_nlocks
        # 192 0 0). That is the default, not a change.
        if kind == "B" or parts[0].endswith("_psize"):
            if default == 0:
                default = cur
            if boot == 0:
                boot = cur
        rows.append((parts[0], cur, default, boot, restricted or kind == "R"))
    return rows


def cpu_11(text: str, cfg: AssessmentConfig) -> CheckResult:
    rows = _tunable_rows(text)
    if not rows:
        return missing("CPU-11", "schedo output missing")
    profile = str(cfg.site.get("workload_profile") or "default").lower()
    recommended = 2 if "rac" in profile else 1 if "latency" in profile else 0
    issues = []
    for name, cur, default, boot, restricted in rows:
        if name == "vpm_xvcpus" and cur < recommended:
            issues.append(_g("CPU-11", name, "CUR", cur, G.LOW, f"< {recommended}", "Below the workload profile.", "Set vpm_xvcpus."))
        elif name == "vpm_throughput_mode" and cur != default:
            issues.append(_g("CPU-11", name, "CUR", cur, G.LOW, "CUR != DEF", "Non-default SMT scaling.", "Return to default."))
        elif restricted and cur != default:
            issues.append(_g("CPU-11", name, "CUR", cur, G.MODERATE, "restricted CUR != DEF", "Unsupported unless IBM directed it.", "Revert or confirm the case."))
        elif name not in {"vpm_xvcpus", "vpm_throughput_mode"} and cur != default:
            issues.append(_g("CPU-11", name, "CUR", cur, G.LOW, "CUR != DEF", "Non-default tuning.", "Document or revert."))
        if cur != boot:
            issues.append(_g("CPU-11", name, "BOOT", boot, G.LOW, "CUR != BOOT", "Value changes at reboot.", "Persist with -p."))
    if not issues:
        issues.append(_g("CPU-11", "schedo", "baseline", "ok", G.PASS, "pass", "Scheduler tunables compliant.", "None."))
    return finish("CPU-11", issues)


# ---------------------------------------------------------------------------
# Memory
# ---------------------------------------------------------------------------

def mem_01(text: str, cfg: AssessmentConfig) -> CheckResult:
    fields = _lpar(text)
    online = num(fields.get("online memory"))
    maximum = num(fields.get("maximum memory"))
    if not online or not maximum:
        return missing("MEM-01", "memory configuration missing")
    ratio = maximum / online
    if ratio == 1:
        grade, band = G.LOW, "1.0"
    elif ratio <= 2:
        grade, band = G.PASS, "1.01 - 2.0"
    else:
        grade, band = G.LOW, "> 2.0"
    return finish("MEM-01", [_g("MEM-01", "LPAR", "max ratio", round(ratio, 2), grade, band,
                                "Memory headroom.", "Review the profile maximum." if grade is G.LOW else "None.")])


def _svmon_memory(text: str) -> tuple[float | None, float | None, float | None]:
    for line in text.splitlines():
        if line.strip().startswith("memory"):
            nums = [float(n) for n in re.findall(r"\d+", line)]
            if len(nums) >= 5:
                return nums[0], nums[3], nums[4]  # size, pin, virtual
            if len(nums) >= 4:
                return nums[0], nums[2], nums[3]
    size = num(re.search(r"memory\s+(\d+)", text).group(1)) if re.search(r"memory\s+(\d+)", text) else None
    pin = num(re.search(r"pin\s+(\d+)", text).group(1)) if re.search(r"pin\s+(\d+)", text) else None
    virtual = num(re.search(r"virtual\s+(\d+)", text).group(1)) if re.search(r"virtual\s+(\d+)", text) else None
    return size, pin, virtual


def mem_02(text: str, cfg: AssessmentConfig) -> CheckResult:
    size, _pin, virtual = _svmon_memory(text)
    if not size or virtual is None:
        return missing("MEM-02", "svmon -G output missing")
    pct = virtual / size * 100
    mod_at = cfg.boundary("MEM-02", "virtual_pct", "moderate", 90) or 90
    crit_at = cfg.boundary("MEM-02", "virtual_pct", "critical", 98) or 98
    if pct >= crit_at:
        grade, band = G.CRITICAL, f">= {crit_at:g} %"
    elif pct >= mod_at:
        grade, band = G.MODERATE, f"{mod_at:g} - {crit_at:g} %"
    elif pct >= 80:
        grade, band = G.LOW, "80 - 89.9 %"
    else:
        grade, band = G.PASS, "< 80 %"
    return finish("MEM-02", [_g("MEM-02", "memory", "virtual %", round(pct, 1), grade, band,
                                "Computational memory.", "Add memory." if grade in (G.MODERATE, G.CRITICAL) else "None.")])


def mem_03(text: str, cfg: AssessmentConfig) -> CheckResult:
    size, pin, _virtual = _svmon_memory(text)
    maxpin = num(re.search(r"maxpin%\s*=\s*(\d+)", text).group(1)) if re.search(r"maxpin%", text) else 90
    if not size or pin is None:
        return missing("MEM-03", "pin figures missing")
    pct = pin / size * 100
    gap_mod = cfg.boundary("MEM-03", "pin_gap", "moderate", 10) or 10
    if pct >= (maxpin or 90):
        grade = G.CRITICAL
    elif pct >= (maxpin or 90) - gap_mod:
        grade = G.MODERATE
    else:
        grade = G.PASS
    return finish("MEM-03", [_g("MEM-03", "memory", "pin %", round(pct, 1), grade, f"vs maxpin {maxpin:g}",
                                "Pinned memory.", "Review pinned allocations." if grade is not G.PASS else "None.")])


def mem_04(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "16 MB" not in text and "lgpg" not in text:
        return missing("MEM-04", "page size table missing")
    large = False
    inuse = 0.0
    for line in text.splitlines():
        if re.search(r"16\s*MB", line):
            large = True
            nums = [float(n) for n in re.findall(r"-?\d+", line)]
            inuse = nums[1] if len(nums) > 1 else 0
    if cfg.site.get("large_page_application"):
        return finish("MEM-04", [_g("MEM-04", "large pages", "pool", "expected", G.PASS, "application",
                                   "Large pages are expected.", "None.")])
    if large and inuse == 0 and not re.search(r"16\s*MB\s+-", text):
        return finish("MEM-04", [_g("MEM-04", "16 MB", "inuse", 0, G.LOW, "unused pool",
                                   "Pinned memory reserved for nothing.", "Remove lgpg_regions.")])
    return finish("MEM-04", [_g("MEM-04", "16 MB", "pool", "none" if not large or re.search(r"16\s*MB\s+-", text) else inuse,
                               G.PASS, "no unused pool", "No unused 16 MB pool.", "None.")])


def mem_05(text: str, cfg: AssessmentConfig) -> CheckResult:
    size = inuse = None
    match = re.search(r"pg space\s+(\d+)\s+(\d+)", text)
    if match:
        size, inuse = float(match.group(1)), float(match.group(2))
    if size is None:
        summary = re.search(
            r"Total Paging Space\s+Percent Used\s+([\d.]+)\s*(MB|GB)\s+(\d+(?:\.\d+)?)%",
            text,
            re.I,
        )
        if summary:
            amount = float(summary.group(1))
            megabytes = amount * (1024 if summary.group(2).upper() == "GB" else 1)
            size = megabytes * 1024 / 4
            inuse = size * float(summary.group(3)) / 100
        else:
            pages = used_pages = 0.0
            for amount, unit, pct in re.findall(r"(\d+(?:\.\d+)?)(MB|GB)\s+(\d+(?:\.\d+)?)\s+yes", text, re.I):
                megabytes = float(amount) * (1024 if unit.upper() == "GB" else 1)
                block = megabytes * 1024 / 4
                pages += block
                used_pages += block * float(pct) / 100
            if pages:
                size, inuse = pages, used_pages
    if size is None:
        return missing("MEM-05", "lsps / svmon paging output missing")
    used = inuse / size * 100
    free = size - inuse
    gb = size * 4 / 1024 / 1024
    npswarn = num(re.search(r"npswarn\s*=\s*(\d+)", text).group(1)) if re.search(r"npswarn", text) else 0
    mod_at = cfg.boundary("MEM-05", "paging_used", "moderate", 20) or 20
    minimum = float(cfg.site.get("paging_min_gb") or 30)
    issues = []
    if free <= (npswarn or 0) and npswarn:
        issues.append(_g("MEM-05", "paging", "free pages", free, G.CRITICAL, "<= npswarn", "SIGDANGER.", "Add paging space."))
    issues.append(_g("MEM-05", "paging", "used %", round(used, 1), G.MODERATE if used >= mod_at else G.PASS,
                     f">= {mod_at:g} %" if used >= mod_at else f"< {mod_at:g} %", "Paging space use.", "Investigate memory." if used >= mod_at else "None."))
    issues.append(_g("MEM-05", "paging", "size GB", round(gb, 1), G.PASS if gb >= minimum else G.LOW,
                     f">= {minimum:g} GB" if gb >= minimum else f"< {minimum:g} GB", "Paging size.", "None." if gb >= minimum else "Grow paging space."))
    return finish("MEM-05", issues)


def mem_06(text: str, cfg: AssessmentConfig) -> CheckResult:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    header_i = next((i for i, ln in enumerate(lines) if re.search(r"\bpi\b", ln) and re.search(r"\bpo\b", ln) and not re.match(r"\s*\d", ln)), None)
    if header_i is None:
        return missing("MEM-06", "vmstat paging columns missing")
    header = re.split(r"\s+", lines[header_i].strip())
    rows = []
    for ln in lines[header_i + 1:]:
        nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", ln)]
        if len(nums) >= len(header):
            rows.append(nums[:len(header)])
    if len(rows) < 2:
        return missing("MEM-06", "vmstat series missing")
    data = rows[1:]
    pi, po = header.index("pi"), header.index("po")
    rate = mean(r[pi] for r in data) + mean(r[po] for r in data)
    mod_at = cfg.boundary("MEM-06", "paging_rate", "moderate", 1) or 1
    crit_at = cfg.boundary("MEM-06", "paging_rate", "critical", 100) or 100
    if rate >= crit_at:
        grade, band = G.CRITICAL, f">= {crit_at:g}"
    elif rate >= mod_at:
        grade, band = G.MODERATE, f"{mod_at:g} - {crit_at:g}"
    elif rate > 0:
        grade, band = G.LOW, "> 0 and < 1"
    else:
        grade, band = G.PASS, "0"
    issues = [_g("MEM-06", "LPAR", "AVG paging", round(rate, 1), grade, band, "Paging-space activity.", "Investigate memory." if grade is not G.PASS else "None.")]
    if "sr" in header and "fr" in header:
        sr, fr = sum(r[header.index("sr")] for r in data), sum(r[header.index("fr")] for r in data)
        ratio = sr / fr if fr else 0
        issues.append(_g("MEM-06", "LPAR", "LRU ratio", round(ratio, 1), G.PASS if ratio <= 4 else G.INFO,
                         "<= 4" if ratio <= 4 else "> 4", "LRU scan ratio.", "None."))
    return finish("MEM-06", issues)


def mem_07(text: str, cfg: AssessmentConfig) -> CheckResult:
    values = {name: cur for name, cur, _d, _b, _r in _tunable_rows(text)}
    if "minperm" not in "".join(values) and "numperm" not in text and "maxclient" not in text and not values:
        # vmo -a style
        for line in text.splitlines():
            parts = line.split()
            if len(parts) >= 2 and num(parts[-1]) is not None and parts[0] in {"minperm%", "maxperm%", "maxclient%", "numperm%", "numclient%"}:
                values[parts[0].rstrip("%")] = num(parts[-1])
    if not values and "maxclient" not in text:
        return missing("MEM-07", "vmo perm tunables missing")
    issues = []

    def _percent(name: str) -> float | None:
        # ``minperm%`` is the percentage. ``minperm`` on the same page is a page count.
        if f"{name}%" in values:
            return values[f"{name}%"]
        return values.get(name)

    for name, expected in (("minperm", 3), ("maxperm", 90), ("maxclient", 90)):
        current = _percent(name)
        if current is not None and current != expected:
            issues.append(_g("MEM-07", name, "CUR", current, G.LOW, f"!= {expected}", "VMM tuned away from the IBM default.", "Keep the defaults."))
    if not issues:
        issues.append(_g("MEM-07", "vmo", "perm", "default", G.PASS, "3 / 90 / 90", "File cache within defaults.", "None."))
    return finish("MEM-07", issues)


def mem_08(text: str, cfg: AssessmentConfig) -> CheckResult:
    match = re.search(r"(\d+)\s+paging space page outs", text)
    if not match:
        return missing("MEM-08", "vmstat -s page outs missing")
    outs = int(match.group(1))
    grade = G.INFO if outs > 0 else G.PASS
    return finish("MEM-08", [_g("MEM-08", "paging", "page outs", outs, grade, "since boot" if outs else "0",
                                "Paging has occurred since boot." if outs else "No paging-space page outs.", "None.")])


def mem_09(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "SRAD" not in text:
        return missing("MEM-09", "lssrad output missing")
    bad = False
    for line in text.splitlines():
        match = re.search(r"(\d+)\s+([\d.]+)\s+(\S+)", line)
        if not match:
            continue
        mem, cpu = float(match.group(2)), match.group(3)
        if (mem == 0 and cpu not in {"", "-"}) or (mem > 0 and cpu in {"-", "0"} and "0-" not in cpu and cpu == "0"):
            # "0-15" is CPUs. A lone 0 with memory is still a CPU. Only '-' or blank is missing.
            pass
        if mem == 0 or cpu in {"-", ""}:
            bad = True
    if bad:
        return finish("MEM-09", [_g("MEM-09", "SRAD", "balance", "unbalanced", G.MODERATE, "CPU without memory",
                                   "Remote memory access.", "Check the affinity score.")])
    return finish("MEM-09", [_g("MEM-09", "SRAD", "balance", "balanced", G.PASS, "both", "Every SRAD has CPUs and memory.", "None.")])


def _to_gb(token: str) -> float | None:
    match = re.match(r"([\d.]+)\s*(GB|MB|KB)", token, re.I)
    if not match:
        return None
    value = float(match.group(1))
    unit = match.group(2).upper()
    if unit == "MB":
        return value / 1024
    if unit == "KB":
        return value / 1024 / 1024
    return value


def mem_10(text: str, cfg: AssessmentConfig) -> CheckResult:
    frees = []
    for line in text.splitlines():
        sizes = re.findall(r"[\d.]+(?:GB|MB|KB)", line, re.I)
        if len(sizes) >= 3:
            pages, free = _to_gb(sizes[0]), _to_gb(sizes[2])
            if pages and free is not None and pages > 0:
                frees.append(free / pages * 100)
    if not frees:
        return missing("MEM-10", "memory pool output missing")
    lowest = min(frees)
    mod_at = cfg.boundary("MEM-10", "pool_free", "moderate", 4) or 4
    if lowest <= mod_at:
        grade, band = G.MODERATE, f"<= {mod_at:g} %"
    elif lowest <= 10:
        grade, band = G.LOW, "4 - 10 %"
    else:
        grade, band = G.PASS, "> 10 %"
    return finish("MEM-10", [_g("MEM-10", "lowest pool", "% free", round(lowest, 1), grade, band,
                                "Memory pool free frames.", "Review placement." if grade is not G.PASS else "None.")])


def mem_11(text: str, cfg: AssessmentConfig) -> CheckResult:
    rows = _tunable_rows(text)
    if not rows and "minfree" not in text:
        return missing("MEM-11", "vmo output missing")
    baseline = {"minfree": 960, "maxfree": 1088, "kernel_heap_psize": 65536}
    if not cfg.site.get("large_page_application"):
        baseline.update({"lgpg_size": 0, "lgpg_regions": 0})
    issues = []
    seen = {name: (cur, default, boot, restricted) for name, cur, default, boot, restricted in rows}
    for name, minimum in baseline.items():
        if name in seen and seen[name][0] < minimum:
            issues.append(_g("MEM-11", name, "CUR", seen[name][0], G.LOW, f"< {minimum}", "Below the IBM value.", "Set the tunable."))
    for name, cur, default, boot, restricted in rows:
        if name in {"strict_maxclient", "strict_maxperm"} and cur != default:
            issues.append(_g("MEM-11", name, "CUR", cur, G.MODERATE, "restricted", "Unsupported unless IBM directed it.", "Revert."))
        elif restricted and cur != default:
            issues.append(_g("MEM-11", name, "CUR", cur, G.MODERATE, "restricted CUR != DEF", "Unsupported.", "Revert."))
        elif name not in baseline and cur != default:
            issues.append(_g("MEM-11", name, "CUR", cur, G.LOW, "CUR != DEF", "Non-default tuning.", "Document or revert."))
        if cur != boot:
            issues.append(_g("MEM-11", name, "BOOT", boot, G.LOW, "CUR != BOOT", "Changes at reboot.", "Persist it."))
    if not issues:
        issues.append(_g("MEM-11", "vmo", "baseline", "ok", G.PASS, "pass", "VMM tunables compliant.", "None."))
    return finish("MEM-11", issues)


# ---------------------------------------------------------------------------
# Network
# ---------------------------------------------------------------------------

def _interfaces(text: str) -> list[tuple[str, str]]:
    blocks = re.split(r"(?m)^(?=[a-z]{1,4}\d+:)", text)
    found = []
    for block in blocks:
        match = re.match(r"([a-z]+\d+):\s*(.*)", block, re.S)
        if match:
            found.append((match.group(1), match.group(2)))
    return found


def net_01(text: str, cfg: AssessmentConfig) -> CheckResult:
    found = _interfaces(text)
    if not found and "state" not in text.lower():
        return missing("NET-01", "interface output missing")
    issues = []
    for name, body in found:
        if "inet " not in body and "inet6 " not in body:
            continue
        flags = body.split("\n", 1)[0]
        if "UP" not in flags or "RUNNING" not in flags:
            issues.append(_g("NET-01", name, "flags", flags[:80], G.MODERATE, "not UP,RUNNING",
                             "Network path down.", "Check the adapter and the SEA."))
    if not found:
        for line in text.splitlines():
            if re.search(r"\bstate\b", line, re.I) and re.search(r"\bdown\b", line, re.I):
                issues.append(_g("NET-01", "en", "state", "down", G.MODERATE, "down", "Network path down.", "Check the adapter."))
    if not issues:
        issues.append(_g("NET-01", "interfaces", "state", "up", G.PASS, "UP,RUNNING", "Interfaces are up.", "None."))
    return finish("NET-01", issues)


def net_02(text: str, cfg: AssessmentConfig) -> CheckResult:
    if blankish(text):
        return missing("NET-02", "interface attributes missing")
    return finish("NET-02", [_g("NET-02", "interfaces", "attributes", "collected", G.INFO, "display",
                                "Interface attributes for the report.", "None.")])


def _entstat_blocks(text: str) -> list[tuple[str, str]]:
    parts = re.split(r"ETHERNET STATISTICS\s*\(([^)]+)\)", text)
    blocks = []
    if len(parts) >= 3:
        for i in range(1, len(parts), 2):
            blocks.append((parts[i], parts[i + 1] if i + 1 < len(parts) else ""))
    elif text.strip():
        blocks.append(("ent", text))
    return blocks


_NET_ERRORS = (
    "Transmit Errors", "Receive Errors", "Packets Dropped", "Bad Packets", "CRC Errors",
    "DMA Overrun", "No Resource Errors", "No mbuf Errors", "S/W Transmit Queue Overflow", "Adapter Reset Count",
)


def net_03(text: str, cfg: AssessmentConfig) -> CheckResult:
    blocks = _entstat_blocks(text)
    if not blocks:
        return missing("NET-03", "entstat output missing")
    issues = []
    for name, body in blocks:
        any_counter = False
        for label in _NET_ERRORS:
            match = re.search(rf"{re.escape(label)}:\s*([-\d,]+)", body, re.I)
            if not match:
                continue
            any_counter = True
            value = num(match.group(1))
            if value is None or value < 0:
                issues.append(_g("NET-03", name, label, match.group(1), G.INFO, "not supported", "Counter not supported.", "None."))
            else:
                issues.append(_counter("NET-03", name, label, value, cfg, "Adapter error counter.", "Trend or repair the link.", [match.group(0)]))
        if not any_counter and re.search(r"\b0\b", body):
            issues.append(_g("NET-03", name, "errors", 0, G.PASS, "0", "No errors recorded.", "None."))
    if not any(i.grade in (G.LOW, G.MODERATE, G.CRITICAL) for i in issues):
        issues.append(_g("NET-03", "adapters", "errors", 0, G.PASS, "0", "All error counters are 0.", "None."))
    return finish("NET-03", issues)


def net_04(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "Hypervisor" not in text and "Min Buffers" not in text:
        return missing("NET-04", "virtual ethernet buffer output missing")
    issues = []
    for label in ("Hypervisor Receive Failures", "Hypervisor Send Failures"):
        match = re.search(rf"{label}:\s*([-\d,]+)", text)
        if match:
            value = num(match.group(1)) or 0
            issues.append(_counter("NET-04", "virtual ent", label, value, cfg, "Hypervisor buffer failure.", "Tune buffers.", [match.group(0)]))
    # Min / Max Allocated pairs on one line: Tiny 512 ... 612
    for line in text.splitlines():
        if re.search(r"\bTiny\b|\bSmall\b|\bMedium\b|\bLarge\b|\bHuge\b", line) and "Min" not in line and "Max" not in line:
            nums = [float(n) for n in re.findall(r"\d+", line)]
            if len(nums) >= 3 and nums[2] > nums[0]:
                issues.append(_g("NET-04", line.split()[0], "Max Allocated", nums[2], G.LOW, "> Min",
                                 "Pool grew past the minimum.", "Consider min = max."))
    if not any(i.grade in (G.LOW, G.MODERATE, G.CRITICAL) for i in issues):
        issues.append(_g("NET-04", "virtual ent", "buffers", "ok", G.PASS, "pass", "Buffers healthy.", "None."))
    return finish("NET-04", issues)


def net_05(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "failed" not in text.lower() and "netstat" not in text.lower() and "By size" not in text:
        return missing("NET-05", "netstat -m output missing")
    failed = delayed = 0.0
    found = False
    # ``By size  inuse  calls failed  delayed ...``: take the columns from the
    # header. Fixed positions read ``calls`` as failures (124118 on localhost).
    failed_at, delayed_at = 2, 3
    for line in text.splitlines():
        header = line.lower().split()
        if "failed" in header and "delayed" in header:
            offset = 1 if header[:2] == ["by", "size"] else 0
            failed_at, delayed_at = header.index("failed") - offset, header.index("delayed") - offset
            continue
        if re.match(r"\s*\d", line):
            nums = [float(n) for n in re.findall(r"\d+", line)]
            if len(nums) > max(failed_at, delayed_at):
                failed += nums[failed_at]
                delayed += nums[delayed_at]
                found = True
    if not found:
        failed = delayed = 0.0
    total = failed + delayed
    return finish("NET-05", [_counter("NET-05", "network", "failed + delayed", total, cfg,
                                     "Network memory allocation failures.", "Review thewall and sb_max.")])


def net_06(text: str, cfg: AssessmentConfig) -> CheckResult:
    sent = re.search(r"(\d+)\s+packets sent", text)
    retr = re.search(r"(\d+)\s+data packets .*retransmitted", text)
    if not sent or not retr:
        return missing("NET-06", "netstat -s TCP output missing")
    pct = int(retr.group(1)) / int(sent.group(1)) * 100
    mod_at = cfg.boundary("NET-06", "retransmit", "moderate", 1) or 1
    if pct == 0:
        grade, band = G.PASS, "0"
    elif pct >= mod_at:
        grade, band = G.MODERATE, f">= {mod_at:g} %"
    else:
        grade, band = G.LOW, f"> 0 - {mod_at:g} %"
    return finish("NET-06", [_g("NET-06", "TCP", "retransmit %", round(pct, 4), grade, band,
                                "TCP retransmissions.", "Check the path." if grade is not G.PASS else "None.")])


def net_07(text: str, cfg: AssessmentConfig) -> CheckResult:
    rows = _tunable_rows(text)
    if not rows and "tcp_sendspace" not in text:
        return missing("NET-07", "no -a / no -L output missing")
    values = {name: cur for name, cur, _d, _b, _r in rows}
    values.update({k: v for k, v in kv_numbers(text).items() if k in {"sb_max", "use_isno", "tcp_sendspace", "tcp_recvspace", "rfc1323", "udp_recvspace"}})
    profile = str(cfg.site.get("network_profile") or "LAN").upper()
    recommended = 1048576 if profile == "WAN" else 262144
    iface = [num(n) for n in re.findall(r"tcp_(?:send|recv)space\s+(\d+)", text)]
    effective = max(iface) if iface and values.get("use_isno", 1) == 1 else values.get("tcp_sendspace", 0)
    issues = []
    if effective and effective < recommended:
        issues.append(_g("NET-07", "tcp_sendspace", "effective", effective, G.LOW, f"< {recommended}",
                         "Below the profile buffer.", "Raise the buffer."))
    largest = max([effective or 0, values.get("tcp_recvspace", 0)] + iface)
    if "sb_max" in values and values["sb_max"] < 2 * largest:
        issues.append(_g("NET-07", "sb_max", "CUR", values["sb_max"], G.MODERATE, "< 2 x buffer",
                         "Socket buffer is capped by sb_max.", "Raise sb_max."))
    if values.get("use_isno") == 0:
        issues.append(_g("NET-07", "use_isno", "CUR", 0, G.LOW, "= 0", "Interface buffer values are ignored.", "Set use_isno = 1."))
    udp_rec = 655360 if cfg.site.get("udp_heavy") else 65536
    if cfg.site.get("udp_heavy") and values.get("udp_recvspace", udp_rec) < udp_rec:
        issues.append(_g("NET-07", "udp_recvspace", "CUR", values.get("udp_recvspace"), G.LOW, "below UDP profile",
                         "UDP buffers below the heavy-workload value.", "Raise udp_recvspace."))
    for name, cur, default, boot, restricted in rows:
        if restricted and cur != default:
            issues.append(_g("NET-07", name, "CUR", cur, G.MODERATE, "restricted", "Unsupported.", "Revert."))
        elif name not in {"tcp_sendspace", "tcp_recvspace", "sb_max", "rfc1323", "use_isno", "udp_recvspace", "udp_sendspace"} and cur != default:
            issues.append(_g("NET-07", name, "CUR", cur, G.LOW, "CUR != DEF", "Non-default tuning.", "Document or revert."))
        if cur != boot:
            issues.append(_g("NET-07", name, "BOOT", boot, G.LOW, "CUR != BOOT", "Changes at reboot.", "Persist it."))
    if not issues:
        issues.append(_g("NET-07", "no", "baseline", "ok", G.PASS, "pass", "Network tunables compliant.", "None."))
    return finish("NET-07", issues)


def net_08(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "nameserver" not in text and "default" not in text and "hosts" not in text:
        return missing("NET-08", "resolver output missing")
    names = len(re.findall(r"(?m)^\s*(?:/etc/resolv.conf:)?\s*nameserver\s+\S+", text))
    if names == 0:
        names = len(re.findall(r"nameserver\s+\S+", text))
    minimum = int(cfg.site.get("min_nameservers") or 2)
    issues = []
    if names >= minimum:
        issues.append(_g("NET-08", "DNS", "nameservers", names, G.PASS, f">= {minimum}", "Redundant DNS.", "None."))
    else:
        issues.append(_g("NET-08", "DNS", "nameservers", names, G.LOW, str(names), "DNS is not redundant.", "Add a nameserver."))
    routing = bool(re.search(r"Routing tables|Destination\s+Gateway|\bUG\b|netstat\s+-rn", text, re.I))
    if routing and not re.search(r"\bdefault\b", text):
        issues.append(_g("NET-08", "routing", "default route", "absent", G.MODERATE, "no default", "No connectivity outside the subnet.", "Add a default route."))
    elif routing:
        issues.append(_g("NET-08", "routing", "default route", "present", G.PASS, "present", "Default route present.", "None."))
    if re.search(r"hosts\s*=\s*bind", text, re.I):
        issues.append(_g("NET-08", "lookup", "hosts order", "bind first", G.LOW, "bind first", "Login delays when DNS is slow.", "Use local, bind."))
    return finish("NET-08", issues)


# ---------------------------------------------------------------------------
# Disk
# ---------------------------------------------------------------------------

def dsk_01(text: str, cfg: AssessmentConfig) -> CheckResult:
    rows = []
    for line in text.splitlines():
        # Stay on one lspv summary line. The next disk, or "PHYSICAL VOLUME"
        # from a detailed lspv, is not this disk's state.
        match = re.match(r"\s*(hdisk\S+)\s+(\S+)\s+(\S+)(?:\s+(\S+))?\s*$", line)
        if not match or match.group(3) in {"VOLUME", "IDENTIFIER", "PV"}:
            continue
        rows.append(match.groups())
    if not rows:
        return missing("DSK-01", "lspv output missing")
    pvids: dict[str, list[str]] = {}
    issues = []
    for disk, pvid, _vg, _state in rows:
        if pvid not in {"none", "None"}:
            pvids.setdefault(pvid, []).append(disk)
    for pvid, disks in pvids.items():
        if len(disks) > 1:
            issues.append(_g("DSK-01", ",".join(disks), "PVID", pvid, G.CRITICAL, "duplicate",
                             "Duplicate PVID.", "Resolve before any volume-group change."))
    for disk, _pvid, vg, state in rows:
        if vg in {"None", "none"} or not state or state in {"active", "None", "none"}:
            continue
        issues.append(_g("DSK-01", disk, "state", state, G.CRITICAL, "not active",
                         "Volume group missing a disk.", "Check paths."))
    if not issues:
        issues.append(_g("DSK-01", "pvs", "PVID", "unique", G.PASS, "unique", "PVIDs unique and VG disks active.", "None."))
    return finish("DSK-01", issues)


def dsk_02(text: str, cfg: AssessmentConfig) -> CheckResult:
    blocks = re.split(r"(?=VOLUME GROUP:)", text)
    blocks = [b for b in blocks if "TOTAL PPs" in b or "FREE PPs" in b]
    if not blocks:
        return missing("DSK-02", "lsvg output missing")
    issues = []
    for block in blocks:
        name = re.search(r"VOLUME GROUP:\s*(\S+)", block)
        vg = name.group(1) if name else "vg"
        total = num(re.search(r"TOTAL PPs:\s*(\d+)", block).group(1)) if re.search(r"TOTAL PPs:", block) else None
        free = num(re.search(r"FREE PPs:\s*(\d+)", block).group(1)) if re.search(r"FREE PPs:", block) else None
        stale = num(re.search(r"STALE PVs:\s*(\d+)", block).group(1)) if re.search(r"STALE PVs:", block) else 0
        stale_pp = num(re.search(r"STALE PPs:\s*(\d+)", block).group(1)) if re.search(r"STALE PPs:", block) else 0
        total_pv = num(re.search(r"TOTAL PVs:\s*(\d+)", block).group(1)) if re.search(r"TOTAL PVs:", block) else None
        active = num(re.search(r"ACTIVE PVs:\s*(\d+)", block).group(1)) if re.search(r"ACTIVE PVs:", block) else None
        if stale or stale_pp:
            issues.append(_g("DSK-02", vg, "stale", stale or stale_pp, G.CRITICAL, "> 0", "Mirror out of sync.", "syncvg."))
        if total_pv is not None and active is not None and active < total_pv:
            issues.append(_g("DSK-02", vg, "active PVs", f"{active:g}/{total_pv:g}", G.CRITICAL, "missing PV",
                             "Disk missing from the volume group.", "Check paths."))
        if total and free is not None:
            pct = free / total * 100
            grade = G.PASS if pct >= 5 else G.LOW
            issues.append(_g("DSK-02", vg, "free %", round(pct, 1), grade, ">= 5 %" if pct >= 5 else "< 5 %",
                             "Volume group free space.", "Add a disk." if grade is G.LOW else "None."))
    return finish("DSK-02", issues)


def dsk_03(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "LV STATE" not in text and "syncd" not in text and "stale" not in text:
        return missing("DSK-03", "lslv / lsvg -l output missing")
    issues = []
    for line in text.splitlines():
        # ``STALE PPs: 0`` is a counter, not an LV state. The state column is open/stale.
        if re.search(r"(?:open|closed)/stale", line, re.I):
            name = line.split()[0]
            issues.append(_g("DSK-03", name, "LV state", "stale", G.CRITICAL, "stale", "Mirror copy out of date.", "syncvg."))
        elif re.search(r"\bclosed/", line) and re.search(r"jfs2|jfs", line):
            issues.append(_g("DSK-03", line.split()[0], "LV state", "closed", G.LOW, "closed", "Filesystem offline.", "See OS-11."))
    if not issues:
        issues.append(_g("DSK-03", "lvs", "state", "syncd", G.PASS, "syncd", "Logical volumes are in sync.", "None."))
    return finish("DSK-03", issues)


def dsk_04(text: str, cfg: AssessmentConfig) -> CheckResult:
    states = re.findall(r"(hdisk\S+)\s+(active|missing|removed)", text, re.I)
    if not states:
        return missing("DSK-04", "lsvg -p output missing")
    issues = []
    for disk, state in states:
        if state.lower() in {"missing", "removed"}:
            issues.append(_g("DSK-04", disk, "PV state", state, G.CRITICAL, state, "Volume group running without a disk.", "Restore access."))
    if not issues:
        issues.append(_g("DSK-04", "pvs", "state", "active", G.PASS, "active", "Every PV is active.", "None."))
    return finish("DSK-04", issues)


def dsk_05(text: str, cfg: AssessmentConfig) -> CheckResult:
    paths = multipath_entries(text)
    empty = disks_with_no_paths(text)
    if not paths and not empty:
        return missing("DSK-05", "lspath output missing")
    by_disk: dict[str, list[tuple[str, str]]] = {}
    for state, disk, parent in paths:
        by_disk.setdefault(disk, []).append((state.lower(), parent))
    issues = []
    for disk, entries in by_disk.items():
        enabled = [(s, p) for s, p in entries if s == "enabled"]
        adapters = {p for _s, p in enabled}
        if any(s == "failed" for s, _p in entries):
            issues.append(_g("DSK-05", disk, "failed paths", "yes", G.LOW, "Failed", "Redundancy reduced.", "Check the fabric."))
        if any(s in {"missing", "defined"} for s, _p in entries):
            issues.append(_g("DSK-05", disk, "missing paths", "yes", G.LOW, "Missing", "Stale path definition.", "Remove it after confirmation."))
        if any(s == "disabled" for s, _p in entries):
            issues.append(_g("DSK-05", disk, "disabled paths", "yes", G.LOW, "Disabled", "Path disabled manually.", "Enable it."))
        if not enabled and not any(s in {"failed", "missing", "disabled"} for s, _p in entries):
            issues.append(_g("DSK-05", disk, "enabled paths", 0, G.CRITICAL, "0", "Disk unreachable.", "Check the SAN."))
        elif len(enabled) < 2 or len(adapters) < 2:
            if enabled and not any(i.object == disk and i.grade is G.LOW for i in issues):
                issues.append(_g("DSK-05", disk, "enabled paths", len(enabled), G.MODERATE, "single path",
                                 "No redundancy.", "Add a path."))
    for disk in empty:
        if disk not in by_disk:
            issues.append(_g("DSK-05", disk, "enabled paths", 0, G.CRITICAL, "0", "Disk unreachable.", "Check the SAN."))
    if not issues:
        issues.append(_g("DSK-05", "paths", "state", "enabled", G.PASS, "2+ adapters", "Paths are redundant.", "None."))
    return finish("DSK-05", issues)


def dsk_06(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "queue_depth" not in text and "algorithm" not in text and "reserve_policy" not in text:
        return missing("DSK-06", "hdisk attributes missing")
    issues = []
    shared = set(cfg.site.get("shared_disks") or [])
    # reserve is often a word
    reserve_word = re.search(r"reserve_policy\s+(\S+)", text)
    reserve_s = reserve_word.group(1) if reserve_word else ""
    algorithm = re.search(r"algorithm\s+(\S+)", text)
    algorithm_s = algorithm.group(1) if algorithm else ""
    hcheck = num(re.search(r"hcheck_interval\s+(\d+)", text).group(1)) if re.search(r"hcheck_interval", text) else None
    if shared and reserve_s and reserve_s != "no_reserve":
        issues.append(_g("DSK-06", "hdisk", "reserve_policy", reserve_s, G.LOW, "not no_reserve", "Shared disk is locked.", "Set no_reserve."))
    if hcheck == 0:
        issues.append(_g("DSK-06", "hdisk", "hcheck_interval", 0, G.LOW, "= 0", "Failed paths never recover.", "Set hcheck_interval."))
    if algorithm_s in {"fail_over", "load_balance", "round_robin"}:
        issues.append(_g("DSK-06", "hdisk", "algorithm", algorithm_s, G.LOW, algorithm_s, "Algorithm is not shortest_queue.", "Use shortest_queue."))
    if "Other FC SCSI" in text:
        issues.append(_g("DSK-06", "hdisk", "description", "generic", G.LOW, "generic disk", "No vendor ODM.", "Install the vendor driver."))
    if not issues:
        issues.append(_g("DSK-06", "hdisk", "attributes", "ok", G.PASS, "pass", "Disk attributes compliant.", "None."))
    return finish("DSK-06", issues)


def dsk_07(text: str, cfg: AssessmentConfig) -> CheckResult:
    windows = mpio_error_windows(text)
    if windows is None:
        return missing("DSK-07", "lsmpio output missing")
    if (windows["10"] or 0) > 0 or (windows["60"] or 0) > 0:
        grade, band = G.CRITICAL, "last hour"
    elif (windows["24"] or 0) > 0:
        grade, band = G.MODERATE, "last 24 hours"
    elif (windows["total"] or 0) > 0:
        grade, band = G.LOW, "total only"
    else:
        grade, band = G.PASS, "0"
    return finish("DSK-07", [_g("DSK-07", "fscsi", "errors", windows, grade, band, "MPIO errors.", "Investigate the fabric." if grade is not G.PASS else "None.")])


def dsk_08(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "num_cmd_elems" not in text and "dyntrk" not in text:
        return missing("DSK-08", "FC attribute output missing")
    issues = []
    if re.search(r"dyntrk\s+no", text, re.I):
        issues.append(_g("DSK-08", "fscsi", "dyntrk", "no", G.LOW, "= no", "AIX does not follow N_Port changes.", "Set dyntrk=yes."))
    xfer = re.search(r"max_xfer_size\s+(0x[0-9a-fA-F]+|\d+)", text)
    if xfer:
        raw = xfer.group(1)
        value = int(raw, 16) if raw.startswith("0x") else int(raw)
        if value < 0x100000:
            issues.append(_g("DSK-08", "fcs", "max_xfer_size", raw, G.LOW, "< 0x100000", "Below the adapter default.", "Restore 0x100000."))
    elems = num(re.search(r"num_cmd_elems\s+(\d+)", text).group(1)) if re.search(r"num_cmd_elems", text) else None
    active = num(re.search(r"active(?:\s+HWM)?\s+(\d+)", text, re.I).group(1)) if re.search(r"active(?:\s+HWM)?\s+(\d+)", text, re.I) else None
    pending = num(re.search(r"pending(?:\s+HWM)?\s+(\d+)", text, re.I).group(1)) if re.search(r"pending(?:\s+HWM)?\s+(\d+)", text, re.I) else None
    if elems and active is not None and pending is not None and (active + pending) > 0:
        margin = elems / (active + pending)
        mod_at = cfg.boundary("DSK-08", "command_margin", "moderate", 1.0) or 1.0
        if margin <= mod_at:
            grade, band = G.MODERATE, f"<= {mod_at:g}"
        elif margin <= 1.25:
            grade, band = G.LOW, "1.01 - 1.25"
        else:
            grade, band = G.PASS, "> 1.25"
        issues.append(_g("DSK-08", "fcs", "command margin", round(margin, 2), grade, band,
                         "FC command slots.", "Raise num_cmd_elems." if grade is not G.PASS else "None."))
    if not issues:
        issues.append(_g("DSK-08", "fcs", "attributes", "ok", G.PASS, "pass", "FC attributes compliant.", "None."))
    return finish("DSK-08", issues)


def dsk_09(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "fcs" not in text.lower() and "Command" not in text and "-1" not in text:
        return missing("DSK-09", "fcstat output missing")
    issues = []
    unsupported = False
    adapter = "fcs"
    # Whole lines only. Matching inside a line read ``global_blocked_io_count = 117``
    # from lvmo output as an FC "count" when that text landed in this section.
    for line in text.splitlines():
        header = re.search(r"STATISTICS REPORT:\s*(\S+)", line, re.I)
        if header:
            adapter = header.group(1)
            continue
        match = re.match(r"^\s*([A-Za-z][A-Za-z0-9 /-]{3,60}?)\s*[:=]\s*(-?\d[\d,]*)\s*$", line)
        if not match:
            continue
        label, raw = match.group(1).strip(), match.group(2)
        if raw in {"-1"}:
            unsupported = True
            continue
        if re.search(r"count|error|crc|fail|dump|loss|invalid|resource", label, re.I):
            value = num(raw)
            if value is not None:
                issues.append(_counter("DSK-09", adapter, label, value, cfg, "FC counter.", "Review the adapter.", [line.strip()]))
    if unsupported and not issues:
        issues.append(_g("DSK-09", "fcs", "counter", -1, G.INFO, "virtual adapter",
                         "The virtual FC client does not support this counter.", "Grade the VIOS physical port."))
    if not issues:
        issues.append(_g("DSK-09", "fcs", "counters", 0, G.PASS, "0", "FC counters are clear.", "None."))
    return finish("DSK-09", issues)


def dsk_10(text: str, cfg: AssessmentConfig) -> CheckResult:
    # condensed columns: %tm_act tps rps avgserv maxserv avgtime sqfull fail [timeouts]
    rows = iostat_rows(text)
    if not rows:
        return missing("DSK-10", "iostat output missing")
    # A leading since-boot report is marked and already omitted in the sample's numbered lines.
    ops = [r[2] for r in rows]
    serv = [r[3] for r in rows]
    avgtime = [r[5] for r in rows]
    serv_avg = sum(o * s for o, s in zip(ops, serv) if o > 0) / (sum(o for o in ops if o > 0) or 1)
    time_avg = sum(o * t for o, t in zip(ops, avgtime) if o > 0) / (sum(o for o in ops if o > 0) or 1)
    sq = mean(r[6] for r in rows)
    tm = mean(r[0] for r in rows)
    maxserv = max(r[4] for r in rows)
    fails = sum(r[7] for r in rows)
    mod_serv = cfg.boundary("DSK-10", "serv_ms", "moderate", 10) or 10
    crit_serv = cfg.boundary("DSK-10", "serv_ms", "critical", 20) or 20
    mod_sq = cfg.boundary("DSK-10", "sqfull", "moderate", 10) or 10
    crit_sq = cfg.boundary("DSK-10", "sqfull", "critical", 100) or 100
    issues = []
    if fails > 0:
        issues.append(_g("DSK-10", "hdisk", "failures", fails, G.CRITICAL, "> 0", "I/O errors.", "Check paths and the SAN."))
    if serv_avg >= crit_serv:
        issues.append(_g("DSK-10", "hdisk", "AVG serv ms", round(serv_avg, 2), G.CRITICAL, f">= {crit_serv:g}", "Very slow storage.", "Storage investigation."))
    elif serv_avg >= mod_serv:
        issues.append(_g("DSK-10", "hdisk", "AVG serv ms", round(serv_avg, 2), G.MODERATE, f">= {mod_serv:g}", "Slow storage.", "Check the array."))
    elif serv_avg < 1 and time_avg > 0.1:
        issues.append(_g("DSK-10", "hdisk", "avgtime ms", round(time_avg, 2), G.MODERATE, "queue-bound",
                         "Storage is fast and I/Os wait in AIX.", "Increase queue_depth."))
    else:
        issues.append(_g("DSK-10", "hdisk", "AVG serv ms", round(serv_avg, 2), G.PASS, "<= 10", "Service time is normal.", "None."))
    if sq >= crit_sq:
        issues.append(_g("DSK-10", "hdisk", "AVG sqfull", round(sq, 1), G.CRITICAL, f">= {crit_sq:g}", "queue_depth badly undersized.", "Increase queue_depth."))
    elif sq >= mod_sq:
        issues.append(_g("DSK-10", "hdisk", "AVG sqfull", round(sq, 1), G.MODERATE, f">= {mod_sq:g}", "queue_depth limiting.", "Review queue_depth."))
    if tm > 70:
        issues.append(_g("DSK-10", "hdisk", "AVG %tm_act", round(tm, 1), G.CRITICAL, "> 70", "Hot disk.", "Rebalance."))
    elif tm >= 50:
        issues.append(_g("DSK-10", "hdisk", "AVG %tm_act", round(tm, 1), G.MODERATE, "50 - 70", "Busy disk.", "Spread the load."))
    if maxserv >= 1000:
        issues.append(_g("DSK-10", "hdisk", "MAX serv ms", maxserv, G.CRITICAL, ">= 1000", "Seconds-long I/O.", "Engage the SAN team."))
    elif maxserv >= 100:
        issues.append(_g("DSK-10", "hdisk", "MAX serv ms", maxserv, G.MODERATE, "100 - 999", "Occasional slow I/Os.", "Correlate with storage events."))
    return finish("DSK-10", issues)


def dsk_11(text: str, cfg: AssessmentConfig) -> CheckResult:
    labels = (
        "pending disk I/Os blocked with no pbuf",
        "paging space I/Os blocked with no psbuf",
        "filesystem I/Os blocked with no fsbuf",
        "client filesystem I/Os blocked with no fsbuf",
        "external pager filesystem I/Os blocked with no fsbuf",
    )
    found = False
    issues = []
    for label in labels:
        match = re.search(rf"(\d+)\s+{re.escape(label)}", text)
        if match:
            found = True
            value = float(match.group(1))
            if "external pager" in label:
                cfg.scratch["dsk11_external_pager"] = value
            issues.append(_counter("DSK-11", "buffer", label, value, cfg, "Blocked I/O.", "Tune the matching buffer.", [match.group(0)]))
    if not found:
        return missing("DSK-11", "vmstat -v blocked I/O counters missing")
    return finish("DSK-11", issues)


def dsk_13(text: str, cfg: AssessmentConfig) -> CheckResult:
    rows = _tunable_rows(text)
    if not rows:
        return missing("DSK-13", "ioo output missing")
    blocked = cfg.scratch.get("dsk11_external_pager", 0)
    if re.search(r"external pager filesystem I/Os blocked with no fsbuf", text):
        blocked = num(re.search(r"(\d+)\s+external pager", text).group(1)) or 0
    recommended_j2 = 64 if blocked >= 1000 else 16
    issues = []
    for name, cur, default, boot, restricted in rows:
        if name == "j2_dynamicBufferPreallocation" and cur < recommended_j2:
            issues.append(_g("DSK-13", name, "CUR", cur, G.LOW, f"< {recommended_j2}",
                             "JFS2 preallocation below the recommendation.", "Raise it."))
        elif name == "j2_nBufferPerPagerDevice" and cur < 512:
            issues.append(_g("DSK-13", name, "CUR", cur, G.MODERATE, "< 512", "Restricted tunable below the recommendation.", "Confirm with IBM."))
        elif restricted and cur != default:
            issues.append(_g("DSK-13", name, "CUR", cur, G.MODERATE, "restricted", "Unsupported.", "Revert."))
        elif cur != default and name not in {"j2_dynamicBufferPreallocation", "numfsbufs", "pv_min_pbuf"}:
            issues.append(_g("DSK-13", name, "CUR", cur, G.LOW, "CUR != DEF", "Non-default tuning.", "Document or revert."))
        if cur != boot:
            issues.append(_g("DSK-13", name, "BOOT", boot, G.LOW, "CUR != BOOT", "Changes at reboot.", "Persist it."))
    if not issues:
        issues.append(_g("DSK-13", "ioo", "baseline", "ok", G.PASS, "pass", "I/O tunables compliant.", "None."))
    return finish("DSK-13", issues)


def dsk_16(text: str, cfg: AssessmentConfig) -> CheckResult:
    if not re.search(r"pervg_blocked_io_count\s*=\s*(\d+)", text):
        return missing("DSK-16", "lvmo output missing")
    # One lvmo block per volume group. Grade every VG, not only the first.
    issues = []
    for block in re.split(r"(?m)^(?=\s*vgname\s*=)", text):
        match = re.search(r"pervg_blocked_io_count\s*=\s*(\d+)", block)
        if not match:
            continue
        vg = re.search(r"vgname\s*=\s*(\S+)", block)
        issues.append(_counter("DSK-16", vg.group(1) if vg else "vg", "pervg_blocked_io_count",
                               float(match.group(1)), cfg, "pbuf blocking.", "Raise pv_pbuf_count."))
    return finish("DSK-16", issues)


def dsk_18(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "hdiskpower" not in text and "powermt" not in text.lower() and "Pseudo name" not in text:
        return missing("DSK-18", "powermt output missing")
    issues = []
    alive = len(re.findall(r"\balive\b", text))
    # The pseudo device line also says alive. Path lines are the indented ones.
    path_alive = len(re.findall(r"active\s+alive", text))
    adapters = set(re.findall(r"fscsi\d+", text))
    if re.search(r"\bdead\b", text):
        issues.append(_g("DSK-18", "hdiskpower", "path state", "dead", G.MODERATE, "dead",
                         "Redundancy reduced.", "Restore the path."))
    for match in re.finditer(r"Errors\s+(\d+)|(\d+)\s*$", text):
        pass
    errors = [int(n) for n in re.findall(r"alive\s+\d+\s+(\d+)", text)]
    errors += [int(n) for n in re.findall(r"dead\s+\d+\s+(\d+)", text)]
    for value in errors:
        issues.append(_counter("DSK-18", "path", "Errors", value, cfg, "PowerPath path errors.", "Check the fabric."))
    if path_alive >= 2 and len(adapters) >= 2 and not any(i.grade in (G.LOW, G.MODERATE, G.CRITICAL) for i in issues):
        issues.append(_g("DSK-18", "hdiskpower", "paths", path_alive, G.PASS, "redundant", "PowerPath paths are redundant.", "None."))
    elif path_alive == 0 and "dead" in text and not issues:
        issues.append(_g("DSK-18", "hdiskpower", "paths", 0, G.CRITICAL, "dead device", "Device unreachable.", "Check the SAN."))
    return finish("DSK-18", issues or [_g("DSK-18", "hdiskpower", "paths", alive, G.PASS, "pass", "PowerPath healthy.", "None.")])


# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------

def _attrs(text: str) -> dict[str, str]:
    return {k: v for k, v in re.findall(r"([A-Za-z_][A-Za-z0-9_]*)=(\S+)", text)}


def sec_01(text: str, cfg: AssessmentConfig) -> CheckResult:
    attrs = _attrs(text)
    if "minlen" not in attrs:
        return missing("SEC-01", "lssec default stanza missing")
    profile = str(cfg.site.get("security_profile") or "IBM").upper()
    minlen_crit = cfg.boundary("SEC-01", "minlen", "critical", 8) or 8
    issues = []
    minlen = num(attrs.get("minlen")) or 0
    if minlen < minlen_crit:
        issues.append(_g("SEC-01", "default", "minlen", minlen, G.CRITICAL, f"< {minlen_crit:g}",
                         "Passwords can be shorter than 8 characters.", "Set minlen=8."))
    elif profile == "PCI" and minlen < 12:
        issues.append(_g("SEC-01", "default", "minlen", minlen, G.MODERATE, "PCI < 12", "Below PCI DSS 4.0.1.", "Set minlen=12."))
    if num(attrs.get("maxage")) == 0:
        issues.append(_g("SEC-01", "default", "maxage", 0, G.MODERATE, "= 0", "Passwords never expire.", "Set maxage."))
    if num(attrs.get("loginretries")) == 0:
        issues.append(_g("SEC-01", "default", "loginretries", 0, G.MODERATE, "= 0", "Accounts are never locked.", "Set loginretries=3."))
        cfg.scratch["loginretries"] = 0
    for name, minimum, sense in (("minalpha", 2, "ge"), ("minother", 2, "ge"), ("mindiff", 4, "ge"), ("histsize", 4 if profile == "PCI" else 20, "ge"), ("pwdwarntime", 5, "ge")):
        value = num(attrs.get(name))
        if value is None:
            continue
        if value < minimum:
            issues.append(_g("SEC-01", "default", name, value, G.LOW, f"< {minimum}", "Weaker than the baseline.", "Align the attribute."))
    if "maxrepeats" in attrs and (num(attrs["maxrepeats"]) or 0) > 2:
        issues.append(_g("SEC-01", "default", "maxrepeats", attrs["maxrepeats"], G.LOW, "> 2", "Too many repeated characters.", "Set maxrepeats=2."))
    if not issues:
        issues.append(_g("SEC-01", "default", "policy", profile, G.PASS, "compliant", "Password policy meets the profile.", "None."))
    return finish("SEC-01", issues)


def sec_02(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "id=" not in text and "PermitRootLogin" not in text:
        return missing("SEC-02", "user security output missing")
    issues = []
    for line in text.splitlines():
        match = re.match(r"\s*(\S+)\s+id=(\d+)", line)
        if match and match.group(1) != "root" and match.group(2) == "0":
            issues.append(_g("SEC-02", match.group(1), "id", 0, G.CRITICAL, "id=0", "Hidden superuser.", "Remove or renumber it."))
        if line.strip().startswith("root") and re.search(r"rlogin=true", line):
            issues.append(_g("SEC-02", "root", "rlogin", "true", G.MODERATE, "rlogin=true", "Direct remote root login.", "Set rlogin=false."))
        if re.search(r"sugroups=ALL", line):
            issues.append(_g("SEC-02", "root", "sugroups", "ALL", G.LOW, "ALL", "Any user may try su to root.", "Restrict sugroups."))
    if re.search(r"PermitRootLogin\s+yes", text, re.I):
        issues.append(_g("SEC-02", "sshd", "PermitRootLogin", "yes", G.MODERATE, "yes", "Direct remote root login.", "Set PermitRootLogin no."))
    if not issues:
        issues.append(_g("SEC-02", "users", "access", "ok", G.PASS, "pass", "Root access is restricted.", "None."))
    return finish("SEC-02", issues)


def sec_03(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "pwd_algorithm" not in text and "logindisable" not in text:
        return missing("SEC-03", "login.cfg output missing")
    issues = []
    algo = re.search(r"pwd_algorithm=(\S+)", text)
    if algo and algo.group(1) in {"", "crypt"}:
        issues.append(_g("SEC-03", "usw", "pwd_algorithm", algo.group(1) or "empty", G.MODERATE, "crypt",
                         "Legacy crypt hash.", "Set ssha256 or ssha512."))
    retries = cfg.scratch.get("loginretries")
    if retries is None:
        found = re.search(r"loginretries=(\d+)", text)
        retries = int(found.group(1)) if found else None
    disable = num(re.search(r"logindisable=(\d+)", text).group(1)) if re.search(r"logindisable=", text) else None
    if disable == 0 and retries == 0:
        issues.append(_g("SEC-03", "default", "logindisable", 0, G.MODERATE, "no lockout",
                         "Unlimited password attempts.", "Set loginretries and logindisable."))
    elif any(num(re.search(rf"{name}=(\d+)", text).group(1)) == 0 for name in ("logindisable", "logininterval", "loginreenable", "logindelay") if re.search(rf"{name}=", text)):
        issues.append(_g("SEC-03", "default", "login control", 0, G.LOW, "= 0", "No port-level lockout.", "Set the login controls."))
    if not issues:
        issues.append(_g("SEC-03", "login", "controls", "ok", G.PASS, "pass", "Hashing and login controls are set.", "None."))
    return finish("SEC-03", issues)


def sec_05(text: str, cfg: AssessmentConfig) -> CheckResult:
    if blankish(text):
        return finish("SEC-05", [_g("SEC-05", "inetd", "services", "none", G.PASS, "none active", "Clear-text services are off.", "None.")])
    active = [name for name in ("telnet", "login", "shell", "exec", "tftp", "ftp") if re.search(rf"(?m)^\s*{name}\s+", text)]
    if not active:
        return finish("SEC-05", [_g("SEC-05", "inetd", "services", "none", G.PASS, "none active", "Clear-text services are off.", "None.")])
    return finish("SEC-05", [_g("SEC-05", "inetd", "services", ",".join(active), G.MODERATE, "active",
                               "Clear-text service is active.", "Disable it and use SSH.")])


def sec_09(text: str, cfg: AssessmentConfig) -> CheckResult:
    active = "\n".join(line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#"))
    if "umask" not in active and "PATH" not in active and "TMOUT" not in text:
        return missing("SEC-09", "environment output missing")
    issues = []
    umask = re.search(r"umask=(\d+)", active)
    if umask:
        value = umask.group(1).zfill(3)
        if value in {"000", "002"}:
            issues.append(_g("SEC-09", "root", "umask", value, G.MODERATE, value, "New files are writable by others.", "Set 027."))
        elif value == "022":
            issues.append(_g("SEC-09", "root", "umask", value, G.LOW, "022", "New files are world-readable.", "Consider 027."))
    path = re.search(r"PATH=([^\n]+)", active)
    if path and "." in path.group(1).split(":"):
        issues.append(_g("SEC-09", "root", "PATH", ".", G.MODERATE, "contains .", "Current directory is on PATH.", "Remove '.' ."))
    profile = str(cfg.site.get("security_profile") or "IBM").upper()
    if "TMOUT" not in active or re.search(r"no TMOUT", text, re.I):
        grade = G.MODERATE if profile == "PCI" else G.LOW
        issues.append(_g("SEC-09", "root", "TMOUT", "unset", grade, "not set", "Idle shells stay open.", "Set TMOUT."))
    if not issues:
        issues.append(_g("SEC-09", "root", "environment", "ok", G.PASS, "pass", "Environment is hardened.", "None."))
    return finish("SEC-09", issues)


_HARDENED = {
    "bcastping": "0",
    "clean_partial_conns": "1",
    "ipignoreredirects": "1",
    "ipsendredirects": "0",
    "ipsrcrouteforward": "0",
    "ipsrcrouterecv": "0",
    "ipsrcroutesend": "0",
    "nonlocsrcroute": "0",
    "tcp_tcpsecure": "7",
    "directed_broadcast": "0",
}


def sec_10(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "ipforwarding" not in text and "=" not in text:
        return missing("SEC-10", "network option output missing")
    issues = []
    forwarding = re.search(r"ipforwarding\s*=\s*(\d+)", text)
    if forwarding and forwarding.group(1) == "1" and not cfg.site.get("host_is_router"):
        issues.append(_g("SEC-10", "no", "ipforwarding", 1, G.MODERATE, "= 1", "Host routes between networks.", "Set ipforwarding=0."))
    for name, want in _HARDENED.items():
        match = re.search(rf"{name}\s*=\s*(\d+)", text)
        if match and match.group(1) != want:
            issues.append(_g("SEC-10", "no", name, match.group(1), G.LOW, f"!= {want}", "Not at the hardened value.", "Apply the hardened value."))
    if not issues:
        issues.append(_g("SEC-10", "no", "hardening", "ok", G.PASS, "pass", "Network options are hardened.", "None."))
    return finish("SEC-10", issues)


def sec_12(text: str, cfg: AssessmentConfig) -> CheckResult:
    has_policy = bool(re.search(r"auditing\s+(on|off)|\*\.|auth\.", text, re.I))
    if not has_policy and "syslogd" not in text:
        return missing("SEC-12", "audit / syslog output missing")
    issues = []
    if re.search(r"auditing off", text, re.I) and cfg.site.get("regulated_system"):
        issues.append(_g("SEC-12", "audit", "state", "off", G.MODERATE, "regulated system",
                         "No audit trail on a regulated system.", "Start auditing."))
    if re.search(r"(?m)^\s*aso\.\*", text) and not re.search(r"auth\.|\*\.info", text):
        issues.append(_g("SEC-12", "syslog", "auth", "missing", G.MODERATE, "no auth logging",
                         "Logins are not logged.", "Add an auth.info rule."))
    syslogd = re.search(r"syslogd\s+\S+\s+\S+\s+(\S+)|syslogd\s+(\S+)\s*$", text, re.M)
    if syslogd and "inoperative" in (syslogd.group(1) or syslogd.group(2) or ""):
        issues.append(_g("SEC-12", "syslogd", "status", "inoperative", G.MODERATE, "not active",
                         "No system logging.", "startsrc -s syslogd."))
    # lssrc alone does not prove the logging policy. Leave the check uncollected
    # until syslog.conf or the audit state is in the capture.
    if not has_policy:
        return missing("SEC-12", "syslog.conf / audit state not in this collection")
    if not issues:
        issues.append(_g("SEC-12", "audit", "state", "ok", G.PASS, "pass", "Logging covers authentication.", "None."))
    return finish("SEC-12", issues)


def sec_14(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "cron.allow" not in text and "at.allow" not in text:
        return missing("SEC-14", "cron.allow check missing")
    if re.search(r"cron\.allow: No such file|cron\.allow absent", text, re.I):
        return finish("SEC-14", [_g("SEC-14", "cron", "cron.allow", "absent", G.LOW, "absent",
                                   "Any user may schedule jobs.", "Create cron.allow and at.allow.")])
    return finish("SEC-14", [_g("SEC-14", "cron", "allow files", "present", G.PASS, "present", "cron and at are restricted.", "None.")])


# ---------------------------------------------------------------------------
# VIOS
# ---------------------------------------------------------------------------

def vio_01(text: str, cfg: AssessmentConfig) -> CheckResult:
    match = re.search(r"(\d+\.\d+\.\d+(?:\.\d+)?)", text)
    if not match:
        return missing("VIO-01", "ioslevel output missing")
    version = match.group(1)
    major = int(version.split(".")[0])
    when = cfg.assessed_on or date.today()
    end = cfg.vios_end(version)
    issues = []
    if end is not None and when > end:
        issues.append(_g("VIO-01", "VIOS", "support", version, G.CRITICAL, f"past {end.isoformat()}",
                         "IBM no longer ships fixes for this VIOS release.", "Upgrade to VIOS 4.1."))
    if major < 4:
        issues.append(_g("VIO-01", "VIOS", "version", version, G.MODERATE, "< 4",
                         "Below the recommended VIOS 4 release.", "Plan the upgrade."))
    if not issues:
        issues.append(_g("VIO-01", "VIOS", "version", version, G.PASS, "supported", "VIOS level is supported.", "None."))
    return finish("VIO-01", issues)


def vio_03(text: str, cfg: AssessmentConfig) -> CheckResult:
    if "rules" not in text and "min_buf" not in text:
        return missing("VIO-03", "rules output missing")
    diffs = re.findall(r"(\S+)\s+(\d+)\s+\|\s+(\d+)", text)
    if not diffs:
        return finish("VIO-03", [_g("VIO-03", "rules", "diff", "empty", G.PASS, "no diff",
                                   "Deployed rules match IBM defaults.", "None.")])
    issues = []
    for name, deployed, default in diffs:
        attr = name.split(":")[-1]
        issues.append(_g("VIO-03", attr, "deployed", f"{deployed} != {default}", G.LOW, "!= default",
                         "Device value differs from the IBM default rule.", "Deploy the rules or record the exception."))
    return finish("VIO-03", issues)


def _paired(check: str, text: str, cfg: AssessmentConfig) -> str | CheckResult:
    """Pair checks read both VIOS. No linked partner is Not collected."""
    partner = (cfg.partner_text or "").strip()
    if check in PAIR_CHECKS and not partner:
        return missing(check, "no VIOS partner linked")
    return f"{text or ''}\n{partner}".strip()


def vio_05(text: str, cfg: AssessmentConfig) -> CheckResult:
    paired = _paired("VIO-05", text, cfg)
    if isinstance(paired, CheckResult):
        return paired
    text = paired
    if "vtscsi" not in text and "vhost" not in text and "Backing device" not in text:
        return missing("VIO-05", "vSCSI mapping output missing")
    issues = []
    statuses = re.findall(r"Status\s+(\S+)", text)
    if any(state.lower() != "available" for state in statuses):
        issues.append(_g("VIO-05", "vscsi", "status", "not available", G.CRITICAL, "not Available",
                         "Client lost this disk.", "Check the backing device."))
    if re.search(r"0x0{8}", text):
        issues.append(_g("VIO-05", "vhost", "client", "unused", G.LOW, "partition 0", "Unused mapping.", "Clean it up."))
    if not issues:
        issues.append(_g("VIO-05", "vscsi", "mapping", "available", G.PASS, "Available", "vSCSI mappings are available.", "None."))
    return finish("VIO-05", issues)


def vio_06(text: str, cfg: AssessmentConfig) -> CheckResult:
    paired = _paired("VIO-06", text, cfg)
    if isinstance(paired, CheckResult):
        return paired
    text = paired
    if "vfchost" not in text and "LOGGED_IN" not in text and "aports" not in text:
        return missing("VIO-06", "NPIV output missing")
    issues = []
    if re.search(r"NOT_LOGGED_IN", text):
        issues.append(_g("VIO-06", "vfchost", "status", "NOT_LOGGED_IN", G.CRITICAL, "not logged in",
                         "Client lost SAN access.", "Check zoning."))
    if re.search(r"fabric\s+0\b", text):
        issues.append(_g("VIO-06", "fcs", "fabric", 0, G.MODERATE, "fabric 0", "Port is not on an NPIV fabric.", "Check the switch."))
    # sample: fabric tports aports ... the number 58 sits before 2048
    aport_match = re.search(r"\b1\s+\d+\s+(\d+)\s+\d+", text)
    aport = int(aport_match.group(1)) if aport_match else None
    if aport == 0:
        issues.append(_g("VIO-06", "fcs", "aports", 0, G.MODERATE, "0", "No free NPIV ports.", "Rebalance clients."))
    if not issues:
        issues.append(_g("VIO-06", "npiv", "state", "logged in", G.PASS, "pass", "NPIV clients are logged in.", "None."))
    return finish("VIO-06", issues)


def vio_07(text: str, cfg: AssessmentConfig) -> CheckResult:
    paired = _paired("VIO-07", text, cfg)
    if isinstance(paired, CheckResult):
        return paired
    blob = paired
    states = re.findall(r"State:\s*(\S+)", blob)
    if not states:
        return missing("VIO-07", "SEA state missing")
    issues = []
    for state in states:
        if state.upper() in {"LIMBO", "INIT"}:
            issues.append(_g("VIO-07", "SEA", "state", state, G.CRITICAL, state, "SEA is not bridging.", "Repair the physical port before restarting it."))
        elif state.upper() in {"PRIMARY", "BACKUP", "PRIMARY_SH", "BACKUP_SH"}:
            issues.append(_g("VIO-07", "SEA", "state", state, G.PASS, state, "SEA is bridging.", "None."))
        else:
            issues.append(_g("VIO-07", "SEA", "state", state, G.MODERATE, state, "Unexpected SEA state.", "Check the partner VIOS."))
    return finish("VIO-07", issues)


def vio_09(text: str, cfg: AssessmentConfig) -> CheckResult:
    paired = _paired("VIO-09", text, cfg)
    if isinstance(paired, CheckResult):
        return paired
    text = paired
    physical = re.search(r"VIOS\s+lsattr[\s\S]*?num_cmd_elems\s+(\d+)\s+max_xfer_size\s+(0x[0-9a-fA-F]+)", text)
    clients = re.findall(r"Client\s+\S+\s+lsattr[\s\S]*?num_cmd_elems\s+(\d+)\s+max_xfer_size\s+(0x[0-9a-fA-F]+)", text)
    if not physical and "num_cmd_elems" not in text:
        return missing("VIO-09", "NPIV client load output missing")
    if not physical:
        elems = [int(n) for n in re.findall(r"num_cmd_elems\s+(\d+)", text)]
        if len(elems) < 2:
            return missing("VIO-09", "physical and client num_cmd_elems missing")
        phys, rest = elems[0], elems[1:]
        phys_xfer = 0x100000
        client_xfers = [0x100000] * len(rest)
    else:
        phys = int(physical.group(1))
        phys_xfer = int(physical.group(2), 16)
        rest = [int(c[0]) for c in clients]
        client_xfers = [int(c[1], 16) for c in clients]
    load = (sum(rest) / phys * 100) if phys else 0
    mod_at = cfg.boundary("VIO-09", "client_load", "moderate", 100) or 100
    issues = []
    if load >= mod_at:
        issues.append(_g("VIO-09", "fcs", "client load %", round(load, 1), G.LOW, f"> {mod_at:g} %",
                         "Clients can queue more than the physical port accepts.", "Raise the physical num_cmd_elems or move clients."))
    if phys < 2048:
        issues.append(_g("VIO-09", "fcs", "num_cmd_elems", phys, G.LOW, "< 2048", "Below IBM guidance.", "Raise num_cmd_elems."))
    if client_xfers and phys_xfer < max(client_xfers):
        issues.append(_g("VIO-09", "fcs", "max_xfer_size", hex(phys_xfer), G.MODERATE, "< client",
                         "A client asks for a larger transfer than the physical port.", "Raise the VIOS transfer size."))
    if not issues:
        issues.append(_g("VIO-09", "fcs", "client load %", round(load, 1), G.PASS, "<= 100 %", "Physical port covers its clients.", "None."))
    return finish("VIO-09", issues)


def vio_10(text: str, cfg: AssessmentConfig) -> CheckResult:
    paired = _paired("VIO-10", text, cfg)
    if isinstance(paired, CheckResult):
        return paired
    text = paired
    if "Link Status" not in text and "real_adapter" not in text:
        return missing("VIO-10", "SEA physical link output missing")
    if re.search(r"Link Status:\s*Down", text, re.I):
        return finish("VIO-10", [_g("VIO-10", "SEA", "link", "Down", G.MODERATE, "Down",
                                   "SEA has lost its physical path.", "Check the cable and the switch port.")])
    return finish("VIO-10", [_g("VIO-10", "SEA", "link", "Up", G.PASS, "Up", "SEA physical port is up.", "None.")])


def vio_11(text: str, cfg: AssessmentConfig) -> CheckResult:
    paired = _paired("VIO-11", text, cfg)
    if isinstance(paired, CheckResult):
        return paired
    text = paired
    values = [float(n) for n in re.findall(r"CRC Errors:\s*(\d+)", text)]
    if not values:
        return missing("VIO-11", "SEA CRC counter missing")
    return finish("VIO-11", [_counter("VIO-11", "SEA", "CRC Errors", value, cfg,
                                     "CRC errors on the SEA physical port.", "Check the cable or SFP.") for value in values])


def vio_12(text: str, cfg: AssessmentConfig) -> CheckResult:
    paired = _paired("VIO-12", text, cfg)
    if isinstance(paired, CheckResult):
        return paired
    text = paired
    drops = [int(n) for n in re.findall(r"Packets Dropped:\s*(\d+)", text)]
    if not drops:
        return missing("VIO-12", "SEA drop counters missing")
    issues = [_counter("VIO-12", "SEA", "Packets Dropped", float(value), cfg, "SEA dropped packets.", "Check VIOS CPU and buffers.") for value in drops]
    return finish("VIO-12", issues)


HANDLERS = {
    "OS-01": os_01, "OS-02": os_02, "OS-03": os_03, "OS-04": os_04, "OS-05": os_05,
    "OS-06": os_06, "OS-07": os_07, "OS-08": os_08, "OS-09": os_09, "OS-10": os_10,
    "OS-11": os_11, "OS-12": os_12, "OS-14": os_14,
    "CPU-01": cpu_01, "CPU-02": cpu_02, "CPU-03": cpu_03, "CPU-04": cpu_04, "CPU-05": cpu_05,
    "CPU-06": cpu_06, "CPU-07": cpu_07, "CPU-08": cpu_08, "CPU-09": cpu_09, "CPU-10": cpu_10, "CPU-11": cpu_11,
    "MEM-01": mem_01, "MEM-02": mem_02, "MEM-03": mem_03, "MEM-04": mem_04, "MEM-05": mem_05,
    "MEM-06": mem_06, "MEM-07": mem_07, "MEM-08": mem_08, "MEM-09": mem_09, "MEM-10": mem_10, "MEM-11": mem_11,
    "NET-01": net_01, "NET-02": net_02, "NET-03": net_03, "NET-04": net_04, "NET-05": net_05,
    "NET-06": net_06, "NET-07": net_07, "NET-08": net_08,
    "DSK-01": dsk_01, "DSK-02": dsk_02, "DSK-03": dsk_03, "DSK-04": dsk_04, "DSK-05": dsk_05,
    "DSK-06": dsk_06, "DSK-07": dsk_07, "DSK-08": dsk_08, "DSK-09": dsk_09, "DSK-10": dsk_10,
    "DSK-11": dsk_11, "DSK-13": dsk_13, "DSK-16": dsk_16, "DSK-18": dsk_18,
    "SEC-01": sec_01, "SEC-02": sec_02, "SEC-03": sec_03, "SEC-05": sec_05, "SEC-09": sec_09,
    "SEC-10": sec_10, "SEC-12": sec_12, "SEC-14": sec_14,
    "VIO-01": vio_01, "VIO-03": vio_03, "VIO-05": vio_05, "VIO-06": vio_06, "VIO-07": vio_07,
    "VIO-09": vio_09, "VIO-10": vio_10, "VIO-11": vio_11, "VIO-12": vio_12,
}

#!/usr/bin/env python3
"""Grade an Android serial/kernel log by boot milestones (never by a boolean "boots").

  grade-boot-log.py SERIAL_LOG --scenario NAME [--system-dev vdc] [--system-uuid UUID]
                    [--experience-build EXP...] [--selinux-mode permissive|enforcing]
                    [--stop-reason TEXT] [--emulation TEXT] [--json FILE] [--md FILE]

Milestones, each backed by the first matching log line (quoted in the report):
  M1 kernel banner                       M5 apexd activated its APEX modules
  M2 init first stage                    M6 init started servicemanager
  M3 init second stage, running from     M7 init started zygote
     the system image under test         M8 init ran its sys.boot_completed=1 actions
  M4 SELinux policy loaded

A line counts only when the message starts right after the kernel timestamp with the tag
of the program that emits it ("init: starting service 'zygote'", not the same words quoted
inside another message or on the kernel command line). M6 and M7 are init's "starting
service" lines: they show that init launched the service, not that it stayed up, so the
number of starts and of exits/kills is reported next to them. M8 is init's own
"processing action (sys.boot_completed=1)" line.

"Highest milestone" is the highest one reached with every lower one reached too. M3
needs two things: the second-stage line and proof that the root filesystem is the image
under test (the kernel's mount line for --system-dev, whose ext4 UUID must equal
--system-uuid when given; "--system-dev auto" takes the device from init's own
"__mount(source=/dev/block/X,target=/system" line). The log also gets scanned for the
lines that explain why a run stopped (init fatal errors, SELinux, linker, VINTF, kernel
panic, reboot), and "avc: denied" lines are counted. With SELinux permissive the denials
are only logged; milestones reached that way do not show the policy works when enforcing.

An emulated run that reaches a milestone shows that this stage works in this virtual
machine with this vendor; it says nothing about any physical device.
"""
import argparse
import json
import re
import sys

# What a log line starts with: an optional shell prompt (the serial console doubles as a
# shell), then one or more [bracketed] fields (timestamp, optional task id).
PREFIX = r"^(?:console:\S* [#$] )?(?:\[[^\]]*\]\s*)+"
BOOT_COMPLETED = PREFIX + r"init: processing action \((?:[^)]*&& )?sys\.boot_completed=1(?: &&[^)]*)?\)"

MILESTONES = [
    ("M1", "kernel banner", [r"Linux version \d+\.\d+"]),
    ("M2", "init first stage", [r"init: init first stage started"]),
    ("M3", "init second stage, running from this scenario's system image", [r"init: init second stage started"]),
    ("M4", "SELinux policy loaded", [r"audit: type=1403 .*policy loaded", r"SELinux: +policy capability ",
                                     r"selinux: SELinux: Loaded policy"]),
    ("M5", "apexd activated", [r"apexd: Bootstrapping done", r"apexd: Activated [1-9]\d* packages",
                               r"init: Wait for property 'apexd\.status=activated' took",
                               r"init: processing action \(apexd\.status=(activated|ready)",
                               r"apexd: Marking APEXd as (activated|ready)"]),
    ("M6", "init started servicemanager", [r"init: starting service 'servicemanager'"]),
    ("M7", "init started zygote (says nothing about zygote staying up)",
     [r"init: starting service 'zygote(64|_secondary)?'"]),
    ("M8", "sys.boot_completed=1 (init ran its boot-completed actions)", [BOOT_COMPLETED[len(PREFIX):]]),
]
MILESTONES = [(mid, title, [re.compile(PREFIX + p) for p in patterns]) for mid, title, patterns in MILESTONES]

SERVICE_START = re.compile(PREFIX + r"init: starting service '([^']+)'")
SERVICE_END = re.compile(PREFIX + r"init: Service '([^']+)' \(pid \d+\) (exited with status \d+|received signal \d+|received SIG\w+)")
SYSTEM_MOUNT = re.compile(PREFIX + r"init: \[libfs_mgr\]\s*__mount\(source=/dev/block/([^,\s]+),target=/system,type=\w+\)=0")
AVC = re.compile(r"avc:\s+denied\s+\{([^}]*)\}.*?scontext=u:r:([^:\s]+):")
CMDLINE = re.compile(PREFIX + r"Kernel command line: (.*)")

DECISIVE = [
    r"Kernel panic.*",
    r"init: .*(InitFatalReboot|Reboot start|reboot_on_failure|Failed to mount|Failed to load|Failed to compile|"
    r"Security failure|Encryption failed|call failed|critical process|exited \d+ times|Unable to move mount|"
    r"Switching root|updatable process).*",
    r"init: Command '(exec_start|mount_all|exec) .*' .* failed.*",
    r"init: Service '.*' \(pid \d+\) (exited with status [1-9]\d*|received signal \d+).*",
    r"reboot: .*", r"DEBUG: Abort message: .*", r"vdc: .*[Ff]ailed.*", r".*CANNOT LINK EXECUTABLE.*", r"linker: .*",
    r".*VINTF.*(incompatible|[Ee]rror|[Ff]ail).*", r".*secilc.*([Ee]rror|[Ff]ail).*", r"apexd: .*([Ff]ailed|error).*",
    r"VFS: (Cannot|Unable) .*", r".*Attempted to kill init.*", r"SELinux: .*(failed|error).*",
]

SKIP_FOR_STOP = re.compile(r"Could not find '(aidl|hidl)/|Unable to open /lib/modules|Failed to read vbmeta|"
                           r"could not find|took \d+ms and failed: (service|.*No such file)|Unable to read config file|"
                           r"Unable to write to file|Unable to set property|Could not load single persistent|"
                           r"Cannot expand path|Unable to open /dev/|Failed to (write|open) .*/(proc|sys|dev)/")


def clean(line):
    return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", line.rstrip("\r\n"))[:400]


def service_stats(lines):
    """{service: {'starts': n, 'ends': n, 'last_end': text}} from init's own lines."""
    stats = {}
    for line in lines:
        m = SERVICE_START.search(line)
        if m:
            stats.setdefault(m.group(1), {"starts": 0, "ends": 0, "last_end": None})["starts"] += 1
            continue
        m = SERVICE_END.search(line)
        if m:
            st = stats.setdefault(m.group(1), {"starts": 0, "ends": 0, "last_end": None})
            st["ends"] += 1
            st["last_end"] = m.group(2)
    return stats


def selinux_stats(lines, mode=None):
    """Count 'avc: denied' lines; the mode comes from --selinux-mode or the kernel command line."""
    source = "--selinux-mode" if mode else None
    if not mode:
        for line in lines:
            m = CMDLINE.search(line)
            if m:
                arg = re.search(r"(?:^|\s)androidboot\.selinux=(\w+)", m.group(1))
                if arg:
                    mode, source = arg.group(1), "androidboot.selinux on the logged kernel command line"
                break
    domains, total, permissive, first = {}, 0, 0, None
    for n, line in enumerate(lines, 1):
        m = AVC.search(line)
        if not m:
            continue
        total += 1
        permissive += "permissive=1" in line
        domains[m.group(2)] = domains.get(m.group(2), 0) + 1
        if first is None:
            first = {"line": n, "text": clean(line)}
    return {"mode": mode or "not stated", "mode_from": source, "avc_denied": total, "avc_denied_permissive": permissive,
            "domains": dict(sorted(domains.items(), key=lambda kv: (-kv[1], kv[0]))), "first_denial": first}


def grade(lines, system_dev=None, system_uuid=None, experience=None, selinux_mode=None):
    results = []
    for mid, title, patterns in MILESTONES:
        hit = None
        for n, line in enumerate(lines, 1):
            if any(p.search(line) for p in patterns):
                hit = {"line": n, "text": clean(line)}
                break
        results.append({"id": mid, "title": title, "reached": hit is not None, "evidence": hit})

    services = service_stats(lines)
    selinux = selinux_stats(lines, selinux_mode)
    if selinux["mode"] == "permissive":
        results[3]["title"] += " (permissive: denials are logged, not enforced)"
    core = ("servicemanager", "hwservicemanager", "vold")
    seen = [f"{n} (started {services[n]['starts']}x, exited/killed {services[n]['ends']}x)"
            for n in core if services.get(n, {}).get("starts")]
    missing = [n for n in core if not services.get(n, {}).get("starts")]
    results[5]["note"] = ("init 'starting service' lines seen for: " + (", ".join(seen) or "none")
                          + (f"; not seen for: {', '.join(missing)}" if missing else ""))
    zyg = {n: st for n, st in services.items() if re.fullmatch(r"zygote(64|_secondary)?", n)}
    zygote = {"starts": sum(st["starts"] for st in zyg.values()), "ends": sum(st["ends"] for st in zyg.values()),
              "last_end": next((st["last_end"] for st in zyg.values() if st["last_end"]), None)}
    if zygote["starts"]:
        results[6]["note"] = (f"init started zygote {zygote['starts']} time(s); init logged {zygote['ends']} zygote exit(s)/kill(s)"
                              + (f" (last: {zygote['last_end']})" if zygote["last_end"] else "")
                              + ("; a start line does not show zygote stayed up" if zygote["ends"] else ""))

    identity = {"system_dev": system_dev, "expected_uuid": system_uuid, "mount_line": None,
                "uuid_in_log": None, "experience_line": None, "proven": False, "how": None, "system_dev_from": "--system-dev"}
    if system_dev == "auto":
        system_dev = None
        identity["system_dev_from"] = "init's own __mount(...target=/system...) log line"
        for n, line in enumerate(lines, 1):
            m = SYSTEM_MOUNT.search(line)
            if m:
                system_dev = m.group(1)
                identity["init_mount_line"] = {"line": n, "text": clean(line)}
                break
        identity["system_dev"] = system_dev
        auto = True
    else:
        auto = False
    if system_dev:
        kernel_mount = re.compile(PREFIX + rf"EXT4-fs \({re.escape(system_dev)}\): mounted filesystem")
        init_mount = re.compile(PREFIX + rf"init: \[libfs_mgr\]\s*__mount\(source=/dev/block/{re.escape(system_dev)},target=/system,")
        for n, line in enumerate(lines, 1):
            if kernel_mount.search(line) or init_mount.search(line):
                m = re.search(r"mounted filesystem ([0-9a-f-]{36})", line)
                if identity["mount_line"] is None or (m and not identity["uuid_in_log"]):
                    identity["mount_line"] = {"line": n, "text": clean(line)}
                if m:
                    identity["uuid_in_log"] = m.group(1)
                    break
    if experience:
        for n, line in enumerate(lines, 1):
            if re.search(PREFIX + r"init: ", line) and experience in line:
                identity["experience_line"] = {"line": n, "text": clean(line)}
                identity["experience_build"] = experience
                break
    exp_text = (f"; init also logged the image's own build number {experience} (line {identity['experience_line']['line']})"
                if identity["experience_line"] else "")
    if identity["uuid_in_log"] and system_uuid:
        identity["proven"] = identity["uuid_in_log"].lower() == system_uuid.lower()
        identity["how"] = (f"kernel mounted /dev/block/{system_dev} with ext4 UUID {identity['uuid_in_log']}, "
                           + ("equal to" if identity["proven"] else "DIFFERENT from") + " the image under test" + exp_text)
    elif identity["mount_line"]:
        identity["proven"] = True
        where = ("the device init mounted on /system according to its own log line" if auto
                 else "the block device that holds this scenario's system image")
        if identity["uuid_in_log"]:
            uuid_text = f"ext4 UUID {identity['uuid_in_log']} (no expected UUID was supplied, so it was not compared)"
        elif system_uuid:
            uuid_text = "no filesystem UUID on the kernel's mount line, so the expected UUID could not be compared"
        else:
            uuid_text = "no filesystem UUID on the kernel's mount line"
        identity["how"] = f"root filesystem mounted from /dev/block/{system_dev}, {where}; {uuid_text}" + exp_text
    elif identity["experience_line"]:
        identity["proven"] = True
        identity["how"] = f"init logged the image's own build number {experience}"
    if identity["system_dev_from"] != "--system-dev" or system_dev is not None:
        m3 = results[2]
        if m3["reached"] and not identity["proven"]:
            m3["reached"] = False
            m3["note"] = "second stage line present, but the system image identity was not proven"
        elif m3["reached"]:
            m3["note"] = identity["how"]

    highest = "M0"
    for r in results:
        if not r["reached"]:
            break
        highest = r["id"]
    reached_any = [r["id"] for r in results if r["reached"]]

    decisive = []
    seen = set()
    for n, line in enumerate(lines, 1):
        text = clean(line)
        body = re.sub(r"^\[[^\]]*\]\s*(\[[^\]]*\]\s*)?", "", text)
        if SKIP_FOR_STOP.search(body):
            continue
        if any(re.match(p, body) for p in DECISIVE):
            key = re.sub(r"\d+", "N", body)[:120]
            if key in seen:
                continue
            seen.add(key)
            decisive.append({"line": n, "text": text})
    return {"milestones": results, "highest": highest, "reached": reached_any,
            "identity": identity, "services": services, "zygote": zygote, "selinux": selinux,
            # system_server is forked by zygote, not started by init, so the kernel log names it only in passing
            # (audit lines, lowmemorykiller, crashes). Zero lines means it was not observed at all.
            "system_server_lines": sum(1 for l in lines if "system_server" in l), "decisive_lines": decisive[:12] + ([{"line": 0, "text": "..."}] if len(decisive) > 24 else [])
            + decisive[max(12, len(decisive) - 12):], "log_lines": len(lines),
            "last_lines": [clean(l) for l in lines[-8:]]}


def to_markdown(scenario, res, stop_reason, emulation):
    out = [f"### {scenario}", ""]
    if emulation:
        out += [f"Emulation: {emulation}", ""]
    out += [f"Highest milestone reached in order: **{res['highest']}** "
            f"(individually reached: {', '.join(res['reached']) or 'none'}; {res['log_lines']} log lines)", ""]
    if stop_reason:
        out += [f"Run ended: {stop_reason}", ""]
    if res["identity"].get("how"):
        out += [f"System image identity: {res['identity']['how']}.", ""]
    se = res["selinux"]
    if se["mode"] == "permissive":
        mode = ("SELinux was PERMISSIVE in this run (androidboot.selinux=permissive): denials are logged, not enforced. "
                "The milestones do not show that the policy works when enforcing, which is how a user build runs.")
    elif se["mode"] == "not stated":
        mode = "SELinux mode: not stated to the grader and not on the logged kernel command line."
    else:
        mode = f"SELinux mode: {se['mode']}."
    doms = list(se["domains"].items())
    out += [mode + f" 'avc: denied' lines in the log: {se['avc_denied']}"
            + (f" ({se['avc_denied_permissive']} marked permissive=1)" if se["avc_denied"] else "")
            + ("; by source domain: " + ", ".join(f"{d} {n}" for d, n in doms[:12])
               + (f", and {len(doms) - 12} more domains" if len(doms) > 12 else "") if doms else "") + ".", ""]
    out += ["| Milestone | Reached | Evidence (log line) |", "|---|---|---|"]
    for r in res["milestones"]:
        ev = r["evidence"]
        text = f"`{ev['text'][:220].replace('|', '/').replace('`', chr(39))}` (line {ev['line']})" if ev else "-"
        if r.get("note"):
            text += f"<br>{r['note']}"
        out.append(f"| {r['id']} {r['title']} | {'yes' if r['reached'] else 'no'} | {text} |")
    out.append("")
    if res["decisive_lines"]:
        out += ["Lines that explain errors or the stop (deduplicated, first and last):", "", "```"]
        out += [f"{d['line']}: {d['text'][:300]}" if d["line"] else "..." for d in res["decisive_lines"]]
        out += ["```", ""]
    out += ["Last lines of the log:", "", "```"] + [l[:300] for l in res["last_lines"]] + ["```", ""]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log")
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--system-dev", help="block device name of the system image (vdc), or 'auto' to take it from init's "
                                         "__mount(...target=/system...) line")
    ap.add_argument("--system-uuid")
    ap.add_argument("--experience-build", help="ro.experience.build.number of the image under test")
    ap.add_argument("--selinux-mode", choices=["permissive", "enforcing"],
                    help="how the harness booted the guest (default: read androidboot.selinux from the logged command line)")
    ap.add_argument("--stop-reason", default="")
    ap.add_argument("--emulation", default="")
    ap.add_argument("--json")
    ap.add_argument("--md")
    a = ap.parse_args()
    try:
        with open(a.log, "r", errors="replace") as f:
            lines = f.readlines()
    except OSError as e:
        sys.exit(f"grade-boot-log: {e}")
    res = grade(lines, a.system_dev, a.system_uuid, a.experience_build, a.selinux_mode)
    res.update({"scenario": a.scenario, "stop_reason": a.stop_reason, "emulation": a.emulation})
    md = to_markdown(a.scenario, res, a.stop_reason, a.emulation)
    if a.json:
        with open(a.json, "w") as f:
            json.dump(res, f, indent=2)
    if a.md:
        with open(a.md, "w") as f:
            f.write(md)
    print(md)


if __name__ == "__main__":
    main()

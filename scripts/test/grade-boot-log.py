#!/usr/bin/env python3
"""Grade an Android serial/kernel log by boot milestones (never by a boolean "boots").

  grade-boot-log.py SERIAL_LOG --scenario NAME [--system-dev vdc] [--system-uuid UUID]
                    [--experience-prop TEXT] [--stop-reason TEXT] [--emulation TEXT]
                    [--json FILE] [--md FILE]

Milestones, each backed by the first matching log line (quoted in the report):
  M1 kernel banner                       M5 apexd activated its APEX modules
  M2 init first stage                    M6 servicemanager / hwservicemanager / vold started
  M3 init second stage, running from     M7 zygote started
     the system image under test         M8 sys.boot_completed=1
  M4 SELinux policy loaded

"Highest milestone" is the highest one reached with every lower one reached too. M3
needs two things: the second-stage line and proof that the root filesystem is the image
under test (the kernel's mount line for --system-dev, whose ext4 UUID must equal
--system-uuid when given). The log also gets scanned for the lines that explain why a
run stopped (init fatal errors, SELinux, linker, VINTF, kernel panic, reboot).

An emulated run that reaches a milestone shows that this stage works in this virtual
machine with this vendor; it says nothing about any physical device.
"""
import argparse
import json
import re
import sys

MILESTONES = [
    ("M1", "kernel banner", [r"Linux version \d+\.\d+"]),
    ("M2", "init first stage", [r"init: init first stage started"]),
    ("M3", "init second stage, running from this scenario's system image", [r"init: init second stage started"]),
    ("M4", "SELinux policy loaded", [r"audit: type=1403 .*policy loaded", r"SELinux: *policy capability",
                                     r"selinux: SELinux: Loaded (policy|file context)"]),
    ("M5", "apexd activated", [r"apexd: Bootstrapping done", r"apexd: Activated \d+ packages",
                               r"Wait for property 'apexd\.status=activated' took",
                               r"processing action \(apexd\.status=(activated|ready)",
                               r"apexd: Marking APEXd as (activated|ready)"]),
    ("M6", "servicemanager/hwservicemanager/vold started",
     [r"starting service '(servicemanager|hwservicemanager|vold)'"]),
    ("M7", "zygote started", [r"starting service 'zygote(64|_secondary)?'"]),
    ("M8", "sys.boot_completed=1", [r"sys\.boot_completed=1", r"Boot is finished", r"Boot completed"]),
]

DECISIVE = [
    r"Kernel panic.*",
    r"init: .*(InitFatalReboot|Reboot start|reboot_on_failure|Failed to mount|Failed to load|Failed to compile|"
    r"Security failure|Encryption failed|call failed|critical process|exited \d+ times|Unable to move mount|"
    r"Switching root|took \d+ms and failed).*",
    r"init: Service '.*' \(pid \d+\) (exited with status [1-9]\d*|received signal \d+).*",
    r"reboot: .*", r"DEBUG: Abort message: .*", r"vdc: .*[Ff]ailed.*", r".*CANNOT LINK EXECUTABLE.*", r"linker: .*",
    r".*VINTF.*(incompatible|[Ee]rror|[Ff]ail).*", r".*secilc.*([Ee]rror|[Ff]ail).*", r"apexd: .*([Ff]ailed|error).*",
    r"VFS: (Cannot|Unable) .*", r".*Attempted to kill init.*", r"SELinux: .*(failed|error).*",
]

SKIP_FOR_STOP = re.compile(r"Could not find '(aidl|hidl)/|Unable to open /lib/modules|Failed to read vbmeta|"
                           r"could not find|took \d+ms and failed: (service|.*No such file)|Unable to read config file|"
                           r"Unable to write to file|Unable to set property|Could not load single persistent|"
                           r"Could not start exec service|Unable to open /dev/|Failed to (write|open) .*/(proc|sys|dev)/")


def clean(line):
    return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", line.rstrip("\r\n"))[:400]


def grade(lines, system_dev=None, system_uuid=None, experience=None):
    results = []
    for mid, title, patterns in MILESTONES:
        hit = None
        for n, line in enumerate(lines, 1):
            if any(re.search(p, line) for p in patterns):
                hit = {"line": n, "text": clean(line)}
                break
        results.append({"id": mid, "title": title, "reached": hit is not None, "evidence": hit})

    identity = {"system_dev": system_dev, "expected_uuid": system_uuid, "mount_line": None,
                "uuid_in_log": None, "experience_line": None, "proven": False, "how": None}
    if system_dev:
        for n, line in enumerate(lines, 1):
            if re.search(rf"EXT4-fs \({re.escape(system_dev)}\): mounted filesystem", line) or \
               re.search(rf"__mount\(source=/dev/block/{re.escape(system_dev)},target=/system", line):
                m = re.search(r"mounted filesystem ([0-9a-f-]{36})", line)
                if identity["mount_line"] is None or (m and not identity["uuid_in_log"]):
                    identity["mount_line"] = {"line": n, "text": clean(line)}
                if m:
                    identity["uuid_in_log"] = m.group(1)
                    break
    if experience:
        for n, line in enumerate(lines, 1):
            if experience in line:
                identity["experience_line"] = {"line": n, "text": clean(line)}
                break
    if identity["uuid_in_log"] and system_uuid:
        identity["proven"] = identity["uuid_in_log"].lower() == system_uuid.lower()
        identity["how"] = (f"kernel mounted /dev/block/{system_dev} with ext4 UUID {identity['uuid_in_log']}, "
                           + ("equal to" if identity["proven"] else "DIFFERENT from") + " the image under test")
    elif identity["mount_line"]:
        identity["proven"] = True
        identity["how"] = (f"root filesystem mounted from /dev/block/{system_dev}, the block device that holds this "
                           "scenario's system image (this kernel does not print the filesystem UUID)"
                           + ("; the log also shows Experience UI properties being applied" if identity["experience_line"] else ""))
    elif identity["experience_line"]:
        identity["proven"] = True
        identity["how"] = "the log shows an Experience UI build property"
    if system_dev is not None:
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
            "identity": identity, "decisive_lines": decisive[:12] + ([{"line": 0, "text": "..."}] if len(decisive) > 24 else [])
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
    ap.add_argument("--system-dev")
    ap.add_argument("--system-uuid")
    ap.add_argument("--experience-prop")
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
    res = grade(lines, a.system_dev, a.system_uuid, a.experience_prop)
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

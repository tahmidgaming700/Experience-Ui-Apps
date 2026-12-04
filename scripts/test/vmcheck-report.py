#!/usr/bin/env python3
"""Write results.md for the "GSI test with the LineageOS UTM VM" workflow.

  vmcheck-report.py RESULTS_DIR [--out RESULTS_DIR/results.md]

Reads whatever the earlier steps left in RESULTS_DIR and reports only that; a missing
file is reported as "not run", never filled in:
  gsi.json                       tag/asset/size/sha256 of the tested download + manifest match
  status/<step>.rc + .log        exit status and output of each check step
  status/<step>.gating           present when a non-zero status must fail the workflow
  utm/system-info.json           from utm-extract.sh
  treble-*.json                  from check-treble-compat.py
  verify-system-image.json       from verify-system-image.py
  lineage-*.report.json          from check-lineage-compat.py
  boot-*/milestones.json|.md     from gsi-vm-boot.sh

Exit status is always 0; gating is done by the workflow from status/*.rc.
"""
import argparse
import glob
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def text(path):
    try:
        with open(path, errors="replace") as f:
            return f.read()
    except OSError:
        return None


def cell(value):
    return str(value).replace("|", "/").replace("\n", " ")


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(cell(c) for c in row) + " |" for row in rows]
    return "\n".join(out)


def gib(n):
    return f"{n / (1 << 30):.2f} GiB" if isinstance(n, (int, float)) else "-"


def utm_summary(info):
    spec = importlib.util.spec_from_file_location("utm_info", os.path.join(HERE, "utm-info.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.summary(info)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("results")
    ap.add_argument("--out")
    a = ap.parse_args()
    d = a.results
    out = ["# GSI test with the LineageOS UTM VM", ""]

    # ---- what was tested
    gsi = load(os.path.join(d, "gsi.json"))
    out += ["## Image under test", ""]
    if gsi:
        rows = [["Release tag / asset", f"{gsi.get('tag')} / {gsi.get('asset')}"],
                ["Download", f"{gsi.get('size')} bytes, sha256 `{gsi.get('sha256')}`"],
                ["Live OTA manifest, channels.stable", f"version {gsi.get('manifest_version')}, build {gsi.get('manifest_build_number')}, "
                 f"{gsi.get('manifest_size')} bytes, sha256 `{gsi.get('manifest_sha256')}`"],
                ["Download equals the file the updater offers", {True: "yes (size and sha256 identical)", False: "NO",
                                                                 None: "not compared"}[gsi.get("matches_manifest")]
                 + (f" - {gsi['note']}" if gsi.get("note") else "")],
                ["Raw system image", f"{gsi.get('raw_size')} bytes ({gib(gsi.get('raw_size'))}), sha256 `{gsi.get('raw_sha256')}`"]]
        out += [table(["Item", "Value"], rows), ""]
    else:
        out += ["gsi.json missing: the download step did not complete.", ""]

    # ---- step status
    steps = []
    for rc_file in sorted(glob.glob(os.path.join(d, "status", "*.rc"))):
        name = os.path.basename(rc_file)[:-3]
        rc = (text(rc_file) or "").strip()
        gating = os.path.exists(os.path.join(d, "status", name + ".gating"))
        desc = (text(os.path.join(d, "status", name + ".desc")) or name).strip()
        steps.append([desc, "exit 0" if rc == "0" else f"exit {rc}", "gating" if gating else "report only",
                      f"status/{name}.log"])
    out += ["## Checks run", ""]
    out += [table(["Step", "Result", "Kind", "Log"], steps) if steps else "No step status recorded.", ""]

    for path in sorted(glob.glob(os.path.join(d, "lineage-*.report.json"))):
        rep = load(path) or {}
        out += [f"LineageOS-schema check `{os.path.basename(path)}`: "
                + ", ".join(f"{k}={rep[k]}" for k in ("ok", "verdict", "schema_valid", "target") if k in rep)
                + (" (see the JSON report for details)" if rep else "unreadable"), ""]

    # ---- UTM bundle
    out += ["## UTM bundle facts", ""]
    info = load(os.path.join(d, "utm", "system-info.json"))
    if info:
        out += [utm_summary(info), ""]
        free = (info.get("android_partitions") or {}).get("free_bytes")
        sysp = next((p["size"] for p in info["android_partitions"]["logical_partitions"] if p["name"] == "system"), None)
        if gsi and gsi.get("raw_size") and free is not None and sysp is not None:
            fits = gsi["raw_size"] <= sysp + free
            out += [f"GSI versus the VM's `system` slot: the raw GSI is {gib(gsi['raw_size'])}; the logical `system` partition is "
                    f"{gib(sysp)} and super has {gib(free)} unallocated, so the GSI "
                    + ("would fit" if fits else "does NOT fit") + " in place of `system` without removing other partitions. "
                    "The boot test therefore uses the mechanism the VM ships for exactly this: its GRUB entry "
                    "\"Boot GSI from /dev/block/vdc\" (`androidboot.fstab_suffix=virtio.gsi.vdc`), with the GSI attached "
                    "read-only as a third virtio disk.", ""]
    else:
        out += ["utm/system-info.json missing: the UTM bundle was not extracted.", ""]

    # ---- Treble
    out += ["## Static Treble compatibility (declared interfaces, not a boot test)", ""]
    reports = sorted(glob.glob(os.path.join(d, "treble-*.json")))
    if not reports:
        out += ["No Treble report was produced.", ""]
    for path in reports:
        rep = load(path) or {}
        exp = rep.get("expected")
        out += [f"### {rep.get('label') or os.path.basename(path)}", "",
                f"Verdict: **{str(rep.get('verdict')).upper()}**"
                + (f" (expected {exp}: {'as expected' if rep.get('matches_expectation') else 'NOT as expected'})" if exp else ""), "",
                table(["Check", "Result", "Detail"], [[c["check"], "PASS" if c["ok"] else "FAIL", c["detail"]]
                                                      for c in rep.get("checks", [])]), ""]
        for w in rep.get("warnings", []):
            out += [f"Note: {w}", ""]

    # ---- static image verification
    out += ["## Static image verification (verify-system-image.py)", ""]
    ver = load(os.path.join(d, "verify-system-image.json"))
    if ver and isinstance(ver.get("checks"), list):
        failed = [c for c in ver["checks"] if not c.get("ok")]
        out += [f"{len(ver['checks']) - len(failed)} of {len(ver['checks'])} checks passed."
                + (" Failed: " + "; ".join(f"{c.get('check')} ({c.get('detail', '')})" for c in failed) if failed else ""), ""]
    else:
        out += ["No verification report was produced.", ""]

    # ---- boot milestones
    out += ["## Boot attempts (QEMU TCG, graded by milestones)", ""]
    runs = []
    for path in sorted(glob.glob(os.path.join(d, "boot-*", "milestones.json"))):
        m = load(path)
        if m:
            runs.append((os.path.basename(os.path.dirname(path)), m))
    order = {"boot-utm-control": 0, "boot-utm-gsi": 1, "boot-a11-gsi": 2, "boot-a11-gsi-fixup": 3}
    runs.sort(key=lambda r: order.get(r[0], 9))
    if runs:
        out += [table(["Run", "Scenario", "Highest milestone (in order)", "Why the run ended"],
                      [[name, m.get("scenario"), m.get("highest"), m.get("stop_reason")] for name, m in runs]), ""]
        for name, _m in runs:
            md = text(os.path.join(d, name, "milestones.md"))
            if md:
                out += [md.rstrip(), "", f"Full serial log: `{name}/serial.log`", ""]
    else:
        out += ["No boot run produced a milestone report.", ""]

    # ---- interpretation
    by = dict(runs)
    out += ["## What this does and does not prove", ""]
    lines = []
    ctl, ugsi, a11, a11f = (by.get(k) for k in ("boot-utm-control", "boot-utm-gsi", "boot-a11-gsi", "boot-a11-gsi-fixup"))
    if ctl:
        lines.append(f"- The harness works: the unmodified UTM VM, started with the same QEMU command line, reached {ctl['highest']} "
                     "in the control run. This is the VM's own Android (LineageOS), not Experience UI.")
    else:
        lines.append("- There is no control run in these results, so a GSI run that stops early cannot be told apart from a broken harness.")
    if ugsi:
        ident = ugsi.get("identity") or {}
        lines.append(f"- With the GSI as /system on the UTM VM's kernel, ramdisk and vendor, the run reached {ugsi['highest']}. "
                     + (f"The kernel did mount the image under test ({ident.get('how')}). " if ident.get("mount_line") else "")
                     + "See the quoted log lines above for where and why it stopped.")
    utm_rep = next((load(p) for p in reports if "utm" in os.path.basename(p)), None)
    if utm_rep:
        lines.append(f"- Statically, the GSI and the UTM VM's vendor are {utm_rep.get('verdict')}: "
                     + "; ".join(c["detail"] for c in utm_rep.get("checks", []) if not c["ok"])
                     + (". A Treble GSI may be newer than the vendor it runs on, never older; this VM's vendor is newer than "
                        "Android 11, so the pairing is outside what Treble supports and the boot result above is the expected kind "
                        "of outcome, not a defect of the image." if utm_rep.get("verdict") == "incompatible" else "."))
    if a11 or a11f:
        best = a11f or a11
        lines.append(f"- On an Android 11 vendor (Google's arm64 emulator kernel, ramdisk and vendor image under plain QEMU), the "
                     f"released GSI bytes reached {best['highest']}"
                     + (" with the vendor fixture edited as described in that run" if a11f else "")
                     + (f"; with the unmodified vendor image it reached {a11['highest']}" if a11 and a11f else "")
                     + ". That shows the image's init, SELinux policy and early services up to that milestone work against an "
                       "Android 11 vendor in this virtual machine.")
    lines += [
        "- None of this is a boot test on a phone or tablet. No physical device, no real vendor HALs (display, radio, audio, "
        "camera, sensors), no touch input and no user interface were exercised.",
        "- Everything ran under QEMU TCG (software emulation of arm64) without a GPU. A run that ends at the time limit before "
        "sys.boot_completed=1 only shows how far it got in that time.",
        "- A milestone counts only when its log line is quoted above; milestones that are not listed as reached were not observed.",
        "- The static checks (Treble compatibility, verify-system-image, OTA manifest and LineageOS-schema checks) compare "
        "files and declared interfaces. They do not execute the system.",
        "- The tested file is the release asset; when the table at the top says it equals channels.stable of the live OTA "
        "manifest, these results apply to exactly the file the updater offers.",
    ]
    out += lines + [""]

    dest = a.out or os.path.join(d, "results.md")
    with open(dest, "w") as f:
        f.write("\n".join(out))
    print(f"wrote {dest} ({len(out)} lines)")


if __name__ == "__main__":
    sys.exit(main())

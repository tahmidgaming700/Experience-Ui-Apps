#!/usr/bin/env python3
"""Write results.md for the "GSI boot attempt against the LineageOS UTM VM" workflow.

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
    out = ["# GSI boot attempt against the LineageOS UTM VM (QEMU TCG, milestone-graded)", "",
           "Static checks of the released GSI plus boot ATTEMPTS under software emulation. A boot attempt is reported by "
           "the milestone it reached, never as \"boots\"; read the last section for what the results do and do not show.", ""]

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

    lineage = sorted(glob.glob(os.path.join(d, "lineage-*.report.json")))
    if lineage:
        out += ["### LineageOS Updater format check (on a DERIVED document, not on the published manifest)", "",
                "The published Experience UI OTA manifest is its own format. It is NOT a LineageOS updater document and does "
                "not validate against the LineageOS-format schema (row `raw_manifest_schema_valid`). What is validated is a "
                "document that check-lineage-compat.py derives from it. LineageOS publishes no JSON Schema; the schema used is "
                "reconstructed from the lineage-18.1 Updater parser. In the derived entry, `romtype` and `version` are "
                "supplied by the checker, so the only Updater listing rule that depends on the manifest is "
                "datetime > base ro.build.date.utc.", ""]
    yn = {True: "yes", False: "NO", None: "not evaluated"}
    for path in lineage:
        rep = load(path)
        name = os.path.basename(path)
        if not rep or not isinstance(rep.get("results"), dict):
            out += [f"`{name}`: unreadable or without a results section.", ""]
            continue
        res, det = rep["results"], rep.get("details") or {}
        raw_errors = det.get("raw_manifest_schema_errors") or []
        rows = [["target", rep.get("target")],
                ["published manifest validates against the LineageOS-format schema (raw_manifest_schema_valid)",
                 yn.get(res.get("raw_manifest_schema_valid"))
                 + (f" - {'; '.join(str(e) for e in raw_errors[:3])}" if raw_errors else "")],
                ["DERIVED document validates (schema_valid)", yn.get(res.get("schema_valid"))],
                ["derived entry would be listed by the Updater (listed_by_updater)",
                 f"{yn.get(res.get('listed_by_updater'))} - {det.get('listed_reason')}"],
                ["derived entry installable by the Updater (installable_by_updater)",
                 f"{yn.get(res.get('installable_by_updater'))} - {det.get('installable_reason')}"],
                ["check result (ok)", f"{yn.get(rep.get('ok'))}; expectation: {rep.get('expectation')}"]]
        out += [f"`{name}`:", "", table(["Item", "Value"], rows), ""]
        for p_ in rep.get("problems") or []:
            out += [f"Problem: {p_}", ""]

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
        exp_fail = rep.get("expected_failing")
        exp_text = (exp or "") + (f" with exactly {', '.join(exp_fail)} failing" if exp_fail else "")
        if rep.get("verdict") == "undetermined":
            verdict = ("**UNDETERMINED**: " + ", ".join(rep.get("unknown") or []) + " could not be evaluated (facts missing from "
                       "the images). This is neither compatible nor a confirmed incompatibility"
                       + (f"; the expectation ({exp_text}) was NOT confirmed" if exp else ""))
        else:
            verdict = (f"**{str(rep.get('verdict')).upper()}**"
                       + (f" (expected {exp_text}: {'as expected' if rep.get('matches_expectation') else 'NOT as expected'})" if exp else ""))
        out += [f"### {rep.get('label') or os.path.basename(path)}", "", f"Verdict: {verdict}", "",
                table(["Check", "Result", "Detail"],
                      [[c["check"], (c.get("state") or ("pass" if c["ok"] else "fail")).upper(), c["detail"]]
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

    def level(m):
        return int(str(m.get("highest", "M0"))[1:] or 0)

    def zygote_text(m):
        z = m.get("zygote") or {}
        if not z.get("starts"):
            return ""
        return (f" init started zygote {z['starts']} time(s) and logged {z.get('ends', 0)} zygote exit(s)/kill(s)"
                + (f" (last: {z['last_end']})" if z.get("last_end") else "") + ".")

    def selinux_text(m):
        se = m.get("selinux") or {}
        if se.get("mode") != "permissive":
            return ""
        return (f" SELinux was permissive ({se.get('avc_denied', 0)} 'avc: denied' lines logged, none enforced), so this says "
                "nothing about the policy when enforcing.")

    if not ctl:
        lines.append("- There is no control run in these results, so a GSI run on the UTM VM that stops early cannot be told "
                     "apart from a broken harness.")
    elif level(ctl) < 2:
        lines.append(f"- WARNING: the control run did not come up. The unmodified UTM VM reached only {ctl['highest']} under this "
                     f"harness ({ctl.get('stop_reason') or 'no stop reason recorded'}). The harness is not shown to work, and "
                     "the GSI runs on the UTM VM cannot be interpreted.")
    else:
        lines.append(f"- Control: the unmodified UTM VM (its own LineageOS, not Experience UI) reached {ctl['highest']} under this "
                     f"harness. Run ended: {ctl.get('stop_reason') or 'not recorded'}."
                     + (" That is NOT boot-complete: the harness has not been seen to bring this VM to sys.boot_completed=1, so "
                        "it is a reference for how far early boot gets here, not proof of a working setup."
                        if level(ctl) < 8 else "")
                     + zygote_text(ctl)
                     + " The control validates the QEMU setup of the UTM scenario only (run A adds one disk and kernel "
                       "arguments to it). It says nothing about scenario B, which uses a different kernel, machine type and "
                       "device tree and has no control run of its own.")
    if ugsi:
        ident = ugsi.get("identity") or {}
        lines.append(f"- Run A, the GSI as /system on the UTM VM's kernel, ramdisk and vendor, reached {ugsi['highest']}. "
                     + (f"The kernel did mount the image under test ({ident.get('how')}). " if ident.get("mount_line") else "")
                     + ("No code from the GSI ran: the run ended in the VM's own first-stage init. " if level(ugsi) < 3 else "")
                     + "See the quoted log lines above for where and why it stopped.")
    utm_rep = next((load(p) for p in reports if "utm" in os.path.basename(p)), None)
    if utm_rep:
        if utm_rep.get("verdict") == "undetermined":
            lines.append("- The static Treble comparison of the GSI with the UTM VM's vendor is UNDETERMINED ("
                         + ", ".join(utm_rep.get("unknown") or []) + " could not be evaluated). Nothing can be said about "
                         "whether this pairing is supported.")
        else:
            failed = [c["detail"] for c in utm_rep.get("checks", []) if not c["ok"]]
            lines.append(f"- Statically, the GSI and the UTM VM's vendor are {utm_rep.get('verdict')}"
                         + (": " + "; ".join(failed) if failed else "")
                         + (". A Treble GSI may be newer than the vendor it runs on, never older; this VM's vendor is newer than "
                            "Android 11, so the pairing is outside Treble's supported direction. Run A therefore cannot say "
                            "anything about the image beyond the point it reached: it neither shows a defect of the image nor "
                            "rules one out." if any(c["check"] == "treble-version-rule" and c.get("state", "fail") == "fail" and not c["ok"]
                                                     for c in utm_rep.get("checks", [])) else "."))
    if a11 or a11f:
        best = a11f or a11
        lines.append("- Run B, on an Android 11 vendor (Google's arm64 emulator kernel, ramdisk and vendor image under plain "
                     f"QEMU), reached {best['highest']} with the released GSI bytes"
                     + (" and with the vendor fixture edited as described in that run" if a11f else "")
                     + (f"; with the unmodified vendor image it reached {a11['highest']}" if a11 and a11f else "")
                     + ". What was observed: init from the GSI ran"
                     + (", loaded the SELinux policy" if level(best) >= 4 else "")
                     + (" and started services up to that milestone" if level(best) >= 6 else " up to that milestone")
                     + "." + selinux_text(best) + zygote_text(best)
                     + ((" system_server does not appear anywhere in the log." if best.get("system_server_lines") == 0 else "")
                        + " sys.boot_completed=1 was not reached." if level(best) < 8 else "")
                     + " There is no control run for this scenario.")
    gsi_runs = [m for m in (ugsi, a11, a11f) if m]
    if gsi_runs and not any("M8" in (m.get("reached") or []) for m in gsi_runs):
        lines.append("- No run with the GSI reached sys.boot_completed=1 (M8). These results do not show the image booting to a "
                     "usable system; they show how far early boot gets in each virtual machine and why it stops there.")
    if any((m.get("selinux") or {}).get("mode") == "permissive" for _n, m in runs):
        lines.append("- Every boot attempt ran with androidboot.selinux=permissive: denials are logged, not enforced. A user "
                     "build runs enforcing; a denial that is only logged here could stop the boot earlier there. No enforcing "
                     "run was made.")
    lines += [
        "- The UTM VM was started by direct kernel boot (qemu -kernel/-initrd). UEFI and GRUB, the path UTM itself uses, "
        "were not exercised, and nothing ran in UTM or on Apple hardware.",
        "- None of this is a boot test on a phone or tablet. No physical device, no real vendor HALs (display, radio, audio, "
        "camera, sensors), no touch input and no user interface were exercised.",
        "- Everything ran under QEMU TCG (software emulation of arm64) without a GPU. A run that ends at the time limit before "
        "sys.boot_completed=1 only shows how far it got in that time.",
        "- A milestone counts only when its log line is quoted above; milestones that are not listed as reached were not "
        "observed. M6 and M7 are init's \"starting service\" lines: they show a service was launched, not that it stayed up.",
        "- The static checks (Treble compatibility, verify-system-image, the OTA manifest check and the LineageOS Updater "
        "format check on a derived document) compare files and declared interfaces. They do not execute the system. The "
        "published OTA manifest is not in the LineageOS format and does not itself validate against that schema.",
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

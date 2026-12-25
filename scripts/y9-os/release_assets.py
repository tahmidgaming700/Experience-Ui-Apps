#!/usr/bin/env python3
"""Assemble the Altura OS Mobile (Y9) 1.0 release assets and notes (publish job of
.github/workflows/altura-os-y9.yml, design 5.6 / 7).

    release_assets.py --repo . --kernel-dir K --initramfs-dir I --initramfs-test-dir IT \\
        --qemu49-dir Q --boottest-dir B --rootfs-dir R --zips-dir Z --sources-dir S \\
        --out <asset dir> --notes-out <notes.md> [--run-url URL] [--tag altura-os-y9-1.0]

- refuses unless every required result passed: initramfs scenarios S1-S14 (initramfs-test.json),
  the 4.9 kernel proofs P1/P2/P4 (kernel49-test.json), the boot test including P3
  (qemu-results.json), the rootfs check (rootfs-check.json) and the installer gate
  (installer-gate.txt);
- copies the assets of design 7.3, writes build-info.json (4.7), qemu-logs.zip (serial logs) and
  SHA256SUMS; every asset must be smaller than 2 GiB;
- refuses if a plan-B recovery_ramdisk image, tests-modules.cpio or the 4.9 QEMU test kernel
  (Image-4.9-qemu*) would become an asset;
- notes: docs/releases/altura-os-y9-<v>.md with its single "> BOOT_TEST_RESULT" line replaced by
  the fixed sentence of design 7.2 followed only by the QEMU facts that passed (claims 5-8 of 7.1).
  Nothing here ever says that it was tested on a phone.
"""
import argparse
import glob
import importlib.util
import json
import os
import re
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_DEFAULT = os.path.dirname(os.path.dirname(HERE))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_ra = _load("altura_release_assets_helpers", os.path.join(REPO_DEFAULT, "scripts", "altura", "release_assets.py"))
_bt = _load("y9_boottest_for_release", os.path.join(HERE, "boottest.py"))
ASSET_LIMIT = _ra.ASSET_LIMIT
replace_result = _ra.replace_result
sha256 = _ra.sha256

V = "1.0"
NAME = "AlturaOS-Mobile-Y9"
TAG = "altura-os-y9-1.0"
FIXED_SENTENCE = ("Not tested on any phone. Built and tested only in QEMU virtual machines on GitHub "
                  "Actions; nobody has booted it on a Huawei Y9 2019.")
CLAIM5 = ("The kernel refuses writes to the phone's NV (nvme) partition and does not sync the clock to it; "
          "at startup every internal partition except the data partition is set read-only in the kernel "
          "(checked by configuration checks and in QEMU, not on a phone).")
CLAIM6 = ("In QEMU, with a generic arm64 test kernel and a made-up disk that uses the stock partition names, "
          "the startup code found the data partition by name, used only its own /altura folder, left every "
          "other file byte-for-byte unchanged, did not change any other partition, and did not touch the data "
          "partition at all in charger, recovery, not-installed and microSD cases (scenarios S1-S14).")
CLAIM7 = ("In QEMU, a 4.9 test kernel with the same init patch ran the built-in startup code even though "
          "skip_initramfs was on the command line, the container's block-device rules refused writes, and "
          "systemd started the real system image.")
CLAIM8 = ("In QEMU (Cortex-A53, 1080x2340, software rendering through DRM/pixman, not the phone's "
          "hwcomposer), systemd reached {state} with failed units {units}, and Altura's shell started in its "
          "phone layout; phosh started as the fallback session. The Android container could not start because "
          "QEMU has no phone vendor partition. Screenshots attached.")

FORBIDDEN_ASSETS = (re.compile(r"planb", re.I), re.compile(r"^tests-modules\.cpio$"),
                    re.compile(r"^Image-4\.9-qemu"), re.compile(r"recovery_ramdisk", re.I))
# a positive phone claim: "tested on a phone" etc. without a negation right before it
PHONE_CLAIM_RE = re.compile(r"(tested|booted|runs|works|working)\s+on\s+(a|any|the|your|this|real)\s+"
                            r"(phone|device|huawei|y9|hardware)", re.I)
NEGATIONS = ("not ", "never ", "nobody ", "untested", "no one ", "n't ")


def rd(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def load_json(path, what):
    if not os.path.exists(path):
        raise SystemExit(f"refusing: {what} is missing ({os.path.basename(path)})")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def positive_phone_claims(text):
    """Every phrase of text that claims a phone/hardware test without a negation before it."""
    bad = []
    for m in PHONE_CLAIM_RE.finditer(text):
        before = text[max(0, m.start() - 40):m.start()].lower()
        if not any(n in before for n in NEGATIONS):
            bad.append(m.group(0))
    return bad


def passed_flag(doc):
    """True if a result JSON says it passed ("result": "pass", "passed": true or "ok": true)."""
    if not isinstance(doc, dict):
        return False
    r = doc.get("result")
    if isinstance(r, str) and r.lower() in ("pass", "passed", "ok"):
        return True
    return doc.get("passed") is True or doc.get("ok") is True


def installer_gate_passed(text):
    """installer-gate.txt passes if it is JSON with a passing result, or has the pass line of
    mobile/y9-os/installer/check-installer.sh ("installer zips OK ...") or a line like
    'RESULT: PASS' / 'installer gate: pass', and no 'FAIL' or '::error::' line."""
    try:
        return passed_flag(json.loads(text))
    except ValueError:
        pass
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if any(re.match(r"(?i)^(result|gate|installer[- ]gate)\s*[:=]\s*fail", ln) for ln in lines):
        return False
    if any("::error::" in ln for ln in lines):
        return False
    if any(ln.startswith("installer zips OK") for ln in lines):   # check-installer.sh's own pass line
        return True
    return any(re.match(r"(?i)^(result|gate|installer[- ]gate)\s*[:=]\s*(pass|passed|ok)\b", ln) for ln in lines)


def check_inputs(initramfs_test, kernel49, qemu, rootfs_check, gate_text):
    """All refusal reasons (empty list = everything required passed)."""
    reasons = []
    sc = _bt.normalise_scenarios(initramfs_test)
    if not _bt.scenarios_all_pass(sc):
        reasons.append("initramfs scenarios S1-S14 did not all pass (initramfs-test.json)")
    if not passed_flag(kernel49):
        reasons.append("4.9 kernel proofs did not pass (kernel49-test.json)")
    for p in ("P1", "P2", "P4"):
        if not (kernel49.get("checks", {}).get(p, {}) or {}).get("pass"):
            reasons.append(f"4.9 kernel proof {p} did not pass")
    reasons += ["qemu-results.json: " + x for x in _bt.results_problems(qemu)]
    if not passed_flag(rootfs_check):
        reasons.append("rootfs check did not pass (rootfs-check.json)")
    if not installer_gate_passed(gate_text):
        reasons.append("installer gate did not pass (installer-gate.txt)")
    return reasons


def boot_test_sentence(qemu, kernel49=None):
    """The fixed 7.2 sentence plus only the QEMU facts (claims 5-8) that qemu-results.json shows."""
    parts = [FIXED_SENTENCE]
    b = qemu.get("boot") or {}
    b49 = qemu.get("boot49") or {}
    sc_ok = _bt.scenarios_all_pass(qemu.get("initramfs_scenarios") or {})
    if sc_ok and qemu.get("protected_partitions_unchanged") is True and b.get("protected_partitions_ro_in_guest") is True:
        parts.append(CLAIM5)
    if sc_ok and qemu.get("protected_partitions_unchanged") is True:
        parts.append(CLAIM6)
    p3 = b49.get("systemd_state") in ("running", "degraded") and b49.get("target") in ("multi-user", "altura-safe")
    if qemu.get("kernel49_skip_initramfs") == "pass" and qemu.get("kernel49_cgroup_devices") == "pass" and p3:
        parts.append(CLAIM7)
    if (b.get("systemd_state") in ("running", "degraded") and b.get("altura_shell_layout") == "phone"
            and b.get("shell_alive") is True and b.get("phosh_session") == "pass"
            and len(b.get("screenshots") or []) >= 2):
        units = ", ".join(b.get("failed_units") or []) or "none"
        parts.append(CLAIM8.format(state=f'"{b.get("systemd_state")}"', units=units))
    text = " ".join(parts)
    bad = positive_phone_claims(text)
    if bad:
        raise SystemExit(f"refusing: the result sentence would claim a phone test: {bad}")
    return text


def read_lock(path):
    out = {}
    if os.path.exists(path):
        for line in rd(path).splitlines():
            m = re.match(r"^([A-Z0-9_]+)=(.*)$", line)
            if m:
                out[m.group(1)] = m.group(2)
    return out


def series(path):
    if not os.path.exists(path):
        return []
    return [ln.split("#")[0].strip() for ln in rd(path).splitlines() if ln.split("#")[0].strip()]


def package_version(packages_txt, name):
    if not packages_txt or not os.path.exists(packages_txt):
        return ""
    for line in rd(packages_txt).splitlines():
        f = line.replace("\t", " ").split()
        if f and f[0].split(":")[0] == name and len(f) > 1:
            return f[1]
    return ""


def file_info(path):
    return {"file": os.path.basename(path), "size": os.path.getsize(path), "sha256": sha256(path)}


def build_info(repo, out, qemu, sentence, run_url, kernel_dir, initramfs_cpio, rootfs_dir, rootfs_check, tag):
    klock = read_lock(os.path.join(repo, "mobile", "y9-kernel", "kernel.lock"))
    dlock = read_lock(os.path.join(repo, "mobile", "y9-os", "rootfs", "droidian.lock"))
    kb_path = os.path.join(kernel_dir, "kernel-build.json")
    kb = load_json(kb_path, "kernel-build.json") if os.path.exists(kb_path) else {}
    kimg = os.path.join(out, f"{NAME}-{V}-kernel.img")
    kinfo = file_info(kimg) if os.path.exists(kimg) else {"file": f"{NAME}-{V}-kernel.img", "size": 0, "sha256": ""}
    rimg = rootfs_from_install_zip(os.path.join(out, f"{NAME}-{V}-install.zip")) or \
        rootfs_check.get("rootfs_image") or {}
    pins = os.path.join(repo, "mobile", "y9-os", "initramfs", "pins.txt")
    pkgs = os.path.join(rootfs_dir, "rootfs-packages.txt")
    doc = {
        "name": "Altura OS Mobile for Huawei Y9 2019", "version": V, "tag": tag,
        "boot_tested_on_phone": False,
        "boot_test_result": sentence,
        "kernel": {"release": kb.get("release") or kb.get("kernel_release") or "4.9.148-altura-os",
                   "file": kinfo["file"], "size": kinfo["size"], "sha256": kinfo["sha256"],
                   "source_commit": klock.get("SOURCE_COMMIT", ""),
                   "toolchain_commit": klock.get("TOOLCHAIN_COMMIT", ""),
                   "initramfs_compression": kb.get("initramfs_compression") or kb.get("initramfs_compressor") or "",
                   "patches": series(os.path.join(repo, "mobile", "y9-kernel", "patches", "os.series"))},
        "initramfs": {"file": os.path.basename(initramfs_cpio), "size": os.path.getsize(initramfs_cpio),
                      "sha256": sha256(initramfs_cpio), "pins": sha256(pins) if os.path.exists(pins) else ""},
        "rootfs": {"size": rimg.get("size", 6442450944), "sha256": rimg.get("sha256", ""),
                   "snapshot": dlock.get("SNAPSHOT_URL", "http://releases.droidian.org/snapshots/101.20261023"),
                   "key": dlock.get("KEY_FINGERPRINT", "F5E431F127AFEA50AB6C37037AC7CFDDA43098E0"),
                   "android_image": {"package": "android-system-gsi-28",
                                     "version": package_version(pkgs, "android-system-gsi-28"),
                                     "deb_sha256": "94b24129076b4e133104517b9d9abb2b2fb28d0307bdcef81590d9c8b9fe00a0"}},
        "qemu": qemu,
        "workflow_run": run_url,
    }
    return doc


def rootfs_from_install_zip(path):
    """{"size", "sha256"} of rootfs.img from altura/build.json inside the install zip, or {}."""
    try:
        with zipfile.ZipFile(path) as z:
            ent = json.loads(z.read("altura/build.json"))["entries"]["rootfs.img"]
        return {"size": ent["size"], "sha256": ent["sha256"]}
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return {}


def forbidden(name):
    return any(r.search(name) for r in FORBIDDEN_ASSETS)


def collect(src_dir, patterns, required=True):
    """Files of src_dir matching any glob pattern (sorted). Missing required ones refuse."""
    found = []
    for pat in patterns:
        hits = sorted(glob.glob(os.path.join(src_dir, pat)))
        if not hits and required:
            raise SystemExit(f"refusing: {pat} missing in {src_dir}")
        found += hits
    return found


def logs_zip(dest, dirs):
    names = []
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for label, dd in dirs:
            if not dd or not os.path.isdir(dd):
                continue
            for fn in sorted(os.listdir(dd)):
                if fn.endswith(".log") or fn in ("qemu-details.json", "kernel49-build.json", "kernel49-test.json",
                                                 "initramfs-test.json"):
                    info = zipfile.ZipInfo(f"{label}/{fn}", date_time=(2026, 12, 24, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    with open(os.path.join(dd, fn), "rb") as fh:
                        z.writestr(info, fh.read())
                    names.append(f"{label}/{fn}")
    return names


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=REPO_DEFAULT)
    for k in ("kernel-dir", "initramfs-dir", "initramfs-test-dir", "qemu49-dir", "boottest-dir",
              "rootfs-dir", "zips-dir", "sources-dir"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--notes-out", required=True)
    ap.add_argument("--run-url", default="")
    ap.add_argument("--tag", default=TAG)
    a = ap.parse_args(argv)

    version = rd(os.path.join(a.repo, "mobile", "y9-os", "VERSION")).strip()
    if version != V:
        raise SystemExit(f"mobile/y9-os/VERSION is {version!r}, expected {V}")
    if a.tag != f"altura-os-y9-{version}":
        raise SystemExit(f"tag {a.tag} does not match the version {version}")

    itj = load_json(os.path.join(a.initramfs_test_dir, "initramfs-test.json"), "initramfs-test.json")
    k49 = load_json(os.path.join(a.qemu49_dir, "kernel49-test.json"), "kernel49-test.json")
    qemu = load_json(os.path.join(a.boottest_dir, "qemu-results.json"), "qemu-results.json")
    rchk = load_json(os.path.join(a.rootfs_dir, "rootfs-check.json"), "rootfs-check.json")
    gate_p = os.path.join(a.zips_dir, "installer-gate.txt")
    if not os.path.exists(gate_p):
        raise SystemExit("refusing: installer-gate.txt is missing")
    reasons = check_inputs(itj, k49, qemu, rchk, rd(gate_p))
    if reasons:
        raise SystemExit("refusing to assemble a release:\n  - " + "\n  - ".join(reasons))

    notes_src = os.path.join(a.repo, "docs", "releases", f"altura-os-y9-{version}.md")
    replace_result(rd(notes_src), "check")   # exactly one "> BOOT_TEST_RESULT" line, before any copy

    os.makedirs(a.out, exist_ok=True)
    if os.listdir(a.out):
        raise SystemExit(f"refusing: {a.out} is not empty")
    files = []
    files += collect(a.zips_dir, [f"{NAME}-{V}-install.zip", f"{NAME}-{V}-rootfs-part*.zip",
                                  f"{NAME}-{V}-to-android.zip", f"{NAME}-{V}-to-altura.zip",
                                  f"{NAME}-{V}-remove.zip", "altura-y9-pc.sh"])
    files += collect(a.kernel_dir, [f"{NAME}-{V}-kernel.img", "config-4.9.148-altura-os", "kernel-build.json",
                                    "halium-check.txt", "altura-y9-os-1.0-changes.tar.gz"])
    initramfs_cpio = os.path.join(a.initramfs_dir, f"{NAME}-{V}-initramfs.cpio")
    files += collect(a.initramfs_dir, [os.path.basename(initramfs_cpio)])
    files += collect(a.rootfs_dir, ["rootfs-packages.txt"])
    files += collect(a.boottest_dir, ["qemu-results.json", "qemu-altura-phone.png", "qemu-phosh.png"])
    files += collect(a.sources_dir, ["android_kernel_huawei_kirin710-9-*.tar.gz", "initramfs-sources.tar",
                                     "rootfs-sources-part*.tar", "SOURCES.txt"])
    for p in files:
        n = os.path.basename(p)
        if forbidden(n):
            raise SystemExit(f"refusing: {n} must never be a release asset")
        if os.path.getsize(p) > ASSET_LIMIT:
            raise SystemExit(f"refusing: {n} is 2 GiB or larger")
        if os.path.exists(os.path.join(a.out, n)):
            raise SystemExit(f"refusing: two assets named {n}")
        shutil.copy(p, os.path.join(a.out, n))

    logs_zip(os.path.join(a.out, "qemu-logs.zip"),
             [("boottest", a.boottest_dir), ("qemu49", a.qemu49_dir), ("initramfs-test", a.initramfs_test_dir)])
    sentence = boot_test_sentence(qemu)
    info = build_info(a.repo, a.out, qemu, sentence, a.run_url, a.kernel_dir,
                      os.path.join(a.out, os.path.basename(initramfs_cpio)), a.rootfs_dir, rchk, a.tag)
    with open(os.path.join(a.out, "build-info.json"), "w") as fh:
        json.dump(info, fh, indent=1)

    names = sorted(os.listdir(a.out))
    bad = [n for n in names if forbidden(n)]
    big = [n for n in names if os.path.getsize(os.path.join(a.out, n)) > ASSET_LIMIT]
    if bad or big:
        raise SystemExit(f"refusing: forbidden assets {bad}, assets of 2 GiB or more {big}")
    with open(os.path.join(a.out, "SHA256SUMS"), "w") as fh:
        for n in names:
            fh.write(f"{sha256(os.path.join(a.out, n))}  {n}\n")

    result_line = sentence + (f" Run: {a.run_url}" if a.run_url else "")
    text = replace_result(rd(notes_src), result_line)
    bad = positive_phone_claims(result_line)
    if bad:
        raise SystemExit(f"refusing: positive phone claim {bad}")
    with open(a.notes_out, "w") as fh:
        fh.write(text)
    for n in sorted(os.listdir(a.out)):
        print(f"{os.path.getsize(os.path.join(a.out, n)):>12}  {n}")
    print("BOOT_TEST_RESULT: " + result_line)
    return 0


if __name__ == "__main__":
    sys.exit(main())

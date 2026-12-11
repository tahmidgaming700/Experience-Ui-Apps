#!/usr/bin/env python3
"""Write the source manifest (GPL corresponding-source pointers + image facts) for the
ExperienceTWRP JKM-LX2 release.

  jkm_sources.py --repo-sha SHA --manifest-commit SHA --pinned pinned-manifest.xml \
      --stock stock.json --image ExperienceTWRP-jkm-lx2.img --raw recovery.img --out SOURCES.md
"""
import argparse
import hashlib
import json
import os
import struct
import xml.etree.ElementTree as ET

REPO_URL = "https://github.com/tahmidgaming700/Experience-Ui-Apps"
MANIFEST_URL = "https://github.com/minimal-manifest-twrp/platform_manifest_twrp_aosp"
KERNEL_SRC = ("https://download-c1.huawei.com/download/downloadCenter?downloadId=2BFA3929B6CB4E54DBD28392C1689F24"
              "&version=1F3CDC150297A5F41D13E88A6751A879&siteCode=worldwide")
KERNEL_SRC_NAME = "JKM_PIE_EMUI9.1.0_opensource.tar.gz"
KERNEL_SRC_SHA = "7e67facbfc0e85b70dd87f10996ca9ab1074f29ff7108bbc2855c5bdce02a1be"
UPSTREAM = [
    ("Iceows/shrp_android_device_huawei_potter", "android-11", "9731b8e51df3b1ec9f2f55fe991063e9fe718397"),
    ("Iceows/android_device_huawei_twrp-common", "android-11", "1d2887750c38f018ff6071f4dd09c918eebfbe2f"),
]
KEY_PATHS = ["bootable/recovery", "build/make", "build/soong", "system/core", "system/sepolicy",
             "vendor/twrp", "external/f2fs-tools", "external/e2fsprogs", "external/toybox",
             "external/busybox", "external/ntfs-3g", "external/exfat", "external/magisk-prebuilt", "bionic"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def remotes(root):
    out = {}
    for r in root.findall("remote"):
        out[r.get("name")] = r.get("fetch").rstrip("/")
    return out


def main():
    ap = argparse.ArgumentParser()
    for k in ("repo-sha", "manifest-commit", "pinned", "stock", "image", "raw", "out"):
        ap.add_argument("--" + k, required=True)
    a = ap.parse_args()
    root = ET.parse(a.pinned).getroot()
    rem = remotes(root)
    default = root.find("default")
    drem = default.get("remote") if default is not None else None
    projects = {}
    for p in root.findall("project"):
        path = p.get("path") or p.get("name")
        fetch = rem.get(p.get("remote") or drem, "")
        if fetch.startswith(".."):
            fetch = "https://github.com/minimal-manifest-twrp"  # relative remotes do not occur here
        projects[path] = (f"{fetch}/{p.get('name')}", p.get("revision"), p.get("upstream") or p.get("dest-branch") or "")
    st = json.load(open(a.stock))
    img = open(a.image, "rb").read()
    ks, ka, rs, ra, ss, sa, ta, ps, hv, osv = struct.unpack("<10I", img[8:48])
    sha = a.repo_sha
    lines = [
        "# ExperienceTWRP for JKM-LX2 - sources and build facts",
        "",
        "Unofficial Experience build of TWRP 3.7.0_11 for the Huawei Y9 2019 (JKM-LX1/LX2/LX3).",
        "Not an official TWRP (TeamWin) or Huawei release. Not tested on a phone.",
        "",
        "## Corresponding source (GPL-3.0 TWRP, GPL-2.0 tools, Apache-2.0 AOSP)",
        "",
        f"- Build scripts, workflow and device tree: {REPO_URL}/tree/{sha}",
        f"  - device tree: {REPO_URL}/tree/{sha}/twrp/device/huawei/jkm "
        "(also attached as ExperienceTWRP-jkm-lx2-device-tree.tar.gz)",
        f"  - build: {REPO_URL}/blob/{sha}/scripts/twrp/build-jkm.sh and "
        f"{REPO_URL}/blob/{sha}/.github/workflows/twrp-jkm-lx2.yml",
        f"- TWRP minimal manifest: {MANIFEST_URL} branch twrp-11 at commit {a.manifest_commit}",
        "- Exact revision of every source project used: ExperienceTWRP-jkm-lx2-manifest.xml "
        "(`repo manifest -r` output; `repo init -u <manifest> -m` it to reproduce)",
        "- Patches applied on top (both in the device tree):",
        "  - patches/0001-f2fs-tools-remove-CP_NAT_BITS_FLAG.patch (external/f2fs-tools, GPL-2.0; "
        "by Raphael Mounier / Iceows)",
        "  - patches/0002-recovery-refuse-data-wipe-on-undecryptable-FBE.patch (bootable/recovery, GPL-3.0; "
        "Factory Reset / Wipe Data refuse to delete the FBE keys while keeping internal storage)",
        "- Licence texts: ExperienceTWRP-jkm-lx2-LICENSES.txt (also in the image under /licenses: "
        "GPL-3.0, GPL-2.0, LGPL-2.1, Apache-2.0, NOTICE)",
        "",
        "Key projects:",
        "",
        "| path | repository | revision |",
        "|---|---|---|",
    ]
    for kp in KEY_PATHS:
        if kp in projects:
            url, rev, _ = projects[kp]
            lines.append(f"| {kp} | {url} | `{rev}` |")
    lines += [
        "",
        "Device tree upstream (ported, Apache-2.0 headers kept):",
        "",
    ]
    for repo, br, c in UPSTREAM:
        lines.append(f"- https://github.com/{repo} branch {br} commit `{c}`")
    lines += [
        "",
        "## What is in the image that is not built from source",
        "",
        "- `vendor/lib64/libc_secshared.so` - Huawei library, copied unmodified from the official firmware "
        f"below (sha256 `{st['sha256']['libc_secshared.so']}`). It is Huawei's, not covered by this project's "
        "licences; it is there because the phone's own touch daemon needs it.",
        "- No kernel. The recovery uses the phone's stock kernel from its `kernel` partition. Huawei's kernel "
        f"source for this phone (EMUI 9.1, Jackman-AL00D_PIE): {KERNEL_SRC} ({KERNEL_SRC_NAME}, sha256 "
        f"`{KERNEL_SRC_SHA}`).",
        "",
        "## Stock firmware used for the checks",
        "",
        f"- {st['firmware']}",
        f"- {st['url']}",
        f"- package size {st['zip_size']}, md5 {st['zip_md5']}, sha256 {st['zip_sha256']}",
        "- pieces read with HTTP range requests and pinned by sha256: "
        + ", ".join(f"{k} `{v[:16]}...`" for k, v in st["sha256"].items()),
        "",
        "## Image facts",
        "",
        f"- ExperienceTWRP-jkm-lx2.img: {len(img)} bytes, sha256 `{hashlib.sha256(img).hexdigest()}`",
        f"- plain build before theming (not published): sha256 `{sha256(a.raw)}`, {os.path.getsize(a.raw)} bytes",
        f"- Android boot image header v{hv}, kernel_size {ks}, ramdisk {rs} bytes (gzip cpio), page {ps}",
        f"- kernel_addr {ka:#010x}, ramdisk_addr {ra:#010x}, tags_addr {ta:#010x} "
        "(base 0x10000000, offsets 0x8000 / 0x01000000 / 0x100 - same as the stock RECOVERY_RAMDISK)",
        f"- recovery_ramdisk partition (from the firmware GPT): "
        f"{next(p['bytes'] for p in st['partitions'] if p['name'] in ('recovery_ramdisk', 'recovery_ramdisk_a'))} bytes",
        "- no AVB footer (the stock image has one; Iceows' shrp_potter.img, the recovery reported working on JKM, has none either; an unlocked bootloader is required anyway)",
        "",
    ]
    open(a.out, "w").write("\n".join(lines))
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()

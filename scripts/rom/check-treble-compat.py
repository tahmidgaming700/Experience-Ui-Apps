#!/usr/bin/env python3
"""Static Treble compatibility check: a GSI system image against a vendor partition.

Compares what the framework side (the GSI) ships with what a vendor image declares it
needs. Files are read straight out of the images with debugfs (no root, no mount), or
from an already extracted directory.

  check-treble-compat.py GSI_SYSTEM VENDOR [--label TEXT] [--report FILE.json]
                                           [--expect compatible|incompatible]
                                           [--expect-failing RULE[,RULE...]]

  GSI_SYSTEM  raw or Android-sparse ext4 system image (system-as-root or plain), or a
              directory holding the system root
  VENDOR      a directory with the vendor files (build.prop, etc/...), or a vendor image:
              raw/sparse ext4, a GPT disk image with a "vendor" partition, or erofs
              (extracted with fsck.erofs --extract from erofs-utils)

Named checks (the verdict is "compatible" only if all five pass):
  treble-version-rule   GSI SDK >= vendor API level (a GSI can be newer than the vendor
                        it runs on, never older). The vendor level is the highest of
                        ro.vendor.api_level, ro.board.api_level and
                        ro.vendor.build.version.sdk (all shown)
  sepolicy-mapping      system/etc/selinux/mapping/<vendor sepolicy version>.cil exists
  vndk                  the VNDK version the vendor links against is shipped by the GSI
                        (com.android.vndk.v<N>), or the vendor is VNDK-less, which is only
                        accepted for vendor API level 202404 (Android 15) or later
  framework-matrix      a framework compatibility matrix exists for the vendor manifest's
                        target FCM level
  framework-hals        every HAL the vendor compatibility matrix requires from the
                        framework is declared in the GSI's framework manifests

Each check is PASS, FAIL or UNKNOWN. UNKNOWN means the facts the rule needs could not be
read from the images (a missing property or file); it is never counted as a failure of
the rule. If any check is UNKNOWN the verdict is "undetermined".

This is a static comparison of declared interfaces. "compatible" means no declared
mismatch was found; it is not a boot test. "incompatible" means the pairing breaks a
Treble rule and is not expected to boot.

Exit status: without --expect, 0 if compatible and 1 if incompatible. With --expect, 0
when the verdict matches the expectation (so a known-incompatible pairing can be recorded
without failing CI) and 1 when it does not. --expect-failing (with --expect incompatible)
also requires that exactly the named rules are the ones that FAIL, so that the
expectation is met only for the reason it was recorded for.
2 = could not read the inputs, or the verdict is undetermined (whatever --expect says).
"""
import argparse
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

SPARSE_MAGIC = 0xED26FF3A
EROFS_MAGIC = 0xE0F5E1E2
# Vendor API levels became YYYYMM with Android 15; the SDK each one was released with.
VENDOR_API_TO_SDK = {202404: 35, 202504: 36, 202604: 37}


class InputError(Exception):
    pass


# --------------------------------------------------------------------------- sources

class DirSource:
    def __init__(self, root):
        self.root = os.path.realpath(root)
        self.desc = f"directory {root}"

    def _p(self, path):
        full = os.path.realpath(os.path.join(self.root, path.lstrip("/")))
        if full != self.root and not full.startswith(self.root + os.sep):
            return None            # a symlink pointing outside the tree
        return full

    def read(self, path):
        p = self._p(path)
        if not p or not os.path.isfile(p):
            return None
        with open(p, "rb") as f:
            return f.read()

    def listdir(self, path):
        p = self._p(path)
        if not p or not os.path.isdir(p):
            return []
        return sorted(os.listdir(p))

    def isdir(self, path):
        p = self._p(path)
        return bool(p) and os.path.isdir(p)


class Ext4Source:
    """Files inside a raw ext4 image, read with debugfs."""

    def __init__(self, image, desc=None):
        if shutil.which("debugfs") is None:
            raise InputError("debugfs (e2fsprogs) is required")
        self.image = image
        self.desc = desc or f"ext4 image {os.path.basename(image)}"
        self._ls = {}

    def _run(self, command):
        return subprocess.run(["debugfs", "-R", command, self.image], capture_output=True)

    def _entries(self, path):
        path = "/" + path.strip("/")
        if path not in self._ls:
            out = self._run(f'ls -p "{path}"').stdout.decode("utf-8", "replace")
            entries = {}
            for line in out.splitlines():
                parts = line.split("/")
                if len(parts) >= 7 and parts[5] not in ("", ".", ".."):
                    entries[parts[5]] = int(parts[2], 8)
            self._ls[path] = entries
        return self._ls[path]

    def listdir(self, path):
        return sorted(self._entries(path))

    def _mode(self, path):
        path = "/" + path.strip("/")
        if path == "/":
            return 0o040000
        parent, name = path.rsplit("/", 1)
        return self._entries(parent or "/").get(name)

    def isdir(self, path):
        mode = self._mode(path)
        return mode is not None and (mode & 0o170000) == 0o040000

    def read(self, path):
        mode = self._mode(path)
        if mode is None or (mode & 0o170000) != 0o100000:
            return None
        return self._run(f'cat "/{path.strip("/")}"').stdout


class Rooted:
    """A source viewed from a sub-directory (e.g. /system inside a system-as-root image)."""

    def __init__(self, src, prefix):
        self.src, self.prefix, self.desc = src, prefix.rstrip("/"), src.desc

    def read(self, path):
        return self.src.read(self.prefix + "/" + path.lstrip("/"))

    def listdir(self, path):
        return self.src.listdir(self.prefix + "/" + path.lstrip("/"))

    def isdir(self, path):
        return self.src.isdir(self.prefix + "/" + path.lstrip("/"))


def unsparse(src, dst):
    with open(src, "rb") as f, open(dst, "wb") as out:
        magic, major, _minor, fhs, chs, blk, _blocks, chunks, _crc = struct.unpack("<IHHHHIIII", f.read(28))
        if magic != SPARSE_MAGIC or major != 1:
            raise InputError("not an Android sparse image v1")
        f.seek(fhs)
        for _ in range(chunks):
            ctype, _res, csz, tsz = struct.unpack("<HHII", f.read(chs)[:12])
            if ctype == 0xCAC1:
                left = tsz - chs
                while left:
                    buf = f.read(min(left, 1 << 20))
                    out.write(buf)
                    left -= len(buf)
            elif ctype == 0xCAC2:
                out.write(f.read(4) * (csz * blk // 4))
            elif ctype == 0xCAC3:
                out.seek(csz * blk, 1)
            else:
                f.read(tsz - chs)
        out.truncate(out.tell())


def gpt_partition(path, wanted):
    """(offset, size) of the GPT partition called `wanted`, or None if the file has no GPT."""
    with open(path, "rb") as f:
        for sector in (512, 4096):
            f.seek(sector)
            head = f.read(92)
            if head[:8] != b"EFI PART":
                continue
            entries_lba, count, entry_size = struct.unpack_from("<QII", head, 72)
            f.seek(entries_lba * sector)
            table = f.read(count * entry_size)
            names = []
            for i in range(count):
                e = table[i * entry_size:(i + 1) * entry_size]
                if e[:16] == b"\0" * 16:
                    continue
                first, last = struct.unpack_from("<QQ", e, 32)
                name = e[56:128].decode("utf-16-le", "replace").split("\0", 1)[0]
                names.append(name)
                if name == wanted:
                    return first * sector, (last - first + 1) * sector
            raise InputError(f"{path}: GPT has no '{wanted}' partition (found: {', '.join(names) or 'none'})")
    return None


def magic_at(path, offset, fmt):
    with open(path, "rb") as f:
        f.seek(offset)
        raw = f.read(struct.calcsize(fmt))
    return struct.unpack(fmt, raw)[0] if len(raw) == struct.calcsize(fmt) else None


def open_image(path, tmp, gpt_name=None):
    """Return a source for an image file, peeling sparse / GPT / erofs wrappers as needed."""
    if os.path.isdir(path):
        return DirSource(path)
    if not os.path.isfile(path):
        raise InputError(f"{path}: no such file or directory")
    notes = []
    if magic_at(path, 0, "<I") == SPARSE_MAGIC:
        raw = os.path.join(tmp, f"unsparse-{len(os.listdir(tmp))}.img")
        unsparse(path, raw)
        path, notes = raw, notes + ["Android sparse"]
    if gpt_name:
        part = gpt_partition(path, gpt_name)
        if part:
            carved = os.path.join(tmp, f"{gpt_name}-{len(os.listdir(tmp))}.img")
            with open(path, "rb") as f, open(carved, "wb") as out:
                f.seek(part[0])
                left = part[1]
                while left:
                    buf = f.read(min(left, 4 << 20))
                    if not buf:
                        break
                    out.write(buf)
                    left -= len(buf)
            notes.append(f"GPT partition '{gpt_name}' at byte {part[0]}")
            path = carved
    suffix = f" ({', '.join(notes)})" if notes else ""
    if magic_at(path, 1024 + 56, "<H") == 0xEF53:
        return Ext4Source(path, f"ext4 image{suffix}")
    if magic_at(path, 1024, "<I") == EROFS_MAGIC:
        if shutil.which("fsck.erofs") is None:
            raise InputError("erofs image: fsck.erofs (erofs-utils) is required")
        out = os.path.join(tmp, f"erofs-{len(os.listdir(tmp))}")
        r = subprocess.run(["fsck.erofs", f"--extract={out}", "--no-preserve", "--force", path],
                           capture_output=True, text=True)
        if r.returncode != 0 or not os.path.isdir(out):
            raise InputError(f"fsck.erofs --extract failed: {r.stderr.strip()[-300:]}")
        src = DirSource(out)
        src.desc = f"erofs image{suffix}"
        return src
    raise InputError(f"{path}: not an ext4 or erofs filesystem (and no GPT '{gpt_name}' partition)")


# --------------------------------------------------------------------------- parsing

def parse_props(*blobs):
    props = {}
    for blob in blobs:
        for line in (blob or b"").decode("utf-8", "replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                props.setdefault(key.strip(), value.strip())
    return props


def parse_xml(blob):
    try:
        return ET.fromstring(blob)
    except ET.ParseError:
        return None


def hal_instances(hal):
    """Set of 'Interface/instance' strings declared by a <hal> element."""
    found = set()
    for iface in hal.findall("interface"):
        name = (iface.findtext("name") or "").strip()
        for inst in iface.findall("instance"):
            found.add(f"{name}/{(inst.text or '').strip()}")
        for inst in iface.findall("regex-instance"):
            found.add(f"{name}/~{(inst.text or '').strip()}")
    for fq in hal.findall("fqname"):
        text = (fq.text or "").strip()
        found.add(text.split("::", 1)[1] if "::" in text else text)
    return found


def hal_versions(hal):
    """Versions as (major, minor_min, minor_max) tuples; AIDL versions are (0, n, n)."""
    out = []
    texts = [(v.text or "").strip() for v in hal.findall("version")]
    texts += [fq.text.strip().split("::")[0].lstrip("@") for fq in hal.findall("fqname") if fq.text and "@" in fq.text]
    for text in texts:
        m = re.fullmatch(r"(\d+)\.(\d+)(?:-(\d+))?", text)
        if m:
            out.append((int(m.group(1)), int(m.group(2)), int(m.group(3) or m.group(2))))
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", text)
        if m:
            out.append((0, int(m.group(1)), int(m.group(2) or m.group(1))))
    return out


def collect_manifest_hals(roots):
    """{hal name: [{'format', 'versions', 'instances'}]} from parsed <manifest> documents."""
    hals = {}
    for root in roots:
        for hal in root.findall("hal"):
            name = (hal.findtext("name") or "").strip()
            hals.setdefault(name, []).append({"format": hal.get("format", "hidl"),
                                              "versions": hal_versions(hal) or [(0, 1, 1)],
                                              "instances": hal_instances(hal)})
    return hals


def requirement_met(req, provided):
    """Does any provided entry satisfy a matrix <hal> requirement? Returns (ok, reason)."""
    if not provided:
        return False, "not declared in any framework manifest"
    want_versions = hal_versions(req) or [(0, 1, 1)]
    want_instances = hal_instances(req)
    have_instances = set().union(*(p["instances"] for p in provided))
    version_ok = any(pmaj == wmaj and pmax >= wmin
                     for p in provided for (pmaj, _pmin, pmax) in p["versions"]
                     for (wmaj, wmin, _wmax) in want_versions)
    if not version_ok:
        have = sorted({f"{a}.{c}" if a else str(c) for p in provided for (a, _b, c) in p["versions"]})
        want = sorted({f"{a}.{b}" if a else str(b) for (a, b, _c) in want_versions})
        return False, f"version {'/'.join(want)} required, framework declares {'/'.join(have)}"
    missing = sorted(i for i in want_instances if not i.split("/", 1)[1].startswith("~") and i not in have_instances)
    if missing:
        return False, f"instance {', '.join(missing)} not declared"
    return True, ""


def vndk_version_of_apex(src, base, name):
    """VNDK version of a com.android.vndk.* apex (directory or .apex file), read from its manifest."""
    m = re.fullmatch(r"com\.android\.vndk\.v(\d+)(?:\.apex|\.capex)?", name)
    if m:
        return m.group(1)
    blob = None
    path = f"{base}/{name}"
    if src.isdir(path):
        blob = src.read(path + "/apex_manifest.pb") or src.read(path + "/apex_manifest.json")
    else:
        data = src.read(path)
        if data:
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    for member in ("apex_manifest.pb", "apex_manifest.json"):
                        if member in z.namelist():
                            blob = z.read(member)
                            break
            except zipfile.BadZipFile:
                blob = None
    m = re.search(rb"com\.android\.vndk\.v(\d+)", blob or b"")
    return m.group(1).decode() if m else None


# --------------------------------------------------------------------------- facts

def gsi_facts(src):
    if src.read("/system/build.prop") is not None:
        sysroot, layout = Rooted(src, "/system"), "system-as-root"
    elif src.read("/build.prop") is not None:
        sysroot, layout = src, "system root only"
    else:
        raise InputError(f"GSI {src.desc}: neither /system/build.prop nor /build.prop found")
    props = parse_props(sysroot.read("/build.prop"), sysroot.read("/etc/prop.default"))
    facts = {"source": src.desc, "layout": layout,
             "sdk": props.get("ro.build.version.sdk") or props.get("ro.system.build.version.sdk"),
             "release": props.get("ro.system.build.version.release") or props.get("ro.build.version.release"),
             "fingerprint": props.get("ro.system.build.fingerprint") or props.get("ro.build.fingerprint"),
             "abilist": props.get("ro.system.product.cpu.abilist") or props.get("ro.product.cpu.abilist"),
             "treble_enabled": props.get("ro.treble.enabled"),
             "experience": {k: v for k, v in props.items() if k.startswith("ro.experience.")}}

    vndk, apexes = set(), []
    for base in ("/apex", "/system_ext/apex", "/product/apex"):
        for name in sysroot.listdir(base):
            if name.startswith("com.android.vndk."):
                version = vndk_version_of_apex(sysroot, base, name)
                apexes.append({"path": f"system{base}/{name}", "vndk_version": version})
                if version:
                    vndk.add(version)
    facts["vndk_apexes"] = apexes
    facts["vndk_versions"] = sorted(vndk, key=int)

    mapping = []
    for base in ("/etc/selinux/mapping", "/system_ext/etc/selinux/mapping", "/product/etc/selinux/mapping"):
        mapping += [f"system{base}/{n}" for n in sysroot.listdir(base) if n.endswith(".cil")]
    facts["sepolicy_mapping_files"] = mapping
    facts["sepolicy_mapping_versions"] = sorted(
        {os.path.basename(m)[:-4] for m in mapping
         if m.startswith("system/etc/selinux/mapping/") and not m.endswith(".compat.cil")},
        key=lambda v: [int(x) for x in re.findall(r"\d+", v)] or [0])

    matrices = []
    for name in sysroot.listdir("/etc/vintf"):
        if name.startswith("compatibility_matrix.") and name.endswith(".xml"):
            root = parse_xml(sysroot.read(f"/etc/vintf/{name}") or b"")
            level = root.get("level") if root is not None else None
            matrices.append({"file": f"system/etc/vintf/{name}", "level": level})
    facts["framework_matrices"] = matrices
    facts["framework_matrix_levels"] = sorted({m["level"] for m in matrices if m["level"] and m["level"].isdigit()}, key=int)

    manifests, roots = [], []
    for part in ("", "/system_ext", "/product"):
        files = [f"{part}/etc/vintf/manifest.xml"]
        files += [f"{part}/etc/vintf/manifest/{n}" for n in sysroot.listdir(f"{part}/etc/vintf/manifest") if n.endswith(".xml")]
        for path in files:
            blob = sysroot.read(path)
            if blob is None:
                continue
            root = parse_xml(blob)
            if root is not None and root.tag == "manifest":
                manifests.append("system" + path)
                roots.append(root)
    hals = collect_manifest_hals(roots)
    facts["framework_manifests"] = manifests
    facts["framework_hals"] = {name: sorted({f"{a}.{c}" if a else str(c) for e in entries for (a, _b, c) in e["versions"]})
                               for name, entries in sorted(hals.items())}
    return facts, hals


def vendor_api_as_sdk(level):
    """Map a vendor API level (SDK number, or YYYYMM from Android 15 on) to an SDK number."""
    if level is None:
        return None, None
    if level >= 100000:
        if level in VENDOR_API_TO_SDK:
            return VENDOR_API_TO_SDK[level], f"vendor API level {level} (= SDK {VENDOR_API_TO_SDK[level]})"
        # YYYYMM levels start at 202404 (SDK 35) and gain one SDK per year.
        guess = 35 + (level // 100 - 2024)
        return guess, f"vendor API level {level} (YYYYMM format, Android 15 or later; taken as SDK {guess})"
    return level, f"vendor API level {level}"


def vendor_facts(src):
    props = parse_props(src.read("/build.prop"), src.read("/default.prop"), src.read("/etc/build.prop"),
                        src.read("/odm/etc/build.prop"))
    if not props:
        raise InputError(f"vendor {src.desc}: no build.prop found (is this the vendor root?)")
    facts = {"source": src.desc,
             "fingerprint": props.get("ro.vendor.build.fingerprint"),
             "release": props.get("ro.vendor.build.version.release"),
             "sdk": props.get("ro.vendor.build.version.sdk"),
             "board_api_level": props.get("ro.board.api_level"),
             "board_first_api_level": props.get("ro.board.first_api_level"),
             "vendor_api_level_prop": props.get("ro.vendor.api_level"),
             "product_first_api_level": props.get("ro.product.first_api_level"),
             "abilist": props.get("ro.vendor.product.cpu.abilist") or props.get("ro.product.cpu.abilist"),
             "vndk_version_prop": props.get("ro.vndk.version")}
    # The level the vendor was built against: the highest of the "current" level properties
    # (a vendor built from a newer tree than its board API level needs the newer framework).
    # The first_api_level properties describe the device's launch release and are only a
    # fallback when none of the others is present.
    api, api_from, seen = None, None, []
    for group in (("ro.vendor.api_level", "ro.board.api_level", "ro.vendor.build.version.sdk"),
                  ("ro.board.first_api_level", "ro.product.first_api_level")):
        for key in group:
            if props.get(key, "").isdigit():
                seen.append(f"{key}={props[key]}")
                as_sdk = vendor_api_as_sdk(int(props[key]))[0]
                if api is None or as_sdk > vendor_api_as_sdk(api)[0]:
                    api, api_from = int(props[key]), key
        if api is not None:
            break
    facts["api_level"], facts["api_level_from"], facts["api_level_candidates"] = api, api_from, seen

    vers = (src.read("/etc/selinux/plat_sepolicy_vers.txt") or b"").decode("ascii", "replace").strip()
    facts["sepolicy_version"] = vers or None
    facts["precompiled_sepolicy"] = src.read("/etc/selinux/precompiled_sepolicy.plat_sepolicy_and_mapping.sha256") is not None

    manifest_files = ["/etc/vintf/manifest.xml"] + [f"/etc/vintf/manifest/{n}" for n in src.listdir("/etc/vintf/manifest")
                                                    if n.endswith(".xml")]
    roots = []
    facts["manifest_target_level"] = None
    facts["manifest_sepolicy_version"] = None
    for path in manifest_files:
        root = parse_xml(src.read(path) or b"")
        if root is None or root.tag != "manifest":
            continue
        roots.append(root)
        if root.get("target-level") and not facts["manifest_target_level"]:
            facts["manifest_target_level"] = root.get("target-level")
        ver = root.findtext("sepolicy/version")
        if ver and not facts["manifest_sepolicy_version"]:
            facts["manifest_sepolicy_version"] = ver.strip()
    facts["manifest_files"] = len(roots)
    facts["vendor_hal_count"] = len(collect_manifest_hals(roots))

    matrix = parse_xml(src.read("/etc/vintf/compatibility_matrix.xml") or b"")
    required, matrix_vndk, system_sdk = [], None, []
    if matrix is not None:
        for hal in matrix.findall("hal"):
            versions = hal_versions(hal)
            required.append({"name": (hal.findtext("name") or "").strip(), "format": hal.get("format", "hidl"),
                             "optional": hal.get("optional", "false") == "true",
                             "versions": [f"{a}.{b}" if a else str(b) for (a, b, _c) in versions],
                             "instances": sorted(hal_instances(hal)), "_element": hal})
        matrix_vndk = (matrix.findtext("vendor-ndk/version") or "").strip() or None
        system_sdk = [(v.text or "").strip() for v in matrix.findall("system-sdk/version")]
    facts["has_compatibility_matrix"] = matrix is not None
    facts["matrix_vendor_ndk"] = matrix_vndk
    facts["matrix_system_sdk"] = system_sdk
    facts["required_framework_hals"] = required
    facts["vndk_version"] = facts["vndk_version_prop"] or matrix_vndk
    return facts


# --------------------------------------------------------------------------- verdict

CHECK_NAMES = ("treble-version-rule", "sepolicy-mapping", "vndk", "framework-matrix", "framework-hals")
VNDK_LESS_FROM_SDK = 35      # vendor API level 202404, Android 15: the VNDK was deprecated


def evaluate(gsi, gsi_hals, vendor):
    checks = []

    def add(name, state, detail):
        """state: True = pass, False = fail, None = unknown (facts could not be read)."""
        state = {True: "pass", False: "fail", None: "unknown"}[state]
        checks.append({"check": name, "state": state, "ok": state == "pass", "detail": detail})

    gsi_sdk = int(gsi["sdk"]) if (gsi["sdk"] or "").isdigit() else None
    api_sdk, api_text = vendor_api_as_sdk(vendor["api_level"])
    if gsi_sdk is None or api_sdk is None:
        add("treble-version-rule", None, f"cannot compare: GSI SDK {gsi['sdk']!r}, vendor API level {vendor['api_level']!r} "
            "(no ro.vendor.api_level, ro.board.api_level, ro.vendor.build.version.sdk or first_api_level property found)"
            if api_sdk is None else f"cannot compare: GSI SDK {gsi['sdk']!r} is not a number")
    else:
        add("treble-version-rule", gsi_sdk >= api_sdk,
            f"GSI SDK {gsi_sdk} {'>=' if gsi_sdk >= api_sdk else '<'} {api_text} (from {vendor['api_level_from']}; "
            f"vendor declares {', '.join(vendor['api_level_candidates'])})")

    vers = vendor["sepolicy_version"]
    if not vers:
        add("sepolicy-mapping", None, "vendor/etc/selinux/plat_sepolicy_vers.txt missing or empty: the vendor's sepolicy "
            "version is not known")
    else:
        wanted = f"system/etc/selinux/mapping/{vers}.cil"
        ok = wanted in gsi["sepolicy_mapping_files"]
        add("sepolicy-mapping", ok, f"{wanted} {'present' if ok else 'MISSING'}; GSI ships mappings for "
            + (", ".join(gsi["sepolicy_mapping_versions"]) or "none"))

    need = vendor["vndk_version"]
    shipped = ", ".join("v" + v for v in gsi["vndk_versions"]) or "none"
    if need:
        ok = need in gsi["vndk_versions"]
        add("vndk", ok, f"vendor needs VNDK v{need}; GSI ships {shipped}")
    elif api_sdk is not None and api_sdk >= VNDK_LESS_FROM_SDK:
        add("vndk", True, f"vendor is VNDK-less (no ro.vndk.version, no <vendor-ndk> in its matrix, and {api_text} is "
            f"202404 / Android 15 or later, where the VNDK no longer exists): nothing required; GSI ships {shipped}")
    else:
        add("vndk", None, "vendor declares no VNDK version (no ro.vndk.version in the property files read, no <vendor-ndk> "
            "in its matrix) although " + (f"its {api_text} is older than 202404 / Android 15" if api_sdk is not None
                                          else "its API level is not known")
            + ": such a vendor is not VNDK-less; the version it links against could not be determined")

    level = vendor["manifest_target_level"]
    levels = ", ".join(gsi["framework_matrix_levels"]) or "none"
    if not vendor["manifest_files"]:
        add("framework-matrix", None, "no readable vendor VINTF manifest (vendor/etc/vintf/manifest.xml or manifest/*.xml): "
            "the target FCM level is not known")
    elif not level:
        legacy = any(m["file"].endswith("compatibility_matrix.legacy.xml") for m in gsi["framework_matrices"])
        add("framework-matrix", legacy, "vendor manifest has no target-level (legacy); GSI "
            + ("ships" if legacy else "does NOT ship") + " compatibility_matrix.legacy.xml")
    else:
        ok = level in gsi["framework_matrix_levels"]
        add("framework-matrix", ok, f"vendor manifest target-level {level}; GSI has framework matrices for levels {levels}")

    if not vendor["has_compatibility_matrix"]:
        add("framework-hals", None, "vendor/etc/vintf/compatibility_matrix.xml missing or unreadable: the framework HALs "
            "the vendor requires are not known")
    else:
        missing, total = [], 0
        for req in vendor["required_framework_hals"]:
            if req["optional"]:
                continue
            total += 1
            ok, why = requirement_met(req["_element"], gsi_hals.get(req["name"], []))
            if not ok:
                missing.append(f"{req['name']} ({why})")
        add("framework-hals", not missing,
            f"{total - len(missing)} of {total} required framework HALs declared by the GSI"
            + ("; missing: " + "; ".join(missing) if missing else ""))
    return checks


def table(rows, header):
    widths = [max(len(str(r[i])) for r in [header] + rows) for i in range(len(header))]
    line = lambda r: "  ".join(str(c).ljust(w) for c, w in zip(r, widths)).rstrip()
    return "\n".join([line(header), line(["-" * w for w in widths])] + [line(r) for r in rows])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("gsi")
    ap.add_argument("vendor")
    ap.add_argument("--label", default="")
    ap.add_argument("--report")
    ap.add_argument("--expect", choices=["compatible", "incompatible"])
    ap.add_argument("--expect-failing", metavar="RULE[,RULE...]",
                    help="with --expect incompatible: the expectation is met only if exactly these rules fail")
    a = ap.parse_args()
    expect_failing = None
    if a.expect_failing is not None:
        expect_failing = sorted(set(filter(None, a.expect_failing.split(","))))
        if a.expect != "incompatible":
            ap.error("--expect-failing needs --expect incompatible")
        unknown_names = [n for n in expect_failing if n not in CHECK_NAMES]
        if unknown_names or not expect_failing:
            ap.error(f"--expect-failing: unknown rule(s) {', '.join(unknown_names) or '(none given)'}; "
                     f"rules are {', '.join(CHECK_NAMES)}")

    with tempfile.TemporaryDirectory(prefix="treble-compat-") as tmp:
        try:
            gsi, gsi_hals = gsi_facts(open_image(a.gsi, tmp))
            vendor = vendor_facts(open_image(a.vendor, tmp, gpt_name="vendor"))
        except InputError as e:
            print(f"check-treble-compat: {e}", file=sys.stderr)
            return 2
        checks = evaluate(gsi, gsi_hals, vendor)

    for req in vendor["required_framework_hals"]:
        req.pop("_element", None)
    # Not one of the five rules, but worth knowing before a boot attempt.
    warnings = []
    gsi_abis = set(filter(None, (gsi["abilist"] or "").split(",")))
    vendor_abis = set(filter(None, (vendor["abilist"] or "").split(",")))
    if gsi_abis and vendor_abis and gsi_abis - vendor_abis:
        warnings.append(f"ABI lists differ: the GSI declares {', '.join(sorted(gsi_abis - vendor_abis))} which the vendor does "
                        f"not ({vendor['abilist']}). Vendor init scripts or HALs keyed on ro.product.cpu.abilist32 may look "
                        "for 32-bit vendor binaries that do not exist.")
    unknown = [c["check"] for c in checks if c["state"] == "unknown"]
    failing = sorted(c["check"] for c in checks if c["state"] == "fail")
    if unknown:
        verdict = "undetermined"
    else:
        verdict = "incompatible" if failing else "compatible"
    matches, mismatch = None, ""
    if a.expect:
        matches = verdict == a.expect
        if matches and expect_failing is not None and failing != expect_failing:
            matches = False
            mismatch = (f"; the failing rules are {', '.join(failing)}, expected exactly {', '.join(expect_failing)}")

    if a.label:
        print(f"== {a.label}")
    na = "-"
    print(table([
        ["Android release", gsi["release"] or na, vendor["release"] or na],
        ["SDK / vendor API level", gsi["sdk"] or na, f"{vendor['api_level'] or na} ({', '.join(vendor['api_level_candidates']) or 'not found'})"],
        ["ABI list", gsi["abilist"] or na, vendor["abilist"] or na],
        ["sepolicy", "mappings: " + (", ".join(gsi["sepolicy_mapping_versions"]) or "none"),
         f"plat_sepolicy_vers {vendor['sepolicy_version'] or na}"],
        ["VNDK", "ships: " + (", ".join("v" + v for v in gsi["vndk_versions"]) or "none"),
         f"needs: {'v' + vendor['vndk_version'] if vendor['vndk_version'] else 'none declared'}"],
        ["VINTF", "framework matrix levels: " + (", ".join(gsi["framework_matrix_levels"]) or "none"),
         f"manifest target-level {vendor['manifest_target_level'] or na}"],
        ["HALs", f"{len(gsi['framework_hals'])} framework HALs in {len(gsi['framework_manifests'])} manifest files",
         f"requires {sum(1 for r in vendor['required_framework_hals'] if not r['optional'])} framework HALs; "
         f"declares {vendor['vendor_hal_count']} vendor HALs"],
        ["fingerprint", gsi["fingerprint"] or na, vendor["fingerprint"] or na],
    ], ["", "GSI (framework)", "vendor"]))
    print()
    print(table([[c["check"], c["state"].upper(), c["detail"]] for c in checks], ["check", "result", "detail"]))
    print()
    for w in warnings:
        print(f"note: {w}")
    if warnings:
        print()
    expect_text = a.expect + (f" with exactly {', '.join(expect_failing)} failing" if expect_failing else "") if a.expect else ""
    if unknown:
        print(f"Static Treble verdict: UNDETERMINED - {', '.join(unknown)} could not be evaluated (facts missing from the "
              "images). This is neither 'compatible' nor a confirmed 'incompatible'"
              + (f"; the expectation '{expect_text}' was NOT confirmed." if a.expect else "."))
    else:
        print(f"Static Treble verdict: {verdict.upper()}"
              + (f" (expected {expect_text}: {'as expected' if matches else 'NOT as expected' + mismatch})" if a.expect else ""))
    print("(static comparison of declared interfaces; not a boot test)")

    if a.report:
        with open(a.report, "w") as f:
            json.dump({"label": a.label, "verdict": verdict, "expected": a.expect, "expected_failing": expect_failing,
                       "matches_expectation": matches, "failing": failing, "unknown": unknown, "checks": checks, "warnings": warnings, "gsi": gsi, "vendor": vendor,
                       "note": "Static comparison of declared interfaces; not a boot test."}, f, indent=2)
    if unknown:
        return 2
    if a.expect:
        return 0 if matches else 1
    return 0 if verdict == "compatible" else 1


if __name__ == "__main__":
    sys.exit(main())

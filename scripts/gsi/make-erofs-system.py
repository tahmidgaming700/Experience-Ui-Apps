#!/usr/bin/env python3
"""Turn an unmodified ext4 GSI system image (mounted read-only) into an EROFS image for the JKM-LX2.

Used by the personal PixelOS 14 build (.github/workflows/jkm-lx2-personal-pixelos14.yml). The
PixelOS 14 slim GSI does not fit the Huawei Y9 2019 (JKM-LX2) system partition as ext4 without
removing Google features (scripts/gsi/devices/jkm-lx2/remove-pixelos14.txt has the numbers), but
it fits as EROFS, the read-only compressed filesystem the phone's own EMUI 9.1 system partition
uses. Nothing is added or changed: every file, directory and symlink of the base except the
--exclude paths goes into the image with the same content, type, mode, owner, group and
extended attributes (SELinux labels, file capabilities). Timestamps become one fixed value (the
base's ro.system.build.date.utc), as in any Android build.

Format: the EMUI 9.1 kernels (stock 4.9.148 and Iceows' patched one) carry Huawei's early EROFS
driver (CONFIG_EROFS_FS with CONFIG_EROFS_FS_ZIP, CONFIG_EROFS_FS_CLUSTER_PAGE_LIMIT=1). It reads
4 KiB blocks, LZ4 with 4 KiB physical clusters and the legacy (non-compact) compressed index, and
no incompatible feature bits. So: mkfs.erofs -zlz4hc,12 -E legacy-compress,^xattr-name-filter (4 KiB
clusters, no big pclusters, no fragments, no tail packing, no dedupe, and no extended-attribute name
filter, so that only the superblock-checksum and mtime compatible features are set); the
superblock is checked afterwards: magic, 4 KiB blocks, feature_incompat == 0, feature_compat
within 0x3. This is the same profile as Iceows' LeaOS
21 image (huawei-creator: mkfs.erofs -E legacy-compress -zlz4; superblock compat 0x3, incompat
0x0), which a community guide installs on a Kirin 710 phone (JKM-AL00b) with Iceows' kernel.

  make-erofs-system.py build --src MOUNTED_BASE --out system.img --timestamp N \
      --partition-bytes 2508193792 [--exclude /system/...]... --base-manifest base.json \
      --manifest-out repack-manifest.json [--device jkm-lx2 --device-label ...]
  make-erofs-system.py compare --base MOUNTED_BASE --image-dir MOUNTED_OR_EXTRACTED_EROFS \
      [--exclude /system/...]... --report compare.json

Both run as root in CI (the base has files only root can read, and only root sees every
extended attribute). compare walks both trees and fails on any difference except the excluded
paths and timestamps.
"""
import argparse
import hashlib
import json
import os
import re
import stat
import struct
import subprocess
import sys

EROFS_MAGIC = 0xE0F5E1E2
MKFS_OPTS = ["-zlz4hc,12", "-E", "legacy-compress,^xattr-name-filter"]
UUID = "00000000-0000-0000-0000-000000000000"
PROP_FILES = ("system/build.prop", "system/system_ext/etc/build.prop", "system/product/etc/build.prop")


def log(msg):
    print(f"[erofs] {msg}", flush=True)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def rel_of(path):
    """/system/x -> system/x (paths in the lists are absolute inside the image)."""
    p = path.strip()
    if not p.startswith("/system/") or ".." in p.split("/") or p.rstrip("/") == "/system":
        raise SystemExit(f"--exclude {path}: must be a path inside /system")
    return p.lstrip("/").rstrip("/")


def tree_bytes(root):
    if os.path.islink(root) or not os.path.isdir(root):
        return os.lstat(root).st_size
    total = 0
    for d, _dirs, files in os.walk(root):
        for n in files:
            total += os.lstat(os.path.join(d, n)).st_size
    return total


def superblock(image):
    """The fields of the EROFS superblock (offset 1024) this build relies on."""
    with open(image, "rb") as f:
        f.seek(1024)
        sb = f.read(128)
    magic, _csum, compat, blkszbits, _ext, _root, inos, _bt, _btn, blocks = struct.unpack_from("<IIIBBHQQII", sb, 0)
    incompat = struct.unpack_from("<I", sb, 80)[0]
    return {"magic": magic, "feature_compat": compat, "blkszbits": blkszbits, "inodes": inos,
            "blocks": blocks, "feature_incompat": incompat}


def parse_props(text):
    props = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            props[k] = v
    return props


def read_props(root):
    props = {}
    for p in PROP_FILES:
        try:
            with open(os.path.join(root, p), errors="replace") as f:
                props.update(parse_props(f.read()))
        except OSError:
            pass
    return props


def mkfs_version(output):
    """erofs-utils prints "mkfs.erofs <version>" first when it builds an image."""
    m = re.search(r"^mkfs\.erofs\s+(\d\S*)", output, re.M)
    return m.group(1) if m else "unknown"


def cmd_build(a):
    src = a.src.rstrip("/")
    if not os.path.isfile(os.path.join(src, "system", "build.prop")):
        sys.exit(f"{src} is not a mounted system-as-root image (no system/build.prop)")
    excludes = [rel_of(p) for p in a.exclude]
    removed = []
    for rel in excludes:
        full = os.path.join(src, rel)
        if not os.path.lexists(full):
            sys.exit(f"--exclude /{rel}: no such path in the base")
        removed.append({"path": "/" + rel, "bytes": tree_bytes(full)})
        log(f"leave out /{rel} ({removed[-1]['bytes'] / 2**20:.1f} MiB)")
    props = read_props(src)
    ts = a.timestamp if a.timestamp is not None else int(props.get("ro.system.build.date.utc", "0") or 0)
    if ts <= 0:
        sys.exit("no --timestamp and no ro.system.build.date.utc in the base")
    if os.path.exists(a.out):
        os.remove(a.out)
    # --exclude-path takes the path relative to the source directory (erofs-utils 1.7).
    cmd = ["mkfs.erofs", *MKFS_OPTS, "-T", str(ts), "-U", UUID]
    cmd += [f"--exclude-path={rel}" for rel in excludes]
    cmd += [a.out, src + "/"]
    log(" ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("mkfs.erofs failed:\n" + (r.stdout + r.stderr)[-3000:])
    mkfs_output = r.stdout + r.stderr
    sb = superblock(a.out)
    size = os.path.getsize(a.out)
    problems = []
    if sb["magic"] != EROFS_MAGIC:
        problems.append(f"magic {sb['magic']:#x}")
    if sb["blkszbits"] != 12:
        problems.append(f"block size 2^{sb['blkszbits']} (the EMUI 9.1 driver reads 4 KiB blocks only)")
    if sb["feature_incompat"] != 0:
        problems.append(f"incompatible feature bits {sb['feature_incompat']:#x} (the EMUI 9.1 driver knows none)")
    if sb["feature_compat"] & ~0x3:
        problems.append(f"compatible feature bits {sb['feature_compat']:#x} beyond sb_csum/mtime (LeaOS 21 uses 0x3)")
    if sb["blocks"] * 4096 != size:
        problems.append(f"superblock says {sb['blocks']} blocks, file is {size} bytes")
    if problems:
        sys.exit("EROFS image not in the EMUI 9.1 format: " + "; ".join(problems))
    if size > a.partition_bytes:
        sys.exit(f"the EROFS image ({size} bytes) does not fit the {a.partition_bytes}-byte system partition")
    free = a.partition_bytes - size
    if free < a.min_free_mb << 20:
        sys.exit(f"only {free / 2**20:.1f} MiB left in the partition (need {a.min_free_mb} MiB)")
    r = subprocess.run(["fsck.erofs", "--extract", a.out], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("fsck.erofs --extract (decompresses every file) failed:\n" + (r.stdout + r.stderr)[-3000:])
    digest = sha256_file(a.out)
    log(f"{a.out}: {size} bytes ({size / 2**20:.1f} MiB), {free / 2**20:.1f} MiB below the partition size, "
        f"sha256 {digest}")
    manifest = {}
    if a.base_manifest:
        with open(a.base_manifest) as f:
            manifest = json.load(f)
    manifest.update({
        "device": a.device,
        "device_label": a.device_label,
        "partition_bytes": a.partition_bytes,
        "image_bytes": size,
        "image_sha256": digest,
        # The rest of the partition is not part of the filesystem (EROFS is read-only).
        "free_bytes": free,
        "filesystem": "erofs",
        "erofs": {"mkfs": "mkfs.erofs " + " ".join(MKFS_OPTS + ["-T", str(ts), "-U", UUID]),
                  "erofs_utils": mkfs_version(mkfs_output), "feature_compat": sb["feature_compat"],
                  "feature_incompat": sb["feature_incompat"], "inodes": sb["inodes"], "blocks": sb["blocks"],
                  "timestamp": ts},
        "removed_for_device": removed,
        "pure_base": {"properties_unchanged": True, "converted_to": "erofs"},
    })
    if a.manifest_out:
        with open(a.manifest_out, "w") as f:
            json.dump(manifest, f, indent=2)
    return 0


def entry(path):
    st = os.lstat(path)
    try:
        names = os.listxattr(path, follow_symlinks=False)
        xattrs = tuple(sorted((n, os.getxattr(path, n, follow_symlinks=False).hex()) for n in names))
    except OSError:
        xattrs = None
    mode = st.st_mode
    if stat.S_ISLNK(mode):
        kind, body = "l", os.readlink(path)
    elif stat.S_ISDIR(mode):
        kind, body = "d", ""
    elif stat.S_ISREG(mode):
        kind, body = "f", sha256_file(path)
    else:
        kind, body = "o", f"{os.major(st.st_rdev)}:{os.minor(st.st_rdev)}" if (stat.S_ISCHR(mode) or stat.S_ISBLK(mode)) else ""
    return (kind, "%06o" % mode, st.st_uid, st.st_gid, body, xattrs)


def walk(root, skip=()):
    out = {}
    for d, dirs, files in os.walk(root):
        reld = os.path.relpath(d, root)
        keep = []
        for n in dirs:
            rel = n if reld == "." else f"{reld}/{n}"
            if rel in skip:
                continue
            keep.append(n)
            out[rel] = entry(os.path.join(d, n))
        dirs[:] = keep
        for n in files:
            rel = n if reld == "." else f"{reld}/{n}"
            if rel in skip:
                continue
            out[rel] = entry(os.path.join(d, n))
    return out


def cmd_compare(a):
    excludes = {rel_of(p) for p in a.exclude}
    for rel in excludes:
        if not os.path.lexists(os.path.join(a.base, rel)):
            sys.exit(f"--exclude /{rel}: no such path in the base")
    try:
        base = walk(a.base, excludes)
        img = walk(a.image_dir)
    except OSError as exc:
        detail = f"{exc.errno}: {exc.strerror or exc}" if exc.errno is not None else str(exc)
        path = f" at {exc.filename}" if exc.filename else ""
        sys.exit(f"EROFS comparison could not read the mounted image ({detail}{path})")
    leaked = sorted(k for k in img if any(k == e or k.startswith(e + "/") for e in excludes))
    added = sorted(set(img) - set(base))
    missing = sorted(set(base) - set(img))
    changed = sorted(k for k in set(base) & set(img) if base[k] != img[k])
    unreadable = sorted(k for k, v in base.items() if v[5] is None)
    labelled = sum(1 for v in img.values() if v[5] and any(n == "security.selinux" for n, _ in v[5]))
    caps = sorted(k for k, v in img.items() if v[5] and any(n == "security.capability" for n, _ in v[5]))
    props = read_props(a.image_dir)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    check("no excluded path in the image", not leaked, ", ".join(leaked[:10]))
    check("no path added to the base", not added, ", ".join(added[:10]))
    check("every base path kept (except the exclusions)", not missing, ", ".join(missing[:10]))
    check("every kept path identical to the base (type, mode, owner, group, content or link target, "
          "extended attributes)", not changed,
          "; ".join(f"{k}: {base[k][:4]} -> {img[k][:4]}" for k in changed[:5]))
    check("extended attributes readable on every base path", not unreadable, ", ".join(unreadable[:10]))
    check("SELinux labels present", labelled >= len(img) * 0.99, f"{labelled} of {len(img)} paths")
    if a.expect_release:
        check(f"Android {a.expect_release}", props.get("ro.build.version.release") == a.expect_release,
              props.get("ro.build.version.release", ""))
    if a.expect_sdk:
        check(f"SDK {a.expect_sdk}", props.get("ro.build.version.sdk") == a.expect_sdk, props.get("ro.build.version.sdk", ""))
    if a.expect_security_patch:
        check("security patch level is the base's", props.get("ro.build.version.security_patch") == a.expect_security_patch,
              props.get("ro.build.version.security_patch", ""))
    exp = sorted(k for k in props if k.startswith("ro.experience."))
    check("no ro.experience.* properties", not exp, ", ".join(exp[:5]))
    su = [p for p in ("system/bin/su", "system/xbin/su", "system/bin/phh-su", "system/etc/init/su.rc") if p in img]
    check("no su", not su, ", ".join(su))
    for p in a.expect_present:
        check(f"present {p}", p.lstrip("/") in img)
    report = {
        "ok": all(c["ok"] for c in checks),
        "checks": checks,
        "info": {"paths": len(img), "with_selinux_label": labelled, "with_file_capabilities": caps,
                 "properties": {k: props.get(k, "") for k in (
                     "ro.build.version.release", "ro.build.version.sdk", "ro.build.version.security_patch",
                     "ro.system.build.fingerprint", "ro.system.build.date.utc", "ro.build.type", "ro.adb.secure",
                     "ro.debuggable", "ro.custom.version")},
                 "excluded": sorted("/" + e for e in excludes),
                 "tree_digest_sha256": hashlib.sha256(json.dumps(sorted(img.items())).encode()).hexdigest()},
        "note": "Static comparison of the EROFS image with the unmodified base; not a boot test.",
    }
    if a.report:
        with open(a.report, "w") as f:
            json.dump(report, f, indent=2)
    for c in checks:
        print(("ok   " if c["ok"] else "FAIL ") + c["check"] + (f" ({c['detail']})" if c["detail"] else ""))
    print(f"{sum(c['ok'] for c in checks)}/{len(checks)} checks passed; {len(img)} paths compared")
    return 0 if report["ok"] else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--src", required=True, help="the base system image, mounted read-only (system-as-root)")
    b.add_argument("--out", required=True)
    b.add_argument("--exclude", action="append", default=[], metavar="PATH")
    b.add_argument("--timestamp", type=int, help="fixed file time (default: the base's ro.system.build.date.utc)")
    b.add_argument("--partition-bytes", type=int, required=True)
    b.add_argument("--min-free-mb", type=int, default=0, help="space the image must leave in the partition")
    b.add_argument("--base-manifest", help="base-manifest.json (pe-pure-base-manifest.py) to extend")
    b.add_argument("--manifest-out")
    b.add_argument("--device", default="jkm-lx2")
    b.add_argument("--device-label", default="Huawei Y9 2019 (JKM-LX2)")
    c = sub.add_parser("compare")
    c.add_argument("--base", required=True, help="the base system image, mounted read-only")
    c.add_argument("--image-dir", required=True, help="the EROFS image, mounted read-only or extracted as root")
    c.add_argument("--exclude", action="append", default=[], metavar="PATH")
    c.add_argument("--expect-release")
    c.add_argument("--expect-sdk")
    c.add_argument("--expect-security-patch")
    c.add_argument("--expect-present", action="append", default=[], metavar="PATH")
    c.add_argument("--report")
    a = ap.parse_args()
    return cmd_build(a) if a.cmd == "build" else cmd_compare(a)


if __name__ == "__main__":
    sys.exit(main())

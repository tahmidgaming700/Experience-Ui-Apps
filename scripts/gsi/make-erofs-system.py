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
Then fsck.erofs --extract decompresses every file, and audit_emui91() reads the image as the 4.9
driver does (inode layouts, lcluster index, every LZ4 pcluster decoded with partial decoding over
the whole block, no uncompressed lcluster crossing a page) and fails the build on any difference.

Verification does not use the build machine's kernel: Linux 7.0 and later (GitHub's ubuntu-24.04
runners run 7.0.0-1020-azure) decode LZ4 only in the lz4_0padding layout (fs/erofs/decompressor.c:
z_erofs_fixup_insize() strips leading zeros, then LZ4_decompress_safe() must end exactly at the
end of the input), so reading this image through such a kernel fails with EUCLEAN ("Structure
needs cleaning") for nearly every compressed file. Linux 5.3-6.18 still read the legacy layout
(LZ4_decompress_safe_partial when the image has no 0padding), and the 4.9 driver cannot read the
0padding layout at all (it ignores the feature bits and decodes from byte 0 of the block), so no
image suits both; the comparison mounts the image with erofsfuse (erofs-utils' own reader).

  make-erofs-system.py build --src MOUNTED_BASE --out system.img --timestamp N \
      --partition-bytes 22573744128 [--exclude /system/...]... --base-manifest base.json \
      --manifest-out repack-manifest.json [--device jkm-lx2 --device-label ...]
  make-erofs-system.py compare --base MOUNTED_BASE --image-dir MOUNTED_OR_EXTRACTED_EROFS \
      [--exclude /system/...]... --report compare.json
  make-erofs-system.py audit --image system.img [--report audit.json]

Both run as root in CI (the base has files only root can read, and only root sees every
extended attribute). compare walks both trees and fails on any difference except the excluded
paths and timestamps.

Additions (the su builds, e.g. .github/workflows/jkm-lx2-personal-pixelos14.yml with su):
  build ... --add-manifest scripts/gsi/phh-su/manifest.json [--add-payload DIR]
  compare ... --add-manifest scripts/gsi/phh-su/manifest.json [--add-payload DIR]
--add-manifest is repeatable (the pe12.1-su/pe13-su builds add phh-su AND the preinstalled
Harmony Updater, scripts/gsi/updater-app/make-add-manifest.py); no path may be added twice.
The manifest is add-phh-su.py's (phh-su/manifest.json): "dirs" and "files" with path, mode, uid,
gid and SELinux label, and for files the payload file and its SHA-256. build checks every payload
file against its pin, refuses a base that already has any "refuse_if_present" path, and checks the
base's own SELinux policy: every statement of the manifest's policy fragment must already be in
plat_sepolicy.cil + system_ext_sepolicy.cil and the base's file_contexts must give every added path
the label the manifest pins (nothing in the policy is edited; a base that lacks any of it is
refused). It then writes the added files (content, mode, owner, group, and security.selinux as the
label plus a NUL, as Android's own images store it) into a staging tree in which every existing
ancestor directory is a copy of the base's (mode, owner, group, every extended attribute), mounts
the staging tree over the base as a read-only overlay (mount -t overlay -o ro,lowerdir=STAGE:BASE)
and builds the image from that. compare then expects exactly these paths in addition to the base,
each with the pinned content, mode, owner, group and label (no other extended attribute), and
every other path identical to the base as before.
  build/compare ... --add-manifest ... --system-date-utc-plus N
also raises ro.system.build.date.utc in /system/build.prop by N seconds (that one line; the file
keeps the base's mode, owner and extended attributes), so a build with additions and the plain
build of the same base do not share the date Experience Updater identifies an installed system by
(Selection.identify, InstallRecords.reconcile). compare then expects /system/build.prop to be the
base's with exactly that line raised.
  build/compare ... --add-manifest ... --system-prop-add KEY=VALUE [--system-prop-add ...]
also sets each KEY=VALUE in /system/build.prop (replacing an existing line for that key, or
appending a new one); everything else in the file is left byte-for-byte. The su builds use this for
the SurfaceFlinger background-blur props (the honest "liquid glass" translucency):
ro.surface_flinger.supports_background_blur=1 and ro.sf.blurs_are_expensive=1. compare then expects
/system/build.prop to carry exactly those values. Like --system-date-utc-plus, it needs
--add-manifest (build.prop is only restaged when the build has additions).
"""
import argparse
import ctypes
import ctypes.util
import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile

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


def _lz4():
    """liblz4 (installed with erofs-utils) for decoding each pcluster the way the 4.9 driver does."""
    for name in (ctypes.util.find_library("lz4"), "liblz4.so.1"):
        if not name:
            continue
        try:
            lib = ctypes.CDLL(name)
        except OSError:
            continue
        for fn in (lib.LZ4_decompress_safe_partial, lib.LZ4_decompress_safe):
            fn.restype = ctypes.c_int
        lib.LZ4_decompress_safe_partial.argtypes = [ctypes.c_char_p, ctypes.c_void_p] + [ctypes.c_int] * 3
        lib.LZ4_decompress_safe.argtypes = [ctypes.c_char_p, ctypes.c_void_p] + [ctypes.c_int] * 2
        return lib
    return None


def audit_emui91(image, lz4_blocks=None):
    """Read the image as the EMUI 9.1 kernels' EROFS driver (Huawei's 2018 one: Iceows' tree
    fs/erofs, unzip_vle.c and erofs_fs.h) does, without a mount, and return (summary, problems).

    That driver knows inode layouts 0-2 only (plain, legacy full-index compression, inline), reads the
    8-byte lcluster index at ALIGN(inode + xattrs, 8) + 16 with 4 KiB lclusters (sbi->clusterbits =
    blkszbits; it ignores the per-file map header and every feature bit), and decodes each 4 KiB
    pcluster with LZ4_decompress_safe_partial over the whole block, compressed data from byte 0 (no
    0padding). It BUG()s (z_erofs_vle_unzip: BUG_ON(grp->llen != llen)) on an uncompressed lcluster
    that starts inside a page and runs into the next one. Every regular file is checked for exactly
    these, and every LZ4 pcluster is decoded that way and must give its full length.

    It also counts the pclusters that Linux 7.0+ cannot decode: since 7.0 the driver always strips
    leading zeros and decodes with LZ4_decompress_safe (z_erofs_fixup_insize, __z_erofs_lz4_decompress),
    i.e. it reads LZ4 only in the 0padding layout, which the 4.9 driver cannot read. So a 7.0+ kernel
    mount of this image fails with EUCLEAN; that is expected and says nothing about the 4.9 driver.
    lz4_blocks, if a list, receives the block number of every LZ4 pcluster (for the tests).
    """
    lz4 = _lz4()
    problems = []
    if lz4 is None:
        return {}, ["liblz4 not found: cannot decode the pclusters"]
    sb = superblock(image)
    if sb["magic"] != EROFS_MAGIC or sb["blkszbits"] != 12:
        return {}, [f"not a 4 KiB-block EROFS image (magic {sb['magic']:#x}, blkszbits {sb['blkszbits']})"]
    if sb["feature_incompat"]:
        problems.append(f"incompatible feature bits {sb['feature_incompat']:#x} (the 4.9 driver ignores them "
                        "and would misread the image)")
    stats = {"inodes": 0, "regular_files": 0, "compressed_files": 0, "lclusters": 0,
             "lz4_pclusters": 0, "plain_pclusters": 0, "tail_shifted_plain_pclusters": 0, "eof_markers": 0,
             "lz4_pclusters_linux70_rejects": 0, "files_linux70_rejects": 0}

    def bad(msg):
        if len(problems) < 50:
            problems.append(msg)

    with open(image, "rb") as f:
        def read(pos, n):
            f.seek(pos)
            return f.read(n)

        raw_sb = read(1024, 128)
        meta_blk, = struct.unpack_from("<I", raw_sb, 40)
        root_nid, = struct.unpack_from("<H", raw_sb, 14)

        def inode(nid):
            iloc = meta_blk * 4096 + nid * 32
            ib = read(iloc, 64)
            fmt, xic, mode = struct.unpack_from("<HHH", ib, 0)
            ext = fmt & 1
            size = struct.unpack_from("<Q" if ext else "<I", ib, 8)[0]
            raw_blk, = struct.unpack_from("<I", ib, 16)
            end = iloc + (64 if ext else 32) + (12 + 4 * (xic - 1) if xic else 0)
            return {"layout": (fmt >> 1) & 7, "mode": mode, "size": size, "blk": raw_blk, "end": end}

        def flat_data(ino):
            nblocks = -(-ino["size"] // 4096)
            if ino["layout"] == 0:
                return read(ino["blk"] * 4096, ino["size"])
            full = (nblocks - 1) * 4096
            return read(ino["blk"] * 4096, full) + read(ino["end"], ino["size"] - full)

        def lz4_file(path, ino):
            n_l = -(-ino["size"] // 4096)
            hpos = (ino["end"] + 7) & ~7
            if read(hpos, 8) != bytes(8):
                bad(f"{path}: map header {read(hpos, 8).hex()} (the 4.9 driver ignores it: needs 4 KiB "
                    "lclusters, LZ4, no big pcluster/tail packing/fragments)")
                return
            raw = read(hpos + 16, 8 * n_l)
            heads = []
            for lcn in range(n_l):
                adv, cofs, u = struct.unpack_from("<HHI", raw, 8 * lcn)
                t = adv & 3
                stats["lclusters"] += 1
                if adv & ~3 or t == 3:
                    bad(f"{path}: lcluster {lcn} advise {adv:#x} (the 4.9 driver knows types 0-2 only)")
                elif t == 2:
                    d0 = u & 0xFFFF
                    if not d0 or d0 > lcn or d0 & 0x800:
                        bad(f"{path}: lcluster {lcn} NONHEAD delta0 {d0}")
                elif t == 0 and lcn == n_l - 1 and lcn * 4096 + cofs == ino["size"] and cofs and not u:
                    stats["eof_markers"] += 1      # mkfs's end-of-file index: where the last extent ends
                    heads.append((ino["size"], None, 0))
                elif cofs >= 4096 or (lcn == 0 and cofs) or not 0 < u < sb["blocks"]:
                    bad(f"{path}: lcluster {lcn} clusterofs {cofs} blkaddr {u}")
                else:
                    heads.append((lcn * 4096 + cofs, t, u))
            rejects = 0
            for k, (la, t, blk) in enumerate(heads):
                llen = (heads[k + 1][0] if k + 1 < len(heads) else ino["size"]) - la
                if t is None:
                    continue
                if llen <= 0:
                    bad(f"{path}: empty extent at {la}")
                    continue
                if t == 0:
                    stats["plain_pclusters"] += 1
                    if la % 4096:
                        stats["tail_shifted_plain_pclusters"] += 1
                        if la // 4096 != (la + llen - 1) // 4096:
                            bad(f"{path}: uncompressed lcluster at {la} runs into the next page "
                                "(BUG_ON in the 4.9 driver's z_erofs_vle_unzip)")
                    if llen > 4096:
                        bad(f"{path}: uncompressed lcluster at {la} holds {llen} bytes")
                    continue
                stats["lz4_pclusters"] += 1
                if lz4_blocks is not None:
                    lz4_blocks.append(blk)
                src = read(blk * 4096, 4096)
                out = ctypes.create_string_buffer(llen)
                if lz4.LZ4_decompress_safe_partial(src, out, 4096, llen, llen) != llen:
                    bad(f"{path}: LZ4 pcluster at block {blk} (offset {la}) does not decode to {llen} bytes")
                body = src.lstrip(b"\0")
                if not body or lz4.LZ4_decompress_safe(body, out, len(body), llen) != llen:
                    rejects += 1
            stats["lz4_pclusters_linux70_rejects"] += rejects
            stats["files_linux70_rejects"] += bool(rejects)

        seen, todo = set(), [(root_nid, "")]
        while todo:
            nid, path = todo.pop()
            if nid in seen:
                continue
            seen.add(nid)
            stats["inodes"] += 1
            ino = inode(nid)
            kind = stat.S_IFMT(ino["mode"])
            if ino["layout"] not in (0, 1, 2) or (ino["layout"] == 1 and kind != stat.S_IFREG):
                bad(f"/{path}: inode layout {ino['layout']} (the 4.9 driver knows 0 plain, 1 legacy "
                    "full-index compression, 2 inline)")
                continue
            if kind == stat.S_IFREG:
                stats["regular_files"] += 1
                if ino["layout"] == 1:
                    stats["compressed_files"] += 1
                    lz4_file("/" + path, ino)
            elif kind == stat.S_IFDIR:
                data = flat_data(ino)
                for off in range(0, len(data), 4096):
                    blk = data[off:off + 4096]
                    count = struct.unpack_from("<H", blk, 8)[0] // 12
                    ents = [struct.unpack_from("<QHB", blk, 12 * i) for i in range(count)]
                    for i, (cnid, nameoff, _ft) in enumerate(ents):
                        name = blk[nameoff:ents[i + 1][1] if i + 1 < count else len(blk)].split(b"\0")[0]
                        if name not in (b".", b".."):
                            todo.append((cnid, (path + "/" if path else "") + name.decode(errors="replace")))
    if stats["inodes"] != sb["inodes"]:
        bad(f"walked {stats['inodes']} inodes, the superblock has {sb['inodes']}")
    return stats, problems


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


# ---------------------------------------------------------------------------------------------
# additions (--add-manifest): files added on top of the base, e.g. phh su
# ---------------------------------------------------------------------------------------------

def _phh_su_module():
    """scripts/gsi/add-phh-su.py, for its CIL and file_contexts helpers (read-only use)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "add-phh-su.py")
    spec = importlib.util.spec_from_file_location("add_phh_su", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_additions(manifest_path, payload=None):
    """The additions of an add-phh-su.py style manifest: a list of dicts with rel (path relative
    to the image root), kind ("d" or "f"), mode (int), uid, gid, selinux and, for files, src and
    sha256. Every payload file must match its pinned SHA-256 and size."""
    with open(manifest_path) as f:
        man = json.load(f)
    payload = payload or os.path.dirname(os.path.abspath(manifest_path))
    out = []
    for kind, key in (("d", "dirs"), ("f", "files")):
        for e in man.get(key, []):
            rel = rel_of(e["path"])
            if not re.fullmatch(r"[0-7]{3,4}", str(e["mode"])) or not str(e.get("selinux", "")).startswith("u:object_r:"):
                raise SystemExit(f"--add-manifest: {e['path']}: bad mode or SELinux label")
            a = {"rel": rel, "path": "/" + rel, "kind": kind, "mode": int(str(e["mode"]), 8), "uid": int(e["uid"]),
                 "gid": int(e["gid"]), "selinux": e["selinux"]}
            if kind == "f":
                src = os.path.join(payload, e["payload"])
                if not os.path.isfile(src):
                    raise SystemExit(f"--add-manifest: payload file missing: {src}")
                got = sha256_file(src)
                if got != e["sha256"] or os.path.getsize(src) != e["size"]:
                    raise SystemExit(f"--add-manifest: {src} has SHA-256 {got} / {os.path.getsize(src)} bytes, "
                                     f"pinned {e['sha256']} / {e['size']}")
                a.update(src=src, sha256=e["sha256"], bytes=e["size"])
            out.append(a)
    rels = [a["rel"] for a in out]
    if len(set(rels)) != len(rels):
        raise SystemExit("--add-manifest lists a path twice")
    for a in out:
        parent = os.path.dirname(a["rel"])
        # A new path's parent is the base's or another addition (dirs come first in the list).
        if any(b["rel"] == parent and b["kind"] != "d" for b in out):
            raise SystemExit(f"--add-manifest: the parent of {a['path']} is a file")
    return man, out, payload


def load_all_additions(manifest_paths, payload_paths):
    """Load one or more add-phh-su.py style manifests (each paired with its --add-payload by
    position; a manifest with no payload uses its own directory). Returns (triples, merged):
    triples is a list of (manifest, adds, payload) and merged is every manifest's adds together,
    checked across the union for a path added twice and for an addition whose parent is an added
    file. One manifest behaves exactly as load_additions did."""
    payload_paths = payload_paths or []
    triples = [load_additions(mp, payload_paths[i] if i < len(payload_paths) else None)
               for i, mp in enumerate(manifest_paths)]
    merged = [x for (_, a_list, _) in triples for x in a_list]
    rels = [x["rel"] for x in merged]
    if len(set(rels)) != len(rels):
        dup = sorted({r for r in rels if rels.count(r) > 1})
        raise SystemExit("--add-manifest: more than one manifest adds " + ", ".join("/" + r for r in dup))
    for x in merged:
        parent = os.path.dirname(x["rel"])
        if any(b["rel"] == parent and b["kind"] != "d" for b in merged):
            raise SystemExit(f"--add-manifest: the parent of {x['path']} is a file")
    return triples, merged


def label_value(label):
    """security.selinux as Android's images store it: the context and a NUL."""
    return label.encode() + b"\0"


def check_base_for_additions(src, man, adds, payload, replaced=()):
    """Refuse a base that already has any of the paths, or whose SELinux policy does not already
    carry the additions' policy (statements and file labels). Returns a report dict.

    [replaced] holds the rels of file additions that are also --exclude'd: those intentionally
    replace the base's file at that path, so the base already having them is allowed."""
    present = [p for p in man.get("refuse_if_present", []) if os.path.lexists(os.path.join(src, rel_of(p)))]
    if present:
        raise SystemExit("the base already has: " + ", ".join(present))
    for a in adds:
        full = os.path.join(src, a["rel"])
        if a["kind"] == "f" and os.path.lexists(full) and a["rel"] not in replaced:
            raise SystemExit(f"the base already has {a['path']}")
        if a["kind"] == "d" and os.path.lexists(full):
            raise SystemExit(f"the base already has the directory {a['path']} (only new directories can be added)")
        parent = os.path.dirname(a["rel"])
        if not os.path.isdir(os.path.join(src, parent)) and not any(b["rel"] == parent for b in adds):
            # A directory made up on the way would have no label, owner or mode of its own.
            raise SystemExit(f"{a['path']}: /{parent} is neither in the base nor an added directory")
        while parent:
            p = os.path.join(src, parent)
            if os.path.lexists(p) and (os.path.islink(p) or not os.path.isdir(p)):
                raise SystemExit(f"{a['path']}: /{parent} in the base is not a directory")
            parent = os.path.dirname(parent)
    report = {"policy_checked": False}
    pol = man.get("policy")
    if not pol:
        return report
    phh = _phh_su_module()

    def read(rel):
        try:
            with open(os.path.join(src, rel), "rb") as f:
                return f.read().decode("utf-8", "replace")
        except OSError:
            return None
    plat = read("system/etc/selinux/plat_sepolicy.cil")
    sx = read("system/system_ext/etc/selinux/system_ext_sepolicy.cil")
    if plat is None or sx is None:
        raise SystemExit("the base has no plat_sepolicy.cil or system_ext_sepolicy.cil")
    plat_stmts = set(phh.cil_statements(plat))
    for t in pol.get("plat_types_required", []):
        if f"(type {t})" not in plat_stmts:
            raise SystemExit(f"the base's plat_sepolicy.cil does not declare type {t}")
    with open(os.path.join(payload, pol["fragment"])) as f:
        frag_text = f.read()
    if hashlib.sha256(frag_text.encode()).hexdigest() != pol["fragment_sha256"]:
        raise SystemExit(f"{pol['fragment']} differs from its pinned SHA-256")
    frag = phh.cil_statements(frag_text)
    missing = phh.missing_statements(frag, [plat, sx])
    if missing:
        raise SystemExit(f"the base's SELinux policy lacks {len(missing)} of the {len(frag)} statements of "
                         f"{pol['fragment']} (this tool never edits the policy), e.g. {missing[0][:160]}")
    fc = phh.parse_file_contexts((read("system/etc/selinux/plat_file_contexts") or "") + "\n" +
                                 (read("system/system_ext/etc/selinux/system_ext_file_contexts") or ""))
    labels = {}
    for a in adds:
        ctx, line = phh.fc_lookup(fc, a["path"], "dir" if a["kind"] == "d" else "file")
        if ctx != a["selinux"]:
            raise SystemExit(f"the base's file_contexts label {a['path']} {ctx}, the manifest pins {a['selinux']}: "
                             "a relabel on the phone would change it")
        labels[a["path"]] = line
    return {"policy_checked": True, "fragment_statements": len(frag), "missing_statements": 0,
            "file_contexts": labels}


DATE_PROP = b"ro.system.build.date.utc="


def raised_build_prop(data, plus):
    """(new bytes, old date, new date): /system/build.prop with ro.system.build.date.utc + plus.
    Exactly one such line with a positive integer is required; nothing else changes."""
    lines = data.split(b"\n")
    idx = [i for i, line in enumerate(lines) if line.startswith(DATE_PROP)]
    if len(idx) != 1:
        raise SystemExit(f"/system/build.prop has {len(idx)} ro.system.build.date.utc lines (need exactly one)")
    value = lines[idx[0]][len(DATE_PROP):].rstrip(b"\r")
    if not value.isdigit() or int(value) <= 0:
        raise SystemExit(f"/system/build.prop: ro.system.build.date.utc={value!r} is not a positive integer")
    old = int(value)
    lines[idx[0]] = DATE_PROP + str(old + plus).encode() + lines[idx[0]][len(DATE_PROP) + len(value):]
    return b"\n".join(lines), old, old + plus


PROP_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")


def parse_prop_add(item):
    """"key=value" -> (key, value), with an Android-style property name and a one-line value."""
    if "=" not in item:
        raise SystemExit(f"--system-prop-add {item!r}: must be key=value")
    key, _, value = item.partition("=")
    key = key.strip()
    if not PROP_NAME_RE.match(key):
        raise SystemExit(f"--system-prop-add {item!r}: {key!r} is not a valid property name")
    if "\n" in value or "\r" in value:
        raise SystemExit(f"--system-prop-add {item!r}: the value must be a single line")
    return key, value


def prop_added_build_prop(data, items):
    """(new bytes, [(key, value), ...]): /system/build.prop with each key set to value. An existing
    line for the key is replaced in place (exactly one may exist); a new key is appended. Everything
    else is left byte-for-byte as it was, including the trailing newline."""
    lines = data.split(b"\n")
    applied = []
    for item in items:
        key, value = parse_prop_add(item)
        prefix = key.encode() + b"="
        new_line = prefix + value.encode()
        idx = [i for i, ln in enumerate(lines) if ln.startswith(prefix)]
        if len(idx) > 1:
            raise SystemExit(f"--system-prop-add: /system/build.prop already has {len(idx)} "
                             f"{key}= lines")
        if idx:
            lines[idx[0]] = new_line
        elif lines and lines[-1] == b"":
            lines.insert(len(lines) - 1, new_line)   # keep the file's trailing newline
        else:
            lines.append(new_line)
        applied.append((key, value))
    return b"\n".join(lines), applied


def copy_meta(src, dst):
    """Mode, owner, group and every extended attribute of src onto dst (both directories, or both
    regular files)."""
    st = os.lstat(src)
    os.chown(dst, st.st_uid, st.st_gid)
    os.chmod(dst, stat.S_IMODE(st.st_mode))
    for n in os.listxattr(dst):
        os.removexattr(dst, n)
    for n in os.listxattr(src, follow_symlinks=False):
        os.setxattr(dst, n, os.getxattr(src, n, follow_symlinks=False))


def stage_additions(src, adds, stage):
    """Write the additions into stage, with copies of the base's ancestor directories."""
    ancestors = set()
    for a in adds:
        parent = os.path.dirname(a["rel"])
        while True:
            if os.path.isdir(os.path.join(src, parent)) and not os.path.islink(os.path.join(src, parent)):
                ancestors.add(parent)
            if not parent:
                break
            parent = os.path.dirname(parent)
    for rel in sorted(ancestors):
        os.makedirs(os.path.join(stage, rel), exist_ok=True)
    for a in adds:
        p = os.path.join(stage, a["rel"])
        if a["kind"] == "d":
            os.makedirs(p, exist_ok=True)
        else:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            shutil.copyfile(a["src"], p)
    for a in sorted(adds, key=lambda a: a["rel"].count("/"), reverse=True):
        p = os.path.join(stage, a["rel"])
        os.chown(p, a["uid"], a["gid"])
        os.chmod(p, a["mode"])   # after chown, which clears set-user-ID
        for n in os.listxattr(p):
            os.removexattr(p, n)
        os.setxattr(p, "security.selinux", label_value(a["selinux"]))
    for rel in sorted(ancestors, key=lambda r: r.count("/"), reverse=True):
        copy_meta(os.path.join(src, rel), os.path.join(stage, rel))


def overlay_mount(stage, src, merged):
    for p in (stage, src):
        if any(c in p for c in ":,\\"):
            raise SystemExit(f"{p}: the overlay mount cannot take ':', ',' or '\\' in a path")
    r = subprocess.run(["mount", "-t", "overlay", "overlay", "-o", f"ro,lowerdir={stage}:{src}", merged],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit("cannot mount the additions over the base (overlayfs, needs root): " + (r.stdout + r.stderr).strip())


def addition_entry(a):
    """What compare's entry() must read for an addition in the image."""
    kind = "d" if a["kind"] == "d" else "f"
    mode = (stat.S_IFDIR if kind == "d" else stat.S_IFREG) | a["mode"]
    return (kind, "%06o" % mode, a["uid"], a["gid"], a.get("sha256", ""),
            (("security.selinux", label_value(a["selinux"]).hex()),))


def addition_checks(img, adds):
    """(set of expected added paths, list of (check name, ok, detail)) for compare."""
    wrong = [a["path"] for a in adds if img.get(a["rel"]) != addition_entry(a)]
    absent = [a["path"] for a in adds if a["rel"] not in img]
    return {a["rel"] for a in adds}, [
        ("every addition present", not absent, ", ".join(absent)),
        ("every addition as pinned (type, mode, owner, group, content, SELinux label and no other "
         "extended attribute)", not wrong, ", ".join(wrong[:10])),
    ]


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
    adds, triples, add_reports, date_change, replaced = [], [], [], None, set()
    prop_changes = []
    if a.system_date_utc_plus and not a.add_manifest:
        sys.exit("--system-date-utc-plus is only for a build with --add-manifest")
    if a.system_prop_add and not a.add_manifest:
        sys.exit("--system-prop-add is only for a build with --add-manifest")
    if a.system_date_utc_plus < 0:
        sys.exit("--system-date-utc-plus must not be negative")
    if a.add_manifest:
        triples, adds = load_all_additions(a.add_manifest, a.add_payload)
        # A path that is both --exclude'd and added by a manifest is a REPLACEMENT: the base's file
        # at that path is dropped and the addition takes its place (the overlay already shadows the
        # base's with the staged file, so the replaced path must NOT go to mkfs --exclude-path, else
        # the addition is removed too). An addition *under* an excluded directory is still an error.
        for x in adds:
            for e in excludes:
                if x["rel"] == e:
                    if x["kind"] != "f":
                        sys.exit(f"{x['path']}: only a file addition can replace an excluded path")
                    replaced.add(e)
                elif x["rel"].startswith(e + "/"):
                    sys.exit(f"{x['path']} is added under the excluded /{e}")
        add_reports = [check_base_for_additions(src, m, a_list, pay, replaced) for (m, a_list, pay) in triples]
    if replaced:
        # A replaced path is not "removed" (it keeps a file, the addition's); drop it from that report.
        removed = [r for r in removed if r["path"].lstrip("/") not in replaced]
        for e in sorted(replaced):
            log(f"replace /{e} with the addition at that path")
    if os.path.exists(a.out):
        os.remove(a.out)
    tmp = tempfile.mkdtemp(prefix="erofs-add-", dir=os.path.dirname(os.path.abspath(a.out))) if adds else None
    merged = None
    try:
        tree = src
        if adds:
            stage, merged = os.path.join(tmp, "stage"), os.path.join(tmp, "merged")
            os.mkdir(stage)
            os.mkdir(merged)
            stage_additions(src, adds, stage)
            if a.system_date_utc_plus or a.system_prop_add:
                bp = os.path.join(src, "system", "build.prop")
                with open(bp, "rb") as f:
                    data = f.read()
                if a.system_date_utc_plus:
                    data, old, new = raised_build_prop(data, a.system_date_utc_plus)
                    date_change = {"file": "/system/build.prop", "property": "ro.system.build.date.utc",
                                   "base": old, "image": new}
                    log(f"ro.system.build.date.utc {old} -> {new} in /system/build.prop")
                if a.system_prop_add:
                    base_props = parse_props(data.decode("utf-8", "replace"))
                    data, applied = prop_added_build_prop(data, a.system_prop_add)
                    for k, v in applied:
                        prop_changes.append({"file": "/system/build.prop", "property": k, "value": v,
                                             "action": "replaced" if k in base_props else "added"})
                        log(f"set {k}={v} in /system/build.prop ({prop_changes[-1]['action']})")
                with open(os.path.join(stage, "system", "build.prop"), "wb") as f:
                    f.write(data)
                copy_meta(bp, os.path.join(stage, "system", "build.prop"))
            overlay_mount(stage, src, merged)
            tree = merged
            for x in adds:
                log(f"add {x['path']} ({x['mode']:04o} {x['uid']}:{x['gid']} {x['selinux']})")
        # --exclude-path takes the path relative to the source directory (erofs-utils 1.7).
        cmd = ["mkfs.erofs", *MKFS_OPTS, "-T", str(ts), "-U", UUID]
        cmd += [f"--exclude-path={rel}" for rel in excludes if rel not in replaced]
        cmd += [a.out, tree + "/"]
        log(" ".join(cmd))
        r = subprocess.run(cmd, capture_output=True, text=True)
    finally:
        if merged and os.path.ismount(merged):
            subprocess.run(["umount", merged], check=False)
        if tmp and not (merged and os.path.ismount(merged)):
            shutil.rmtree(tmp, ignore_errors=True)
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
    audit, audit_problems = audit_emui91(a.out)
    if audit_problems:
        sys.exit("the EMUI 9.1 (4.9) EROFS driver would not read this image:\n  " + "\n  ".join(audit_problems))
    log(f"EMUI 9.1 driver audit: {audit['compressed_files']} compressed files, {audit['lz4_pclusters']} LZ4 "
        f"pclusters decoded as the 4.9 driver does, {audit['plain_pclusters']} uncompressed "
        f"({audit['tail_shifted_plain_pclusters']} starting inside a page, none crossing one); "
        f"Linux 7.0+ would reject {audit['lz4_pclusters_linux70_rejects']} pclusters "
        f"in {audit['files_linux70_rejects']} files (no 0padding)")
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
                  "timestamp": ts, "emui91_driver_audit": dict(audit, ok=True)},
        "removed_for_device": removed,
        "pure_base": {"properties_unchanged": True, "converted_to": "erofs"},
    })
    if adds:
        def paths_of(a_list):
            return [{k: x[k] for k in ("path", "uid", "gid", "selinux", "sha256", "bytes") if k in x}
                    | {"type": "dir" if x["kind"] == "d" else "file", "mode": "%04o" % x["mode"]} for x in a_list]
        per = []
        for mp, (m, a_list, _), rep in zip(a.add_manifest, triples, add_reports):
            s = m.get("source") or {}
            per.append({
                "manifest": os.path.relpath(os.path.abspath(mp)),
                "source": s.get("url"),
                "source_sha256": s.get("xz_sha256"),
                "paths": paths_of(a_list),
                "bytes": sum(x.get("bytes", 0) for x in a_list),
                "policy": rep,
            })
        # Top-level fields describe the first manifest (back-compatible with a single --add-manifest);
        # "paths"/"bytes" are the union, and "manifests" details each one.
        manifest["added"] = {**per[0], "paths": paths_of(adds),
                             "bytes": sum(x.get("bytes", 0) for x in adds), "manifests": per}
        manifest["pure_base"]["added_files"] = len([x for x in adds if x["kind"] == "f"])
    if date_change or prop_changes:
        # Properties changed: the date (Experience Updater tells this build from the plain one by
        # it) and/or the added build.prop lines (e.g. the SurfaceFlinger background-blur props).
        manifest["pure_base"]["properties_unchanged"] = False
        manifest["pure_base"]["changed_properties"] = ([date_change] if date_change else []) + prop_changes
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
    base = walk(a.base, excludes)
    img = walk(a.image_dir)
    # The su build's additions (--add-manifest, repeatable): these paths are expected on top of the base.
    adds = load_all_additions(a.add_manifest, a.add_payload)[1] if a.add_manifest else []
    expected_adds, add_checks = addition_checks(img, adds)
    date_change = None
    prop_adds = []
    if a.system_date_utc_plus or a.system_prop_add:
        # Expected: the base's /system/build.prop with only ro.system.build.date.utc raised and/or
        # the given key=value lines set; nothing else changed.
        with open(os.path.join(a.base, "system", "build.prop"), "rb") as f:
            data = f.read()
        if a.system_date_utc_plus:
            data, old, new = raised_build_prop(data, a.system_date_utc_plus)
            date_change = (old, new)
        if a.system_prop_add:
            data, prop_adds = prop_added_build_prop(data, a.system_prop_add)
        bp = base.get("system/build.prop")
        if bp is not None:
            base["system/build.prop"] = bp[:4] + (hashlib.sha256(data).hexdigest(),) + bp[5:]
    # A path that is both excluded and re-added (a replacement) is expected in the image: it is in
    # expected_adds, so it is not a leak of the base's excluded file.
    leaked = sorted(k for k in img if k not in expected_adds
                    and any(k == e or k.startswith(e + "/") for e in excludes))
    added = sorted(set(img) - set(base) - expected_adds)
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
    # ro.experience.* keys are forbidden UNLESS this compare was explicitly given them as
    # --system-prop-add (the EarthOS branding build): each given key is separately verified
    # byte-level above (the expected build.prop hash and the per-key checks), so this narrows the
    # forbidden set to exactly the declared keys — it never silently loosens the check.
    expected_exp = sorted(k for k, _ in prop_adds if k.startswith("ro.experience."))
    exp = sorted(k for k in props if k.startswith("ro.experience.") and k not in expected_exp)
    check("no ro.experience.* properties"
          + (f" beyond the --system-prop-add keys ({', '.join(expected_exp)})" if expected_exp else ""),
          not exp, ", ".join(exp[:5]))
    su = [p for p in ("system/bin/su", "system/xbin/su", "system/bin/phh-su", "system/etc/init/su.rc")
          if p in img and p not in expected_adds]
    check("no su" + (" other than the additions" if adds else ""), not su, ", ".join(su))
    for name, ok, detail in add_checks:
        check(name, ok, detail)
    if date_change:
        got = props.get("ro.system.build.date.utc", "")
        check(f"ro.system.build.date.utc raised from {date_change[0]} to {date_change[1]} (the rest of "
              "/system/build.prop as the base's)", got == str(date_change[1]), got)
    for k, v in prop_adds:
        check(f"{k}={v} in /system/build.prop", props.get(k, "") == v, props.get(k, ""))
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
                 "added": sorted("/" + r for r in expected_adds),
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


def cmd_audit(a):
    stats, problems = audit_emui91(a.image)
    report = {"ok": not problems, "problems": problems, "info": stats}
    if a.report:
        with open(a.report, "w") as f:
            json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2))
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
    b.add_argument("--add-manifest", action="append", default=[], metavar="MANIFEST",
                   help="add the files of this add-phh-su.py style manifest (repeatable, e.g. scripts/gsi/phh-su/manifest.json)")
    b.add_argument("--add-payload", action="append", default=[], metavar="DIR",
                   help="payload directory for the matching --add-manifest by position (default: each manifest's own directory)")
    b.add_argument("--system-date-utc-plus", type=int, default=0, metavar="SECONDS",
                   help="with --add-manifest: raise ro.system.build.date.utc in /system/build.prop by SECONDS")
    b.add_argument("--system-prop-add", action="append", default=[], metavar="KEY=VALUE",
                   help="with --add-manifest: set KEY=VALUE in /system/build.prop (replace an existing "
                        "line or append; repeatable), e.g. ro.surface_flinger.supports_background_blur=1")
    c = sub.add_parser("compare")
    c.add_argument("--base", required=True, help="the base system image, mounted read-only")
    c.add_argument("--image-dir", required=True, help="the EROFS image, mounted read-only or extracted as root")
    c.add_argument("--exclude", action="append", default=[], metavar="PATH")
    c.add_argument("--expect-release")
    c.add_argument("--expect-sdk")
    c.add_argument("--expect-security-patch")
    c.add_argument("--expect-present", action="append", default=[], metavar="PATH")
    c.add_argument("--add-manifest", action="append", default=[], metavar="MANIFEST",
                   help="the --add-manifest(s) the image was built with: these paths are expected (repeatable)")
    c.add_argument("--add-payload", action="append", default=[], metavar="DIR")
    c.add_argument("--system-date-utc-plus", type=int, default=0, metavar="SECONDS",
                   help="the build's --system-date-utc-plus: /system/build.prop is expected with that date")
    c.add_argument("--system-prop-add", action="append", default=[], metavar="KEY=VALUE",
                   help="the build's --system-prop-add(s): /system/build.prop is expected with each KEY=VALUE set")
    c.add_argument("--report")
    d = sub.add_parser("audit", help="check an image against the EMUI 9.1 (4.9) EROFS driver (no mount)")
    d.add_argument("--image", required=True)
    d.add_argument("--report")
    a = ap.parse_args()
    return {"build": cmd_build, "compare": cmd_compare, "audit": cmd_audit}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())

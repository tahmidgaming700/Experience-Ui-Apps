#!/usr/bin/env python3
"""Build the TWRP zips of Altura OS Mobile for the Huawei Y9 2019 (design section 4.3).

  make-zips.py --kernel K.img --rootfs rootfs.img --home home.img --out DIR
               [--version 1.0] [--piece-mib 128] [--part-limit-mib 1900]
               [--kernel-release 4.9.148-altura-os] [--installer-dir mobile/y9-os/installer]

Writes into DIR:
  AlturaOS-Mobile-Y9-<v>-install.zip         update-binary, mode "install", VERSION, build.json,
                                             kernel.img, home.img pieces, to-android.zip, RESTORE.txt
  AlturaOS-Mobile-Y9-<v>-rootfs-partK.zip    rootfs.img pieces (each part < --part-limit-mib MiB)
  AlturaOS-Mobile-Y9-<v>-to-android.zip      (built first; embedded in the install zip)
  AlturaOS-Mobile-Y9-<v>-to-altura.zip
  AlturaOS-Mobile-Y9-<v>-remove.zip
  zips.json                                  every zip with size and sha256

Deterministic: every entry is deflated (level 6) with the fixed time 2026-12-24 00:00 (UTC),
Unix attributes, sorted inputs; the same inputs give byte-identical zips. Part zips are filled
greedily with the measured compressed size of each piece. It refuses a kernel image that is not
a boot image or larger than the kernel partition, and any zip or entry of 2 GiB or more.
"""
import argparse
import hashlib
import json
import os
import sys
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
DATE = (2026, 12, 24, 0, 0, 0)
LEVEL = 6
MIB = 1 << 20
TWO_GIB = 2 << 30
KERN_PART_BYTES = 25165824
CHUNK = 4 * MIB


def die(msg):
    sys.exit(f"make-zips: {msg}")


def info(name, mode=0o644, size=0):
    zi = zipfile.ZipInfo(name, date_time=DATE)
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.create_system = 3
    zi.external_attr = (0o100000 | mode) << 16
    zi.file_size = size
    for attr in ("compress_level", "_compresslevel"):
        try:
            setattr(zi, attr, LEVEL)
        except AttributeError:
            pass
    return zi


class Zip:
    """A deterministic zip writer (entries in the order they are added)."""

    def __init__(self, path):
        self.path = path
        self.z = zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=LEVEL,
                                 allowZip64=True)

    def add_bytes(self, name, data, mode=0o644):
        if len(data) >= TWO_GIB:
            die(f"{name}: entry of 2 GiB or more")
        self.z.writestr(info(name, mode, len(data)), data)

    def add_range(self, name, src, offset, size):
        if size >= TWO_GIB:
            die(f"{name}: entry of 2 GiB or more")
        with open(src, "rb") as f, self.z.open(info(name, 0o644, size), "w") as w:
            f.seek(offset)
            left = size
            while left:
                b = f.read(min(CHUNK, left))
                if not b:
                    die(f"{src}: short read")
                w.write(b)
                left -= len(b)

    def close(self):
        self.z.close()


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(CHUNK), b""):
            h.update(b)
    return h.hexdigest()


def piece_facts(src, piece_bytes):
    """[(index, offset, size, sha256, deflated size)] for the pieces of src, and its sha256."""
    total = os.path.getsize(src)
    whole = hashlib.sha256()
    out = []
    with open(src, "rb") as f:
        i = 0
        off = 0
        while off < total or (total == 0 and i == 0):
            size = min(piece_bytes, total - off)
            h = hashlib.sha256()
            c = zlib.compressobj(LEVEL, zlib.DEFLATED, -15)
            clen = 0
            left = size
            while left:
                b = f.read(min(CHUNK, left))
                if not b:
                    die(f"{src}: short read")
                h.update(b)
                whole.update(b)
                clen += len(c.compress(b))
                left -= len(b)
            clen += len(c.flush())
            out.append((i, off, size, h.hexdigest(), clen))
            off += size
            i += 1
            if total == 0:
                break
    if len(out) > 1000:
        die(f"{src}: more than 1000 pieces")
    return out, whole.hexdigest()


def assign_parts(pieces, name, limit):
    """Greedy: pieces in order, a new part when the next one would reach the limit."""
    parts = [[]]
    used = 22 + 200  # end of central directory + part.json, roughly
    for p in pieces:
        entry = len(f"altura/{name}.{p[0]:03d}")
        cost = p[4] + 30 + entry + 46 + entry + 40
        if parts[-1] and used + cost >= limit:
            parts.append([])
            used = 22 + 200
        if 22 + 200 + cost >= limit:
            die(f"piece {p[0]} of {name} alone does not fit in a part zip")
        parts[-1].append(p)
        used += cost
    return parts


def read(path):
    with open(path, "rb") as f:
        return f.read()


def switch_zip(path, ub, mode, readme):
    z = Zip(path)
    z.add_bytes("META-INF/com/google/android/update-binary", ub, 0o755)
    z.add_bytes("META-INF/com/google/android/updater-script", b"# dummy\n")
    z.add_bytes("altura/mode", mode.encode() + b"\n")
    z.add_bytes("README.txt", readme)
    z.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--kernel", required=True)
    ap.add_argument("--rootfs", required=True)
    ap.add_argument("--home", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--version", default="1.0")
    ap.add_argument("--piece-mib", type=int, default=128)
    ap.add_argument("--part-limit-mib", type=int, default=1900)
    ap.add_argument("--kernel-release", default="4.9.148-altura-os")
    ap.add_argument("--installer-dir", default=os.path.join(REPO, "mobile", "y9-os", "installer"))
    a = ap.parse_args(argv)

    if not (1 <= a.piece_mib <= 1024):
        die("--piece-mib must be 1..1024")
    if not (1 <= a.part_limit_mib < 2048):
        die("--part-limit-mib must be 1..2047")
    piece_bytes = a.piece_mib * MIB
    limit = a.part_limit_mib * MIB
    kern = read(a.kernel)
    if kern[:8] != b"ANDROID!":
        die(f"{a.kernel} is not an Android boot image")
    if len(kern) > KERN_PART_BYTES:
        die(f"{a.kernel} is {len(kern)} bytes, larger than the kernel partition ({KERN_PART_BYTES})")
    for p in (a.rootfs, a.home):
        if os.path.getsize(p) == 0:
            die(f"{p} is empty")
    inst = a.installer_dir
    ub = read(os.path.join(inst, "update-binary"))
    restore = read(os.path.join(inst, "RESTORE.txt"))
    rd_install = read(os.path.join(inst, "README-install.txt"))
    rd_switch = read(os.path.join(inst, "README-switch.txt"))
    rd_remove = read(os.path.join(inst, "README-remove.txt"))

    os.makedirs(a.out, exist_ok=True)
    pre = f"AlturaOS-Mobile-Y9-{a.version}"
    n_install = f"{pre}-install.zip"
    n_to_android = f"{pre}-to-android.zip"
    n_to_altura = f"{pre}-to-altura.zip"
    n_remove = f"{pre}-remove.zip"

    rpieces, rsha = piece_facts(a.rootfs, piece_bytes)
    hpieces, hsha = piece_facts(a.home, piece_bytes)
    parts = assign_parts(rpieces, "rootfs.img", limit)
    part_names = [f"{pre}-rootfs-part{k + 1}.zip" for k in range(len(parts))]

    # 1. The to-android zip first: the install zip carries it.
    p_to_android = os.path.join(a.out, n_to_android)
    switch_zip(p_to_android, ub, "to-android", rd_switch)
    ta = read(p_to_android)

    # 2. build.json (one entry per line: the installer reads it with grep and sed).
    lines = [
        '{"format": 1, "product": "Altura OS Mobile", "device": "jkm", "version": "%s",' % a.version,
        ' "piece_bytes": {"value": %d},' % piece_bytes,
        ' "kernel_release": {"value": "%s"},' % a.kernel_release,
        ' "entries": {',
    ]
    ent = [
        ("kernel.img", {"size": len(kern), "sha256": hashlib.sha256(kern).hexdigest()}),
        ("rootfs.img", {"size": os.path.getsize(a.rootfs), "sha256": rsha, "pieces": len(rpieces)}),
        ("home.img", {"size": os.path.getsize(a.home), "sha256": hsha, "pieces": len(hpieces)}),
        ("to-android.zip", {"size": len(ta), "sha256": hashlib.sha256(ta).hexdigest()}),
        ("RESTORE.txt", {"size": len(restore), "sha256": hashlib.sha256(restore).hexdigest()}),
    ]
    for k, plist in enumerate(parts):
        for p in plist:
            ent.append((f"rootfs.img.{p[0]:03d}", {"size": p[2], "sha256": p[3], "zip": part_names[k]}))
    for p in hpieces:
        ent.append((f"home.img.{p[0]:03d}", {"size": p[2], "sha256": p[3], "zip": "self"}))
    for i, (k, v) in enumerate(ent):
        lines.append('  "%s": %s%s' % (k, json.dumps(v), "," if i < len(ent) - 1 else ""))
    lines.append(" }}")
    build_json = ("\n".join(lines) + "\n").encode()
    json.loads(build_json)

    # 3. The install zip.
    z = Zip(os.path.join(a.out, n_install))
    z.add_bytes("META-INF/com/google/android/update-binary", ub, 0o755)
    z.add_bytes("META-INF/com/google/android/updater-script", b"# dummy\n")
    z.add_bytes("altura/mode", b"install\n")
    z.add_bytes("altura/VERSION", a.version.encode() + b"\n")
    z.add_bytes("altura/build.json", build_json)
    z.add_bytes("altura/kernel.img", kern)
    for p in hpieces:
        z.add_range(f"altura/home.img.{p[0]:03d}", a.home, p[1], p[2])
    z.add_bytes("altura/to-android.zip", ta)
    z.add_bytes("altura/RESTORE.txt", restore)
    z.add_bytes("README.txt", rd_install)
    z.close()

    # 4. The rootfs part zips.
    for k, plist in enumerate(parts):
        z = Zip(os.path.join(a.out, part_names[k]))
        for p in plist:
            z.add_range(f"altura/rootfs.img.{p[0]:03d}", a.rootfs, p[1], p[2])
        pj = {"part": k + 1, "of": len(parts), "version": a.version,
              "pieces": [f"rootfs.img.{p[0]:03d}" for p in plist]}
        z.add_bytes("altura/part.json", (json.dumps(pj) + "\n").encode())
        z.close()

    # 5. The other switch zips.
    switch_zip(os.path.join(a.out, n_to_altura), ub, "to-altura", rd_switch)
    switch_zip(os.path.join(a.out, n_remove), ub, "remove", rd_remove)

    # 6. Size guards and zips.json.
    zips = []
    for name, role in ([(n_install, "install")] + [(n, "rootfs-part") for n in part_names]
                       + [(n_to_android, "to-android"), (n_to_altura, "to-altura"), (n_remove, "remove")]):
        path = os.path.join(a.out, name)
        size = os.path.getsize(path)
        if size >= TWO_GIB:
            die(f"{name} is {size} bytes (2 GiB or more)")
        if role == "rootfs-part" and size >= limit:
            die(f"{name} is {size} bytes, not below the part limit {limit}")
        zips.append({"name": name, "role": role, "size": size, "sha256": sha_file(path)})
    with open(os.path.join(a.out, "zips.json"), "w") as f:
        json.dump({"version": a.version, "piece_bytes": piece_bytes, "part_limit_bytes": limit,
                   "zips": zips}, f, indent=1, sort_keys=True)
        f.write("\n")
    for zz in zips:
        print(f"{zz['name']}: {zz['size']} bytes, sha256 {zz['sha256']}")


if __name__ == "__main__":
    main()

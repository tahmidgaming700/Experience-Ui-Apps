#!/usr/bin/env python3
"""SYNTHETIC test disks for the initramfs QEMU scenarios (TEST ONLY, never touches a real disk).

Private builder of the initramfs agent (design 6.1); works only on image FILES, without root:
  - a sparse GPT disk file with the JKM partition names of 5.2.4 (sfdisk on a file);
  - never-touch partitions filled with seeded random bytes;
  - f2fs userdata with mkfs.f2fs + sload.f2fs, ext4 with mkfs.ext4 -d, vfat with mtools,
    erofs with mkfs.erofs.
"""
import hashlib
import os
import random
import shutil
import subprocess

MIB = 1024 * 1024
# (name, MiB). userdata size is set per disk.
LAYOUT = [
    ("fastboot_a", 1), ("dts_a", 1), ("dto_a", 1), ("oeminfo", 1), ("nvme", 1),
    ("modemnvm_img", 1), ("misc", 1), ("bootfail_info", 1), ("rrecord", 1),
    ("erecovery_kernel_a", 1), ("erecovery_ramdisk_a", 1), ("vbmeta_a", 1), ("kernel_a", 2),
    ("recovery_ramdisk_a", 1), ("vendor_a", 8), ("odm_a", 4), ("cache", 2), ("system_a", 8),
    ("userdata", None),
]
NAMES = [n for n, _ in LAYOUT]
# left as stock by the protect step (kernel-written BFM/log partitions)
EXCEPT_RO = ("bootfail_info", "rrecord")


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, **kw).stdout


def random_bytes(size, seed):
    rnd = random.Random(seed)
    return rnd.randbytes(size)


def f2fs_image(srcdir, out, size_mib):
    with open(out, "wb") as fh:
        fh.truncate(size_mib * MIB)
    run(["mkfs.f2fs", "-q", "-f", "-l", "userdata", out])
    if srcdir:
        run(["sload.f2fs", "-f", srcdir, "-t", "/", out])


def ext4_image(srcdir, out, size_mib, label="altura-test"):
    if os.path.exists(out):
        os.unlink(out)
    env = dict(os.environ, E2FSPROGS_FAKE_TIME="1798070400")
    cmd = ["mkfs.ext4", "-q", "-F", "-L", label, "-E", "root_owner=0:0",
           "-U", "clear", "-O", "^has_journal" if size_mib < 8 else "has_journal"]
    if srcdir:
        cmd += ["-d", srcdir]
    run(cmd + [out, f"{size_mib}M"], env=env)


def vfat_image(srcdir, out, size_mib):
    with open(out, "wb") as fh:
        fh.truncate(size_mib * MIB)
    run(["mkfs.vfat", "-n", "SDCARD", out])
    for root, dirs, files in os.walk(srcdir):
        rel = os.path.relpath(root, srcdir)
        for d in sorted(dirs):
            target = "::/" + (d if rel == "." else f"{rel}/{d}")
            run(["mmd", "-i", out, target])
        for f in sorted(files):
            target = "::/" + (f if rel == "." else f"{rel}/{f}")
            run(["mcopy", "-i", out, os.path.join(root, f), target])


def erofs_image(srcdir, out):
    if os.path.exists(out):
        os.unlink(out)
    run(["mkfs.erofs", "-T1798070400", out, srcdir])


def make_disk(path, contents, userdata_mib=160, seed=20261225):
    """Create the GPT disk. contents: {name: bytes | path-of-image}; other partitions get seeded
    random bytes (misc: zeros). Returns {name: (offset, size)}."""
    sizes = [(n, (s if s is not None else userdata_mib)) for n, s in LAYOUT]
    total = 1 + sum(s for _, s in sizes) + 1
    with open(path, "wb") as fh:
        fh.truncate(total * MIB)
    script = "label: gpt\nfirst-lba: 2048\n"
    for n, s in sizes:
        script += f"size={s}MiB, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name={n}\n"
    run(["sfdisk", "-q", "--no-reread", "--no-tell-kernel", path], input=script)
    table = {}
    off = MIB
    for i, (n, s) in enumerate(sizes):
        table[n] = (off, s * MIB)
        off += s * MIB
    with open(path, "r+b") as fh:
        for i, (n, s) in enumerate(sizes):
            o, size = table[n]
            data = contents.get(n)
            if data is None:
                if n == "misc":
                    continue
                if n == "userdata":
                    continue
                data = random_bytes(size, seed + i)
            elif isinstance(data, str):
                with open(data, "rb") as img:
                    data = img.read()
            if len(data) > size:
                raise ValueError(f"{n}: {len(data)} bytes do not fit {size}")
            fh.seek(o)
            fh.write(data)
    return table


def read_part(path, table, name):
    o, size = table[name]
    with open(path, "rb") as fh:
        fh.seek(o)
        return fh.read(size)


def hash_parts(path, table):
    out = {}
    with open(path, "rb") as fh:
        for n, (o, size) in table.items():
            fh.seek(o)
            h = hashlib.sha256()
            left = size
            while left:
                chunk = fh.read(min(left, 4 * MIB))
                h.update(chunk)
                left -= len(chunk)
            out[n] = h.hexdigest()
    return out


def extract_part(path, table, name, out):
    o, size = table[name]
    with open(path, "rb") as src, open(out, "wb") as dst:
        src.seek(o)
        left = size
        while left:
            chunk = src.read(min(left, 4 * MIB))
            dst.write(chunk)
            left -= len(chunk)


def copy_tree(src, dst):
    shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=True)


def file_hashes(root, skip_top=None):
    """{relative path: sha256} of every regular file below root (skip_top: top-level dir)."""
    out = {}
    for base, dirs, files in os.walk(root):
        rel = os.path.relpath(base, root)
        if rel == "." and skip_top in dirs:
            dirs.remove(skip_top)
        for f in files:
            p = os.path.join(base, f)
            r = os.path.normpath(os.path.join(rel, f))
            with open(p, "rb") as fh:
                out["./" + r] = hashlib.sha256(fh.read()).hexdigest()
    return out

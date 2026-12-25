#!/usr/bin/env python3
"""Synthetic sparse GPT test disk with the JKM partition names (QEMU tests of Altura OS Mobile, Y9).

TEST ONLY. Nothing here touches a real phone or a real disk: every function works on an image FILE
(and, for the boot test, on a loop device of that file). Shared by the boot test
(scripts/y9-os/boottest.py) and, if it wants, the initramfs scenarios.

    make-test-disk.py create --out disk.img [--userdata-mib 256] [--vendor-dir DIR] [--seed N]
    make-test-disk.py hash --disk disk.img            # sha256 of every partition (JSON)
    make-test-disk.py table --disk disk.img           # partition table (JSON)

Layout (design 5.2.4): fastboot_a, dts_a, dto_a, oeminfo, nvme, modemnvm_img, misc, bootfail_info,
rrecord, erecovery_kernel_a, erecovery_ramdisk_a, vbmeta_a, kernel_a, recovery_ramdisk_a, vendor_a,
odm_a, cache, system_a, userdata. Sizes are small; the never-touch partitions hold seeded random
bytes, so any write shows up as a changed sha256. vendor_a (and odm_a) can hold an EROFS image of a
fake vendor tree (mobile/y9-os/qemu/fake-vendor, clearly labelled fake). userdata is empty here:
fill it with populate_userdata() (needs root for losetup/mount; no root needed for
userdata_image_unprivileged() + write_partition()).
"""
import argparse
import contextlib
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile

MIB = 1024 * 1024
# (name, size in MiB, content): random = seeded random bytes (never-touch), zero = all zero
LAYOUT = [
    ("fastboot_a", 1, "random"),
    ("dts_a", 1, "random"),
    ("dto_a", 1, "random"),
    ("oeminfo", 1, "random"),
    ("nvme", 1, "random"),
    ("modemnvm_img", 1, "random"),
    ("misc", 1, "zero"),
    ("bootfail_info", 1, "random"),
    ("rrecord", 1, "random"),
    ("erecovery_kernel_a", 1, "random"),
    ("erecovery_ramdisk_a", 1, "random"),
    ("vbmeta_a", 1, "random"),
    ("kernel_a", 2, "random"),
    ("recovery_ramdisk_a", 1, "random"),
    ("vendor_a", 16, "vendor"),
    ("odm_a", 4, "odm"),
    ("cache", 2, "random"),
    ("system_a", 16, "random"),
    ("userdata", None, "userdata"),
]
NAMES = [n for n, _, _ in LAYOUT]
# never-touch partitions whose sha256 must stay the same (everything but userdata)
PROTECTED = [n for n in NAMES if n != "userdata"]
# left read-write by the initramfs (kernel-written BFM/log partitions, D10 L2) and userdata
RW_ALLOWED = ("bootfail_info", "rrecord", "userdata")
FIXED_GUID = "A1B2C3D4-0000-4000-8000-0000000000"   # + 2 hex digits per partition
DISK_GUID = "A1B2C3D4-0000-4000-8000-00000000AAAA"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FAKE_VENDOR = os.path.join(ROOT, "mobile", "y9-os", "qemu", "fake-vendor")


def log(msg):
    print(f"[test-disk] {msg}", flush=True)


def df(path, label):
    """Print free space of the file system that holds path (the boot test logs it at each stage)."""
    st = shutil.disk_usage(os.path.dirname(os.path.abspath(path)) or ".")
    log(f"df {label}: {st.free // MIB} MiB free of {st.total // MIB} MiB")


def sha256_file(path, offset=0, size=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        f.seek(offset)
        left = size
        while left is None or left > 0:
            n = 1 << 20 if left is None else min(1 << 20, left)
            b = f.read(n)
            if not b:
                break
            h.update(b)
            if left is not None:
                left -= len(b)
    return h.hexdigest()


def run(cmd, sudo=False, **kw):
    if sudo and os.geteuid() != 0:
        cmd = ["sudo", "-n"] + cmd
    return subprocess.run(cmd, check=True, **kw)


def layout_sizes(userdata_mib):
    out = []
    for name, size, content in LAYOUT:
        out.append((name, userdata_mib if size is None else size, content))
    return out


def create_disk(path, userdata_mib=256, seed=20261225, vendor_dir=None, odm_dir=None):
    """Write a sparse GPT image file. Returns the partition table (see table())."""
    parts = layout_sizes(userdata_mib)
    total = 1 + sum(s for _, s, _ in parts) + 1   # 1 MiB for the GPT at each end
    with open(path, "wb") as f:
        f.truncate(total * MIB)
    script = ["label: gpt", f"label-id: {DISK_GUID}", "unit: sectors", "first-lba: 2048"]
    start = 2048
    for i, (name, size, _) in enumerate(parts):
        script.append(f"start={start}, size={size * 2048}, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, "
                      f"uuid={FIXED_GUID}{i + 1:02X}, name={name}")
        start += size * 2048
    run(["sfdisk", "-q", "--no-reread", "--no-tell-kernel", path],
        input=("\n".join(script) + "\n").encode())
    tab = table(path)
    rng = random.Random(seed)
    with open(path, "r+b") as f:
        for name, size, content in parts:
            if content == "random":
                f.seek(tab[name]["offset"])
                f.write(rng.randbytes(size * MIB))
    with tempfile.TemporaryDirectory(prefix="y9disk-") as tmp:
        for name, content, src in (("vendor_a", "vendor", vendor_dir or FAKE_VENDOR), ("odm_a", "odm", odm_dir)):
            if src is None:
                d = os.path.join(tmp, content)
                os.makedirs(d, exist_ok=True)
                with open(os.path.join(d, "README.fake"), "w") as fh:
                    fh.write("FAKE test partition for QEMU only, not from any phone.\n")
                src = d
            img = os.path.join(tmp, content + ".erofs")
            if make_erofs(src, img):
                write_partition(path, tab[name], img)
    return tab


def make_erofs(src, out):
    """EROFS image of src with fixed metadata; False if mkfs.erofs is missing."""
    if not shutil.which("mkfs.erofs"):
        log("mkfs.erofs not installed: vendor partition left empty")
        return False
    run(["mkfs.erofs", "-T0", "--all-root", "-U", "a1b2c3d4-0000-4000-8000-00000000eeee", out, src],
        stdout=subprocess.DEVNULL)
    return True


def table(path):
    """{name: {"index": n, "offset": bytes, "size": bytes, "uuid": "..."}} from sfdisk --json."""
    out = subprocess.run(["sfdisk", "--json", path], check=True, capture_output=True, text=True).stdout
    pt = json.loads(out)["partitiontable"]
    sector = pt.get("sectorsize", 512)
    tab = {}
    for i, p in enumerate(pt["partitions"]):
        node = p["node"]
        idx = int(node[len(path):]) if node.startswith(path) else i + 1
        tab[p["name"]] = {"index": idx, "offset": p["start"] * sector, "size": p["size"] * sector,
                          "uuid": p.get("uuid", "")}
    return tab


def write_partition(path, part, image):
    """Copy an image file into a partition of the disk FILE (holes stay holes)."""
    size = os.path.getsize(image)
    if size > part["size"]:
        raise SystemExit(f"{image} ({size} B) does not fit the partition ({part['size']} B)")
    with open(image, "rb") as src, open(path, "r+b") as dst:
        pos = 0
        while True:
            b = src.read(1 << 20)
            if not b:
                break
            if b.count(0) != len(b):
                dst.seek(part["offset"] + pos)
                dst.write(b)
            pos += len(b)


def hash_partitions(path, names=None):
    """sha256 of every listed partition (default: all protected ones) of the disk file."""
    tab = table(path)
    return {n: sha256_file(path, tab[n]["offset"], tab[n]["size"]) for n in (names or PROTECTED)}


def compare_hashes(before, after):
    """Names whose sha256 changed (or vanished)."""
    return sorted(n for n in before if after.get(n) != before[n])


def userdata_image_unprivileged(srcdir, out, size_mib):
    """f2fs image of srcdir without root (mkfs.f2fs + sload.f2fs), to write into userdata."""
    with open(out, "wb") as f:
        f.truncate(size_mib * MIB)
    run(["mkfs.f2fs", "-q", "-f", "-l", "userdata", out], stdout=subprocess.DEVNULL)
    run(["sload.f2fs", "-f", srcdir, "-t", "/", out], stdout=subprocess.DEVNULL)


def ext4_image(srcdir, out, size_mib, label="altura-test"):
    """Small ext4 image of srcdir (mkfs.ext4 -d, no root needed)."""
    with open(out, "wb") as f:
        f.truncate(size_mib * MIB)
    run(["mkfs.ext4", "-q", "-F", "-L", label, "-O", "^metadata_csum,^64bit,^orphan_file",
         "-d", srcdir, out], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@contextlib.contextmanager
def loop_disk(path, readonly=False):
    """Loop devices for partitions of the disk file; yields a function name -> /dev/loopN.
    Each partition gets its own loop device with --offset/--sizelimit (works in containers
    without udev, where losetup -P creates no /dev/loopNpK nodes). Needs root (or sudo)."""
    tab = table(path)
    devs = {}

    def part(name):
        if name not in devs:
            cmd = ["losetup", "--show", "-f", "-o", str(tab[name]["offset"]),
                   "--sizelimit", str(tab[name]["size"])] + (["-r"] if readonly else []) + [path]
            if os.geteuid() != 0:
                cmd = ["sudo", "-n"] + cmd
            devs[name] = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()
        return devs[name]
    try:
        yield part
    finally:
        for dev in devs.values():
            run(["losetup", "-d", dev], sudo=True)


@contextlib.contextmanager
def mounted_userdata(path, readonly=False):
    """Mount the userdata partition of the disk file (f2fs) on a temporary dir; yields the dir."""
    mnt = tempfile.mkdtemp(prefix="y9-userdata-")
    with loop_disk(path, readonly=readonly) as part:
        try:
            run(["mount", "-t", "f2fs", "-o", "ro" if readonly else "rw", part("userdata"), mnt], sudo=True)
        except subprocess.CalledProcessError:
            if not readonly:
                os.rmdir(mnt)
                raise
            # f2fs refuses a read-only device whose last checkpoint is not clean (roll-forward
            # would write); look without recovery so the files can still be compared
            log("read-only f2fs mount failed (unclean?): retrying with norecovery")
            run(["mount", "-t", "f2fs", "-o", "ro,norecovery", part("userdata"), mnt], sudo=True)
        try:
            yield mnt
        finally:
            run(["sync"])
            run(["umount", mnt], sudo=True)
            os.rmdir(mnt)


def host_can_mount_f2fs():
    """True if this host kernel can mount f2fs (tries modprobe first; CI runners need it)."""
    def listed():
        try:
            with open("/proc/filesystems") as fh:
                return any(line.split()[-1] == "f2fs" for line in fh if line.strip())
        except OSError:
            return False
    if listed():
        return True
    cmd = ["modprobe", "f2fs"] if os.geteuid() == 0 else ["sudo", "-n", "modprobe", "f2fs"]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return listed()


def extract_partition(path, name, out):
    """Sparse copy of one partition of the disk file into its own file (no root needed)."""
    part = table(path)[name]
    with open(path, "rb") as src, open(out, "wb") as dst:
        dst.truncate(part["size"])
        src.seek(part["offset"])
        pos = 0
        while pos < part["size"]:
            b = src.read(min(1 << 20, part["size"] - pos))
            if not b:
                break
            if b.count(0) != len(b):
                dst.seek(pos)
                dst.write(b)
            pos += len(b)


ANDROID_FILES = {   # fake "Android" files outside /altura that must survive byte for byte
    "media/0/DCIM/Camera/IMG_0001.jpg": 1500000,
    "media/0/Download/notes.txt": 4000,
    "data/com.example.app/shared_prefs/state.xml": 2000,
    "system/users/0/settings_secure.xml": 3000,
}


def populate_userdata(path, files, password="altura-test-1", seed=7, android_files=ANDROID_FILES):
    """mkfs.f2fs on the userdata partition (of the test FILE only), fake Android files outside
    /altura, then altura/ with the given files ({dest name: source path}, copied with
    cp --sparse=always), config/initial-password and VERSION. Needs root (or sudo)."""
    rng = random.Random(seed)
    if not host_can_mount_f2fs():
        # no f2fs in this host kernel: build the file system with sload.f2fs (holes are not kept)
        log("host kernel cannot mount f2fs: building userdata with sload.f2fs instead")
        with tempfile.TemporaryDirectory(prefix="y9-udsrc-", dir=os.path.dirname(os.path.abspath(path))) as t:
            src = os.path.join(t, "src")
            _fill_userdata(src, files, password, rng, android_files)
            img = os.path.join(t, "userdata.f2fs")
            userdata_image_unprivileged(src, img, table(path)["userdata"]["size"] // MIB)
            write_partition(path, table(path)["userdata"], img)
        return
    with loop_disk(path) as part:
        run(["mkfs.f2fs", "-q", "-f", "-l", "userdata", part("userdata")], sudo=True,
            stdout=subprocess.DEVNULL)
    df(path, "after mkfs.f2fs")
    with mounted_userdata(path) as mnt:
        _fill_userdata(mnt, files, password, rng, android_files)


def _fill_userdata(mnt, files, password, rng, android_files):
    for rel, size in android_files.items():
        p = os.path.join(mnt, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(rng.randbytes(size))
    store = os.path.join(mnt, "altura")
    for d in ("", "config", "state", "logs", "kernels", "backup"):
        os.makedirs(os.path.join(store, d), exist_ok=True)
    with open(os.path.join(store, "VERSION"), "w") as f:
        f.write("1.0\n")
    with open(os.path.join(store, "config", "initial-password"), "w") as f:
        f.write(password + "\n")
    os.chmod(os.path.join(store, "config", "initial-password"), 0o600)
    for dest, src in files.items():
        run(["cp", "--sparse=always", src, os.path.join(store, dest)])
        df(mnt, f"after copying {dest}")


def set_store_file(path, rel, content):
    """Write (or with content None remove) altura/<rel> on the test userdata."""
    with mounted_userdata(path) as mnt:
        p = os.path.join(mnt, "altura", rel)
        if content is None:
            if os.path.exists(p):
                os.unlink(p)
            return
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(content)


def read_store_file(path, rel):
    with mounted_userdata(path, readonly=True) as mnt:
        p = os.path.join(mnt, "altura", rel)
        if not os.path.exists(p):
            return None
        with open(p, errors="replace") as f:
            return f.read()


def userdata_snapshot(path):
    """{relative path: sha256} of every file on userdata outside altura/ (read-only mount)."""
    snap = {}
    with mounted_userdata(path, readonly=True) as mnt:
        for d, dirs, names in os.walk(mnt):
            rel_d = os.path.relpath(d, mnt)
            if rel_d == "altura" or rel_d.startswith("altura" + os.sep):
                dirs[:] = []
                continue
            dirs.sort()
            for n in sorted(names):
                full = os.path.join(d, n)
                if os.path.isfile(full) and not os.path.islink(full):
                    snap[os.path.normpath(os.path.join(rel_d, n))] = sha256_file(full)
    return snap


def fsck_userdata(path):
    """fsck.f2fs --dry-run on a sparse copy of the userdata partition (no root needed, the test
    disk is not touched). Returns (clean, output)."""
    with tempfile.TemporaryDirectory(prefix="y9-fsck-", dir=os.path.dirname(os.path.abspath(path))) as t:
        img = os.path.join(t, "userdata.img")
        extract_partition(path, "userdata", img)
        r = subprocess.run(["fsck.f2fs", "--dry-run", img], capture_output=True, text=True)
    out = r.stdout + r.stderr
    return fsck_output_clean(r.returncode, out), out


def fsck_output_clean(rc, out):
    """True if fsck.f2fs reported no problem (exit 0, no failed check, nothing to fix). Lines with
    "[Ok..]" are passed checks: fsck.f2fs always prints "[FSCK] other corrupted bugs [Ok..]", and
    "[FSCK] fixing SIT types" appears even on a freshly made image, so neither counts."""
    if rc != 0:
        return False
    bad = ("[Fail]", "Fix", "inconsistent", "corrupted", "Invalid")
    for line in out.splitlines():
        if "[Ok..]" in line and "[Fail]" not in line:
            continue
        if any(b in line for b in bad):
            return False
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("--out", required=True)
    c.add_argument("--userdata-mib", type=int, default=256)
    c.add_argument("--vendor-dir", default=None)
    c.add_argument("--seed", type=int, default=20261225)
    h = sub.add_parser("hash")
    h.add_argument("--disk", required=True)
    t = sub.add_parser("table")
    t.add_argument("--disk", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "create":
        tab = create_disk(a.out, a.userdata_mib, a.seed, a.vendor_dir)
        print(json.dumps(tab, indent=1))
    elif a.cmd == "hash":
        print(json.dumps(hash_partitions(a.disk), indent=1))
    else:
        print(json.dumps(table(a.disk), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

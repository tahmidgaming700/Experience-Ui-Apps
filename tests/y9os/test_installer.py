"""Tests of the Altura OS Mobile (Y9) installer pieces, design section 5.5:

  * mobile/y9-os/installer/update-binary run as TWRP would run it, against files instead of
    block devices (EXP_TEST_* overrides; mocked getprop, blockdev, mount, umount, df, dd, date),
    with zips built by scripts/y9-os/make-zips.py --piece-mib 1 from small synthetic images;
  * make-zips.py (determinism, layout, build.json, part split, refusals);
  * installer/check-installer.sh on the built zips and on mutated copies;
  * the header-length rule (section 4.1) against scripts/twrp/bootimg_v0.py and the header fields
    of the released kernels (tests/y9os/fixtures/installer/kernel-headers.json);
  * bootctl and clear-bcb (rootfs overlay) in a sandbox with a fake /sys/class/block;
  * pc/altura-y9-pc.sh: parses, refuses dangerous commands (static);
  * shellcheck and sh -n / bash -n of every shell script here.

    python3 -m unittest discover -s tests/y9os -p 'test_installer.py' -v
"""
import gzip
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
import unittest
import zipfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
FIX = os.path.join(HERE, "fixtures", "installer")
INST = os.path.join(REPO, "mobile", "y9-os", "installer")
UB = os.path.join(INST, "update-binary")
CHECK = os.path.join(INST, "check-installer.sh")
MAKE_ZIPS = os.path.join(REPO, "scripts", "y9-os", "make-zips.py")
PC = os.path.join(REPO, "mobile", "y9-os", "pc", "altura-y9-pc.sh")
LIBEXEC = os.path.join(REPO, "mobile", "y9-os", "rootfs", "overlay", "usr", "libexec", "altura-y9")
BOOTCTL = os.path.join(LIBEXEC, "bootctl")
CLEARBCB = os.path.join(LIBEXEC, "clear-bcb")
TARGET_JSON = os.path.join(REPO, "mobile", "y9-os", "rootfs", "overlay", "usr", "share", "altura",
                           "boot-targets.d", "y9-android.json")
POLKIT = os.path.join(REPO, "mobile", "y9-os", "rootfs", "overlay", "usr", "share", "polkit-1",
                      "actions", "org.altura.y9.bootctl.policy")
BOOTCTL_RULE = os.path.join(REPO, "mobile", "y9-os", "rootfs", "overlay", "etc", "polkit-1", "rules.d",
                            "10-altura-y9-bootctl.rules")
BOOTIMG_V0 = os.path.join(REPO, "scripts", "twrp", "bootimg_v0.py")

KERN_PART = 25165824
MIB = 1 << 20
REAL_DD = shutil.which("dd") or "/bin/dd"
REAL_DF = shutil.which("df") or "/bin/df"
REAL_DATE = shutil.which("date") or "/bin/date"
SHELLCHECK = shutil.which("shellcheck")
PASSWORD_RE = re.compile(r"^[a-km-z2-9]{10}$")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def file_sha(p):
    with open(p, "rb") as f:
        return sha(f.read())


def bootimg(kernel, page=2048, version=1, ramdisk=b"", second=b"", dtbo=b"", huawei_header=False):
    """A boot image: v0/v1 header, kernel, ramdisk, second (and v1 recovery_dtbo), page-aligned."""
    def padded(b):
        return b + b"\0" * ((page - len(b) % page) % page)
    hdr = struct.pack("<8s10I16s512s32s1024s", b"ANDROID!", len(kernel), 0x80000, len(ramdisk),
                      0x1000000, len(second), 0xF00000, 0x100, page, version, 0, b"", b"", b"", b"")
    if version == 1:
        hdr += struct.pack("<IQI", len(dtbo), 0, 1648)
    out = padded(hdr) + padded(kernel) + (padded(ramdisk) if ramdisk else b"") + (padded(second) if second else b"")
    if version == 1 and dtbo:
        out += padded(dtbo)
    if huawei_header:
        out = b"HWSIGNED" + b"\0" * 4088 + out
    return out


def altura_kernel(tag=b"4.9.148-altura-os"):
    payload = gzip.compress(b"Linux version " + tag + b" (builder) #1 SMP PREEMPT\n" + os.urandom(3000), mtime=0)
    return bootimg(payload)


def android_partition(seed, huawei=True):
    """A full 24 MiB kernel partition holding an Android boot image."""
    img = bootimg(gzip.compress(b"Linux version 4.9.148+ #1 seed %d\n" % seed + os.urandom(5000), mtime=0),
                  huawei_header=huawei)
    rest = bytes([(seed * 31 + i) & 0xFF for i in range(4096)]) * ((KERN_PART - len(img)) // 4096 + 1)
    return (img + rest)[:KERN_PART]


MOCKS = {
    "getprop": 'n="$(echo "$1" | tr . _)"; eval "printf %s \\"\\${MOCK_PROP_$n:-}\\""; echo\n',
    "setprop": 'echo "setprop $*" >> "$MOCK_LOG"\n',
    "reboot": 'echo "reboot $*" >> "$MOCK_LOG"\n',
    "blockdev": ('echo "blockdev $*" >> "$MOCK_LOG"\n'
                 '[ "$1" = --getsize64 ] || exit 0\n'
                 'n="$(basename "$2" | tr .- __)"; eval "s=\\${MOCK_SIZE_$n:-}"\n'
                 '[ -n "$s" ] && { echo "$s"; exit 0; }\n'
                 'stat -L -c %s "$2"\n'),
    "mount": 'echo "mount $*" >> "$MOCK_LOG"\nexit 1\n',
    "umount": 'echo "umount $*" >> "$MOCK_LOG"\nexit 0\n',
    "sleep": 'echo "sleep $*" >> "$MOCK_LOG"\nexit 0\n',
    "date": f'if [ -n "${{MOCK_DATE:-}}" ]; then case "$*" in *T*) echo "$MOCK_DATE"Z | tr - T ;; *) echo "$MOCK_DATE" ;; esac; else exec {REAL_DATE} "$@"; fi\n',
    "df": (f'if [ -n "${{MOCK_DF_KB:-}}" ]; then echo "Filesystem 1024-blocks Used Available Capacity Mounted on";'
           ' echo "/dev/x 100 0 $MOCK_DF_KB 0% /x"; else echo "Filesystem 1024-blocks Used Available Capacity Mounted on";'
           ' echo "/dev/x 100 0 ${MOCK_DF_DEFAULT_KB:-999999999} 0% /x"; fi\n'),
    # dd: the real one, logged; MOCK_DD_CORRUPT damages what was written to the kernel partition
    # (kernel = every write of the new kernel; all = every write, including the write-back).
    "dd": (f'of=""; iff=""\nfor a in "$@"; do case "$a" in of=*) of="${{a#of=}}" ;; if=*) iff="${{a#if=}}" ;; esac; done\n'
           'echo "dd $*" >> "$MOCK_LOG"\n'
           f'{REAL_DD} "$@"; rc=$?\n'
           'c=0\n'
           'case "$of" in */blocks/kernel) case "${MOCK_DD_CORRUPT:-}" in all) c=1 ;; kernel) case "$iff" in *altura.img|*android.img) c=1 ;; esac ;; esac ;; esac\n'
           f'[ "$c" = 1 ] && printf Z | {REAL_DD} of="$of" bs=1 seek=100 conv=notrunc 2>/dev/null\n'
           'exit $rc\n'),
}


class Phone:
    """A fake phone for update-binary: by-name links to files, /data, microSD, mocks."""

    PARTS = ("kernel", "erecovery_ramdisk", "recovery_ramdisk", "recovery_vendor", "erecovery_kernel",
             "vendor", "system", "userdata", "misc", "vbmeta", "oeminfo", "nvme", "cache")

    IR = b"I" * 300000
    REC = b"T" * 200000

    def __init__(self, root, kernel_bytes, ir=IR, rec=REC, sd=True):
        self.root = root
        self.bin = os.path.join(root, "bin")
        self.byname = os.path.join(root, "dev", "block", "by-name")
        self.blocks = os.path.join(root, "dev", "blocks")
        self.data = os.path.join(root, "data")
        self.store = os.path.join(self.data, "altura")
        self.sd = os.path.join(root, "external_sd")
        self.bk_dir = os.path.join(self.sd, "Download", "ExperienceUpdates")
        self.tmp = os.path.join(root, "tmp")
        self.vendor = os.path.join(root, "vendor")
        self.log = os.path.join(root, "calls.log")
        for d in (self.bin, self.byname, self.blocks, self.data, self.sd, self.tmp, self.vendor):
            os.makedirs(d, exist_ok=True)
        for name, body in MOCKS.items():
            p = os.path.join(self.bin, name)
            with open(p, "w") as f:
                f.write("#!/bin/sh\n" + body)
            os.chmod(p, 0o755)
        contents = {"kernel": kernel_bytes, "erecovery_ramdisk": ir + b"\x11" * 4096,
                    "recovery_ramdisk": rec + b"\x22" * 4096, "recovery_vendor": b"V" * 70000}
        for n in self.PARTS:
            path = os.path.join(self.blocks, n)
            with open(path, "wb") as f:
                f.write(contents.get(n, bytes([0xA5]) * 65536))
            os.symlink(path, os.path.join(self.byname, n))
        with open(os.path.join(self.vendor, "build.prop"), "w") as f:
            f.write("ro.vndk.version=28\n")
        # Android's own files in /data and a photo on the card: never touched.
        os.makedirs(os.path.join(self.data, "media", "0"))
        with open(os.path.join(self.data, "media", "0", "note.txt"), "wb") as f:
            f.write(b"android user data")
        with open(os.path.join(self.data, "unencrypted"), "wb") as f:
            f.write(b"x")
        with open(os.path.join(self.sd, "photo.jpg"), "wb") as f:
            f.write(b"keep me")
        self.battery = os.path.join(root, "battery")
        with open(self.battery, "w") as f:
            f.write("80\n")
        self.drop = os.path.join(root, "drop_caches")
        self.mounts = os.path.join(root, "mounts")
        with open(self.mounts, "w") as f:
            f.write("rootfs / rootfs rw 0 0\n")
            f.write(f"/dev/block/dm-0 {self.data} f2fs rw,lazytime 0 0\n")
            if sd:
                f.write(f"/dev/block/mmcblk1p1 {self.sd} vfat rw 0 0\n")
        self.table = os.path.join(root, "recovery-table")
        with open(self.table, "w") as f:
            f.write(f"internet-recovery {len(self.IR)} {sha(self.IR)}\n")
            f.write(f"experience-twrp {len(self.REC)} {sha(self.REC)}\n")
        self.ktable = os.path.join(root, "kernel-table")
        with open(self.ktable, "w") as f:
            f.write("iceows-pm 13094912 9179d72694d314530bfe73adeac4cfecfe0f578d90fa73fb931d1369ef1feccb\n")
        open(self.log, "w").close()

    def block(self, n):
        return os.path.join(self.blocks, n)

    def read(self, n):
        with open(self.block(n), "rb") as f:
            return f.read()

    def digests(self):
        return {n: file_sha(self.block(n)) for n in self.PARTS}

    def outside_store(self):
        out = {}
        for d, subdirs, names in os.walk(self.data):
            if os.path.abspath(d).startswith(os.path.abspath(self.store)):
                continue
            for n in names:
                p = os.path.join(d, n)
                out[os.path.relpath(p, self.data)] = file_sha(p)
        return out

    def env(self, extra=None):
        e = dict(os.environ)
        e.update({"PATH": self.bin + os.pathsep + os.environ["PATH"], "MOCK_LOG": self.log,
                  "EXP_TEST_BYNAME_DIRS": self.byname, "EXP_TEST_VENDOR_DIR": self.vendor,
                  "EXP_TEST_TMP_DIR": self.tmp, "EXP_TEST_DT_DIR": os.path.join(self.root, "dt"),
                  "EXP_TEST_SD_DIR": self.sd, "EXP_TEST_MOUNTS": self.mounts,
                  "EXP_TEST_DROP_CACHES": self.drop, "EXP_TEST_BATTERY": self.battery,
                  "EXP_TEST_DATA_DIR": self.data, "EXP_TEST_RECOVERY_TABLE": self.table,
                  "EXP_TEST_KERNEL_TABLE": self.ktable,
                  "MOCK_PROP_ro_product_device": "jkm", "MOCK_PROP_ro_build_product": "jkm",
                  "MOCK_PROP_ro_product_model": "JKM-LX2"})
        e.update(extra or {})
        return e

    def run(self, zip_path, env=None, shell="sh"):
        ub = os.path.join(self.tmp, "update-binary")
        with zipfile.ZipFile(zip_path) as z:
            with open(ub, "wb") as f:
                f.write(z.read("META-INF/com/google/android/update-binary"))
        open(self.log, "w").close()
        r = subprocess.run([shell, ub, "3", "1", zip_path], env=self.env(env), capture_output=True,
                           text=True, timeout=600)
        with open(self.log) as f:
            calls = [l.rstrip("\n") for l in f]
        out = "\n".join(l[len("ui_print "):] for l in r.stdout.splitlines() if l.startswith("ui_print "))
        self.stderr = r.stderr
        return r.returncode, out, calls


def build_zips(out, kernel, rootfs, home, extra=()):
    os.makedirs(out, exist_ok=True)
    kp, rp, hp = (os.path.join(out, "..", n) for n in ("in-kernel.img", "in-rootfs.img", "in-home.img"))
    for p, b in ((kp, kernel), (rp, rootfs), (hp, home)):
        with open(p, "wb") as f:
            f.write(b)
    r = subprocess.run([sys.executable, MAKE_ZIPS, "--kernel", kp, "--rootfs", rp, "--home", hp,
                        "--out", out, "--piece-mib", "1", *extra], capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(r.stderr + r.stdout)
    return {n: os.path.join(out, f"AlturaOS-Mobile-Y9-1.1-{n}.zip")
            for n in ("install", "to-android", "to-altura", "remove", "rootfs-part1")}


class InstallerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.kernel = altura_kernel()
        cls.rootfs = os.urandom(3 * MIB)
        cls.home = b"\0" * (2 * MIB) + b"home" + b"\0" * 1000
        cls.zips = build_zips(os.path.join(cls.tmp, "zips"), cls.kernel, cls.rootfs, cls.home)
        cls.android = android_partition(1)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def phone(self, kernel=None, **kw):
        root = tempfile.mkdtemp(dir=self.tmp)
        return Phone(root, kernel if kernel is not None else self.android, **kw)

    def assert_nothing_written(self, ph, before, data_before, out=""):
        self.assertEqual(ph.digests(), before, out)
        self.assertEqual(ph.outside_store(), data_before)
        self.assertFalse(os.path.exists(os.path.join(ph.store, ".incoming")))
        self.assertFalse(os.path.exists(os.path.join(ph.store, "rootfs.img")))

    def assert_safe_calls(self, calls):
        for c in calls:
            self.assertFalse(c.startswith(("setprop", "reboot")), c)
            if c.startswith("mount "):
                # safety review 4: vendor is mounted read-only with an explicit type, ext4
                # with noload (an ro mount would still replay a dirty journal)
                self.assertRegex(c, r"^mount -o ro(,noload -t ext4| -t erofs) \S+/vendor ", c)
            if c.startswith("dd ") and "of=" in c:
                of = re.search(r"of=(\S+)", c).group(1)
                ok = (of.endswith("/blocks/kernel") or "/data/altura/" in of
                      or "/Download/ExperienceUpdates/" in of)
                self.assertTrue(ok, c)

    def install(self, ph, env=None, zip_path=None):
        return ph.run(zip_path or self.zips["install"], env=env)

    # --- refusals: nothing written --------------------------------------------------------------
    def test_refusals_write_nothing(self):
        cases = [
            ("wrong device", {"MOCK_PROP_ro_product_device": "marlin", "MOCK_PROP_ro_build_product": "marlin",
                              "MOCK_PROP_ro_product_model": "Pixel"}, None, "only for the Huawei Y9 2019"),
            ("kirin710 other model", {"MOCK_PROP_ro_product_device": "kirin710", "MOCK_PROP_ro_build_product": "kirin710",
                                      "MOCK_PROP_ro_product_model": "JSN-L21"}, None, "names another model"),
            ("kernel size", {"MOCK_SIZE_kernel": "33554432"}, None, "not exactly 25165824"),
            ("low battery", {}, "battery", "charge it to at least 50"),
            ("low space", {"MOCK_DF_KB": "1000"}, None, "not enough free space"),
            ("vndk", {}, "vndk", "VNDK 28"),
            ("no boot image", {}, "garbage", "does not hold an Android boot image"),
            ("data not mounted", {}, "nodata", "/data is not mounted as f2fs or ext4"),
        ]
        for name, env, mutate, msg in cases:
            with self.subTest(name):
                kern = b"\x00" * KERN_PART if mutate == "garbage" else None
                ph = self.phone(kernel=kern)
                if mutate == "battery":
                    with open(ph.battery, "w") as f:
                        f.write("49\n")
                if mutate == "vndk":
                    with open(os.path.join(ph.vendor, "build.prop"), "w") as f:
                        f.write("ro.vndk.version=30\n")
                if mutate == "nodata":
                    with open(ph.mounts, "w") as f:
                        f.write("rootfs / rootfs rw 0 0\n")
                before, dbefore = ph.digests(), ph.outside_store()
                rc, out, calls = self.install(ph, env)
                self.assertEqual(rc, 1, out)
                self.assertIn(msg, out)
                self.assertIn("Nothing was written", out)
                self.assert_nothing_written(ph, before, dbefore, out)
                self.assertFalse(os.path.exists(os.path.join(ph.store, "backup")), name)
                self.assertFalse(os.path.isdir(ph.bk_dir) and os.listdir(ph.bk_dir), name)
                self.assert_safe_calls(calls)

    def test_kernel_a_name_and_ambiguity(self):
        ph = self.phone()
        os.rename(os.path.join(ph.byname, "kernel"), os.path.join(ph.byname, "kernel_a"))
        rc, out, _ = self.install(ph)
        self.assertEqual(rc, 0, out)
        ph = self.phone()
        os.symlink(ph.block("kernel"), os.path.join(ph.byname, "kernel_a"))
        rc, out, _ = self.install(ph)
        self.assertEqual(rc, 1)
        self.assertIn("both kernel and kernel_a", out)

    def test_erecovery_not_internet_recovery_proceeds_with_note(self):
        # Internet Recovery is NOT required. When eRecovery is not Internet Recovery the install
        # proceeds (from the normal Harmony Recovery) after a note, not an abort; the kernel is
        # still backed up first, so the real safety net is kept.
        ph = self.phone(ir=b"S" * 300000)  # not in the table: identifies as unknown
        rc, out, calls = self.install(ph)
        self.assertEqual(rc, 0, out)
        self.assertIn("Internet Recovery is NOT required", out)
        self.assertNotIn("Install Internet Recovery first", out)
        self.assertNotIn("fastboot flash erecovery_ramdisk", out)
        self.assert_safe_calls(calls)
        # the whole Android kernel was backed up and the Altura OS kernel written
        self.assertEqual(ph.read("kernel")[:len(self.kernel)], self.kernel)
        self.assertTrue(os.path.isdir(os.path.join(ph.store, "backup")))
        self.assertTrue(any(n.endswith(".img") for n in os.listdir(os.path.join(ph.store, "backup"))))
        with open(os.path.join(ph.store, "manifest.json")) as f:
            self.assertEqual(json.load(f)["erecovery"], "unknown")
        self.assertIn("tap Reboot system now", out)

    def test_recovery_table_holds_every_published_image(self):
        with open(UB) as f:
            text = f.read()
        body = text[text.index("recovery_table() {"):]
        body = body[body.index("<<'EOF'") + 8:body.index("\nEOF\n")]
        rows = [l.split() for l in body.splitlines()]
        with open(os.path.join(FIX, "recovery-images.json")) as f:
            want = [[i["name"], str(i["bytes"]), i["sha256"]] for i in json.load(f)["images"]]
        self.assertEqual(rows, want)
        self.assertEqual(sum(1 for r in rows if r[0] == "internet-recovery"), 7)
        self.assertIn(["internet-recovery", "24436736",
                       "c57b8214ece1094e881b149a37edbc201c962429ca50be34999348188e5567b2"], rows)
        # the current Internet Recovery image is in the table too (identification only)
        self.assertIn(["internet-recovery", "24293376",
                       "44a92a18fa343523e9a8f402e201159d69b958fec4518151a11dab9a96457590"], rows)

    def test_missing_or_corrupt_piece_aborts(self):
        # missing part zip
        d = os.path.join(self.tmp, "nopart")
        os.makedirs(d)
        z = os.path.join(d, "AlturaOS-Mobile-Y9-1.1-install.zip")
        shutil.copy(self.zips["install"], z)
        ph = self.phone()
        before, dbefore = ph.digests(), ph.outside_store()
        rc, out, _ = ph.run(z)
        self.assertEqual(rc, 1)
        self.assertIn("rootfs piece problem", out)
        self.assert_nothing_written(ph, before, dbefore)
        self.assertFalse(os.path.exists(os.path.join(ph.store, "backup")))
        # corrupt piece (same size, other bytes): found when the piece is checked; no partition
        # changed, no .incoming left
        d = os.path.join(self.tmp, "badpiece")
        os.makedirs(d)
        shutil.copy(self.zips["install"], os.path.join(d, "AlturaOS-Mobile-Y9-1.1-install.zip"))
        bad = os.path.join(d, "AlturaOS-Mobile-Y9-1.1-rootfs-part1.zip")
        with zipfile.ZipFile(self.zips["rootfs-part1"]) as src, zipfile.ZipFile(bad, "w", zipfile.ZIP_DEFLATED) as dst:
            for n in src.namelist():
                data = src.read(n)
                if n == "altura/rootfs.img.001":
                    data = data[:100] + bytes([data[100] ^ 1]) + data[101:]
                dst.writestr(n, data)
        ph = self.phone()
        before, dbefore = ph.digests(), ph.outside_store()
        rc, out, _ = ph.run(os.path.join(d, "AlturaOS-Mobile-Y9-1.1-install.zip"))
        self.assertEqual(rc, 1, out)
        self.assertIn("rootfs.img.001 does not match its SHA-256", out)
        self.assert_nothing_written(ph, before, dbefore, out)

    # --- success -----------------------------------------------------------------------------------
    def test_install_success(self):
        ph = self.phone()
        before, dbefore = ph.digests(), ph.outside_store()
        rc, out, calls = self.install(ph)
        self.assertEqual(rc, 0, out + ph.stderr)
        self.assert_safe_calls(calls)
        # only the kernel partition changed, and it holds the Altura OS kernel
        after = ph.digests()
        for n in Phone.PARTS:
            if n != "kernel":
                self.assertEqual(after[n], before[n], n)
        k = ph.read("kernel")
        self.assertEqual(k[:len(self.kernel)], self.kernel)
        self.assertEqual(k[len(self.kernel):], self.android[len(self.kernel):])
        self.assertEqual(ph.outside_store(), dbefore)
        s = ph.store
        with open(os.path.join(s, "rootfs.img"), "rb") as f:
            self.assertEqual(f.read(), self.rootfs)
        with open(os.path.join(s, "home.img"), "rb") as f:
            self.assertEqual(f.read(), self.home)
        with open(os.path.join(s, "kernels", "android.img"), "rb") as f:
            self.assertEqual(f.read(), self.android)  # the FULL partition
        with open(os.path.join(s, "kernels", "android.img.sha256")) as f:
            self.assertEqual(f.read().split()[0], sha(self.android))
        with open(os.path.join(s, "kernels", "altura.img"), "rb") as f:
            self.assertEqual(f.read(), self.kernel)
        backups = sorted(os.listdir(os.path.join(s, "backup")))
        self.assertEqual(len(backups), 3, backups)
        img = [b for b in backups if b.endswith(".img")][0]
        self.assertRegex(img, r"^kernel-unknown-\d{8}T\d{6}Z\.img$")
        with open(os.path.join(s, "backup", img), "rb") as f:
            self.assertEqual(f.read(), self.android)
        # the backup came before the kernel write; the page cache was dropped
        kw = [i for i, c in enumerate(calls) if c.startswith("dd ") and c.rstrip().endswith("conv=notrunc,fsync")]
        bk = [i for i, c in enumerate(calls) if c.startswith("dd ") and "/backup/kernel-" in c]
        self.assertTrue(kw and bk and bk[0] < kw[0], calls)
        with open(ph.drop) as f:
            self.assertEqual(f.read(), "3\n")
        # microSD copy with the existing naming
        sd = sorted(os.listdir(ph.bk_dir))
        self.assertEqual(len(sd), 3, sd)
        self.assertRegex([n for n in sd if n.endswith(".img")][0], r"^backup-kernel-unknown-\d{8}-\d{6}\.img$")
        # restore kit, version, manifest
        with open(os.path.join(s, "to-android.zip"), "rb") as f, open(self.zips["to-android"], "rb") as g:
            self.assertEqual(f.read(), g.read())
        with open(os.path.join(s, "RESTORE.txt"), "rb") as f, open(os.path.join(INST, "RESTORE.txt"), "rb") as g:
            self.assertEqual(f.read(), g.read())
        with open(os.path.join(s, "VERSION")) as f:
            self.assertEqual(f.read(), "1.1\n")
        with open(os.path.join(s, "manifest.json")) as f:
            m = json.load(f)
        self.assertEqual(m["format"], 1)
        self.assertEqual(m["erecovery"], "internet-recovery")
        self.assertEqual(m["recovery"], "experience-twrp")
        self.assertEqual(m["layout"], "kernel-swap")
        self.assertEqual(m["files"]["kernels/android.img"], {"size": KERN_PART, "sha256": sha(self.android), "kind": "unknown"})
        self.assertEqual(m["files"]["kernels/altura.img"]["sha256"], sha(self.kernel))
        self.assertEqual(m["files"]["rootfs.img"]["sha256"], sha(self.rootfs))
        self.assertTrue(m["files"]["home.img"]["created_by_this_install"])
        self.assertEqual(m["backups"], ["backup/" + img])
        # password: 10 chars of the alphabet, 0600, shown on screen, in no other file
        pwf = os.path.join(s, "config", "initial-password")
        with open(pwf) as f:
            pw = f.read().strip()
        self.assertRegex(pw, PASSWORD_RE)
        self.assertEqual(stat.S_IMODE(os.stat(pwf).st_mode), 0o600)
        self.assertIn(pw, out)
        for d, _sub, names in os.walk(ph.root):
            for n in names:
                p = os.path.join(d, n)
                if p == pwf or os.path.islink(p) or n.endswith(".zip"):
                    continue
                with open(p, "rb") as f:
                    self.assertNotIn(pw.encode(), f.read(), p)
        self.assertFalse(os.path.exists(os.path.join(s, ".incoming")))
        self.assertIn("tap Reboot system now", out)

    def test_install_under_mksh(self):
        # (busybox sh runs its own applets before PATH, so the mocks would not apply there)
        for shell in ("mksh",):
            if not shutil.which(shell):
                continue
            with self.subTest(shell):
                ph = self.phone()
                cmd = [shell]
                ub = os.path.join(ph.tmp, "ub")
                shutil.copy(UB, ub)
                r = subprocess.run(cmd + [ub, "3", "1", self.zips["install"]], env=ph.env(),
                                   capture_output=True, text=True, timeout=600)
                self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
                self.assertEqual(ph.read("kernel")[:len(self.kernel)], self.kernel)

    def test_backups_never_overwritten_and_reinstall_keeps_home(self):
        ph = self.phone()
        env = {"MOCK_DATE": "20261225-120000"}
        rc, out, _ = self.install(ph, env)
        self.assertEqual(rc, 0, out)
        home = os.path.join(ph.store, "home.img")
        with open(home, "r+b") as f:
            f.write(b"USER FILES")
        bk = os.path.join(ph.store, "backup", "kernel-unknown-20261225T120000Z.img")
        self.assertTrue(os.path.exists(bk))
        # reinstall at the same second over the Altura OS kernel: new backup name, home kept,
        # android.img unchanged
        rc, out, calls = self.install(ph, env)
        self.assertEqual(rc, 0, out)
        self.assertIn("Kernel now: altura-os", out)
        self.assertIn("home.img exists: kept", out)
        with open(home, "rb") as f:
            self.assertEqual(f.read(10), b"USER FILES")
        with open(bk, "rb") as f:
            self.assertEqual(f.read(), self.android)
        names = sorted(n for n in os.listdir(os.path.join(ph.store, "backup")) if n.endswith(".img"))
        self.assertEqual(len(names), 2, names)
        self.assertTrue(any(n.startswith("kernel-altura-os-") for n in names), names)
        with open(os.path.join(ph.store, "kernels", "android.img"), "rb") as f:
            self.assertEqual(f.read(), self.android)
        with open(os.path.join(ph.store, "manifest.json")) as f:
            m = json.load(f)
        self.assertFalse(m["files"]["home.img"]["created_by_this_install"])
        self.assertEqual(m["files"]["kernels/android.img"]["sha256"], sha(self.android))
        self.assertIn("already this Altura OS kernel", out)
        self.assertFalse([c for c in calls if c.startswith("dd ") and c.rstrip().endswith("conv=notrunc,fsync")])

    def test_reinstall_over_altura_kernel_without_android_img_refused(self):
        ph = self.phone(kernel=(self.kernel + self.android[len(self.kernel):]))
        before = ph.digests()
        rc, out, _ = self.install(ph)
        self.assertEqual(rc, 1)
        self.assertIn("already holds an Altura OS kernel", out)
        self.assertEqual(ph.digests(), before)
        # an older Altura OS build (other bytes, same release string) is recognised too
        other = altura_kernel()
        ph = self.phone(kernel=(other + self.android[len(other):]))
        rc, out, _ = self.install(ph)
        self.assertEqual(rc, 1)
        self.assertIn("already holds an Altura OS kernel", out)

    def test_stock_kernel_named(self):
        ph = self.phone()
        rc, out, _ = self.install(ph, {"EXP_TEST_STOCK_KERNEL_SHA256": sha(self.android)})
        self.assertEqual(rc, 0, out)
        self.assertIn("Kernel now: stock", out)
        self.assertTrue(any(n.startswith("backup-kernel-stock-") for n in os.listdir(ph.bk_dir)))

    def test_write_failure_rolls_back(self):
        ph = self.phone()
        rc, out, calls = self.install(ph, {"MOCK_DD_CORRUPT": "kernel"})
        self.assertEqual(rc, 1, out)
        self.assertIn("the previous kernel is back (verified)", out)
        self.assertEqual(ph.read("kernel"), self.android)
        writes = [c for c in calls if c.startswith("dd ") and "/blocks/kernel" in c and "of=" in c
                  and re.search(r"of=\S*/blocks/kernel", c)]
        self.assertEqual(len(writes), 3, writes)  # write, rewrite, write-back
        self.assertFalse(os.path.exists(os.path.join(ph.store, ".incoming")))
        # double failure: loud, the fastboot steps
        ph = self.phone()
        rc, out, _ = self.install(ph, {"MOCK_DD_CORRUPT": "all"})
        self.assertEqual(rc, 1)
        self.assertIn("could not be written back", out)
        self.assertIn("fastboot flash kernel", out)

    def test_switch_and_remove(self):
        ph = self.phone()
        rc, out, _ = self.install(ph)
        self.assertEqual(rc, 0, out)
        rc, out, calls = ph.run(self.zips["to-android"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(ph.read("kernel"), self.android)
        self.assert_safe_calls(calls)
        rc, out, _ = ph.run(self.zips["to-android"])
        self.assertEqual(rc, 0)
        self.assertIn("already holds the Android kernel", out)
        rc, out, _ = ph.run(self.zips["to-altura"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(ph.read("kernel")[:len(self.kernel)], self.kernel)
        # the copy of to-android.zip in /data/altura works too
        rc, out, _ = ph.run(os.path.join(ph.store, "to-android.zip"))
        self.assertEqual(rc, 0, out)
        self.assertEqual(ph.read("kernel"), self.android)
        # to-altura refuses over a kernel that is not the saved Android kernel
        other = android_partition(7)
        with open(ph.block("kernel"), "wb") as f:
            f.write(other)
        rc, out, _ = ph.run(self.zips["to-altura"])
        self.assertEqual(rc, 1)
        self.assertIn("not the saved Android kernel", out)
        self.assertEqual(ph.read("kernel"), other)
        with open(ph.block("kernel"), "wb") as f:
            f.write(self.kernel + self.android[len(self.kernel):])
        # remove: Android kernel back, Altura files gone, restore kit kept (the microSD copy
        # is there but this test removes it first), userdata outside untouched
        for n in os.listdir(ph.bk_dir):
            os.remove(os.path.join(ph.bk_dir, n))
        dbefore = ph.outside_store()
        rc, out, calls = ph.run(self.zips["remove"])
        self.assertEqual(rc, 0, out)
        self.assert_safe_calls(calls)
        self.assertEqual(ph.read("kernel"), self.android)
        s = ph.store
        for gone in ("rootfs.img", "kernels/altura.img", "state", "logs", "config", ".incoming", "home.img"):
            self.assertFalse(os.path.exists(os.path.join(s, gone)), gone)
        for kept in ("backup", "kernels/android.img", "to-android.zip", "RESTORE.txt"):
            self.assertTrue(os.path.exists(os.path.join(s, kept)), kept)
        self.assertTrue(any(n.startswith("altura-home-") for n in os.listdir(ph.bk_dir)))
        self.assertEqual(ph.outside_store(), dbefore)

    def test_remove_with_sd_copy_removes_the_kit(self):
        ph = self.phone()
        rc, out, _ = self.install(ph)
        self.assertEqual(rc, 0, out)
        rc, out, _ = ph.run(self.zips["remove"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(ph.read("kernel"), self.android)
        self.assertFalse(os.path.exists(ph.store), os.listdir(ph.store) if os.path.exists(ph.store) else "")
        self.assertTrue(any(n.startswith("backup-kernel-") for n in os.listdir(ph.bk_dir)))

    def test_remove_refuses_without_android_kernel(self):
        ph = self.phone()
        rc, out, _ = self.install(ph, {"MOCK_DF_DEFAULT_KB": "999999999"})
        self.assertEqual(rc, 0, out)
        with open(os.path.join(ph.store, "kernels", "android.img"), "r+b") as f:
            f.write(b"broken")
        for n in os.listdir(ph.bk_dir):
            os.remove(os.path.join(ph.bk_dir, n))
        before = ph.digests()
        files = sorted(os.listdir(ph.store))
        rc, out, _ = ph.run(self.zips["remove"])
        self.assertEqual(rc, 1)
        self.assertIn("so nothing is removed", out)
        self.assertEqual(ph.digests(), before)
        self.assertEqual(sorted(os.listdir(ph.store)), files)
        rc, out, _ = ph.run(self.zips["to-android"])
        self.assertEqual(rc, 1)
        self.assertIn("no verified Android kernel", out)

    def test_to_android_uses_the_sd_backup(self):
        ph = self.phone()
        rc, out, _ = self.install(ph)
        self.assertEqual(rc, 0, out)
        os.remove(os.path.join(ph.store, "kernels", "android.img"))
        rc, out, _ = ph.run(self.zips["to-android"])
        self.assertEqual(rc, 0, out)
        self.assertIn("ExperienceUpdates/backup-kernel-", out)
        self.assertEqual(ph.read("kernel"), self.android)


class MakeZipsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_deterministic_layout(self):
        k, r, h = altura_kernel(), os.urandom(3 * MIB + 5), b"\0" * (2 * MIB)
        a = build_zips(os.path.join(self.tmp, "a"), k, r, h)
        b = build_zips(os.path.join(self.tmp, "b"), k, r, h)
        for n in a:
            self.assertEqual(file_sha(a[n]), file_sha(b[n]), n)
        with zipfile.ZipFile(a["install"]) as z:
            names = z.namelist()
            self.assertEqual(names, ["META-INF/com/google/android/update-binary",
                                     "META-INF/com/google/android/updater-script", "altura/mode",
                                     "altura/VERSION", "altura/build.json", "altura/kernel.img",
                                     "altura/home.img.000", "altura/home.img.001", "altura/to-android.zip",
                                     "altura/RESTORE.txt", "README.txt"])
            for i in z.infolist():
                self.assertEqual(i.compress_type, zipfile.ZIP_DEFLATED)
                self.assertEqual(i.date_time, (2026, 12, 24, 0, 0, 0))
            self.assertEqual(z.read("altura/mode"), b"install\n")
            with open(a["to-android"], "rb") as f:
                self.assertEqual(z.read("altura/to-android.zip"), f.read())
            bj = json.loads(z.read("altura/build.json"))
            self.assertEqual(bj["entries"]["rootfs.img"]["pieces"], 4)
            self.assertEqual(bj["entries"]["rootfs.img"]["sha256"], sha(r))
            self.assertEqual(bj["piece_bytes"]["value"], MIB)
            self.assertEqual(z.getinfo("META-INF/com/google/android/update-binary").external_attr >> 16, 0o100755)
        with zipfile.ZipFile(a["rootfs-part1"]) as z:
            self.assertEqual(json.loads(z.read("altura/part.json"))["pieces"],
                             ["rootfs.img.000", "rootfs.img.001", "rootfs.img.002", "rootfs.img.003"])
            self.assertEqual(b"".join(z.read(f"altura/rootfs.img.{i:03d}") for i in range(4)), r)
        for n, mode in (("to-android", b"to-android\n"), ("to-altura", b"to-altura\n"), ("remove", b"remove\n")):
            with zipfile.ZipFile(a[n]) as z:
                self.assertEqual(z.read("altura/mode"), mode)
        with open(os.path.join(self.tmp, "a", "zips.json")) as f:
            zj = json.load(f)
        self.assertEqual({e["name"]: e["sha256"] for e in zj["zips"]},
                         {os.path.basename(p): file_sha(p) for p in a.values()})

    def test_part_split(self):
        k, r, h = altura_kernel(), os.urandom(5 * MIB), b"\0" * MIB
        build_zips(os.path.join(self.tmp, "o"), k, r, h, extra=("--part-limit-mib", "3"))
        parts = sorted(n for n in os.listdir(os.path.join(self.tmp, "o")) if "rootfs-part" in n)
        self.assertEqual(len(parts), 3, parts)  # random data: 2 pieces per 3 MiB part
        got = b""
        for i, p in enumerate(parts, 1):
            path = os.path.join(self.tmp, "o", f"AlturaOS-Mobile-Y9-1.1-rootfs-part{i}.zip")
            self.assertLess(os.path.getsize(path), 3 * MIB)
            with zipfile.ZipFile(path) as z:
                pj = json.loads(z.read("altura/part.json"))
                self.assertEqual((pj["part"], pj["of"]), (i, 3))
                for n in pj["pieces"]:
                    got += z.read("altura/" + n)
        self.assertEqual(got, r)

    def test_refusals(self):
        for kern, msg in ((b"NOTABOOT" + b"\0" * 100, "not an Android boot image"),
                          (b"ANDROID!" + b"\0" * KERN_PART, "larger than the kernel partition")):
            with self.assertRaises(AssertionError) as cm:
                build_zips(os.path.join(self.tmp, "x"), kern, b"r" * 10, b"h" * 10)
            self.assertIn(msg, str(cm.exception))
        with open(MAKE_ZIPS) as f:
            text = f.read()
        self.assertIn("TWO_GIB = 2 << 30", text)
        self.assertIn("2 GiB or more", text)


class CheckInstallerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.zips = build_zips(os.path.join(cls.tmp, "zips"), altura_kernel(), os.urandom(2 * MIB), b"\0" * MIB)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def check(self, d):
        return subprocess.run(["bash", CHECK, d], capture_output=True, text=True)

    def mutate(self, name, fn):
        d = os.path.join(self.tmp, name)
        shutil.copytree(os.path.join(self.tmp, "zips"), d)
        fn(d)
        # zips.json follows the change, so only the content checks can catch it
        zp = os.path.join(d, "zips.json")
        with open(zp) as f:
            zj = json.load(f)
        for e in zj["zips"]:
            p = os.path.join(d, e["name"])
            e["size"], e["sha256"] = os.path.getsize(p), file_sha(p)
        with open(zp, "w") as f:
            json.dump(zj, f)
        return d

    @staticmethod
    def rewrite(path, entry, fn):
        tmp = path + ".tmp"
        with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dst:
            for i in src.infolist():
                data = src.read(i.filename)
                if i.filename == entry:
                    data = fn(data)
                dst.writestr(i, data)
        os.replace(tmp, path)

    def test_good_zips_pass(self):
        r = self.check(os.path.join(self.tmp, "zips"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("installer zips OK", r.stdout)

    def test_mutated_zips_fail(self):
        ubn = "META-INF/com/google/android/update-binary"
        inst = "AlturaOS-Mobile-Y9-1.1-install.zip"
        cases = {
            "dd to system": lambda d: self.rewrite(os.path.join(d, inst), ubn, lambda b: b.replace(
                b'exit 0\n', b'dd if=/dev/zero of="$(part system)" bs=1048576 count=1\nexit 0\n', 1)),
            "wipe": lambda d: self.rewrite(os.path.join(d, inst), ubn, lambda b: b.replace(
                b'exit 0\n', b'twrp wipe data\nexit 0\n', 1)),
            "rm -rf relative": lambda d: self.rewrite(os.path.join(d, inst), ubn, lambda b: b.replace(
                b'exit 0\n', b'rm -rf "$DATA_DIR/media"\nexit 0\n', 1)),
            "reboot": lambda d: self.rewrite(os.path.join(d, "AlturaOS-Mobile-Y9-1.1-remove.zip"), ubn,
                                             lambda b: b.replace(b'exit 0\n', b'reboot\nexit 0\n', 1)),
            "build.json sha": lambda d: self.rewrite(os.path.join(d, inst), "altura/kernel.img",
                                                     lambda b: b[:-1] + bytes([b[-1] ^ 1])),
            "piece changed": lambda d: self.rewrite(os.path.join(d, "AlturaOS-Mobile-Y9-1.1-rootfs-part1.zip"),
                                                    "altura/rootfs.img.000", lambda b: b[:-1] + bytes([b[-1] ^ 1])),
            # safety review 4: ext4 without noload, and an untyped mount
            "ext4 without noload": lambda d: self.rewrite(os.path.join(d, inst), ubn, lambda b: b.replace(
                b'mount -o ro,noload -t ext4', b'mount -o ro -t ext4', 1)),
            "untyped mount": lambda d: self.rewrite(os.path.join(d, inst), ubn, lambda b: b.replace(
                b'exit 0\n', b'mount -o ro "$(part vendor)" /tmp/v\nexit 0\n', 1)),
        }
        for name, fn in cases.items():
            with self.subTest(name):
                d = self.mutate(name.replace(" ", "_"), fn)
                r = self.check(d)
                self.assertNotEqual(r.returncode, 0, name + "\n" + r.stdout + r.stderr)
                self.assertNotIn("differs from zips.json", r.stdout)


class HeaderLengthTest(unittest.TestCase):
    """The installer's hdr_len (sh + od) against bootimg_v0.py's layout and the released headers."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def sh_hdr_len(self, path, script=UB):
        with open(script) as f:
            text = f.read()
        fn = text[text.index("hdr_len() {"):text.index("\nimg_len() {")]
        prog = fn + '\nhdr_len "$1" 0\n'
        return subprocess.run(["sh", "-c", prog, "sh", path], capture_output=True, text=True).stdout.strip()

    def bash_hdr_len(self, path):
        r = subprocess.run(["bash", BOOTCTL, "--header-length", path], capture_output=True, text=True)
        return r.stdout.strip()

    def test_against_bootimg_v0(self):
        spec = importlib.util.spec_from_file_location("bootimg_v0", BOOTIMG_V0)
        bi = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bi)
        for page, k, r, s in ((2048, 5000, 0, 0), (2048, 4096, 1, 0), (4096, 70000, 3000, 10), (2048, 2048, 2049, 4097)):
            img = bootimg(os.urandom(k), page=page, version=0, ramdisk=os.urandom(r) if r else b"",
                          second=os.urandom(s) if s else b"")
            # bootimg_v0 needs the sizes it parses; for empty pieces our builder adds nothing
            _k, _r, _s, end = bi.layout(img, bi.parse(img))
            p = os.path.join(self.tmp, "i.img")
            with open(p, "wb") as f:
                f.write(img + b"\0" * 8192)
            self.assertEqual(int(self.sh_hdr_len(p)), end)
            self.assertEqual(int(self.bash_hdr_len(p)), end)

    def test_released_headers(self):
        with open(os.path.join(FIX, "kernel-headers.json")) as f:
            imgs = json.load(f)["images"]
        for i in imgs:
            hdr = struct.pack("<8s10I16s512s32s1024s", b"ANDROID!", i["kernel_size"], 0, i["ramdisk_size"], 0,
                              i["second_size"], 0, 0, i["page_size"], i["header_version"], 0, b"", b"", b"", b"")
            hdr += struct.pack("<IQI", i["recovery_dtbo_size"], 0, 1648)
            p = os.path.join(self.tmp, "h.img")
            with open(p, "wb") as f:
                f.write(hdr + b"\0" * 64)
            self.assertEqual(int(self.sh_hdr_len(p)), i["file_bytes"], i["name"])
            self.assertEqual(int(self.bash_hdr_len(p)), i["file_bytes"], i["name"])
        self.assertEqual(imgs[0]["file_bytes"], 13094912)
        # the installer's table uses the same lengths
        with open(UB) as f:
            text = f.read()
        for i in imgs:
            self.assertIn(f"13094912 {i['sha256']}", text)

    def test_v1_dtbo_and_huawei_offset(self):
        img = bootimg(os.urandom(9000), version=1, dtbo=os.urandom(3000), huawei_header=True)
        p = os.path.join(self.tmp, "hw.img")
        with open(p, "wb") as f:
            f.write(img + b"\0" * 5000)
        with open(UB) as f:
            text = f.read()
        fn = text[text.index("hdr_len() {"):text.index("\n# Known kernels")]
        out = subprocess.run(["sh", "-c", fn + '\nimg_len "$1"\n', "sh", p], capture_output=True, text=True).stdout.strip()
        self.assertEqual(int(out), len(img))
        self.assertEqual(int(self.bash_hdr_len(p)), len(img))


FAKE_ADB = r"""#!/bin/sh
# A fake adb for the PC script tests: runs phone commands locally in the sandbox, with the
# phone's absolute paths moved into $FAKE_ROOT.
echo "adb $*" >> "$MOCK_LOG"
# Like adbd without a PTY, the phone command's stdout is a socket (not a pipe): opening
# /proc/self/fd/1 then fails with ENXIO (safety review 3).
SOCK_RELAY='import socket, subprocess, sys
a, b = socket.socketpair()
p = subprocess.Popen(["sh", "-c", sys.argv[1]], stdout=b.fileno())
b.close()
while True:
    d = a.recv(65536)
    if not d:
        break
    sys.stdout.buffer.write(d)
    sys.stdout.buffer.flush()
sys.exit(p.wait())'
map() { printf '%s' "$1" | sed -e "s#/dev/block/#$FAKE_ROOT/dev/block/#g" -e "s#/external_sd#$FAKE_ROOT/external_sd#g" \
  -e "s#/data/altura#$FAKE_ROOT/data/altura#g" -e "s#/proc/mounts#$FAKE_ROOT/mounts#g" -e "s#/proc/cmdline#$FAKE_ROOT/cmdline#g" \
  -e "s#/tmp/altura-pc#$FAKE_ROOT/tmp/altura-pc#g" -e "s#/vendor/etc#$FAKE_ROOT/vendor/etc#g" -e "s#/sys/fs/pstore#$FAKE_ROOT/pstore#g"; }
case "$1" in
  get-state) echo "${FAKE_STATE:-recovery}" ;;
  shell) shift; if [ "$*" = "id -u" ]; then echo 0; exit 0; fi  # TWRP's adb runs as root
         if [ "$1" = getprop ]; then exec getprop "$2"; fi
         c="$(map "$*")"; exec python3 -c "$SOCK_RELAY" "$c" ;;
  exec-out) shift; c="$(map "$*")"; exec python3 -c "$SOCK_RELAY" "$c" ;;
  push) cp "$2" "$(map "$3")" ;;
  pull) cp -r "$(map "$2")" "$3" ;;
  reboot) echo "rebooted $2" >> "$MOCK_LOG" ;;
  *) echo "fake adb: $*" >&2; exit 1 ;;
esac
"""


class PcScriptTest(unittest.TestCase):
    """altura-y9-pc.sh against a fake adb that runs the phone side in a Phone sandbox."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.kernel = altura_kernel()
        cls.zips = build_zips(os.path.join(cls.tmp, "zips"), cls.kernel, os.urandom(2 * MIB), b"\0" * MIB)
        cls.android = android_partition(5)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def run_pc(self, ph, *args, cwd):
        with open(os.path.join(ph.bin, "adb"), "w") as f:
            f.write(FAKE_ADB)
        os.chmod(os.path.join(ph.bin, "adb"), 0o755)
        env = ph.env({"FAKE_ROOT": ph.root})
        # the phone side must use the default phone paths, which the fake adb moves
        for k in ("EXP_TEST_BYNAME_DIRS", "EXP_TEST_SD_DIR", "EXP_TEST_MOUNTS", "EXP_TEST_DATA_DIR"):
            env.pop(k)
        os.makedirs(os.path.join(ph.root, "tmp", "altura-pc"), exist_ok=True)
        r = subprocess.run(["bash", PC, *args], env=env, cwd=cwd, capture_output=True, text=True, timeout=600)
        return r.returncode, r.stdout + r.stderr

    def test_facts_install_switch(self):
        ph = Phone(tempfile.mkdtemp(dir=self.tmp), self.android)
        # the fake adb maps /dev/block/ to the sandbox: by-name must exist there
        with open(os.path.join(ph.root, "cmdline"), "w") as f:
            f.write("loglevel=4 androidboot.serialno=ABC123 skip_initramfs androidboot.mode=normal\n")
        with open(ph.block("misc"), "r+b") as f:
            f.write(b"boot-recovery".ljust(64, b"\0") + b"recovery\n--wipe_data\n")
        cwd = tempfile.mkdtemp(dir=self.tmp)
        rc, out = self.run_pc(ph, "facts", cwd=cwd)
        self.assertEqual(rc, 0, out)
        facts = [n for n in os.listdir(cwd) if n.startswith("altura-y9-facts-")]
        self.assertEqual(len(facts), 1)
        with open(os.path.join(cwd, facts[0])) as f:
            text = f.read()
        self.assertIn("androidboot.serialno=<redacted>", text)
        self.assertNotIn("ABC123", text)
        self.assertIn("erecovery_ramdisk: unknown", text)  # the real table has no fake image
        self.assertIn("pending wipe", text)
        self.assertIn(f"sha256 (whole): {sha(self.android)}", text)
        with open(ph.block("misc"), "r+b") as f:
            f.write(b"\0" * 832)
        # install through TWRP: PC backup first, then the update-binary
        before = ph.digests()
        env_extra = {}
        with open(os.path.join(ph.bin, "adb"), "w") as f:
            f.write(FAKE_ADB)
        os.chmod(os.path.join(ph.bin, "adb"), 0o755)
        env = ph.env(dict(env_extra, FAKE_ROOT=ph.root))
        for k in ("EXP_TEST_BYNAME_DIRS", "EXP_TEST_SD_DIR", "EXP_TEST_MOUNTS", "EXP_TEST_DATA_DIR"):
            env.pop(k)
        # the update-binary runs inside "sh -c" of the fake adb: give it the sandbox paths
        env.update({"EXP_TEST_BYNAME_DIRS": ph.byname, "EXP_TEST_SD_DIR": ph.sd,
                    "EXP_TEST_MOUNTS": ph.mounts, "EXP_TEST_DATA_DIR": ph.data})
        os.makedirs(os.path.join(ph.root, "tmp", "altura-pc"), exist_ok=True)
        r = subprocess.run(["bash", PC, "install", os.path.dirname(self.zips["install"])], env=env, cwd=cwd,
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # the installer's ui_print lines reach the PC (stdout of "adb shell" is a socket)
        self.assertIn("Altura OS Mobile 1.1 for Huawei Y9 2019", r.stdout)
        self.assertNotIn("/proc/self/fd", r.stdout + r.stderr)
        pcb = [n for n in os.listdir(cwd) if n.startswith("altura-y9-pc-backup-kernel-") and n.endswith(".img")]
        self.assertEqual(len(pcb), 1, os.listdir(cwd))
        with open(os.path.join(cwd, pcb[0]), "rb") as f:
            self.assertEqual(f.read(), self.android)
        self.assertEqual(ph.read("kernel")[:len(self.kernel)], self.kernel)
        with open(os.path.join(ph.store, "manifest.json")) as f:
            self.assertEqual(json.load(f)["installer"], "pc")
        self.assertFalse(os.path.exists(os.path.join(ph.bk_dir, "altura-pc")))
        for n in Phone.PARTS:
            if n != "kernel":
                self.assertEqual(ph.digests()[n], before[n], n)
        # to-android through the PC
        r = subprocess.run(["bash", PC, "to-android", os.path.dirname(self.zips["install"])], env=env, cwd=cwd,
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(ph.read("kernel"), self.android)
        # not in TWRP: refused
        env["FAKE_STATE"] = "device"
        r = subprocess.run(["bash", PC, "to-altura", os.path.dirname(self.zips["install"])], env=env, cwd=cwd,
                           capture_output=True, text=True, timeout=600)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("must be in TWRP", r.stderr)


SYS_PARTS = {"kernel": KERN_PART, "misc": 2 * MIB, "system": 65536, "userdata": 65536, "erecovery_ramdisk": 65536}


class FakeSys:
    """A fake /sys/class/block with PARTNAME and size, and partition files under dev/."""

    def __init__(self, root, kernel_bytes, misc=b""):
        self.root = root
        self.sys = os.path.join(root, "sys", "class", "block")
        self.dev = os.path.join(root, "dev")
        self.bin = os.path.join(root, "bin")
        self.store = os.path.join(root, "store", "altura")
        self.log = os.path.join(root, "calls.log")
        for d in (self.sys, self.dev, self.bin, os.path.join(self.store, "kernels")):
            os.makedirs(d, exist_ok=True)
        for i, (name, size) in enumerate(SYS_PARTS.items(), 1):
            node = f"mmcblk0p{i}"
            os.makedirs(os.path.join(self.sys, node))
            with open(os.path.join(self.sys, node, "uevent"), "w") as f:
                f.write(f"MAJOR=179\nMINOR={i}\nDEVNAME={node}\nDEVTYPE=partition\nPARTN={i}\nPARTNAME={name}\n")
            with open(os.path.join(self.sys, node, "size"), "w") as f:
                f.write(f"{size // 512}\n")
            body = kernel_bytes if name == "kernel" else (misc.ljust(size, b"\0") if name == "misc" else b"\xa5" * size)
            with open(os.path.join(self.dev, node), "wb") as f:
                f.write(body)
        mocks = {
            "blockdev": 'echo "blockdev $*" >> "$MOCK_LOG"\nexit 0\n',
            "systemctl": 'echo "systemctl $*" >> "$MOCK_LOG"\nexit 0\n',
            "reboot": 'echo "reboot $*" >> "$MOCK_LOG"\nexit 0\n',
            "sync": 'exit 0\n',
            "dd": (f'of=""; iff=""\nfor a in "$@"; do case "$a" in of=*) of="${{a#of=}}" ;; if=*) iff="${{a#if=}}" ;; esac; done\n'
                   'echo "dd $*" >> "$MOCK_LOG"\n'
                   'args=""\nfor a in "$@"; do case "$a" in iflag=direct|oflag=direct) ;; *) args="$args $a" ;; esac; done\n'
                   f'# shellcheck disable=SC2086\n{REAL_DD} $args; rc=$?\n'
                   'c=0\n'
                   'case "$of" in */dev/mmcblk0p*) case "${MOCK_DD_CORRUPT:-}" in all) c=1 ;; first) case "$iff" in *altura.img|*android.img) [ -e "$MOCK_LOG.once" ] || { c=1; : > "$MOCK_LOG.once"; } ;; esac ;; target) case "$iff" in *"$MOCK_TARGET") c=1 ;; esac ;; esac ;; esac\n'
                   f'[ "$c" = 1 ] && printf Z | {REAL_DD} of="$of" bs=1 seek=100 conv=notrunc 2>/dev/null\n'
                   'exit $rc\n'),
        }
        for name, body in mocks.items():
            p = os.path.join(self.bin, name)
            with open(p, "w") as f:
                f.write("#!/bin/sh\n" + body)
            os.chmod(p, 0o755)
        open(self.log, "w").close()

    def node(self, name):
        i = list(SYS_PARTS).index(name) + 1
        return os.path.join(self.dev, f"mmcblk0p{i}")

    def read(self, name):
        with open(self.node(name), "rb") as f:
            return f.read()

    def put_store(self, android, altura, manifest=True):
        k = os.path.join(self.store, "kernels")
        for n, b in (("android.img", android), ("altura.img", altura)):
            with open(os.path.join(k, n), "wb") as f:
                f.write(b)
            with open(os.path.join(k, n + ".sha256"), "w") as f:
                f.write(f"{sha(b)}  {n}\n")
        if manifest:
            with open(os.path.join(self.store, "manifest.json"), "w") as f:
                f.write('{"format": 1,\n "files": {\n'
                        f'  "kernels/android.img": {{"size": {len(android)}, "sha256": "{sha(android)}", "kind": "x"}},\n'
                        f'  "kernels/altura.img": {{"size": {len(altura)}, "sha256": "{sha(altura)}", "release": "r"}}\n'
                        ' }}\n')

    def env(self, extra=None):
        e = dict(os.environ)
        e.update({"PATH": self.bin + os.pathsep + os.environ["PATH"], "MOCK_LOG": self.log,
                  "ALTURA_Y9_TEST_SYSFS": self.sys, "ALTURA_Y9_TEST_DEV": self.dev,
                  "ALTURA_Y9_TEST_STORE": self.store, "ALTURA_Y9_TEST_NO_ROOT_CHECK": "1",
                  "ALTURA_Y9_TEST_DROP_CACHES": os.path.join(self.root, "drop_caches")})
        e.update(extra or {})
        return e

    def run(self, prog, *args, env=None):
        open(self.log, "w").close()
        r = subprocess.run(["bash", prog, *args], env=self.env(env), capture_output=True, text=True, timeout=120)
        with open(self.log) as f:
            calls = [l.rstrip("\n") for l in f]
        return r.returncode, r.stdout + r.stderr, calls


class BootctlTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.android = android_partition(3)
        self.altura = altura_kernel()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def fake(self, current, **kw):
        fs = FakeSys(tempfile.mkdtemp(dir=self.tmp), current, **kw)
        fs.put_store(self.android, self.altura)
        return fs

    def on_altura(self):
        return self.altura + self.android[len(self.altura):]

    def test_android_success_reboots(self):
        fs = self.fake(self.on_altura())
        rc, out, calls = fs.run(BOOTCTL, "android")
        self.assertEqual(rc, 0, out)
        self.assertEqual(fs.read("kernel"), self.android)
        self.assertIn("systemctl reboot", calls)
        rw = [c for c in calls if "--setrw" in c]
        ro = [c for c in calls if "--setro" in c]
        self.assertTrue(rw and ro and calls.index(ro[-1]) > calls.index(rw[0]))
        self.assertTrue(any("iflag=direct" in c for c in calls), calls)
        self.assertTrue(any("conv=fsync" in c for c in calls if c.startswith("dd ")), calls)

    def test_altura_success(self):
        fs = self.fake(self.android)
        rc, out, calls = fs.run(BOOTCTL, "altura")
        self.assertEqual(rc, 0, out)
        self.assertEqual(fs.read("kernel")[:len(self.altura)], self.altura)
        self.assertIn("systemctl reboot", calls)

    def test_refusals(self):
        cases = [
            ("unknown kernel", android_partition(9), None, "unknown kernel in the partition"),
            ("bad target sha", self.on_altura(), "corrupt-android", "does not match"),
            ("wrong size", self.on_altura(), "size", "not exactly 25165824"),
            ("no partition", self.on_altura(), "noname", "no partition named kernel"),
            ("bad arg", self.on_altura(), "arg", "usage"),
        ]
        for name, cur, mutate, msg in cases:
            with self.subTest(name):
                fs = self.fake(cur)
                arg = "android"
                if mutate == "corrupt-android":
                    with open(os.path.join(fs.store, "kernels", "android.img"), "r+b") as f:
                        f.write(b"XX")
                if mutate == "size":
                    with open(os.path.join(fs.sys, "mmcblk0p1", "size"), "w") as f:
                        f.write("65536\n")
                if mutate == "noname":
                    p = os.path.join(fs.sys, "mmcblk0p1", "uevent")
                    with open(p) as f:
                        t = f.read()
                    with open(p, "w") as f:
                        f.write(t.replace("PARTNAME=kernel", "PARTNAME=erecovery_kernel"))
                if mutate == "arg":
                    arg = "recovery"
                before = fs.read("kernel")
                rc, out, calls = fs.run(BOOTCTL, arg)
                self.assertNotEqual(rc, 0, out)
                self.assertIn(msg, out)
                self.assertEqual(fs.read("kernel"), before)
                self.assertFalse(any(c.startswith(("systemctl", "reboot")) for c in calls), calls)
                self.assertFalse([c for c in calls if c.startswith("dd ") and "of=" in c])

    def test_one_failure_rewrites(self):
        fs = self.fake(self.on_altura())
        rc, out, calls = fs.run(BOOTCTL, "android", env={"MOCK_DD_CORRUPT": "first"})
        self.assertEqual(rc, 0, out)
        self.assertEqual(fs.read("kernel"), self.android)
        self.assertIn("systemctl reboot", calls)

    def test_target_fails_previous_restored_no_reboot(self):
        fs = self.fake(self.on_altura())
        rc, out, calls = fs.run(BOOTCTL, "android", env={"MOCK_DD_CORRUPT": "target", "MOCK_TARGET": "android.img"})
        self.assertNotEqual(rc, 0)
        self.assertEqual(fs.read("kernel")[:len(self.altura)], self.altura)
        self.assertFalse(any(c.startswith(("systemctl", "reboot")) for c in calls), calls)
        self.assertEqual(calls[-1].split()[:2], ["blockdev", "--setro"])

    def test_double_failure_never_reboots(self):
        fs = self.fake(self.on_altura())
        rc, out, calls = fs.run(BOOTCTL, "android", env={"MOCK_DD_CORRUPT": "all"})
        self.assertEqual(rc, 2, out)
        self.assertFalse(any(c.startswith(("systemctl", "reboot")) for c in calls), calls)
        self.assertIn("fastboot flash kernel", out)
        self.assertIn("/data/altura/to-android.zip", out)
        self.assertEqual(calls[-1].split()[:2], ["blockdev", "--setro"])

    def test_boot_target_and_policy(self):
        with open(TARGET_JSON) as f:
            t = json.load(f)
        self.assertEqual(t["id"], "y9-android")
        self.assertEqual(t["label"], "Restart into Android")
        self.assertEqual(t["command"], ["/usr/bin/pkexec", "/usr/libexec/altura-y9/bootctl", "android"])
        self.assertTrue(t["confirm"])
        with open(POLKIT) as f:
            p = f.read()
        self.assertIn('<action id="org.altura.y9.bootctl">', p)
        self.assertIn("/usr/libexec/altura-y9/bootctl", p)
        self.assertIn("<allow_active>auth_admin_keep</allow_active>", p)
        self.assertIn("<allow_any>no</allow_any>", p)

    def test_bootctl_polkit_rule(self):
        # safety review 2: the phone session has no polkit agent, so without this rule pkexec
        # fails with "No authentication agent found" and "Restart into Android" never works.
        with open(BOOTCTL_RULE) as f:
            rule = f.read()
        self.assertIn('"org.altura.y9.bootctl"', rule)
        self.assertIn('action.lookup("command_line") === "/usr/libexec/altura-y9/bootctl android"', rule)
        for need in ("subject.local", "subject.active", 'subject.user === "altura"'):
            self.assertIn(need, rule)
        node = shutil.which("node") or shutil.which("nodejs")
        if not node:
            self.skipTest("node not installed")
        js = r"""
const fs = require("fs");
let fn = null;
const polkit = {Result: {YES: "yes", NO: "no", NOT_HANDLED: "nh"}, addRule: f => { fn = f; }};
new Function("polkit", fs.readFileSync(process.argv[process.argv.length - 1], "utf8"))(polkit);
const act = (id, cl) => ({id: id, lookup: k => (k === "command_line" ? cl : undefined)});
const subj = (o) => Object.assign({local: true, active: true, user: "altura"}, o);
const A = "org.altura.y9.bootctl", CL = "/usr/libexec/altura-y9/bootctl android";
console.log(JSON.stringify([
  fn(act(A, CL), subj({})),
  fn(act(A, "/usr/libexec/altura-y9/bootctl altura"), subj({})),
  fn(act(A, CL + " x"), subj({})),
  fn(act(A, CL), subj({active: false})),
  fn(act(A, CL), subj({local: false})),
  fn(act(A, CL), subj({user: "nobody"})),
  fn(act("org.freedesktop.udisks2.modify-device", CL), subj({})),
]));
"""
        out = subprocess.run([node, "-e", js, BOOTCTL_RULE], capture_output=True, text=True,
                             check=True).stdout
        self.assertEqual(json.loads(out), ["yes", "nh", "nh", "nh", "nh", "nh", "nh"])


class ClearBcbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def misc(self, cmd, recovery):
        b = cmd.ljust(32, b"\0") + b"\0" * 32 + recovery.ljust(768, b"\0")
        return b + b"tail-of-misc-must-stay" + b"\x77" * 100

    def fake(self, misc):
        return FakeSys(tempfile.mkdtemp(dir=self.tmp), android_partition(1), misc=misc)

    def test_clears_a_pending_wipe(self):
        m = self.misc(b"boot-recovery", b"recovery\n--wipe_data\n--reason=x\n")
        fs = self.fake(m)
        rc, out, calls = fs.run(CLEARBCB, "--yes")
        self.assertEqual(rc, 0, out)
        got = fs.read("misc")
        self.assertEqual(got[:832], b"\0" * 832)
        self.assertEqual(got[832:832 + len(m) - 832], m[832:])
        self.assertTrue(any("--setrw" in c for c in calls))
        self.assertEqual([c for c in calls if c.startswith("blockdev")][-1].split()[:2], ["blockdev", "--setro"])
        self.assertTrue(any("conv=notrunc,fsync" in c for c in calls if c.startswith("dd ")))
        self.assertFalse(any(c.startswith(("systemctl", "reboot")) for c in calls))

    def test_refusals(self):
        for name, m, args in (
                ("no --yes", self.misc(b"boot-recovery", b"recovery\n--wipe_data\n"), []),
                ("not boot-recovery", self.misc(b"boot-erecovery", b"recovery\n--wipe_data\n"), ["--yes"]),
                ("no wipe", self.misc(b"boot-recovery", b"recovery\n--update_package=x\n"), ["--yes"]),
                ("empty", b"", ["--yes"])):
            with self.subTest(name):
                fs = self.fake(m)
                before = fs.read("misc")
                rc, out, calls = fs.run(CLEARBCB, *args)
                self.assertNotEqual(rc, 0, out)
                self.assertEqual(fs.read("misc"), before)
                self.assertFalse([c for c in calls if c.startswith("dd ") and "of=" in c])
                self.assertFalse(any("--setrw" in c for c in calls))


class StaticScriptTest(unittest.TestCase):
    SH = [UB]
    BASH = [CHECK, PC, BOOTCTL, CLEARBCB]

    def test_parse(self):
        for p in self.SH:
            self.assertEqual(subprocess.run(["sh", "-n", p]).returncode, 0, p)
        for p in self.BASH:
            self.assertEqual(subprocess.run(["bash", "-n", p]).returncode, 0, p)
        self.assertEqual(subprocess.run([sys.executable, "-m", "py_compile", MAKE_ZIPS]).returncode, 0)

    @unittest.skipUnless(SHELLCHECK, "shellcheck not installed")
    def test_shellcheck(self):
        r = subprocess.run([SHELLCHECK, "-s", "sh", UB], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)
        for p in self.BASH:
            r = subprocess.run([SHELLCHECK, "-s", "bash", p], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, p + "\n" + r.stdout)

    def test_no_and_or_chains(self):
        # A && B || C is not allowed in shipped scripts
        pat = re.compile(r"&&[^#\n]*\|\|")
        for p in self.SH + self.BASH:
            with open(p) as f:
                for i, line in enumerate(f, 1):
                    code = line.split(" #", 1)[0]
                    if line.lstrip().startswith("#"):
                        continue
                    self.assertFalse(pat.search(code) and "[[" not in code and "if " not in code.lstrip()[:3],
                                     f"{p}:{i}: {line.strip()}")

    def test_pc_script_never_erases_or_flashes_other_partitions(self):
        with open(PC) as f:
            code = [l for l in f if not l.lstrip().startswith("#")]
        text = "".join(code)
        self.assertNotRegex(text, r"fastboot\"?\s+(erase|format|oem|flashing)\b")
        for m in re.finditer(r"fastboot[^\n]*?\bflash\s+(\S+)", text):
            self.assertIn(m.group(1).strip("\"'"), ("kernel", '"$KPART_NAME"'), m.group(0))
        self.assertNotRegex(text, r"\b(mkfs|mke2fs|make_f2fs|sgdisk|parted|blkdiscard)\b")
        for name in ("facts", "install", "to-android", "to-altura", "remove", "logs"):
            self.assertIn(f"{name})", text)
        for key in ("serial", "serialno", "imei", "meid", "sn", "uid", "mac", "bt_addr", "wifi_mac",
                    "boardid", "psid", "nvme"):
            self.assertIn(key, text)


if __name__ == "__main__":
    unittest.main()

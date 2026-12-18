"""Tests for the JKM-LX2 personal PixelOS 14 build (keeps data, replaces the kernel; opt-in everywhere):

  * update-binary-pixelos14 run as TWRP would run it, but against files instead of block devices
    (EXP_TEST_* path overrides and the mocked getprop/setprop/blockdev/mount/umount/sleep of
    test_pe_pure.py, plus mocked dd/df here): it aborts with nothing written on a wrong device,
    vendor, partition size, missing microSD card, full card, bad zip or bad kernel image; it saves
    the whole kernel partition to the microSD card and verifies it before writing anything; it
    writes system and then kernel exactly and nothing else; a failed system write leaves the kernel
    alone; a failed kernel write is retried and then the backup is written back; it never reboots
    or sets a property;
  * check-installer-pixelos14.sh accepts the installer and rejects tampered ones;
    make-flashable-zip.py --kernel-image;
  * make-erofs-system.py build/compare and check-kernel-image.py on small inputs;
  * pe-pure-base-manifest.py --profile pixelos14-pure;
  * the workflow, the removal list and the release doc.

Run: python3 -m unittest discover -s tests/rom -p 'test_pixelos14.py'
Set PIXELOS14_REAL_ZIP=<zip>, PIXELOS14_REAL_SYS=<system.img> and PIXELOS14_REAL_KERNEL=<kernel.img>
(optionally PIXELOS14_REAL_WORK=<dir>) to run the installer mock against a real built zip too
(writes a 22 GB file).
"""
import gzip
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("pe_pure_helpers", os.path.join(HERE, "test_pe_pure.py"))
_h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_h)
Sandbox, sha, file_sha, touch, mkimg = _h.Sandbox, _h.sha, _h.file_sha, _h.touch, _h.mkimg
HAVE_E2FS = _h.HAVE_E2FS
pieces, fill_pieces = _h.pieces, _h.fill_pieces

REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
GSI = os.path.join(REPO, "scripts", "gsi")
DEV = os.path.join(GSI, "devices", "jkm-lx2")
UB = os.path.join(DEV, "update-binary-pixelos14")
CHECK = os.path.join(DEV, "check-installer-pixelos14.sh")
README = os.path.join(DEV, "README-pixelos14.txt")
REMOVE = os.path.join(DEV, "remove-pixelos14.txt")
EROFS = os.path.join(GSI, "make-erofs-system.py")
KCHECK = os.path.join(GSI, "check-kernel-image.py")
WORKFLOW = os.path.join(REPO, ".github", "workflows", "jkm-lx2-personal-pixelos14.yml")
DOC = os.path.join(REPO, "docs", "releases", "jkm-lx2-personal-pixelos14.md")
PX_SHA256 = "09088b4ec9a3bef71cfc843c3ac9e069ad1fd25dafcb526788d83186ee26c9f7"
KERNEL_SHA256 = "9179d72694d314530bfe73adeac4cfecfe0f578d90fa73fb931d1369ef1feccb"
FIRST_LINE = "PixelOS 14 (Android 14). Keeps your data - back up first."
KERN_PART = 25165824
JKM_SYSTEM_BYTES = 22573744128   # the owner's repartitioned JKM-LX2 (stock: 2508193792)
STOCK_SYSTEM_BYTES = 2508193792
REAL_DD = shutil.which("dd") or "/bin/dd"
REAL_DF = shutil.which("df") or "/bin/df"

# dd: the real one, then optionally damage what was written (MOCK_DD_CORRUPT: backup = the copy on
# the card, kernel = the kernel writes from the zip, kernel-all = those and the write-back).
DD_MOCK = f"""#!/bin/sh
of=""; hasif=0
for a in "$@"; do case "$a" in of=*) of="${{a#of=}}" ;; if=*) hasif=1 ;; esac; done
echo "dd $*" >> "$MOCK_LOG"
{REAL_DD} "$@"; rc=$?
c=0
case "${{MOCK_DD_CORRUPT:-}}" in
  backup) case "$of" in *backup-kernel-*) c=1 ;; esac ;;
  kernel) case "$of" in */kernel) [ "$hasif" = 0 ] && c=1 ;; esac ;;
  kernel-all) case "$of" in */kernel) c=1 ;; esac ;;
esac
[ "$c" = 1 ] && printf 'Z' | {REAL_DD} of="$of" bs=1 seek=100 conv=notrunc 2>/dev/null
exit $rc
"""
REAL_DATE = shutil.which("date") or "/bin/date"
# date: a fixed time with MOCK_DATE (so a test can pre-create the backup's file name), else the real one.
DATE_MOCK = f"""#!/bin/sh
if [ -n "${{MOCK_DATE:-}}" ]; then echo "$MOCK_DATE"; else exec {REAL_DATE} "$@"; fi
"""
DF_MOCK = f"""#!/bin/sh
if [ -n "${{MOCK_DF_KB:-}}" ]; then
  echo "Filesystem 1024-blocks Used Available Capacity Mounted on"
  echo "/dev/block/mmcblk1p1 100 0 $MOCK_DF_KB 0% /external_sd"
else
  exec {REAL_DF} "$@"
fi
"""


def fill(template, sys_img, kern_img, title="PixelOS 14 + Iceows kernel (keeps data)"):
    """The installer as make-flashable-zip.py --split-mib fills it (1 MiB pieces in these tests)."""
    return fill_pieces(template.replace("@IMAGE_BYTES@", str(len(sys_img))).replace("@IMAGE_SHA256@", sha(sys_img))
                       .replace("@KERNEL_BYTES@", str(len(kern_img))).replace("@KERNEL_SHA256@", sha(kern_img))
                       .replace("@TITLE@", title), len(sys_img))


def kernel_bytes(n, seed):
    """An Android boot image look-alike: ANDROID! magic, byte 100 = 0 (the dd mock writes 'Z' there)."""
    body = bytearray((seed * 7 + i * 13) & 0xFF for i in range(n))
    body[:8] = b"ANDROID!"
    body[100] = 0
    return bytes(body)


class PxSandbox(Sandbox):
    """Sandbox with a 24 MiB kernel partition, a mounted microSD card and the dd/df mocks."""

    def __init__(self, root, sys_part_bytes, old_kernel, sd_mounted=True, **kw):
        super().__init__(root, sys_part_bytes, 64 * 1024, **kw)
        with open(self.block("kernel"), "wb") as f:
            f.write(old_kernel)
        for name, body in (("dd", DD_MOCK), ("df", DF_MOCK), ("date", DATE_MOCK)):
            p = os.path.join(self.bin, name)
            with open(p, "w") as f:
                f.write(body)
            os.chmod(p, 0o755)
        if sd_mounted:
            with open(self.mounts, "a") as f:
                f.write(f"/dev/block/mmcblk1p1 {self.sd} vfat rw,relatime 0 0\n")
        self.bk_dir = os.path.join(self.sd, "Download", "ExperienceUpdates")
        self.drop_caches = os.path.join(root, "drop_caches")

    def run(self, zip_path, props=None, env=None):
        e = {"EXP_TEST_SD_DIR": self.sd, "EXP_TEST_DROP_CACHES": self.drop_caches}
        e.update(env or {})
        return super().run(zip_path, props=props, env=e)

    def backups(self):
        return sorted(os.listdir(self.bk_dir)) if os.path.isdir(self.bk_dir) else []


class InstallerMockRunTest(unittest.TestCase):
    SYS_BYTES = 3 * 1024 * 1024 + 4096
    KERN_BYTES = 1024 * 1024 + 123

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.sys_img = os.urandom(cls.SYS_BYTES)
        cls.kern_img = kernel_bytes(cls.KERN_BYTES, 1)
        # The stock partition: Huawei's 4096-byte header, then the boot image; 24 MiB.
        old = bytearray(kernel_bytes(KERN_PART, 2))
        old[:8] = b"HWSIGNED"
        old[4096:4104] = b"ANDROID!"
        cls.old_kernel = bytes(old)
        with open(UB) as f:
            cls.template = f.read()
        cls.zip = cls.make_zip("good.zip")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    @classmethod
    def make_zip(cls, name, ub=None, kern_img=None, sys_img=None, parts=None):
        path = os.path.join(cls.tmp, name)
        text = ub or fill(cls.template, cls.sys_img, cls.kern_img)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            zi = zipfile.ZipInfo("META-INF/com/google/android/update-binary")
            zi.external_attr = 0o755 << 16
            z.writestr(zi, text)
            z.writestr("kernel.img", kern_img if kern_img is not None else cls.kern_img)
            # The system image as make-flashable-zip.py --split-mib stores it (pieces system.img.NNN).
            for n, data in (parts if parts is not None else pieces(sys_img if sys_img is not None else cls.sys_img)):
                z.writestr(n, data)
        return path

    def sandbox(self, sys_part=None, old_kernel=None, old_sdk=None, **kw):
        root = tempfile.mkdtemp(dir=self.tmp)
        sb = PxSandbox(root, sys_part or self.SYS_BYTES + 8192, old_kernel or self.old_kernel, **kw)
        if old_sdk is not None:
            touch(os.path.join(sb.tmp, "experience-system"), "/system/build.prop",
                  f"ro.build.version.release=x\nro.build.version.sdk={old_sdk}\n")
        # The device tree the installer reads with only kirin710 reported: empty unless a test
        # writes into sb.dt (never the host's /proc/device-tree).
        sb.dt = os.path.join(root, "device-tree")
        os.makedirs(sb.dt)
        run = sb.run
        sb.run = lambda z, props=None, env=None: run(z, props=props, env=dict({"EXP_TEST_DT_DIR": sb.dt}, **(env or {})))
        return sb

    def read(self, sb, name):
        with open(sb.block(name), "rb") as f:
            return f.read()

    def assert_untouched(self, sb, before, calls, backup_allowed=False):
        self.assertEqual(sb.digests(), before)
        self.assertEqual(os.listdir(sb.cache), [])
        self.assertFalse(any(c.startswith(("setprop", "sleep")) for c in calls), calls)
        with open(os.path.join(sb.sd, "photo.jpg"), "rb") as f:
            self.assertEqual(f.read(), b"keep me")
        if not backup_allowed:
            self.assertEqual(sb.backups(), [])

    def assert_backup(self, sb, kind="unknown", old=None):
        old = old or self.old_kernel
        files = sb.backups()
        self.assertEqual(len(files), 3, files)
        img = [f for f in files if f.endswith(".img")][0]
        self.assertRegex(img, rf"^backup-kernel-{kind}-\d{{8}}-\d{{6}}\.img$")
        with open(os.path.join(sb.bk_dir, img), "rb") as f:
            self.assertEqual(f.read(), old)
        with open(os.path.join(sb.bk_dir, img + ".sha256")) as f:
            self.assertEqual(f.read(), f"{sha(old)}  {img}\n")
        # The page cache was dropped before the copy was read back.
        with open(sb.drop_caches) as f:
            self.assertEqual(f.read(), "3\n")
        with open(os.path.join(sb.bk_dir, img[:-4] + ".txt")) as f:
            self.assertIn(f"fastboot flash kernel {img}", f.read())
        return img

    def test_success_backs_up_then_writes_system_and_kernel(self):
        sb = self.sandbox(old_sdk=33)
        before = sb.digests()
        rc, out, calls = sb.run(self.zip)
        self.assertEqual(rc, 0, out)
        sysdata = self.read(sb, "system")
        self.assertEqual(sysdata[:self.SYS_BYTES], self.sys_img)
        self.assertEqual(sysdata[self.SYS_BYTES:], bytes([0xA5]) * (len(sysdata) - self.SYS_BYTES))
        kern = self.read(sb, "kernel")
        self.assertEqual(len(kern), KERN_PART)
        self.assertEqual(kern[:self.KERN_BYTES], self.kern_img)
        self.assertEqual(kern[self.KERN_BYTES:], self.old_kernel[self.KERN_BYTES:])   # tail left as it was
        after = sb.digests()
        for n in Sandbox.PARTS:
            if n not in ("system", "kernel"):
                self.assertEqual(after[n], before[n], n)
        self.assertEqual(os.listdir(sb.cache), [])
        with open(os.path.join(sb.sd, "photo.jpg"), "rb") as f:
            self.assertEqual(f.read(), b"keep me")
        img = self.assert_backup(sb)
        self.assertFalse(any(c.startswith(("setprop", "sleep")) for c in calls), calls)
        self.assertEqual([c for c in calls if c.startswith("blockdev --flushbufs")],
                         [f"blockdev --flushbufs {sb.block('system')}", f"blockdev --flushbufs {sb.block('kernel')}"])
        dds = [c for c in calls if c.startswith("dd ")]
        self.assertEqual(dds, [f"dd if={sb.block('kernel')} of={os.path.join(sb.bk_dir, img)} bs=1048576",
                               f"dd of={sb.block('system')} bs=4194304 conv=notrunc",
                               f"dd of={sb.block('kernel')} bs=1048576 conv=notrunc"])
        mounts = [c for c in calls if c.startswith("mount ")]
        self.assertTrue(mounts and all(c.startswith("mount -o ro ") for c in mounts), mounts)
        for want in ("Device: jkm jkm JKM-LX2", "Vendor VNDK version: 28", "Installed now: Android 13 (API 33). Upgrading to",
                     "Kernel backup verified", "System verified (SHA-256 matches).", "!! Kernel now: NOT the stock",
                     "Kernel verified (SHA-256 matches).", "Tap Reboot system now.",
                     "choose Factory data reset (ERASES the", f"fastboot flash kernel {img}", "Not boot-tested",
                     "permissive"):
            self.assertIn(want, out)
        self.assertNotIn("ERROR", out)

    def test_progress_reaches_the_end_in_order(self):
        sb = self.sandbox()
        rc, out, _ = sb.run(self.zip)
        self.assertEqual(rc, 0, out)
        lines = [l for l in sb.last_stdout.splitlines() if l.startswith(("progress ", "set_progress "))]
        portions = [float(l.split()[1]) for l in lines if l.startswith("progress ")]
        self.assertAlmostEqual(sum(portions), 1.0, places=6)
        self.assertEqual(lines[-1], "set_progress 1")

    def test_kernel_already_new_is_not_rewritten(self):
        old = bytearray(self.old_kernel)
        old[:self.KERN_BYTES] = self.kern_img
        sb = self.sandbox(old_kernel=bytes(old))
        rc, out, calls = sb.run(self.zip)
        self.assertEqual(rc, 0, out)
        self.assertIn("Kernel: already this image, not written again.", out)
        self.assertIn("Kernel now: this Iceows kernel (installed before).", out)
        self.assertEqual(self.read(sb, "kernel"), bytes(old))
        self.assertEqual(len([c for c in calls if c.startswith("dd ")]), 2)   # backup + system
        img = self.assert_backup(sb, "iceows", bytes(old))
        # No stock backup on the card: the restore steps say so instead of naming the Iceows copy
        # as if it were the stock kernel.
        self.assertIn("!! no stock kernel backup is on this card:", out)
        self.assertIn(f"fastboot flash kernel {img}", out)

    def test_stock_kernel_backup_is_named_and_used_for_the_restore(self):
        stock = sha(self.old_kernel)
        sb = self.sandbox()
        rc, out, _ = sb.run(self.zip, env={"EXP_TEST_STOCK_KERNEL_SHA256": stock})
        self.assertEqual(rc, 0, out)
        self.assertIn("Kernel now: the stock JKM-LX2 9.1.0.373 kernel.", out)
        img = self.assert_backup(sb, "stock")
        self.assertIn(f"Stock kernel backup for fastboot: {img}", out)
        self.assertIn(f"fastboot flash kernel {img}", out)
        # A reinstall over the Iceows kernel: its backup is the Iceows kernel, and the restore
        # steps name the earlier stock backup (checked against the stock SHA-256).
        rc, out2, _ = sb.run(self.zip, env={"EXP_TEST_STOCK_KERNEL_SHA256": stock, "MOCK_DATE": "20991231-235959"})
        self.assertEqual(rc, 0, out2)
        self.assertIn("Kernel now: this Iceows kernel (installed before).", out2)
        self.assertIn("backup-kernel-iceows-20991231-235959.img", sb.backups())
        self.assertIn(f"fastboot flash kernel {img}", out2)
        self.assertNotIn("fastboot flash kernel backup-kernel-iceows", out2)
        # The stock backup is still there, unchanged.
        with open(os.path.join(sb.bk_dir, img), "rb") as f:
            self.assertEqual(f.read(), self.old_kernel)

    def test_backups_are_never_written_over(self):
        sb = self.sandbox()
        os.makedirs(sb.bk_dir)
        name = "backup-kernel-unknown-20991231-235959"
        taken = os.path.join(sb.bk_dir, name + ".img")
        with open(taken, "wb") as f:
            f.write(b"an earlier backup")
        rc, out, _ = sb.run(self.zip, env={"MOCK_DATE": "20991231-235959"})
        self.assertEqual(rc, 0, out)
        with open(taken, "rb") as f:
            self.assertEqual(f.read(), b"an earlier backup")
        self.assertIn(f"{name}-{sha(self.old_kernel)[:12]}.img", sb.backups())
        # Both names taken: it stops before writing anything to the phone.
        sb2 = self.sandbox()
        os.makedirs(sb2.bk_dir)
        for n in (name + ".img", f"{name}-{sha(self.old_kernel)[:12]}.img"):
            with open(os.path.join(sb2.bk_dir, n), "wb") as f:
                f.write(b"x")
        before = sb2.digests()
        rc, out, calls = sb2.run(self.zip, env={"MOCK_DATE": "20991231-235959"})
        self.assertEqual(rc, 1, out)
        self.assertIn("is not written over. Nothing was written.", out)
        self.assertEqual(sb2.digests(), before)
        self.assertFalse(any(c.startswith("dd ") for c in calls), calls)

    def test_installed_version_messages(self):
        # Only 13 -> 14 (and 14 -> 14) is a supported keep-data path; older versions get a warning.
        for sdk, want in ((34, "Installed now: Android 14 (API 34)."), (35, "NEWER than 14"),
                          (32, "!! Installed now: Android API 32. Only Android"), (28, "install Pixel Experience 13"),
                          (None, "Installed now: unknown Android version.")):
            with self.subTest(sdk):
                sb = self.sandbox(old_sdk=sdk)
                rc, out, _ = sb.run(self.zip)
                self.assertEqual(rc, 0, out)
                self.assertIn(want, out)

    def test_aborts_with_nothing_written(self):
        cases = {
            "wrong device": dict(props={"ro.product.device": "potter", "ro.build.product": "potter",
                                        "ro.product.model": "FIG-LX1"}),
            "vendor VNDK 29": dict(sb=dict(vendor_props="ro.vndk.version=29\n")),
            "no vendor props": dict(sb=dict(vendor_props="")),
            "system partition too small": dict(sb=dict(sys_part=self.SYS_BYTES - 4096)),
            "kernel partition 8 MiB": dict(env={"MOCK_SIZE_kernel": str(8 << 20)}),
            "kernel partition 128 MiB": dict(env={"MOCK_SIZE_kernel": str(128 << 20)}),
            "kernel size unreadable": dict(env={"MOCK_SIZE_kernel": "x"}),
            "microSD not mounted": dict(sb=dict(sd_mounted=False)),
            "microSD full": dict(env={"MOCK_DF_KB": "1000"}),
            "backup does not verify": dict(env={"MOCK_DD_CORRUPT": "backup"}, backup=True),
            "kernel partition holds no boot image": dict(old_kernel=b"\0" * KERN_PART),
        }
        for what, c in cases.items():
            with self.subTest(what):
                sb = self.sandbox(old_kernel=c.get("old_kernel"), **c.get("sb", {}))
                before = sb.digests()
                rc, out, calls = sb.run(self.zip, props=c.get("props"), env=c.get("env"))
                self.assertEqual(rc, 1, out)
                self.assertRegex(out, r"Nothing was written")
                self.assert_untouched(sb, before, calls, backup_allowed=c.get("backup", False))
                self.assertFalse(any(c2.startswith(f"dd of=") for c2 in calls), calls)

    def test_kirin710_only_recovery(self):
        # The owner's phone reports only the chip (kirin710, as in the recovery's
        # TARGET_OTA_ASSERT_DEVICE) and no JKM name: accepted with a warning, and then only with
        # exactly the JKM-LX2's system partition size AND the stock JKM-LX2 kernel or this Iceows
        # kernel in the kernel partition. An unknown kernel stops it before anything is written.
        soc = {"ro.product.device": "kirin710", "ro.build.product": "kirin710", "ro.product.model": "kirin710"}
        stock = {"EXP_TEST_STOCK_KERNEL_SHA256": sha(self.old_kernel)}
        jkm_size = {"MOCK_SIZE_system": str(JKM_SYSTEM_BYTES)}
        iceows = bytearray(self.old_kernel)
        iceows[:self.KERN_BYTES] = self.kern_img
        iceows = bytes(iceows)

        sb = self.sandbox(old_sdk=33)
        rc, out, calls = sb.run(self.zip, props=soc, env=dict(stock, **jkm_size))
        self.assertEqual(rc, 0, out)
        for want in ("Device: kirin710 kirin710 kirin710", "!! The recovery reports only the Kirin 710 chip,",
                     "System partition size is the JKM-LX2's: accepted.",
                     "Kernel now: the stock JKM-LX2 9.1.0.373 kernel.", "Kernel verified (SHA-256 matches).",
                     "Vendor identity: none", "Device tree: not readable", "!! Nothing on this phone names the JKM. Only"):
            self.assertIn(want, out)
        self.assertNotIn("ERROR", out)
        self.assert_backup(sb, "stock")

        # A JKM name in the device tree or the vendor is shown as confirmation (it does not relax
        # the size and kernel checks: see the failing cases below).
        sb = self.sandbox(vendor_props="ro.vndk.version=28\nro.product.vendor.model=kirin710\nro.product.board=kirin710\n")
        with open(os.path.join(sb.dt, "hisi,product_name"), "wb") as f:
            f.write(b"JKM-LX2\0")
        with open(os.path.join(sb.dt, "model"), "wb") as f:
            f.write(b"hi6260\0\x01")
        rc, out, _ = sb.run(self.zip, props=soc, env=jkm_size)
        self.assertEqual(rc, 1, out)   # the kernel is not identified (no stock hash given): still refused
        for want in ("Vendor identity: kirin710 kirin710", "Device tree: hisi,product_name=JKM-LX2  model=hi6260 ",
                     "The vendor or the device tree names the JKM."):
            self.assertIn(want, out)
        # Neither line of the "backup is whatever kernel is installed now" message is printed
        # before the unknown-kernel refusal.
        self.assertNotIn("It is still saved to the card first", out)
        self.assertIn("writing this kernel would be too risky", out)
        # A recovery that reports Jackman (in the recovery's TARGET_OTA_ASSERT_DEVICE): the normal path.
        sb = self.sandbox()
        rc, out, _ = sb.run(self.zip, props={"ro.product.device": "Jackman", "ro.build.product": "", "ro.product.model": ""})
        self.assertEqual(rc, 0, out)
        self.assertIn("Device: Jackman", out)
        self.assertNotIn("Kirin 710 chip", out)
        self.assertEqual(self.read(sb, "kernel")[:self.KERN_BYTES], self.kern_img)
        self.assertEqual(self.read(sb, "system")[:self.SYS_BYTES], self.sys_img)

        sb = self.sandbox(old_kernel=iceows)
        rc, out, _ = sb.run(self.zip, props=soc, env=jkm_size)
        self.assertEqual(rc, 0, out)
        self.assertIn("Kernel now: this Iceows kernel (installed before).", out)
        self.assertIn("Kernel: already this image, not written again.", out)

        # Mixed: the model names the JKM-LX2 -> the normal path (an unknown kernel is backed up
        # and replaced, as before).
        sb = self.sandbox()
        rc, out, _ = sb.run(self.zip, props=dict(soc, **{"ro.product.model": "JKM-LX2"}))
        self.assertEqual(rc, 0, out)
        self.assertNotIn("Kirin 710 chip", out)
        self.assert_backup(sb, "unknown")

        cases = {
            "kirin710, unknown kernel": dict(env=jkm_size),
            "kirin710, unknown kernel, small system partition": dict(env={}),
            "kirin710, stock kernel, other system size": dict(env=dict(stock, MOCK_SIZE_system=str(JKM_SYSTEM_BYTES + 4096))),
            # A stock (not repartitioned) JKM-LX2: the image fits, but a recovery that reports only
            # kirin710 needs exactly the repartitioned size.
            "kirin710, stock kernel, stock JKM-LX2 size": dict(env=dict(stock, MOCK_SIZE_system=str(STOCK_SYSTEM_BYTES))),
            "kirin710, Iceows kernel, other system size": dict(old_kernel=iceows,
                                                               env={"MOCK_SIZE_system": str(JKM_SYSTEM_BYTES - 4096)}),
            "kirin710, stock kernel, vendor VNDK 29": dict(sb=dict(vendor_props="ro.vndk.version=29\n"),
                                                         env=dict(stock, **jkm_size)),
            "KIRIN710 model only, unknown kernel": dict(props={"ro.product.device": "", "ro.build.product": "",
                                                             "ro.product.model": "KIRIN710"}, env=jkm_size),
            # Another model named next to kirin710 (a generic Kirin 710 recovery on an Honor 8X or a
            # P30 lite), even with the stock JKM-LX2 kernel hash and the JKM-LX2 system size.
            "kirin710 + JSN-L21, stock kernel": dict(props=dict(soc, **{"ro.product.model": "JSN-L21"}), env=dict(stock, **jkm_size)),
            "kirin710 + MAR-LX1A, stock kernel": dict(props=dict(soc, **{"ro.product.model": "MAR-LX1A"}), env=dict(stock, **jkm_size)),
            "kirin710 + HWJSN-H device": dict(props=dict(soc, **{"ro.product.device": "HWJSN-H"}), env=dict(stock, **jkm_size)),
            "kirin710, vendor names INE-LX1r": dict(sb=dict(vendor_props="ro.vndk.version=28\nro.product.vendor.model=INE-LX1r\n"),
                                                  env=dict(stock, **jkm_size)),
            "kirin710, vendor board HWMAR": dict(sb=dict(vendor_props="ro.vndk.version=28\nro.product.board=HWMAR\n"),
                                               env=dict(stock, **jkm_size)),
        }
        for what, c in cases.items():
            with self.subTest(what):
                sb = self.sandbox(old_kernel=c.get("old_kernel"), **c.get("sb", {}))
                before = sb.digests()
                rc, out, calls = sb.run(self.zip, props=c.get("props", soc), env=c["env"])
                self.assertEqual(rc, 1, out)
                self.assertIn("Nothing was written", out)
                self.assert_untouched(sb, before, calls)
                self.assertFalse(any(c2.startswith("dd ") for c2 in calls), calls)
        sb = self.sandbox()
        rc, out, _ = sb.run(self.zip, props=soc, env=jkm_size)
        self.assertIn("writing this kernel would be too risky", out)
        self.assertNotIn("It is still saved to the card first", out)
        sb = self.sandbox()
        rc, out, _ = sb.run(self.zip, props=dict(soc, **{"ro.product.model": "JSN-L21"}), env=dict(stock, **jkm_size))
        self.assertIn("names another model, 'JSN-L21'", out)

    def test_bad_zip_aborts_with_nothing_written(self):
        bad_kern = b"NOTANDROID" + self.kern_img[10:]
        zips = {
            "system sha": self.make_zip("badsys.zip", ub=fill(self.template, self.sys_img, self.kern_img)
                                        .replace(sha(self.sys_img), "0" * 64)),
            "kernel sha": self.make_zip("badkern.zip", ub=fill(self.template, self.sys_img, self.kern_img)
                                        .replace(sha(self.kern_img), "0" * 64)),
            "kernel size": self.make_zip("kernsize.zip", kern_img=self.kern_img + b"x"),
            "not a boot image": self.make_zip("notboot.zip", ub=fill(self.template, self.sys_img, bad_kern),
                                              kern_img=bad_kern),
            "kernel larger than partition": self.make_zip(
                "bigkern.zip", ub=fill(self.template, self.sys_img, self.kern_img)
                .replace(f"KERNEL_BYTES={self.KERN_BYTES}", f"KERNEL_BYTES={KERN_PART + 1}")),
        }
        p = pieces(self.sys_img)
        self.assertGreater(len(p), 2)
        zips["piece missing"] = self.make_zip("p-missing.zip", parts=p[:-1])
        zips["piece extra"] = self.make_zip("p-extra.zip", parts=p + [(f"system.img.{len(p):03d}", b"x")])
        zips["pieces swapped"] = self.make_zip("p-swapped.zip", parts=[(p[1][0], p[0][1]), (p[0][0], p[1][1])] + p[2:])
        zips["piece short"] = self.make_zip("p-short.zip", parts=p[:-1] + [(p[-1][0], p[-1][1][:-1])])
        zips["one big entry"] = self.make_zip("p-one.zip", parts=[("system.img", self.sys_img)])
        for what, z in zips.items():
            with self.subTest(what):
                sb = self.sandbox()
                before = sb.digests()
                rc, out, calls = sb.run(z)
                self.assertEqual(rc, 1, out)
                self.assertIn("Nothing was written", out)
                self.assert_untouched(sb, before, calls)

    def test_missing_kernel_partition_aborts(self):
        sb = self.sandbox()
        os.remove(os.path.join(sb.byname, "kernel"))
        before = sb.digests()
        rc, out, calls = sb.run(self.zip)
        self.assertEqual(rc, 1, out)
        self.assertIn("no kernel partition found", out)
        self.assert_untouched(sb, before, calls)

    def test_failed_system_write_leaves_the_kernel(self):
        if not os.path.exists("/dev/full"):
            self.skipTest("no /dev/full")
        sb = self.sandbox()
        os.remove(os.path.join(sb.byname, "system"))
        os.symlink("/dev/full", os.path.join(sb.byname, "system"))
        before = sb.digests([n for n in Sandbox.PARTS if n != "system"])
        rc, out, calls = sb.run(self.zip, env={"MOCK_SIZE_full": str(self.SYS_BYTES + 8192)})
        self.assertEqual(rc, 1, out)
        self.assertIn("written system does not match", out)
        self.assertIn("The kernel was NOT changed", out)
        self.assertEqual(sb.digests(list(before)), before)
        self.assert_backup(sb)
        self.assertFalse(any(c.startswith("setprop") for c in calls), calls)

    def test_failed_kernel_write_restores_the_backup(self):
        sb = self.sandbox()
        rc, out, calls = sb.run(self.zip, env={"MOCK_DD_CORRUPT": "kernel"})
        self.assertEqual(rc, 1, out)
        self.assertIn("Kernel write 1 did not verify.", out)
        self.assertIn("Kernel write 2 did not verify.", out)
        self.assertIn("The old kernel is back (verified).", out)
        self.assertEqual(self.read(sb, "kernel"), self.old_kernel)
        self.assertEqual(self.read(sb, "system")[:self.SYS_BYTES], self.sys_img)
        img = self.assert_backup(sb)
        self.assertEqual([c for c in calls if c.startswith("dd ")][-1],
                         f"dd if={os.path.join(sb.bk_dir, img)} of={sb.block('kernel')} bs=1048576 conv=notrunc")

    def test_failed_write_back_prints_the_fastboot_steps(self):
        sb = self.sandbox()
        rc, out, calls = sb.run(self.zip, env={"MOCK_DD_CORRUPT": "kernel-all"})
        self.assertEqual(rc, 1, out)
        self.assertIn("The old kernel could not be written back.", out)
        img = self.assert_backup(sb)
        self.assertIn(f"fastboot flash kernel {img}", out)
        self.assertFalse(any(c.startswith(("setprop", "sleep")) for c in calls), calls)

    @unittest.skipUnless(os.environ.get("PIXELOS14_REAL_ZIP"), "set PIXELOS14_REAL_ZIP to run against a built zip")
    def test_real_zip(self):
        z = os.environ["PIXELOS14_REAL_ZIP"]
        sys_img, kern_img = os.environ["PIXELOS14_REAL_SYS"], os.environ["PIXELOS14_REAL_KERNEL"]
        root = tempfile.mkdtemp(dir=os.environ.get("PIXELOS14_REAL_WORK") or self.tmp)
        try:
            sb = PxSandbox(root, JKM_SYSTEM_BYTES, self.old_kernel, small=False)
            before = sb.digests([n for n in Sandbox.PARTS if n not in ("system", "kernel")])
            rc, out, calls = sb.run(z)
            self.assertEqual(rc, 0, out)
            n = os.path.getsize(sys_img)
            with open(sb.block("system"), "rb") as f, open(sys_img, "rb") as g:
                while True:
                    a, b = g.read(1 << 22), f.read(min(1 << 22, n))
                    self.assertEqual(a, b)
                    n -= len(a)
                    if not a or n <= 0:
                        break
            with open(kern_img, "rb") as f:
                k = f.read()
            self.assertEqual(self.read(sb, "kernel")[:len(k)], k)
            self.assertEqual(sb.digests(list(before)), before)
            self.assertFalse(any(c.startswith("setprop") for c in calls), calls)
            print("\n[real zip] " + out.replace("\n", "\n[real zip] "))
        finally:
            shutil.rmtree(root)


class InstallerStaticTest(unittest.TestCase):
    def setUp(self):
        with open(UB) as f:
            self.text = f.read()
        self.code = "\n".join(l for l in self.text.splitlines() if not l.lstrip().startswith(("#", "ui_print ")))

    def test_parses_and_shellcheck(self):
        self.assertEqual(subprocess.run(["sh", "-n", UB]).returncode, 0)
        self.assertTrue(os.access(UB, os.X_OK) and os.access(CHECK, os.X_OK))
        if shutil.which("shellcheck"):
            r = subprocess.run(["shellcheck", "-S", "warning", UB, CHECK], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout)

    def test_defaults_are_the_phone_paths(self):
        for want in ('BYNAME_DIRS="${EXP_TEST_BYNAME_DIRS:-/dev/block/by-name /dev/block/bootdevice/by-name}"',
                     'VENDOR_DIR="${EXP_TEST_VENDOR_DIR:-/vendor}"', 'TMP_DIR="${EXP_TEST_TMP_DIR:-/tmp}"',
                     'SD_DIR="${EXP_TEST_SD_DIR:-/external_sd}"', 'MOUNTS="${EXP_TEST_MOUNTS:-/proc/mounts}"',
                     'BK_DIR="$SD_DIR/Download/ExperienceUpdates"'):
            self.assertIn(want, self.text)

    def test_no_reboot_no_wipe(self):
        for bad in ("setprop", "powerctl", "openrecoveryscript", "recovery_ramdisk", "mkfs", "rm -"):
            self.assertNotIn(bad, self.code)
        self.assertEqual(self.code.rstrip().splitlines()[-1], "exit 0")


@unittest.skipUnless(shutil.which("keytool") and shutil.which("jarsigner"), "needs a JDK")
class ZipAndCheckTest(unittest.TestCase):
    """make-flashable-zip.py --kernel-image with update-binary-pixelos14, then check-installer-pixelos14.sh."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.ks = os.path.join(cls.tmp, "k.p12")
        subprocess.run(["keytool", "-genkeypair", "-keystore", cls.ks, "-storetype", "PKCS12",
                        "-storepass", "android", "-alias", "testkey", "-keyalg", "RSA", "-keysize", "2048",
                        "-dname", "CN=test", "-validity", "2"], check=True, capture_output=True)
        cls.sys = os.path.join(cls.tmp, "system.img")
        with open(cls.sys, "wb") as f:
            f.write(os.urandom(2 * (1 << 20) + 40960))     # three pieces of at most 1 MiB
        cls.kern = os.path.join(cls.tmp, "kernel.img")
        with open(cls.kern, "wb") as f:
            f.write(kernel_bytes(20000, 3))
        cls.man = os.path.join(cls.tmp, "repack-manifest.json")
        with open(cls.man, "w") as f:
            json.dump({"build_number": "PX14.202612140900"}, f)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def build(self, ub=UB, kernel=True, kern=None, split=True):
        out = tempfile.mkdtemp(dir=self.tmp)
        args = [sys.executable, "-I", os.path.join(GSI, "make-flashable-zip.py"), "--image", self.sys,
                "--out", out, "--name", "z", "--keystore", self.ks, "--storepass", "android",
                "--alias", "testkey", "--update-binary", ub, "--title", "PixelOS 14 + Iceows kernel (keeps data)",
                "--readme", README, "--manifest", self.man]
        if split:
            args += ["--split-mib", "1"]
        if kernel:
            args += ["--kernel-image", kern or self.kern]
        r = subprocess.run(args, capture_output=True, text=True)
        return r, os.path.join(out, "z.zip")

    def check(self, z):
        return subprocess.run(["bash", CHECK, z, self.sys, self.kern, str(os.path.getsize(self.sys))],
                              capture_output=True, text=True)

    def test_zip_is_packaged_and_checked(self):
        r, z = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        with zipfile.ZipFile(z) as zf:
            names = zf.namelist()
            readme = zf.read("experience-README.txt").decode()
            ub = zf.read("META-INF/com/google/android/update-binary").decode()
        self.assertLess(names.index("kernel.img"), names.index("system.img.000"))
        self.assertEqual([n for n in names if n.startswith("system.img")],
                         ["system.img.000", "system.img.001", "system.img.002"])
        self.assertIn("IMG_PARTS=3\n", ub)
        self.assertIn(f"IMG_PART_BYTES={1 << 20}\n", ub)
        self.assertNotIn("recovery.img", names)
        self.assertIn("z.zip", readme)
        self.assertIn("PropImitationHooks", readme)
        self.assertIn(f"KERNEL_BYTES={os.path.getsize(self.kern)}\n", ub)
        self.assertIn(f"KERNEL_SHA256={file_sha(self.kern)}\n", ub)
        c = self.check(z)
        self.assertEqual(c.returncode, 0, c.stdout + c.stderr)
        self.assertIn("backs up the kernel to the microSD card first", c.stdout)
        self.assertIn("(3 pieces)", c.stdout)
        # Without --split-mib the pieces installer is refused (one 2 GB entry would be held in memory).
        r, _ = self.build(split=False)
        self.assertNotEqual(r.returncode, 0)

    def test_kernel_image_option_rules(self):
        r, _ = self.build(kernel=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unfilled @KERNEL_ placeholder", r.stderr)
        r, _ = self.build(ub=os.path.join(DEV, "update-binary-pe13"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--kernel-image needs an --update-binary that checks @KERNEL_SHA256@", r.stderr)
        bad = os.path.join(self.tmp, "notboot.img")
        with open(bad, "wb") as f:
            f.write(b"\0" * 4096)
        r, _ = self.build(kern=bad)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("is not an Android boot image", r.stderr)

    def test_check_rejects_tampered_installers(self):
        with open(UB) as f:
            good = f.read()
        verified = 'ui_print "System verified (SHA-256 matches)."'
        soc_kern = good[good.index('if [ "$SOC_ONLY" = 1 ] && [ "$KKIND" = unknown ]; then'):]
        soc_kern = soc_kern[:soc_kern.index("\nfi\n") + 4]
        tampered = {
            "no backup": good.replace('dd if="$KERN" of="$BK" bs=1048576 2>/dev/null', "true"),
            "extra dd": good.replace(verified, 'dd if=/dev/zero of=/dev/block/by-name/misc bs=1 count=1\n' + verified),
            "writes recovery": good.replace(verified, 'R="$(part recovery_ramdisk)"\n' + verified),
            "boot partition": good.replace('KERN="$(part kernel)"', 'KERN="$(part boot)"'),
            "reboots": good.replace(verified, verified + "\nsetprop sys.powerctl reboot,recovery"),
            "reboot command": good.replace(verified, verified + "\nreboot"),
            "formats": good.replace(verified, 'mkfs.f2fs /dev/block/by-name/userdata\n' + verified),
            "deletes": good.replace(verified, 'rm -f "$BK"\n' + verified),
            "mounts vendor rw": good.replace('mount -o ro -t ext4 "$VDEV" "$VMNT"', 'mount -t ext4 "$VDEV" "$VMNT"'),
            "no system flush": good.replace('blockdev --flushbufs "$SYS" 2>/dev/null\n', ""),
            "no kernel read-back": good.replace('if [ "$(sha_of "$KERN" "$KERNEL_BYTES")" = "$KERNEL_SHA256" ]; then',
                                                "if true; then"),
            "no backup check": good.replace('if [ "$BK_SHA" != "$OLD_KSHA" ]', 'if false'),
            "no microSD check": good.replace('grep -q " $SD_DIR " "$MOUNTS"', "true"),
            "no fastboot steps": good.replace("fastboot flash kernel $RESTORE_NAME", "ask for help"),
            "no cache drop": good.replace('{ echo 3 > "$DROP_CACHES"; } 2>/dev/null', "true"),
            "sync unchecked": good.replace('sync || abort "sync failed after the kernel backup', 'sync; true "sync failed after the kernel backup'),
            "no boot image check": good.replace('abort "$KERN does not hold an Android boot image', 'ui_print "$KERN does not hold an Android boot image'),
            "writes over backups": good.replace('[ -e "$f" ] && abort "$f already exists on the microSD card; it is not written over',
                                                '[ -e "$f" ] && ui_print "$f already exists on the microSD card; it is not written over'),
            "drop caches on the phone": good.replace("/proc/sys/vm/drop_caches", "/tmp/drop_caches"),
            "stock hash": good.replace("67af454fe8402a9bed93adde38a8e60cdfda3020170cb2121655e8449f55bac7", "0" * 64),
            "any device": good.replace("*jkm*|*JKM*|*Jackman*|*jackman*|*JACKMAN*)", "*)"),
            "kirin710 other model warns only": good.replace(
                '    abort "the recovery reports only \'kirin710\' and this phone names another model',
                '    ui_print "the recovery reports only \'kirin710\' and this phone names another model'),
            "kirin710 other model not checked": good.replace('    OTHER="$(other_model "$DEV")"', '    OTHER=""'),
            "kirin710 vendor not checked": good.replace('    [ -n "$OTHER" ] || OTHER="$(other_model "$VIDENT")"', '    :'),
            "other_model matches nothing": good.replace(
                '[A-Z][A-Z][A-Z]-[A-Z]*[0-9]*|HW[A-Z][A-Z][A-Z]|HW[A-Z][A-Z][A-Z]-[A-Z]*) set +f;', 'NEVER) set +f;'),
            "any SoC": good.replace("*kirin710*|*Kirin710*|*KIRIN710*)", "*kirin*)"),
            "kirin710 any size": good.replace('if [ "$SOC_ONLY" = 1 ] && [ "$SYS_BYTES" != "$JKM_SYSTEM_BYTES" ]; then',
                                              'if [ "$SOC_ONLY" = 2 ] && [ "$SYS_BYTES" != "$JKM_SYSTEM_BYTES" ]; then'),
            "kirin710 other size": good.replace("JKM_SYSTEM_BYTES=22573744128", "JKM_SYSTEM_BYTES=22573748224"),
            "kirin710 stock size": good.replace("JKM_SYSTEM_BYTES=22573744128", "JKM_SYSTEM_BYTES=2508193792"),
            "kirin710 any kernel": good.replace('if [ "$SOC_ONLY" = 1 ] && [ "$KKIND" = unknown ]; then',
                                                'if [ "$SOC_ONLY" = 1 ] && [ "$KKIND" = none ]; then'),
            "kirin710 unknown kernel warns only": good.replace(
                'abort "the recovery reports only \'kirin710\' and the kernel partition',
                'ui_print "the recovery reports only \'kirin710\' and the kernel partition'),
            "kirin710 kernel check after the backup": good.replace(soc_kern, "").replace(
                'ui_print "Kernel backup verified', soc_kern + 'ui_print "Kernel backup verified'),
            "any vendor": good.replace('if [ "$VNDK" != "28" ]; then', 'if [ "$VNDK" = "none" ]; then'),
            "no permissive notice": good.replace("permissive", "standard"),
            "no pieces check": good.replace('pieces_ok || abort', 'true || abort'),
            "pieces not all read": good.replace('    while [ "$i" -lt "$IMG_PARTS" ]; do', '    while [ "$i" -lt 1 ]; do'),
            "no system dry run": good.replace('GOT="$(image_stream | sha256sum | cut -d\' \' -f1)"', 'GOT="$IMG_SHA256"'),
            "one big entry": good.replace('unzip -p "$ZIP" "system.img.$(printf \'%03d\' "$i")" || return 1',
                                          'unzip -p "$ZIP" system.img || return 1'),
            "no head count check": good.replace('head -c "$IMG_BYTES" /dev/null 2>/dev/null || abort', 'true || abort'),
            "ends with error": good.rstrip("\n").rsplit("\n", 1)[0] + "\nexit 1\n",
        }
        for what, text in tampered.items():
            with self.subTest(what):
                self.assertNotEqual(text, good, what)
                p = os.path.join(self.tmp, "ub-" + what.replace(" ", "-"))
                with open(p, "w") as f:
                    f.write(text)
                r, z = self.build(p)
                self.assertEqual(r.returncode, 0, r.stderr)
                c = self.check(z)
                self.assertNotEqual(c.returncode, 0, what + ": " + c.stdout)

    def test_check_rejects_extra_entries_and_wrong_kernel(self):
        r, good = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        z = os.path.join(self.tmp, "with-recovery.zip")
        with zipfile.ZipFile(good) as src, zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as dst:
            for info in src.infolist():
                dst.writestr(info, src.read(info.filename))
            dst.writestr("recovery.img", b"ANDROID!x")
        c = self.check(z)
        self.assertNotEqual(c.returncode, 0)
        self.assertIn("unexpected zip entries", c.stdout)
        other = os.path.join(self.tmp, "other-kernel.img")
        with open(other, "wb") as f:
            f.write(kernel_bytes(20000, 9))
        c = subprocess.run(["bash", CHECK, good, self.sys, other, str(os.path.getsize(self.sys))],
                           capture_output=True, text=True)
        self.assertNotEqual(c.returncode, 0)
        self.assertIn("KERNEL_SHA256", c.stdout)


# --- check-kernel-image.py on synthetic boot images ------------------------------------------------

_spec_k = importlib.util.spec_from_file_location("check_kernel_image", KCHECK)
_k = importlib.util.module_from_spec(_spec_k)
_spec_k.loader.exec_module(_k)
CONFIG = "\n".join(_k.NEEDED_CONFIG + ["CONFIG_LOCALVERSION=\"\"", "# CONFIG_MODULE_SIG is not set"]) + "\n"


def boot_img(cmdline, config=CONFIG, banner=b"Linux version 4.9.148+ (build@host) #1 SMP PREEMPT",
             osv=(9, 0, 0, 2019, 5), huawei_header=False, **over):
    raw = bytearray(0x40)
    raw[0x38:0x3C] = b"ARM\x64"
    raw += b"\0" * 64 + banner + b"\n\0" + b"IKCFG_ST" + gzip.compress(config.encode()) + b"IKCFG_ED" + b"\0" * 32
    kernel = gzip.compress(bytes(raw))
    h = dict(ks=len(kernel), ka=0x80000, rs=0, ra=0x07C00000, ss=0, sa=0x00F00000, ta=0x07A00000, ps=2048, hv=1)
    h.update(over)
    a, b, c, y, m = osv
    osv_word = (((a << 14) | (b << 7) | c) << 11) | (((y - 2000) << 4) | m)
    cmd = cmdline.encode()
    hdr = _k.HDR.pack(b"ANDROID!", h["ks"], h["ka"], h["rs"], h["ra"], h["ss"], h["sa"], h["ta"], h["ps"], h["hv"],
                      osv_word, b"", cmd[:512], b"\0" * 32, cmd[512:])
    img = hdr + b"\0" * (2048 - len(hdr)) + kernel
    img += b"\0" * (-len(img) % 2048)
    if huawei_header:
        img = b"HW" + b"\0" * 4094 + img
        img += b"\0" * (KERN_PART - len(img) - 64) + b"AVBf" + b"\0" * 60
    return img


class KernelCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.stock = self.write("stock.img", boot_img(_k.STOCK_CMDLINE, osv=(9, 0, 0, 2020, 10), huawei_header=True))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write(self, name, data):
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def run_check(self, img, *extra):
        rep = os.path.join(self.tmp, "r.json")
        r = subprocess.run([sys.executable, "-I", KCHECK, img, "--stock", self.stock, "--report", rep, *extra],
                           capture_output=True, text=True)
        with open(rep) as f:
            return r, json.load(f)

    def test_iceows_like_image_passes(self):
        img = self.write("k.img", boot_img(_k.STOCK_CMDLINE.replace("selinux=enforcing", "selinux=permissive")))
        r, rep = self.run_check(img, "--expect-selinux", "permissive")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["info"]["os_patch_level"], {"image": "2019-05", "stock": "2020-10"})
        self.assertEqual(rep["info"]["stock"]["boot_header_offset"], 4096)
        self.assertTrue(rep["info"]["stock"]["avb_footer"])
        self.assertEqual(rep["info"]["selinux_cmdline"], "permissive")
        self.assertIn("not a boot test", rep["note"])

    def test_rejects_differences(self):
        perm = _k.STOCK_CMDLINE.replace("selinux=enforcing", "selinux=permissive")
        cases = {
            "selinux expectation": (boot_img(perm), ["--expect-selinux", "enforcing"]),
            "other cmdline change": (boot_img(perm + " maxcpus=4"), []),
            "ramdisk address": (boot_img(perm, ra=0x01000000), []),
            "page size": (boot_img(perm, ps=4096), []),
            "no EROFS compression": (boot_img(perm, config=CONFIG.replace("CONFIG_EROFS_FS_ZIP=y\n", "")), []),
            "not 4.9.148": (boot_img(perm, banner=b"Linux version 4.14.116"), []),
            "Huawei header (not as fastboot flashes it)": (boot_img(perm, huawei_header=True), []),
        }
        for what, (data, extra) in cases.items():
            with self.subTest(what):
                r, rep = self.run_check(self.write("bad.img", data), *extra)
                self.assertNotEqual(r.returncode, 0, r.stdout)
                self.assertFalse(rep["ok"])


# --- make-erofs-system.py ---------------------------------------------------------------------------

HAVE_EROFS = bool(shutil.which("mkfs.erofs") and shutil.which("fsck.erofs"))
IS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0
FP14 = ("google/treble_arm64_bN_slim/tdgsi_arm64_ab:14/AP2A.240805.005.F1/eng.andrew.20240824.130724:"
        "userdebug/release-keys")
PX_PROPS = ("ro.build.version.release=14\nro.build.version.sdk=34\nro.build.version.security_patch=2024-08-05\n"
            f"ro.build.fingerprint={FP14}\nro.system.build.fingerprint={FP14}\n"
            "ro.system.build.date.utc=1724494044\nro.build.type=userdebug\n")


def px_tree(tree, label=False):
    touch(tree, "/init", b"#!init")
    touch(tree, "/system/build.prop", PX_PROPS)
    touch(tree, "/system/system_ext/etc/build.prop", "ro.system_ext.build.type=userdebug\n")
    touch(tree, "/system/product/etc/build.prop", "ro.product.build.version.sdk=34\n")
    for v in range(28, 34):
        touch(tree, f"/system/system_ext/apex/com.android.vndk.v{v}.apex", (f"v{v}" * 3000).encode())
    touch(tree, "/system/system_ext/priv-app/TouchGestures/TouchGestures.apk", b"tg" * 4000)
    touch(tree, "/system/lib64/vndk-28/libc++.so", b"lib" * 3000)
    touch(tree, "/system/bin/run-as", b"\x7fELF run-as")
    os.chmod(os.path.join(tree, "system/bin/run-as"), 0o750)
    os.symlink("/system/bin/run-as", os.path.join(tree, "system/bin/link"))
    if label:
        for d, dirs, files in os.walk(tree):
            for n in dirs + files:
                p = os.path.join(d, n)
                os.setxattr(p, "security.selinux", b"u:object_r:system_file:s0\0", follow_symlinks=False)
        os.setxattr(os.path.join(tree, "system/bin/run-as"), "security.capability",
                    struct.pack("<5I", 0x02000001, 0xC0, 0, 0, 0))


@unittest.skipUnless(HAVE_EROFS, "needs erofs-utils")
class ErofsBuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.tree = os.path.join(self.tmp, "tree")
        px_tree(self.tree, label=IS_ROOT)
        self.img = os.path.join(self.tmp, "system.img")
        self.man = os.path.join(self.tmp, "m.json")

    def tearDown(self):
        mnt = os.path.join(self.tmp, "mnt")
        if os.path.ismount(mnt):
            subprocess.run(["umount", mnt])
        shutil.rmtree(self.tmp)

    def build(self, *extra, part=20 << 20):
        return subprocess.run([sys.executable, "-I", EROFS, "build", "--src", self.tree, "--out", self.img,
                               "--partition-bytes", str(part), "--manifest-out", self.man, *extra],
                              capture_output=True, text=True)

    def test_build_with_the_real_removal_list(self):
        excl = [x for p in removal_list() for x in ("--exclude", p)]
        r = self.build(*excl, "--min-free-mb", "1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(self.man) as f:
            m = json.load(f)
        self.assertEqual(m["filesystem"], "erofs")
        self.assertEqual([x["path"] for x in m["removed_for_device"]], removal_list())
        self.assertEqual((m["erofs"]["feature_compat"] & ~0x3, m["erofs"]["feature_incompat"]), (0, 0))
        self.assertEqual(m["erofs"]["timestamp"], 1724494044)
        self.assertEqual(m["image_bytes"], os.path.getsize(self.img))
        self.assertEqual(m["image_sha256"], file_sha(self.img))
        self.assertEqual(m["free_bytes"], (20 << 20) - m["image_bytes"])
        with open(self.img, "rb") as f:
            f.seek(1024)
            self.assertEqual(struct.unpack("<I", f.read(4))[0], 0xE0F5E1E2)
        # Reproducible: the same tree gives the same bytes.
        first = m["image_sha256"]
        self.assertEqual(self.build(*excl).returncode, 0)
        self.assertEqual(file_sha(self.img), first)

    def test_build_refusals(self):
        r = self.build("--exclude", "/system/app/Nope")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no such path in the base", r.stderr)
        r = self.build(part=8192)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("does not fit", r.stderr)
        r = self.build("--min-free-mb", "64")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("left in the partition", r.stderr)

    def audit(self, img):
        return subprocess.run([sys.executable, "-I", EROFS, "audit", "--image", img], capture_output=True, text=True)

    def test_build_audits_for_the_emui91_driver(self):
        self.assertEqual(self.build().returncode, 0)
        with open(self.man) as f:
            a = json.load(f)["erofs"]["emui91_driver_audit"]
        self.assertTrue(a["ok"])
        self.assertGreater(a["lz4_pclusters"], 0)
        self.assertEqual(a["tail_shifted_plain_pclusters"], 0)
        r = self.audit(self.img)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(r.stdout)["info"]["lz4_pclusters"], a["lz4_pclusters"])

    def test_audit_rejects_formats_the_4_9_driver_cannot_read(self):
        # mkfs.erofs defaults: compacted indexes (inode layout 3) and lz4_0padding.
        for opts, want in ((["-zlz4hc"], "inode layout 3"),
                           (["-zlz4hc", "-E", "legacy-compress,ztailpacking"], "map header")):
            img = os.path.join(self.tmp, "other.img")
            r = subprocess.run(["mkfs.erofs", *opts, img, self.tree], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = self.audit(img)
            self.assertNotEqual(r.returncode, 0, opts)
            self.assertIn(want, r.stdout)
        # A zeroed LZ4 pcluster is caught by decoding (fsck.erofs alone is not the 4.9 driver).
        self.assertEqual(self.build().returncode, 0)
        spec = importlib.util.spec_from_file_location("make_erofs_system", EROFS)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        blocks = []
        self.assertEqual(mod.audit_emui91(self.img, blocks)[1], [])
        self.assertTrue(blocks)
        with open(self.img, "r+b") as f:
            f.seek(blocks[0] * 4096)
            f.write(bytes(4096))
        r = self.audit(self.img)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("does not decode", r.stdout)

    @unittest.skipUnless(IS_ROOT and shutil.which("erofsfuse"), "mounting the EROFS image needs root and erofsfuse")
    def test_compare_after_mount(self):
        excl = [x for p in removal_list() for x in ("--exclude", p)]
        self.assertEqual(self.build(*excl).returncode, 0)
        mnt = os.path.join(self.tmp, "mnt")
        os.mkdir(mnt)
        # erofsfuse, as in the workflow (Linux 7.0+ kernels cannot read the legacy LZ4 layout).
        if subprocess.run(["erofsfuse", self.img, mnt], capture_output=True).returncode or not os.path.ismount(mnt):
            self.skipTest("cannot mount EROFS with erofsfuse here")
        rep = os.path.join(self.tmp, "c.json")

        def compare(*extra):
            return subprocess.run([sys.executable, "-I", EROFS, "compare", "--base", self.tree, "--image-dir", mnt,
                                   "--expect-release", "14", "--expect-sdk", "34", "--expect-security-patch",
                                   "2024-08-05", "--report", rep, *extra], capture_output=True, text=True)

        r = compare(*excl, "--expect-present", "/system/system_ext/apex/com.android.vndk.v28.apex",
                    "--expect-present", "/system/lib64/vndk-28")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(rep) as f:
            data = json.load(f)
        self.assertTrue(data["ok"])
        self.assertEqual(data["info"]["with_file_capabilities"], ["system/bin/run-as"])
        r = compare()                                   # the removals look like missing paths
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FAIL every base path kept", r.stdout)
        os.chmod(os.path.join(self.tree, "system/bin/run-as"), 0o755)
        r = compare(*excl)                              # a mode change is caught
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FAIL every kept path identical", r.stdout)


@unittest.skipUnless(HAVE_E2FS, "needs e2fsprogs")
class BaseManifestTest(unittest.TestCase):
    def test_pixelos14_profile(self):
        tmp = tempfile.mkdtemp()
        try:
            tree = os.path.join(tmp, "tree")
            px_tree(tree)
            img = os.path.join(tmp, "px.img")
            mkimg(tree, img)
            out = os.path.join(tmp, "b.json")
            r = subprocess.run([sys.executable, "-I", os.path.join(GSI, "pe-pure-base-manifest.py"), "--image", img,
                                "--base-file", "PixelOS.img.xz", "--base-sha256", "a" * 64, "--profile",
                                "pixelos14-pure", "--build-id", "202612141200", "--out", out],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(out) as f:
                m = json.load(f)
            self.assertEqual((m["build_number"], m["sdk"], m["android_version"], m["edition"], m["security_patch"],
                              m["base_fingerprint"]),
                             ("PX14.202612141200", 34, "14", "PixelOS (pure)", "2024-08-05", FP14))
            self.assertIn("PixelOS 14 slim GSI (PixelOS_gsi v2024.08.24", m["base_description"])
        finally:
            shutil.rmtree(tmp)


# --- removal list, workflow, doc ---------------------------------------------------------------------

def removal_list():
    paths = []
    with open(REMOVE) as f:
        for line in f:
            s = line.split("#", 1)[0].strip()
            if s:
                paths.append(s)
    return paths


class RemovalListTest(unittest.TestCase):
    def test_only_vndk_v29_to_v33_and_touch_gestures(self):
        vndk = [f"/system/system_ext/apex/com.android.vndk.v{v}.apex" for v in range(29, 34)]
        self.assertEqual(removal_list(), vndk + ["/system/system_ext/priv-app/TouchGestures"])
        with open(REMOVE) as f:
            text = f.read()
        self.assertIn("1,966,399,488 bytes: 516.7 MiB below", text)


class WorkflowAndDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(WORKFLOW) as f:
            cls.text = f.read()
        cls.code = "\n".join(l for l in cls.text.splitlines() if not l.lstrip().startswith("#"))
        try:
            import yaml
        except ImportError:
            cls.wf = None
        else:
            cls.wf = yaml.safe_load(cls.text)

    def test_dispatch_inputs(self):
        if self.wf is None:
            self.skipTest("needs PyYAML")
        on = self.wf.get("on", self.wf.get(True))
        inputs = on["workflow_dispatch"]["inputs"]
        self.assertIs(inputs["publish"]["default"], False)
        self.assertEqual(inputs["tag"]["default"], "jkm-lx2-personal-pixelos14")
        self.assertEqual(inputs["channels"]["options"], ["default", "stable and beta", "beta", "stable"])
        self.assertEqual(inputs["channels"]["default"], "default")
        self.assertIs(inputs["su"]["default"], False)   # the su variant: tests/rom/test_pixelos14_su.py
        self.assertEqual(on["push"]["paths"], [".github/workflows/jkm-lx2-personal-pixelos14.yml"])
        self.assertEqual(self.wf["permissions"], {"contents": "read"})
        self.assertEqual(self.wf["jobs"]["build"]["if"], "${{ github.event_name == 'workflow_dispatch' }}")
        rel = self.wf["jobs"]["release"]
        self.assertIn("inputs.publish", rel["if"])
        self.assertEqual(rel["concurrency"]["group"], "ota-pixel-experience-jkm-lx2")

    def test_inputs_are_pinned_and_steps(self):
        for want in (f"PX_SHA256: {PX_SHA256}", 'PX_BYTES: "1305730100"', f"KERNEL_SHA256: {KERNEL_SHA256}",
                     'KERNEL_BYTES: "13094912"', "259fed3e43b6edada452e43cf008da7c86160277/Kirin710_EMUI9.1_PM-2025.11.16-04_35.img",
                     'echo "$PX_SHA256  $PX_FILE" | sha256sum -c -', 'echo "$KERNEL_SHA256  kernel.img" | sha256sum -c -',
                     'PARTITION_BYTES: "22573744128"', "profile=pixelos14-pure", '--profile "$profile"', "remove-pixelos14.txt",
                     "make-erofs-system.py build", "make-erofs-system.py compare", "check-kernel-image.py",
                     "--stock-from-firmware", "--expect-selinux permissive", '--kernel-image "$WORK/kernel.img"',
                     "update-binary-pixelos14", '--update-binary "$dev/update-binary-pixelos14" --split-mib 128',
                     "README-pixelos14.txt", "check-installer-pixelos14.sh",
                     "-p 'test_pixelos14*.py'", "|| 'ExperienceUpdate-jkm-lx2-pixelos14-personal' }}", "PropImitationHooks"):
            self.assertIn(want, self.text)
        self.assertNotIn("--recovery-image", self.code)

    def test_release_is_prerelease_and_only_the_pe_manifest(self):
        for want in ('bash scripts/ci/publish-release.sh "$TAG" "$title" release-notes.md assets true false',
                     "OTA_MANIFEST: pixel-experience-jkm-lx2.json",
                     'version="PixelOS 14"', '--version "$version" --android-version 14 --sdk 34 --build-number "$bn"',
                     "--data keep --from-sdk 33,34 --not-from-experience-ui --build-prop assets/system-build.prop",
                     'assert b["requires"] == {"from_sdk": [33, 34], "experience_ui": False}, b["requires"]',
                     'bash scripts/ci/pe-manifest-base.sh "$OTA_MANIFEST" live',
                     'base=(--base-manifest "live/$OTA_MANIFEST")',
                     '[[ "$bn" =~ ^${BN_PREFIX}\\.[0-9]{12}$ ]]', "BN_PREFIX: ${{ inputs.su && 'PX14S' || 'PX14' }}",
                     'assert b["boot_tested"] is False and b["data"] == "keep" and b["sdk"] == 34, b',
                     'bash scripts/ci/publish-ota.sh "$OTA_MANIFEST" "$PX_BN" "$TAG" "${only[@]}"'):
            self.assertIn(want, self.text)
        # The manifest is written and checked before the pre-release is published, uploaded after
        # it, and a failed first publish is rolled back (no release, manifest as before).
        write = self.text.index("- name: Write pixel-experience-jkm-lx2.json")
        publish = self.text.index("bash scripts/ci/publish-release.sh")
        upload = self.text.index("bash scripts/ci/publish-ota.sh")
        rollback = self.text.index("- name: Roll back after a failure")
        self.assertTrue(write < publish < upload < rollback)
        self.assertIn("if: ${{ failure() || cancelled() }}", self.text[rollback:])
        for want in ('gh release delete "$TAG" --cleanup-tag -y', 'gh release upload ota "live/$OTA_MANIFEST" --clobber',
                     'echo "RELEASE_IS_NEW=1" >> "$GITHUB_ENV"', 'echo "MANIFEST_UPLOAD_STARTED=1" >> "$GITHUB_ENV"'):
            self.assertIn(want, self.text)
        # The EROFS comparison mounts with erofsfuse, never the runner kernel (Linux 7.0+ cannot decode
        # the legacy no-0padding LZ4 layout the 4.9 driver needs); the build's 4.9-driver audit is
        # checked in the manifest; the runner's disk space is checked first.
        self.assertIn('if ! sudo erofsfuse "$WORK/out/system.img" "$WORK/emnt"; then', self.text)
        self.assertNotIn("mount -t erofs", self.code)
        self.assertNotIn("modprobe erofs", self.code)
        self.assertIn("erofsfuse liblz4-1 xz-utils", self.text)
        self.assertIn('test "$(get erofs emui91_driver_audit ok)" = True', self.text)
        self.assertIn("(( $(free_gib) >= 12 ))", self.text)
        self.assertNotIn("experience-ui-1", self.code)
        self.assertNotIn("make-ota-manifest.py", self.code)
        self.assertNotIn("--boot-tested", self.code)
        self.assertNotIn("base=()", self.code)        # never starts from an empty manifest
        self.assertEqual(self.text.count('[[ "$TAG" =~ ^jkm-lx2-personal-pixelos14([.-][A-Za-z0-9._-]+)?$ ]]'), 2)
        self.assertIn("select(endswith(\".zip\"))", self.text)

    def test_doc(self):
        with open(DOC) as f:
            doc = f.read()
        log = doc[doc.index("<!-- changelog -->") + len("<!-- changelog -->"):doc.index("<!-- /changelog -->")]
        lines = [l.strip() for l in log.splitlines() if l.strip()]
        self.assertTrue(lines[0].startswith(FIRST_LINE), lines[0])
        joined = " ".join(lines).lower()
        for want in ("propimitationhooks", "not boot-tested", "permissive", "fastboot flash kernel", "factory reset"):
            self.assertIn(want, joined)
        flat = " ".join(doc.split())
        for want in ("Not boot-tested. Not tried on a phone.", "PropImitationHooks", PX_SHA256, KERNEL_SHA256,
                     "remove-pixelos14.txt", "VNDK 28", "2024-08-05", "2019-05", "2020-10", "LOOP_CONFIGURE",
                     "fastboot flash kernel", "264cd33", "1,966,399,488", "1,912,602,624", "Factory data reset",
                     "Reboot system now", "Apply update from SD card", "LeaOS"):
            self.assertIn(want, flat)
        self.assertNotRegex(flat.lower(), r"\b(tested on|booted on|boots on) (a|the|this|my) (phone|device)")


if __name__ == "__main__":
    unittest.main()

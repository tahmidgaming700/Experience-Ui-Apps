"""Tests for the JKM-LX2 personal Pixel Experience 13 build (keeps data; opt-in everywhere):

  * update-binary-pe13 run as TWRP would run it, but against files instead of block devices
    (EXP_TEST_* path overrides and the mocked getprop/setprop/blockdev/mount/umount/sleep of
    test_pe_pure.py): it aborts with nothing written on a wrong device, vendor, size or checksum;
    it writes the system partition exactly and nothing else (recovery, kernel, userdata, cache,
    vendor, microSD untouched; no OpenRecoveryScript); it flushes and reads back; it never
    reboots or sets a property and ends with exit 0;
  * check-installer-pe13.sh accepts the installer and rejects tampered ones;
  * pe-pure-base-manifest.py --profile pe13-pure, fit-device-image.py --pure-base and
    verify-system-image.py --base-profile pe13-pure on small images;
  * the workflow, the removal list and the release doc.

Run: python3 -m unittest discover -s tests/rom -p 'test_pe13.py'
Set PE13_REAL_ZIP=<zip> and PE13_REAL_SYS=<system.img> (optionally PE13_REAL_WORK=<dir>) to run
the installer mock against a real built zip too (writes the EROFS system image).
"""
import importlib.util
import json
import os
import re
import shutil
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
pieces, fill_pieces, PIECE_BYTES = _h.pieces, _h.fill_pieces, _h.PIECE_BYTES
HAVE_E2FS, HAVE_LIBEXT2FS = _h.HAVE_E2FS, _h.HAVE_LIBEXT2FS

REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
GSI = os.path.join(REPO, "scripts", "gsi")
ROM = os.path.join(REPO, "scripts", "rom")
DEV = os.path.join(GSI, "devices", "jkm-lx2")
UB = os.path.join(DEV, "update-binary-pe13")
CHECK = os.path.join(DEV, "check-installer-pe13.sh")
REMOVE = os.path.join(DEV, "remove-pe13.txt")
WORKFLOW = os.path.join(REPO, ".github", "workflows", "jkm-lx2-personal-pe13.yml")
DOC = os.path.join(REPO, "docs", "releases", "jkm-lx2-personal-pe13.md")
PE_SHA256 = "61ad25bcbb451214983284ff88c1fb7289314b36c5d7881fdf2d1ec2d4a03067"
FIRST_LINE = "Pixel Experience 13 (Android 13). Keeps your data - back up first."
JKM_SYSTEM_BYTES = 2508193792   # the stock JKM-LX2 system partition (the EROFS image fits it)


def fill(template, sys_bytes, sys_sha, title="Pixel Experience 13 (keeps data)"):
    return fill_pieces(template.replace("@IMAGE_BYTES@", str(sys_bytes)).replace("@IMAGE_SHA256@", sys_sha)
                       .replace("@TITLE@", title), sys_bytes)


class InstallerMockRunTest(unittest.TestCase):
    """update-binary-pe13 against files: what it writes, and that it writes nothing when a check
    fails."""

    SYS_BYTES = 3 * 1024 * 1024 + 4096

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.sys_img = os.urandom(cls.SYS_BYTES)
        with open(UB) as f:
            cls.template = f.read()
        cls.zip = cls.make_zip("good.zip")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    @classmethod
    def make_zip(cls, name, sys_sha=None, sys_bytes=None, ub=None, parts=None):
        path = os.path.join(cls.tmp, name)
        text = ub or fill(cls.template, sys_bytes or len(cls.sys_img), sys_sha or sha(cls.sys_img))
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            zi = zipfile.ZipInfo("META-INF/com/google/android/update-binary")
            zi.external_attr = 0o755 << 16
            z.writestr(zi, text)
            for n, data in (parts if parts is not None else pieces(cls.sys_img)):
                z.writestr(n, data)
        return path

    def sandbox(self, sys_part=None, old_sdk=None, **kw):
        root = tempfile.mkdtemp(dir=self.tmp)
        sb = Sandbox(root, sys_part or self.SYS_BYTES + 8192, 32 * 1024 * 1024 // 64, **kw)
        if old_sdk is not None:
            # What the (mock) read-only mount of the current system shows.
            touch(os.path.join(sb.tmp, "experience-system"), "/system/build.prop",
                  f"ro.build.version.release=x\nro.build.version.sdk={old_sdk}\n")
        # The device tree the installer reads with only kirin710 reported: empty unless a test
        # writes into sb.dt (never the host's /proc/device-tree).
        sb.dt = os.path.join(root, "device-tree")
        os.makedirs(sb.dt)
        run = sb.run
        sb.run = lambda z, props=None, env=None: run(z, props=props, env=dict({"EXP_TEST_DT_DIR": sb.dt}, **(env or {})))
        return sb

    def assert_nothing_written(self, sb, before, calls):
        self.assertEqual(sb.digests(), before)
        self.assertEqual(os.listdir(sb.cache), [])
        self.assertFalse(any(c.startswith("setprop") for c in calls), calls)
        with open(os.path.join(sb.sd, "photo.jpg"), "rb") as f:
            self.assertEqual(f.read(), b"keep me")

    def test_success_writes_only_system_and_does_not_reboot(self):
        sb = self.sandbox(old_sdk=32)
        before = sb.digests()
        rc, out, calls = sb.run(self.zip)
        self.assertEqual(rc, 0, out)
        with open(sb.block("system"), "rb") as f:
            data = f.read()
        self.assertEqual(data[:self.SYS_BYTES], self.sys_img)
        self.assertEqual(data[self.SYS_BYTES:], bytes([0xA5]) * (len(data) - self.SYS_BYTES))
        # Nothing else changed: recovery, vendor, userdata, cache, boot, kernel, vbmeta, eRecovery, misc.
        after = sb.digests()
        for n in Sandbox.PARTS:
            if n != "system":
                self.assertEqual(after[n], before[n], n)
        self.assertEqual(os.listdir(sb.cache), [])          # no OpenRecoveryScript, nothing in /cache
        with open(os.path.join(sb.sd, "photo.jpg"), "rb") as f:
            self.assertEqual(f.read(), b"keep me")
        self.assertFalse(any(c.startswith(("setprop", "sleep")) for c in calls), calls)
        self.assertEqual([c for c in calls if c.startswith("blockdev --flushbufs")],
                         [f"blockdev --flushbufs {sb.block('system')}"])
        # Every mount is read-only (vendor and the old system); the old system is unmounted
        # before the write.
        mounts = [c for c in calls if c.startswith("mount ")]
        self.assertTrue(mounts and all(c.startswith("mount -o ro ") for c in mounts), mounts)
        smnt = os.path.join(sb.tmp, "experience-system")
        self.assertIn(f"mount -o ro -t ext4 {sb.block('system')} {smnt}", calls)
        self.assertIn(f"umount {smnt}", calls)
        for want in ("Your data is kept", "Back up first", "Not boot-tested", "Device: jkm jkm JKM-LX2",
                     "Vendor VNDK version: 28", "Installed now: Android 12L (API 32). Upgrading to",
                     "System verified (SHA-256 matches).", "Tap Reboot system now.",
                     "choose Factory data reset (ERASES the phone),"):
            self.assertIn(want, out)
        self.assertNotIn("ERROR", out)

    def test_installed_version_messages(self):
        # Only 12L -> 13 is the supported keep-data path; older versions get a warning.
        for sdk, want in ((33, "Installed now: Android 13 (API 33)."), (34, "NEWER than 13"),
                          (30, "!! Installed now: Android API 30. Only Android"), (28, "!! Factory data reset"),
                          (None, "Installed now: unknown Android version.")):
            with self.subTest(sdk):
                sb = self.sandbox(old_sdk=sdk)
                rc, out, _ = sb.run(self.zip)
                self.assertEqual(rc, 0, out)
                self.assertIn(want, out)
                with open(sb.block("system"), "rb") as f:
                    self.assertEqual(f.read(self.SYS_BYTES), self.sys_img)

    def test_vendor_without_vndk_but_sdk28_is_accepted(self):
        sb = self.sandbox(vendor_props="ro.vendor.build.version.sdk=28\n")
        rc, out, _ = sb.run(self.zip)
        self.assertEqual(rc, 0, out)
        self.assertIn("Vendor Android SDK: 28 (Android 9) -> VNDK 28", out)

    def test_progress_reaches_the_end_in_order(self):
        sb = self.sandbox()
        rc, out, _ = sb.run(self.zip)
        self.assertEqual(rc, 0, out)
        lines = [l for l in sb.last_stdout.splitlines() if l.startswith(("progress ", "set_progress "))]
        portions = [float(l.split()[1]) for l in lines if l.startswith("progress ")]
        self.assertAlmostEqual(sum(portions), 1.0, places=6)
        self.assertTrue(all(l.split()[2] == "0" for l in lines if l.startswith("progress ")), lines)
        self.assertEqual(lines[-1], "set_progress 1")

    def test_aborts_with_nothing_written(self):
        cases = {
            "wrong device": dict(props={"ro.product.device": "potter", "ro.build.product": "potter",
                                        "ro.product.model": "FIG-LX1"}),
            "no device": dict(props={"ro.product.device": "", "ro.build.product": "", "ro.product.model": ""}),
            "vendor VNDK 29": dict(sb=dict(vendor_props="ro.vndk.version=29\n")),
            "vendor VNDK 30 in TWRP's props": dict(sb=dict(vendor_props=""), props={"ro.vndk.version": "30"}),
            "vendor Android 10": dict(sb=dict(vendor_props="ro.vendor.build.version.sdk=29\n")),
            "no vendor props": dict(sb=dict(vendor_props="")),
            "system partition too small": dict(sb=dict(sys_part=self.SYS_BYTES - 4096)),
            "system size unreadable": dict(env={"MOCK_SIZE_system": "x"}),
        }
        for what, c in cases.items():
            with self.subTest(what):
                sb = self.sandbox(**c.get("sb", {}))
                before = sb.digests()
                rc, out, calls = sb.run(self.zip, props=c.get("props"), env=c.get("env"))
                self.assertEqual(rc, 1, out)
                self.assertIn("Nothing was written", out)
                self.assert_nothing_written(sb, before, calls)

    def test_kirin710_only_recovery(self):
        # The owner's phone reports only the chip (kirin710, as in the recovery's
        # TARGET_OTA_ASSERT_DEVICE) and no JKM name: accepted with a warning, and then only with
        # exactly the stock JKM-LX2's system partition size; the vendor check still applies.
        soc = {"ro.product.device": "kirin710", "ro.build.product": "kirin710", "ro.product.model": "kirin710"}
        jkm_size = {"MOCK_SIZE_system": str(JKM_SYSTEM_BYTES)}
        sb = self.sandbox(old_sdk=32)
        rc, out, calls = sb.run(self.zip, props=soc, env=jkm_size)
        self.assertEqual(rc, 0, out)
        for want in ("Device: kirin710 kirin710 kirin710", "!! The recovery reports only the Kirin 710 chip,",
                     f"!! {JKM_SYSTEM_BYTES} bytes).", "System partition size is the JKM-LX2's: accepted.",
                     "System verified (SHA-256 matches).", "Tap Reboot system now.",
                     "Vendor identity: none", "Device tree: not readable",
                     "!! Nothing on this phone names the JKM. Only", "!! stock system partition size is checked;",
                     "!! it is not known to be unique.", "For the STOCK JKM-LX2 (no repartition)."):
            self.assertIn(want, out)
        self.assertNotIn("ERROR", out)
        with open(sb.block("system"), "rb") as f:
            self.assertEqual(f.read(self.SYS_BYTES), self.sys_img)
        # A JKM name in the device tree (or the vendor) is shown as confirmation; the size check
        # still applies (see the failing cases below).
        sb = self.sandbox(vendor_props="ro.vndk.version=28\nro.product.vendor.device=kirin710\n")
        with open(os.path.join(sb.dt, "hisi,boardname"), "wb") as f:
            f.write(b"Jackman_LX2_VN1\0")
        rc, out, _ = sb.run(self.zip, props=soc, env=jkm_size)
        self.assertEqual(rc, 0, out)
        for want in ("Vendor identity: kirin710", "Device tree: hisi,boardname=Jackman_LX2_VN1 ",
                     "The vendor or the device tree names the JKM."):
            self.assertIn(want, out)
        self.assertNotIn("Nothing on this phone names the JKM", out)
        # A recovery that reports Jackman (in the recovery's TARGET_OTA_ASSERT_DEVICE): the normal path.
        sb = self.sandbox()
        rc, out, _ = sb.run(self.zip, props={"ro.product.device": "Jackman", "ro.build.product": "", "ro.product.model": ""})
        self.assertEqual(rc, 0, out)
        self.assertIn("Device: Jackman", out)
        self.assertNotIn("Kirin 710 chip", out)
        # Mixed: the model names the JKM-LX2 -> the normal path, no warning.
        sb = self.sandbox()
        rc, out, _ = sb.run(self.zip, props=dict(soc, **{"ro.product.model": "JKM-LX2"}))
        self.assertEqual(rc, 0, out)
        self.assertNotIn("Kirin 710 chip", out)
        # A recovery that reports jkm keeps the old rule (partition at least the image).
        sb = self.sandbox()
        rc, out, _ = sb.run(self.zip, env={"MOCK_SIZE_system": str(JKM_SYSTEM_BYTES + 4096)})
        self.assertEqual(rc, 0, out)
        cases = {
            "kirin710, other system size": dict(env={"MOCK_SIZE_system": str(JKM_SYSTEM_BYTES + 4096)}),
            "kirin710, small system partition": dict(env={}),
            "kirin710, repartitioned (non-stock) size": dict(env={"MOCK_SIZE_system": str(22573744128)}),
            "kirin710, vendor VNDK 29": dict(sb=dict(vendor_props="ro.vndk.version=29\n"), env=jkm_size),
            "kirin710, no vendor props": dict(sb=dict(vendor_props=""), env=jkm_size),
            "Kirin710, other system size": dict(props={"ro.product.device": "", "ro.build.product": "",
                                                       "ro.product.model": "Kirin710"}, env={}),
            # Another model named next to kirin710 (a generic Kirin 710 recovery on an Honor 8X or a
            # P30 lite), even with the JKM-LX2 system partition size.
            "kirin710 + JSN-L21": dict(props=dict(soc, **{"ro.product.model": "JSN-L21"}), env=jkm_size),
            "kirin710 + MAR-LX1A": dict(props=dict(soc, **{"ro.product.model": "MAR-LX1A"}), env=jkm_size),
            "kirin710 + HWMAR device": dict(props=dict(soc, **{"ro.product.device": "HWMAR"}), env=jkm_size),
            "kirin710, vendor names HRY-LX1MEB": dict(sb=dict(vendor_props="ro.vndk.version=28\nro.product.vendor.model=HRY-LX1MEB\n"),
                                                    env=jkm_size),
            "kirin710, vendor device HWJSN-H": dict(sb=dict(vendor_props="ro.vndk.version=28\nro.product.vendor.device=HWJSN-H\n"),
                                                  env=jkm_size),
        }
        for what, c in cases.items():
            with self.subTest(what):
                sb = self.sandbox(**c.get("sb", {}))
                before = sb.digests()
                rc, out, calls = sb.run(self.zip, props=c.get("props", soc), env=c["env"])
                self.assertEqual(rc, 1, out)
                self.assertIn("Nothing was written", out)
                self.assert_nothing_written(sb, before, calls)
                self.assertFalse(any(c2.startswith("dd ") or "unzip" in c2 for c2 in calls), calls)

    def test_bad_zip_aborts_with_nothing_written(self):
        zips = {
            "system sha": self.make_zip("badsha.zip", sys_sha="0" * 64),
            "system size": self.make_zip("badsize.zip", sys_bytes=self.SYS_BYTES + 1),
        }
        p = pieces(self.sys_img)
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
                self.assert_nothing_written(sb, before, calls)

    def test_stock_size_rules(self):
        # The EROFS image fits the STOCK JKM-LX2 system partition (2508193792 bytes): with a recovery
        # that reports jkm, any partition smaller than the image is refused before anything is written.
        img = 2 * 1024 * 1024 * 1024   # ~2 GiB, a plausible EROFS image that still fits stock
        z = self.make_zip("fit.zip", sys_bytes=img)
        for size in (1 * 1024 * 1024 * 1024, img - 4096):
            with self.subTest(size):
                sb = self.sandbox()
                before = sb.digests()
                rc, out, calls = sb.run(z, env={"MOCK_SIZE_system": str(size)})
                self.assertEqual(rc, 1, out)
                self.assertIn(f"the system partition ({size} bytes) is smaller than this {img}-byte image", out)
                self.assertIn("Nothing was written", out)
                self.assert_nothing_written(sb, before, calls)
        # A partition at least the image size (e.g. the stock partition) passes the size check; this
        # test zip's pieces do not add up to the image it names, so it stops at the pieces check.
        sb = self.sandbox()
        before = sb.digests()
        rc, out, calls = sb.run(z, env={"MOCK_SIZE_system": str(JKM_SYSTEM_BYTES)})
        self.assertEqual(rc, 1, out)
        self.assertIn("the zip does not hold the", out)
        self.assert_nothing_written(sb, before, calls)

    def test_missing_system_partition_aborts(self):
        sb = self.sandbox()
        os.remove(os.path.join(sb.byname, "system"))
        before = sb.digests()
        rc, out, calls = sb.run(self.zip)
        self.assertEqual(rc, 1, out)
        self.assertIn("no system partition found", out)
        self.assert_nothing_written(sb, before, calls)

    def test_failed_system_write_touches_nothing_else(self):
        if not os.path.exists("/dev/full"):
            self.skipTest("no /dev/full")
        sb = self.sandbox()
        os.remove(os.path.join(sb.byname, "system"))
        os.symlink("/dev/full", os.path.join(sb.byname, "system"))
        before = sb.digests([n for n in Sandbox.PARTS if n != "system"])
        rc, out, calls = sb.run(self.zip, env={"MOCK_SIZE_full": str(self.SYS_BYTES + 8192)})
        self.assertEqual(rc, 1, out)
        self.assertIn("written system does not match", out)
        self.assertIn("Do not reboot: install this zip again now.", out)
        self.assertEqual(sb.digests(list(before)), before)
        self.assertEqual(os.listdir(sb.cache), [])
        self.assertFalse(any(c.startswith("setprop") for c in calls), calls)

    @unittest.skipUnless(os.environ.get("PE13_REAL_ZIP"), "set PE13_REAL_ZIP to run against a built zip")
    def test_real_zip(self):
        z, sys_img = os.environ["PE13_REAL_ZIP"], os.environ["PE13_REAL_SYS"]
        root = tempfile.mkdtemp(dir=os.environ.get("PE13_REAL_WORK") or self.tmp)
        try:
            sb = Sandbox(root, JKM_SYSTEM_BYTES, 64 * 1024, small=False)
            before = sb.digests([n for n in Sandbox.PARTS if n != "system"])
            rc, out, calls = sb.run(z)
            self.assertEqual(rc, 0, out)
            with open(sb.block("system"), "rb") as f:   # the EROFS image is written to the start of the partition
                self.assertEqual(f.read(os.path.getsize(sys_img)), open(sys_img, "rb").read())
            self.assertEqual(sb.digests(list(before)), before)
            self.assertEqual(os.listdir(sb.cache), [])
            self.assertFalse(any(c.startswith("setprop") for c in calls), calls)
            print("\n[real zip] " + out.replace("\n", "\n[real zip] "))
        finally:
            shutil.rmtree(root)


class InstallerStaticTest(unittest.TestCase):
    def setUp(self):
        with open(UB) as f:
            self.text = f.read()
        self.code = "\n".join(l for l in self.text.splitlines() if not l.lstrip().startswith("#"))

    def test_parses_and_shellcheck(self):
        self.assertEqual(subprocess.run(["sh", "-n", UB]).returncode, 0)
        self.assertTrue(os.access(UB, os.X_OK) and os.access(CHECK, os.X_OK))
        if shutil.which("shellcheck"):
            r = subprocess.run(["shellcheck", "-S", "warning", UB, CHECK], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout)

    def test_defaults_are_the_phone_paths(self):
        for want in ('BYNAME_DIRS="${EXP_TEST_BYNAME_DIRS:-/dev/block/by-name /dev/block/bootdevice/by-name}"',
                     'VENDOR_DIR="${EXP_TEST_VENDOR_DIR:-/vendor}"', 'TMP_DIR="${EXP_TEST_TMP_DIR:-/tmp}"'):
            self.assertIn(want, self.text)

    def test_no_reboot_no_ors_no_wipe(self):
        self.assertNotIn("setprop", self.code)
        self.assertNotIn("powerctl", self.code)
        self.assertNotIn("openrecoveryscript", self.code)
        self.assertNotIn("recovery_ramdisk", self.code)
        self.assertEqual(self.code.rstrip().splitlines()[-1], "exit 0")

    def test_vendor_rule_same_as_20(self):
        # Same decision as update-binary-2.0 (prop_of is the same grep | cut | tr pipeline).
        self.assertIn('if [ "$VNDK" != "28" ]; then', self.code)
        self.assertIn('if [ -z "$VNDK" ] && [ "$VSDK" = "28" ]; then', self.code)
        self.assertIn("prop_of() { grep -m1 \"^$1=\" \"$2\" 2>/dev/null | cut -d= -f2 | tr -d ' \\r'; }", self.code)
        for prop in ("ro\\.vndk\\.version", "ro\\.vendor\\.build\\.version\\.sdk", "ro\\.build\\.version\\.sdk"):
            self.assertIn(f"prop_of '{prop}'", self.code)


@unittest.skipUnless(shutil.which("keytool") and shutil.which("jarsigner"), "needs a JDK")
class ZipAndCheckTest(unittest.TestCase):
    """make-flashable-zip.py with update-binary-pe13, then check-installer-pe13.sh."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.ks = os.path.join(cls.tmp, "k.p12")
        subprocess.run(["keytool", "-genkeypair", "-keystore", cls.ks, "-storetype", "PKCS12",
                        "-storepass", "android", "-alias", "testkey", "-keyalg", "RSA", "-keysize", "2048",
                        "-dname", "CN=test", "-validity", "2"], check=True, capture_output=True)
        cls.sys = os.path.join(cls.tmp, "system.img")
        with open(cls.sys, "wb") as f:
            f.write(os.urandom(2 * PIECE_BYTES + 40960))     # three pieces of at most 1 MiB
        cls.man = os.path.join(cls.tmp, "repack-manifest.json")
        with open(cls.man, "w") as f:
            json.dump({"build_number": "PE13.202612140900"}, f)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def build(self, ub=UB, *extra):
        out = tempfile.mkdtemp(dir=self.tmp)
        r = subprocess.run([sys.executable, "-I", os.path.join(GSI, "make-flashable-zip.py"), "--image", self.sys,
                            "--out", out, "--name", "z", "--keystore", self.ks, "--storepass", "android",
                            "--alias", "testkey", "--update-binary", ub, "--title", "Pixel Experience 13 (keeps data)",
                            "--readme", os.path.join(DEV, "README-pe13.txt"), "--manifest", self.man,
                            "--split-mib", "1", *extra],
                           capture_output=True, text=True)
        return r, os.path.join(out, "z.zip")

    def check(self, z):
        return subprocess.run(["bash", CHECK, z, self.sys, str(os.path.getsize(self.sys))],
                              capture_output=True, text=True)

    def test_zip_is_packaged_and_checked(self):
        r, z = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        with zipfile.ZipFile(z) as zf:
            names = zf.namelist()
            readme = zf.read("experience-README.txt").decode()
        self.assertNotIn("recovery.img", names)
        self.assertNotIn("system.img", names)
        self.assertEqual([n for n in names if n.startswith("system.img")],
                         ["system.img.000", "system.img.001", "system.img.002"])
        self.assertIn("ONLY FOR A REPARTITIONED JKM-LX2", readme)
        self.assertIn("z.zip", readme)
        self.assertIn("KEEPS YOUR DATA - BACK UP FIRST", readme)
        self.assertIn("PixelPropsUtils", readme)
        c = self.check(z)
        self.assertEqual(c.returncode, 0, c.stdout + c.stderr)
        self.assertIn("writes system only, keeps data, no reboot", c.stdout)

    def test_check_rejects_tampered_installers(self):
        with open(UB) as f:
            good = f.read()
        verified = 'ui_print "System verified (SHA-256 matches)."'
        soc_block = good[good.index('if [ "$SOC_ONLY" = 1 ] && [ "$SYS_BYTES"'):]
        soc_block = soc_block[:soc_block.index("\nfi\n") + 4]
        tampered = {
            "second dd": good.replace(verified, 'dd if=/dev/zero of=/dev/block/by-name/misc bs=1 count=1\n' + verified),
            "writes recovery": good.replace(verified, 'R="$(part recovery_ramdisk)"\n' + verified),
            "erecovery": good.replace('SYS="$(part system)"', 'SYS="$(part erecovery_ramdisk)"'),
            "reboots": good.replace(verified, verified + "\nsetprop sys.powerctl reboot,recovery"),
            "reboot command": good.replace(verified, verified + "\nreboot"),
            "schedules a wipe": good.replace(verified, verified + "\necho 'wipe data' > /cache/recovery/openrecoveryscript"),
            "formats itself": good.replace(verified, 'mkfs.f2fs /dev/block/by-name/userdata\n' + verified),
            "deletes data": good.replace(verified, 'rm -rf /data/dalvik-cache\n' + verified),
            "mounts vendor rw": good.replace('mount -o ro -t ext4 "$VDEV" "$VMNT"', 'mount -t ext4 "$VDEV" "$VMNT"'),
            "no flush": good.replace('blockdev --flushbufs "$SYS" 2>/dev/null\n', ""),
            "truncating write": good.replace('bs=4194304 conv=notrunc', 'bs=4194304'),
            "no read-back": good.replace('GOT="$(head -c "$IMG_BYTES" "$SYS" | sha256sum | cut -d\' \' -f1)"', 'GOT="$IMG_SHA256"'),
            "no dry run": good.replace('GOT="$(image_stream | sha256sum | cut -d\' \' -f1)"', 'GOT="$IMG_SHA256"'),
            "32-bit size check": good.replace('bytes_ge "$SYS_BYTES" "$IMG_BYTES" || abort',
                                              '[ "$SYS_BYTES" -ge "$IMG_BYTES" ] || abort'),
            "no pieces check": good.replace('pieces_ok || abort', 'true || abort'),
            "no head count check": good.replace('head -c "$IMG_BYTES" /dev/null 2>/dev/null || abort', 'true || abort'),
            "one big entry": good.replace('unzip -p "$ZIP" "system.img.$(printf \'%03d\' "$i")" || return 1',
                                          'unzip -p "$ZIP" system.img || return 1'),
            "pieces not all read": good.replace('    while [ "$i" -lt "$IMG_PARTS" ]; do', '    while [ "$i" -lt 1 ]; do'),
            "no stock-partition notice": good.replace("For the STOCK JKM-LX2 (no repartition)", "For a JKM-LX2"),
            "any device": good.replace("*jkm*|*JKM*|*Jackman*|*jackman*|*JACKMAN*)", "*)"),
            "kirin710 other model warns only": good.replace(
                '    abort "the recovery reports only \'kirin710\' and this phone names another model',
                '    ui_print "the recovery reports only \'kirin710\' and this phone names another model'),
            "kirin710 other model not checked": good.replace('    OTHER="$(other_model "$DEV")"', '    OTHER=""'),
            "kirin710 vendor not checked": good.replace('    [ -n "$OTHER" ] || OTHER="$(other_model "$VIDENT")"', '    :'),
            "other_model matches nothing": good.replace(
                '[A-Z][A-Z][A-Z]-[A-Z]*[0-9]*|HW[A-Z][A-Z][A-Z]|HW[A-Z][A-Z][A-Z]-[A-Z]*) set +f;', 'NEVER) set +f;'),
            "kirin710 any size": good.replace('if [ "$SOC_ONLY" = 1 ] && [ "$SYS_BYTES" != "$JKM_SYSTEM_BYTES" ]; then',
                                              'if [ "$SOC_ONLY" = 2 ] && [ "$SYS_BYTES" != "$JKM_SYSTEM_BYTES" ]; then'),
            "kirin710 warns only": good.replace('    abort "the recovery reports only', '    ui_print "the recovery reports only'),
            "kirin710 wrong size (other)": good.replace("JKM_SYSTEM_BYTES=2508193792", "JKM_SYSTEM_BYTES=2508197888"),
            "kirin710 wrong size (repartitioned)": good.replace("JKM_SYSTEM_BYTES=2508193792", "JKM_SYSTEM_BYTES=22573744128"),
            "any SoC": good.replace("*kirin710*|*Kirin710*|*KIRIN710*)", "*kirin*)"),
            "kirin710 check after the dry run": good.replace(soc_block, "").replace(
                'ui_print "Image OK.', soc_block + 'ui_print "Image OK.'),
            "any vendor": good.replace('if [ "$VNDK" != "28" ]; then', 'if [ "$VNDK" = "none" ]; then'),
            "no backup warning": good.replace("Back up first", "Go ahead"),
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

    def test_check_rejects_a_zip_with_a_recovery_image(self):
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


FP13 = "google/tdgsi_arm64_ab/tdgsi_arm64_ab:13/TQ3A.230805.001/1639:userdebug/test-keys"
PE13_PROPS = ("ro.build.version.release=13\nro.build.version.sdk=33\nro.build.version.security_patch=2023-08-05\n"
              f"ro.build.fingerprint={FP13}\nro.system.build.fingerprint={FP13}\nro.build.display.id=TQ3A.230805.001\n"
              "ro.system.product.cpu.abilist=arm64-v8a,armeabi-v7a,armeabi\nro.build.type=userdebug\n")
KEPT13 = ["system_ext/priv-app/PixelSetupWizard", "product/priv-app/SetupWizardPrebuilt",
          "product/app/CalendarGooglePrebuilt", "product/app/PrebuiltDeskClockGoogle",
          "product/app/CalculatorGooglePrebuilt", "product/app/Aperture", "product/priv-app/FilesPrebuilt",
          "product/priv-app/GoogleDialer", "product/priv-app/PrebuiltBugle", "product/app/GoogleContacts",
          "product/priv-app/Phonesky", "product/priv-app/PrebuiltGmsCoreSc",
          "system_ext/priv-app/GoogleServicesFramework", "system_ext/priv-app/NexusLauncherRelease",
          "system_ext/priv-app/SettingsGoogle", "system_ext/priv-app/SystemUIGoogle", "product/app/talkback",
          "product/app/LatinIMEGooglePrebuilt", "product/app/WebViewGoogle",
          "product/priv-app/DevicePersonalizationPrebuiltPixel2020", "product/priv-app/SafetyHubPrebuilt",
          "product/priv-app/WellbeingPrebuilt", "priv-app/FaceUnlockService"]


def removal_list():
    paths = []
    with open(REMOVE) as f:
        for line in f:
            s = line.split("#", 1)[0].strip()
            if s:
                paths.append(s)
    return paths


def pe13_tree(tree, extra=None):
    touch(tree, "/init", b"#!init")
    touch(tree, "/system/build.prop", PE13_PROPS)
    touch(tree, "/system/system_ext/etc/build.prop", "ro.system_ext.build.type=userdebug\n")
    touch(tree, "/system/product/etc/build.prop", "ro.product.vndk.version=33\n")
    touch(tree, "/system/product/media/bootanimation.zip", b"PK pe boot")
    for k in KEPT13:
        touch(tree, f"/system/{k}/{os.path.basename(k)}.apk", os.path.basename(k).encode() * 3)
    touch(tree, "/system/apex/com.android.vndk.current.apex", b"current" * 500)
    for v in ("v28", "v28.apex", "current", "v29", "v29.apex", "v30", "v30.apex", "v31", "v31.apex",
              "v32", "v32.apex"):
        name = f"/system/system_ext/apex/com.android.vndk.{v}"
        touch(tree, name if v.endswith("apex") else name + "/lib64/libvndk.so", (v * 2000).encode())
    touch(tree, "/system/system_ext/priv-app/TouchGestures/TouchGestures.apk", b"same bytes " * 700)
    touch(tree, "/system/product/app/Dup/Dup.apk", b"same bytes " * 700)
    for rel, data in (extra or {}).items():
        touch(tree, rel, data)


@unittest.skipUnless(HAVE_E2FS, "needs e2fsprogs")
class Pe13BaseFitVerifyTest(unittest.TestCase):
    """pe-pure-base-manifest.py --profile pe13-pure, fit-device-image.py --pure-base and
    verify-system-image.py --base-profile pe13-pure on small images."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        tree = os.path.join(self.tmp, "tree")
        pe13_tree(tree)
        self.img = os.path.join(self.tmp, "pe13.img")
        mkimg(tree, self.img)
        self.man = os.path.join(self.tmp, "base-manifest.json")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def base_manifest(self, *extra, image=None):
        return subprocess.run([sys.executable, "-I", os.path.join(GSI, "pe-pure-base-manifest.py"),
                               "--image", image or self.img, "--base-file", "PE13.img.xz", "--base-sha256", "a" * 64,
                               "--build-id", "202612140900", "--out", self.man, *extra], capture_output=True, text=True)

    def fit(self, *args):
        return subprocess.run([sys.executable, "-I", os.path.join(GSI, "fit-device-image.py"),
                               "--image", self.img, "--gsi-manifest", self.man, "--device", "jkm-lx2",
                               "--partition-bytes", str(20 * 2**20), "--min-free-mb", "1",
                               "--out", os.path.join(self.tmp, "out"), *args], capture_output=True, text=True)

    def verify(self, image, base=None, absent=None):
        args = [sys.executable, "-I", os.path.join(ROM, "verify-system-image.py"), image, "--base-profile", "pe13-pure",
                "--expect-security-patch", "2023-08-05", "--expect-fingerprint", FP13,
                "--report", os.path.join(self.tmp, "v.json")]
        args += [x for p in (removal_list() if absent is None else absent) for x in ("--expect-absent", p)]
        if base:
            args += ["--base-image", base]
        return subprocess.run(args, capture_output=True, text=True)

    def test_base_manifest_pe13(self):
        r = self.base_manifest("--profile", "pe13-pure")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.man) as f:
            m = json.load(f)
        self.assertEqual(m["build_number"], "PE13.202612140900")
        self.assertEqual((m["profile"], m["version"], m["sdk"], m["android_version"], m["security_patch"],
                          m["base_fingerprint"]), ("pe13-pure", "13", 33, "13", "2023-08-05", FP13))
        self.assertIn("Pixel Experience 13 slim GSI (treble_build_pe v2023.09.14", m["base_description"])

    def test_profiles_refuse_the_other_android_version(self):
        r = self.base_manifest()            # default pe12-pure wants Android 12L
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not an Android 12L (SDK 32) image", r.stderr)
        tree = os.path.join(self.tmp, "t12")
        pe13_tree(tree, {"/system/build.prop": PE13_PROPS.replace("=13\n", "=12\n").replace("sdk=33", "sdk=32")})
        img12 = os.path.join(self.tmp, "pe12.img")
        mkimg(tree, img12)
        r = self.base_manifest("--profile", "pe13-pure", image=img12)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not an Android 13 (SDK 33) image", r.stderr)

    @unittest.skipUnless(HAVE_LIBEXT2FS, "needs libext2fs-dev and a C compiler")
    def test_fit_and_verify_with_the_real_removal_list(self):
        tool = os.path.join(self.tmp, "ext4-dedup")
        subprocess.run(["cc", "-O2", "-o", tool, os.path.join(GSI, "ext4-dedup.c"), "-lext2fs", "-lcom_err"],
                       check=True, capture_output=True)
        subprocess.run([tool, self.img], check=True, capture_output=True)
        subprocess.run([tool, "--mark", self.img], check=True, capture_output=True)
        self.assertEqual(self.base_manifest("--profile", "pe13-pure").returncode, 0)
        r = self.fit("--pure-base", "--unshare-grow-mb", "8", "--dedup", "--digest-per-dir",
                     *[x for p in removal_list() for x in ("--remove", p)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(os.path.join(self.tmp, "out", "repack-manifest.json")) as f:
            m = json.load(f)
        self.assertEqual([x["path"] for x in m["removed_for_device"]], removal_list())
        self.assertTrue(m["pure_base"]["unshared_blocks"])
        out = os.path.join(self.tmp, "out", "system.img")
        v = self.verify(out, base=self.img)
        self.assertEqual(v.returncode, 0, v.stdout)
        with open(os.path.join(self.tmp, "v.json")) as f:
            rep = json.load(f)
        self.assertEqual(rep["base_profile"], "pe13-pure")
        self.assertIn("pure Pixel Experience 13", rep["note"])
        self.assertIn("not a boot test", rep["note"])
        checks = {c["check"]: c["ok"] for c in rep["checks"]}
        self.assertTrue(checks["Android 13"] and checks["SDK 33"])
        self.assertTrue(checks["VNDK kept: /system/apex/com.android.vndk.current.apex"])
        self.assertTrue(checks["VNDK removed: /system/system_ext/apex/com.android.vndk.v32.apex"])

    def test_verify_fails_without_the_removals_or_with_additions(self):
        v = self.verify(self.img, absent=[])
        self.assertNotEqual(v.returncode, 0)
        self.assertIn("[FAIL] VNDK removed: /system/system_ext/apex/com.android.vndk.v29", v.stdout)
        tree = os.path.join(self.tmp, "su")
        pe13_tree(tree, {"/system/bin/phh-su": b"su"})
        img = os.path.join(self.tmp, "su.img")
        mkimg(tree, img)
        v = self.verify(img, base=self.img, absent=[])
        self.assertNotEqual(v.returncode, 0)
        self.assertIn("[FAIL] no path added to the base", v.stdout)

    def test_pe12_pure_profile_unchanged(self):
        # The 12.1 profile still names its VNDK checks by basename and wants Android 12.
        v = subprocess.run([sys.executable, "-I", os.path.join(ROM, "verify-system-image.py"), self.img,
                            "--base-profile", "pe12-pure"], capture_output=True, text=True)
        self.assertNotEqual(v.returncode, 0)
        self.assertIn("[FAIL] Android 12", v.stdout)
        self.assertIn("VNDK kept: com.android.vndk.v28", v.stdout)


class RemovalListTest(unittest.TestCase):
    def test_only_vndk_v29_to_v32_and_touch_gestures(self):
        paths = removal_list()
        vndk = [f"/system/system_ext/apex/com.android.vndk.v{v}{x}" for v in (29, 30, 31, 32) for x in ("", ".apex")]
        self.assertEqual(paths, vndk + ["/system/system_ext/priv-app/TouchGestures"])
        for keep in ("v28", "current", "PixelSetupWizard", "Phonesky", "GmsCore", "Dialer", "Bugle", "Aperture",
                     "talkback", "Contacts"):
            self.assertFalse(any(keep in p for p in paths), keep)


class WorkflowAndDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(WORKFLOW) as f:
            cls.text = f.read()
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
        self.assertEqual(inputs["tag"]["default"], "jkm-lx2-personal-pe13")
        self.assertEqual(inputs["channels"]["default"], "stable and beta")
        self.assertEqual(inputs["channels"]["options"], ["stable and beta", "beta", "stable"])
        self.assertEqual(on["push"]["paths"], [".github/workflows/jkm-lx2-personal-pe13.yml"])
        self.assertEqual(self.wf["permissions"], {"contents": "read"})
        self.assertEqual(self.wf["jobs"]["build"]["if"], "${{ github.event_name == 'workflow_dispatch' }}")
        rel = self.wf["jobs"]["release"]
        self.assertIn("inputs.publish", rel["if"])
        self.assertEqual(rel["concurrency"]["group"], "ota-pixel-experience-jkm-lx2")

    def test_base_is_pinned_and_steps(self):
        self.assertIn(f"PE_SHA256: {PE_SHA256}", self.text)
        self.assertIn('PE_BYTES: "1055338332"', self.text)
        self.assertIn("/v2023.09.14/PixelExperience_arm64-ab-slim-13.0-20230914-UNOFFICIAL.img.xz", self.text)
        # The base .img.xz is cached by its pinned SHA (skips the re-download); the SHA/size verify
        # and decompress still run every build against the cached file.
        self.assertIn("pe13-base-xz-${{ env.PE_SHA256 }}", self.text)
        self.assertIn('echo "$PE_SHA256  $CACHE/$PE_FILE" | sha256sum -c -', self.text)
        for want in ("pe-pure-base-manifest.py --profile pe13-pure", "remove-pe13.txt", "make-erofs-system.py build",
                     '--partition-bytes "$PARTITION_BYTES" --min-free-mb "$MIN_FREE_MB"',
                     "make-erofs-system.py compare", "--expect-release 13 --expect-sdk 33",
                     "update-binary-pe13", "README-pe13.txt", "check-installer-pe13.sh", "test_pe13.py",
                     "ExperienceUpdate-jkm-lx2-pe13-personal", 'MIN_FREE_MB: "48"',
                     'PARTITION_BYTES: "2508193792"', "--split-mib 128", "erofsfuse"):
            self.assertIn(want, self.text)
        self.assertNotIn("--recovery-image", self.text)
        self.assertNotIn("make-stock-style", self.text)

    def test_release_is_prerelease_and_only_the_pe_manifest(self):
        self.assertIn('bash scripts/ci/publish-release.sh "$TAG" "$title" release-notes.md assets true false', self.text)
        # Only its own tag family: another build's release (jkm-lx2-personal-pe12.1, -pixelos14)
        # would lose its zip to publish-release.sh.
        self.assertEqual(self.text.count('[[ "$TAG" =~ ^jkm-lx2-personal-pe13([.-][A-Za-z0-9._-]+)?$ ]]'), 2)
        self.assertIn("select(endswith(\".zip\"))", self.text)
        self.assertIn("OTA_MANIFEST: pixel-experience-jkm-lx2.json", self.text)
        for want in ('scripts/rom/make-pe-manifest.py --file "$zip" --url "$url" --channels "$channels"',
                     '--version "$MANIFEST_VERSION" --android-version 13 --sdk 33 --build-number "$bn"',
                     '--data keep --from-sdk 32,33 --not-from-experience-ui --build-prop assets/system-build.prop',
                     '"${base[@]}" --out "$OTA_MANIFEST"', 'base=(--base-manifest "live/$OTA_MANIFEST")',
                     'bash scripts/ci/pe-manifest-base.sh "$OTA_MANIFEST" live',
                     'assert b["requires"] == {"from_sdk": [32, 33], "experience_ui": False}, b["requires"]',
                     '"stable and beta") channels=stable,beta; only=() ;;',
                     'bash scripts/ci/publish-ota.sh "$OTA_MANIFEST" "$PE_BN" "$TAG" "${only[@]}"',
                     'assert b["boot_tested"] is False and b["data"] == "keep" and b["sdk"] == 33, b',
                     'sudo cp "$WORK/emnt/system/build.prop" assets/system-build.prop'):
            self.assertIn(want, self.text)
        # A republish over the existing tag: the manifest is written and checked before the zip
        # is replaced, and uploaded after; the PE 12.1 (and any other Android version's) entries
        # are kept (the check above), only the sdk 33 entry is replaced (make-pe-manifest.py).
        write = self.text.index("- name: Write pixel-experience-jkm-lx2.json")
        publish = self.text.index("bash scripts/ci/publish-release.sh")
        upload = self.text.index("bash scripts/ci/publish-ota.sh")
        self.assertTrue(write < publish < upload)
        self.assertIn('others = [b for b in builds if b.get("sdk") != 33]', self.text)
        code = "\n".join(l for l in self.text.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotIn("experience-ui-1", code)    # never reads or writes experience-ui-1x-*.json
        self.assertNotIn("make-ota-manifest.py", code)
        self.assertNotIn("check-ota-manifest.py", code)
        self.assertNotIn("--boot-tested", code)      # boot_tested stays false

    def test_doc(self):
        with open(DOC) as f:
            doc = f.read()
        log = doc[doc.index("<!-- changelog -->") + len("<!-- changelog -->"):doc.index("<!-- /changelog -->")]
        lines = [l.strip() for l in log.splitlines() if l.strip()]
        self.assertEqual(lines[0], FIRST_LINE)
        joined = " ".join(lines)
        self.assertIn("PixelPropsUtils", joined)
        self.assertIn("Not boot-tested", joined)
        self.assertIn("Factory data reset", joined)
        flat = " ".join(doc.split())
        for want in ("Not boot-tested. Not tried on a phone.", "PixelPropsUtils", "Factory data reset",
                     "Reboot system now", "Apply update from SD card", PE_SHA256, "remove-pe13.txt", "VNDK 28",
                     "2023-08-05", "4.14.0 is unsupported", "LOOP_CONFIGURE", "Google TTS, Sound Amplifier"):
            self.assertIn(want, flat)
        self.assertNotRegex(flat.lower(), r"\b(tested on|booted on|boots on) (a|the|this|my) (phone|device)")


if __name__ == "__main__":
    unittest.main()

"""Tests for the JKM-LX2 personal pure Pixel Experience 12.1 build (opt-in everywhere):

  * update-binary-pe-pure run as TWRP would run it, but against files instead of block devices
    (EXP_TEST_* path overrides, mocked getprop/setprop/blockdev/mount/umount/sleep): it aborts
    with nothing written on a wrong device, vendor, size or checksum; it writes system and
    recovery_ramdisk exactly; it writes exactly the three ORS commands; the reboot to recovery is
    its last action; a failed recovery write stops before the ORS file;
  * check-installer-pe-pure.sh accepts the installer and rejects a tampered one;
  * make-flashable-zip.py --recovery-image, fit-device-image.py --pure-base (also on an image
    with shared_blocks), pe-pure-base-manifest.py, verify-system-image.py --base-profile
    pe12-pure, make-ota-manifest.py --pure-pe-build (beta-only offers in the 12 and 11
    manifests, stable kept), the workflow and the release doc.

The 1.x and 2.0 defaults are covered by test_gsi12.py and the other tests; this file only
checks that the new options stay opt-in.
Run: python3 -m unittest discover -s tests/rom
Set PE_PURE_REAL_ZIP=<zip> (with PE_PURE_REAL_SYS=<system.img> and PE_PURE_REAL_REC=<recovery.img>)
to run the installer mock against a real built zip too (writes the EROFS system image).
"""
import hashlib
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
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
GSI = os.path.join(REPO, "scripts", "gsi")
ROM = os.path.join(REPO, "scripts", "rom")
DEV = os.path.join(GSI, "devices", "jkm-lx2")
UB = os.path.join(DEV, "update-binary-pe-pure")
CHECK = os.path.join(DEV, "check-installer-pe-pure.sh")
WORKFLOW = os.path.join(REPO, ".github", "workflows", "jkm-lx2-personal-pe-pure.yml")
DOC = os.path.join(REPO, "docs", "releases", "jkm-lx2-personal-pe12.1.md")
OTA = "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/"
# The erase check TWRP runs right after "format data" (it ignores Format_Data()'s result).
ERASE_CHECK = ("cmd mount /data 2>/dev/null; if [ -e /data/system ] || [ -e /data/data ] || [ -e /data/app ]; "
               "then mv -f /cache/recovery/experience-erase-failed /cache/recovery/openrecoveryscript; sync; "
               "setprop sys.powerctl reboot,recovery; sleep 60; fi")
ORS_TEXT = "format data\n" + ERASE_CHECK + "\nwipe cache\nreboot system\n"
FAILED_TEXT = ("print ERASE FAILED: Format Data did not remove the old data.\n"
               "print Pixel Experience was NOT started on it.\n"
               "print Choose Back, then Factory data reset (Format Data),\n"
               "print then Reboot system now.\n"
               "format stop-erase-failed\n")
REBOOTED = -9   # return code of an installer run that ended in the (mock) restart to recovery
HAVE_E2FS = all(shutil.which(t) for t in ("mke2fs", "debugfs", "e2fsck", "resize2fs", "dumpe2fs"))
HAVE_LIBEXT2FS = os.path.isfile("/usr/include/ext2fs/ext2fs.h") and shutil.which("cc") is not None


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


# The system image is in the zip as pieces system.img.000, ... (make-flashable-zip.py --split-mib;
# 128 MiB in the workflows, 1 MiB here).
PIECE_BYTES = 1 << 20
# The STOCK JKM-LX2 system partition: the EROFS image fits it, so this is the size the installer
# requires when the recovery reports only the kirin710 chip (no repartition).
JKM_SYSTEM_BYTES = 2508193792


def pieces(data, piece=PIECE_BYTES):
    """[(entry name, bytes)] of the system image as make-flashable-zip.py --split-mib stores it."""
    return [(f"system.img.{i:03d}", data[o:o + piece]) for i, o in enumerate(range(0, len(data), piece))]


def fill_pieces(text, sys_bytes, piece=PIECE_BYTES, parts=None):
    parts = -(-sys_bytes // piece) if parts is None else parts
    return text.replace("@IMAGE_PARTS@", str(parts)).replace("@IMAGE_PART_BYTES@", str(piece))


def fill(template, sys_bytes, sys_sha, rec_bytes, rec_sha, title="Pixel Experience 12.1 + new recovery", parts=None):
    return fill_pieces(template.replace("@IMAGE_BYTES@", str(sys_bytes)).replace("@IMAGE_SHA256@", sys_sha)
                       .replace("@RECOVERY_BYTES@", str(rec_bytes)).replace("@RECOVERY_SHA256@", rec_sha)
                       .replace("@TITLE@", title), sys_bytes, parts=parts)


MOCKS = {
    # getprop NAME -> $MOCK_PROP_<NAME with . -> _>
    "getprop": 'n="$(echo "$1" | tr . _)"; eval "printf %s \\"\\${MOCK_PROP_$n:-}\\""; echo\n',
    "setprop": ('echo "setprop $*" >> "$MOCK_LOG"\n'
                # what is on "disk" at the moment of the reboot request
                'if [ -f "$EXP_TEST_CACHE_DIR/recovery/openrecoveryscript" ]; then\n'
                '  echo "ors-at-reboot $(sha256sum "$EXP_TEST_CACHE_DIR/recovery/openrecoveryscript" | cut -c1-64)" >> "$MOCK_LOG"\n'
                'fi\n'
                # init restarts the phone: the installer process ends right here (killed),
                # unless the test simulates a restart that does not happen (MOCK_NO_REBOOT=1).
                'if [ "$1" = sys.powerctl ] && [ "${MOCK_NO_REBOOT:-0}" != 1 ]; then kill -KILL "$PPID"; fi\n'),
    "blockdev": ('echo "blockdev $*" >> "$MOCK_LOG"\n'
                 '[ "$1" = --getsize64 ] || exit 1\n'
                 'n="$(basename "$2" | tr .- __)"; eval "s=\\${MOCK_SIZE_$n:-}"\n'
                 '[ -n "$s" ] && { echo "$s"; exit 0; }\n'
                 'stat -c %s "$2"\n'),
    "mount": ('echo "mount $*" >> "$MOCK_LOG"\n'
              'for a in "$@"; do last="$a"; done\n'
              'case "$last" in *experience-vendor) exit "${MOCK_VENDOR_MOUNT_RC:-1}" ;; esac\n'
              'exit "${MOCK_MOUNT_RC:-0}"\n'),
    "umount": 'echo "umount $*" >> "$MOCK_LOG"\nexit 0\n',
    "sleep": 'echo "sleep $*" >> "$MOCK_LOG"\nexit 0\n',
}


class Sandbox:
    """A fake phone: by-name links to files, a vendor dir, /cache, and logging mocks."""

    PARTS = ("system", "recovery_ramdisk", "vendor", "cache", "userdata", "boot", "kernel", "vbmeta",
             "erecovery_ramdisk", "erecovery_kernel", "recovery_vendor", "misc")

    def __init__(self, root, sys_part_bytes, rec_part_bytes, vendor_props="ro.vndk.version=28\n",
                 small=True):
        self.root = root
        self.bin = os.path.join(root, "bin")
        self.byname = os.path.join(root, "dev", "block", "by-name")
        self.blocks = os.path.join(root, "dev", "blocks")
        self.vendor = os.path.join(root, "vendor")
        self.cache = os.path.join(root, "cache")
        self.tmp = os.path.join(root, "tmp")
        self.sd = os.path.join(root, "external_sd")
        self.log = os.path.join(root, "calls.log")
        for d in (self.bin, self.byname, self.blocks, self.vendor, self.cache, self.tmp, self.sd):
            os.makedirs(d, exist_ok=True)
        for name, body in MOCKS.items():
            p = os.path.join(self.bin, name)
            with open(p, "w") as f:
                f.write("#!/bin/sh\n" + body)
            os.chmod(p, 0o755)
        sizes = {"system": sys_part_bytes, "recovery_ramdisk": rec_part_bytes}
        for n in self.PARTS:
            path = os.path.join(self.blocks, n)
            size = sizes.get(n, 64 * 1024)
            with open(path, "wb") as f:
                if small or n not in sizes:
                    f.write(bytes([0xA5]) * size)
                else:
                    f.truncate(size)
            os.symlink(path, os.path.join(self.byname, n))
        with open(os.path.join(self.vendor, "build.prop"), "w") as f:
            f.write(vendor_props)
        with open(os.path.join(self.sd, "photo.jpg"), "wb") as f:
            f.write(b"keep me")
        self.mounts = os.path.join(root, "mounts")
        with open(self.mounts, "w") as f:
            f.write("rootfs / rootfs rw 0 0\n")
        open(self.log, "w").close()

    def block(self, n):
        return os.path.join(self.blocks, n)

    def digests(self, names=None):
        return {n: file_sha(self.block(n)) for n in (names or self.PARTS)}

    def run(self, zip_path, props=None, env=None):
        e = dict(os.environ)
        e.update({"PATH": self.bin + os.pathsep + os.environ["PATH"], "MOCK_LOG": self.log,
                  "EXP_TEST_BYNAME_DIRS": self.byname, "EXP_TEST_VENDOR_DIR": self.vendor,
                  "EXP_TEST_CACHE_DIR": self.cache, "EXP_TEST_TMP_DIR": self.tmp,
                  "EXP_TEST_MOUNTS": self.mounts})
        base = {"ro.product.device": "jkm", "ro.build.product": "jkm", "ro.product.model": "JKM-LX2"}
        base.update(props or {})
        for k, v in base.items():
            e["MOCK_PROP_" + k.replace(".", "_")] = v
        e.update(env or {})
        ub = os.path.join(self.tmp, "update-binary")
        with zipfile.ZipFile(zip_path) as z:
            with open(ub, "wb") as f:
                f.write(z.read("META-INF/com/google/android/update-binary"))
        r = subprocess.run(["sh", ub, "3", "1", zip_path], env=e, capture_output=True, text=True, timeout=3600)
        self.last_stdout = r.stdout
        with open(self.log) as f:
            calls = [l.rstrip("\n") for l in f]
        out = "\n".join(l[len("ui_print "):] for l in r.stdout.splitlines() if l.startswith("ui_print "))
        return r.returncode, out, calls

    def ors(self, name="openrecoveryscript"):
        p = os.path.join(self.cache, "recovery", name)
        if not os.path.exists(p):
            return None
        with open(p) as f:
            return f.read()


class InstallerMockRunTest(unittest.TestCase):
    """update-binary-pe-pure against files: what it writes, and that it writes nothing when a
    check fails."""

    SYS_BYTES = 3 * 1024 * 1024 + 4096
    REC_BYTES = 256 * 1024 + 123

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.sys_img = os.urandom(cls.SYS_BYTES)
        cls.rec_img = b"ANDROID!" + os.urandom(cls.REC_BYTES - 8)
        with open(UB) as f:
            cls.template = f.read()
        cls.zip = cls.make_zip("good.zip")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    @classmethod
    def make_zip(cls, name, sys_sha=None, rec_sha=None, rec_img=None, ub=None, sys_bytes=None, parts=None):
        rec_img = rec_img if rec_img is not None else cls.rec_img
        path = os.path.join(cls.tmp, name)
        text = ub or fill(cls.template, sys_bytes or len(cls.sys_img), sys_sha or sha(cls.sys_img),
                          len(rec_img), rec_sha or sha(rec_img))
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            zi = zipfile.ZipInfo("META-INF/com/google/android/update-binary")
            zi.external_attr = 0o755 << 16
            z.writestr(zi, text)
            z.writestr("recovery.img", rec_img)
            for n, data in (parts if parts is not None else pieces(cls.sys_img)):
                z.writestr(n, data)
        return path

    def sandbox(self, sys_part=None, rec_part=32 * 1024 * 1024 // 64, **kw):
        root = tempfile.mkdtemp(dir=self.tmp)
        sb = Sandbox(root, sys_part or self.SYS_BYTES + 8192, rec_part, **kw)
        # The device tree the installer reads with only kirin710 reported: empty unless a test
        # writes into sb.dt (never the host's /proc/device-tree).
        sb.dt = os.path.join(root, "device-tree")
        os.makedirs(sb.dt)
        run = sb.run
        sb.run = lambda z, props=None, env=None: run(z, props=props, env=dict({"EXP_TEST_DT_DIR": sb.dt}, **(env or {})))
        return sb

    def assert_nothing_written(self, sb, before, calls):
        self.assertEqual(sb.digests(), before)
        self.assertIsNone(sb.ors())
        self.assertFalse(any(c.startswith("setprop") for c in calls), calls)
        with open(os.path.join(sb.sd, "photo.jpg"), "rb") as f:
            self.assertEqual(f.read(), b"keep me")

    def test_success_writes_both_images_ors_and_reboots_last(self):
        sb = self.sandbox()
        before = sb.digests()
        rc, out, calls = sb.run(self.zip)
        self.assertEqual(rc, REBOOTED, out)
        with open(sb.block("system"), "rb") as f:
            data = f.read()
        self.assertEqual(data[:self.SYS_BYTES], self.sys_img)
        self.assertEqual(data[self.SYS_BYTES:], bytes([0xA5]) * (len(data) - self.SYS_BYTES))
        with open(sb.block("recovery_ramdisk"), "rb") as f:
            data = f.read()
        self.assertEqual(data[:self.REC_BYTES], self.rec_img)
        # Nothing else changed: vendor, userdata, boot, kernel, vbmeta, eRecovery, misc, cache device.
        after = sb.digests()
        for n in Sandbox.PARTS:
            if n not in ("system", "recovery_ramdisk"):
                self.assertEqual(after[n], before[n], n)
        self.assertEqual(sb.ors(), ORS_TEXT)
        self.assertEqual(sb.ors("experience-erase-failed"), FAILED_TEXT)
        self.assertEqual(sorted(os.listdir(os.path.join(sb.cache, "recovery"))),
                         ["experience-erase-failed", "openrecoveryscript"])
        # Both read-backs come from the device, not the page cache of what was just written.
        flush = [c for c in calls if c.startswith("blockdev --flushbufs")]
        self.assertEqual(flush, [f"blockdev --flushbufs {sb.block('system')}",
                                 f"blockdev --flushbufs {sb.block('recovery_ramdisk')}"])
        with open(os.path.join(sb.sd, "photo.jpg"), "rb") as f:
            self.assertEqual(f.read(), b"keep me")
        # The reboot to recovery is the last thing it does (only the wait for init follows), and
        # the ORS file was complete on disk at that moment.
        acts = [c for c in calls if not c.startswith(("sleep", "ors-at-reboot"))]
        self.assertEqual(acts[-1], "setprop sys.powerctl reboot,recovery")
        self.assertEqual(sum(c.startswith("setprop") for c in calls), 1)
        ors_seen = [c for c in calls if c.startswith("ors-at-reboot")]
        self.assertEqual(len(ors_seen), 1)
        self.assertEqual(ors_seen[0], "ors-at-reboot " + sha(ORS_TEXT.encode()))
        self.assertIn("THIS ERASES THE WHOLE PHONE", out)
        self.assertIn("The microSD card is not erased", out)
        self.assertIn("System verified", out)
        self.assertIn("Recovery verified", out)
        # /cache was not in the mounts table: it was mounted from by-name/cache.
        self.assertIn(f"mount -t ext4 {sb.block('cache')} {sb.cache}", calls)

    def test_vendor_without_vndk_but_sdk28_is_accepted(self):
        sb = self.sandbox(vendor_props="ro.vendor.build.version.sdk=28\n")
        rc, out, _ = sb.run(self.zip)
        self.assertEqual(rc, REBOOTED, out)
        self.assertIn("VNDK 28", out)
        self.assertEqual(sb.ors(), ORS_TEXT)

    def test_cache_already_mounted_is_used(self):
        sb = self.sandbox()
        with open(sb.mounts, "a") as f:
            f.write(f"{sb.block('cache')} {sb.cache} ext4 rw 0 0\n")
        rc, out, calls = sb.run(self.zip)
        self.assertEqual(rc, REBOOTED, out)
        self.assertFalse(any(c.startswith("mount -t ext4") for c in calls), calls)
        self.assertEqual(sb.ors(), ORS_TEXT)

    def test_no_restart_fails_so_twrp_does_not_boot_system(self):
        # If init does not restart the phone, the installer must end non-zero: an ORS-run
        # install that succeeds makes TWRP reboot to SYSTEM on the unerased data.
        sb = self.sandbox()
        rc, out, calls = sb.run(self.zip, env={"MOCK_NO_REBOOT": "1"})
        self.assertEqual(rc, 1, out)
        self.assertEqual(sb.ors(), ORS_TEXT)
        self.assertIn("did not happen", out)
        self.assertIn("Restart into RECOVERY yourself, NOT system", out)
        self.assertIn("Advanced options >", out)
        self.assertIn("sleep 30", calls)

    def test_progress_reaches_the_end_in_order(self):
        sb = self.sandbox()
        rc, out, _ = sb.run(self.zip)
        self.assertEqual(rc, REBOOTED, out)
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
            "vendor Android 10": dict(sb=dict(vendor_props="ro.vendor.build.version.sdk=29\n")),
            "no vendor props": dict(sb=dict(vendor_props="")),
            "system partition too small": dict(sb=dict(sys_part=self.SYS_BYTES - 4096)),
            "recovery partition too small": dict(sb=dict(rec_part=self.REC_BYTES - 1)),
            "cannot mount cache": dict(env={"MOCK_MOUNT_RC": "1"}),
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
        # The owner's recovery reports only the chip (kirin710) and no JKM name: accepted with a
        # warning, and then only with exactly the stock JKM-LX2's system partition size and
        # no other Huawei/Honor model named (same rule as the PE 13 and PixelOS 14 installers).
        soc = {"ro.product.device": "kirin710", "ro.build.product": "kirin710", "ro.product.model": "kirin710"}
        jkm_size = {"MOCK_SIZE_system": str(JKM_SYSTEM_BYTES)}
        sb = self.sandbox()
        rc, out, _ = sb.run(self.zip, props=soc, env=jkm_size)
        self.assertEqual(rc, REBOOTED, out)
        for want in ("Device: kirin710 kirin710 kirin710", "!! The recovery reports only the Kirin 710 chip,",
                     f"!! {JKM_SYSTEM_BYTES} bytes).", "System partition size is the JKM-LX2's: accepted.",
                     "System verified", "Recovery verified", "Vendor identity: none", "Device tree: not readable",
                     "!! Nothing on this phone names the JKM. Only"):
            self.assertIn(want, out)
        self.assertEqual(sb.ors(), ORS_TEXT)
        with open(sb.block("system"), "rb") as f:
            self.assertEqual(f.read(self.SYS_BYTES), self.sys_img)
        # A JKM name in the device tree is shown as confirmation.
        sb = self.sandbox()
        with open(os.path.join(sb.dt, "hisi,boardname"), "wb") as f:
            f.write(b"Jackman_LX2_VN1\0")
        rc, out, _ = sb.run(self.zip, props=soc, env=jkm_size)
        self.assertEqual(rc, REBOOTED, out)
        self.assertIn("The vendor or the device tree names the JKM.", out)
        # A recovery that reports Jackman: the normal path, no warning.
        sb = self.sandbox()
        rc, out, _ = sb.run(self.zip, props={"ro.product.device": "Jackman", "ro.build.product": "", "ro.product.model": ""})
        self.assertEqual(rc, REBOOTED, out)
        self.assertNotIn("Kirin 710 chip", out)
        cases = {
            "kirin710, other system size": dict(env={"MOCK_SIZE_system": str(JKM_SYSTEM_BYTES + 4096)}),
            "kirin710, small system partition": dict(env={}),
            "kirin710, repartitioned (non-stock) size": dict(env={"MOCK_SIZE_system": str(22573744128)}),
            "kirin710, vendor VNDK 29": dict(sb=dict(vendor_props="ro.vndk.version=29\n"), env=jkm_size),
            "kirin710 + JSN-L21": dict(props=dict(soc, **{"ro.product.model": "JSN-L21"}), env=jkm_size),
            "kirin710 + HWMAR device": dict(props=dict(soc, **{"ro.product.device": "HWMAR"}), env=jkm_size),
            "kirin710, vendor names HRY-LX1MEB": dict(sb=dict(vendor_props="ro.vndk.version=28\nro.product.vendor.model=HRY-LX1MEB\n"),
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

    def test_bad_checksums_abort_with_nothing_written(self):
        zips = {
            "system sha": self.make_zip("badsys.zip", sys_sha="0" * 64),
            "recovery sha": self.make_zip("badrec.zip", rec_sha="1" * 64),
            "recovery not a boot image": self.make_zip("notboot.zip", rec_img=b"NOTANDRO" + self.rec_img[8:]),
        }
        # The system image's pieces: one missing, one extra, two swapped, one size wrong, the
        # image as one big entry (which the recovery's unzip cannot pipe out in one piece).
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
        # The EROFS image fits the STOCK JKM-LX2 system partition (2508193792 bytes). The installer
        # refuses, before anything is written, any phone whose system partition is smaller than the
        # image.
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

    def test_missing_partition_aborts(self):
        for part in ("system", "recovery_ramdisk", "cache"):
            with self.subTest(part):
                sb = self.sandbox()
                os.remove(os.path.join(sb.byname, part))
                before = sb.digests()
                rc, out, calls = sb.run(self.zip)
                self.assertEqual(rc, 1, out)
                self.assert_nothing_written(sb, before, calls)

    def test_failed_recovery_write_stops_before_ors(self):
        if not os.path.exists("/dev/full"):
            self.skipTest("no /dev/full")
        sb = self.sandbox()
        os.remove(os.path.join(sb.byname, "recovery_ramdisk"))
        os.symlink("/dev/full", os.path.join(sb.byname, "recovery_ramdisk"))
        rc, out, calls = sb.run(self.zip, env={"MOCK_SIZE_full": str(32 * 1024 * 1024)})
        self.assertEqual(rc, 1, out)
        with open(sb.block("system"), "rb") as f:
            self.assertEqual(f.read(self.SYS_BYTES), self.sys_img)   # system was written and verified
        self.assertIn("System verified", out)
        self.assertIn("written recovery does not match", out)
        self.assertIn("fastboot flash recovery_ramdisk", out)
        self.assertIn("NOTHING was", out)
        self.assertIsNone(sb.ors())
        self.assertFalse(any(c.startswith("setprop") for c in calls), calls)

    def test_failed_system_write_touches_nothing_else(self):
        sb = self.sandbox()
        os.remove(os.path.join(sb.byname, "system"))
        os.symlink("/dev/full", os.path.join(sb.byname, "system"))
        before = sb.digests([n for n in Sandbox.PARTS if n != "system"])
        rc, out, calls = sb.run(self.zip, env={"MOCK_SIZE_full": str(self.SYS_BYTES + 8192)})
        self.assertEqual(rc, 1, out)
        self.assertIn("written system does not match", out)
        self.assertEqual(sb.digests(list(before)), before)
        self.assertIsNone(sb.ors())
        self.assertFalse(any(c.startswith("setprop") for c in calls), calls)

    @unittest.skipUnless(os.environ.get("PE_PURE_REAL_ZIP"), "set PE_PURE_REAL_ZIP to run against a built zip")
    def test_real_zip(self):
        z = os.environ["PE_PURE_REAL_ZIP"]
        sys_img, rec_img = os.environ["PE_PURE_REAL_SYS"], os.environ["PE_PURE_REAL_REC"]
        root = tempfile.mkdtemp(dir=os.environ.get("PE_PURE_REAL_WORK") or self.tmp)
        try:
            sb = Sandbox(root, JKM_SYSTEM_BYTES, 33554432, small=False)
            rc, out, calls = sb.run(z)
            self.assertEqual(rc, REBOOTED, out)
            self.assertEqual(file_sha(sb.block("system")), file_sha(sys_img))   # image == whole partition
            n = os.path.getsize(rec_img)
            with open(sb.block("recovery_ramdisk"), "rb") as f, open(rec_img, "rb") as g:
                self.assertEqual(f.read(n), g.read())
            self.assertEqual(sb.ors(), ORS_TEXT)
            self.assertEqual(sb.ors("experience-erase-failed"), FAILED_TEXT)
            acts = [c for c in calls if not c.startswith(("sleep", "ors-at-reboot"))]
            self.assertEqual(acts[-1], "setprop sys.powerctl reboot,recovery")
            print("\n[real zip] " + out.replace("\n", "\n[real zip] "))
        finally:
            shutil.rmtree(root)


class InstallerStaticTest(unittest.TestCase):
    def setUp(self):
        with open(UB) as f:
            self.text = f.read()

    def test_parses_and_shellcheck(self):
        self.assertEqual(subprocess.run(["sh", "-n", UB]).returncode, 0)
        if shutil.which("shellcheck"):
            r = subprocess.run(["shellcheck", "-S", "warning", UB, CHECK], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout)

    def test_ors_spellings_match_twrp(self):
        # TWRP android-11 openrecoveryscript.cpp: "format" + "data" -> Format_Data(),
        # "wipe" + "cache" -> Wipe_By_Path("/cache"), "reboot" + anything not recovery/poweroff/
        # bootloader/download/edl -> rb_system.
        self.assertIn("printf 'format data\\n%s\\nwipe cache\\nreboot system\\n' \"$ORS_CHECK\"", self.text)
        self.assertIn("\nORS_CHECK='" + ERASE_CHECK + "'\n", self.text)
        self.assertNotIn("erecovery", self.text.lower())
        code = "\n".join(l for l in self.text.splitlines() if not l.lstrip().startswith("#"))
        self.assertEqual(code.count("\nsetprop sys.powerctl reboot,recovery\n"), 1)

    def test_ors_lines_parse_as_twrp_does(self):
        # TWRP run_script_file(): fgets(512), command = text before the first space, value = the
        # rest (a value starting with '3' would lose that character).
        known = {"format": {"data"}, "wipe": {"cache"}, "reboot": {"system"}, "cmd": None, "print": None}
        for text, last in ((ORS_TEXT, "reboot system"), (FAILED_TEXT, "format stop-erase-failed")):
            lines = text.splitlines()
            self.assertEqual(lines[-1], last)
            for line in lines:
                self.assertLess(len(line) + 1, 512, line)
                cmd, _, value = line.partition(" ")
                self.assertIn(cmd, known, line)
                self.assertFalse(value.startswith("3"), line)
                if known[cmd] is not None and line != "format stop-erase-failed":
                    self.assertIn(value, known[cmd], line)
        self.assertEqual(ORS_TEXT.splitlines()[:2], ["format data", ERASE_CHECK])

    def test_erase_check_runs_as_the_recovery_shell_would(self):
        # The "cmd" value run by sh -c with /data and /cache moved into a temp dir and
        # mount/setprop/sleep mocked: old Android data -> erase-failed script becomes the ORS and
        # the phone restarts into recovery; a formatted /data -> nothing happens.
        value = ERASE_CHECK[len("cmd "):]
        cases = {"old data (system)": ["system/users"], "old data (app)": ["app"], "old data (data)": ["data/x"],
                 "formatted": [], "formatted with media": ["media/0"]}
        for what, dirs in cases.items():
            with self.subTest(what):
                root = tempfile.mkdtemp()
                try:
                    for d in dirs:
                        os.makedirs(os.path.join(root, "data", d))
                    os.makedirs(os.path.join(root, "data"), exist_ok=True)
                    rec = os.path.join(root, "cache", "recovery")
                    os.makedirs(rec)
                    with open(os.path.join(rec, "experience-erase-failed"), "w") as f:
                        f.write(FAILED_TEXT)
                    bindir = os.path.join(root, "bin")
                    os.makedirs(bindir)
                    log = os.path.join(root, "log")
                    for n in ("mount", "setprop", "sleep"):
                        with open(os.path.join(bindir, n), "w") as f:
                            f.write(f'#!/bin/sh\necho "{n} $*" >> "{log}"\n')
                        os.chmod(os.path.join(bindir, n), 0o755)
                    cmd = re.sub(r"(?<![\w/])/(data|cache)\b", lambda m: root + m.group(0), value)
                    env = dict(os.environ, PATH=bindir + os.pathsep + os.environ["PATH"])
                    r = subprocess.run(["sh", "-c", cmd], env=env, capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    calls = []
                    if os.path.exists(log):
                        with open(log) as f:
                            calls = f.read().splitlines()
                    self.assertEqual(calls[0], f"mount {root}/data")
                    ors = os.path.join(rec, "openrecoveryscript")
                    if dirs and not dirs[0].startswith("media"):
                        with open(ors) as f:
                            self.assertEqual(f.read(), FAILED_TEXT)
                        self.assertFalse(os.path.exists(os.path.join(rec, "experience-erase-failed")))
                        self.assertEqual(calls[1:], ["setprop sys.powerctl reboot,recovery", "sleep 60"])
                    else:
                        self.assertFalse(os.path.exists(ors))
                        self.assertEqual(calls[1:], [])
                finally:
                    shutil.rmtree(root)

    def test_defaults_are_the_phone_paths(self):
        for want in ('BYNAME_DIRS="${EXP_TEST_BYNAME_DIRS:-/dev/block/by-name /dev/block/bootdevice/by-name}"',
                     'VENDOR_DIR="${EXP_TEST_VENDOR_DIR:-/vendor}"', 'CACHE_DIR="${EXP_TEST_CACHE_DIR:-/cache}"',
                     'TMP_DIR="${EXP_TEST_TMP_DIR:-/tmp}"', 'MOUNTS="${EXP_TEST_MOUNTS:-/proc/mounts}"'):
            self.assertIn(want, self.text)

    def test_vendor_rule_same_as_20(self):
        with open(os.path.join(DEV, "update-binary-2.0")) as f:
            v20 = f.read()
        for fn in ("read_vndk", "read_vsdk"):
            body = re.search(fn + r"\(\) \{\n(.*?)\n\}\n", v20, re.S).group(1)
            self.assertIn(body, self.text, fn)


@unittest.skipUnless(shutil.which("keytool") and shutil.which("jarsigner"), "needs a JDK")
class ZipAndCheckTest(unittest.TestCase):
    """make-flashable-zip.py --recovery-image, then check-installer-pe-pure.sh."""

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
        cls.rec = os.path.join(cls.tmp, "recovery.img")
        with open(cls.rec, "wb") as f:
            f.write(b"ANDROID!" + os.urandom(5000))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def build(self, *extra, ub=UB):
        out = tempfile.mkdtemp(dir=self.tmp)
        r = subprocess.run([sys.executable, "-I", os.path.join(GSI, "make-flashable-zip.py"), "--image", self.sys,
                            "--out", out, "--name", "z", "--keystore", self.ks, "--storepass", "android",
                            "--alias", "testkey", "--update-binary", ub, "--title", "T",
                            "--readme", os.path.join(DEV, "README-pe-pure.txt"), "--split-mib", "1", *extra],
                           capture_output=True, text=True)
        return r, os.path.join(out, "z.zip")

    def test_recovery_image_is_packaged_and_checked(self):
        r, z = self.build("--recovery-image", self.rec)
        self.assertEqual(r.returncode, 0, r.stderr)
        with zipfile.ZipFile(z) as zf:
            names = zf.namelist()
            ub = zf.read("META-INF/com/google/android/update-binary").decode()
            self.assertEqual(zf.read("recovery.img"), open(self.rec, "rb").read())
            self.assertIn("THIS ERASES THE WHOLE PHONE", zf.read("experience-README.txt").decode())
        self.assertLess(names.index("recovery.img"), names.index("system.img.000"))
        self.assertEqual([n for n in names if n.startswith("system.img")],
                         ["system.img.000", "system.img.001", "system.img.002"])
        self.assertIn("\nIMG_PARTS=3\n", ub)
        self.assertIn(f"\nIMG_PART_BYTES={PIECE_BYTES}\n", ub)
        self.assertIn(f"\nREC_BYTES={os.path.getsize(self.rec)}\n", ub)
        self.assertIn(f"\nREC_SHA256={file_sha(self.rec)}\n", ub)
        for placeholder in ("@IMAGE_", "@RECOVERY_", "@TITLE@"):
            self.assertNotIn(placeholder, ub)
        c = subprocess.run(["bash", CHECK, z, self.sys, self.rec, str(os.path.getsize(self.sys))],
                           capture_output=True, text=True)
        self.assertEqual(c.returncode, 0, c.stdout + c.stderr)
        self.assertIn("installer OK", c.stdout)

    def test_pieces_are_opt_in_both_ways(self):
        # An installer that reads system.img.NNN pieces is refused without --split-mib (it would
        # keep an unfilled @IMAGE_PARTS@), and --split-mib is refused for an installer that reads
        # one system.img entry.
        def run(ub, *extra):
            out = tempfile.mkdtemp(dir=self.tmp)
            return subprocess.run([sys.executable, "-I", os.path.join(GSI, "make-flashable-zip.py"), "--image", self.sys,
                                   "--out", out, "--name", "z", "--keystore", self.ks, "--storepass", "android",
                                   "--alias", "testkey", "--update-binary", ub, "--title", "T", *extra],
                                  capture_output=True, text=True)
        r = run(UB, "--recovery-image", self.rec)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unfilled placeholder", r.stderr)
        # (Every JKM-LX2 installer now reads pieces: a one-entry installer made from this one.)
        one = os.path.join(self.tmp, "ub-one-entry")
        with open(UB) as f, open(one, "w") as g:
            g.write(f.read().replace("@IMAGE_PARTS@", "1").replace("@IMAGE_PART_BYTES@", "1"))
        r = run(one, "--recovery-image", self.rec, "--split-mib", "1")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--split-mib needs an --update-binary that reads @IMAGE_PARTS@ pieces", r.stderr)
        for bad in ("0", "2000"):
            r = run(UB, "--recovery-image", self.rec, "--split-mib", bad)
            self.assertNotEqual(r.returncode, 0, bad)

    def test_pe_pure_installer_needs_recovery_image(self):
        r, _ = self.build()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("pass --recovery-image", r.stderr)

    def test_recovery_image_must_be_a_boot_image(self):
        bad = os.path.join(self.tmp, "bad.img")
        with open(bad, "wb") as f:
            f.write(b"NOTABOOT" * 10)
        r, _ = self.build("--recovery-image", bad)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not an Android boot image", r.stderr)

    def test_recovery_image_refused_for_installers_without_it(self):
        r, _ = self.build("--recovery-image", self.rec, ub=os.path.join(DEV, "update-binary-2.0"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--recovery-image needs an --update-binary", r.stderr)

    def test_check_rejects_tampered_installers(self):
        with open(UB) as f:
            good = f.read()
        tampered = {
            "third dd": good.replace('ui_print "Recovery verified (SHA-256 matches)."',
                                     'dd if=/dev/zero of=/dev/block/by-name/misc bs=1 count=1\n'
                                     'ui_print "Recovery verified (SHA-256 matches)."'),
            "erecovery target": good.replace('REC="$(part recovery_ramdisk)"', 'REC="$(part erecovery_ramdisk)"'),
            "no format": good.replace("printf 'format data\\n%s\\nwipe cache", "printf '%s\\nwipe cache"),
            "no erase check": good.replace("[ -e /data/system ] || [ -e /data/data ] || ", ""),
            "erase-failed script reboots": good.replace("'format stop-erase-failed' >", "'reboot system' >"),
            "reboot system": good.replace("setprop sys.powerctl reboot,recovery", "setprop sys.powerctl reboot,"),
            "formats itself": good.replace('ui_print "Verifying the written system',
                                           'mkfs.f2fs /dev/block/by-name/userdata\nui_print "Verifying the written system'),
            "no warning": good.replace("THIS ERASES THE WHOLE PHONE", "This changes the phone"),
            "32-bit size check": good.replace('bytes_ge "$SYS_BYTES" "$IMG_BYTES" || abort',
                                              '[ "$SYS_BYTES" -ge "$IMG_BYTES" ] || abort'),
            "no pieces check": good.replace('pieces_ok || abort', 'true || abort'),
            "no head count check": good.replace('head -c "$IMG_BYTES" /dev/null 2>/dev/null || abort', 'true || abort'),
            "no dry run": good.replace('GOT="$(image_stream | sha256sum | cut -d\' \' -f1)"', 'GOT="$IMG_SHA256"'),
            "one big entry": good.replace('unzip -p "$ZIP" "system.img.$(printf \'%03d\' "$i")" || return 1',
                                          'unzip -p "$ZIP" system.img || return 1'),
            "no stock-partition notice": good.replace("For the STOCK JKM-LX2 (no repartition)", "For a JKM-LX2"),
            "kirin710 without exact size": good.replace(
                'if [ "$SOC_ONLY" = 1 ] && [ "$SYS_BYTES" != "$JKM_SYSTEM_BYTES" ]; then', 'if false; then'),
            "kirin710 without other-model check": good.replace(
                'if [ "$SOC_ONLY" = 1 ] && [ -n "$OTHER" ]; then', 'if false; then'),
            "any device": good.replace('*) abort "this zip is only for the Huawei Y9 2019', '*) ui_print "this zip is only for the Huawei Y9 2019'),
        }
        for what, text in tampered.items():
            with self.subTest(what):
                self.assertNotEqual(text, good, what)
                p = os.path.join(self.tmp, "ub-" + what.replace(" ", "-"))
                with open(p, "w") as f:
                    f.write(text)
                r, z = self.build("--recovery-image", self.rec, ub=p)
                self.assertEqual(r.returncode, 0, r.stderr)
                c = subprocess.run(["bash", CHECK, z, self.sys, self.rec, str(os.path.getsize(self.sys))],
                                   capture_output=True, text=True)
                self.assertNotEqual(c.returncode, 0, what)


def touch(root, rel, content=b"x"):
    p = os.path.join(root, rel.lstrip("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(content if isinstance(content, bytes) else content.encode())


def mkimg(tree, image, size="24M"):
    subprocess.run(["mke2fs", "-q", "-t", "ext4", "-b", "4096", "-O", "^metadata_csum,^64bit",
                    "-d", tree, image, size], check=True, stdout=subprocess.DEVNULL)


FP = "google/phhgsi_arm64_ab/phhgsi_arm64_ab:12/SQ3A.220705.004/0953:userdebug/test-keys"
PE_PROPS = ("ro.build.version.release=12\nro.build.version.sdk=32\nro.build.version.security_patch=2022-11-05\n"
            f"ro.build.fingerprint={FP}\nro.system.build.fingerprint={FP}\nro.build.display.id=SQ3A.220705.004\n"
            "ro.product.cpu.abilist=arm64-v8a,armeabi-v7a,armeabi\nro.build.type=userdebug\n")
KEPT = ["system_ext/priv-app/PixelSetupWizard", "product/priv-app/SetupWizardPrebuilt",
        "product/app/CalendarGooglePrebuilt", "product/app/PrebuiltDeskClockGoogle",
        "product/app/CalculatorGooglePrebuilt", "product/app/Camera2", "product/priv-app/FilesPrebuilt",
        "product/app/Photos", "product/priv-app/GoogleDialer", "product/priv-app/PrebuiltBugle",
        "product/app/GoogleContacts", "product/priv-app/Phonesky", "product/priv-app/PrebuiltGmsCore",
        "system_ext/priv-app/NexusLauncherRelease", "system_ext/priv-app/Settings", "system_ext/priv-app/SystemUI",
        "product/app/GoogleTTS", "product/app/talkback", "product/app/SoundAmplifierPrebuilt",
        "product/app/LatinIMEGooglePrebuilt"]


def pe_tree(tree, extra=None):
    touch(tree, "/init", b"#!init")
    touch(tree, "/system/build.prop", PE_PROPS)
    touch(tree, "/system/system_ext/etc/build.prop", "ro.system_ext.build.type=userdebug\n")
    touch(tree, "/system/product/etc/build.prop", "ro.setupwizard.mode=OPTIONAL\n")
    touch(tree, "/system/product/media/bootanimation.zip", b"PK pe boot")
    touch(tree, "/system/product/overlay/PixelConfigOverlay.apk", b"o")
    for k in KEPT:
        touch(tree, f"/system/{k}/{os.path.basename(k)}.apk", os.path.basename(k).encode() * 3)
    for v in ("v28", "v28.apex", "current", "v29", "v29.apex", "v30", "v30.apex", "v31", "v31.apex"):
        name = f"/system/system_ext/apex/com.android.vndk.{v}"
        touch(tree, name if v.endswith("apex") else name + "/lib64/libvndk.so", (v * 2000).encode())
    touch(tree, "/system/product/priv-app/TouchGesturesX/TouchGesturesX.apk", b"same bytes " * 700)
    touch(tree, "/system/product/app/Dup/Dup.apk", b"same bytes " * 700)
    for rel, data in (extra or {}).items():
        touch(tree, rel, data)


VNDK_REMOVE = [f"/system/system_ext/apex/com.android.vndk.{v}" for v in
               ("v29", "v29.apex", "v30", "v30.apex", "v31", "v31.apex")]


@unittest.skipUnless(HAVE_E2FS, "needs e2fsprogs")
class PureBaseFitTest(unittest.TestCase):
    """fit-device-image.py --pure-base and pe-pure-base-manifest.py on small images."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        tree = os.path.join(self.tmp, "tree")
        pe_tree(tree)
        self.img = os.path.join(self.tmp, "pe.img")
        mkimg(tree, self.img)
        self.man = os.path.join(self.tmp, "base-manifest.json")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def base_manifest(self, image=None, build_id="202612111700"):
        return subprocess.run([sys.executable, "-I", os.path.join(GSI, "pe-pure-base-manifest.py"),
                               "--image", image or self.img, "--base-file", "PE.img.xz", "--base-sha256", "a" * 64,
                               "--build-id", build_id, "--out", self.man], capture_output=True, text=True)

    def fit(self, *args, image=None, out="out"):
        return subprocess.run([sys.executable, "-I", os.path.join(GSI, "fit-device-image.py"),
                               "--image", image or self.img, "--gsi-manifest", self.man, "--device", "jkm-lx2",
                               "--partition-bytes", str(20 * 2**20), "--min-free-mb", "1",
                               "--out", os.path.join(self.tmp, out), *args], capture_output=True, text=True)

    def test_base_manifest(self):
        r = self.base_manifest()
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.man) as f:
            m = json.load(f)
        self.assertEqual(m["build_number"], "EXP2.1.0.202612111700.pe")
        self.assertGreater(m["build_number"], "EXP2.0.0.202612081634.userdebug")  # lexical, as the updater
        self.assertEqual((m["profile"], m["version"], m["sdk"], m["security_patch"], m["base_fingerprint"]),
                         ("pe12-pure", "2.1", 32, "2022-11-05", FP))
        self.assertEqual(m["installed_apps"], {})

    def test_base_manifest_refuses_experience_image(self):
        tree = os.path.join(self.tmp, "t2")
        pe_tree(tree, {"/system/build.prop": PE_PROPS + "ro.experience.version=2.0.0\n"})
        img = os.path.join(self.tmp, "exp.img")
        mkimg(tree, img)
        r = self.base_manifest(image=img)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Experience properties", r.stderr)

    def test_pure_fit_leaves_properties_alone(self):
        self.assertEqual(self.base_manifest().returncode, 0)
        before = subprocess.run(["debugfs", "-R", "cat /system/build.prop", self.img], capture_output=True).stdout
        args = [x for p in VNDK_REMOVE for x in ("--remove", p)]
        r = self.fit("--pure-base", *args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        img = os.path.join(self.tmp, "out", "system.img")
        self.assertEqual(os.path.getsize(img), 20 * 2**20)
        after = subprocess.run(["debugfs", "-R", "cat /system/build.prop", img], capture_output=True).stdout
        self.assertEqual(after, before)
        with open(os.path.join(self.tmp, "out", "repack-manifest.json")) as f:
            m = json.load(f)
        self.assertNotIn("ota_manifest_url", m)
        self.assertEqual(m["pure_base"], {"properties_unchanged": True, "unshared_blocks": False, "unshare_grow_mb": 0})
        self.assertEqual([x["path"] for x in m["removed_for_device"]], VNDK_REMOVE)
        self.assertEqual(subprocess.run(["e2fsck", "-fn", img], capture_output=True).returncode, 0)

    def test_pure_and_url_are_exclusive_and_default_needs_url(self):
        self.assertEqual(self.base_manifest().returncode, 0)
        r = self.fit("--pure-base", "--ota-manifest-url", OTA + "experience-ui-12-jkm-lx2.json")
        self.assertEqual(r.returncode, 2)
        self.assertIn("do not pass --ota-manifest-url", r.stderr)
        r = self.fit()
        self.assertEqual(r.returncode, 2)
        self.assertIn("the following arguments are required: --ota-manifest-url", r.stderr)

    @unittest.skipUnless(HAVE_LIBEXT2FS, "needs libext2fs-dev and a C compiler")
    def test_pure_fit_unshares_a_shared_blocks_base(self):
        tool = os.path.join(self.tmp, "ext4-dedup")
        subprocess.run(["cc", "-O2", "-o", tool, os.path.join(GSI, "ext4-dedup.c"), "-lext2fs", "-lcom_err"],
                       check=True, capture_output=True)
        subprocess.run([tool, self.img], check=True, capture_output=True)
        subprocess.run([tool, "--mark", self.img], check=True, capture_output=True)
        feats = subprocess.run(["dumpe2fs", "-h", self.img], capture_output=True, text=True).stdout
        self.assertIn("shared_blocks", feats)
        self.assertEqual(self.base_manifest().returncode, 0)
        # The 2.0 path still refuses a shared_blocks image.
        r = self.fit("--ota-manifest-url", OTA + "experience-ui-12-jkm-lx2.json")
        self.assertNotEqual(r.returncode, 0)
        r = self.fit("--pure-base", "--unshare-grow-mb", "8", "--dedup", "--digest-per-dir",
                     *[x for p in VNDK_REMOVE for x in ("--remove", p)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(os.path.join(self.tmp, "out", "repack-manifest.json")) as f:
            m = json.load(f)
        self.assertTrue(m["pure_base"]["unshared_blocks"])
        self.assertTrue(m["deduplication"]["enabled"])
        out = os.path.join(self.tmp, "out", "system.img")
        self.assertEqual(subprocess.run(["e2fsck", "-fn", out], capture_output=True).returncode, 0)
        # verify-system-image.py --base-profile pe12-pure: identical to the base except removals.
        v = self.verify(out, base=self.img)
        self.assertEqual(v.returncode, 0, v.stdout)

    def verify(self, image, base=None, absent=VNDK_REMOVE):
        args = [sys.executable, "-I", os.path.join(ROM, "verify-system-image.py"), image, "--base-profile", "pe12-pure",
                "--expect-security-patch", "2022-11-05", "--expect-fingerprint", FP,
                "--report", os.path.join(self.tmp, "v.json")]
        args += [x for p in absent for x in ("--expect-absent", p)]
        if base:
            args += ["--base-image", base]
        return subprocess.run(args, capture_output=True, text=True)

    def test_verify_pure(self):
        self.assertEqual(self.base_manifest().returncode, 0)
        r = self.fit("--pure-base", *[x for p in VNDK_REMOVE for x in ("--remove", p)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = os.path.join(self.tmp, "out", "system.img")
        v = self.verify(out, base=self.img)
        self.assertEqual(v.returncode, 0, v.stdout)
        with open(os.path.join(self.tmp, "v.json")) as f:
            rep = json.load(f)
        self.assertEqual(rep["base_profile"], "pe12-pure")
        self.assertIn("not a boot test", rep["note"])
        # Without the VNDK removals the pure check fails.
        v = self.verify(self.img, absent=[])
        self.assertNotEqual(v.returncode, 0)
        self.assertIn("[FAIL] VNDK removed: com.android.vndk.v29", v.stdout)

    def test_verify_pure_rejects_experience_and_su(self):
        cases = {
            "experience app": {"/system/priv-app/ExperienceSettings/ExperienceSettings.apk": b"x"},
            "experience prop": {"/system/build.prop": PE_PROPS + "ro.experience.device=jkm-lx2\n"},
            "experience overlay": {"/system/product/overlay/ExperienceOverlayFramework.apk": b"x"},
            "privapp allowlist": {"/system/etc/permissions/privapp-permissions-experience.xml": b"<x/>"},
            "phh-su": {"/system/bin/phh-su": b"su"},
        }
        for what, extra in cases.items():
            with self.subTest(what):
                tree = os.path.join(self.tmp, "t-" + what.replace(" ", "-"))
                pe_tree(tree, extra)
                for v in ("v29", "v30", "v31"):
                    shutil.rmtree(os.path.join(tree, f"system/system_ext/apex/com.android.vndk.{v}"))
                    os.remove(os.path.join(tree, f"system/system_ext/apex/com.android.vndk.{v}.apex"))
                img = os.path.join(self.tmp, what.replace(" ", "-") + ".img")
                mkimg(tree, img)
                v = self.verify(img)
                self.assertNotEqual(v.returncode, 0, what)

    def test_verify_pure_base_compare_catches_changes(self):
        tree = os.path.join(self.tmp, "changed")
        pe_tree(tree, {"/system/product/app/Photos/Photos.apk": b"changed"})
        img = os.path.join(self.tmp, "changed.img")
        mkimg(tree, img)
        v = self.verify(img, base=self.img, absent=[])
        self.assertNotEqual(v.returncode, 0)
        self.assertIn("[FAIL] every kept path identical to the base", v.stdout)

    def test_verify_pure_base_compare_catches_owner_and_label_changes(self):
        apk = "/system/product/app/Photos/Photos.apk"
        for what, cmd in (("label", f"ea_set {apk} security.selinux u:object_r:vendor_file:s0"),
                          ("owner", f"sif {apk} uid 1000")):
            with self.subTest(what):
                img = os.path.join(self.tmp, f"meta-{what}.img")
                shutil.copyfile(self.img, img)
                r = subprocess.run(["debugfs", "-w", "-R", cmd, img], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                v = self.verify(img, base=self.img, absent=[])
                self.assertNotEqual(v.returncode, 0, v.stdout)
                self.assertIn("[PASS] every kept path identical to the base", v.stdout)
                self.assertIn("[FAIL] every kept path has the base's owner, group and extended attributes", v.stdout)
                self.assertIn("system/product/app/Photos/Photos.apk", v.stdout)


class OtaManifestPureTest(unittest.TestCase):
    MAKE = os.path.join(ROM, "make-ota-manifest.py")
    CHECK = os.path.join(ROM, "check-ota-manifest.py")
    LOG = ("ERASES THE WHOLE PHONE: internal storage, apps and accounts. Back up first. "
           "The microSD card is not erased. New recovery, untested.")

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.zip = os.path.join(self.tmp, "ExperienceUpdate-jkm-lx2-pe12.1-personal.zip")
        with open(self.zip, "wb") as f:
            f.write(b"PK" + os.urandom(1000))
        self.rm = os.path.join(self.tmp, "repack-manifest.json")
        with open(self.rm, "w") as f:
            json.dump({"build_number": "EXP2.1.0.202612111700.pe", "build_id": "202612111700"}, f)
        live20 = {"version": "2.0.0", "build_number": "EXP2.0.0.202612081634.userdebug", "display": "Experience UI 2.0",
                  "date": "2026-12-08", "variant": "jkm-lx2",
                  "url": "https://github.com/o/r/releases/download/experience-ui-2.0-jkm-lx2/ExperienceUI-2.0-jkm-lx2.zip",
                  "size": 5, "sha256": "b" * 64, "changelog": "2.0", "boot_tested": False}
        self.live = {}
        for android, sdk, extra in (("12", 32, {}), ("11", 30, {"android_version": "12", "sdk": 32})):
            m = {"schema_version": 1, "product": "Experience UI", "android_version": android, "sdk": sdk,
                 "target": "jkm-lx2", "channels": {"stable": dict(live20, **extra), "beta": dict(live20, **extra)}}
            p = os.path.join(self.tmp, f"live-experience-ui-{android}-jkm-lx2.json")
            with open(p, "w") as f:
                json.dump(m, f)
            self.live[android] = (p, m)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def make(self, android, *extra, pure=True):
        url = "https://github.com/o/r/releases/download/jkm-lx2-personal-pe12.1/" + os.path.basename(self.zip)
        out = os.path.join(self.tmp, f"experience-ui-{android}-jkm-lx2.json")
        args = [sys.executable, "-I", self.MAKE, "--file", self.zip, "--url", url, "--target", "jkm-lx2",
                "--variant", "jkm-lx2", "--android-version", "12", "--sdk", "32", "--channels", "beta",
                "--version", "2.1", "--display", "Pixel Experience 12.1 + new recovery (personal, erases the phone)",
                "--recovery-zip", self.zip, "--recovery-zip-url", url, "--repack-manifest", self.rm,
                "--changelog", self.LOG, "--base-manifest", self.live[android][0], "--out", out]
        if android == "11":
            args += ["--offer-on-android", "11"]
        if pure:
            args.append("--pure-pe-build")
        r = subprocess.run(args + list(extra), capture_output=True, text=True)
        return r, out

    def test_pe_build_number_needs_the_flag(self):
        r, _ = self.make("12", pure=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no valid build_number", r.stderr)

    def test_beta_only_offers_keep_stable(self):
        for android in ("12", "11"):
            with self.subTest(android):
                r, out = self.make(android)
                self.assertEqual(r.returncode, 0, r.stderr)
                with open(out) as f:
                    m = json.load(f)
                live = self.live[android][1]
                self.assertEqual(m["channels"]["stable"], live["channels"]["stable"])
                self.assertEqual((m["android_version"], m["sdk"]), (android, 32 if android == "12" else 30))
                b = m["channels"]["beta"]
                self.assertEqual(b["build_number"], "EXP2.1.0.202612111700.pe")
                self.assertGreater(b["build_number"], live["channels"]["stable"]["build_number"])
                self.assertEqual(b["version"], "2.1")
                self.assertIs(b["boot_tested"], False)
                self.assertTrue(b["changelog"].startswith("ERASES THE WHOLE PHONE: internal storage, apps and accounts."
                                                          " Back up first. The microSD card is not erased."))
                self.assertEqual(b["recovery_zip"]["url"], b["url"])
                self.assertEqual(b["recovery_zip"]["sha256"], b["sha256"])
                if android == "11":
                    self.assertEqual((b["android_version"], b["sdk"]), ("12", 32))
                else:
                    self.assertNotIn("sdk", b)
                c = subprocess.run([sys.executable, "-I", self.CHECK, out, "--expect-build-number",
                                    b["build_number"], "--channel", "beta"], capture_output=True, text=True)
                self.assertEqual(c.returncode, 0, c.stdout)


try:
    import yaml  # noqa: F401
    HAVE_YAML = True
except ImportError:
    HAVE_YAML = False


@unittest.skipUnless(HAVE_YAML, "needs PyYAML")
class WorkflowAndDocTest(unittest.TestCase):
    def setUp(self):
        import yaml
        with open(WORKFLOW) as f:
            self.text = f.read()
        self.wf = yaml.safe_load(self.text)

    def step(self, job, name):
        found = [s for s in self.wf["jobs"][job]["steps"] if s.get("name") == name]
        self.assertEqual(len(found), 1, name)
        return found[0]

    def test_dispatch_only_and_inputs(self):
        on = self.wf[True]  # YAML 1.1 reads "on" as True
        self.assertEqual(on["push"], {"paths": [".github/workflows/jkm-lx2-personal-pe-pure.yml"]})
        inputs = on["workflow_dispatch"]["inputs"]
        self.assertIs(inputs["publish"]["default"], False)
        self.assertEqual(inputs["tag"]["default"], "jkm-lx2-personal-pe12.1")
        self.assertIs(inputs["beta_offer"]["default"], True)
        for job in self.wf["jobs"].values():
            self.assertIn("github.event_name == 'workflow_dispatch'", job["if"])
        self.assertIs(self.wf["concurrency"]["cancel-in-progress"], False)
        self.assertEqual(self.wf["env"]["PE_SHA256"], "4029b9bec3d8b93fb3271ea124f586811b341c79d46f6406f725a8d39426d126")
        # NAME is su-aware (plain name is the non-su branch); an su build uses -su-personal.
        self.assertIn("ExperienceUpdate-jkm-lx2-pe12.1-personal", self.wf["env"]["NAME"])

    def test_build_steps(self):
        # The system is built as EROFS (the compressed read-only fs the stock EMUI 9.1 partition
        # uses), so the pure PE 12.1 base fits the STOCK 2.5 GB partition with no repartition.
        build = self.step("build", "Build the EROFS system image (pure base, only the listed removals; with su, plus phh su)")["run"]
        self.assertIn("pe-pure-base-manifest.py --profile pe12-pure", build)
        self.assertIn("make-erofs-system.py build", build)
        self.assertIn('--partition-bytes "$PARTITION_BYTES" --min-free-mb "$MIN_FREE_MB"', build)
        self.assertIn("remove-pe-pure.txt", build)
        self.assertNotIn("--ota-manifest-url", build)
        # phh-su is added only on an su build (gated on $SU), injected into the EROFS content; a
        # plain build adds nothing. The EROFS build receives "${add[@]}".
        self.assertIn('if [[ "$SU" == true ]]; then', build)
        # su adds phh-su AND preinstalls the Harmony Updater (/system/app) via a second --add-manifest.
        self.assertIn('add=(--add-manifest scripts/gsi/phh-su/manifest.json --add-manifest "$WORK/updater/updater-add.json" --add-manifest "$WORK/bootanim/bootanim-add.json" --system-date-utc-plus "$SYS_PLUS")', build)
        # The su build stamps ro.system.build.date.utc to the actual build time so every re-roll is newer.
        self.assertIn("SYS_PLUS=$(( $(date -u +%s) - BASE ))", build)
        self.assertIn("scripts/gsi/updater-app/make-add-manifest.py", build)
        self.assertIn('"${excl[@]}" "${add[@]}" --partition-bytes', build)
        self.assertNotIn("repack-gsi.py", self.text)
        # Static checks: the EROFS image FITS the stock partition (<=, not ==), and compare confirms
        # it is identical to the base except the removals (and, on su, exactly the su additions).
        chk = self.step("build", "Static image checks (identical to the base except the removals)")["run"]
        self.assertIn('test "$(stat -c %s "$WORK/out/system.img")" -le "$PARTITION_BYTES"', chk)
        self.assertIn("make-erofs-system.py compare", chk)
        self.assertIn('"${excl[@]}" "${add[@]}" --expect-release 12 --expect-sdk 32', chk)
        self.assertIn("erofsfuse", chk)
        rec = self.step("build", "New recovery (released ExperienceTWRP, restyled by make-stock-style.sh)")["run"]
        self.assertIn("sha256sum -c -", rec)
        self.assertIn('bash scripts/twrp/make-stock-style.sh "$WORK/twrp/$TWRP_IMG" "$WORK/recovery.img"', rec)
        zp = self.step("build", "Build the TWRP zip (AOSP test key)")["run"]
        self.assertIn('--recovery-image "$WORK/recovery.img"', zp)
        self.assertIn("update-binary-pe-pure", zp)
        inst = self.step("build", "Check the installer inside the zip")["run"]
        self.assertIn("check-installer-pe-pure.sh", inst)
        self.assertIn("test_pe_pure.py", inst)

    def test_release_is_private_prerelease_and_beta_only(self):
        pub = self.step("release", "Publish the pre-release (never latest)")["run"]
        self.assertIn("release-notes.md assets true false", pub)      # pre-release, not latest
        self.assertIn("Personal build for the owner's Huawei Y9 2019 (JKM-LX2)", pub)
        self.assertIn("not boot-tested", pub)
        guard = self.step("release", "No other JKM-LX2 publish running (they rewrite the same manifests)")
        self.assertIn("require-idle-workflows.sh experience-ui-jkm-lx2.yml experience-ui-jkm-lx2-v2.yml", guard["run"])
        offer = self.step("release", "Offer it in the beta channel only (experience-ui-12-jkm-lx2.json and experience-ui-11-jkm-lx2.json)")
        run = offer["run"]
        self.assertEqual(offer["if"], "${{ inputs.beta_offer }}")
        self.assertIn("require-idle-workflows.sh experience-ui-jkm-lx2.yml experience-ui-jkm-lx2-v2.yml", run)
        self.assertIn("--channels beta", run)
        self.assertNotIn("--channels stable", run)
        self.assertNotIn("--boot-tested", run)
        self.assertIn("--base-manifest live/experience-ui-12-jkm-lx2.json", run)
        self.assertIn("--offer-on-android 11", run)
        self.assertIn("--base-manifest live/experience-ui-11-jkm-lx2.json", run)
        self.assertIn('publish-ota.sh experience-ui-12-jkm-lx2.json "$bn" "$tag" beta', run)
        self.assertIn('publish-ota.sh experience-ui-11-jkm-lx2.json "$bn" "$tag" beta', run)
        self.assertIn('--release-api "$api"', run)
        log = re.search(r'changelog="([^"]*)"', run).group(1)
        self.assertTrue(log.startswith("ERASES THE WHOLE PHONE: internal storage, apps and accounts. Back up first. "
                                       "The microSD card is not erased."), log[:100])
        self.assertIn("untested", log)
        self.assertIn("PixelPropsUtils", log)
        for generic in ("experience-ui-11-gsi.json", "experience-ui-12-gsi.json", "experience-ui-11-tv.json"):
            self.assertNotIn(generic, self.text)
        self.assertNotIn("--latest=true", self.text)
        self.assertNotIn("website", self.text.lower().replace("not on the website", ""))

    def test_pe_manifest_entries_follow_a_republish(self):
        # pixel-experience-jkm-lx2.json lists this zip too (stable and beta). A republish replaces
        # the zip under the same name, so those entries must get the new size and SHA-256, under
        # the concurrency group every writer of that manifest shares; nothing is added elsewhere.
        job = self.wf["jobs"]["pe-manifest"]
        self.assertEqual(job["needs"], "release")
        self.assertIn("inputs.publish", job["if"])
        self.assertNotIn("beta_offer", job["if"])
        self.assertEqual(job["concurrency"], {"group": "ota-pixel-experience-jkm-lx2", "cancel-in-progress": False})
        run = self.step("pe-manifest", "Rewrite this build's entries in pixel-experience-jkm-lx2.json (if it lists it)")["run"]
        self.assertIn('bash scripts/ci/pe-manifest-base.sh "$OTA_MANIFEST" live', run)
        self.assertIn('--base-manifest "live/$OTA_MANIFEST"', run)
        self.assertIn("scripts/rom/make-pe-manifest.py", run)
        code = "\n".join(l for l in run.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotIn("--boot-tested", code)
        self.assertNotIn("--allow-older", code)
        self.assertIn("another build changed", run)
        # The zip installs on the STOCK partition as EROFS (no repartition); the changelog says so.
        self.assertIn("stock JKM-LX2 system partition (2,508,193,792 bytes)", run)
        self.assertIn("no repartition is needed because the system is built as EROFS", run)
        up = self.step("pe-manifest", "Upload pixel-experience-jkm-lx2.json to the ota release and check it end to end")
        self.assertIn('publish-ota.sh "$OTA_MANIFEST" "$PE_BN" "$TAG"', up["run"])
        self.assertEqual(up["if"], "${{ env.PE_SKIP != '1' }}")

    def test_doc(self):
        with open(DOC) as f:
            doc = f.read()
        for want in ("ERASES THE WHOLE PHONE", "microSD card is not erased", "Not boot-tested", "PixelPropsUtils",
                     "2022-11-05", "userdebug", "format data", "wipe cache", "reboot system",
                     "Settings > System updates", "beta", "fastboot flash recovery_ramdisk", "public",
                     "remove-pe-pure.txt", "erecovery_ramdisk", "48 MiB"):
            self.assertIn(want, doc)


if __name__ == "__main__":
    unittest.main()

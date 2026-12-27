"""Tests for mobile/y9-cn-convert: the Chinese-firmware conversion kit for the Huawei Y9 2019.

The kit must only download (get-cn-firmware.sh) and only read the phone (y9-cn-backup.sh).
The backup script runs here against a fake adb that maps the phone's /dev/block and /sys to a
temporary folder, logs every phone command and refuses any command not on a read-only list, so
the tests check (against that fake adb) that no phone command writes.
"""
import hashlib
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KIT = os.path.join(ROOT, "mobile", "y9-cn-convert")
DOC = os.path.join(ROOT, "docs", "y9-cn-convert", "README.md")

P = r"[\w/*.-]+"
READ_ONLY_COMMANDS = [
    r"get-state",
    r"shell id -u",
    r"shell \[ -e %s/oeminfo \] && echo yes" % P,
    r"shell getprop ro\.product\.board; getprop ro\.board\.platform; getprop ro\.product\.device",
    r"shell getprop",
    r"shell ls (-1|-l) %s" % P,
    r"shell strings {0}/oeminfo 2>/dev/null \|\| cat {0}/oeminfo".format(P),
    r"shell cat /sys/class/power_supply/Battery/capacity 2>/dev/null \|\| cat /sys/class/power_supply/battery/capacity 2>/dev/null",
    r"shell cat /proc/partitions",
    r"shell cat /sys/block/mmcblk0/device/type",
    r"shell sha256sum %s" % P,
    r"exec-out dd if=%s bs=\d+( count=\d+)? 2>/dev/null" % P,
]
READ_ONLY = re.compile(r"\A(?:%s)\Z" % "|".join("(?:%s)" % c for c in READ_ONLY_COMMANDS))

# Fake adb: a phone in TWRP whose /dev/block and /sys live under $FAKE_ROOT. It logs every command
# and REFUSES (exit 99, nothing run) anything that is not on the read-only list above.
FAKE_ADB = r"""#!/usr/bin/env python3
import os, re, subprocess, sys
args = " ".join(sys.argv[1:])
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(args + "\n")
if not re.match(os.environ["FAKE_ALLOW"], args):
    sys.stderr.write("fake adb: refused: " + args + "\n")
    sys.exit(99)
if args == "get-state":
    print("recovery"); sys.exit(0)
cmd = args.split(" ", 1)[1]
if cmd == "id -u":
    print(0); sys.exit(0)
if cmd.startswith("getprop"):
    print("kirin710"); sys.exit(0)
root = os.environ["FAKE_ROOT"]
cmd = cmd.replace("/dev/block", root + "/dev/block").replace("/sys/", root + "/sys/")
sys.exit(subprocess.call(["sh", "-c", cmd]))
"""

PARTS = {"oeminfo": 65536, "nvme": 4096, "modemnvm_update": 8192, "xloader": 4096, "fastboot": 8192,
         "kernel": 16384, "recovery_ramdisk": 8192, "erecovery_ramdisk": 8192, "vbmeta": 4096,
         "userdata": 4096, "system": 4096}


class BackupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "phone")
        byname = os.path.join(self.root, "dev", "block", "by-name")
        os.makedirs(byname)
        for name, size in PARTS.items():
            with open(os.path.join(byname, name), "wb") as f:
                f.write(os.urandom(size))
        self.set_oeminfo(b"JKM-AL20\0" + b"\0" * 100 + b"all/cn\0")
        os.makedirs(os.path.join(self.root, "sys", "class", "power_supply", "Battery"))
        self.set_battery("80")
        os.makedirs(os.path.join(self.root, "sys", "block", "sda"))
        os.makedirs(os.path.join(self.root, "sys", "block", "mmcblk1"))
        with open(os.path.join(self.root, "dev", "block", "sda"), "wb") as f:
            f.write(os.urandom(2 << 20))
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        adb = os.path.join(self.bin, "adb")
        with open(adb, "w") as f:
            f.write(FAKE_ADB)
        os.chmod(adb, 0o755)
        self.log = os.path.join(self.tmp, "adb.log")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def set_oeminfo(self, data):
        p = os.path.join(self.root, "dev", "block", "by-name", "oeminfo")
        with open(p, "r+b") as f:
            f.write(data)

    def set_battery(self, v):
        with open(os.path.join(self.root, "sys", "class", "power_supply", "Battery", "capacity"), "w") as f:
            f.write(v + "\n")

    def snapshot(self):
        out = {}
        for d, _, files in os.walk(self.root):
            for n in files:
                p = os.path.join(d, n)
                with open(p, "rb") as f:
                    out[p] = f.read()
        return out

    def run_backup(self, out=None):
        out = out or os.path.join(self.tmp, "backup")
        self.before = self.snapshot()
        env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"],
                   FAKE_ROOT=self.root, FAKE_LOG=self.log, FAKE_ALLOW=READ_ONLY.pattern)
        p = subprocess.run(["bash", os.path.join(KIT, "y9-cn-backup.sh"), out], env=env,
                           capture_output=True, text=True, timeout=120)
        return p, out

    def phone_commands(self):
        with open(self.log) as f:
            return f.read().splitlines()

    def assert_read_only(self):
        self.assertEqual(self.snapshot(), self.before, "a phone partition changed")
        for line in self.phone_commands():
            self.assertRegex(line, READ_ONLY, "phone command not on the read-only list: " + line)

    def test_ready_phone_backup_complete(self):
        p, out = self.run_backup()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("ready for the conversion", p.stdout)
        for name in ("oeminfo", "nvme", "modemnvm_update", "xloader", "fastboot", "kernel",
                     "recovery_ramdisk", "erecovery_ramdisk", "vbmeta"):
            with open(os.path.join(out, name + ".img"), "rb") as f:
                with open(os.path.join(self.root, "dev", "block", "by-name", name), "rb") as g:
                    self.assertEqual(f.read(), g.read(), name)
        self.assertFalse(os.path.exists(os.path.join(out, "userdata.img")), "userdata must not be copied")
        self.assertFalse(os.path.exists(os.path.join(out, "system.img")), "system must not be copied")
        self.assertTrue(os.path.exists(os.path.join(out, "disk-sda-first1MiB.bin")))
        self.assertFalse(os.path.exists(os.path.join(out, "disk-mmcblk1-first1MiB.bin")), "microSD is not internal")
        r = subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=out, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assert_read_only()

    def test_global_oeminfo_not_ready(self):
        self.set_oeminfo(b"JKM-LX2\0\0" + b"\0" * 100 + b"hw/spcseas\0")
        p, _ = self.run_backup()
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("does not name JKM-AL20", p.stdout)
        self.assertIn("NOT READY", p.stdout)
        self.assert_read_only()

    def test_old_model_left_in_oeminfo_not_ready(self):
        self.set_oeminfo(b"JKM-AL20\0" + b"\0" * 50 + b"all/cn\0" + b"\0" * 50 + b"JKM-LX2\0")
        p, _ = self.run_backup()
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("also names another JKM model", p.stdout)
        self.assert_read_only()

    def test_old_vendor_country_left_not_ready(self):
        self.set_oeminfo(b"JKM-AL20\0" + b"\0" * 50 + b"all/cn\0" + b"\0" * 50 + b"hw/spcseas\0")
        p, _ = self.run_backup()
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("hw/... vendor/country", p.stdout)

    def test_missing_required_partition_is_an_error(self):
        os.remove(os.path.join(self.root, "dev", "block", "by-name", "nvme"))
        p, _ = self.run_backup()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("no nvme partition", p.stderr)

    def test_mmcblk0_only_when_internal(self):
        for kind, expect in (("SD", False), ("MMC", True)):
            d = os.path.join(self.root, "sys", "block", "mmcblk0", "device")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "type"), "w") as f:
                f.write(kind + "\n")
            with open(os.path.join(self.root, "dev", "block", "mmcblk0"), "wb") as f:
                f.write(os.urandom(1 << 20))
            out = os.path.join(self.tmp, "b-" + kind)
            p, _ = self.run_backup(out)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertEqual(os.path.exists(os.path.join(out, "disk-mmcblk0-first1MiB.bin")), expect, kind)
            self.assert_read_only()

    def test_folder_with_special_characters(self):
        out = os.path.join(self.tmp, "a#b[c] d")
        p, _ = self.run_backup(out)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        r = subprocess.run(["sha256sum", "--strict", "-c", "SHA256SUMS"], cwd=out, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_fake_adb_refuses_writes(self):
        env = dict(os.environ, FAKE_ROOT=self.root, FAKE_LOG=self.log, FAKE_ALLOW=READ_ONLY.pattern)
        for args in (["shell", "dd if=/dev/zero of=/dev/block/by-name/nvme"], ["reboot", "bootloader"],
                     ["shell", "mount -o remount,rw /"]):
            r = subprocess.run([os.path.join(self.bin, "adb")] + args, env=env, capture_output=True)
            self.assertEqual(r.returncode, 99, args)

    def test_low_battery_not_ready(self):
        self.set_battery("30")
        p, _ = self.run_backup()
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("battery below 50%", p.stdout)
        self.assert_read_only()

    def test_refuses_non_empty_folder(self):
        out = os.path.join(self.tmp, "full")
        os.makedirs(out)
        open(os.path.join(out, "x"), "w").close()
        p, _ = self.run_backup(out)
        self.assertEqual(p.returncode, 1)
        self.assertIn("not empty", p.stderr)


class DownloaderTest(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(KIT, name)) as f:
            return f.read()

    def test_lock_pins_three_official_packages(self):
        rows = [l.split("|") for l in self.read("firmware.lock").splitlines() if l and not l.startswith("#")]
        self.assertEqual([r[0] for r in rows], ["base", "cust", "preload"])
        for role, url, name, md5, size in rows:
            self.assertTrue(url.startswith("https://update.dbankcdn.com/") and url.endswith("/full/filelist.xml"), url)
            self.assertRegex(md5, r"^[0-9A-F]{32}$")
            self.assertTrue(size.isdigit())
        self.assertIn("update_full_cust_JKM-AL20_all_cn.zip", self.read("firmware.lock"))

    def test_downloader_only_downloads(self):
        s = self.read("get-cn-firmware.sh")
        self.assertNotIn("adb", s.replace("# It only downloads; it never talks to the phone.", ""))
        self.assertIn("no longer matches firmware.lock", s)
        self.assertIn("md5 does not match", s)

    def test_no_firmware_in_repo(self):
        for d, _, files in os.walk(KIT):
            for n in files:
                self.assertFalse(n.endswith((".zip", ".APP", ".img", ".bin")), n)
                self.assertLess(os.path.getsize(os.path.join(d, n)), 200_000, n)

    def test_scripts_executable(self):
        for n in ("get-cn-firmware.sh", "y9-cn-backup.sh"):
            self.assertTrue(os.stat(os.path.join(KIT, n)).st_mode & stat.S_IXUSR, n)


class DownloaderRunTest(unittest.TestCase):
    """Runs get-cn-firmware.sh against a fake update server made of file:// folders."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.kit = os.path.join(self.tmp, "kit")
        os.makedirs(self.kit)
        shutil.copy(os.path.join(KIT, "get-cn-firmware.sh"), self.kit)
        rows = []
        for role, name in (("base", "update_full_base.zip"), ("cust", "update_full_cust_JKM-AL20_all_cn.zip"),
                           ("preload", "update_full_preload_JKM-AL20_all_cn_R2.zip")):
            d = os.path.join(self.tmp, "srv", role, "full")
            os.makedirs(d)
            data = os.urandom(3000 + len(role))
            with open(os.path.join(d, name), "wb") as f:
                f.write(data)
            md5 = hashlib.md5(data).hexdigest().upper()
            with open(os.path.join(d, "filelist.xml"), "w") as f:
                f.write("<files>\n<file>\n<spath>%s</spath>\n<dpath>%s</dpath>\n<operation>c</operation>\n"
                        "<md5>%s</md5>\n<size>%d</size>\n</file>\n</files>\n" % (name, name, md5, len(data)))
            rows.append("%s|file://%s/filelist.xml|%s|%s|%d" % (role, d, name, md5, len(data)))
        self.rows = rows
        self.write_lock("\n".join(rows) + "\n")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write_lock(self, text):
        with open(os.path.join(self.kit, "firmware.lock"), "w", newline="") as f:
            f.write("# test lock\n" + text)

    def run_dl(self):
        out = os.path.join(self.tmp, "dl")
        p = subprocess.run(["bash", os.path.join(self.kit, "get-cn-firmware.sh"), out],
                           capture_output=True, text=True, timeout=120)
        return p, out

    def test_downloads_and_names(self):
        p, out = self.run_dl()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(sorted(os.listdir(out)),
                         ["FILES.txt", "update.zip", "update_all_hw.zip", "update_data_public.zip"])
        p, _ = self.run_dl()
        self.assertEqual(p.stdout.count("already downloaded and checked"), 3, p.stdout)

    def test_crlf_lock_and_no_final_newline(self):
        self.write_lock("\r\n".join(self.rows))
        p, out = self.run_dl()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(os.path.exists(os.path.join(out, "update_data_public.zip")))

    def test_changed_server_list_refused(self):
        bad = self.rows[1].rsplit("|", 2)
        self.rows[1] = bad[0] + "|" + "0" * 32 + "|" + bad[2]
        self.write_lock("\n".join(self.rows) + "\n")
        p, out = self.run_dl()
        self.assertEqual(p.returncode, 1)
        self.assertIn("no longer matches firmware.lock", p.stderr)
        self.assertFalse(os.path.exists(os.path.join(out, "update_all_hw.zip")))

    def test_corrupt_download_refused(self):
        name = self.rows[2].split("|")[2]
        path = os.path.join(self.tmp, "srv", "preload", "full", name)
        with open(path, "r+b") as f:
            f.write(b"X")
        p, out = self.run_dl()
        self.assertEqual(p.returncode, 1)
        self.assertIn("md5 does not match", p.stderr)
        self.assertFalse(os.path.exists(os.path.join(out, "update_data_public.zip")))

    def test_lock_must_have_three_rows(self):
        self.write_lock("\n".join(self.rows[:2]) + "\n")
        p, _ = self.run_dl()
        self.assertEqual(p.returncode, 1)
        self.assertIn("must list 3 packages", p.stderr)


class DocTest(unittest.TestCase):
    def setUp(self):
        with open(DOC) as f:
            self.doc = f.read()

    def test_warnings(self):
        for needle in ("erases everything", "partition table", "xloader", "Internet Recovery", "TWRP",
                       "no mobile signal", "not tested on a phone", "y9-cn-backup.sh", "get-cn-firmware.sh"):
            self.assertIn(needle, self.doc, needle)

    def test_no_claim_of_testing(self):
        doc = re.sub(r"(?i)\bnot tested on a phone", "", self.doc)
        self.assertNotRegex(doc, r"(?i)\btested on (my|a|the|your) (phone|Y9)")
        self.assertNotRegex(doc, r"(?i)\b(works|worked|safe) on (the|your|a) (phone|Y9)")


if __name__ == "__main__":
    unittest.main()

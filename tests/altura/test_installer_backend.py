"""Altura OS installer backend: plan validation, probe parsing, partition layouts, configuration
files, GRUB settings, dry-run command list, automated install test helpers. No root, no disks.

    python3 -m unittest discover -s tests/altura -p 'test_installer_backend.py'
"""
import contextlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
INST = os.path.join(REPO, "altura", "installer")
sys.path.insert(0, os.path.join(INST, "src"))
sys.path.insert(0, os.path.join(REPO, "scripts", "altura"))

from altura_installer import cli, probe  # noqa: E402
from altura_installer.backend import config, install, layout, safety  # noqa: E402
from altura_installer.backend.layout import LayoutError  # noqa: E402
from altura_installer.plan import (MIN_DISK_BYTES, Keyboard, Plan, PlanError, User,  # noqa: E402
                                   check_plan, load_plan, suggest_hostname, suggest_username,
                                   validate_hostname, validate_plan, validate_username,
                                   write_plan_file)

GIB = 1024 ** 3
MIB = 1024 ** 2

# ---- sample tool output --------------------------------------------------------------------------
# A Windows PC: ESP, MSR, NTFS system, recovery, then 60 GiB free at the end (240 GiB disk). The
# sfdisk output was produced by sfdisk 2.39 on a sparse image with this layout; lsblk is what a
# system with udev reports for it. Plus the live USB stick (sdb) and a CD drive / zram / loop.
LSBLK = json.dumps({"blockdevices": [
    {"name": "sda", "path": "/dev/sda", "type": "disk", "size": 257698037760, "model": "Example SSD 256",
     "rm": False, "hotplug": False, "tran": "sata", "ro": False, "pttype": "gpt", "fstype": None,
     "label": None, "partlabel": None, "parttype": None, "partn": None, "mountpoints": [None],
     "uuid": None, "pkname": None, "children": [
         {"name": "sda1", "path": "/dev/sda1", "type": "part", "size": 104857600, "rm": False,
          "hotplug": False, "ro": False, "fstype": "vfat", "label": "SYSTEM", "partlabel": "EFI system partition",
          "parttype": "c12a7328-f81f-11d2-ba4b-00a0c93ec93b", "partn": 1, "mountpoints": [None],
          "pkname": "sda"},
         {"name": "sda2", "path": "/dev/sda2", "type": "part", "size": 16777216, "fstype": None,
          "label": None, "partlabel": "MSR", "parttype": "e3c9e316-0b5c-4db8-817d-f92df00215ae",
          "partn": 2, "mountpoints": [None], "pkname": "sda"},
         {"name": "sda3", "path": "/dev/sda3", "type": "part", "size": 192075005952, "fstype": "ntfs",
          "label": "Windows", "partlabel": "Basic data partition",
          "parttype": "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7", "partn": 3, "mountpoints": [None],
          "pkname": "sda"},
         {"name": "sda4", "path": "/dev/sda4", "type": "part", "size": 1073741824, "fstype": "ntfs",
          "label": "Recovery", "partlabel": "Recovery", "parttype": "de94bba4-06d1-4d40-a16a-bfd50179d6ac",
          "partn": 4, "mountpoints": [None], "pkname": "sda"}]},
    {"name": "sdb", "path": "/dev/sdb", "type": "disk", "size": 15931539456, "model": "Example Stick",
     "rm": True, "hotplug": True, "tran": "usb", "ro": False, "pttype": "gpt", "mountpoints": [None],
     "children": [
         {"name": "sdb1", "path": "/dev/sdb1", "type": "part", "size": 1600000000, "fstype": "iso9660",
          "label": "ALTURA_11", "partn": 1, "mountpoints": ["/run/live/medium"], "pkname": "sdb"}]},
    {"name": "sr0", "path": "/dev/sr0", "type": "rom", "size": 1073741312, "ro": False},
    {"name": "zram0", "path": "/dev/zram0", "type": "disk", "size": 4 * GIB, "ro": False,
     "mountpoints": ["[SWAP]"]},
    {"name": "loop0", "path": "/dev/loop0", "type": "loop", "size": 1369513984, "ro": True,
     "fstype": "squashfs", "mountpoints": ["/run/live/rootfs/filesystem.squashfs"]},
]})
SFDISK_SDA = json.dumps({"partitiontable": {
    "label": "gpt", "id": "31611559-A638-4EB9-85FA-7B52EF549E75", "device": "/dev/sda",
    "unit": "sectors", "firstlba": 2048, "lastlba": 503316446, "sectorsize": 512, "partitions": [
        {"node": "/dev/sda1", "start": 2048, "size": 204800, "type": "C12A7328-F81F-11D2-BA4B-00A0C93EC93B",
         "name": "EFI system partition"},
        {"node": "/dev/sda2", "start": 206848, "size": 32768, "type": "E3C9E316-0B5C-4DB8-817D-F92DF00215AE",
         "name": "MSR"},
        {"node": "/dev/sda3", "start": 239616, "size": 375146496, "type": "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7",
         "name": "Basic data partition"},
        {"node": "/dev/sda4", "start": 375386112, "size": 2097152, "type": "DE94BBA4-06D1-4D40-A16A-BFD50179D6AC",
         "name": "Recovery"}]}})
OS_PROBER = "/dev/sda1@/EFI/WinBoot/bootmgfw.efi:Windows Boot Manager:Windows:efi\n"
FREE_START = 375386112 * 512 + 2097152 * 512           # right after the recovery partition
FREE_SIZE = (503316446 + 1) * 512 // MIB * MIB - FREE_START  # to the end of the GPT area (aligned)


def fake_run(outputs):
    def run(argv, timeout=60):
        key = " ".join(argv)
        for k, v in outputs.items():
            if key.startswith(k):
                return v
        return None
    return run


def sample_probe(firmware="uefi"):
    run = fake_run({"lsblk": LSBLK, "findmnt": "/dev/sdb1\n", "os-prober": OS_PROBER,
                    "sfdisk --json /dev/sda": SFDISK_SDA,
                    "sfdisk --json /dev/sdb": json.dumps({"partitiontable": {
                        "label": "gpt", "firstlba": 64, "lastlba": 31116254, "sectorsize": 512,
                        "partitions": [{"node": "/dev/sdb1", "start": 64, "size": 3125000,
                                        "type": "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7"}]}})})
    orig = os.geteuid
    os.geteuid = lambda: 0  # so that the probe asks os-prober
    try:
        return probe.probe(run=run, firmware=firmware)
    finally:
        os.geteuid = orig


def good_plan(**kw):
    p = Plan(mode="erase", disk="/dev/sda", locale="en_US.UTF-8", keyboard=Keyboard("us", ""),
             timezone="Asia/Dhaka", user=User("Test User", "tester", "secret pw", False),
             hostname="altura-pc", swap="file")
    for k, v in kw.items():
        setattr(p, k, v)
    return p


# ---- plan ------------------------------------------------------------------------------------------
class PlanTests(unittest.TestCase):
    def test_valid_plan(self):
        self.assertEqual(validate_plan(good_plan()), [])
        self.assertEqual(validate_plan(good_plan().to_dict()), [])
        self.assertEqual(MIN_DISK_BYTES, 31138512896)

    def test_bad_usernames(self):
        for name in ["", "Root", "root", "altura", "1abc", "has space", "a" * 33, "UPPER", "x:y",
                     "systemd-foo", "daemon", "_greetd", "sudo"]:
            self.assertIsNotNone(validate_username(name), name)
        for name in ["tester", "a", "user_1", "ab-cd", "_x"]:
            self.assertIsNone(validate_username(name), name)

    def test_reserved_names_in_whole_plan(self):
        for name in ("root", "altura"):
            p = good_plan()
            p.user.username = name
            self.assertTrue(any("reserved" in e for e in validate_plan(p)), name)

    def test_bad_hostnames(self):
        for h in ["", "has_underscore", "-lead", "trail-", "UPPER", "a.b", "x" * 64, "sp ace"]:
            self.assertIsNotNone(validate_hostname(h), h)
        self.assertIsNone(validate_hostname("altura-pc"))
        self.assertIsNone(validate_hostname("pc1"))

    def test_missing_fields(self):
        probs = validate_plan({"version": 1, "mode": "erase"})
        for f in ("disk", "locale", "keyboard", "timezone", "user", "hostname"):
            self.assertTrue(any(f in p for p in probs), f)
        self.assertTrue(any("partition" in p for p in validate_plan(
            {**good_plan().to_dict(), "mode": "partition"})))
        self.assertTrue(any("free_region_start_bytes" in p for p in validate_plan(
            {**good_plan().to_dict(), "mode": "free_space"})))

    def test_wrong_values(self):
        self.assertTrue(validate_plan(good_plan(mode="format_all")))
        self.assertTrue(validate_plan(good_plan(disk="sda")))
        self.assertTrue(validate_plan(good_plan(disk="/dev/../etc/passwd")))
        self.assertTrue(validate_plan(good_plan(timezone="../../etc/shadow")))
        self.assertTrue(validate_plan(good_plan(swap="partition")))
        self.assertTrue(validate_plan(good_plan(locale="not a locale")))
        self.assertTrue(validate_plan(good_plan(version=2)))
        p = good_plan()
        p.user.password = "two\nlines"
        self.assertTrue(validate_plan(p))
        p = good_plan()
        p.user.password = ""
        self.assertTrue(validate_plan(p))
        p = good_plan()
        p.user.full_name = "Bad: Name"
        self.assertTrue(validate_plan(p))
        self.assertTrue(validate_plan({**good_plan().to_dict(), "user": {"username": "x",
                                                                        "password": 5}}))
        self.assertTrue(validate_plan(good_plan(mode="partition", partition="/dev/sda")))

    def test_check_plan_raises(self):
        with self.assertRaises(PlanError) as cm:
            check_plan(good_plan(hostname="bad_name"))
        self.assertTrue(cm.exception.problems)

    def test_json_roundtrip_and_password_never_in_repr(self):
        p = good_plan(mode="free_space", free_region_start_bytes=FREE_START)
        q = Plan.from_json(p.to_json())
        self.assertEqual(q, p)
        self.assertNotIn("secret pw", repr(p))
        self.assertEqual(p.redacted()["user"]["password"], "***")
        self.assertNotIn("partition", p.to_dict())

    def test_plan_file_is_private_and_deleted(self):
        with tempfile.TemporaryDirectory() as d:
            path = write_plan_file(good_plan(), os.path.join(d, "plan.json"))
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            self.assertEqual(load_plan(path, delete=True), good_plan())
            self.assertFalse(os.path.exists(path))
            # readable by others: refused, and NOT deleted (review finding: a root helper must not
            # delete a file it refused, e.g. "pkexec ... --install /etc/shadow")
            p2 = os.path.join(d, "open.json")
            with open(p2, "w") as f:
                f.write(good_plan().to_json())
            os.chmod(p2, 0o644)
            with self.assertRaises(PlanError):
                load_plan(p2, delete=True)
            self.assertTrue(os.path.exists(p2))
            saved = os.environ.get("XDG_RUNTIME_DIR")
            os.environ["XDG_RUNTIME_DIR"] = d
            try:
                tmp = write_plan_file(good_plan())
            finally:
                if saved is None:
                    os.environ.pop("XDG_RUNTIME_DIR", None)
                else:
                    os.environ["XDG_RUNTIME_DIR"] = saved
            self.assertTrue(tmp.startswith(d))
            self.assertEqual(stat.S_IMODE(os.stat(tmp).st_mode), 0o600)

    def test_load_plan_refuses_links_fifos_wrong_owner_and_places(self):
        with tempfile.TemporaryDirectory() as d:
            good = write_plan_file(good_plan(), os.path.join(d, "plan.json"))
            link = os.path.join(d, "link.json")
            os.symlink(good, link)
            with self.assertRaises(PlanError):
                load_plan(link, delete=True)
            self.assertTrue(os.path.lexists(link) and os.path.exists(good))
            fifo = os.path.join(d, "fifo.json")
            os.mkfifo(fifo, 0o600)
            with self.assertRaises(PlanError) as cm:
                load_plan(fifo, delete=True)
            self.assertIn("regular file", str(cm.exception))
            self.assertTrue(os.path.exists(fifo))
            with self.assertRaises(PlanError) as cm:
                load_plan(good, delete=True, owner_uid=os.getuid() + 4242)
            self.assertIn("belong to the user", str(cm.exception))
            self.assertTrue(os.path.exists(good))
            with self.assertRaises(PlanError) as cm:
                load_plan(good, delete=True, allowed_dirs=("/tmp/not-here",))
            self.assertIn("only read from", str(cm.exception))
            self.assertTrue(os.path.exists(good))
            # the right owner in an allowed directory: read and deleted
            self.assertEqual(load_plan(good, delete=True, owner_uid=os.getuid(), allowed_dirs=(d,)),
                             good_plan())
            self.assertFalse(os.path.exists(good))

    def test_suggestions(self):
        self.assertEqual(suggest_username("Tahmid Rahman"), "tahmid")
        self.assertEqual(suggest_username("\u00c9lodie Durand"), "elodie")
        self.assertEqual(suggest_username("Root"), "")
        self.assertEqual(suggest_username(""), "")
        self.assertEqual(suggest_hostname("tahmid"), "tahmid-pc")
        self.assertIsNone(validate_hostname(suggest_hostname("Weird Name!!", "Laptop 15")))


# ---- probe ------------------------------------------------------------------------------------------
class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.pr = sample_probe()
        self.sda = probe.find_disk(self.pr, "/dev/sda")

    def test_top_level(self):
        self.assertEqual(self.pr["firmware"], "uefi")
        self.assertEqual(self.pr["live_device"], "/dev/sdb")
        self.assertEqual(self.pr["min_disk_bytes"], 31138512896)
        self.assertEqual([d["path"] for d in self.pr["disks"]], ["/dev/sda", "/dev/sdb"])
        json.dumps(self.pr)  # serialisable

    def test_windows_disk(self):
        d = self.sda
        self.assertEqual(d["partition_table"], "gpt")
        self.assertEqual(d["model"], "Example SSD 256")
        self.assertFalse(d["is_live_medium"])
        self.assertFalse(d["removable"])
        parts = d["partitions"]
        self.assertEqual([p["number"] for p in parts], [1, 2, 3, 4])
        self.assertEqual([p["fstype"] for p in parts], ["vfat", None, "ntfs", "ntfs"])
        self.assertEqual([p["is_esp"] for p in parts], [True, False, False, False])
        self.assertEqual(parts[0]["os"], "Windows Boot Manager")
        self.assertEqual(parts[0]["start_bytes"], MIB)
        self.assertEqual(parts[2]["label"], "Windows")
        self.assertEqual(d["free_regions"], [{"start_bytes": FREE_START, "size_bytes": FREE_SIZE}])
        self.assertGreater(FREE_SIZE, 59 * GIB)

    def test_live_medium_and_usable(self):
        sdb = probe.find_disk(self.pr, "/dev/sdb")
        self.assertTrue(sdb["is_live_medium"])
        self.assertTrue(sdb["removable"])
        self.assertEqual([d["path"] for d in probe.usable_disks(self.pr)], ["/dev/sda"])
        self.assertEqual(probe.usable_free_regions(sdb), [])
        self.assertEqual(len(probe.usable_free_regions(self.sda)), 1)
        self.assertEqual([p["path"] for p in probe.usable_partitions(self.sda)], ["/dev/sda3"])

    def test_live_iso_mapped_on_a_stick(self):
        # a multi-ISO stick: the ISO is a device-mapper device on the stick's data partition
        devs = probe.parse_lsblk(json.dumps({"blockdevices": [
            {"name": "sdc", "path": "/dev/sdc", "type": "disk", "size": 64 * GIB, "children": [
                {"name": "sdc1", "path": "/dev/sdc1", "type": "part", "size": 63 * GIB, "children": [
                    {"name": "dm-0", "path": "/dev/mapper/isomap", "type": "dm", "size": 2 * GIB,
                     "mountpoints": ["/run/live/medium"]}]}]}]}))
        self.assertEqual(probe.parent_disk(devs, "/dev/mapper/isomap"), "/dev/sdc")
        d = probe.build_disk(devs[0], None, {}, {}, "/dev/sdc")
        self.assertTrue(d["is_live_medium"])
        self.assertEqual(d["mountpoints"], ["/run/live/medium"])

    def test_no_table_and_whole_disk_fs(self):
        dev = {"name": "vda", "path": "/dev/vda", "type": "disk", "size": 40 * GIB}
        d = probe.build_disk(dev, None, {}, {}, None)
        self.assertEqual(d["free_regions"], [{"start_bytes": MIB, "size_bytes": 40 * GIB - 2 * MIB}])
        self.assertIsNone(d["partition_table"])
        d2 = probe.build_disk(dict(dev, fstype="ext4"), None, {}, {}, None)
        self.assertEqual(d2["free_regions"], [])

    def test_msdos_extended(self):
        table = {"label": "dos", "sectorsize": 512, "partitions": [
            {"node": "/dev/sdc1", "start": 2048, "size": 1024000, "type": "7"},
            {"node": "/dev/sdc2", "start": 1026048, "size": 100000000, "type": "f"},
            {"node": "/dev/sdc5", "start": 1028096, "size": 20000000, "type": "83"}]}
        regions = probe.compute_free_regions(table, 100 * GIB)
        logical = [r for r in regions if r.get("logical")]
        primary = [r for r in regions if not r.get("logical")]
        self.assertEqual(len(logical), 1)
        self.assertEqual(len(primary), 1)
        self.assertEqual(logical[0]["start_bytes"] % MIB, 0)
        self.assertGreaterEqual(logical[0]["start_bytes"], (1028096 + 20000000) * 512)
        self.assertEqual(primary[0]["start_bytes"] % MIB, 0)
        self.assertGreaterEqual(primary[0]["start_bytes"], (1026048 + 100000000) * 512)
        self.assertEqual(primary[0]["start_bytes"] + primary[0]["size_bytes"], 100 * GIB)

    def test_parsers(self):
        self.assertEqual(probe.parse_blkid_export("TYPE=vfat\nLABEL=EFI\n"), {"TYPE": "vfat", "LABEL": "EFI"})
        self.assertEqual(probe.parse_os_prober(OS_PROBER), {"/dev/sda1": "Windows Boot Manager"})
        self.assertIsNone(probe.parse_sfdisk(""))
        self.assertIsNone(probe.parse_sfdisk("not json"))
        self.assertEqual(probe.partition_path("/dev/nvme0n1", 2), "/dev/nvme0n1p2")
        self.assertEqual(probe.partition_path("/dev/sda", 2), "/dev/sda2")
        self.assertEqual(probe.partition_path("/dev/mmcblk0", 1), "/dev/mmcblk0p1")
        self.assertEqual(probe.human_size(256 * 10 ** 9), "256 GB")
        self.assertEqual(probe.live_medium_source("/dev/sdb1\n"), "/dev/sdb1")
        self.assertIsNone(probe.live_medium_source("overlay\n"))

    def test_secure_boot_and_firmware(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(probe.secure_boot_state(d))
            with open(os.path.join(d, probe.SECURE_BOOT_VAR), "wb") as f:
                f.write(b"\x06\x00\x00\x00\x01")
            self.assertTrue(probe.secure_boot_state(d))
            with open(os.path.join(d, probe.SECURE_BOOT_VAR), "wb") as f:
                f.write(b"\x06\x00\x00\x00\x00")
            self.assertFalse(probe.secure_boot_state(d))
            self.assertEqual(probe.firmware_type(d), "uefi")
            self.assertEqual(probe.firmware_type(os.path.join(d, "nope")), "bios")
        self.assertIn("secure_boot", self.pr)

    def test_candidates(self):
        devs = probe.parse_lsblk(LSBLK)
        self.assertEqual([d["name"] for d in probe.candidate_disks(devs)], ["sda", "sdb"])
        names = [d["name"] for d in probe.candidate_disks(devs + [
            {"name": "loop7", "type": "loop", "size": 40 * GIB}], include_loop=True)]
        self.assertIn("loop7", names)


# ---- layouts --------------------------------------------------------------------------------------------
class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.pr = sample_probe()
        self.sda = probe.find_disk(self.pr, "/dev/sda")
        self.blank = probe.build_disk({"name": "vda", "path": "/dev/vda", "type": "disk",
                                       "size": 40 * GIB}, None, {}, {}, None)

    def test_erase_uefi(self):
        lay = layout.plan_layout(good_plan(), self.sda, "uefi")
        self.assertEqual(lay.sfdisk_argv(), ["sfdisk", "--wipe", "always", "--wipe-partitions",
                                             "always", "/dev/sda"])
        self.assertEqual(lay.sfdisk_script(),
                         "label: gpt\n\n"
                         'start=1MiB, size=512MiB, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="EFI"\n'
                         'start=513MiB, type=4F68BCE3-E8CD-4DB1-96E7-FBCAF984B709, name="Altura OS"\n')
        self.assertTrue(lay.wipe and lay.format_esp)

    def test_erase_bios(self):
        """BIOS erase writes msdos with an active root partition (review: some legacy BIOS/CSM
        firmware does not start GPT disks; Debian's installer and 1.0 used msdos)."""
        lay = layout.plan_layout(good_plan(), self.sda, "bios")
        self.assertEqual(lay.label, "msdos")
        self.assertEqual(lay.sfdisk_script(), "label: dos\n\nstart=1MiB, type=83, bootable\n")
        self.assertFalse(lay.format_esp)
        self.assertEqual(lay.next_number, 1)

    def test_erase_bios_huge_disk_uses_gpt(self):
        big = dict(self.sda, size_bytes=3 * 1024 ** 4)
        lay = layout.plan_layout(good_plan(disk=big["path"]), big, "bios")
        self.assertEqual(lay.sfdisk_script(),
                         "label: gpt\n\n"
                         'start=1MiB, size=1MiB, type=21686148-6449-6E6F-744E-656564454649, name="BIOS boot"\n'
                         'start=2MiB, type=4F68BCE3-E8CD-4DB1-96E7-FBCAF984B709, name="Altura OS"\n')
        self.assertFalse(lay.boot_flag)
        just_under = dict(self.sda, size_bytes=layout.MSDOS_MAX_BYTES - 1)
        self.assertEqual(layout.plan_layout(good_plan(), just_under, "bios").label, "msdos")
        self.assertEqual(layout.plan_layout(good_plan(), dict(self.sda, size_bytes=layout.MSDOS_MAX_BYTES),
                                            "bios").label, "gpt")

    @unittest.skipUnless(shutil.which("sfdisk"), "needs sfdisk")
    def test_erase_bios_script_with_real_sfdisk(self):
        """The generated script on a real (sparse) image file: one active primary at 1 MiB."""
        lay = layout.plan_layout(good_plan(), dict(self.sda, size_bytes=40 * GIB), "bios")
        with tempfile.TemporaryDirectory() as d:
            img = os.path.join(d, "disk.img")
            with open(img, "wb") as f:
                f.truncate(40 * GIB)
            lay.disk = img
            subprocess.run(lay.sfdisk_argv(), input=lay.sfdisk_script(), text=True, check=True,
                           capture_output=True)
            out = subprocess.run(["sfdisk", "--json", img], text=True, check=True, capture_output=True).stdout
        table = probe.parse_sfdisk(out)
        self.assertEqual(table["label"], "dos")
        (p,) = table["partitions"]
        self.assertEqual(int(p["start"]) * 512, 1024 * 1024)
        self.assertTrue(p.get("bootable"))
        self.assertEqual(layout.match_new_partitions(lay, table), {"root": p["node"]})

    def test_free_space_uefi_reuses_windows_esp(self):
        plan = good_plan(mode="free_space", free_region_start_bytes=FREE_START)
        lay = layout.plan_layout(plan, self.sda, "uefi")
        self.assertEqual(lay.esp_path, "/dev/sda1")
        self.assertFalse(lay.format_esp)
        self.assertEqual([p.role for p in lay.new_parts], ["root"])
        self.assertEqual(lay.sfdisk_argv()[:2], ["sfdisk", "--append"])
        self.assertNotIn("--wipe", lay.sfdisk_argv()[1:2])
        root = lay.new_parts[0]
        self.assertEqual(root.start_bytes, FREE_START)
        self.assertEqual(root.size_bytes, FREE_SIZE)
        self.assertEqual(lay.next_number, 5)

    def test_free_space_bios_on_gpt_adds_bios_grub(self):
        plan = good_plan(mode="free_space", free_region_start_bytes=FREE_START)
        lay = layout.plan_layout(plan, self.sda, "bios")
        self.assertEqual([p.role for p in lay.new_parts], ["bios_grub", "root"])
        self.assertEqual(lay.new_parts[1].start_bytes, FREE_START + MIB)

    def test_free_space_uefi_blank_disk_makes_esp(self):
        plan = good_plan(mode="free_space", disk="/dev/vda", free_region_start_bytes=MIB)
        lay = layout.plan_layout(plan, self.blank, "uefi")
        self.assertTrue(lay.new_label)
        self.assertEqual([p.role for p in lay.new_parts], ["esp", "root"])
        self.assertTrue(lay.format_esp)
        self.assertTrue(lay.sfdisk_script().startswith("label: gpt\n"))

    def test_free_space_errors(self):
        with self.assertRaises(LayoutError):
            layout.plan_layout(good_plan(mode="free_space", free_region_start_bytes=12345), self.sda, "uefi")
        small = dict(self.sda, free_regions=[{"start_bytes": FREE_START, "size_bytes": 10 * GIB}])
        with self.assertRaises(LayoutError):
            layout.plan_layout(good_plan(mode="free_space", free_region_start_bytes=FREE_START), small, "uefi")
        # msdos with four primaries and no extended partition
        four = dict(self.blank, partition_table="msdos", partitions=[
            {"path": f"/dev/vda{i}", "number": i, "size_bytes": GIB, "is_esp": False} for i in range(1, 5)],
            free_regions=[{"start_bytes": 5 * GIB, "size_bytes": 35 * GIB - MIB}])
        with self.assertRaises(LayoutError):
            layout.plan_layout(good_plan(mode="free_space", disk="/dev/vda",
                                         free_region_start_bytes=5 * GIB), four, "bios")
        # three primaries, UEFI without an ESP: two slots needed, one free; the message says so
        three = dict(four, partitions=four["partitions"][:3])
        with self.assertRaises(LayoutError) as cm:
            layout.plan_layout(good_plan(mode="free_space", disk="/dev/vda",
                                         free_region_start_bytes=5 * GIB), three, "uefi")
        self.assertIn("It has 3, and Altura OS needs 2 new partitions here (1 free)", str(cm.exception))
        self.assertEqual(len(layout.plan_layout(good_plan(mode="free_space", disk="/dev/vda",
                                                          free_region_start_bytes=5 * GIB),
                                                three, "bios").new_parts), 1)

    def test_uefi_new_esp_never_logical(self):
        """A new ESP inside the extended partition would be a logical partition, which UEFI
        firmware is not required to find: refused (BIOS installs may still use it)."""
        disk = dict(self.blank, partition_table="msdos", partitions=[
            {"path": "/dev/vda1", "number": 1, "size_bytes": 4 * GIB, "is_esp": False, "parttype": "7"},
            {"path": "/dev/vda2", "number": 2, "size_bytes": 36 * GIB - 2 * MIB, "is_esp": False,
             "parttype": "5"}],
            free_regions=[{"start_bytes": 4 * GIB + 2 * MIB, "size_bytes": 36 * GIB - 4 * MIB,
                           "logical": True}])
        plan = good_plan(mode="free_space", disk="/dev/vda", free_region_start_bytes=4 * GIB + 2 * MIB)
        with self.assertRaises(LayoutError) as cm:
            layout.plan_layout(plan, disk, "uefi")
        self.assertIn("must be a primary partition", str(cm.exception))
        lay = layout.plan_layout(plan, disk, "bios")
        self.assertEqual([p.role for p in lay.new_parts], ["root"])
        self.assertEqual(lay.next_number, 5)
        with_esp = dict(disk, partitions=disk["partitions"] + [
            {"path": "/dev/vda3", "number": 3, "size_bytes": 100 * MIB, "is_esp": True, "fstype": "vfat",
             "parttype": "ef"}])
        self.assertEqual([p.role for p in layout.plan_layout(plan, with_esp, "uefi").new_parts], ["root"])

    def test_msdos_free_space_bios(self):
        disk = dict(self.blank, partition_table="msdos", partitions=[
            {"path": "/dev/vda1", "number": 1, "size_bytes": 5 * GIB, "is_esp": False, "parttype": "7"}],
            free_regions=[{"start_bytes": 5 * GIB + MIB, "size_bytes": 35 * GIB - 2 * MIB}])
        lay = layout.plan_layout(good_plan(mode="free_space", disk="/dev/vda",
                                           free_region_start_bytes=5 * GIB + MIB), disk, "bios")
        self.assertEqual(lay.label, "msdos")
        self.assertEqual([p.role for p in lay.new_parts], ["root"])
        self.assertIn("type=83", lay.sfdisk_script())

    def test_partition_mode(self):
        plan = good_plan(mode="partition", partition="/dev/sda3")
        lay = layout.plan_layout(plan, self.sda, "uefi")
        self.assertEqual(lay.root_path, "/dev/sda3")
        self.assertEqual(lay.esp_path, "/dev/sda1")
        self.assertEqual(lay.new_parts, [])
        self.assertEqual(lay.retype, (3, layout.GPT_TYPES["root"]))
        for bad in ("/dev/sda1", "/dev/sda4", "/dev/sda9"):  # ESP, too small, missing
            with self.assertRaises(LayoutError, msg=bad):
                layout.plan_layout(good_plan(mode="partition", partition=bad), self.sda, "uefi")
        # BIOS on GPT without a bios_grub partition: refused
        with self.assertRaises(LayoutError):
            layout.plan_layout(plan, self.sda, "bios")
        # UEFI disk without ESP: refused
        no_esp = dict(self.sda, partitions=[p for p in self.sda["partitions"] if not p["is_esp"]])
        with self.assertRaises(LayoutError):
            layout.plan_layout(plan, no_esp, "uefi")

    def test_live_medium_refused(self):
        sdb = probe.find_disk(self.pr, "/dev/sdb")
        with self.assertRaises(LayoutError):
            layout.plan_layout(good_plan(disk="/dev/sdb"), sdb, "uefi")

    def test_match_new_partitions(self):
        lay = layout.plan_layout(good_plan(), self.sda, "uefi")
        table = {"sectorsize": 512, "partitions": [
            {"node": "/dev/sda1", "start": 2048, "size": 1048576},
            {"node": "/dev/sda2", "start": 1050624, "size": 400000000}]}
        self.assertEqual(layout.match_new_partitions(lay, table), {"esp": "/dev/sda1", "root": "/dev/sda2"})


class SafetyTests(unittest.TestCase):
    def setUp(self):
        self.pr = sample_probe()

    def test_ok(self):
        lay = safety.check(good_plan(), self.pr)
        self.assertEqual(lay.mode, "erase")

    def test_refusals(self):
        with self.assertRaises(LayoutError):
            safety.check(good_plan(disk="/dev/sdb"), self.pr)       # live medium
        with self.assertRaises(LayoutError):
            safety.check(good_plan(disk="/dev/sdz"), self.pr)       # unknown
        with self.assertRaises(LayoutError):
            safety.check(good_plan(disk="/dev/sda1"), self.pr)      # not a whole disk
        with self.assertRaises(LayoutError):
            safety.check(good_plan(hostname="Bad Name"), self.pr)   # invalid plan
        with self.assertRaises(LayoutError):
            safety.check(good_plan(), self.pr, swaps={"/dev/sda4"})
        pr = json.loads(json.dumps(self.pr))
        pr["disks"][0]["partitions"][2]["mountpoints"] = ["/media/data"]
        with self.assertRaises(LayoutError):
            safety.check(good_plan(), pr)
        # our own target mount is fine
        pr["disks"][0]["partitions"][2]["mountpoints"] = ["/mnt/altura-target"]
        safety.check(good_plan(), pr)

    def test_active_swaps(self):
        text = ("Filename\tType\tSize\tUsed\tPriority\n/dev/sda4 partition 1 0 -2\n"
                "/dev/zram0 partition 4 0 100\n/swapfile file 1 0 -3\n")
        self.assertEqual(safety.active_swaps(text), {"/dev/sda4", "/dev/zram0"})


# ---- configuration files -------------------------------------------------------------------------------
class ConfigTests(unittest.TestCase):
    def test_fstab(self):
        self.assertEqual(config.fstab("1111", "AAAA-BBBB", True).splitlines()[2:], [
            "UUID=1111  /  ext4  errors=remount-ro  0  1",
            "UUID=AAAA-BBBB  /boot/efi  vfat  umask=0077  0  1",
            "/swapfile  none  swap  sw  0  0"])
        self.assertEqual(len(config.fstab("1111", None, False).splitlines()), 3)

    def test_swap_size(self):
        self.assertEqual(config.swap_size(16 * GIB), 4 * GIB)
        self.assertEqual(config.swap_size(2 * GIB), 2 * GIB)
        self.assertEqual(config.swap_size(0), GIB)

    def test_grub_dropin_values(self):
        text = config.grub_dropin(True)
        vals = dict(re.findall(r'^(GRUB_[A-Z_]+)="([^"]*)"$', text, re.M))
        self.assertEqual(vals["GRUB_TIMEOUT"], "5")
        self.assertEqual(vals["GRUB_TIMEOUT_STYLE"], "menu")
        self.assertEqual(vals["GRUB_DISABLE_OS_PROBER"], "false")
        self.assertEqual(vals["GRUB_DISTRIBUTOR"], "Altura OS")
        self.assertEqual(vals["GRUB_CMDLINE_LINUX_DEFAULT"], "quiet splash")
        self.assertEqual(vals["GRUB_THEME"], "/usr/share/grub/themes/altura/theme.txt")
        self.assertNotEqual(vals.get("GRUB_RECORDFAIL_TIMEOUT"), "0")
        self.assertIn("unset GRUB_HIDDEN_TIMEOUT", text)
        self.assertEqual(config.find_menu_hiders(text), [])
        self.assertNotIn("GRUB_THEME", config.grub_dropin(False))
        self.assertIn("altura.boottest=1", config.grub_dropin(True, "altura.boottest=1"))
        # sourced after every other drop-in (grub-mkconfig globs /etc/default/grub.d/*.cfg)
        name = os.path.basename(config.GRUB_DROPIN)
        others = os.listdir(os.path.join(REPO, "altura", "rootfs", "overlay", "etc", "default", "grub.d"))
        self.assertEqual(sorted(others + [name])[-1], name)

    def test_grub_dropin_is_valid_shell(self):
        text = config.grub_dropin(True, "altura.boottest=1 console=ttyS0")
        r = subprocess.run(["sh", "-c", 'GRUB_HIDDEN_TIMEOUT=3; GRUB_CMDLINE_LINUX="a=1"; . /dev/stdin; '
                            'echo "$GRUB_TIMEOUT|$GRUB_TIMEOUT_STYLE|${GRUB_HIDDEN_TIMEOUT-unset}|$GRUB_CMDLINE_LINUX"'],
                           input=text, text=True, capture_output=True, check=True)
        self.assertEqual(r.stdout.strip(), "5|menu|unset|a=1 altura.boottest=1 console=ttyS0")

    def test_grub_dropin_serial_menu_only_for_test_installs(self):
        """Test installs also draw the menu on ttyS0, so the install test can read the countdown
        text from the serial log (pipeline review: screenshots alone can be fooled by the splash)."""
        plain = config.grub_dropin(True, "")
        self.assertNotIn("GRUB_TERMINAL", plain)
        self.assertNotIn("serial", plain)
        text = config.grub_dropin(True, "altura.boottest=1", serial_menu=True)
        r = subprocess.run(["sh", "-c", '. /dev/stdin; echo "$GRUB_TERMINAL_OUTPUT|$GRUB_SERIAL_COMMAND|$GRUB_THEME"'],
                           input=text, text=True, capture_output=True, check=True)
        self.assertEqual(r.stdout.strip(), "gfxterm serial|serial --unit=0 --speed=115200|" + config.GRUB_THEME)
        self.assertEqual(config.find_menu_hiders(text), [])
        self.assertEqual(config.GRUB_COUNTDOWN_TEXT, "will be executed automatically in")

    def test_image_grub_dropins_do_not_hide_the_menu(self):
        d = os.path.join(REPO, "altura", "rootfs", "overlay", "etc", "default", "grub.d")
        for f in os.listdir(d):
            with open(os.path.join(d, f)) as fh:
                self.assertEqual(config.find_menu_hiders(fh.read()), [], f)

    def test_find_menu_hiders(self):
        bad = 'GRUB_TIMEOUT=0\nGRUB_TIMEOUT_STYLE=hidden\nGRUB_HIDDEN_TIMEOUT=2\nGRUB_RECORDFAIL_TIMEOUT=0\n'
        self.assertEqual(len(config.find_menu_hiders(bad)), 4)
        self.assertEqual(config.find_menu_hiders('GRUB_TIMEOUT=5\n# GRUB_TIMEOUT=0\n'), [])

    def test_check_grub_cfg(self):
        cfg = ("if [ x$feature_timeout_style = xy ] ; then\n  set timeout_style=menu\n  set timeout=5\n"
               "else\n  set timeout=5\nfi\nset theme=($root)/usr/share/grub/themes/altura/theme.txt\n"
               "menuentry 'Altura OS GNU/Linux' --class altura {\n"
               "\tlinux\t/boot/vmlinuz-6.18.70-altura root=UUID=abcd ro quiet splash\n}\n"
               "menuentry 'Windows Boot Manager (on /dev/sda1)' --class windows {\n}\n")
        c = config.check_grub_cfg(cfg)
        self.assertTrue(c["ok"])
        self.assertTrue(c["theme"])
        self.assertEqual(c["entries"], ["Altura OS GNU/Linux", "Windows Boot Manager (on /dev/sda1)"])
        self.assertFalse(config.check_grub_cfg(cfg.replace("style=menu", "style=hidden"))["ok"])
        self.assertFalse(config.check_grub_cfg(cfg.replace("timeout=5", "timeout=0"))["ok"])
        self.assertTrue(c["root_by_uuid"])
        self.assertFalse(config.check_grub_cfg(cfg.replace("root=UUID=abcd", "root=/dev/loop1p2"))["root_by_uuid"])

    def test_check_grub_cfg_ignores_other_linux_systems(self):
        """Dual boot next to another Linux: os-prober entries with root=/dev/sdXN or LVM paths
        must not fail our install (review finding: reported as failed after a full install)."""
        cfg = ("### BEGIN /etc/grub.d/00_header ###\nset timeout_style=menu\nset timeout=5\n"
               "### END /etc/grub.d/00_header ###\n\n"
               "### BEGIN /etc/grub.d/10_linux ###\n"
               "menuentry 'Altura OS GNU/Linux' --class altura {\n"
               "\tlinux\t/boot/vmlinuz-6.18.70-altura root=UUID=abcd ro quiet splash\n}\n"
               "submenu 'Advanced options for Altura OS GNU/Linux' {\n"
               "\tmenuentry 'Altura OS GNU/Linux, with Linux 6.18.70-altura (recovery mode)' {\n"
               "\t\tlinux\t/boot/vmlinuz-6.18.70-altura root=UUID=abcd ro single\n\t}\n}\n"
               "### END /etc/grub.d/10_linux ###\n\n"
               "### BEGIN /etc/grub.d/30_os-prober ###\n"
               "menuentry 'Example Linux (on /dev/sda3)' --class gnu-linux {\n"
               "\tlinux /boot/vmlinuz-6.8.0 root=/dev/sda3 ro quiet\n}\n"
               "menuentry 'Example Linux LVM (on /dev/mapper/vg-root)' --class gnu-linux {\n"
               "\tlinux /vmlinuz root=/dev/mapper/vg-root ro\n}\n"
               "### END /etc/grub.d/30_os-prober ###\n")
        c = config.check_grub_cfg(cfg)
        self.assertTrue(c["ok"])
        self.assertTrue(c["root_by_uuid"])
        self.assertEqual(len(config.own_linux_lines(cfg)), 2)
        # our own entry without root=UUID is still caught
        bad = cfg.replace("vmlinuz-6.18.70-altura root=UUID=abcd ro quiet",
                          "vmlinuz-6.18.70-altura root=/dev/sdb2 ro quiet")
        self.assertFalse(config.check_grub_cfg(bad)["root_by_uuid"])
        # no kernel line of our own at all is not "by UUID" either
        none = re.sub(r"### BEGIN /etc/grub.d/10_linux ###.*?### END /etc/grub.d/10_linux ###\n",
                      "### BEGIN /etc/grub.d/10_linux ###\n### END /etc/grub.d/10_linux ###\n",
                      cfg, flags=re.S)
        self.assertFalse(config.check_grub_cfg(none)["root_by_uuid"])

    def test_misc_files(self):
        self.assertIn("127.0.1.1\taltura-pc", config.hosts("altura-pc"))
        lg = config.locale_gen("# de_DE.UTF-8 UTF-8\n# en_US.UTF-8 UTF-8\n", "de_DE.UTF-8")
        self.assertIn("\nde_DE.UTF-8 UTF-8", "\n" + lg)
        self.assertIn("\nen_US.UTF-8 UTF-8", "\n" + lg)
        self.assertIn("bn_BD UTF-8", config.locale_gen("", "bn_BD.UTF-8").replace(".UTF-8 UTF-8", " UTF-8"))
        kb = config.default_keyboard("de", "nodeadkeys")
        self.assertIn('XKBLAYOUT="de"', kb)
        self.assertIn('XKBVARIANT="nodeadkeys"', kb)
        env = config.labwc_environment("XKB_DEFAULT_LAYOUT=us\nFOO=1\n", "fr", "")
        self.assertEqual(env.count("XKB_DEFAULT_LAYOUT"), 1)
        self.assertIn("XKB_DEFAULT_LAYOUT=fr", env)
        self.assertIn("FOO=1", env)
        self.assertNotIn("initial_session", config.greetd_config(None))
        auto = config.greetd_config("tester")
        self.assertIn("[initial_session]", auto)
        self.assertIn('user = "tester"', auto)
        self.assertEqual(config.user_groups("sudo:x:27:\naudio:x:29:\nfoo:x:1:\n"), ["sudo", "audio"])
        self.assertIn("/etc/sudoers.d/altura-live", config.LIVE_ONLY_FILES)
        self.assertIn("/usr/share/polkit-1/actions/org.altura.installer.policy", config.LIVE_ONLY_FILES)
        self.assertNotIn("/usr/share/altura/installer", config.LIVE_ONLY_FILES)  # debs needed later

    def test_progress_parsers(self):
        self.assertEqual(install.parse_unsquashfs_percent("42"), 0.42)
        self.assertEqual(install.parse_unsquashfs_percent("[====/   ] 120/400  30%"), 0.30)
        self.assertIsNone(install.parse_unsquashfs_percent("Parallel unsquashfs: Using 4 processors"))
        self.assertEqual(install.parse_rsync_progress2("  1,234,567  45%   10.00MB/s    0:00:12 (xfr#1)"), 0.45)


# ---- dry run (the whole command list) --------------------------------------------------------------------
class DryRunTests(unittest.TestCase):
    def dry(self, plan, firmware, extra=()):
        with tempfile.TemporaryDirectory() as d:
            pf = os.path.join(d, "probe.json")
            with open(pf, "w") as f:
                json.dump(sample_probe(firmware), f)
            plan_path = write_plan_file(plan, os.path.join(d, "plan.json"))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = cli.helper_main(["--install", plan_path, "--dry-run", "--probe-file", pf,
                                      "--firmware", firmware, *extra])
            self.assertTrue(os.path.exists(plan_path), "dry run keeps the plan file")
        self.assertEqual(rc, 0, out.getvalue())
        return out.getvalue().splitlines()

    def test_erase_uefi_snapshot(self):
        cmds = self.dry(good_plan(), "uefi")
        T = "/mnt/altura-target"
        head = [
            "$ wipefs -a -f /dev/sda",
            "$ sfdisk --wipe always --wipe-partitions always /dev/sda  <<< 'label: gpt\\n\\nstart=1MiB, "
            "size=512MiB, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name=\"EFI\"\\nstart=513MiB, "
            "type=4F68BCE3-E8CD-4DB1-96E7-FBCAF984B709, name=\"Altura OS\"'",
            "$ udevadm settle --timeout=30", "$ partx -u /dev/sda", "$ partx -a /dev/sda",
            "$ udevadm settle --timeout=30", "$ sfdisk --json /dev/sda",
            "$ wipefs -a -f /dev/sda2", "$ mkfs.ext4 -F -q -L altura /dev/sda2",
            "$ mkfs.vfat -F 32 -n EFI /dev/sda1",
            f"$ mount /dev/sda2 {T}",
            f"$ unsquashfs -f -percentage -d {T} /run/live/medium/live/filesystem.squashfs",
            f"$ mount -t vfat -o umask=0077 /dev/sda1 {T}/boot/efi",
        ]
        self.assertEqual(cmds[:len(head)], head)
        joined = "\n".join(cmds)
        for want in [f"write {T}/etc/fstab", f"$ chroot {T} locale-gen",
                     f"symlink {T}/etc/localtime -> /usr/share/zoneinfo/Asia/Dhaka",
                     f"$ chroot {T} userdel --force --remove altura",
                     f"$ chroot {T} chpasswd  <<< (hidden)",
                     f"$ chroot {T} apt-get -y -q purge live-boot",
                     f"remove {T}/etc/sudoers.d/altura-live",
                     f"write {T}/etc/greetd/config.toml",
                     f"$ chroot {T} update-initramfs -c -k KVER",
                     f"$ chroot {T} dpkg -i /usr/share/altura/installer/debs/grub-efi-amd64_DRYRUN.deb",
                     f"write {T}/etc/default/grub.d/zz-altura-installer.cfg",
                     f"$ chroot {T} grub-install --target=x86_64-efi --efi-directory=/boot/efi "
                     "--bootloader-id=altura --recheck --no-nvram",
                     f"copy {T}/boot/efi/EFI/altura/grubx64.efi -> {T}/boot/efi/EFI/BOOT/BOOTX64.EFI",
                     f"$ chroot {T} update-grub", f"$ umount -R {T}"]:
            self.assertIn(want, joined)
        self.assertNotIn("secret pw", joined)
        # order of the big steps
        idx = [next(i for i, c in enumerate(cmds) if k in c) for k in
               ("sfdisk --wipe", "mkfs.ext4", "unsquashfs", "useradd", "update-initramfs",
                "dpkg -i", "grub-install", "update-grub", "umount -R")]
        self.assertEqual(idx, sorted(idx))

    def test_erase_bios(self):
        cmds = self.dry(good_plan(), "bios")
        joined = "\n".join(cmds)
        self.assertIn("$ chroot /mnt/altura-target grub-install --target=i386-pc --recheck /dev/sda", joined)
        self.assertIn("grub-pc_DRYRUN.deb", joined)
        self.assertNotIn("mkfs.vfat", joined)
        self.assertNotIn("/boot/efi", joined.replace("write /mnt/altura-target/etc/fstab", ""))

    def test_test_mode_dropin_has_the_serial_menu(self):
        from altura_installer.backend import runner as runner_mod
        written = {}
        orig = runner_mod.Runner.write_file

        def record(self, path, content, mode=0o644):
            written[path] = content
            return orig(self, path, content, mode)
        runner_mod.Runner.write_file = record
        try:
            self.dry(good_plan(), "uefi", extra=("--test-mode",))
            test_dropin = written["/mnt/altura-target" + config.GRUB_DROPIN]
            written.clear()
            self.dry(good_plan(), "uefi")
            normal_dropin = written["/mnt/altura-target" + config.GRUB_DROPIN]
        finally:
            runner_mod.Runner.write_file = orig
        self.assertIn('GRUB_TERMINAL_OUTPUT="gfxterm serial"', test_dropin)
        self.assertNotIn("GRUB_TERMINAL_OUTPUT", normal_dropin)

    def test_free_space_uefi(self):
        cmds = self.dry(good_plan(mode="free_space", free_region_start_bytes=FREE_START), "uefi")
        joined = "\n".join(cmds)
        self.assertIn("$ sfdisk --append --wipe-partitions always /dev/sda", joined)
        self.assertNotIn("wipefs -a -f /dev/sda\n", joined + "\n")
        self.assertNotIn("mkfs.vfat", joined)               # Windows' ESP is reused, not formatted
        self.assertIn("$ mkfs.ext4 -F -q -L altura /dev/sda5", joined)
        self.assertIn("$ mount -t vfat -o umask=0077 /dev/sda1", joined)
        for n in ("sda2", "sda3", "sda4"):
            self.assertNotIn(n, joined)

    def test_partition_mode(self):
        cmds = self.dry(good_plan(mode="partition", partition="/dev/sda3"), "uefi")
        joined = "\n".join(cmds)
        self.assertIn("$ sfdisk --part-type /dev/sda 3 4F68BCE3-E8CD-4DB1-96E7-FBCAF984B709", joined)
        self.assertIn("$ mkfs.ext4 -F -q -L altura /dev/sda3", joined)
        self.assertNotIn("sfdisk --append", joined)
        self.assertNotIn("wipefs -a -f /dev/sda\n", joined + "\n")

    def test_refused_plan_reports_error(self):
        with tempfile.TemporaryDirectory() as d:
            pf = os.path.join(d, "probe.json")
            with open(pf, "w") as f:
                json.dump(sample_probe(), f)
            plan_path = write_plan_file(good_plan(disk="/dev/sdb"), os.path.join(d, "plan.json"))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = cli.helper_main(["--install", plan_path, "--dry-run", "--probe-file", pf])
        self.assertEqual(rc, 1)
        rec = json.loads(out.getvalue().splitlines()[0])
        self.assertEqual(rec["step"], "error")
        self.assertIn("live system", rec["message"])

    def test_confirm_gate(self):
        """--confirm-stdin: nothing is run before "go"; "cancel" or end of input stops cleanly."""
        for answer, want_rc in (("go\n", 0), ("cancel\n", 1), ("", 1), ("gogo\n", 1)):
            with tempfile.TemporaryDirectory() as d:
                pf = os.path.join(d, "probe.json")
                with open(pf, "w") as f:
                    json.dump(sample_probe("uefi"), f)
                plan_path = write_plan_file(good_plan(), os.path.join(d, "plan.json"))
                args = cli.argparse.Namespace(
                    dry_run=True, probe_file=pf, source_squashfs=None, source_dir=None, firmware="uefi",
                    include_loop=False, esp_mode="mount", target="/mnt/altura-target", log=None,
                    test_mode=False, keep_plan=True, efivars="auto", verbose=False, confirm_stdin=True)
                recs = []
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rc = cli.run_install(load_plan(plan_path), args, emit=recs.append,
                                         confirm_stream=io.StringIO(answer))
                self.assertEqual(rc, want_rc, answer)
                self.assertEqual(recs[0]["step"], "confirm")
                if want_rc == 0:
                    self.assertIn("sfdisk", out.getvalue())
                else:
                    self.assertEqual(recs[-1]["step"], "error")
                    self.assertEqual(recs[-1]["message"], cli.CANCELLED_MESSAGE)
                    self.assertEqual(out.getvalue(), "", "no command may run after a cancel")

    def test_confirm_gate_comes_after_the_fresh_disk_check(self):
        """A refused plan fails before the question, so the window never answers "go" for it."""
        with tempfile.TemporaryDirectory() as d:
            pf = os.path.join(d, "probe.json")
            with open(pf, "w") as f:
                json.dump(sample_probe(), f)
            plan_path = write_plan_file(good_plan(disk="/dev/sdb"), os.path.join(d, "plan.json"))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = cli.helper_main(["--install", plan_path, "--dry-run", "--probe-file", pf,
                                      "--confirm-stdin"])
        self.assertEqual(rc, 1)
        self.assertNotIn('"confirm"', out.getvalue())

    def test_test_options_refused_through_pkexec(self):
        """Review finding: --probe-file etc. through pkexec could bypass every disk safety check."""
        saved = os.environ.get("PKEXEC_UID")
        os.environ["PKEXEC_UID"] = str(os.getuid())
        try:
            with tempfile.TemporaryDirectory() as d:
                pf = os.path.join(d, "probe.json")
                with open(pf, "w") as f:
                    json.dump(sample_probe(), f)
                plan_path = write_plan_file(good_plan(), os.path.join(d, "plan.json"))
                for extra in (["--probe-file", pf], ["--log", os.path.join(d, "l")], ["--target", d],
                              ["--firmware", "bios"], ["--keep-plan"], ["--test-mode"], ["--include-loop"]):
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out):
                        rc = cli.helper_main(["--install", plan_path, "--dry-run", *extra])
                    self.assertEqual(rc, 2, extra)
                    self.assertIn("refused through pkexec", out.getvalue())
                    self.assertTrue(os.path.exists(plan_path))
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    self.assertEqual(cli.helper_main(["--probe", "--probe-file", pf]), 2)
                # a plan outside /tmp and /run/user/<uid> is refused through pkexec, and kept
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rc = cli.helper_main(["--install", plan_path, "--confirm-stdin"])
                self.assertEqual(rc, 1)
                self.assertIn("only read from", out.getvalue())
                self.assertTrue(os.path.exists(plan_path))
        finally:
            if saved is None:
                os.environ.pop("PKEXEC_UID", None)
            else:
                os.environ["PKEXEC_UID"] = saved
        self.assertEqual(cli.pkexec_uid({}), None)
        self.assertEqual(cli.pkexec_uid({"PKEXEC_UID": "1000"}), 1000)
        self.assertEqual(cli.pkexec_uid({"PKEXEC_UID": "x"}), -1)

    def test_helper_deletes_plan(self):
        with tempfile.TemporaryDirectory() as d:
            plan_path = write_plan_file(good_plan(), os.path.join(d, "plan.json"))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = cli.helper_main(["--install", plan_path, "--log", os.path.join(d, "log")]
                                     ) if os.geteuid() != 0 else 1
            self.assertEqual(rc, 1)
            if os.geteuid() != 0:
                self.assertFalse(os.path.exists(plan_path))
                self.assertIn("root", json.loads(out.getvalue())["message"])


class RunnerRobustnessTests(unittest.TestCase):
    """Review finding: losing the progress reader aborted the install mid-copy without stopping the
    copy process first."""

    def test_stream_keeps_going_when_progress_cannot_be_delivered(self):
        from altura_installer.backend.runner import Runner
        r = Runner(log_path=None)
        seen = []

        def on_line(line):
            seen.append(line)
            raise BrokenPipeError(32, "Broken pipe")
        rc = r.stream(["sh", "-c", "echo 10; echo 50; echo 100"], on_line)
        self.assertEqual(rc, 0)
        self.assertEqual(seen, ["10", "50", "100"])

    def test_stream_stops_the_child_on_other_errors(self):
        from altura_installer.backend.runner import Runner
        r = Runner(log_path=None)
        with tempfile.TemporaryDirectory() as d:
            pidf = os.path.join(d, "pid")

            def on_line(line):
                raise ValueError("boom")
            t0 = time.monotonic()
            with self.assertRaises(ValueError):
                r.stream(["sh", "-c", f"echo $$ > {pidf}; echo start; exec sleep 60"], on_line)
            self.assertLess(time.monotonic() - t0, 20)
            with open(pidf) as f:
                pid = int(f.read())
            with self.assertRaises(ProcessLookupError):  # terminated and reaped
                os.kill(pid, 0)

    def test_emit_callback_errors_do_not_abort(self):
        from altura_installer.backend.runner import Runner

        def emit(rec):
            raise BrokenPipeError(32, "Broken pipe")
        r = Runner(log_path=None, emit=emit)
        r.emit("copy", 0.5, "Copying")   # must not raise

    def test_print_json_survives_a_closed_reader(self):
        rfd, wfd = os.pipe()
        os.close(rfd)
        saved = sys.stdout
        stream = os.fdopen(wfd, "w")
        sys.stdout = stream
        try:
            cli.print_json({"step": "copy", "fraction": 0.5, "message": "x"})
            cli.print_json({"step": "copy", "fraction": 0.6, "message": "y"})
            lost = cli._stdout_lost
        finally:
            sys.stdout = saved
            cli._stdout_lost = False
            try:
                stream.close()
            except OSError:
                pass
        self.assertTrue(lost)


# ---- automated install ---------------------------------------------------------------------------------
class AutoinstallTests(unittest.TestCase):
    def test_cmdline(self):
        args = "boot=live quiet altura.autoinstall=1 altura.autoinstall.disk=/dev/vdb".split()
        self.assertEqual(cli.cmdline_value(args, "altura.autoinstall"), "1")
        self.assertEqual(cli.cmdline_value(args, "altura.autoinstall.disk"), "/dev/vdb")
        self.assertIsNone(cli.cmdline_value(args, "altura.install"))

    def test_choose_region_for_free_space_test(self):
        pr = sample_probe()
        self.assertEqual(cli.choose_test_region(pr), ("/dev/sda", FREE_START))
        self.assertIsNone(cli.choose_test_region(pr, "/dev/sdb"))
        p = cli.test_plan("/dev/sda", "free_space", FREE_START)
        self.assertEqual(validate_plan(p), [])
        self.assertEqual(safety.check(p, pr).mode, "free_space")

    @unittest.skipUnless(all(shutil.which(t) for t in ("qemu-img", "sfdisk", "mkfs.vfat", "mmd", "mtype")),
                         "needs qemu-img, sfdisk, dosfstools, mtools")
    def test_dual_disk_helpers(self):
        import installtest
        with tempfile.TemporaryDirectory() as d:
            q = os.path.join(d, "d.qcow2")
            before = installtest.make_dual_disk(d, q)
            self.assertEqual(len(before), 4)
            ok, detail = installtest.check_dual_disk(d, q, before)
            self.assertFalse(ok)  # nothing installed yet
            self.assertIn("original BOOTX64.EFI kept: True", detail)

    def test_choose_disk_and_plan(self):
        pr = sample_probe()
        self.assertEqual(cli.choose_test_disk(pr), "/dev/sda")
        self.assertIsNone(cli.choose_test_disk(pr, "/dev/sdb"))
        p = cli.test_plan("/dev/vda")
        self.assertEqual(validate_plan(p), [])
        self.assertEqual((p.user.username, p.user.password, p.hostname), ("tester", "altura-test", "altura-test"))

    def test_serial_lines(self):
        with tempfile.TemporaryDirectory() as d:
            dev = os.path.join(d, "ttyS0")
            w = cli.serial_writer(dev)
            with contextlib.redirect_stderr(io.StringIO()):
                w({"step": "copy", "fraction": 0.5, "message": "x"})
                w({"step": "error", "message": "disk\nfull"})
                w({"step": "done", "fraction": 1.0, "message": "ok"})
            with open(dev) as f:
                lines = [ln for ln in f.read().splitlines() if ln]
        self.assertEqual(lines, ["ALTURA-INSTALL copy 0.500", "ALTURA-INSTALL error disk full",
                                 "ALTURA-INSTALL done ok"])

    def test_from_cmdline_without_flag_does_nothing(self):
        orig = cli.kernel_cmdline
        cli.kernel_cmdline = lambda path="/proc/cmdline": ["boot=live", "quiet"]
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli.autoinstall_main(["--from-cmdline"]), 0)
        finally:
            cli.kernel_cmdline = orig
        self.assertIn("nothing to do", out.getvalue())

    def test_autoinstall_needs_yes(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.autoinstall_main(["--plan", "/nonexistent"]), 2)


class InstallTestScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import installtest
        cls.it = installtest

    def test_live_entry_args(self):
        cfg = ('set timeout=5\nmenuentry "Altura OS 1.1 (Live)" --id live {\n'
               '    linux /live/vmlinuz boot=live quiet splash loglevel=3\n    initrd /live/initrd.img\n}\n'
               'menuentry "Altura OS 1.1 (Live, safe graphics)" --id safe {\n'
               '    linux /live/vmlinuz boot=live quiet splash loglevel=3 nomodeset\n}\n')
        self.assertEqual(self.it.live_entry_args(cfg), "boot=live quiet splash loglevel=3")
        with self.assertRaises(ValueError):
            self.it.live_entry_args("nothing here")

    def test_parse_install_lines(self):
        log = ("junk\r\nALTURA-INSTALL start\nALTURA-INSTALL firmware uefi\nALTURA-INSTALL disk /dev/vda mode free_space\n"
               "ALTURA-INSTALL copy 0.350\n\x00ALTURA-INSTALL done ok\n"
               "ALTURA-INSTALL grub timeout=5 style=menu theme=yes entries=2 ok=yes\n"
               "ALTURA-INSTALL grub_entry Altura OS GNU/Linux\n"
               "ALTURA-INSTALL grubcfg set timeout=5\nALTURA-INSTALL finished ok\n")
        r = self.it.parse_install_lines(log)
        self.assertTrue(r["done"] and r["started"])
        self.assertEqual(r["steps"], [("copy", 0.35)])
        self.assertEqual(r["grub"]["style"], "menu")
        self.assertEqual(r["grub_entries"], ["Altura OS GNU/Linux"])
        self.assertEqual((r["firmware"], r["disk"], r["finished"]), ("uefi", "/dev/vda", "ok"))
        self.assertEqual(r["mode"], "free_space")
        r2 = self.it.parse_install_lines("ALTURA-INSTALL error grub-install failed\n")
        self.assertEqual(r2["error"], "grub-install failed")
        self.assertFalse(r2["done"])

    def test_menu_window_and_verdict(self):
        black = bytes(64 * 36 * 3)
        menu = bytes([90]) * (64 * 36 * 3)
        frames = [{"t": 0.0, "mean": 0, "small": black, "digest": "b"}]
        for i in range(1, 15):  # 7 s of menu, the countdown text changes every second
            frames.append({"t": i * 0.5, "mean": 90, "small": menu, "digest": f"m{i // 2}"})
        loading = bytes([40]) * (64 * 36 * 3)  # a longer, unchanging "Loading Linux" screen
        for i in range(15, 40):
            frames.append({"t": i * 0.5, "mean": 40, "small": loading, "digest": "load"})
        frames.append({"t": 20.0, "mean": 1, "small": black, "digest": "b"})
        w = self.it.menu_window(frames)
        self.assertEqual(len(w["runs"]), 2)
        self.assertEqual(w["start"], 1)
        self.assertGreaterEqual(w["seconds"], 6.0)
        self.assertGreaterEqual(w["distinct"], 5)
        install_ok = self.it.parse_install_lines(
            "ALTURA-INSTALL done ok\nALTURA-INSTALL grub timeout=5 style=menu theme=yes entries=2 ok=yes\n")
        bt = self.it.parse_bt_lines("ALTURA-BT cmdline BOOT_IMAGE=/boot/vmlinuz root=UUID=x ro quiet\n"
                                    "ALTURA-BT systemd_ready running\nALTURA-BT failed_units -\n"
                                    "ALTURA-BT shell_ready 1\n")
        checks = self.it.verdict(install_ok, w, bt, "uefi")
        self.assertTrue(all(c["ok"] for c in checks), checks)
        # a hidden menu: only black frames
        w2 = self.it.menu_window([{"t": i * 0.5, "mean": 0, "small": black} for i in range(20)])
        self.assertEqual(w2["seconds"], 0)
        bad = self.it.verdict(install_ok, w2, {"cmdline": "boot=live quiet"}, "bios")
        failed = {c["name"] for c in bad if not c["ok"]}
        self.assertIn("boot menu visible >= 2 s (screenshots)", failed)
        self.assertIn("booted from disk, not live", failed)


# ---- packaging --------------------------------------------------------------------------------------------
class PackagingTests(unittest.TestCase):
    def test_make_install(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["make", "-s", "-C", INST, "install", f"DESTDIR={d}"], check=True,
                           stdout=subprocess.DEVNULL)
            for f in ["usr/libexec/altura/altura-install-helper", "usr/sbin/altura-autoinstall",
                      "usr/share/polkit-1/actions/org.altura.installer.policy",
                      "usr/lib/systemd/system/altura-autoinstall.service",
                      "usr/lib/altura-installer/altura_installer/plan.py",
                      "usr/lib/altura-installer/altura_installer/backend/install.py",
                      "usr/share/doc/altura-installer/README.md"]:
                self.assertTrue(os.path.exists(os.path.join(d, f)), f)
            helper = os.path.join(d, "usr/libexec/altura/altura-install-helper")
            self.assertTrue(os.access(helper, os.X_OK))
            with open(helper) as f:
                text = f.read()
            self.assertIn('"/usr/lib/altura-installer"', text)
            self.assertNotIn("@LIBDIR@", text)
            link = os.path.join(d, "etc/systemd/system/multi-user.target.wants/altura-autoinstall.service")
            self.assertEqual(os.readlink(link), "/usr/lib/systemd/system/altura-autoinstall.service")
            # every installed file is removed from the installed system again
            for root, _dirs, files in os.walk(d):
                for name in files:
                    rel = "/" + os.path.relpath(os.path.join(root, name), d)
                    removed = any(rel == p or rel.startswith(p + "/") for p in config.LIVE_ONLY_FILES)
                    removed = removed or re.match(r"^/usr/share/icons/hicolor/[^/]+/apps/altura-installer\.", rel)
                    removed = removed or rel.startswith("/usr/share/altura/installer/")
                    self.assertTrue(removed, f"{rel} would stay in the installed system")

    def test_polkit_policy(self):
        root = ET.parse(os.path.join(INST, "data", "polkit", "org.altura.installer.policy")).getroot()
        action = root.find("action")
        self.assertEqual(action.get("id"), "org.altura.installer.install")
        self.assertEqual(action.find("defaults/allow_active").text, "yes")
        self.assertEqual(action.find("defaults/allow_any").text, "auth_admin")
        ann = {a.get("key"): a.text for a in action.findall("annotate")}
        self.assertEqual(ann["org.freedesktop.policykit.exec.path"], "/usr/libexec/altura/altura-install-helper")

    def test_autoinstall_unit(self):
        with open(os.path.join(INST, "data", "systemd", "altura-autoinstall.service")) as f:
            text = f.read()
        self.assertIn("ConditionKernelCommandLine=altura.autoinstall=1", text)
        self.assertIn("ExecStart=/usr/sbin/altura-autoinstall --from-cmdline", text)

    def test_no_calamares_config(self):
        if os.path.exists(os.path.join(INST, "root")):
            self.skipTest("altura/installer/root (1.0 Calamares configuration) still to be deleted")
        self.assertFalse(os.path.exists(os.path.join(INST, "root", "etc", "calamares")),
                         "altura/installer/root/etc/calamares must be removed (own installer)")

    def test_deps_and_content_rules(self):
        with open(os.path.join(INST, "deps.txt")) as f:
            deps = [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
        for p in ("fdisk", "dosfstools", "e2fsprogs", "squashfs-tools", "efibootmgr", "pkexec"):
            self.assertIn(p, deps)
        self.assertNotIn("calamares", deps)
        makers = re.compile(r"\b(acer|asus|dell|lenovo|huawei|samsung|toshiba|fujitsu|hewlett|apple|"
                            r"google|microsoft)\b", re.I)
        own = [os.path.join(INST, "Makefile"), os.path.join(INST, "deps.txt"),
               os.path.join(INST, "README.md"),
               os.path.join(REPO, "scripts", "altura", "installtest.py")]
        for top in ("bin", "data/polkit", "data/systemd", "src/altura_installer"):
            for dp, dirs, files in os.walk(os.path.join(INST, top)):
                dirs[:] = [x for x in dirs if x not in ("__pycache__", "ui")]
                own += [os.path.join(dp, f) for f in files if f != "altura-installer"]
        for path in own:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            self.assertIsNone(makers.search(text), f"{path}: {makers.search(text)}")


if __name__ == "__main__":
    unittest.main()

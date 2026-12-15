"""Self-tests for the GSI VM check helpers in scripts/test/ on synthetic inputs.

  lpunpack.py         a hand-built super image (two logical partitions, one with a zero extent)
  bootimg.py          hand-built boot v4 and vendor_boot v4 images, bootconfig trailer
  utm-info.py gpt     a hand-built GPT
  grade-boot-log.py   synthetic serial logs: ordering, identity proof, stop lines, lines that
                      merely quote a milestone string, SELinux denial counting
  vmcheck-report.py   wording for a control run that did not come up
  gsi-vm-boot.sh      scratch directory removed on every exit; exit 3 when QEMU starts no guest
Run: python3 -m unittest discover -s tests/rom
"""
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, "..", "..", "scripts", "test")


def tool(name, *args):
    return subprocess.run([sys.executable, "-I", os.path.join(TOOLS, name), *args], capture_output=True, text=True)


def build_super(path, base=0):
    """super image: 'system' = one linear extent, 'vendor' = linear + zero extent."""
    first_sector = 2048
    sys_data = b"SYSTEM" * 1000 + b"\0" * (8192 - 6000)       # 16 sectors
    ven_data = b"VENDOR" * 600 + b"\0" * (4096 - 3600)        # 8 sectors
    name = lambda n: n.encode().ljust(36, b"\0")
    partitions = struct.pack("<36sIIII", name("system"), 1, 0, 1, 1) + struct.pack("<36sIIII", name("vendor"), 1, 1, 2, 1)
    extents = (struct.pack("<QIQI", 16, 0, first_sector, 0) + struct.pack("<QIQI", 8, 0, first_sector + 16, 0)
               + struct.pack("<QIQI", 8, 1, 0, 0))
    groups = struct.pack("<36sIQ", name("default"), 0, 0) + struct.pack("<36sIQ", name("dyn"), 0, 1 << 22)
    devices = struct.pack("<QIIQ36sI", first_sector, 1048576, 0, 1 << 22, name("super"), 0)
    tables = partitions + extents + groups + devices
    header = bytearray(struct.pack("<IHHI32sI32s" + "III" * 4, 0x414C5030, 10, 0, 128, b"\0" * 32, len(tables),
                                   hashlib.sha256(tables).digest(), 0, 2, 52, 104, 3, 24, 176, 2, 48, 272, 1, 64))
    header[12:44] = hashlib.sha256(bytes(header)).digest()
    geometry = bytearray(struct.pack("<II32sIII", 0x616C4467, 52, b"\0" * 32, 65536, 1, 4096))
    geometry[8:40] = hashlib.sha256(bytes(geometry)).digest()
    with open(path, "wb") as f:
        f.truncate(base + (1 << 22))
        f.seek(base + 4096)
        f.write(bytes(geometry).ljust(4096, b"\0") * 2)
        f.write(bytes(header) + tables)
        f.seek(base + first_sector * 512)
        f.write(sys_data + ven_data)
    return sys_data, ven_data


class LpunpackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_info_and_extract(self):
        for base in (0, 1048576):
            with self.subTest(offset=base):
                img = os.path.join(self.tmp, f"super-{base}.img")
                sys_data, ven_data = build_super(img, base)
                r = tool("lpunpack.py", "info", img, "--offset", str(base))
                self.assertEqual(r.returncode, 0, r.stderr)
                meta = json.loads(r.stdout)
                self.assertEqual([p["name"] for p in meta["partitions"]], ["system", "vendor"])
                self.assertEqual([p["size"] for p in meta["partitions"]], [8192, 8192])
                self.assertEqual(meta["partitions"][0]["group"], "dyn")
                self.assertFalse(meta["slot_suffixed"])
                out = os.path.join(self.tmp, f"out-{base}")
                r = tool("lpunpack.py", "extract", img, out, "--offset", str(base))
                self.assertEqual(r.returncode, 0, r.stderr)
                with open(os.path.join(out, "system.img"), "rb") as f:
                    self.assertEqual(f.read(), sys_data)
                with open(os.path.join(out, "vendor.img"), "rb") as f:
                    self.assertEqual(f.read(), ven_data + b"\0" * 4096)   # zero extent appended

    def test_only_filter_and_corruption(self):
        img = os.path.join(self.tmp, "super.img")
        build_super(img)
        out = os.path.join(self.tmp, "out")
        self.assertEqual(tool("lpunpack.py", "extract", img, out, "--only", "vendor").returncode, 0)
        self.assertEqual(os.listdir(out), ["vendor.img"])
        with open(img, "r+b") as f:        # flip a byte in the partition table
            f.seek(4096 + 8192 + 130)
            f.write(b"X")
        r = tool("lpunpack.py", "info", img)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("checksum", r.stderr)
        r = tool("lpunpack.py", "info", os.path.join(TOOLS, "lpunpack.py"))
        self.assertNotEqual(r.returncode, 0)


class BootimgTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_boot_v4_and_vendor_boot_v4(self):
        kernel = b"\x1f\x8b" + b"K" * 5000 + b"Linux version 6.1.99-test (builder@host) #1 SMP" + b"\0" * 50
        ramdisk = b"R" * 3000
        head = bytearray(4096)
        head[0:8] = b"ANDROID!"
        struct.pack_into("<4I", head, 8, len(kernel), len(ramdisk), ((13 << 14) << 11) | ((2024 - 2000) << 4 | 5), 1584)
        struct.pack_into("<I", head, 40, 4)
        head[44:44 + 9] = b"quiet foo"
        boot = os.path.join(self.tmp, "boot.img")
        with open(boot, "wb") as f:
            f.write(head + kernel.ljust(8192, b"\0") + ramdisk.ljust(4096, b"\0"))
        out = os.path.join(self.tmp, "out")
        r = tool("bootimg.py", "extract", boot, out)
        self.assertEqual(r.returncode, 0, r.stderr)
        info = json.loads(r.stdout)
        self.assertEqual((info["header_version"], info["cmdline"], info["os_version"], info["os_patch_level"]),
                         (4, "quiet foo", "13.0.0", "2024-05"))
        self.assertTrue(info["kernel_version"].startswith("Linux version 6.1.99-test"))
        with open(os.path.join(out, "ramdisk"), "rb") as f:
            self.assertEqual(f.read(), ramdisk)

        page, vr, bootconfig = 2048, b"V" * 3000, b"androidboot.hardware=virtio\n"
        vh = bytearray(4096)
        vh[0:8] = b"VNDRBOOT"
        struct.pack_into("<5I", vh, 8, 4, page, 0, 0, len(vr))
        vh[28:28 + 16] = b"console=ttyAMA0 "
        struct.pack_into("<2I", vh, 2096, 2128, 0)
        entry = struct.pack("<3I32s16I", len(vr), 0, 1, b"", *([0] * 16))
        struct.pack_into("<4I", vh, 2112, len(entry), 1, len(entry), len(bootconfig))
        vboot = os.path.join(self.tmp, "vendor_boot.img")
        with open(vboot, "wb") as f:
            f.write(vh + vr.ljust(4096, b"\0") + entry.ljust(page, b"\0") + bootconfig.ljust(page, b"\0"))
        r = tool("bootimg.py", "extract", vboot, out)
        self.assertEqual(r.returncode, 0, r.stderr)
        info = json.loads(r.stdout)
        self.assertEqual(info["cmdline"], "console=ttyAMA0 ")
        self.assertEqual([(f["type"], f["size"]) for f in info["fragments"]], [("platform", 3000)])
        with open(os.path.join(out, "vendor_bootconfig"), "rb") as f:
            self.assertEqual(f.read(), bootconfig)

    def test_bootconfig_trailer(self):
        src, dst = os.path.join(self.tmp, "bc.txt"), os.path.join(self.tmp, "bc.bin")
        with open(src, "wb") as f:
            f.write(b"androidboot.hardware=virtio\nandroidboot.boot_devices=any")
        self.assertEqual(tool("bootimg.py", "bootconfig-trailer", src, dst).returncode, 0)
        with open(dst, "rb") as f:
            blob = f.read()
        self.assertTrue(blob.endswith(b"#BOOTCONFIG\n"))
        size, checksum = struct.unpack("<II", blob[-20:-12])
        data = blob[:-20]
        self.assertEqual((size, size % 4, checksum), (len(data), 0, sum(data) & 0xFFFFFFFF))
        self.assertTrue(data.startswith(b"androidboot.hardware=virtio\n"))

    def test_rejects_other_files(self):
        self.assertNotEqual(tool("bootimg.py", "info", os.path.join(TOOLS, "bootimg.py")).returncode, 0)


class GptTest(unittest.TestCase):
    def test_gpt_reader(self):
        tmp = tempfile.mkdtemp()
        try:
            head = bytearray(1 << 20)
            head[512:520] = b"EFI PART"
            struct.pack_into("<QII", head, 512 + 72, 2, 128, 128)
            for i, (name, first, last) in enumerate((("EFI", 2048, 4095), ("super", 4096, 8191))):
                off = 1024 + i * 128
                head[off:off + 16] = bytes([i + 1]) * 16
                struct.pack_into("<QQ", head, off + 32, first, last)
                head[off + 56:off + 56 + 2 * len(name)] = name.encode("utf-16-le")
            path = os.path.join(tmp, "head.bin")
            with open(path, "wb") as f:
                f.write(head)
            r = tool("utm-info.py", "gpt", path, str(8 << 20))
            self.assertEqual(r.returncode, 0, r.stderr)
            gpt = json.loads(r.stdout)
            self.assertEqual([(p["name"], p["offset"], p["size"]) for p in gpt["partitions"]],
                             [("EFI", 1048576, 1048576), ("super", 2097152, 2097152)])
            with open(path, "wb") as f:
                f.write(b"\0" * 4096)
            self.assertEqual(json.loads(tool("utm-info.py", "gpt", path, "4096").stdout)["table"], "none")
        finally:
            shutil.rmtree(tmp)


UUID = "a34c8f3d-3fa2-4091-8d0b-bab48bf765a3"
LOG_FULL = f"""[    0.000000] Linux version 6.1.0-test (x@y) #1 SMP
[    1.000000] init: init first stage started!
[    1.500000] EXT4-fs (vdc): mounted filesystem {UUID} ro without journal. Quota mode: none.
[    1.600000] init: Switching root to '/system'
[    2.000000] SELinux:  policy capability network_peer_controls=1
[    2.500000] init: init second stage started!
[    2.600000] init: Overriding previous 'ro.' property 'ro.build.display.id':'x' with new value 'Experience UI 1.0.1 (EXP1.0.1.1.userdebug)'
[    3.000000] apexd: Activated 21 packages. Skipped: 0
[    4.000000] init: starting service 'servicemanager'...
[    5.000000] init: starting service 'zygote'...
[    9.000000] init: processing action (sys.boot_completed=1) from (/system/etc/init/hw/init.rc:1)
"""
LOG_PANIC = f"""[    0.000000] Linux version 6.1.0-test (x@y) #1 SMP
[    1.000000] init: init first stage started!
[    1.500000] EXT4-fs (vdc): mounted filesystem {UUID} ro without journal. Quota mode: none.
[    1.600000] init: Switching root to '/system'
[    1.700000] init: Unable to move mount at '/second_stage_resources' to '/system/second_stage_resources': No such file or directory
[    1.800000] Kernel panic - not syncing: Attempted to kill init! exitcode=0x00007f00
"""


class GradeBootLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def grade(self, log, *args):
        path, out = os.path.join(self.tmp, "serial.log"), os.path.join(self.tmp, "m.json")
        with open(path, "w") as f:
            f.write(log)
        r = tool("grade-boot-log.py", path, "--scenario", "test", "--json", out, *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(out) as f:
            return json.load(f), r.stdout

    def test_full_log_reaches_m8_with_identity(self):
        res, md = self.grade(LOG_FULL, "--system-dev", "vdc", "--system-uuid", UUID, "--experience-build", "EXP1.0.1.1.userdebug")
        self.assertEqual(res["highest"], "M8")
        self.assertTrue(res["identity"]["proven"])
        self.assertIn("EXP1.0.1.1.userdebug", res["identity"]["how"])
        self.assertIn("| M8 sys.boot_completed=1 (init ran its boot-completed actions) | yes |", md)

    def test_wrong_uuid_withholds_m3(self):
        res, _ = self.grade(LOG_FULL, "--system-dev", "vdc", "--system-uuid", "00000000-0000-0000-0000-000000000000")
        self.assertEqual(res["highest"], "M2")
        self.assertIn("M7", res["reached"])
        self.assertFalse(res["identity"]["proven"])

    def test_panic_log_stops_at_m2_and_quotes_the_cause(self):
        res, md = self.grade(LOG_PANIC, "--system-dev", "vdc", "--system-uuid", UUID, "--stop-reason", "guest panicked")
        self.assertEqual(res["highest"], "M2")
        decisive = " ".join(d["text"] for d in res["decisive_lines"])
        self.assertIn("second_stage_resources", decisive)
        self.assertIn("Kernel panic", decisive)
        self.assertIn("Run ended: guest panicked", md)
        self.assertIn(UUID, md)

    def test_a_gap_caps_the_highest_milestone(self):
        log = LOG_FULL.replace("[    3.000000] apexd: Activated 21 packages. Skipped: 0\n", "")
        res, _ = self.grade(log, "--system-dev", "vdc", "--system-uuid", UUID)
        self.assertEqual(res["highest"], "M4")
        self.assertIn("M8", res["reached"])

    def test_empty_log(self):
        res, _ = self.grade("")
        self.assertEqual((res["highest"], res["reached"]), ("M0", []))

    def test_quoted_milestone_strings_do_not_count(self):
        # Every line mentions a milestone string, none is the emitting program's own line.
        log = """[    0.000000] Linux version 6.1.0-test (x@y) #1 SMP
[    0.000001] Kernel command line: foo init=/init androidboot.x="init: starting service 'zygote'" y="sys.boot_completed=1"
[    1.000000] init: init first stage started!
[    1.500000] EXT4-fs (vda): mounted filesystem without journal. Opts:
[    2.000000] SELinux:  policy capability network_peer_controls=1
[    2.500000] init: init second stage started!
[    3.000000] init: Could not start service: apexd: Activated 0 packages
[    3.100000] apexd: Activated 0 packages. Skipped: 0
[    4.000000] init: Service 'vold' (pid 9) exited with status 1
[    4.100000] init: cannot find 'starting service 'servicemanager'' in the list
[    5.000000] foo: init: starting service 'zygote'...
[    9.000000] init: Parsing: on property:sys.boot_completed=1 (unknown trigger)
[    9.100000] healthd: Boot completed
[    9.200000] logd: Boot is finished
"""
        res, _ = self.grade(log, "--system-dev", "vda")
        self.assertEqual(res["highest"], "M4")
        self.assertEqual(res["reached"], ["M1", "M2", "M3", "M4"])

    def test_combined_boot_completed_trigger_and_shell_prompt_prefix(self):
        for line in ("[    9.0][    T1] init: processing action (sys.boot_completed=1 && sys.wifitracing.started=0) from (/x.rc:3)",
                     "console:/ $ [    9.0] init: processing action (vold.x=1 && sys.boot_completed=1) from (/x.rc:3)"):
            with self.subTest(line=line):
                log = LOG_FULL.rsplit("\n", 2)[0] + "\n" + line + "\n"
                res, _ = self.grade(log, "--system-dev", "vdc", "--system-uuid", UUID)
                self.assertEqual(res["highest"], "M8")

    def test_zygote_restart_loop_and_core_services_are_reported(self):
        log = LOG_FULL.replace("[    9.000000] init: processing action (sys.boot_completed=1) from (/system/etc/init/hw/init.rc:1)\n",
                               "[    6.000000] init: Service 'zygote' (pid 5) received signal 9\n"
                               "[    7.000000] init: starting service 'zygote'...\n"
                               "[    8.000000] init: Service 'zygote' (pid 6) received SIGKILL\n")
        res, md = self.grade(log, "--system-dev", "vdc", "--system-uuid", UUID)
        self.assertEqual(res["highest"], "M7")
        self.assertEqual((res["zygote"]["starts"], res["zygote"]["ends"]), (2, 2))
        self.assertIn("init started zygote 2 time(s); init logged 2 zygote exit(s)/kill(s)", md)
        self.assertIn("says nothing about zygote staying up", md)
        self.assertIn("not seen for: hwservicemanager, vold", md)
        self.assertEqual(res["system_server_lines"], 0)

    def test_selinux_mode_and_denials_are_reported(self):
        avc = ("[    2.700000] audit: type=1400 audit(1.0:3): avc:  denied  { search } for  pid=148 comm=\"ueventd\" "
               "scontext=u:r:ueventd:s0 tcontext=u:object_r:unlabeled:s0 tclass=dir permissive=1\n")
        res, md = self.grade(LOG_FULL + avc * 3, "--system-dev", "vdc", "--selinux-mode", "permissive")
        self.assertEqual((res["selinux"]["mode"], res["selinux"]["avc_denied"], res["selinux"]["domains"]),
                         ("permissive", 3, {"ueventd": 3}))
        self.assertIn("SELinux was PERMISSIVE", md)
        self.assertIn("| M4 SELinux policy loaded (permissive: denials are logged, not enforced) | yes |", md)
        # Without the option the mode is read from the logged kernel command line, or reported as not stated.
        res, md = self.grade(LOG_FULL)
        self.assertEqual(res["selinux"]["mode"], "not stated")
        self.assertIn("| M4 SELinux policy loaded | yes |", md)
        cmdline = "[    0.000001] Kernel command line: console=ttyAMA0 androidboot.selinux=permissive\n"
        res, _ = self.grade(LOG_FULL.replace("\n", "\n" + cmdline, 1))
        self.assertEqual(res["selinux"]["mode"], "permissive")

    def test_auto_system_device_comes_from_inits_mount_line(self):
        uuid = "d392d8bb-6c67-58f7-b0b2-091ad46c5bc2"
        log = LOG_FULL.replace(f"EXT4-fs (vdc): mounted filesystem {UUID}", f"EXT4-fs (dm-3): mounted filesystem {uuid}").replace(
            "[    1.600000] init: Switching root",
            "[    1.550000][    T1] init: [libfs_mgr] __mount(source=/dev/block/dm-3,target=/system,type=ext4)=0: Success\n"
            "[    1.560000][    T1] init: [libfs_mgr] __mount(source=/dev/block/dm-6,target=/vendor,type=ext4)=0: Success\n"
            "[    1.600000] init: Switching root")
        res, md = self.grade(log, "--system-dev", "auto")
        self.assertEqual((res["highest"], res["identity"]["system_dev"]), ("M8", "dm-3"))
        self.assertIn(f"ext4 UUID {uuid} (no expected UUID was supplied, so it was not compared)", md)
        self.assertNotIn("does not print", md)
        # No such init line: the device is unknown and M3 is withheld.
        res, _ = self.grade(LOG_FULL, "--system-dev", "auto")
        self.assertEqual((res["highest"], res["identity"]["system_dev"]), ("M2", None))


class VmcheckReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def report(self, control_log):
        run_dir = os.path.join(self.tmp, "boot-utm-control")
        os.makedirs(run_dir, exist_ok=True)
        log = os.path.join(run_dir, "serial.log")
        with open(log, "w") as f:
            f.write(control_log)
        r = tool("grade-boot-log.py", log, "--scenario", "Control", "--system-dev", "auto", "--selinux-mode", "permissive",
                 "--json", os.path.join(run_dir, "milestones.json"), "--md", os.path.join(run_dir, "milestones.md"))
        self.assertEqual(r.returncode, 0, r.stderr)
        r = tool("vmcheck-report.py", self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(self.tmp, "results.md")) as f:
            return f.read()

    def test_a_control_that_reached_nothing_is_not_a_working_harness(self):
        md = self.report("")
        self.assertNotIn("harness works", md)
        self.assertIn("WARNING: the control run did not come up", md)
        self.assertIn("cannot be interpreted", md)

    def test_a_control_below_m8_is_not_called_boot_complete(self):
        md = self.report(LOG_FULL.rsplit("\n", 2)[0].replace(
            "[    1.600000] init: Switching root",
            "[    1.550000] init: [libfs_mgr] __mount(source=/dev/block/vdc,target=/system,type=ext4)=0: Success\n"
            "[    1.600000] init: Switching root") + "\n")
        self.assertNotIn("harness works", md)
        self.assertIn("reached M7 under this harness", md)
        self.assertIn("NOT boot-complete", md)
        self.assertIn("says nothing about scenario B", md)
        self.assertIn("androidboot.selinux=permissive", md)


HARNESS = os.path.join(TOOLS, "gsi-vm-boot.sh")


@unittest.skipIf(any(shutil.which(t) is None for t in ("qemu-system-aarch64", "qemu-img", "mke2fs", "dumpe2fs", "dtc")),
                 "qemu-system-arm, qemu-utils, e2fsprogs or dtc missing")
class HarnessFailurePathTest(unittest.TestCase):
    """No guest is booted here: QEMU is made to fail at once with an unknown CPU model."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def small_file(self, *parts):
        os.makedirs(os.path.dirname(self.path(*parts)), exist_ok=True)
        with open(self.path(*parts), "w") as f:
            f.write("x\n")

    def ext4(self, name, size):
        with open(self.path(name), "wb") as f:
            f.truncate(size)
        subprocess.run(["mke2fs", "-q", "-F", "-t", "ext4", self.path(name)], check=True, capture_output=True)

    def leftovers(self, out):
        return [os.path.join(d, f) for d, _dirs, files in os.walk(out) for f in files
                if f.endswith((".img", ".qcow2", ".raw"))] + [d for d, _dirs, _f in os.walk(out) if os.path.basename(d) == "work"]

    def test_no_guest_is_exit_3_graded_m0_and_leaves_no_disk_images(self):
        for name in ("kernel", "initrd.img", "cmdline.txt", "bootconfig.txt"):
            self.small_file("utm", name)
        for disk in ("vda", "vdb"):
            os.makedirs(self.path("utm", "disks"), exist_ok=True)
            subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", self.path("utm", "disks", disk + ".qcow2"), "8M"], check=True)
        out = self.path("out")
        r = subprocess.run(["bash", HARNESS, "utm-control", "--utm", self.path("utm"), "--out", out, "--cpu", "no-such-cpu",
                            "--timeout-min", "1"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        with open(os.path.join(out, "milestones.json")) as f:
            res = json.load(f)
        self.assertEqual(res["highest"], "M0")
        self.assertIn("harness failure", res["stop_reason"])
        self.assertIn("SELinux is permissive", res["emulation"])
        self.assertEqual(self.leftovers(out), [])

    def test_an_early_failure_leaves_no_disk_images_in_the_results(self):
        self.small_file("a11", "kernel-ranchu")
        self.small_file("a11", "ramdisk.img")
        self.ext4(os.path.join("a11", "vendor.img"), 4 << 20)
        self.ext4("gsi.img", 8 << 20)
        out = self.path("out")
        r = subprocess.run(["bash", HARNESS, "a11-gsi", "--a11", self.path("a11"), "--gsi", self.path("gsi.img"), "--out", out,
                            "--cpu", "no-such-cpu", "--timeout-min", "1"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("could not dump the QEMU virt device tree", r.stderr)
        self.assertEqual(self.leftovers(out), [])


if __name__ == "__main__":
    unittest.main()

"""Altura OS Mobile (Y9) QEMU boot test harness: marker parsing from recorded serial logs,
deadlines, the command line, cpio helpers, the synthetic disk layout and the qemu-results.json
schema (design 4.8, 5.6). Standard library only (the PNG check is skipped without Pillow; disk
tests are skipped without sfdisk).

    python3 -m unittest discover -s tests/y9os -p 'test_boottest.py'
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
import zlib
import struct

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
FIX = os.path.join(os.path.dirname(__file__), "fixtures", "boottest")


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bt = _load("y9_boottest_under_test", "scripts/y9-os/boottest.py")
mtd = _load("y9_make_test_disk_under_test", "scripts/y9-os/make-test-disk.py")

LAYOUT_5_2_4 = ["fastboot_a", "dts_a", "dto_a", "oeminfo", "nvme", "modemnvm_img", "misc", "bootfail_info",
                "rrecord", "erecovery_kernel_a", "erecovery_ramdisk_a", "vbmeta_a", "kernel_a",
                "recovery_ramdisk_a", "vendor_a", "odm_a", "cache", "system_a", "userdata"]
QEMU_RESULTS_KEYS = {"format", "initramfs_scenarios", "protected_partitions_unchanged",
                     "kernel49_skip_initramfs", "kernel49_cgroup_devices", "boot", "boot49"}
BOOT_KEYS = {"kernel", "systemd_state", "failed_units", "lxc_android", "compositor", "altura_shell_layout",
             "shell_alive", "phosh_session", "screenshots", "userdata_outside_altura_unchanged",
             "f2fs_fsck_clean_after_shutdown", "protected_partitions_unchanged",
             "protected_partitions_ro_in_guest"}
BOOT49_KEYS = {"systemd_state", "target", "blocking"}


def fixture(name):
    with open(os.path.join(FIX, name), encoding="utf-8", errors="replace") as fh:
        return fh.read()


def passing_results():
    sc = {f"S{i}": "pass" for i in range(1, 15)}
    return {"format": 1, "initramfs_scenarios": sc, "protected_partitions_unchanged": True,
            "kernel49_skip_initramfs": "pass", "kernel49_cgroup_devices": "pass",
            "boot": {"kernel": "6.12.117+deb13-arm64 (Debian, QEMU only)", "systemd_state": "degraded",
                     "failed_units": ["lxc@android.service"], "lxc_android": "failed (no real vendor)",
                     "compositor": "drm/pixman", "altura_shell_layout": "phone", "shell_alive": True,
                     "phosh_session": "pass", "screenshots": ["qemu-altura-phone.png", "qemu-phosh.png"],
                     "userdata_outside_altura_unchanged": True, "f2fs_fsck_clean_after_shutdown": True,
                     "protected_partitions_unchanged": True, "protected_partitions_ro_in_guest": True},
            "boot49": {"systemd_state": "degraded", "target": "multi-user", "blocking": True}}


class MarkerParsing(unittest.TestCase):
    def test_boot1_fixture_markers(self):
        m = bt.parse_serial(fixture("boot1-altura-serial.log"))
        keys = [k for k, _ in m["init"]]
        self.assertEqual(keys[0], "start")
        self.assertIn("switch_root", keys)
        self.assertLess(keys.index("ro_parts"), keys.index("userdata_probe"))
        self.assertEqual(m["init_first"]["switch_root"], "/sbin/init")
        self.assertEqual(m["bt"]["shell_ready"].split()[0], "layout=phone")
        self.assertEqual(m["bt"]["shell_alive"], "yes")
        self.assertTrue(m["bt"]["cmdline_overlay"].startswith("ok"))
        ok, bad = bt.ro_parts_ok(m["bt"]["ro_parts"])
        self.assertTrue(ok, bad)
        self.assertIn("done", m["bt"])

    def test_first_value_wins_and_noise_is_ignored(self):
        text = ("[ 1.0] altura-init: ALTURA-INIT start 1.0\r\n"
                "garbage ALTURA-BT\n"
                "\x00ALTURA-BT systemd_ready degraded\n"
                "ALTURA-BT systemd_ready running\n"
                "[ 2.0] altura-init: ALTURA-INIT-TEST reached\n")
        m = bt.parse_serial(text)
        self.assertEqual(m["bt"]["systemd_ready"], "degraded")
        self.assertEqual(m["init_first"], {"start": "1.0"})
        self.assertIn("reached", m["test"])

    def test_recorded_qemu49_logs(self):
        p1 = bt.parse_serial(fixture("p1-serial.log"))
        self.assertIn("start", p1["init_first"])
        self.assertIn("reached", p1["test"])
        self.assertIn("skip_initramfs", p1["test"]["cmdline"])
        p2 = bt.parse_serial(fixture("p2-serial.log"))
        self.assertNotIn("start", p2["init_first"])
        self.assertIn("reached", p2["test"])
        self.assertRegex(p2["test"]["root"], r"^/dev/(vda\d+|root) ext4")
        p4 = bt.parse_serial(fixture("p4-serial.log"))
        self.assertEqual(p4["p4"]["result"], "pass")
        self.assertEqual(p4["p4"]["write_open"], "refused-eperm")
        self.assertEqual(p4["p4"]["wholedisk_read"], "refused-eperm")
        self.assertEqual(p4["p4"]["partition_read"], "ok")

    def test_ro_parts(self):
        allro = " ".join(f"{n}=1" for n in mtd.PROTECTED) + " userdata=0"
        self.assertTrue(bt.ro_parts_ok(allro)[0])
        self.assertTrue(bt.ro_parts_ok(allro.replace("rrecord=1", "rrecord=0"))[0])
        ok, bad = bt.ro_parts_ok(allro.replace("nvme=1", "nvme=0"))
        self.assertFalse(ok)
        self.assertEqual(bad, ["nvme"])
        self.assertFalse(bt.ro_parts_ok("")[0])
        self.assertFalse(bt.ro_parts_ok(allro.replace(" misc=1", ""))[0])


class CommandLineAndDeadlines(unittest.TestCase):
    def test_cmdline_order(self):
        c = bt.guest_cmdline("UUID-1")
        self.assertTrue(c.startswith(bt.D3_ARGS))
        for w in ("skip_initramfs", "root=PARTUUID=UUID-1", "init=/init", "console=ttyS0",
                  "androidboot.serialno=ABC123", "androidboot.selinux=enforcing", "loglevel=4",
                  "altura.boottest=1", *bt.CGROUP_ARGS):
            self.assertIn(w, c.split())
        self.assertTrue(c.endswith("console=ttyAMA0"))
        self.assertLess(c.index("console=tty0 "), c.index("console=ttyAMA0"))

    def test_kernel49_cmdline_relies_on_cmdline_extend(self):
        c = bt.guest_cmdline("U", kernel49=True)
        self.assertNotIn("SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE", c)
        with open(os.path.join(REPO, "mobile/y9-os/qemu/qemu49.fragment")) as fh:
            frag = fh.read()
        self.assertIn(f'CONFIG_CMDLINE="{bt.D3_ARGS}"', frag)
        self.assertIn("CONFIG_CMDLINE_EXTEND=y", frag)
        self.assertIn("CONFIG_EMBEDDED_INITRAMFS_OVERRIDES_SKIP=y", frag)
        self.assertIn("CONFIG_CGROUP_DEVICE=y", frag)

    def test_deadlines_scale_only_under_tcg(self):
        self.assertEqual(bt.deadline("systemd_ready", True, 6), bt.DEADLINES["systemd_ready"])
        self.assertEqual(bt.deadline("systemd_ready", False, 6), 6 * bt.DEADLINES["systemd_ready"])
        order = ["init_start", "switch_root", "systemd_ready", "shell_ready", "shell_alive", "done", "poweroff"]
        vals = [bt.DEADLINES[k] for k in order]
        self.assertEqual(vals, sorted(vals))


class Cpio(unittest.TestCase):
    def test_roundtrip_and_strip_init(self):
        es = [bt.d("dev"), bt.chardev("dev/console", 5, 1), bt.d("root", 0o700), bt.f("init", "#!/bin/sh\n", 0o755),
              bt.f("altura/bin/busybox", b"\x7fELF fake", 0o755)]
        data = bt.write_cpio(es, mtime=0)
        self.assertEqual(data, bt.write_cpio(es, mtime=0))
        back = {e["name"]: e for e in bt.read_cpio(data)}
        self.assertEqual(back["dev/console"]["rdevmajor"], 5)
        self.assertEqual(back["init"]["data"], b"#!/bin/sh\n")
        with tempfile.TemporaryDirectory() as t:
            src, dst = os.path.join(t, "a.cpio"), os.path.join(t, "b.cpio")
            with open(src, "wb") as fh:
                fh.write(data + data[:0])
            bt.strip_init(src, dst)
            with open(dst, "rb") as fh:
                names = {e["name"]: e for e in bt.read_cpio(fh.read())}
            self.assertNotIn("init", names)
            self.assertEqual(names["root"]["mode"] & 0o7777, 0o700)
            self.assertEqual(names["dev/console"]["mode"] & 0o170000, 0o020000)
            bt.extract_busybox(src, os.path.join(t, "bb"))
            with open(os.path.join(t, "bb"), "rb") as fh:
                self.assertEqual(fh.read(), b"\x7fELF fake")

    def test_concatenated_archives(self):
        a = bt.write_cpio([bt.f("init", "x")], mtime=0)
        b = bt.write_cpio([bt.f("altura/test/modules.list", "virtio_blk\n")], mtime=0)
        names = [e["name"] for e in bt.read_cpio(a + b)]
        self.assertEqual(names, ["init", "altura/test/modules.list"])

    def test_cpio_tool_reads_ours(self):
        if not shutil.which("cpio"):
            self.skipTest("cpio not installed")
        data = bt.write_cpio([bt.d("dev"), bt.chardev("dev/console", 5, 1), bt.f("init", "x", 0o755)], mtime=0)
        r = subprocess.run(["cpio", "-it"], input=data, capture_output=True)
        self.assertEqual(r.stdout.decode().split(), ["dev", "dev/console", "init"])


class Disk(unittest.TestCase):
    def test_layout_names(self):
        self.assertEqual(mtd.NAMES, LAYOUT_5_2_4)
        self.assertNotIn("userdata", mtd.PROTECTED)
        self.assertEqual(set(mtd.RW_ALLOWED), {"bootfail_info", "rrecord", "userdata"})

    @unittest.skipUnless(shutil.which("sfdisk"), "sfdisk not installed")
    def test_create_and_hash(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "disk.img")
            tab = mtd.create_disk(p, userdata_mib=16)
            self.assertEqual(sorted(tab), sorted(LAYOUT_5_2_4))
            self.assertEqual([n for n, _ in sorted(tab.items(), key=lambda kv: kv[1]["index"])], LAYOUT_5_2_4)
            self.assertLess(os.stat(p).st_blocks * 512, os.path.getsize(p))   # sparse
            h1 = mtd.hash_partitions(p)
            self.assertEqual(set(h1), set(mtd.PROTECTED))
            self.assertEqual(h1, mtd.hash_partitions(p))
            q = os.path.join(t, "disk2.img")
            mtd.create_disk(q, userdata_mib=16)
            self.assertEqual(h1, mtd.hash_partitions(q))   # seeded: reproducible
            with open(p, "r+b") as fh:
                fh.seek(tab["nvme"]["offset"] + 100)
                fh.write(b"X")
            self.assertEqual(mtd.compare_hashes(h1, mtd.hash_partitions(p)), ["nvme"])
            if shutil.which("mkfs.erofs"):
                with open(p, "rb") as fh:
                    fh.seek(tab["vendor_a"]["offset"] + 1024)
                    self.assertEqual(fh.read(4), b"\xe2\xe1\xf5\xe0")

    def test_fsck_output_classification(self):
        self.assertTrue(mtd.fsck_output_clean(0, "Info: ... Done: 0.1 secs\n"))
        self.assertFalse(mtd.fsck_output_clean(0, "[FSCK] Unreachable nat entries   [Fail] [0x1]"))
        self.assertFalse(mtd.fsck_output_clean(1, ""))
        # what fsck.f2fs 1.16 prints for a clean (even a freshly made) image
        clean = ("[FSCK] free segment_count matched with CP             [Ok..] [0x3cd]\n"
                 "[FSCK] next block offset is free                      [Ok..]\n"
                 "[FSCK] fixing SIT types\n"
                 "[FSCK] other corrupted bugs                           [Ok..]\n\nDone: 1.3 secs\n")
        self.assertTrue(mtd.fsck_output_clean(0, clean))
        self.assertFalse(mtd.fsck_output_clean(0, clean + "[FSCK] other corrupted bugs   [Fail]\n"))
        self.assertFalse(mtd.fsck_output_clean(0, clean + "[ASSERT] (fsck_chk_inode_blk) Invalid inode\n"))


class Results(unittest.TestCase):
    def test_schema_from_runner(self):
        class A:
            initramfs_test_json = None
            kernel49_json = None
        t = bt.BootTest(A())
        t.details["host_checks"] = {"after boot 1": {"protected_partitions_unchanged": True,
                                                     "userdata_outside_altura_unchanged": True,
                                                     "f2fs_fsck_clean": True}}
        b1 = {"systemd_state": "degraded", "failed_units": ["lxc@android.service"], "kernel": "6.12.117",
              "compositor": "backend=drm renderer=pixman", "altura_shell_layout": "phone", "shell_alive": True,
              "lxc_android": "failed/failed/exec-condition", "ro_parts_ok": True,
              "screenshot": {"file": "qemu-altura-phone.png", "ok": True}}
        b2 = {"phosh_session": "pass", "ro_parts_ok": True, "screenshot": {"file": "qemu-phosh.png", "ok": True}}
        b3 = {"systemd_state": "degraded", "target": "multi-user"}
        res = t.results(b1, b2, b3)
        self.assertEqual(set(res), QEMU_RESULTS_KEYS)
        self.assertEqual(set(res["boot"]), BOOT_KEYS)
        self.assertEqual(set(res["boot49"]), BOOT49_KEYS)
        self.assertEqual(res["boot"]["compositor"], "drm/pixman")
        self.assertTrue(res["boot49"]["blocking"])
        self.assertIn("(Debian, QEMU only)", res["boot"]["kernel"])
        # without initramfs and kernel49 results nothing may pass
        probs = bt.results_problems(res)
        self.assertTrue(any("S1-S14" in p for p in probs))
        self.assertTrue(any("kernel49_skip_initramfs" in p for p in probs))

    def test_passing_sample_and_each_failure(self):
        good = passing_results()
        self.assertEqual(bt.results_problems(good), [])
        mutations = [
            ("initramfs_scenarios", "S7", "fail"), (None, "protected_partitions_unchanged", False),
            (None, "kernel49_cgroup_devices", "fail"), (None, "kernel49_skip_initramfs", "fail"),
            ("boot", "systemd_state", "failed"), ("boot", "altura_shell_layout", "desktop"),
            ("boot", "shell_alive", False), ("boot", "phosh_session", "fail"),
            ("boot", "f2fs_fsck_clean_after_shutdown", False), ("boot", "protected_partitions_ro_in_guest", False),
            ("boot", "userdata_outside_altura_unchanged", False), ("boot", "screenshots", []),
            ("boot49", "target", "none"), ("boot49", "systemd_state", "failed")]
        for sect, key, val in mutations:
            r = json.loads(json.dumps(good))
            (r if sect is None else r[sect])[key] = val
            self.assertTrue(bt.results_problems(r), f"{sect}.{key}={val!r} must fail")
        r = json.loads(json.dumps(good))
        del r["initramfs_scenarios"]["S13"]
        self.assertTrue(bt.results_problems(r))
        r["initramfs_scenarios"].update({"S13a": "pass", "S13b": "pass"})
        self.assertEqual(bt.results_problems(r), [])

    def test_normalise_scenarios(self):
        self.assertEqual(bt.normalise_scenarios({"scenarios": {"S1": {"result": "pass"}, "S2": False}}),
                         {"S1": "pass", "S2": "fail"})
        self.assertEqual(bt.normalise_scenarios({"S3": True, "result": "pass"}), {"S3": "pass"})
        self.assertEqual(bt.normalise_scenarios({"scenarios": [{"id": "S4", "passed": True}]}), {"S4": "pass"})

    def test_screenshot_check(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("Pillow not installed")
        with tempfile.TemporaryDirectory() as t:
            black = os.path.join(t, "black.png")
            _png(black, 1080, 2340, lambda x, y: (0, 0, 0))
            self.assertFalse(bt.screenshot_ok(black)[0])
            busy = os.path.join(t, "busy.png")
            _png(busy, 1080, 2340, lambda x, y: ((x * 7) % 256, (y * 3) % 256, ((x + y) * 5) % 256))
            self.assertTrue(bt.screenshot_ok(busy)[0], bt.screenshot_ok(busy)[1])
            small = os.path.join(t, "small.png")
            _png(small, 800, 600, lambda x, y: ((x * 7) % 256, (y * 3) % 256, 9))
            self.assertFalse(bt.screenshot_ok(small)[0])


def _png(path, w, h, px):
    rows = b"".join(b"\0" + bytes(c for x in range(w) for c in px(x, y)) for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(rows, 1)) + chunk(b"IEND", b""))


class GuestScripts(unittest.TestCase):
    def read(self, rel):
        with open(os.path.join(REPO, rel)) as fh:
            return fh.read()

    def test_reporter_is_inert_without_boottest_arg(self):
        src = self.read("mobile/y9-os/qemu/boottest")
        self.assertIn('*" altura.boottest=1 "*) ;;', src)
        self.assertIn("/dev/ttyAMA0", src)
        for key in ("kernel", "os_release", "boot_env", "root_source", "cmdline_overlay", "systemd_ready",
                    "failed_units", "lxc_android", "container_guard", "selinux", "ro_parts", "compositor",
                    "session", "shell_ready", "shell_alive", "done"):
            self.assertRegex(src, r"\bbt \"?%s\"? " % re.escape(key), key)
        if not os.path.exists("/proc/cmdline") or "altura.boottest=1" in open("/proc/cmdline").read():
            self.skipTest("host command line not usable for this check")
        r = subprocess.run(["sh", os.path.join(REPO, "mobile/y9-os/qemu/boottest")], capture_output=True,
                           text=True, timeout=30)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_phosh_liveness_needs_the_shell_process(self):
        # The phosh liveness check must not take phoc's or capsh's command lines (which contain
        # "phosh") for a running shell; only a process named phosh counts.
        src = self.read("mobile/y9-os/qemu/boottest")
        assign = re.search(r"^\s*(match=-x pat=phosh)$", src, re.M)
        check = re.search(r'^(if pgrep -u "\$USER_NAME" "\$match" "\$pat" .*)$', src, re.M)
        self.assertTrue(assign and check)
        if not shutil.which("pgrep"):
            self.skipTest("no pgrep")
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        snippet = "USER_NAME=$(id -un)\n%s\n%s\necho $alive\n" % (assign.group(1), check.group(1))

        def alive():
            return subprocess.run(["sh", "-c", snippet], capture_output=True, text=True).stdout.strip()

        # phoc started by phosh-session: the command line names phosh, the process is not phosh
        decoy = subprocess.Popen(["sh", "-c", "sleep 30; :", "phoc", "-C", "/etc/phosh/phoc.ini",
                                  "--session=phosh"])
        self.addCleanup(decoy.wait)
        self.addCleanup(decoy.kill)
        time.sleep(0.2)
        old = subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", "phosh"], capture_output=True)
        self.assertEqual(old.returncode, 0, "the decoy must fool the old -f pattern")
        self.assertEqual(alive(), "no")
        shell = os.path.join(tmp, "phosh")
        shutil.copy(shutil.which("sleep"), shell)
        real = subprocess.Popen([shell, "30"])
        self.addCleanup(real.wait)
        self.addCleanup(real.kill)
        time.sleep(0.2)
        self.assertEqual(alive(), "yes")

    def test_guest_scripts_never_write_block_devices(self):
        for rel in ("mobile/y9-os/qemu/boottest", "scripts/y9-os/cgroup-devices-test.sh"):
            src = self.read(rel)
            code = "\n".join(ln for ln in src.splitlines() if not ln.lstrip().startswith("#"))
            self.assertNotRegex(code, r"\bof=", rel)
            self.assertNotRegex(code, r">\s*/dev/(vd|sd|mmcblk|block)", rel)
            self.assertNotRegex(code, r"\b(mkfs|blkdiscard|sgdisk|parted|fastboot)\b", rel)
            self.assertNotIn("recovery", code.replace("lxc", ""), rel)

    def test_p4_script_rules(self):
        src = self.read("scripts/y9-os/cgroup-devices-test.sh")
        self.assertIn("lxc\\.cgroup\\.devices\\.deny", src)
        self.assertIn('echo "b $MAJMIN rwm"', src)
        self.assertIn("Operation not permitted", src)
        self.assertIn('exec 3<>"$PART"', src)
        self.assertEqual(bt.lxc_deny_lines_text(bt.D10_L6_CONF), ["b *:* w"])

    def test_fake_vendor_is_labelled(self):
        src = self.read("mobile/y9-os/qemu/fake-vendor/build.prop")
        self.assertTrue(src.startswith("# FAKE"))
        self.assertNotIn("fingerprint", src)

    def test_lock_pins(self):
        src = self.read("mobile/y9-os/qemu/kernel49.lock")
        self.assertIn("KERNEL49_BRANCH=deprecated/android-4.9-q", src)
        self.assertIn("KERNEL49_COMMIT=f9b8314c64640cd10c7b14ce9d2a11a0dc02a941", src)
        self.assertRegex(src, r"KERNEL49_TREEHASH=[0-9a-f]{64}")
        self.assertIn("KERNEL49_PATCH=mobile/y9-kernel/patches/0001-init-run-built-in-initramfs-despite-skip_initramfs.patch", src)

    def test_shell_syntax(self):
        for rel in ("mobile/y9-os/qemu/boottest", "scripts/y9-os/cgroup-devices-test.sh",
                    "scripts/y9-os/build-qemu-kernel.sh", "scripts/y9-os/fetch-sources.sh"):
            sh = "bash" if rel.endswith((".sh",)) and "cgroup" not in rel else "sh"
            r = subprocess.run([sh, "-n", os.path.join(REPO, rel)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, rel + r.stderr)
        if shutil.which("shellcheck"):
            for rel, dialect in (("mobile/y9-os/qemu/boottest", "sh"), ("scripts/y9-os/cgroup-devices-test.sh", "sh"),
                                 ("scripts/y9-os/build-qemu-kernel.sh", "bash"),
                                 ("scripts/y9-os/fetch-sources.sh", "bash")):
                r = subprocess.run(["shellcheck", "-s", dialect, os.path.join(REPO, rel)], capture_output=True,
                                   text=True)
                self.assertEqual(r.returncode, 0, rel + r.stdout)


if __name__ == "__main__":
    unittest.main()

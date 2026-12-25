"""Altura OS Mobile (Y9) release assembly (scripts/y9-os/release_assets.py): refusals on any failed
check, the BOOT_TEST_RESULT placeholder, the 2 GiB guard, forbidden assets (plan-B image,
tests-modules.cpio, the 4.9 QEMU kernel) and never a positive "tested on a phone" claim.
Standard library only.

    python3 -m unittest discover -s tests/y9os -p 'test_release_assets.py'
"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ra = _load("y9_release_assets_under_test", "scripts/y9-os/release_assets.py")
N = "AlturaOS-Mobile-Y9-1.0"


def rd(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def passing_qemu():
    return {"format": 1, "initramfs_scenarios": {f"S{i}": "pass" for i in range(1, 15)},
            "protected_partitions_unchanged": True, "kernel49_skip_initramfs": "pass",
            "kernel49_cgroup_devices": "pass",
            "boot": {"kernel": "6.12.117+deb13-arm64 (Debian, QEMU only)", "systemd_state": "degraded",
                     "failed_units": ["lxc@android.service"], "lxc_android": "failed (no real vendor)",
                     "compositor": "drm/pixman", "altura_shell_layout": "phone", "shell_alive": True,
                     "phosh_session": "pass", "screenshots": ["qemu-altura-phone.png", "qemu-phosh.png"],
                     "userdata_outside_altura_unchanged": True, "f2fs_fsck_clean_after_shutdown": True,
                     "protected_partitions_unchanged": True, "protected_partitions_ro_in_guest": True},
            "boot49": {"systemd_state": "degraded", "target": "multi-user", "blocking": True}}


def passing_k49():
    return {"format": 1, "result": "pass", "kernel49_skip_initramfs": "pass", "kernel49_cgroup_devices": "pass",
            "checks": {"P1": {"pass": True}, "P2": {"pass": True}, "P4": {"pass": True}}}


class Tree:
    """A fake repo and fake artifact directories, as the publish job sees them."""

    def __init__(self, root):
        self.root = root
        self.repo = os.path.join(root, "repo")
        w = self.write
        w("repo/mobile/y9-os/VERSION", "1.0\n")
        w("repo/docs/releases/altura-os-y9-1.0.md", "# Altura OS Mobile 1.0\n\n> BOOT_TEST_RESULT\n\nMore text.\n")
        shutil.copytree(os.path.join(REPO, "mobile", "y9-kernel"), os.path.join(self.repo, "mobile", "y9-kernel"),
                        ignore=shutil.ignore_patterns("*.img"))
        w("repo/mobile/y9-os/initramfs/pins.txt", "SNAPSHOT=x\n")
        self.dirs = {k: os.path.join(root, k) for k in ("kernel", "initramfs", "initramfs-test", "qemu49",
                                                        "boottest", "rootfs", "zips", "sources")}
        for f in (f"{N}-install.zip", f"{N}-rootfs-part1.zip", f"{N}-rootfs-part2.zip", f"{N}-to-android.zip",
                  f"{N}-to-altura.zip", f"{N}-remove.zip", "altura-y9-pc.sh"):
            w(f"zips/{f}", "zip " + f)
        w("zips/installer-gate.txt", "checks ...\nRESULT: PASS\n")
        for f in (f"{N}-kernel.img", "config-4.9.148-altura-os", "halium-check.txt", "altura-y9-os-1.0-changes.tar.gz"):
            w(f"kernel/{f}", "k " + f)
        w("kernel/kernel-build.json", json.dumps({"release": "4.9.148-altura-os", "initramfs_compression": "lz4"}))
        w(f"initramfs/{N}-initramfs.cpio", "cpio")
        w("initramfs/tests-modules.cpio", "test only")
        w(f"initramfs/{N}-planb-recovery_ramdisk.img", "plan b")
        w("initramfs-test/initramfs-test.json", json.dumps({"scenarios": {f"S{i}": "pass" for i in range(1, 15)}}))
        w("initramfs-test/serial-S1.log", "log")
        w("qemu49/kernel49-test.json", json.dumps(passing_k49()))
        w("qemu49/Image-4.9-qemu", "test kernel")
        w("boottest/qemu-results.json", json.dumps(passing_qemu()))
        w("boottest/qemu-altura-phone.png", "png")
        w("boottest/qemu-phosh.png", "png")
        w("boottest/serial-boot1-altura.log", "log")
        w("rootfs/rootfs-check.json", json.dumps({"result": "pass", "rootfs_img": {"size": 6442450944, "sha256": "ab" * 32}}))
        w("rootfs/rootfs-packages.txt", "android-system-gsi-28\t9.0.0+r47.test\tarm64\tandroid-system-gsi-28\t9.0.0+r47.test\n")
        w("sources/android_kernel_huawei_kirin710-9-259fed3e43b6edada452e43cf008da7c86160277.tar.gz", "src")
        w("sources/initramfs-sources.tar", "src")
        w("sources/rootfs-sources-part1.tar", "src")
        w("sources/SOURCES.txt", "sources")
        self.out = os.path.join(root, "out")
        self.notes = os.path.join(root, "notes.md")

    def write(self, rel, text):
        p = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as fh:
            fh.write(text)

    def jset(self, rel, fn):
        p = os.path.join(self.root, rel)
        with open(p) as fh:
            d = json.load(fh)
        fn(d)
        with open(p, "w") as fh:
            json.dump(d, fh)

    def args(self):
        a = ["--repo", self.repo, "--out", self.out, "--notes-out", self.notes,
             "--run-url", "https://github.com/example/repo/actions/runs/1"]
        for k, v in self.dirs.items():
            a += [f"--{k}-dir", v]
        return a

    def run(self):
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            rc = ra.main(self.args())
        return rc, buf.getvalue()


class ReleaseAssets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="y9-ra-")
        self.t = Tree(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def refuses(self, needle=None):
        with self.assertRaises(SystemExit) as cm:
            self.t.run()
        if needle:
            self.assertIn(needle, str(cm.exception))
        self.assertFalse(os.path.exists(os.path.join(self.t.out, "SHA256SUMS")))
        return str(cm.exception)

    def test_happy_path(self):
        rc, out = self.t.run()
        self.assertEqual(rc, 0)
        names = sorted(os.listdir(self.t.out))
        for n in (f"{N}-install.zip", f"{N}-rootfs-part2.zip", f"{N}-kernel.img", f"{N}-initramfs.cpio",
                  "build-info.json", "qemu-results.json", "qemu-logs.zip", "SHA256SUMS", "SOURCES.txt",
                  "qemu-altura-phone.png", "qemu-phosh.png", "rootfs-packages.txt", "altura-y9-pc.sh"):
            self.assertIn(n, names)
        for n in names:
            self.assertFalse(ra.forbidden(n), n)
        self.assertNotIn("tests-modules.cpio", names)
        self.assertFalse(any("planb" in n or n.startswith("Image-4.9") for n in names))
        sums = rd(os.path.join(self.t.out, "SHA256SUMS")).splitlines()
        self.assertEqual(sorted(line.split("  ")[1] for line in sums), [n for n in names if n != "SHA256SUMS"])
        info = json.loads(rd(os.path.join(self.t.out, "build-info.json")))
        self.assertIs(info["boot_tested_on_phone"], False)
        self.assertEqual(info["tag"], "altura-os-y9-1.0")
        self.assertTrue(info["boot_test_result"].startswith(ra.FIXED_SENTENCE))
        self.assertEqual(info["kernel"]["source_commit"], "259fed3e43b6edada452e43cf008da7c86160277")
        self.assertEqual(info["kernel"]["toolchain_commit"], "a9b70fc1b59747d1334677e539b2ef4c752a59a1")
        self.assertEqual(info["kernel"]["initramfs_compression"], "lz4")
        self.assertEqual(info["rootfs"]["android_image"]["version"], "9.0.0+r47.test")
        self.assertEqual(info["qemu"], passing_qemu())
        self.assertEqual(info["workflow_run"], "https://github.com/example/repo/actions/runs/1")
        notes = rd(self.t.notes)
        self.assertNotIn("> BOOT_TEST_RESULT\n", notes)
        line = [ln for ln in notes.splitlines() if ln.startswith("> ")][0]
        self.assertTrue(line.startswith("> " + ra.FIXED_SENTENCE))
        for claim in (ra.CLAIM5, ra.CLAIM6, ra.CLAIM7):
            self.assertIn(claim, line)
        self.assertIn('systemd reached "degraded" with failed units lxc@android.service', line)
        self.assertIn("More text.", notes)
        for text in (notes, json.dumps(info), out):
            self.assertEqual(ra.positive_phone_claims(text), [])

    def test_rootfs_hash_from_install_zip(self):
        import zipfile
        bj = {"format": 1, "entries": {"rootfs.img": {"size": 6442450944, "sha256": "cd" * 32, "pieces": 48}}}
        with zipfile.ZipFile(os.path.join(self.tmp, "zips", f"{N}-install.zip"), "w") as z:
            z.writestr("altura/build.json", json.dumps(bj))
        self.assertEqual(self.t.run()[0], 0)
        info = json.loads(rd(os.path.join(self.t.out, "build-info.json")))
        self.assertEqual(info["rootfs"]["sha256"], "cd" * 32)
        self.assertEqual(info["rootfs"]["size"], 6442450944)

    def test_refuses_failed_scenario(self):
        self.t.jset("initramfs-test/initramfs-test.json", lambda d: d["scenarios"].update({"S10": "fail"}))
        self.refuses("S1-S14")

    def test_refuses_failed_kernel49(self):
        def f(d):
            d["checks"]["P4"]["pass"] = False
            d["result"] = "fail"
        self.t.jset("qemu49/kernel49-test.json", f)
        self.refuses("P4")

    def test_refuses_failed_boot_and_p3(self):
        self.t.jset("boottest/qemu-results.json", lambda d: d["boot49"].update({"target": "none"}))
        self.refuses("P3")
        self.t.jset("boottest/qemu-results.json", lambda d: d.update(passing_qemu()))
        self.t.jset("boottest/qemu-results.json", lambda d: d["boot"].update({"phosh_session": "fail"}))
        self.refuses("phosh")

    def test_refuses_failed_rootfs_and_gate(self):
        self.t.jset("rootfs/rootfs-check.json", lambda d: d.update({"result": "fail"}))
        self.refuses("rootfs")
        self.t.jset("rootfs/rootfs-check.json", lambda d: d.update({"result": "pass"}))
        self.t.write("zips/installer-gate.txt", "RESULT: FAIL\n")
        self.refuses("installer gate")
        os.unlink(os.path.join(self.tmp, "zips/installer-gate.txt"))
        self.refuses("installer-gate.txt")

    def test_refuses_missing_json(self):
        os.unlink(os.path.join(self.tmp, "boottest/qemu-results.json"))
        self.refuses("qemu-results.json")

    def test_placeholder_must_be_unique(self):
        self.t.write("repo/docs/releases/altura-os-y9-1.0.md", "no placeholder\n")
        self.refuses("BOOT_TEST_RESULT")

    def test_two_gib_guard(self):
        p = os.path.join(self.tmp, "zips", f"{N}-rootfs-part2.zip")
        with open(p, "wb") as fh:
            fh.truncate(ra.ASSET_LIMIT + 1)
        self.refuses("2 GiB")

    def test_forbidden_names(self):
        for n in (f"{N}-planb-recovery_ramdisk.img", "tests-modules.cpio", "Image-4.9-qemu",
                  "Image-4.9-qemu-noinit"):
            self.assertTrue(ra.forbidden(n), n)
        for n in (f"{N}-kernel.img", f"{N}-initramfs.cpio", "qemu-results.json", "SHA256SUMS"):
            self.assertFalse(ra.forbidden(n), n)

    def test_tag_and_version(self):
        a = self.t.args() + ["--tag", "altura-os-y9-2.0"]
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stdout(io.StringIO()):
                ra.main(a)

    def test_sentence_only_has_passed_facts(self):
        q = passing_qemu()
        q["kernel49_cgroup_devices"] = "fail"
        s = ra.boot_test_sentence(q)
        self.assertTrue(s.startswith(ra.FIXED_SENTENCE))
        self.assertNotIn(ra.CLAIM7, s)
        self.assertIn(ra.CLAIM6, s)
        q = passing_qemu()
        q["boot"]["shell_alive"] = False
        self.assertNotIn("phone layout", ra.boot_test_sentence(q))
        q = passing_qemu()
        q["initramfs_scenarios"]["S2"] = "fail"
        s = ra.boot_test_sentence(q)
        self.assertNotIn(ra.CLAIM5, s)
        self.assertNotIn(ra.CLAIM6, s)
        self.assertEqual(ra.boot_test_sentence({}), ra.FIXED_SENTENCE)

    def test_phone_claim_detector(self):
        self.assertEqual(ra.positive_phone_claims(ra.FIXED_SENTENCE), [])
        self.assertTrue(ra.positive_phone_claims("It was tested on a phone."))
        self.assertTrue(ra.positive_phone_claims("Altura works on the Y9 now."))
        self.assertEqual(ra.positive_phone_claims("It was not tested on a phone."), [])
        self.assertEqual(ra.positive_phone_claims("This has never been tested on any phone."), [])

    def test_gate_parsing(self):
        self.assertTrue(ra.installer_gate_passed("x\nRESULT: PASS\n"))
        self.assertTrue(ra.installer_gate_passed('{"result": "pass"}'))
        self.assertFalse(ra.installer_gate_passed("RESULT: PASS\nRESULT: FAIL\n"))
        self.assertFalse(ra.installer_gate_passed("all fine\n"))
        self.assertTrue(ra.installer_gate_passed("installer zips OK: 5 zips; writes only the kernel partition\n"))
        self.assertFalse(ra.installer_gate_passed("::error::installer check: x\ninstaller zips OK: 5 zips\n"))


if __name__ == "__main__":
    unittest.main()

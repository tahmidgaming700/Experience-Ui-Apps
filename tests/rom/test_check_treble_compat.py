"""Self-test for scripts/rom/check-treble-compat.py using synthetic ext4 images.

Builds a miniature Android 11 system-as-root GSI and small vendor trees with mke2fs -d
and checks each named rule in both directions, the --expect exit codes, the GPT-wrapped
vendor image path and the directory input path.
Run: python3 -m unittest discover -s tests/rom
"""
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
SCRIPT = os.path.join(HERE, "..", "..", "scripts", "rom", "check-treble-compat.py")

FRAMEWORK_MANIFEST = """<manifest version="2.0" type="framework">
    <hal format="hidl">
        <name>android.hidl.manager</name>
        <transport>hwbinder</transport>
        <version>1.2</version>
        <interface><name>IServiceManager</name><instance>default</instance></interface>
        <fqname>@1.2::IServiceManager/default</fqname>
    </hal>
    <hal format="hidl">
        <name>android.frameworks.sensorservice</name>
        <transport>hwbinder</transport>
        <version>1.0</version>
        <interface><name>ISensorManager</name><instance>default</instance></interface>
    </hal>
</manifest>
"""
FRAGMENT = """<manifest version="1.0" type="framework">
    <hal format="hidl">
        <name>android.hidl.allocator</name>
        <transport>hwbinder</transport>
        <fqname>@1.0::IAllocator/ashmem</fqname>
    </hal>
</manifest>
"""


def touch(root, rel, content=b"x"):
    p = os.path.join(root, rel.lstrip("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(content if isinstance(content, bytes) else content.encode())


def build_gsi(root):
    touch(root, "/init", b"#!init")
    touch(root, "/system/build.prop", "ro.build.version.sdk=30\nro.build.version.release=11\n"
          "ro.system.build.version.release=11\nro.product.cpu.abilist=arm64-v8a\nro.treble.enabled=true\n"
          "ro.experience.version=1.0.1\n")
    for v in ("28.0", "29.0", "30.0"):
        touch(root, f"/system/etc/selinux/mapping/{v}.cil", "(typeattribute x)")
    touch(root, "/system/etc/selinux/mapping/29.0.compat.cil", "")
    for level in ("3", "4", "5"):
        touch(root, f"/system/etc/vintf/compatibility_matrix.{level}.xml",
              f'<compatibility-matrix version="1.0" type="framework" level="{level}"></compatibility-matrix>')
    touch(root, "/system/etc/vintf/compatibility_matrix.legacy.xml",
          '<compatibility-matrix version="1.0" type="framework" level="legacy"></compatibility-matrix>')
    touch(root, "/system/etc/vintf/manifest.xml", FRAMEWORK_MANIFEST)
    touch(root, "/system/etc/vintf/manifest/android.hidl.allocator@1.0-service.xml", FRAGMENT)
    # "current" VNDK as a flattened APEX directory: the version is in its manifest.
    touch(root, "/system/system_ext/apex/com.android.vndk.current/apex_manifest.pb", b"\x0a\x14com.android.vndk.v30\x10\x01")
    touch(root, "/system/system_ext/apex/com.android.vndk.v29.apex", b"not a zip, version comes from the name")
    # An .apex file named "current": version read from the zip member.
    apex = os.path.join(root, "system/apex/com.android.vndk.current.apex")
    os.makedirs(os.path.dirname(apex), exist_ok=True)
    with zipfile.ZipFile(apex, "w") as z:
        z.writestr("apex_manifest.pb", b"\x0a\x14com.android.vndk.v30\x10\x01")


def matrix(hals, vndk="30"):
    body = "".join(
        f'<hal format="hidl" optional="{opt}"><name>{name}</name><version>{ver}</version>'
        f"<interface><name>{iface}</name><instance>{inst}</instance></interface></hal>"
        for name, ver, iface, inst, opt in hals)
    ndk = f"<vendor-ndk><version>{vndk}</version></vendor-ndk>" if vndk else ""
    return f'<compatibility-matrix version="2.0" type="device">{body}{ndk}</compatibility-matrix>'


GOOD_HALS = [("android.hidl.manager", "1.0", "IServiceManager", "default", "false"),
             ("android.hidl.allocator", "1.0", "IAllocator", "ashmem", "false"),
             ("android.frameworks.sensorservice", "1.0", "ISensorManager", "default", "false"),
             ("android.not.shipped", "1.0", "IThing", "default", "true")]


def build_vendor(root, sdk="30", sepolicy="30.0", vndk="30", level="5", hals=GOOD_HALS, extra_props=""):
    touch(root, "/build.prop", f"ro.vendor.build.version.sdk={sdk}\nro.vendor.build.version.release=11\n"
          f"ro.vendor.product.cpu.abilist=arm64-v8a\n{extra_props}")
    if vndk:
        touch(root, "/default.prop", f"ro.vndk.version={vndk}\n")
    touch(root, "/etc/selinux/plat_sepolicy_vers.txt", sepolicy + "\n")
    target = f' target-level="{level}"' if level else ""
    touch(root, "/etc/vintf/manifest.xml", f'<manifest version="2.0" type="device"{target}>'
          "<hal format=\"hidl\"><name>android.hardware.light</name><transport>hwbinder</transport>"
          "<fqname>@2.0::ILight/default</fqname></hal></manifest>")
    touch(root, "/etc/vintf/compatibility_matrix.xml", matrix(hals, vndk))


def mkimg(tree, image, size="8M"):
    subprocess.run(["mke2fs", "-q", "-t", "ext4", "-b", "4096", "-d", tree, image, size], check=True)


def wrap_gpt(fs_image, out, name="vendor"):
    """Put a filesystem image at 1 MiB inside a disk image with a primary GPT."""
    with open(fs_image, "rb") as f:
        data = f.read()
    first = 2048
    last = first + len(data) // 512 - 1
    entry = bytearray(128)
    entry[0:16] = bytes(range(1, 17))
    entry[16:32] = bytes(range(17, 33))
    struct.pack_into("<QQ", entry, 32, first, last)
    entry[56:56 + 2 * len(name)] = name.encode("utf-16-le")
    header = bytearray(92)
    header[0:8] = b"EFI PART"
    struct.pack_into("<IIIIQQQQ", header, 8, 0x00010000, 92, 0, 0, 1, last + 34, 34, last)
    struct.pack_into("<QII", header, 72, 2, 128, 128)
    with open(out, "wb") as f:
        f.seek(512)
        f.write(header)
        f.seek(1024)
        f.write(entry)
        f.seek(first * 512)
        f.write(data)
        f.write(b"\0" * (34 * 512))


def run(*args):
    return subprocess.run([sys.executable, "-I", SCRIPT, *args], capture_output=True, text=True)


@unittest.skipIf(shutil.which("mke2fs") is None or shutil.which("debugfs") is None, "e2fsprogs missing")
class CheckTrebleCompatTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.mkdtemp()
        tree = os.path.join(cls.base, "gsi-tree")
        build_gsi(tree)
        cls.gsi = os.path.join(cls.base, "system.img")
        mkimg(tree, cls.gsi)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base)

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def vendor_dir(self, **kw):
        tree = os.path.join(self.tmp, f"vendor-{len(os.listdir(self.tmp))}")
        build_vendor(tree, **kw)
        return tree

    def report(self, vendor, *args):
        path = os.path.join(self.tmp, "report.json")
        r = run(self.gsi, vendor, "--report", path, *args)
        with open(path) as f:
            return r, json.load(f)

    def checks(self, rep):
        return {c["check"]: c["ok"] for c in rep["checks"]}

    def test_matching_vendor_image_is_compatible(self):
        img = os.path.join(self.tmp, "vendor.img")
        mkimg(self.vendor_dir(), img, "4M")
        r, rep = self.report(img, "--label", "synthetic")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(rep["verdict"], "compatible")
        self.assertEqual(set(self.checks(rep)), {"treble-version-rule", "sepolicy-mapping", "vndk",
                                                 "framework-matrix", "framework-hals"})
        self.assertTrue(all(self.checks(rep).values()))
        self.assertEqual(rep["gsi"]["vndk_versions"], ["29", "30"])
        self.assertEqual(rep["gsi"]["sepolicy_mapping_versions"], ["28.0", "29.0", "30.0"])
        self.assertEqual(rep["gsi"]["framework_matrix_levels"], ["3", "4", "5"])
        self.assertEqual(rep["gsi"]["layout"], "system-as-root")
        self.assertIn("not a boot test", r.stdout)

    def test_gpt_wrapped_vendor_image(self):
        raw = os.path.join(self.tmp, "vendor.raw")
        mkimg(self.vendor_dir(), raw, "4M")
        disk = os.path.join(self.tmp, "vendor-disk.img")
        wrap_gpt(raw, disk)
        r, rep = self.report(disk)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("GPT partition 'vendor'", rep["vendor"]["source"])

    def test_vendor_directory_input(self):
        r, rep = self.report(self.vendor_dir())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(rep["vendor"]["source"].startswith("directory"))

    def test_newer_vendor_breaks_version_sepolicy_and_matrix_rules(self):
        vendor = self.vendor_dir(sdk="37", sepolicy="202604", vndk=None, level="202604",
                                 hals=GOOD_HALS[:1], extra_props="ro.board.api_level=202604\n")
        r, rep = self.report(vendor)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(rep["verdict"], "incompatible")
        self.assertEqual(self.checks(rep), {"treble-version-rule": False, "sepolicy-mapping": False, "vndk": True,
                                            "framework-matrix": False, "framework-hals": True})
        self.assertEqual(rep["vendor"]["api_level"], 202604)
        self.assertIn("VNDK-less", [c for c in rep["checks"] if c["check"] == "vndk"][0]["detail"])

    def test_expect_controls_the_exit_status(self):
        bad = self.vendor_dir(sepolicy="31.0")
        self.assertEqual(run(self.gsi, bad).returncode, 1)
        self.assertEqual(run(self.gsi, bad, "--expect", "incompatible").returncode, 0)
        self.assertEqual(run(self.gsi, bad, "--expect", "compatible").returncode, 1)
        good = self.vendor_dir()
        self.assertEqual(run(self.gsi, good, "--expect", "compatible").returncode, 0)
        self.assertEqual(run(self.gsi, good, "--expect", "incompatible").returncode, 1)

    def test_unreadable_facts_are_unknown_not_a_confirmed_incompatibility(self):
        # A vendor directory with nothing but an unrelated property: no rule can be evaluated.
        bare = os.path.join(self.tmp, "bare-vendor")
        touch(bare, "/build.prop", "ro.foo=bar\n")
        for extra in ([], ["--expect", "incompatible"], ["--expect", "compatible"],
                      ["--expect", "incompatible", "--expect-failing", "treble-version-rule"]):
            with self.subTest(args=extra):
                path = os.path.join(self.tmp, "bare.json")
                r = run(self.gsi, bare, "--report", path, *extra)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("UNDETERMINED", r.stdout)
                self.assertNotIn("as expected", r.stdout)
                with open(path) as f:
                    rep = json.load(f)
                self.assertEqual(rep["verdict"], "undetermined")
                self.assertEqual({c["check"]: c["state"] for c in rep["checks"]},
                                 dict.fromkeys(["treble-version-rule", "sepolicy-mapping", "vndk", "framework-matrix",
                                                "framework-hals"], "unknown"))
        # One definite failure plus one unknown is still undetermined, not "incompatible as expected".
        vendor = self.vendor_dir(sepolicy="31.0")
        os.remove(os.path.join(vendor, "etc/vintf/compatibility_matrix.xml"))
        r = run(self.gsi, vendor, "--expect", "incompatible")
        self.assertEqual(r.returncode, 2, r.stdout)

    def test_expect_failing_pins_the_reason(self):
        newer = self.vendor_dir(sdk="37", sepolicy="202604", vndk=None, level="202604",
                                hals=GOOD_HALS[:1], extra_props="ro.board.api_level=202604\n")
        want = "treble-version-rule,sepolicy-mapping,framework-matrix"
        r = run(self.gsi, newer, "--expect", "incompatible", "--expect-failing", want)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("as expected", r.stdout)
        # Incompatible for a different reason: the expectation is not met.
        other = self.vendor_dir(sepolicy="31.0")
        r = run(self.gsi, other, "--expect", "incompatible", "--expect-failing", want)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("NOT as expected", r.stdout)
        self.assertIn("expected exactly", r.stdout)
        # A subset of the failing rules is not enough either.
        r = run(self.gsi, newer, "--expect", "incompatible", "--expect-failing", "sepolicy-mapping")
        self.assertEqual(r.returncode, 1, r.stdout)
        # Misuse is an argument error, not a verdict.
        self.assertEqual(run(self.gsi, newer, "--expect", "compatible", "--expect-failing", want).returncode, 2)
        self.assertEqual(run(self.gsi, newer, "--expect", "incompatible", "--expect-failing", "no-such-rule").returncode, 2)

    def test_vndk_less_is_only_accepted_from_vendor_api_202404(self):
        # Android 9 vendor that declares no VNDK version anywhere: unknown, not "VNDK-less: PASS".
        r, rep = self.report(self.vendor_dir(sdk="28", sepolicy="28.0", vndk=None, level="3"))
        vndk = [c for c in rep["checks"] if c["check"] == "vndk"][0]
        self.assertEqual(vndk["state"], "unknown")
        self.assertNotIn("is VNDK-less", vndk["detail"])
        self.assertEqual((r.returncode, rep["verdict"]), (2, "undetermined"))
        _r, rep = self.report(self.vendor_dir(sdk="35", sepolicy="202404", vndk=None, level="202404",
                                              extra_props="ro.board.api_level=202404\n"))
        self.assertEqual([c for c in rep["checks"] if c["check"] == "vndk"][0]["state"], "pass")

    def test_vendor_level_is_the_highest_current_level_property(self):
        # Board API level 30, but the vendor image was built from an Android 12 tree.
        _r, rep = self.report(self.vendor_dir(sdk="31", extra_props="ro.board.api_level=30\nro.product.first_api_level=29\n"))
        self.assertEqual((rep["vendor"]["api_level"], rep["vendor"]["api_level_from"]), (31, "ro.vendor.build.version.sdk"))
        rule = [c for c in rep["checks"] if c["check"] == "treble-version-rule"][0]
        self.assertEqual(rule["state"], "fail")
        self.assertIn("ro.board.api_level=30", rule["detail"])
        # first_api_level is only a fallback.
        bare = os.path.join(self.tmp, "first-api-only")
        build_vendor(bare)
        touch(bare, "/build.prop", "ro.product.first_api_level=29\nro.vendor.product.cpu.abilist=arm64-v8a\n")
        _r, rep = self.report(bare)
        self.assertEqual((rep["vendor"]["api_level"], rep["vendor"]["api_level_from"]), (29, "ro.product.first_api_level"))

    def test_each_rule_fails_on_its_own(self):
        cases = {
            "treble-version-rule": dict(sdk="31"),
            "sepolicy-mapping": dict(sepolicy="27.0"),
            "vndk": dict(vndk="28"),
            "framework-matrix": dict(level="6"),
            "framework-hals": dict(hals=GOOD_HALS + [("android.system.wifi.keystore", "1.0", "IKeystore", "default", "false")]),
        }
        for name, kw in cases.items():
            with self.subTest(rule=name):
                _r, rep = self.report(self.vendor_dir(**kw))
                failed = [c for c, ok in self.checks(rep).items() if not ok]
                self.assertEqual(failed, [name])

    def test_hal_version_and_instance_matching(self):
        newer_minor = [("android.hidl.manager", "1.3", "IServiceManager", "default", "false")]
        _r, rep = self.report(self.vendor_dir(hals=newer_minor))
        self.assertFalse(self.checks(rep)["framework-hals"])
        other_instance = [("android.hidl.allocator", "1.0", "IAllocator", "other", "false")]
        _r, rep = self.report(self.vendor_dir(hals=other_instance))
        self.assertFalse(self.checks(rep)["framework-hals"])
        older_minor = [("android.hidl.manager", "1.1", "IServiceManager", "default", "false")]
        _r, rep = self.report(self.vendor_dir(hals=older_minor))
        self.assertTrue(self.checks(rep)["framework-hals"])

    def test_abi_mismatch_is_a_warning_not_a_verdict(self):
        tree = os.path.join(self.tmp, "gsi32")
        build_gsi(tree)
        touch(tree, "/system/build.prop", "ro.build.version.sdk=30\nro.build.version.release=11\n"
              "ro.product.cpu.abilist=arm64-v8a,armeabi-v7a,armeabi\n")
        img = os.path.join(self.tmp, "gsi32.img")
        mkimg(tree, img)
        path = os.path.join(self.tmp, "r.json")
        r = run(img, self.vendor_dir(), "--report", path)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(path) as f:
            rep = json.load(f)
        self.assertEqual(rep["verdict"], "compatible")
        self.assertEqual(len(rep["warnings"]), 1)
        self.assertIn("armeabi-v7a", rep["warnings"][0])

    def test_legacy_vendor_without_target_level_uses_legacy_matrix(self):
        _r, rep = self.report(self.vendor_dir(level=None))
        self.assertTrue(self.checks(rep)["framework-matrix"])

    def test_unreadable_inputs_exit_2(self):
        junk = os.path.join(self.tmp, "junk.img")
        with open(junk, "wb") as f:
            f.write(b"\0" * 8192)
        self.assertEqual(run(self.gsi, junk).returncode, 2)
        self.assertEqual(run(junk, self.vendor_dir()).returncode, 2)
        self.assertEqual(run(self.gsi, os.path.join(self.tmp, "missing")).returncode, 2)


if __name__ == "__main__":
    unittest.main()

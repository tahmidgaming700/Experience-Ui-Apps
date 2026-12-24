"""Static tests for the Altura Kernel for Huawei Y9 2019 build files.

Run: python3 -m unittest discover -s tests/y9kernel -v
"""
import gzip
import importlib.util
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
LOCK = os.path.join(ROOT, "mobile", "y9-kernel", "kernel.lock")
BOOTIMG = os.path.join(ROOT, "mobile", "y9-kernel", "bootimg.json")
FRAGMENT = os.path.join(ROOT, "mobile", "y9-kernel", "config", "altura.fragment")
SERIES = os.path.join(ROOT, "mobile", "y9-kernel", "patches", "series")
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "altura-y9-kernel.yml")
NOTES = os.path.join(ROOT, "docs", "releases", "altura-y9-kernel-1.0.md")
README = os.path.join(ROOT, "docs", "y9-kernel", "README.md")
FLASHING = os.path.join(ROOT, "docs", "y9-kernel", "FLASHING.txt")
SCRIPTS = os.path.join(ROOT, "scripts", "y9-kernel")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
SHA1 = re.compile(r"^[0-9a-f]{40}$")
sys.dont_write_bytecode = True


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def load_lock():
    out = {}
    for line in read(LOCK).splitlines():
        m = re.match(r"^([A-Z0-9_]+)=(.*)$", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def load_check():
    spec = importlib.util.spec_from_file_location("y9check", os.path.join(SCRIPTS, "check.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def os_version_field(version, patch):
    a, b, c = (int(x) for x in version.split("."))
    y, m = (int(x) for x in patch.split("-")[:2])
    return (((a << 14) | (b << 7) | c) << 11) | (((y - 2000) << 4) | m)


def make_image(expected, kernel=None, cmdline=None):
    """Build a synthetic header v1 image like mkbootimg would."""
    if kernel is None:
        kernel = gzip.compress(b"\0" * 64 + b"Linux version 4.9.148-altura (altura@altura-build) #1\0")
    page = expected["page_size"]
    hdr = struct.pack(
        "<8s10I16s512s32s1024s", b"ANDROID!", len(kernel), expected["kernel_addr"], 0,
        expected["ramdisk_addr"], 0, expected["second_addr"], expected["tags_addr"], page,
        expected["header_version"],
        os_version_field(expected["os_version"], expected["os_patch_level"]),
        expected["board"].encode(), (cmdline or expected["cmdline"]).encode(), b"\1" * 32, b"")
    hdr += struct.pack("<IQI", 0, 0, expected["header_size"])
    pad = lambda b: b + b"\0" * ((page - len(b) % page) % page)  # noqa: E731
    return pad(hdr) + pad(kernel)


class LockTest(unittest.TestCase):
    def test_fields(self):
        lock = load_lock()
        for key in ("SOURCE_REPO", "SOURCE_COMMIT", "SOURCE_TARBALL_URL", "SOURCE_TARBALL_SHA256",
                    "SOURCE_TARBALL_NAME", "SOURCE_TARBALL_TOPDIR", "DEFCONFIG", "KERNEL_BASE_VERSION",
                    "TOOLCHAIN_REPO", "TOOLCHAIN_COMMIT", "TOOLCHAIN_URL", "TOOLCHAIN_CONTENT_SHA256",
                    "TOOLCHAIN_CROSS_COMPILE", "MKBOOTIMG_COMMIT", "MKBOOTIMG_URL",
                    "MKBOOTIMG_CONTENT_SHA256", "REFERENCE_IMAGE", "REFERENCE_IMAGE_SHA256",
                    "OUTPUT_IMAGE"):
            self.assertTrue(lock.get(key), key)

    def test_hash_formats(self):
        lock = load_lock()
        for key in ("SOURCE_TARBALL_SHA256", "TOOLCHAIN_CONTENT_SHA256", "MKBOOTIMG_CONTENT_SHA256",
                    "REFERENCE_IMAGE_SHA256", "REFERENCE_PERMISSIVE_IMAGE_SHA256"):
            self.assertRegex(lock[key], SHA256, key)
        for key in ("SOURCE_COMMIT", "TOOLCHAIN_COMMIT", "MKBOOTIMG_COMMIT"):
            self.assertRegex(lock[key], SHA1, key)

    def test_pins_are_consistent(self):
        lock = load_lock()
        c = lock["SOURCE_COMMIT"]
        self.assertTrue(lock["SOURCE_TARBALL_URL"].startswith("https://"))
        self.assertTrue(lock["SOURCE_TARBALL_URL"].endswith("/" + c))
        self.assertIn(c, lock["SOURCE_TARBALL_NAME"])
        self.assertIn(c, lock["SOURCE_TARBALL_TOPDIR"])
        self.assertIn(lock["TOOLCHAIN_COMMIT"], lock["TOOLCHAIN_URL"])
        self.assertTrue(lock["TOOLCHAIN_URL"].startswith("https://android.googlesource.com/"))
        self.assertIn(lock["MKBOOTIMG_COMMIT"], lock["MKBOOTIMG_URL"])
        self.assertEqual(lock["OUTPUT_IMAGE"], "AlturaKernel-Y9-1.0-JKM.img")
        self.assertEqual(lock["DEFCONFIG"], "merge_kirin710_defconfig")


class BootimgTest(unittest.TestCase):
    def test_values(self):
        e = json.loads(read(BOOTIMG))
        self.assertEqual(e["magic"], "ANDROID!")
        self.assertEqual(e["header_version"], 1)
        self.assertEqual(e["page_size"], 2048)
        self.assertEqual(e["base"], 0)
        self.assertEqual(e["kernel_offset"], 0x00080000)
        self.assertEqual(e["ramdisk_offset"], 0x07C00000)
        self.assertEqual(e["second_offset"], 0x00F00000)
        self.assertEqual(e["tags_offset"], 0x07A00000)
        for k in ("kernel", "ramdisk", "second", "tags"):
            self.assertEqual(e[k + "_addr"], e["base"] + e[k + "_offset"])
        self.assertEqual(e["ramdisk_size"], 0)
        self.assertEqual(e["header_size"], 1648)
        self.assertEqual(e["os_version"], "9.0.0")
        self.assertEqual(e["os_patch_level"], "2019-05")
        self.assertTrue(e["os_patch_level_arg"].startswith(e["os_patch_level"]))
        self.assertIn("androidboot.selinux=enforcing", e["cmdline"].split())
        self.assertNotIn("permissive", e["cmdline"])
        self.assertEqual(e["output"], load_lock()["OUTPUT_IMAGE"])


class FragmentTest(unittest.TestCase):
    def test_fragment(self):
        text = read(FRAGMENT)
        self.assertIn('CONFIG_LOCALVERSION="-altura"', text)
        self.assertIn("CONFIG_SECURITY_SELINUX=y", text)
        self.assertIn("CONFIG_ANDROID_BINDER_IPC=y", text)
        self.assertNotRegex(text, r"(?m)^CONFIG_\w*PERMISSIVE\w*=y")
        self.assertNotRegex(text, r"(?m)^CONFIG_KSU")

    def test_patches_have_headers(self):
        names = [l.split("#")[0].strip() for l in read(SERIES).splitlines()]
        for name in filter(None, names):
            path = os.path.join(os.path.dirname(SERIES), name)
            self.assertTrue(os.path.isfile(path), name)
            head = read(path)[:2000].lower()
            self.assertIn("why", head, name + " needs a header explaining why")


class CheckScriptTest(unittest.TestCase):
    def setUp(self):
        self.check = load_check()
        self.expected = json.loads(read(BOOTIMG))

    def test_good_image(self):
        data = make_image(self.expected)
        hdr = self.check.parse_header(data)
        self.assertEqual(self.check.check_header(hdr, self.expected, len(data)), [])
        rel = self.check.kernel_release_from_payload(self.check.kernel_payload(data, hdr))
        self.assertEqual(rel, "4.9.148-altura")
        self.assertEqual(self.check.check_release(rel, "4.9.148"), [])

    def test_permissive_cmdline_rejected(self):
        bad = self.expected["cmdline"].replace("selinux=enforcing", "selinux=permissive")
        data = make_image(self.expected, cmdline=bad)
        errs = self.check.check_header(self.check.parse_header(data), self.expected, len(data))
        self.assertTrue(any("permissive" in e or "enforcing" in e for e in errs), errs)

    def test_wrong_release_rejected(self):
        self.assertTrue(self.check.check_release("4.9.148+"))

    def test_config_rules(self):
        good = "\n".join([
            "CONFIG_SECURITY=y", "CONFIG_SECURITY_SELINUX=y", "CONFIG_DEFAULT_SECURITY_SELINUX=y",
            "CONFIG_ANDROID_BINDER_IPC=y", 'CONFIG_LOCALVERSION="-altura"',
            "# CONFIG_SECURITY_SELINUX_DISABLE is not set", 'CONFIG_CMDLINE=""'])
        self.assertEqual(self.check.check_config(good), [])
        self.assertTrue(self.check.check_config(good + "\nCONFIG_SECURITY_SELINUX_ALWAYS_PERMISSIVE=y"))
        self.assertTrue(self.check.check_config(good + "\nCONFIG_KSU=y"))
        self.assertTrue(self.check.check_config(good.replace("CONFIG_SECURITY_SELINUX=y", "")))

    def test_cli_on_synthetic_image(self):
        with tempfile.TemporaryDirectory() as d:
            img = os.path.join(d, "a.img")
            with open(img, "wb") as f:
                f.write(make_image(self.expected))
            r = subprocess.run(["python3", "-I", os.path.join(SCRIPTS, "check.py"), "--expected", BOOTIMG,
                                "--img", img, "--reference", img], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = read(WORKFLOW)

    def test_name_and_triggers(self):
        self.assertRegex(self.text, r"(?m)^name: Altura Kernel for Huawei Y9 2019$")
        self.assertRegex(self.text, r"(?s)push:\s+paths:\s+- \.github/workflows/altura-y9-kernel\.yml\s+workflow_dispatch:")
        self.assertRegex(self.text, r"(?s)publish:.*?type: boolean\s+default: false")
        self.assertRegex(self.text, r"(?s)tag:.*?default: altura-y9-kernel-1\.0")

    def test_publish_guard_and_prerelease(self):
        t = self.text
        self.assertIn("git/matching-refs/tags/$TAG", t)
        self.assertIn('select(.ref == \\"refs/tags/$TAG\\")', t)
        self.assertIn("releases/tags/$TAG", t)
        self.assertIn("gh release create", t)
        self.assertIn("--prerelease", t)
        self.assertIn("--notes-file docs/releases/altura-y9-kernel-1.0.md", t)
        self.assertIn("inputs.publish", t)
        # guard before create
        self.assertLess(t.index("matching-refs"), t.index('gh release create "$TAG"'))

    def test_permissions(self):
        t = self.text
        top, publish = t.split("\n  publish:", 1)
        self.assertNotIn("contents: write", top)
        self.assertIn("contents: write", publish)
        self.assertIn("actions/cache@", t)
        self.assertIn("runs-on: ubuntu-24.04", t)

    def test_release_assets(self):
        t = self.text
        self.assertIn("SOURCE_TARBALL_URL", t)
        self.assertIn("SHA256SUMS", t)
        self.assertIn("scripts/y9-kernel/build.sh", t)


class DocsTest(unittest.TestCase):
    def all_docs(self):
        return {p: read(p) for p in (NOTES, README, FLASHING)}

    def test_boot_test_result_line(self):
        for path, text in self.all_docs().items():
            lines = [l for l in text.splitlines() if l.startswith("> BOOT_TEST_RESULT")]
            self.assertEqual(len(lines), 1, path)
            self.assertIn("Not tested on any phone", lines[0])
            self.assertIn("nobody has booted it", lines[0])

    def test_backup_restore_and_flash(self):
        for path in (NOTES, FLASHING):
            text = read(path)
            self.assertIn("dd if=/dev/block/bootdevice/by-name/kernel of=/sdcard/kernel-backup.img", text, path)
            self.assertIn("/dev/block/by-name/kernel", text, path)
            self.assertIn("ls -l", text, path)
            self.assertIn("fastboot flash kernel AlturaKernel-Y9-1.0-JKM.img", text, path)
            self.assertIn("fastboot flash kernel kernel-backup.img", text, path)
            self.assertIn("fastboot reboot", text, path)
            self.assertIn("adb reboot bootloader", text, path)
            self.assertIn("sha256sum", text, path)
            self.assertIn("50%", text, path)
            self.assertIn("uname -r", text, path)
            self.assertIn("-altura", text, path)
            self.assertRegex(text, r"(?i)data is not wiped|does not wipe your\s+data", path)

    def test_never_flash_list(self):
        for path in (NOTES, FLASHING):
            text = read(path)
            for part in ("dts", "xloader", "fastboot", "oeminfo", "nvme", "modemnvm"):
                self.assertIn(part, text, path)
            self.assertIn("fastboot erase", text, path)
            self.assertRegex(text, r"(?i)never", path)

    def test_not_altura_os_and_source(self):
        for path in (NOTES, README):
            text = read(path)
            self.assertIn("not ready", text, path)
            self.assertIn("Iceows/android_kernel_huawei_kirin710-9", text, path)
            self.assertIn(load_lock()["SOURCE_COMMIT"], text, path)

    # sha256 of words that must not appear in these files (one desktop OS name
    # and AI product/vendor names), stored as hashes so this file does not
    # contain them either. Words and joined word pairs are checked.
    FORBIDDEN_SHA256 = {
        "a0c0485eff9c817deee7190edf264622b1677fc992920657411b36a6aed48f83",
        "c857d09db23e6822e3600bc06ad8d58f92ed62bc8efd81c753f77048662cb97d",
        "c70eca6b0f88f44d81a41311647e50fda1ac454ec04ffd442b0eb4743a993131",
        "7d3194f79e645c42e4396dda38be04766810ec6a00d00aced3ffc2a0a1f1a9ef",
        "60965168ce762e949600281ba6d01fee136e5b6e8257b1f216f9025ed324474c",
        "5d72436256ada53828b51895a94bb8489e9f1ac4fe937a8024ef1594e7045ff6",
        "3ea125d0bff386e6754b3782b300016fc79a9cf8f8669c0a5c3db64467ddb681",
        "053ea4804ef1bb33d4a3d6fb024a614b6d257cebc2bc7cd915da9c9522f37ffc",
    }

    def test_forbidden_words(self):
        import hashlib
        paths = [NOTES, README, FLASHING, WORKFLOW, LOCK, BOOTIMG, FRAGMENT, SERIES, __file__]
        paths += [os.path.join(SCRIPTS, f) for f in os.listdir(SCRIPTS) if f.endswith((".sh", ".py"))]
        for p in paths:
            words = re.findall(r"[a-z0-9]+", read(p).lower())
            candidates = set(words) | {a + b for a, b in zip(words, words[1:])}
            for w in candidates:
                h = hashlib.sha256(w.encode()).hexdigest()
                self.assertNotIn(h, self.FORBIDDEN_SHA256, "%s contains a forbidden word" % p)


class ScriptsTest(unittest.TestCase):
    def test_bash_syntax(self):
        for f in os.listdir(SCRIPTS):
            if f.endswith(".sh"):
                r = subprocess.run(["bash", "-n", os.path.join(SCRIPTS, f)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, f + r.stderr)

    def test_python_compiles(self):
        for f in os.listdir(SCRIPTS):
            if f.endswith(".py"):
                with open(os.path.join(SCRIPTS, f)) as fh:
                    compile(fh.read(), f, "exec")

    def test_treehash(self):
        spec = importlib.util.spec_from_file_location("treehash", os.path.join(SCRIPTS, "treehash.py"))
        th = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(th)
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            for d in (a, b):
                os.makedirs(os.path.join(d, "bin"))
                with open(os.path.join(d, "bin", "x"), "w") as f:
                    f.write("hi")
            self.assertEqual(th.tree_hash(a), th.tree_hash(b))
            with open(os.path.join(b, "bin", "x"), "w") as f:
                f.write("ho")
            self.assertNotEqual(th.tree_hash(a), th.tree_hash(b))


if __name__ == "__main__":
    unittest.main()

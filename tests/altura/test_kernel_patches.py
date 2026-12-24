"""Altura OS kernel: the patch series in altura/kernel/patches and the firmware boot logo (BGRT)
behaviour of the pinned kernel source.

    python3 -m unittest discover -s tests/altura -p 'test_kernel_patches.py' -v

Static checks (always): patch file names and headers, and that scripts/altura/kernel/build.sh
applies the series in name order and fails on a patch that does not apply.

Source checks (when the pinned kernel.org source is available): every patch applies cleanly, in
order, to the pinned source (patch --dry-run, then applied to a scratch copy of the touched files),
and the pinned drivers/firmware/efi/efi-bgrt.c still has the behaviour the boot splash relies on
(docs/altura/boot-splash.md, "Why the logo can be missing"):
  - BGRT version 0 and 1 are accepted (some 2012-2013 firmware writes 0);
  - the status field is not checked (ACPI 6.2 gave meaning to former reserved bits);
  - the image must still be in EFI boot-services data (memory safety; never relaxed).
If a kernel update changes any of this, these tests say so before a release.

Where the source comes from (first match):
  ALTURA_KERNEL_TREE      an extracted linux-<version> directory
  ALTURA_KERNEL_TARBALL   the linux-<version>.tar.xz from kernel.org (sha256 checked)
  ALTURA_KERNEL_CACHE or ~/.cache/altura-kernel   build.sh's download cache
Without a source the source checks are skipped with a message. ALTURA_KERNEL_SOURCE_REQUIRED=1
turns that skip into a failure (ALTURA_STRICT alone does not, because the CI unit-test job has no
kernel tarball; the kernel job applies the series itself and fails on a bad patch).
"""
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PATCH_DIR = os.path.join(REPO, "altura", "kernel", "patches")
LOCK = os.path.join(REPO, "altura", "kernel", "kernel.lock")
BUILD_SH = os.path.join(REPO, "scripts", "altura", "kernel", "build.sh")
REQUIRED = os.environ.get("ALTURA_KERNEL_SOURCE_REQUIRED") == "1"
BGRT_C = "drivers/firmware/efi/efi-bgrt.c"


def lock():
    out = {}
    with open(LOCK) as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def patches():
    if not os.path.isdir(PATCH_DIR):
        return []
    return sorted(os.path.join(PATCH_DIR, n) for n in os.listdir(PATCH_DIR) if n.endswith(".patch"))


def touched_files(patch):
    files = []
    with open(patch, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = re.match(r"^\+\+\+ b/(\S+)", line)
            if m:
                files.append(m.group(1))
    return files


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


_SOURCE = {}


def source_tree():
    """A directory holding (at least) the files the checks need, or None."""
    if "tree" in _SOURCE:
        return _SOURCE["tree"]
    L = lock()
    version = L["version"]
    wanted = sorted({BGRT_C} | {f for p in patches() for f in touched_files(p)})
    tree = os.environ.get("ALTURA_KERNEL_TREE")
    if tree and os.path.isfile(os.path.join(tree, "Makefile")):
        _SOURCE["tree"] = tree
        _SOURCE["how"] = "tree " + tree
        return tree
    tarball = os.environ.get("ALTURA_KERNEL_TARBALL")
    if not tarball:
        cache = os.environ.get("ALTURA_KERNEL_CACHE") or os.path.join(
            os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "altura-kernel")
        tarball = os.path.join(cache, "linux-%s.tar.xz" % version)
    if not os.path.isfile(tarball) or not shutil.which("tar"):
        _SOURCE["tree"] = None
        return None
    if sha256_file(tarball) != L["sha256"]:
        raise AssertionError("%s does not match the sha256 in kernel.lock" % tarball)
    tmp = tempfile.mkdtemp(prefix="altura-ksrc-")
    members = ["linux-%s/%s" % (version, f) for f in wanted]
    r = subprocess.run(["tar", "-C", tmp, "-xJf", tarball] + members, capture_output=True, text=True)
    if r.returncode != 0:
        shutil.rmtree(tmp, True)
        raise AssertionError("extracting %s from %s failed: %s" % (members, tarball, r.stderr[-500:]))
    _SOURCE["tree"] = os.path.join(tmp, "linux-" + version)
    _SOURCE["how"] = "tarball " + tarball
    _SOURCE["cleanup"] = tmp
    return _SOURCE["tree"]


def tearDownModule():
    if _SOURCE.get("cleanup"):
        shutil.rmtree(_SOURCE["cleanup"], True)


def need_source(test):
    tree = source_tree()
    if tree is None:
        msg = ("pinned kernel source not found (set ALTURA_KERNEL_TREE or ALTURA_KERNEL_TARBALL, or run "
               "scripts/altura/kernel/build.sh once to fill its cache)")
        if REQUIRED:
            raise AssertionError(msg)
        test.skipTest(msg)
    return tree


class PatchSeriesStatic(unittest.TestCase):
    def test_names_and_headers(self):
        for p in patches():
            name = os.path.basename(p)
            self.assertRegex(name, r"^[0-9]{4}-[a-z0-9][a-z0-9-]*\.patch$", name)
            with open(p, encoding="utf-8") as f:
                text = f.read()
            header = text.split("\n--- a/", 1)[0]
            # every patch says what it changes, why, and where it comes from (GPL source + review)
            for key in ("Subject:", "Why:", "Evidence:"):
                self.assertIn(key, header, "%s: header needs a %r line" % (name, key))
            self.assertTrue(touched_files(p), name + ": no '+++ b/' file in the patch")

    def test_readme_matches_series(self):
        with open(os.path.join(PATCH_DIR, "README.md")) as f:
            readme = f.read()
        for p in patches():
            self.assertIn(os.path.basename(p), readme, "patches/README.md must list every patch")
        if not patches():
            self.assertIn("no patches", readme.lower())

    def test_build_applies_series_in_order(self):
        with open(BUILD_SH) as f:
            sh = f.read()
        self.assertIn('PATCH_DIR="$REPO/altura/kernel/patches"', sh)
        self.assertRegex(sh, r'for p in "\$PATCH_DIR"/\*\.patch')  # glob = name order
        self.assertIn("patch -d \"$SRC\" -p1 --forward --batch", sh)
        self.assertRegex(sh, r"(?m)^set -[a-z]*e")  # a patch that fails to apply stops the build
        # patches are applied before the configuration step
        self.assertLess(sh.index('patch -d "$SRC"'), sh.index("# --- 4. Configure"))


class PatchSeriesSource(unittest.TestCase):
    def test_series_applies_cleanly(self):
        tree = need_source(self)
        if not patches():
            self.skipTest("no patches in altura/kernel/patches (the kernel is the plain kernel.org source)")
        if not shutil.which("patch"):
            self.skipTest("patch(1) not installed")
        work = tempfile.mkdtemp(prefix="altura-kpatch-")
        try:
            for p in patches():
                for rel in touched_files(p):
                    src, dst = os.path.join(tree, rel), os.path.join(work, rel)
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    if os.path.exists(src) and not os.path.exists(dst):
                        shutil.copy2(src, dst)
            for p in patches():
                with open(p, "rb") as f:
                    data = f.read()
                for extra in (["--dry-run"], []):
                    r = subprocess.run(["patch", "-d", work, "-p1", "--forward", "--batch",
                                        "--no-backup-if-mismatch"] + extra, input=data, capture_output=True)
                    self.assertEqual(r.returncode, 0, "%s does not apply to the pinned source (%s):\n%s" % (
                        os.path.basename(p), _SOURCE.get("how"), r.stdout.decode(errors="replace")[-2000:]))
                    self.assertNotIn(b"fuzz", r.stdout.lower(), os.path.basename(p) + " applies only with fuzz")
                    self.assertNotIn(b"offset", r.stdout.lower(), os.path.basename(p) + " applies only with offset")
        finally:
            shutil.rmtree(work, True)


class PinnedBgrtBehaviour(unittest.TestCase):
    """What the pinned efi-bgrt.c does (after our patches, if any touch it)."""

    def bgrt_source(self):
        tree = need_source(self)
        with open(os.path.join(tree, BGRT_C), encoding="utf-8") as f:
            text = f.read()
        if any(BGRT_C in touched_files(p) for p in patches()):
            self.skipTest("a patch changes efi-bgrt.c; covered by test_series_applies_cleanly")
        return text

    def test_version_0_and_1_accepted(self):
        text = self.bgrt_source()
        self.assertIn("bgrt->version > 1", text, "version check changed: version 0 tables may be ignored again")
        self.assertNotIn("bgrt->version != 1", text)

    def test_status_not_checked(self):
        text = self.bgrt_source()
        self.assertNotRegex(text, r"bgrt->status", "the kernel checks the BGRT status field again")

    def test_image_must_be_boot_services_data(self):
        text = self.bgrt_source()
        self.assertIn("efi_mem_type(bgrt->image_address) != EFI_BOOT_SERVICES_DATA", text)
        self.assertIn("efi_mem_reserve(bgrt->image_address", text)

    def test_only_bmp_image_type(self):
        text = self.bgrt_source()
        self.assertIn("bgrt->image_type != 0", text)


if __name__ == "__main__":
    unittest.main()

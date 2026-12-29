"""Tests for the "permissive" kernel profile of the Altura Kernel for Huawei Y9 2019.

The permissive profile builds the same Android kernel as "android" but with SELinux
forced permissive by patches/0003-selinux-force-permissive.patch. These tests check
the profile wiring, the fragment, and that check.py affirms permissive for this
profile while still forbidding it for android/os. They also apply the patch to a
trimmed copy of the real upstream SELinux source (fixtures) so a drift in the patch
context is caught here, before the GitHub build.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KDIR = os.path.join(ROOT, "mobile", "y9-kernel")
FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "permissive")
sys.path.insert(0, os.path.join(ROOT, "scripts", "y9-kernel"))
import check  # noqa: E402

PATCH = os.path.join(KDIR, "patches", "0003-selinux-force-permissive.patch")


def read(p):
    with open(p) as f:
        return f.read()


def parse_profile(name):
    out = {}
    for line in read(os.path.join(KDIR, "profiles", name)).splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out


class ProfileWiring(unittest.TestCase):
    def test_profile_fields(self):
        p = parse_profile("permissive.conf")
        self.assertEqual(p["FRAGMENTS"], "config/altura.fragment config/permissive.fragment")
        self.assertEqual(p["SERIES"], "patches/permissive.series")
        self.assertEqual(p["BOOTIMG_JSON"], "bootimg.json")  # same boot image as android
        self.assertEqual(p["CHECK_PROFILE"], "permissive")
        self.assertEqual(p["EXPECT_RELEASE_SUFFIX"], "-altura-perm")
        self.assertEqual(p["NEEDS_INITRAMFS"], "0")
        self.assertTrue(p["OUTPUT_IMAGE"].startswith("AlturaKernel-Y9-permissive-"))

    def test_series_lists_the_patch(self):
        series = read(os.path.join(KDIR, "patches", "permissive.series"))
        self.assertIn("0003-selinux-force-permissive.patch", series)

    def test_fragment(self):
        frag = read(os.path.join(KDIR, "config", "permissive.fragment"))
        self.assertIn("CONFIG_SECURITY_SELINUX_DEVELOP=y", frag)
        self.assertIn('CONFIG_LOCALVERSION="-altura-perm"', frag)
        self.assertIn("CONFIG_SECURITY_SELINUX=y", frag)
        self.assertNotIn("CONFIG_SECURITY_SELINUX_DISABLE", frag)  # SELinux stays loaded

    def test_patch_targets_both_enforce_sites(self):
        body = read(PATCH)
        self.assertIn("security/selinux/hooks.c", body)
        self.assertIn("security/selinux/selinuxfs.c", body)
        self.assertIn("new_value = 0", body)            # userspace setenforce no-op
        self.assertIn("selinux_enforcing = 0", body)    # enforcing= cmdline ignored


class PatchApplies(unittest.TestCase):
    def test_applies_to_real_source_shape(self):
        tmp = tempfile.mkdtemp()
        try:
            shutil.copytree(FIX, os.path.join(tmp, "src"))
            r = subprocess.run(["patch", "-p1", "-i", PATCH], cwd=os.path.join(tmp, "src"),
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            hooks = read(os.path.join(tmp, "src", "security/selinux/hooks.c"))
            selfs = read(os.path.join(tmp, "src", "security/selinux/selinuxfs.c"))
            # enforcing= cmdline can no longer raise enforcing
            self.assertIn("selinux_enforcing = 0;", hooks)
            self.assertNotIn("selinux_enforcing = enforcing ? 1 : 0;", hooks)
            # userspace writes to /sys/fs/selinux/enforce are forced to 0
            self.assertIn("new_value = 0;", selfs)
        finally:
            shutil.rmtree(tmp)


class CheckConfigPermissive(unittest.TestCase):
    PERM_OK = "\n".join([
        "CONFIG_SECURITY=y",
        "CONFIG_SECURITY_SELINUX=y",
        "CONFIG_DEFAULT_SECURITY_SELINUX=y",
        "CONFIG_SECURITY_SELINUX_DEVELOP=y",
        "CONFIG_ANDROID_BINDER_IPC=y",
        'CONFIG_LOCALVERSION="-altura-perm"',
    ])

    def test_permissive_config_passes(self):
        self.assertEqual(check.check_config(self.PERM_OK, profile="permissive"), [])

    def test_permissive_requires_develop_and_suffix(self):
        bad = self.PERM_OK.replace("CONFIG_SECURITY_SELINUX_DEVELOP=y", "# CONFIG_SECURITY_SELINUX_DEVELOP is not set")
        errs = check.check_config(bad, profile="permissive")
        self.assertTrue(any("SELINUX_DEVELOP" in e for e in errs), errs)
        wrong = self.PERM_OK.replace('"-altura-perm"', '"-altura"')
        self.assertTrue(check.check_config(wrong, profile="permissive"))

    def test_permissive_must_not_disable_selinux(self):
        bad = self.PERM_OK + "\nCONFIG_SECURITY_SELINUX_DISABLE=y"
        errs = check.check_config(bad, profile="permissive")
        self.assertTrue(any("SELINUX_DISABLE" in e for e in errs), errs)

    def test_android_still_forbids_permissive(self):
        # the android profile must reject a permissive cmdline (honesty guard intact)
        android = "\n".join([
            "CONFIG_SECURITY=y", "CONFIG_SECURITY_SELINUX=y", "CONFIG_DEFAULT_SECURITY_SELINUX=y",
            "CONFIG_ANDROID_BINDER_IPC=y", 'CONFIG_LOCALVERSION="-altura"',
            'CONFIG_CMDLINE="androidboot.selinux=permissive"',
        ])
        errs = check.check_config(android, profile="android")
        self.assertTrue(any("permissive" in e for e in errs), errs)

    def test_release_suffix_for_permissive(self):
        self.assertEqual(check.check_release("4.9.148-altura-perm", "4.9.148", "-altura-perm"), [])
        self.assertTrue(check.check_release("4.9.148-altura", "4.9.148", "-altura-perm"))


if __name__ == "__main__":
    unittest.main()

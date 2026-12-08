"""Tests for the Experience UI 2.0 (Pixel Experience 12.1, Android 12L) pipeline options:
repack-gsi.py / build-overlays.py / make-flashable-zip.py profiles, verify-system-image.py
--base-profile pe12, fit-device-image.py --remove and its per-directory digest, the Android 12
OTA manifests and the JKM-LX2 2.0 installer's vendor check. The 1.0.3 defaults are pinned so
an opt-in profile can never change them.
Run: python3 -m unittest discover -s tests/rom
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
GSI = os.path.join(REPO, "scripts", "gsi")
ROM = os.path.join(REPO, "scripts", "rom")
OTA = "https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/"
HAVE_E2FS = all(shutil.which(t) for t in ("mke2fs", "debugfs", "e2fsck", "resize2fs", "dumpe2fs"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


repack = load("repack_gsi", os.path.join(GSI, "repack-gsi.py"))
overlays = load("build_overlays", os.path.join(GSI, "build-overlays.py"))
flashzip = load("make_flashable_zip", os.path.join(GSI, "make-flashable-zip.py"))
fit = load("fit_device_image", os.path.join(GSI, "fit-device-image.py"))
genpriv = load("gen_privapp", os.path.join(ROM, "gen-privapp-permissions.py"))


def touch(root, rel, content=b"x"):
    p = os.path.join(root, rel.lstrip("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(content if isinstance(content, bytes) else content.encode())


def mkimg(tree, image, size="16M"):
    subprocess.run(["mke2fs", "-q", "-t", "ext4", "-b", "4096", "-O", "^metadata_csum,^64bit",
                    "-d", tree, image, size], check=True, stdout=subprocess.DEVNULL)


class ProfileDefaultsTest(unittest.TestCase):
    """The default profiles are the 1.0.3 pipeline, unchanged."""

    def test_repack_lineage18_is_103(self):
        p = repack.PROFILES["lineage18"]
        self.assertEqual((p["sdk"], p["version"], p["display"], p["build_prefix"]),
                         ("30", "1.0.3", "Experience UI 1.0.3", "EXP1.0.3"))
        self.assertEqual(p["product_prop"], "/system/product/build.prop")
        self.assertEqual(p["bootanimation"], "/system/media/bootanimation.zip")
        self.assertEqual(p["app_ref"][0], "/system/app/BasicDreams")
        self.assertIs(p["replaced"], repack.REPLACED)
        self.assertIn("/system/system_ext/priv-app/LineageSetupWizard", repack.REPLACED)
        self.assertEqual(p["ota_manifest_url"], OTA + "experience-ui-11-gsi.json")
        self.assertFalse(p["generate_privapp"])

    def test_repack_pe12(self):
        p = repack.PROFILES["pe12"]
        self.assertEqual((p["sdk"], p["version"], p["display"], p["build_prefix"]),
                         ("32", "2.0.0", "Experience UI 2.0", "EXP2.0.0"))
        self.assertEqual(p["product_prop"], "/system/product/etc/build.prop")
        self.assertEqual(p["bootanimation"], "/system/product/media/bootanimation.zip")
        self.assertEqual(p["ota_manifest_url"], OTA + "experience-ui-12-gsi.json")
        self.assertTrue(p["generate_privapp"])
        names = {os.path.basename(x) for x in p["replaced"]}
        for gone in ("PixelSetupWizard", "SetupWizardPrebuilt", "CalendarGooglePrebuilt", "PrebuiltDeskClockGoogle",
                     "CalculatorGooglePrebuilt", "Camera2", "FilesPrebuilt"):
            self.assertIn(gone, names)
        # Account/phone-stack Google apps and the recents provider stay (1.x GApps policy).
        for kept in ("GoogleContacts", "GoogleDialer", "PrebuiltBugle", "Photos", "NexusLauncherRelease"):
            self.assertNotIn(kept, names)
        verify = load("verify_pe12", os.path.join(ROM, "verify-system-image.py"))
        self.assertEqual(sorted(verify.PE12["replaced"]), sorted(names))

    def test_overlay_profiles(self):
        self.assertEqual(overlays.PROFILES["lineage18"], {"sdk": "30", "drop": set(), "skip_static": set(), "accents": True})
        pe = overlays.PROFILES["pe12"]
        self.assertEqual(pe["sdk"], "32")
        self.assertFalse(pe["accents"])
        self.assertEqual(pe["drop"], {"accent_device_default_light", "accent_device_default_dark"})
        self.assertEqual(pe["skip_static"], {"ExperienceOverlayLauncher3"})

    def test_flashable_zip_profiles(self):
        ub, readme = flashzip.PROFILES["lineage18"]
        self.assertIs(ub, flashzip.UPDATE_BINARY)
        self.assertIs(readme, flashzip.README)
        ub12, readme12 = flashzip.PROFILES["pe12"]
        self.assertIn("Experience UI 2.0 (Android 12 GSI)", ub12)
        self.assertIn("FORMAT DATA", ub12)
        self.assertNotIn("1.0.3", ub12)
        # One write, to the system partition, streamed (no copy in TWRP's RAM /tmp) ...
        self.assertEqual(ub12.count("dd "), 1)
        self.assertIn('unzip -p "$ZIP" system.img | dd of="$SYS" ', ub12)
        self.assertNotIn("/tmp/experience", ub12)
        # ... only after the size and SHA-256 checks, and verified afterwards (as on the JKM-LX2).
        for line in ("IMG_BYTES=@IMAGE_BYTES@", "IMG_SHA256=@IMAGE_SHA256@",
                     'if [ "$PART_BYTES" -lt "$IMG_BYTES" ]; then',
                     '[ "$ZIP_BYTES" = "$IMG_BYTES" ] || abort',
                     '[ "$GOT" = "$IMG_SHA256" ] || abort',
                     'if [ "$GOT" != "$IMG_SHA256" ]; then'):
            self.assertIn(line, ub12)
        self.assertLess(ub12.index('[ "$GOT" = "$IMG_SHA256" ] || abort'), ub12.index('dd of="$SYS"'))
        self.assertNotRegex(ub12, r"(?m)^\s*[^#\n]*\b(mkfs|make_ext4fs|mke2fs|twrp wipe|rm -rf?)\b")
        # The 1.0.3 installer is unchanged: extract and dd, no placeholders.
        self.assertNotIn("@IMAGE_", flashzip.UPDATE_BINARY)
        self.assertIn('dd if="$IMG" of="$SYS" bs=4M', flashzip.UPDATE_BINARY)
        self.assertIn("{name}", readme12)
        readme12.format(name="x")  # no stray braces

    def test_privapp_header(self):
        self.assertIn("allowlist (Android 11).", genpriv.render([]))
        self.assertIn("allowlist (Android 12, SDK 32).", genpriv.render([], "Android 12, SDK 32"))


class FrameworkPermissionsTest(unittest.TestCase):
    def test_parses_privileged_permissions_from_xmltree(self):
        tree = '''N: android=http://schemas.android.com/apk/res/android (line=1)
  E: manifest (line=1)
      E: permission (line=5)
        A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.permission.A" (Raw: "android.permission.A")
        A: http://schemas.android.com/apk/res/android:protectionLevel(0x01010009)=0x12
      E: permission (line=6)
        A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.permission.B" (Raw: "android.permission.B")
        A: http://schemas.android.com/apk/res/android:protectionLevel(0x01010009)=0x2
      E: uses-permission (line=7)
        A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.permission.C" (Raw: "android.permission.C")
'''
        with tempfile.TemporaryDirectory() as d:
            aapt2 = os.path.join(d, "aapt2")
            with open(os.path.join(d, "tree.txt"), "w") as f:
                f.write(tree)
            with open(aapt2, "w") as f:
                f.write(f"#!/bin/sh\ncat '{d}/tree.txt'\n")
            os.chmod(aapt2, 0o755)
            self.assertEqual(genpriv.framework_res_privileged_permissions(aapt2, "x.apk"), {"android.permission.A"})


PE12_BUILD = """ro.build.version.release=12
ro.build.version.sdk=32
ro.build.version.security_patch=2022-11-05
ro.build.fingerprint=google/phhgsi_arm64_ab/phhgsi_arm64_ab:12/SQ3A.220705.004/0953:userdebug/test-keys
ro.system.product.cpu.abilist=arm64-v8a,armeabi-v7a,armeabi
ro.control_privapp_permissions=enforce
ro.experience.version=2.0.0
ro.experience.display.version=Experience UI 2.0
ro.experience.build.number=EXP2.0.0.202612081000.userdebug
ro.experience.release.channel=stable
ro.experience.edition=GApps
ro.experience.updater.uri=https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/experience-ui-12-gsi.json
ro.build.display.id=Experience UI 2.0 (EXP2.0.0.202612081000.userdebug)
ro.product.system.model=Experience Device
"""
PE12_PRODUCT = """ro.product.product.model=Phh-Treble vanilla
ro.config.ringtone=Experience_Horizon.ogg
ro.config.notification_sound=Experience_Bloom.ogg
ro.config.alarm_alert=Experience_Daybreak.ogg
"""


def pe12_tree(root, *, sdk="32", accent=False, replaced=False, launcher=True):
    verify = load("verify_tree", os.path.join(ROM, "verify-system-image.py"))
    touch(root, "/init", b"#!init")
    touch(root, "/system/build.prop", PE12_BUILD.replace("sdk=32", f"sdk={sdk}"))
    touch(root, "/system/system_ext/etc/build.prop", "ro.system_ext.build.version.sdk=32\n")
    touch(root, "/system/product/etc/build.prop", PE12_PRODUCT)
    for m in verify.PRIV_APPS:
        touch(root, f"/system/priv-app/{m}/{m}.apk")
    for m in verify.APPS:
        touch(root, f"/system/app/{m}/{m}.apk")
    if launcher:
        touch(root, "/system/system_ext/priv-app/NexusLauncherRelease/NexusLauncherRelease.apk")
    touch(root, "/system/product/priv-app/GoogleDialer/GoogleDialer.apk")
    touch(root, "/system/product/priv-app/PrebuiltBugle/PrebuiltBugle.apk")
    touch(root, "/system/product/app/GoogleContacts/GoogleContacts.apk")
    if replaced:
        touch(root, "/system/system_ext/priv-app/PixelSetupWizard/PixelSetupWizard.apk")
    for p in ("/system/etc/permissions/privapp-permissions-experience.xml",
              "/system/etc/default-permissions/default-permissions-experience.xml",
              "/system/etc/sysconfig/sysconfig-experience.xml", "/system/product/media/bootanimation.zip",
              "/system/product/media/audio/ringtones/Experience_Horizon.ogg",
              "/system/product/media/audio/notifications/Experience_Bloom.ogg",
              "/system/product/media/audio/alarms/Experience_Daybreak.ogg",
              "/system/product/media/experience/wallpapers/experience_bloom.png",
              "/system/product/media/experience/wallpapers/experience_glass.png"):
        touch(root, p)
    for o in verify.PE12["static_overlays"]:
        touch(root, f"/system/product/overlay/{o}.apk")
    if accent:
        touch(root, "/system/product/overlay/ExperienceAccentIndigo.apk")
    touch(root, "/system/system_ext/apex/com.android.vndk.v28/lib64/libc++.so")
    touch(root, "/system/system_ext/apex/com.android.vndk.v29/lib64/libc++.so")


@unittest.skipUnless(HAVE_E2FS, "e2fsprogs missing")
class VerifyPe12Test(unittest.TestCase):
    SCRIPT = os.path.join(ROM, "verify-system-image.py")

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def image(self, **kw):
        tree = os.path.join(self.tmp, "tree")
        shutil.rmtree(tree, ignore_errors=True)
        pe12_tree(tree, **kw)
        img = os.path.join(self.tmp, "system.img")
        if os.path.exists(img):
            os.remove(img)
        mkimg(tree, img)
        return img

    def run_verify(self, img, *args):
        return subprocess.run([sys.executable, "-I", self.SCRIPT, img, "--edition", "GApps", *args],
                              capture_output=True, text=True)

    def test_pe12_image_passes(self):
        img = self.image()
        r = self.run_verify(img, "--base-profile", "pe12", "--expect-channel", "stable",
                            "--expect-ota-manifest", OTA + "experience-ui-12-gsi.json",
                            "--expect-build-number", "EXP2.0.0.202612081000.userdebug",
                            "--expect-security-patch", "2022-11-05",
                            "--expect-present", "/system/system_ext/apex/com.android.vndk.v28")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("[PASS] SDK 32", r.stdout)
        self.assertIn("[PASS] Pixel Launcher kept for recents", r.stdout)

    def test_records_base_identity_hooks(self):
        import zipfile
        verify = load("verify_system_image", self.SCRIPT)
        tree = os.path.join(self.tmp, "tree")
        jar = os.path.join(tree, "system", "framework", "framework.jar")
        os.makedirs(os.path.dirname(jar))
        with zipfile.ZipFile(jar, "w") as z:
            z.writestr("classes.dex", b"dex\n" + verify.PIXELPROPS_CLASS + b"\0isCallerSafetyNet\0"
                       b"google/raven/raven:13/TP1A.221105.002/9080065:user/release-keys\0")
            z.writestr("classes2.dex", b"dex\nother")
        img = os.path.join(self.tmp, "fw.img")
        mkimg(tree, img)
        got = verify.framework_identity_hooks(img, self.tmp)
        self.assertEqual(got, {"present": True, "keystore_attestation_hook": True, "spoofed_fingerprints":
                               ["google/raven/raven:13/TP1A.221105.002/9080065:user/release-keys"]})
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "framework.jar")))
        with zipfile.ZipFile(jar, "w") as z:
            z.writestr("classes.dex", b"dex\nclean")
        os.remove(img)
        mkimg(tree, img)
        self.assertEqual(verify.framework_identity_hooks(img, self.tmp)["present"], False)

    def test_default_profile_rejects_pe12_image(self):
        r = self.run_verify(self.image())
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("[FAIL] SDK 30", r.stdout)
        self.assertIn("[FAIL] Experience version 1.0.3", r.stdout)

    def test_pe12_failures(self):
        img = self.image(sdk="30", accent=True, replaced=True, launcher=False)
        r = self.run_verify(img, "--base-profile", "pe12", "--expect-security-patch", "2023-01-01",
                            "--expect-absent", "/system/system_ext/apex/com.android.vndk.v29")
        self.assertNotEqual(r.returncode, 0)
        for msg in ("[FAIL] SDK 32", "[FAIL] no accent overlay Indigo", "[FAIL] replaced app PixelSetupWizard not installed",
                    "[FAIL] Pixel Launcher kept for recents", "[FAIL] security patch level is the base's",
                    "[FAIL] absent /system/system_ext/apex/com.android.vndk.v29"):
            self.assertIn(msg, r.stdout)


@unittest.skipUnless(HAVE_E2FS, "e2fsprogs missing")
class FitRemoveTest(unittest.TestCase):
    SCRIPT = os.path.join(GSI, "fit-device-image.py")
    URL12 = OTA + "experience-ui-12-jkm-lx2.json"

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        tree = os.path.join(self.tmp, "tree")
        touch(tree, "/init", b"#!init")
        os.symlink("/system/bin/init", os.path.join(tree, "init.link"))
        touch(tree, "/system/build.prop", "ro.build.version.release=12\nro.build.version.sdk=32\n"
                                          f"ro.experience.updater.uri={OTA}experience-ui-12-gsi.json\n")
        touch(tree, "/system/system_ext/apex/com.android.vndk.v28/lib64/liba.so", b"a" * 9000)
        touch(tree, "/system/system_ext/apex/com.android.vndk.v29/lib64/liba.so", b"a" * 9000)
        touch(tree, "/system/system_ext/apex/com.android.vndk.v29/lib/libadf.so", b"b" * 5000)
        touch(tree, "/system/system_ext/apex/com.android.vndk.v29.apex", b"c" * 12000)
        touch(tree, "/system/product/app/Photos/Photos.apk", b"p" * 20000)
        os.symlink("Photos.apk", os.path.join(tree, "system/product/app/Photos/link.apk"))
        os.chmod(os.path.join(tree, "system/product/app/Photos/Photos.apk"), 0o640)
        self.img = os.path.join(self.tmp, "gsi.img")
        mkimg(tree, self.img)
        label = os.path.join(self.tmp, "label")
        with open(label, "wb") as f:
            f.write(b"u:object_r:system_file:s0\0")
        subprocess.run(["debugfs", "-w", "-R", f'ea_set -f "{label}" /system/build.prop security.selinux', self.img],
                       check=True, capture_output=True)
        self.man = os.path.join(self.tmp, "repack-manifest.json")
        with open(self.man, "w") as f:
            json.dump({"build_number": "EXP2.0.0.202612081000.userdebug", "image_bytes": os.path.getsize(self.img)}, f)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_fit(self, *args, url=None, out="out"):
        return subprocess.run([sys.executable, "-I", self.SCRIPT, "--image", self.img, "--gsi-manifest", self.man,
                               "--device", "jkm-lx2", "--partition-bytes", str(12 * 2**20),
                               "--ota-manifest-url", url or self.URL12, "--min-free-mb", "1",
                               "--out", os.path.join(self.tmp, out), *args], capture_output=True, text=True)

    def test_remove_logs_and_deletes(self):
        apex = "/system/system_ext/apex/com.android.vndk"
        r = self.run_fit("--remove", apex + ".v29", "--remove", apex + ".v29.apex",
                         "--remove", "/system/product/app/Photos")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = os.path.join(self.tmp, "out")
        img = os.path.join(out, "system.img")
        self.assertEqual(os.path.getsize(img), 12 * 2**20)
        ls = subprocess.run(["debugfs", "-R", "ls -p /system/system_ext/apex", img], capture_output=True, text=True).stdout
        self.assertIn("com.android.vndk.v28", ls)
        self.assertNotIn("com.android.vndk.v29", ls)
        with open(os.path.join(out, "repack-manifest.json")) as f:
            m = json.load(f)
        removed = {x["path"]: x["bytes"] for x in m["removed_for_device"]}
        self.assertEqual(removed[apex + ".v29"], 14000)
        self.assertEqual(removed[apex + ".v29.apex"], 12000)
        self.assertEqual(removed["/system/product/app/Photos"], 20000 + len("Photos.apk"))
        bp = subprocess.run(["debugfs", "-R", "cat /system/build.prop", img], capture_output=True, text=True).stdout
        self.assertIn("ro.experience.device=jkm-lx2", bp)
        self.assertIn(f"ro.experience.updater.uri={self.URL12}", bp)
        self.assertEqual(subprocess.run(["e2fsck", "-fn", img], capture_output=True).returncode, 0)

    def test_without_remove_no_new_manifest_field(self):
        r = self.run_fit()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(os.path.join(self.tmp, "out", "repack-manifest.json")) as f:
            self.assertNotIn("removed_for_device", json.load(f))

    def test_missing_path_fails(self):
        r = self.run_fit("--remove", "/system/product/app/NoSuchApp")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no such path", r.stderr)
        r = self.run_fit("--remove", "/vendor/lib")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("must be a path inside /system", r.stderr)

    def test_manifest_url_must_match_android_version(self):
        r = self.run_fit(url=OTA + "experience-ui-11-jkm-lx2.json")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("experience-ui-12-jkm-lx2.json", r.stderr)

    def test_streaming_digest_equals_full_digest(self):
        a = fit.tree_digest(self.img, os.path.join(self.tmp, "t1"))
        b = fit.tree_digest_streaming(self.img, os.path.join(self.tmp, "t2"))
        self.assertEqual(a, b)
        self.assertIn("system/product/app/Photos/Photos.apk", b)
        self.assertEqual(b["system/product/app/Photos/Photos.apk"][1] & 0o777, 0o640)
        self.assertEqual(b["init.link"][0], "l")


class OtaManifest12Test(unittest.TestCase):
    MAKE = os.path.join(ROM, "make-ota-manifest.py")
    CHECK = os.path.join(ROM, "check-ota-manifest.py")

    def make(self, d, name, *args):
        img = os.path.join(d, "ExperienceUI-2.0-arm64_bgN.img.xz")
        with open(img, "wb") as f:
            f.write(b"x" * 10)
        with open(os.path.join(d, "rm.json"), "w") as f:
            json.dump({"build_number": "EXP2.0.0.202612081000.userdebug", "build_id": "202612081000"}, f)
        out = os.path.join(d, name)
        r = subprocess.run([sys.executable, "-I", self.MAKE, "--file", img, "--target", "gsi", "--variant", "arm64_bgN",
                            "--url", "https://example.invalid/ExperienceUI-2.0-arm64_bgN.img.xz",
                            "--repack-manifest", os.path.join(d, "rm.json"), "--out", out, *args],
                           capture_output=True, text=True)
        return r, out

    def check(self, path):
        return subprocess.run([sys.executable, "-I", self.CHECK, path], capture_output=True, text=True)

    def test_android12_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            r, out = self.make(d, "experience-ui-12-gsi.json", "--android-version", "12", "--sdk", "32")
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(out) as f:
                m = json.load(f)
            self.assertEqual((m["android_version"], m["sdk"]), ("12", 32))
            self.assertEqual(self.check(out).returncode, 0)
            # A 2.0 manifest must never be served under the Android 11 name (1.x devices).
            wrong = os.path.join(d, "experience-ui-11-gsi.json")
            os.rename(out, wrong)
            bad = self.check(wrong)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("android_version", bad.stdout)

    def test_defaults_stay_android11(self):
        with tempfile.TemporaryDirectory() as d:
            r, out = self.make(d, "experience-ui-11-gsi.json")
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(out) as f:
                m = json.load(f)
            self.assertEqual((m["android_version"], m["sdk"]), ("11", 30))
            self.assertEqual(self.check(out).returncode, 0)

    def test_rejects_inconsistent_versions(self):
        with tempfile.TemporaryDirectory() as d:
            r, _ = self.make(d, "experience-ui-12-gsi.json", "--android-version", "12")  # sdk 30
            self.assertNotEqual(r.returncode, 0)
            r, _ = self.make(d, "experience-ui-11-gsi.json", "--android-version", "12", "--sdk", "32")
            self.assertNotEqual(r.returncode, 0)


@unittest.skipUnless(shutil.which("jarsigner") and shutil.which("keytool"), "needs a JDK")
class FlashableZipBuildTest(unittest.TestCase):
    """make-flashable-zip.py end to end: 1.0.3 writes its installer unchanged; 2.0 bakes in the
    image size and SHA-256."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.ks = os.path.join(cls.tmp, "k.p12")
        subprocess.run(["keytool", "-genkeypair", "-keystore", cls.ks, "-storetype", "PKCS12",
                        "-storepass", "android", "-alias", "testkey", "-keyalg", "RSA", "-keysize", "2048",
                        "-dname", "CN=test", "-validity", "2"], check=True, capture_output=True)
        cls.img = os.path.join(cls.tmp, "system.img")
        with open(cls.img, "wb") as f:
            f.write(os.urandom(12345))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def build(self, *extra):
        import zipfile
        out = tempfile.mkdtemp(dir=self.tmp)
        subprocess.run([sys.executable, "-I", os.path.join(GSI, "make-flashable-zip.py"), "--image", self.img,
                        "--out", out, "--name", "t", "--keystore", self.ks, "--storepass", "android",
                        "--alias", "testkey", *extra], check=True, capture_output=True)
        with zipfile.ZipFile(os.path.join(out, "t.zip")) as z:
            return z.read("META-INF/com/google/android/update-binary").decode()

    def test_lineage18_installer_unchanged(self):
        self.assertEqual(self.build(), flashzip.UPDATE_BINARY)

    def test_pe12_installer_has_size_and_sha(self):
        import hashlib
        ub = self.build("--profile", "pe12", "--title", "Experience UI 2.0 (Android 12 GSI)")
        with open(self.img, "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        self.assertIn("\nIMG_BYTES=12345\n", ub)
        self.assertIn(f"\nIMG_SHA256={sha}\n", ub)
        self.assertNotIn("@IMAGE_", ub)
        self.assertNotIn("@TITLE@", ub)
        self.assertEqual(subprocess.run(["sh", "-n", "/dev/stdin"], input=ub, text=True).returncode, 0)


class JkmInstaller20Test(unittest.TestCase):
    UB = os.path.join(GSI, "devices", "jkm-lx2", "update-binary-2.0")

    def setUp(self):
        with open(self.UB) as f:
            self.text = f.read()

    def test_safety_structure(self):
        self.assertEqual(subprocess.run(["sh", "-n", self.UB]).returncode, 0)
        self.assertEqual(self.text.count("dd "), 1)              # exactly one write ...
        self.assertIn('dd of="$SYS" ', self.text)                 # ... to the system partition
        for placeholder in ("IMG_BYTES=@IMAGE_BYTES@", "IMG_SHA256=@IMAGE_SHA256@", "@TITLE@"):
            self.assertIn(placeholder, self.text)
        with open(os.path.join(GSI, "devices", "jkm-lx2", "update-binary")) as f:
            v1 = f.read()
        # every 1.x safety check is still there
        for line in ('[ "$PART_BYTES" -ge "$IMG_BYTES" ] || abort',
                     '[ "$ZIP_BYTES" = "$IMG_BYTES" ] || abort',
                     '[ "$GOT" = "$IMG_SHA256" ] || abort',
                     'if [ "$GOT" != "$IMG_SHA256" ]; then'):
            self.assertIn(line, v1)
            self.assertIn(line, self.text)
        self.assertIn("FORMAT DATA", self.text)
        # no command that formats or deletes anything
        self.assertNotRegex(self.text, r"(?m)^\s*[^#\n]*\b(mkfs|make_ext4fs|mke2fs|twrp wipe|rm -rf?)\b")
        # the VNDK check runs before anything is written
        self.assertLess(self.text.index('[ "$VNDK" != "28" ]'), self.text.index('dd of="$SYS"'))

    def read_vndk(self, files):
        fn = re.search(r"^read_vndk\(\) \{.*?^\}", self.text, re.S | re.M).group(0)
        with tempfile.TemporaryDirectory() as d:
            for name, content in files.items():
                with open(os.path.join(d, name), "w") as f:
                    f.write(content)
            r = subprocess.run(["sh", "-c", f'VNDK=""\n{fn}\nread_vndk "$1"\nprintf %s "$VNDK"', "sh", d],
                               capture_output=True, text=True)
            return r.stdout

    def test_read_vndk_both_files(self):
        self.assertEqual(self.read_vndk({"build.prop": "ro.vndk.version=28\n"}), "28")
        self.assertEqual(self.read_vndk({"default.prop": "ro.vndk.version=28\r\n"}), "28")
        self.assertEqual(self.read_vndk({"default.prop": "ro.vndk.version=27\n", "build.prop": "ro.vndk.version=28\n"}), "28")
        self.assertEqual(self.read_vndk({"build.prop": "ro.vndk.version=30\n"}), "30")
        self.assertEqual(self.read_vndk({"build.prop": "ro.build.version.sdk=28\n"}), "")

    @unittest.skipIf(os.path.exists("/dev/block/by-name/vendor") or os.path.exists("/vendor/build.prop"),
                     "host looks like an Android device")
    def test_refuses_without_vndk28_vendor(self):
        with tempfile.TemporaryDirectory() as d:
            script = os.path.join(d, "ub.sh")
            with open(script, "w") as f:
                f.write(self.text.replace("@IMAGE_BYTES@", "4096").replace("@IMAGE_SHA256@", "0" * 64)
                        .replace("@TITLE@", "test"))
            r = subprocess.run(["sh", script, "3", "1", os.path.join(d, "none.zip")], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("VNDK 28", r.stdout)
            self.assertIn("Nothing was written", r.stdout)
            self.assertNotIn("Writing Experience UI", r.stdout)


if __name__ == "__main__":
    unittest.main()

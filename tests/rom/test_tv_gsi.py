"""Unit tests for the Android TV GSI helpers (scripts/gsi/tvlib.py) and the TV guards in
make-ota-manifest.py / check-ota-manifest.py. No image, SDK or network needed.
Run: python3 -m unittest discover -s tests/rom
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
spec = importlib.util.spec_from_file_location("tvlib", os.path.join(REPO, "scripts", "gsi", "tvlib.py"))
tvlib = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tvlib)

XMLTREE = '''N: android=http://schemas.android.com/apk/res/android (line=2)
  E: manifest (line=2)
    A: http://schemas.android.com/apk/res/android:versionCode(0x0101021b)=10001
    A: package="com.experience.tvlauncher" (Raw: "com.experience.tvlauncher")
      E: uses-permission (line=5)
        A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.permission.WRITE_SECURE_SETTINGS" (Raw: "android.permission.WRITE_SECURE_SETTINGS")
      E: application (line=6)
        A: http://schemas.android.com/apk/res/android:extractNativeLibs(0x010104ea)=false
          E: activity (line=7)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)=".HomeActivity" (Raw: ".HomeActivity")
              E: intent-filter (line=8)
                A: http://schemas.android.com/apk/res/android:priority(0x0101001c)=2
                  E: action (line=9)
                    A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.action.MAIN" (Raw: "android.intent.action.MAIN")
                  E: category (line=10)
                    A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.category.HOME" (Raw: "android.intent.category.HOME")
                  E: category (line=11)
                    A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.category.DEFAULT" (Raw: "android.intent.category.DEFAULT")
          E: activity (line=12)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="Disabled" (Raw: "Disabled")
            A: http://schemas.android.com/apk/res/android:enabled(0x0101000e)=false
              E: intent-filter (line=13)
                A: http://schemas.android.com/apk/res/android:priority(0x0101001c)=-1000
                  E: action (line=14)
                    A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.action.MAIN" (Raw: "android.intent.action.MAIN")
'''


def info_from(text):
    """manifest_info() on xmltree text, without aapt2."""
    orig = tvlib.xmltree
    tvlib.xmltree = lambda _a, _p: tvlib.parse_xmltree(text)
    try:
        return tvlib.manifest_info("aapt2", "x.apk")
    finally:
        tvlib.xmltree = orig


def home_app(pkg, cls, prio, enabled=True):
    return {"package": pkg, "app_enabled": True, "components": [{
        "kind": "activity", "name": f"{pkg}.{cls}", "enabled": enabled, "filters": [{
            "priority": prio, "actions": ["android.intent.action.MAIN"],
            "categories": ["android.intent.category.DEFAULT", "android.intent.category.HOME"]}]}]}


class ManifestParsing(unittest.TestCase):
    def test_components_and_priorities(self):
        info = info_from(XMLTREE)
        self.assertEqual(info["package"], "com.experience.tvlauncher")
        self.assertEqual(info["uses_permissions"], ["android.permission.WRITE_SECURE_SETTINGS"])
        self.assertIs(info["extract_native_libs"], False)
        home, disabled = info["components"]
        self.assertEqual(home["name"], "com.experience.tvlauncher.HomeActivity")
        self.assertEqual(home["filters"][0]["priority"], 2)
        self.assertEqual(disabled["name"], "com.experience.tvlauncher.Disabled")
        self.assertIs(disabled["enabled"], False)
        self.assertEqual(disabled["filters"][0]["priority"], -1000)

    def test_typed_hex_values(self):
        self.assertEqual(tvlib._value("(type 0x10)0xfffffc18"), -1000)
        self.assertEqual(tvlib._value("0x00000012"), 0x12)
        self.assertEqual(tvlib._value("@0x7f030016"), "@0x7f030016")


class Permissions(unittest.TestCase):
    def test_grant_classes(self):
        g = tvlib.grant_class
        self.assertEqual(g(0x0, True), "normal")
        self.assertEqual(g(0x1, False), "runtime")
        self.assertEqual(g(0x12, True), "privileged")           # signature|privileged
        self.assertEqual(g(0x12, False), "denied")              # ... but not in priv-app
        self.assertEqual(g(0x3, True), "privileged")            # signatureOrSystem
        self.assertEqual(g(0x2, True), "denied")                # signature only (DEVICE_POWER)
        self.assertEqual(g(0x2 | 0x40 | 0x80 | 0x400, False), "preinstalled")  # WRITE_SETTINGS
        self.assertEqual(g(0x2 | 0x40, False), "appop")
        self.assertEqual(g(0x2 | 0x800, True), "denied")        # signature|setup

    def test_check_app_manifest(self):
        levels = {"android.permission.DEVICE_POWER": 0x2, "android.permission.NETWORK_SETTINGS": 0x2,
                  "android.permission.WRITE_SECURE_SETTINGS": 0x32}
        settings = {"package": "com.experience.settings", "sharedUserId": None, "permissions_defined": {},
                    "uses_permissions": ["android.permission.DEVICE_POWER", "android.permission.WRITE_SECURE_SETTINGS"]}
        errs, rep = tvlib.check_app_manifest("ExperienceSettings", settings, levels, True)
        self.assertEqual(errs, [])  # DEVICE_POWER is tolerated with a documented fallback
        self.assertEqual(rep["android.permission.WRITE_SECURE_SETTINGS"], "privileged")
        settings["uses_permissions"].append("android.permission.NETWORK_SETTINGS")
        errs, _ = tvlib.check_app_manifest("ExperienceSettings", settings, levels, True)
        self.assertEqual(len(errs), 1)
        self.assertIn("NETWORK_SETTINGS", errs[0])
        system_uid = dict(settings, uses_permissions=[], sharedUserId="android.uid.system")
        errs, _ = tvlib.check_app_manifest("ExperienceSettings", system_uid, levels, True)
        self.assertTrue(any("sharedUserId" in e for e in errs))
        wrong_pkg = dict(settings, uses_permissions=[], package="com.example")
        errs, _ = tvlib.check_app_manifest("ExperienceSettings", wrong_pkg, levels, True)
        self.assertTrue(any("expected com.experience.settings" in e for e in errs))


class Resolution(unittest.TestCase):
    def setUp(self):
        self.base = [
            ("/system/system_ext/priv-app/LineageSetupWizard/x.apk", True,
             home_app("org.lineageos.setupwizard", "SetupWizardActivity", 9)),
            ("/system/product/priv-app/TvProvision/x.apk", True, home_app("com.android.tv.provision", "DefaultActivity", 3)),
            ("/system/system_ext/priv-app/TwoPanelSettingsOverlay/x.apk", True,
             home_app("com.android.tv.settings", "system.FallbackHome", -1000)),
            ("/system/product/priv-app/PrebuiltGmsCorePano/x.apk", True,
             home_app("com.google.android.gms", "kids.LockscreenActivity", 10, enabled=False)),
        ]
        self.ours = ("/system/priv-app/ExperienceTvLauncher/x.apk", True,
                     home_app("com.experience.tvlauncher", "HomeActivity", 2))

    def test_experience_home_wins_after_setup(self):
        winner, cands = tvlib.default_home(self.base + [self.ours])
        self.assertEqual(winner, tvlib.HOME_ACTIVITY)
        self.assertEqual([c[1] for c in cands], [tvlib.HOME_ACTIVITY])

    def test_tie_has_no_default(self):
        stock = ("/system/priv-app/TVLauncherNoGMS/x.apk", True, home_app("com.google.android.tvlauncher", "MainActivity", 2))
        winner, _ = tvlib.default_home(self.base + [self.ours, stock])
        self.assertIsNone(winner)

    def test_non_privileged_priority_is_clamped(self):
        other = ("/system/app/Other/x.apk", False, home_app("com.example.home", "Home", 50))
        winner, cands = tvlib.default_home(self.base + [self.ours, other])
        self.assertEqual(winner, tvlib.HOME_ACTIVITY)
        self.assertEqual(dict((c[1], c[0]) for c in cands)["com.example.home/com.example.home.Home"], 0)


class NativeLibs(unittest.TestCase):
    def _apk(self, path, entries, align=True):
        with zipfile.ZipFile(path, "w") as z:
            for name in entries:
                zi = zipfile.ZipInfo(name)
                zi.compress_type = zipfile.ZIP_STORED
                if align:  # zipalign -p style: pad the extra field so the data starts on 4096
                    pad = -(z.fp.tell() + 30 + len(name.encode())) % 4096
                    pad += 4096 if pad < 4 else 0
                    zi.extra = b"\x35\xd9" + (pad - 4).to_bytes(2, "little") + b"\0" * (pad - 4)
                z.writestr(zi, b"\x7fELF" + b"\0" * 100)

    def test_alignment_and_abi(self):
        with tempfile.TemporaryDirectory() as d:
            good = os.path.join(d, "good.apk")
            self._apk(good, ["lib/armeabi-v7a/libx.so", "lib/arm64-v8a/libx.so"])
            self.assertEqual(tvlib.native_libs(good)["problems"], [])
            no32 = os.path.join(d, "no32.apk")
            self._apk(no32, ["lib/arm64-v8a/libx.so"])
            self.assertTrue(any("armeabi-v7a" in p for p in tvlib.native_libs(no32)["problems"]))
            unaligned = os.path.join(d, "unaligned.apk")
            self._apk(unaligned, ["lib/armeabi-v7a/libx.so"], align=False)
            self.assertTrue(any("page-aligned" in p for p in tvlib.native_libs(unaligned)["problems"]))


class OtaGuards(unittest.TestCase):
    MAKE = os.path.join(REPO, "scripts", "rom", "make-ota-manifest.py")
    CHECK = os.path.join(REPO, "scripts", "rom", "check-ota-manifest.py")

    def _make(self, d, variant, target):
        rm = {"build_number": "EXP1.0.1.202612051900.userdebug", "build_id": "202612051900"}
        if variant:
            rm["variant"] = variant
        with open(os.path.join(d, "rm.json"), "w") as f:
            json.dump(rm, f)
        img = os.path.join(d, "ExperienceUI-1.0.1-tv-a64_bgN.img.xz")
        with open(img, "wb") as f:
            f.write(b"x" * 10)
        out = os.path.join(d, f"experience-ui-11-{target}.json")
        r = subprocess.run([sys.executable, "-I", self.MAKE, "--file", img, "--target", target, "--variant", "v",
                            "--url", "https://example.invalid/ExperienceUI-1.0.1-tv-a64_bgN.img.xz",
                            "--repack-manifest", os.path.join(d, "rm.json"), "--out", out],
                           capture_output=True, text=True)
        return r, out

    def test_tv_manifest_only_for_tv_images(self):
        with tempfile.TemporaryDirectory() as d:
            r, out = self._make(d, "tv", "tv")
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(out) as f:
                m = json.load(f)
            self.assertEqual(m["target"], "tv")
            self.assertFalse(m["channels"]["stable"]["boot_tested"])
            ok = subprocess.run([sys.executable, "-I", self.CHECK, out], capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stdout)
        with tempfile.TemporaryDirectory() as d:
            r, _ = self._make(d, "tv", "gsi")       # TV image into the phone manifest
            self.assertNotEqual(r.returncode, 0)
        with tempfile.TemporaryDirectory() as d:
            r, _ = self._make(d, None, "tv")        # phone image into the TV manifest
            self.assertNotEqual(r.returncode, 0)
        with tempfile.TemporaryDirectory() as d:
            r, _ = self._make(d, None, "gsi")       # phone path unchanged
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_check_rejects_target_name_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            r, out = self._make(d, "tv", "tv")
            self.assertEqual(r.returncode, 0, r.stderr)
            wrong = os.path.join(d, "experience-ui-11-gsi.json")
            os.rename(out, wrong)
            bad = subprocess.run([sys.executable, "-I", self.CHECK, wrong], capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("does not match the file name", bad.stdout)


if __name__ == "__main__":
    unittest.main()

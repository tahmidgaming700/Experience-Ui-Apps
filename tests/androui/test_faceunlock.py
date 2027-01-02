"""Static checks for EarthOS Face Unlock (apps/experience-suite/faceunlock).

  python3 -m pytest tests/androui/test_faceunlock.py -q

Stdlib only. There is no Android SDK here, so this cannot compile the module; instead it checks the
things that matter for this standalone camera look-to-unlock add-on without a device:

  * the module is registered in settings.gradle.kts as a STANDALONE app (never in the ROM's
    cross-checked experienceApps list), with applicationId com.experience.faceunlock kept;
  * every Kotlin source has balanced braces/parens/brackets (strings and comments stripped first)
    and every internal `com.experience.faceunlock.*` import resolves to a declaration in the module;
  * ON-DEVICE ONLY: no INTERNET permission, and no networking/telemetry APIs are imported anywhere,
    so face data can never leave the phone;
  * the manifest wires the camera foreground service, the (empty-policy) device-admin receiver and
    the show-when-locked keyguard-dismiss activity;
  * the device-admin policy is empty (no wipe / force-lock / reset-password), so the PIN/pattern
    credential cannot be weakened;
  * the UI carries the honest, convenience-grade security framing and keeps the PIN/pattern fallback.

The Kotlin unit tests for the template/match logic are in src/test (./gradlew :faceunlock:test).
"""
import os
import re
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SUITE = os.path.join(REPO, "apps", "experience-suite")
APP = os.path.join(SUITE, "faceunlock")
MAIN = os.path.join(APP, "src", "main")
MANIFEST = os.path.join(MAIN, "AndroidManifest.xml")
A = "{http://schemas.android.com/apk/res/android}"
PKG = "com.experience.faceunlock"

# Networking / telemetry APIs that must never appear (all matching is on-device).
NETWORK = re.compile(
    r"\b(java\.net\.|okhttp|okhttp3|retrofit|HttpURLConnection|URLConnection|"
    r"android\.permission\.INTERNET|Firebase|Analytics|Crashlytics|getOutputStream|openConnection)\b"
)


def kt_files():
    for d, _s, fs in os.walk(os.path.join(MAIN, "java")):
        for f in fs:
            if f.endswith(".kt"):
                yield os.path.join(d, f)


def strip_kotlin(text):
    """Remove comments, string literals and char literals so only code structure remains."""
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        two = text[i:i + 2]
        if two == "//":
            j = text.find("\n", i)
            i = n if j == -1 else j
        elif two == "/*":
            j = text.find("*/", i + 2)
            i = n if j == -1 else j + 2
        elif two == '""' and text[i:i + 3] == '"""':
            j = text.find('"""', i + 3)
            i = n if j == -1 else j + 3
        elif c == '"':
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
            i += 1
        elif c == "'":
            i += 1
            while i < n and text[i] != "'":
                i += 2 if text[i] == "\\" else 1
            i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


class TestRegistration(unittest.TestCase):
    def test_standalone_registration_keeps_application_id(self):
        s = open(os.path.join(SUITE, "settings.gradle.kts")).read()
        standalone = re.search(r"val experienceStandaloneApps = listOf\((.*?)\)", s, re.S).group(1)
        self.assertIn("faceunlock", standalone.replace('"', "").replace(" ", "").split(","),
                      "faceunlock must be a standalone app (not in the cross-checked experienceApps)")
        rom_apps = re.search(r"val experienceApps = listOf\((.*?)\)", s, re.S).group(1)
        self.assertNotIn("faceunlock", rom_apps.replace('"', "").replace(" ", "").split(","),
                         "faceunlock must NOT be in experienceApps (would break check-tree cross-check)")
        b = open(os.path.join(APP, "build.gradle.kts")).read()
        self.assertIn('applicationId = "com.experience.faceunlock"', b)
        self.assertIn('namespace = "com.experience.faceunlock"', b)


class TestKotlinStructure(unittest.TestCase):
    def test_braces_parens_brackets_balanced(self):
        files = list(kt_files())
        self.assertTrue(files, "no Kotlin sources found")
        for p in files:
            code = strip_kotlin(open(p, encoding="utf-8").read())
            for open_c, close_c in (("{", "}"), ("(", ")"), ("[", "]")):
                self.assertEqual(code.count(open_c), code.count(close_c),
                                 f"{os.path.relpath(p, REPO)}: unbalanced {open_c}{close_c}")

    def test_internal_imports_resolve(self):
        files = list(kt_files())
        decls = set()
        decl_re = re.compile(r"\b(?:class|object|interface|enum class|data class|fun|val|const val)\s+([A-Za-z_][A-Za-z0-9_]*)")
        for p in files:
            for m in decl_re.finditer(open(p, encoding="utf-8").read()):
                decls.add(m.group(1))
        for p in files:
            for line in open(p, encoding="utf-8"):
                m = re.match(r"\s*import\s+(com\.experience\.faceunlock\.[A-Za-z0-9_.]+)", line)
                if not m:
                    continue
                simple = m.group(1).split(".")[-1]
                if simple in ("R", "BuildConfig"):  # generated at build time
                    continue
                self.assertIn(simple, decls, f"{os.path.relpath(p, REPO)}: import of unknown {simple}")

    def test_every_source_declares_the_package(self):
        for p in kt_files():
            head = open(p, encoding="utf-8").read()
            self.assertRegex(head, r"package\s+com\.experience\.faceunlock",
                             f"{os.path.relpath(p, REPO)}: wrong/missing package")


class TestOnDeviceOnly(unittest.TestCase):
    def test_no_internet_permission(self):
        perms = {e.get(A + "name") for e in ET.parse(MANIFEST).getroot().iter("uses-permission")}
        self.assertNotIn("android.permission.INTERNET", perms,
                         "face unlock must have NO internet access (on-device only)")
        self.assertIn("android.permission.CAMERA", perms)

    def test_no_networking_or_telemetry_in_sources(self):
        for p in kt_files():
            text = open(p, encoding="utf-8").read()
            m = NETWORK.search(text)
            self.assertIsNone(m, f"{os.path.relpath(p, REPO)}: networking/telemetry API {m and m.group(0)}")

    def test_build_gradle_has_no_network_libs(self):
        b = open(os.path.join(APP, "build.gradle.kts")).read()
        for bad in ("retrofit", "okhttp", "firebase", "analytics", "play-services-mlkit"):
            self.assertNotIn(bad, b.lower(), f"unexpected network/cloud dependency: {bad}")
        # bundled on-device ML Kit model (no Google Play services / network dependency)
        self.assertIn("com.google.mlkit:face-detection", b)


class TestManifestWiring(unittest.TestCase):
    def setUp(self):
        self.root = ET.parse(MANIFEST).getroot()

    def test_camera_foreground_service(self):
        svc = [s for s in self.root.iter("service") if s.get(A + "name") == ".service.ScreenUnlockService"]
        self.assertEqual(len(svc), 1)
        self.assertEqual(svc[0].get(A + "foregroundServiceType"), "camera")
        self.assertEqual(svc[0].get(A + "exported"), "false")

    def test_device_admin_receiver_guarded(self):
        rec = [r for r in self.root.iter("receiver") if r.get(A + "name") == ".service.UnlockAdminReceiver"]
        self.assertEqual(len(rec), 1)
        self.assertEqual(rec[0].get(A + "permission"), "android.permission.BIND_DEVICE_ADMIN")

    def test_dismiss_activity_shows_when_locked(self):
        act = [a for a in self.root.iter("activity") if a.get(A + "name") == ".unlock.DismissKeyguardActivity"]
        self.assertEqual(len(act), 1)
        self.assertEqual(act[0].get(A + "showWhenLocked"), "true")
        self.assertEqual(act[0].get(A + "exported"), "false")


class TestSecurityGuardrails(unittest.TestCase):
    def test_device_admin_policy_is_empty(self):
        # Check the actual policy elements, not the explanatory comment.
        root = ET.parse(os.path.join(MAIN, "res", "xml", "device_admin.xml")).getroot()
        policies = [el for up in root.iter("uses-policies") for el in list(up)]
        policies += [el.tag for el in root.iter("uses-policy")]
        self.assertEqual([], [p for p in policies], "device-admin must request no policies")

    def test_ui_has_honest_security_framing(self):
        home = open(os.path.join(MAIN, "java", "com", "experience", "faceunlock", "ui", "FaceUnlockHome.kt")).read()
        self.assertIn("less secure", home.lower())
        self.assertIn("photo", home.lower())
        self.assertRegex(home, r"PIN")
        self.assertIn("boot_tested=false", home)

    def test_service_keeps_pin_fallback_on_no_match(self):
        svc = open(os.path.join(MAIN, "java", "com", "experience", "faceunlock", "service", "ScreenUnlockService.kt")).read()
        # A match leads to a dismiss request; a non-match must not touch the lock.
        self.assertIn("DismissKeyguardActivity.launch", svc)
        self.assertRegex(svc, r"NoMatch")


if __name__ == "__main__":
    unittest.main()

"""Static checks of Experience Desktop, the desktop shell of Experience Desktop OS.

  python3 -m unittest discover -s tests/desktopos -p 'test_shell_app.py' -v

Stdlib only. Checks the Gradle registration, the manifest's HOME filter, that the privileged permissions
the manifest requests are exactly the ones allow-listed in desktop-os/overlay (the base image sets
ro.control_privapp_permissions=enforce: a missing entry stops Android from booting), that no requested
permission is one a privileged app cannot get on Android 13, the hidden-API allow-list, and that the shell
ships no other vendor's names. The Kotlin unit and Robolectric tests are in
apps/experience-suite/desktopos/src/test (./gradlew :desktopos:testDebugUnitTest).
"""
import os
import re
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SUITE = os.path.join(REPO, "apps", "experience-suite")
APP = os.path.join(SUITE, "desktopos")
MANIFEST = os.path.join(APP, "src", "main", "AndroidManifest.xml")
OVERLAY = os.path.join(REPO, "desktop-os", "overlay")
PRIVAPP = os.path.join(OVERLAY, "system", "etc", "permissions", "privapp-permissions-com.experience.desktopos.xml")
SYSCONFIG = os.path.join(OVERLAY, "system", "etc", "sysconfig", "experience-desktopos.xml")
PACKAGE = "com.experience.desktopos"
A = "{http://schemas.android.com/apk/res/android}"

# protectionLevel of every permission the shell may request, copied from AOSP android13-release
# frameworks/base/core/res/AndroidManifest.xml. A permission missing here fails the test: look it up
# there before adding it.
PROTECTION = {
    "android.permission.REAL_GET_TASKS": "signature|privileged",
    "android.permission.WRITE_SECURE_SETTINGS": "signature|privileged|development|role|installer",
    "android.permission.REBOOT": "signature|privileged",
    "android.permission.SHUTDOWN": "signature|privileged|role",
    "android.permission.ACCESS_NOTIFICATIONS": "signature|privileged|appop",
    "android.permission.FORCE_STOP_PACKAGES": "signature|privileged",
    "android.permission.REORDER_TASKS": "normal",
    "android.permission.EXPAND_STATUS_BAR": "normal",
    "android.permission.SET_WALLPAPER": "normal",
    "android.permission.QUERY_ALL_PACKAGES": "normal",
    "android.permission.ACCESS_NETWORK_STATE": "normal|instant",
    "android.permission.ACCESS_WIFI_STATE": "normal",
    "android.permission.REQUEST_DELETE_PACKAGES": "normal",
}
# Never requested: what Android 13 gives no privileged app (signature-only or role-only).
NOT_FOR_PRIVAPPS = {
    "android.permission.DEVICE_POWER", "android.permission.MANAGE_DEVICE_ADMINS", "android.permission.INJECT_EVENTS",
    "android.permission.STATUS_BAR_SERVICE", "android.permission.MANAGE_ACTIVITY_TASKS", "android.permission.MANAGE_ACTIVITY_STACKS",
    "android.permission.INTERNAL_SYSTEM_WINDOW", "android.permission.MANAGE_NOTIFICATION_LISTENERS", "android.permission.REMOVE_TASKS",
    "android.permission.CONTROL_KEYGUARD", "android.permission.INTERNET",
}
FORBIDDEN = re.compile(r"\b(google|apple|youtube|microsoft|chrome|gmail|play store|" + "mac" + r"os)\b|windows key|windows 1[01]", re.I)


def manifest():
    return ET.parse(MANIFEST).getroot()


def requested():
    return {e.get(A + "name") for e in manifest().iter("uses-permission")}


class ShellApp(unittest.TestCase):
    def test_registered_as_standalone_app_only(self):
        s = open(os.path.join(SUITE, "settings.gradle.kts")).read()
        rom = re.search(r"val experienceApps = listOf\((.*?)\)", s, re.S).group(1)
        tv = re.search(r"val experienceTvApps = listOf\((.*?)\)", s, re.S).group(1)
        standalone = re.search(r"val experienceStandaloneApps = listOf\((.*?)\)", s, re.S).group(1)
        self.assertIn('"desktopos"', standalone)
        self.assertNotIn('"desktopos"', rom)
        self.assertNotIn('"desktopos"', tv)
        g = open(os.path.join(APP, "build.gradle.kts")).read()
        self.assertIn('applicationId = "com.experience.desktopos"', g)
        self.assertRegex(g, r"targetSdk = 33\b")

    def test_home_activity_wins_the_home_role(self):
        homes = []
        for act in manifest().iter("activity"):
            for f in act.iter("intent-filter"):
                cats = {c.get(A + "name") for c in f.iter("category")}
                acts = {a.get(A + "name") for a in f.iter("action")}
                if "android.intent.category.HOME" in cats:
                    homes.append((act, f, cats, acts))
        self.assertEqual(len(homes), 1)
        act, f, cats, acts = homes[0]
        self.assertEqual(act.get(A + "name"), ".ui.DesktopActivity")
        self.assertEqual(acts, {"android.intent.action.MAIN"})  # a protected action would cap the priority to 0
        self.assertIn("android.intent.category.DEFAULT", cats)
        prio = int(f.get(A + "priority", "0"))
        # Above Provision (1) and Launcher3QuickStep (0), below TSCalibration2 (100), which must run first.
        self.assertTrue(1 < prio < 100, prio)
        self.assertEqual(act.get(A + "launchMode"), "singleTask")
        # The settings are reachable from any launcher.
        launchers = [a.get(A + "name") for a in manifest().iter("activity")
                     if any(c.get(A + "name") == "android.intent.category.LAUNCHER" for c in a.iter("category"))]
        self.assertEqual(launchers, [".ui.SettingsActivity"])

    def test_privapp_allowlist_matches_manifest_exactly(self):
        perms = requested()
        unknown = perms - set(PROTECTION)
        self.assertFalse(unknown, f"look up the protectionLevel in AOSP 13 and add to PROTECTION: {unknown}")
        privileged = {p for p in perms if "privileged" in PROTECTION[p].split("|")}
        root = ET.parse(PRIVAPP).getroot()
        blocks = [b for b in root.iter("privapp-permissions") if b.get("package") == PACKAGE]
        self.assertEqual(len(blocks), 1)
        listed = [p.get("name") for p in blocks[0].iter("permission")]
        self.assertEqual(len(listed), len(set(listed)), "duplicates")
        self.assertEqual(set(listed), privileged)
        self.assertFalse(list(blocks[0].iter("deny-permission")))

    def test_requests_nothing_a_privileged_app_cannot_get(self):
        perms = requested()
        self.assertFalse(perms & NOT_FOR_PRIVAPPS)
        for p in perms:
            levels = PROTECTION[p].split("|")
            self.assertTrue("normal" in levels or "privileged" in levels, f"{p} is {PROTECTION[p]}")

    def test_hidden_api_allowlist(self):
        root = ET.parse(SYSCONFIG).getroot()
        self.assertEqual(root.tag, "config")
        self.assertEqual([e.get("package") for e in root.iter("hidden-api-whitelisted-app")], [PACKAGE])
        self.assertEqual({e.tag for e in root}, {"hidden-api-whitelisted-app"})

    def test_overlay_is_xml_config_only(self):
        files = [os.path.relpath(os.path.join(d, f), OVERLAY) for d, _s, fs in os.walk(OVERLAY) for f in fs]
        for rel in files:
            self.assertTrue(rel.startswith(os.path.join("system", "etc") + os.sep) and rel.endswith(".xml"), rel)
            ET.parse(os.path.join(OVERLAY, rel))
            self.assertNotIn("build.prop", rel)

    def test_notification_listener_and_device_admin_are_protected(self):
        m = manifest()
        svc = [s for s in m.iter("service") if s.get(A + "name") == ".system.NotificationCountService"][0]
        self.assertEqual(svc.get(A + "permission"), "android.permission.BIND_NOTIFICATION_LISTENER_SERVICE")
        rcv = [r for r in m.iter("receiver") if r.get(A + "name") == ".system.LockAdminReceiver"][0]
        self.assertEqual(rcv.get(A + "permission"), "android.permission.BIND_DEVICE_ADMIN")
        admin = ET.parse(os.path.join(APP, "src", "main", "res", "xml", "device_admin.xml")).getroot()
        self.assertEqual([e.tag for e in admin.find("uses-policies")], ["force-lock"])
        flyout = [a for a in m.iter("activity") if a.get(A + "name") == ".ui.FlyoutActivity"][0]
        self.assertEqual(flyout.get(A + "exported"), "false")

    def test_no_vendor_names_or_identity_changes(self):
        roots = [os.path.join(APP, "src", "main"), OVERLAY, os.path.join(APP, "README.md"), os.path.join(APP, "build.gradle.kts")]
        for root in roots:
            paths = [root] if os.path.isfile(root) else [os.path.join(d, f) for d, _s, fs in os.walk(root) for f in fs]
            for p in paths:
                text = open(p, encoding="utf-8", errors="ignore").read()
                m = FORBIDDEN.search(text)
                self.assertIsNone(m, f"{p}: {m and m.group(0)}")
                if p.endswith(".kt"):
                    # No identity or spoofing properties are written; only ro.experience.* is read.
                    self.assertNotRegex(text, r'"ro\.(build|product|system|vendor)[.a-z_]*"', p)
                    self.assertNotIn("setprop", text)

    def test_about_screen_source_pins_match_base_lock(self):
        lock = {}
        with open(os.path.join(REPO, "desktop-os", "base.lock")) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    lock[k] = v
        with open(os.path.join(APP, "src", "main", "java", "com", "experience", "desktopos", "model", "Status.kt")) as f:
            about = f.read()
        for key in ("kernel_source_url", "kernel_source_ref", "kernel_source_branch",
                    "kernelsu_source_url", "kernelsu_source_ref", "installer_source_url", "installer_source_ref"):
            self.assertIn(key, lock)
            self.assertIn(lock[key], about, key)

    def test_readme_documents_the_home_mechanism(self):
        r = open(os.path.join(APP, "README.md")).read()
        for needle in ("HomeRoleBehavior", "getFallbackHolder", "android13-release", "ro.control_privapp_permissions=enforce",
                       "enable_freeform_support", "not been tested on a real PC"):
            self.assertTrue(needle in r, needle)


if __name__ == "__main__":
    unittest.main()

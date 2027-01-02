"""Experience Updater in EarthOS S Desktop: static checks of the image integration and the app.

  python3 -m unittest discover -s tests/desktopos -p 'test_updater_desktop.py' -v

The app's behaviour is unit-tested in apps/experience-suite/updater/src/test (Gradle). These checks tie
it to the image: apps.txt, the permissions a plain system app may hold, the package list the app shows,
the release tag and ISO names the remaster writes, and the boot test.
"""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SUITE = os.path.join(REPO, "apps", "experience-suite")
APP = os.path.join(SUITE, "updater")
SRC = os.path.join(APP, "src", "main", "java", "com", "experience", "updater")
# The reusable OTA logic (logic/) moved into the shared :updater-core library; the standalone
# updater app uses it via that dependency.
CORE_SRC = os.path.join(SUITE, "updater-core", "src", "main", "java", "com", "experience", "updater")
CONFIG = os.path.join(REPO, "desktop-os")
sys.path.insert(0, os.path.join(REPO, "scripts", "desktopos"))
import version as product_version  # noqa: E402

# Normal-level permissions (granted at install) plus the runtime notification permission: all a plain
# /system/app app may use without a privapp-permissions entry.
ALLOWED = {
    "android.permission.INTERNET", "android.permission.ACCESS_NETWORK_STATE",
    "android.permission.FOREGROUND_SERVICE", "android.permission.FOREGROUND_SERVICE_DATA_SYNC",
    "android.permission.POST_NOTIFICATIONS", "android.permission.WAKE_LOCK",
    "android.permission.RECEIVE_BOOT_COMPLETED",
}


def read(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return f.read()


def apps_rows():
    out = []
    for ln in read(CONFIG, "apps.txt").splitlines():
        ln = ln.split("#", 1)[0].strip()
        if ln:
            out.append(ln.split())
    return out


def application_id(module):
    g = read(SUITE, module, "build.gradle.kts")
    return re.search(r'applicationId = "([^"]+)"', g).group(1)


class UpdaterInDesktopOs(unittest.TestCase):
    def test_preinstalled_as_a_plain_system_app(self):
        rows = apps_rows()
        self.assertIn(["updater", "system/app", "ExperienceUpdater"], rows)
        self.assertEqual(application_id("updater"), "com.experience.updater")
        # no privileged allow-list entry is needed, and none exists (the base enforces them for priv-apps only)
        perms = os.path.join(CONFIG, "overlay", "system", "etc", "permissions")
        for f in os.listdir(perms):
            self.assertNotIn("com.experience.updater", read(perms, f), f)
        self.assertNotIn("updater (it updates Experience ROM phones)", read(CONFIG, "apps.txt"))

    def test_requests_only_normal_and_runtime_permissions(self):
        m = read(APP, "src", "main", "AndroidManifest.xml")
        used = set(re.findall(r'<uses-permission android:name="([^"]+)"', m))
        self.assertTrue(used <= ALLOWED, used - ALLOWED)
        self.assertNotIn("sharedUserId", m)
        self.assertNotIn("android:persistent", m)
        # services are not exported; the job service is bound by the system only
        self.assertRegex(m, r'android:name="\.desktop\.DesktopDownloadService"\s+android:exported="false"')
        self.assertRegex(m, r'android:name="\.desktop\.DesktopCheckJob"\s+android:exported="false"\s+android:permission="android.permission.BIND_JOB_SERVICE"')

    def test_app_list_matches_apps_txt(self):
        """DesktopGuide.APPS and the manifest's <queries> name exactly the packages of apps.txt."""
        want = {application_id(m) for m, _p, _n in apps_rows()}
        guide = read(SRC, "desktop", "DesktopGuide.kt")
        listed = set(re.findall(r'"(com\.experience\.[a-z]+)" to "', guide))
        self.assertEqual(listed, want)
        queries = set(re.findall(r'<package android:name="([^"]+)" />', read(APP, "src", "main", "AndroidManifest.xml")))
        self.assertEqual(queries, want - {"com.experience.updater"})

    def test_release_and_iso_names_match_the_pipeline(self):
        r = read(SRC, "desktop", "DesktopReleases.kt")
        self.assertIn('const val OWNER_REPO = "tahmidgaming700/Experience-Ui-Apps"', r)
        self.assertIn('const val TAG_PREFIX = "experience-desktop-os-"', r)
        self.assertIn('fun isoName(version: String) = "EarthOSDesktop-$version-x86_64.iso"', r)
        self.assertIn('const val SUMS = "SHA256SUMS"', r)
        v = product_version.read()
        self.assertEqual(product_version.iso_name(v) + ".iso", f"EarthOSDesktop-{v}-x86_64.iso")
        # remaster.sh splits as <iso>.partNN (two digits), which the app joins in order
        self.assertIn('split -b 2000M -d -a 2 "$OUT/$NAME.iso" "$OUT/$NAME.iso.part"', read(REPO, "scripts", "desktopos", "remaster.sh"))
        self.assertIn('PART = Regex("^\\\\.part(\\\\d{2,3})$")', r)
        wf = read(REPO, ".github", "workflows", "experience-desktop-os.yml")
        self.assertIn("sha256sum ./* | sed 's# \\./# #' > SHA256SUMS", wf)      # "<hash>  <name>", what parseSums reads
        # the property the app detects Desktop OS by is the one the image sets
        self.assertIn('const val VERSION_PROP = "ro.experience.desktop.version"', read(SRC, "desktop", "DesktopOs.kt"))
        self.assertIn('--prop "ro.experience.desktop.version=$VERSION"', read(REPO, "scripts", "desktopos", "remaster.sh"))

    def test_desktop_mode_never_uses_root_recovery_or_phone_manifests(self):
        for f in os.listdir(os.path.join(SRC, "desktop")):
            text = read(SRC, "desktop", f)
            for word in ("Root", "RecoveryPaths", "Manifests", "InstallSteps", "openrecoveryscript", '"su"'):
                self.assertNotIn(word, text, f"{f}: {word}")
        screen = read(SRC, "ui", "DesktopScreen.kt")
        for word in ("InstallSteps", "onInstallRoot", "recovery", "microSD"):
            self.assertNotIn(word, screen)
        main = read(SRC, "MainActivity.kt")
        self.assertIn("if (desktop != null) DesktopContent(desktop) else PhoneContent()", main)
        model = read(SRC, "UpdaterModel.kt")
        self.assertIn("if (DeviceInfo.desktop != null) return", model)
        gate = read(CORE_SRC, "logic", "DeviceGate.kt")
        self.assertIn("props[DESKTOP_VERSION_KEY]", gate)

    def test_boot_test_requires_the_updater(self):
        bt = read(REPO, "scripts", "desktopos", "boottest.py")
        self.assertIn('UPDATER_PKG = "com.experience.updater"', bt)
        self.assertIn('pm list packages -s {UPDATER_PKG}', bt)
        self.assertIn('self.res["checks"].get("updater_system_app")', bt)
        wf = read(REPO, ".github", "workflows", "experience-desktop-os.yml")
        self.assertIn('r.get("checks", {}).get("updater_system_app")', wf)
        self.assertIn("test \"$(\"$BT/aapt2\" dump packagename apks/ExperienceUpdater.apk)\" = com.experience.updater", wf)

    def test_on_the_desktop_by_default(self):
        apps = read(SUITE, "desktopos", "src", "main", "java", "com", "experience", "desktopos", "model", "Apps.kt")
        self.assertIn('val UPDATER = listOf("com.experience.updater")', apps)
        self.assertRegex(apps, r"fun desktop\(.*\n\s+pick\(listOf\(FILES, browserRole\(browser\), NOTES, UPDATER, STORE, SETTINGS\)")
        # a 1.0 desktop kept by an upgrade gets it once (own flag), see SystemSetup.addUpdaterOnce
        setup = read(SUITE, "desktopos", "src", "main", "java", "com", "experience", "desktopos", "system", "SystemSetup.kt")
        self.assertIn("addUpdaterOnce(list)", setup)
        self.assertIn("store.updaterPinDone = true", setup)

    def test_daily_check_starts_at_boot(self):
        manifest = read(APP, "src", "main", "AndroidManifest.xml")
        self.assertRegex(manifest, r'(?s)<receiver\s+android:name="\.desktop\.DesktopBootReceiver"\s+android:exported="false">.*?android\.intent\.action\.BOOT_COMPLETED')
        self.assertIn("DesktopCheckJob.sync(context)", read(SRC, "desktop", "DesktopBootReceiver.kt"))

    def test_upgrade_steps_follow_the_installer(self):
        g = read(SRC, "desktop", "DesktopGuide.kt")
        lock = read(CONFIG, "base.lock")
        self.assertIn("installer_source_ref=bec189cd65d7a789ee3f0242e9df7f4296368ee7", lock)
        for want in ("Do not re-format", "Would you like to upgrade it?", "data.img", "android-<VER>",
                     "Install to hard disk", "not been tried on a real PC"):
            self.assertIn(want, g)
        # GRUB is written before try_upgrade renames the folder: skipping it leaves a grub.cfg that
        # points to the old folder, so the steps say to install it again (both labels as shipped).
        self.assertIn("do not Skip it", g)
        self.assertIn('\\"Grub2 EFI Bootloader\\"', g)
        self.assertIn("Grub2 EFI Bootloader", read(REPO, "scripts", "desktopos", "brand_boot.py"))
        notes = read(REPO, "docs", "releases", "experience-desktop-os-1.0.1.md")
        self.assertIn("do not Skip it", notes)
        self.assertIn("Auto update an existing installation", notes)
        self.assertIn("Auto update an existing installation", read(CONFIG, "boot", "android.cfg"))
        # the ISO is on the PC being upgraded: how it gets onto the stick
        self.assertIn("copy it to the Ventoy stick with Files", g)
        # the installer's folder is android-$VER, VER from the initrd's 00-ver (brand_boot.py ver)
        self.assertIn('f"VER={os_ver}"', read(REPO, "scripts", "desktopos", "brand_boot.py"))

    def test_plain_words(self):
        word = "mac" + "os"
        for d, _s, fs in os.walk(os.path.join(APP, "src")):
            for f in fs:
                if f.endswith((".kt", ".xml")):
                    text = read(d, f).lower()
                    self.assertIsNone(re.search(rf"\b{word}\b", text), f)
        screen = read(SRC, "ui", "DesktopScreen.kt") + read(SRC, "desktop", "DesktopGuide.kt")
        for vendor in ("Acer", "Lenovo", "Dell", "ASUS", "Huawei", "Samsung", "Microsoft", "Windows", "Google"):
            self.assertIsNone(re.search(rf"\b{vendor}\b", screen), vendor)


if __name__ == "__main__":
    unittest.main()

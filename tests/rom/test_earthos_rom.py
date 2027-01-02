"""EarthOS ROM for the JKM-LX2: the .github/workflows/jkm-lx2-earthos.yml workflow.

Structural checks (no root / no network / no image build), in the spirit of test_pe_su.py: the
EarthOS workflow takes the SAME SHA-pinned Pixel Experience 13 slim GSI base at its LOWEST security
patch (unchanged) and rebuilds it as EROFS with phh-su, the EarthOS Intelligence spark boot
animation and the FOUR EarthOS app APKs (settings, setupwizard as priv-app, intelligence,
faceunlock) added via make-erofs-system.py --add-manifest; it signs a flashable zip with the AOSP
test key and offers the build as the Android-13 entry in pixel-experience-jkm-lx2.json. The heavy
image build runs only in CI (it needs the upstream PE base). boot_tested stays false.

Run: python3 -m pytest tests/rom/test_earthos_rom.py -q
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
WF = os.path.join(REPO, ".github", "workflows", "jkm-lx2-earthos.yml")
ADD_MANIFEST = os.path.join(REPO, "scripts", "gsi", "updater-app", "make-add-manifest.py")
BASE_MANIFEST_PY = os.path.join(REPO, "scripts", "gsi", "pe-pure-base-manifest.py")

try:
    import yaml
except ImportError:
    yaml = None


def read(p):
    with open(p) as f:
        return f.read()


SRC = read(WF)

# The four EarthOS apps and where each must land.
APPS = {
    "settings": ("com.experience.settings", "ExperienceSettings", "app"),
    "setupwizard": ("com.experience.setupwizard", "ExperienceSetupWizard", "priv-app"),
    "intelligence": ("com.experience.intelligence", "ExperienceIntelligence", "app"),
    "faceunlock": ("com.experience.faceunlock", "ExperienceFaceUnlock", "app"),
}


class WorkflowExists(unittest.TestCase):
    def test_workflow_present(self):
        self.assertTrue(os.path.isfile(WF), "jkm-lx2-earthos.yml missing")

    @unittest.skipIf(yaml is None, "PyYAML not installed")
    def test_workflow_is_valid_yaml(self):
        doc = yaml.safe_load(SRC)
        self.assertIn("jobs", doc)
        self.assertEqual(set(doc["jobs"]), {"apps", "build", "release"})
        # The image build waits for the app build; the release waits for the image build.
        self.assertEqual(doc["jobs"]["build"]["needs"], "apps")
        self.assertEqual(doc["jobs"]["release"]["needs"], "build")


class SamePinnedBaseLowestPatch(unittest.TestCase):
    def test_same_pinned_pe13_base(self):
        pe13 = read(os.path.join(REPO, ".github", "workflows", "jkm-lx2-personal-pe13.yml"))
        for key in ("PE_URL:", "PE_FILE:", "PE_SHA256:", "PARTITION_BYTES:"):
            want = next(l for l in pe13.splitlines() if l.strip().startswith(key)).strip()
            self.assertIn(want, SRC, f"EarthOS does not pin the same {key}")

    def test_lowest_security_patch_kept_no_bump(self):
        # The base's own patch, unchanged, and the compare asserts the image still carries it.
        self.assertIn('SECURITY_PATCH: "2023-08-05"', SRC, "EarthOS changed the base security patch")
        self.assertIn('--expect-security-patch "$SECURITY_PATCH"', SRC,
                      "compare does not assert the lowest patch is kept")
        # Only the build-time date stamp is applied (so the updater sees it as newer); no extra
        # --system-date-utc-plus beyond that and no security-patch-date flag.
        self.assertIn('SYS_PLUS=$(( $(date -u +%s) - BASE ))', SRC, "build-time date not computed")
        self.assertIn('--system-date-utc-plus "$SYS_PLUS"', SRC, "date stamp not passed")
        self.assertNotIn("--system-patch", SRC, "EarthOS bumps the security patch (it must not)")
        self.assertNotIn("security-patch-utc", SRC, "EarthOS bumps the security patch (it must not)")

    def test_earthos_base_profile(self):
        self.assertIn("--profile earthos13", SRC, "EarthOS base-manifest profile not used")
        prof = read(BASE_MANIFEST_PY)
        self.assertIn('"earthos13"', prof, "earthos13 profile not defined")
        self.assertIn('"build_number": "EOS13.{id}"', prof, "EarthOS build number prefix not EOS13")
        self.assertIn('"version": "EarthOS"', prof, "EarthOS display version not set")


class EmbedsAppsPhhSuBootAnim(unittest.TestCase):
    def test_four_apps_built_with_gradle_assemble_release(self):
        for m in APPS:
            self.assertIn(f":{m}:assembleRelease", SRC, f"{m}: not built with gradle assembleRelease")

    def test_four_apps_signed_with_apksigner(self):
        # Signed with the AOSP test key (zipalign + apksigner), the read-only /system app case.
        self.assertIn("apksigner", SRC, "apps not signed with apksigner")
        self.assertIn("zipalign", SRC, "apps not zipaligned before signing")
        self.assertIn("testkey.pk8", SRC, "AOSP test key not used to sign the apps")

    def test_each_app_added_via_make_add_manifest(self):
        for m, (app_id, soong, partition) in APPS.items():
            self.assertIn(f"--app-id {app_id}", SRC, f"{m}: add-manifest not invoked with its app id")
            self.assertIn(f"{soong}.apk", SRC, f"{m}: signed APK {soong}.apk not embedded")
            self.assertIn("scripts/gsi/updater-app/make-add-manifest.py", SRC,
                          f"{m}: make-add-manifest.py not used")

    def test_setupwizard_is_privileged(self):
        # The setup wizard is a privileged app (/system/priv-app); the others are /system/app.
        self.assertRegex(SRC, r"com\.experience\.setupwizard --priv-app",
                         "setup wizard not placed in /system/priv-app")
        self.assertNotIn("com.experience.settings --priv-app", SRC, "settings wrongly priv-app")
        self.assertNotIn("com.experience.intelligence --priv-app", SRC, "intelligence wrongly priv-app")
        self.assertNotIn("com.experience.faceunlock --priv-app", SRC, "faceunlock wrongly priv-app")

    def test_phh_su_added(self):
        self.assertIn("--add-manifest scripts/gsi/phh-su/manifest.json", SRC, "phh-su not added")

    def test_spark_boot_animation_at_device_resolution(self):
        self.assertIn('make-earthos-bootanimation.py --out "$WORK/bootanim/bootanimation.zip" '
                      '--width 1080 --height 2340', SRC, "spark boot animation not at 1080x2340")
        self.assertIn("make-bootanim-manifest.py", SRC, "boot animation add-manifest not built")
        self.assertIn("--exclude /system/product/media/bootanimation.zip", SRC,
                      "base product boot animation not replaced by the EarthOS one")

    def test_all_additions_go_to_the_erofs_build_and_compare(self):
        # Both build and compare receive "${add[@]}", so the apps + phh-su are verified, not hidden.
        self.assertIn('"${excl[@]}" "${add[@]}" --partition-bytes', SRC,
                      "the EROFS build does not receive the additions")
        self.assertIn('"${excl[@]}" "${add[@]}" --expect-release', SRC,
                      "compare does not receive the additions")

    def test_standalone_updater_not_embedded(self):
        # The update flow is folded into Settings (:updater-core); the standalone Updater APK is NOT
        # shipped in EarthOS.
        self.assertNotIn("UPDATER_TAG", SRC, "EarthOS still embeds the standalone updater")
        self.assertNotIn("ExperienceUpdater.apk", SRC, "EarthOS still fetches the standalone updater APK")


class SignsZipAndOffersInManifest(unittest.TestCase):
    def test_flashable_zip_signed_with_testkey(self):
        self.assertIn("make-flashable-zip.py", SRC, "flashable zip not built")
        self.assertIn("testkey.p12", SRC, "flashable zip not signed with the test key")
        self.assertIn("--alias testkey", SRC, "flashable zip signing alias missing")

    def test_offered_in_manifest_as_earthos(self):
        self.assertIn("scripts/rom/make-pe-manifest.py", SRC, "manifest writer not invoked")
        self.assertIn('--version "$MANIFEST_VERSION"', SRC, "manifest version not passed")
        self.assertIn("MANIFEST_VERSION: EarthOS", SRC, "manifest display version not EarthOS")
        self.assertIn("--android-version 13 --sdk 33", SRC, "EarthOS not offered as the Android-13 build")
        self.assertIn("--not-from-experience-ui", SRC, "EarthOS offered to Experience UI phones")
        # EarthOS takes the Android-13 slot in the chosen channels (replace the lexically-greater
        # PE13 entry), keeping other Android versions and the other channel via --base-manifest.
        self.assertIn("--allow-older", SRC, "EarthOS cannot replace the existing Android-13 offer")
        self.assertIn('--base-manifest "live/$OTA_MANIFEST"', SRC, "other channels not preserved")

    def test_build_number_is_eos13(self):
        self.assertIn(r'[[ "$bn" =~ ^EOS13\.[0-9]{12}$ ]]', SRC, "EarthOS build number not validated as EOS13")

    def test_prerelease_and_own_tag_family(self):
        self.assertIn("TAG: ${{ inputs.tag || 'jkm-lx2-earthos' }}", SRC, "tag default not jkm-lx2-earthos")
        self.assertIn(r"^jkm-lx2-earthos([.-][A-Za-z0-9._-]+)?$", SRC, "tag family not guarded")
        self.assertIn("group: ota-pixel-experience-jkm-lx2", SRC, "OTA publish not in the shared concurrency group")

    def test_boot_tested_stays_false(self):
        # make-pe-manifest writes boot_tested true only with --boot-tested, which must not appear.
        self.assertNotIn("--boot-tested", SRC, "EarthOS claims a boot test")
        self.assertIn("Not boot-tested", SRC, "honesty note missing")

    def test_ids_stay_com_experience(self):
        for app_id, _, _ in APPS.values():
            self.assertTrue(app_id.startswith("com.experience."), app_id)
            self.assertIn(app_id, SRC)


class AddManifestGeneralization(unittest.TestCase):
    """The shared make-add-manifest.py gained --app-name/--app-id/--priv-app (defaults unchanged)."""

    def _run(self, *args):
        with tempfile.TemporaryDirectory() as d:
            apk = os.path.join(d, "app.apk")
            with open(apk, "wb") as f:
                f.write(b"APKBYTES")
            out = os.path.join(d, "add.json")
            r = subprocess.run([sys.executable, "-I", ADD_MANIFEST, "--apk", apk, "--out", out, *args],
                               capture_output=True, text=True)
            assert r.returncode == 0, r.stderr
            return json.load(open(out))

    def test_priv_app_lands_in_priv_app(self):
        man = self._run("--app-name", "ExperienceSetupWizard", "--app-id", "com.experience.setupwizard", "--priv-app")
        self.assertEqual(man["app"]["applicationId"], "com.experience.setupwizard")
        self.assertEqual(man["files"][0]["path"],
                         "/system/priv-app/ExperienceSetupWizard/ExperienceSetupWizard.apk")
        self.assertEqual(man["files"][0]["selinux"], "u:object_r:system_file:s0")

    def test_plain_app_lands_in_app(self):
        man = self._run("--app-name", "ExperienceSettings", "--app-id", "com.experience.settings")
        self.assertEqual(man["files"][0]["path"], "/system/app/ExperienceSettings/ExperienceSettings.apk")

    def test_defaults_still_the_updater(self):
        # No app args -> the Updater at /system/app (back-compatible with the pe13-su caller).
        man = self._run()
        self.assertEqual(man["app"]["applicationId"], "com.experience.updater")
        self.assertEqual(man["files"][0]["path"], "/system/app/ExperienceUpdater/ExperienceUpdater.apk")


if __name__ == "__main__":
    unittest.main()

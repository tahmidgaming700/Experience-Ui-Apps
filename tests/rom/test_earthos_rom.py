"""EarthOS ROM for the JKM-LX2: the .github/workflows/jkm-lx2-earthos.yml workflow.

Structural checks (no root / no network / no image build), in the spirit of test_pe_su.py: the
EarthOS workflow takes the SAME SHA-pinned Pixel Experience 13 slim GSI base at its LOWEST security
patch (unchanged) and rebuilds it as EROFS with phh-su, the EarthOS Intelligence spark boot
animation and — since EarthOS 1.2 — the ENTIRE seventeen-app EarthOS suite added via
make-erofs-system.py --add-manifest (priv-app only where an app's own manifest needs it); it signs
a flashable zip with the AOSP test key and offers the build as the Android-13 entry in
pixel-experience-jkm-lx2.json. The full-suite/placement/deep-layer specifics live in
test_earthos_suite.py. boot_tested stays false.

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

# The seventeen EarthOS suite apps and where each must land (EarthOS 1.2; priv-app ONLY where the
# app's own AndroidManifest requests privileged/signature permissions that need it).
APPS = {
    "launcher": ("com.experience.launcher", "ExperienceLauncher", "priv-app"),
    "settings": ("com.experience.settings", "ExperienceSettings", "app"),
    "setupwizard": ("com.experience.setupwizard", "ExperienceSetupWizard", "priv-app"),
    "dialer": ("com.experience.dialer", "ExperienceDialer", "priv-app"),
    "messages": ("com.experience.messages", "ExperienceMessages", "app"),
    "contacts": ("com.experience.contacts", "ExperienceContacts", "app"),
    "notes": ("com.experience.notes", "ExperienceNotes", "app"),
    "clock": ("com.experience.clock", "ExperienceClock", "app"),
    "calendar": ("com.experience.calendar", "ExperienceCalendar", "app"),
    "calculator": ("com.experience.calculator", "ExperienceCalculator", "app"),
    "files": ("com.experience.files", "ExperienceFiles", "app"),
    "gallery": ("com.experience.gallery", "ExperienceGallery", "app"),
    "camera": ("com.experience.camera", "ExperienceCamera", "app"),
    "converter": ("com.experience.converter", "ExperienceConverter", "app"),
    "desktop": ("com.experience.desktop", "ExperienceDesktop", "app"),
    "intelligence": ("com.experience.intelligence", "ExperienceIntelligence", "app"),
    "faceunlock": ("com.experience.faceunlock", "ExperienceFaceUnlock", "app"),
}


def workflow_app_table(src=None):
    """Parse the APPTABLE heredoc of the staging step: {module: (app_id, soong, partition)}.
    (In the raw YAML the heredoc body and its terminator carry the block indentation; the shell
    sees them dedented, so match the terminator as a whitespace-only-prefixed line.)"""
    import re as _re
    src = src or SRC
    start = src.index("<<'APPTABLE'") + len("<<'APPTABLE'")
    m_end = _re.search(r"\n\s*APPTABLE\s*\n", src[start:])
    block = src[start:start + m_end.start()]
    table = {}
    for line in block.strip().splitlines():
        parts = line.split()
        if len(parts) == 4:
            mod, soong, app_id, part = parts
            table[mod] = (app_id, soong, part)
    return table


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
    def test_all_seventeen_apps_built_with_gradle_assemble_release(self):
        for m in APPS:
            self.assertIn(f":{m}:assembleRelease", SRC, f"{m}: not built with gradle assembleRelease")

    def test_apps_signed_with_apksigner(self):
        # Signed with the AOSP test key (zipalign + apksigner), the read-only /system app case.
        self.assertIn("apksigner", SRC, "apps not signed with apksigner")
        self.assertIn("zipalign", SRC, "apps not zipaligned before signing")
        self.assertIn("testkey.pk8", SRC, "AOSP test key not used to sign the apps")

    def test_each_app_added_via_make_add_manifest(self):
        self.assertIn("scripts/gsi/updater-app/make-add-manifest.py", SRC,
                      "make-add-manifest.py not used")
        table = workflow_app_table()
        for m, (app_id, soong, partition) in APPS.items():
            self.assertIn(m, table, f"{m}: missing from the workflow's APPTABLE")
            self.assertEqual(table[m], (app_id, soong, partition), m)
        self.assertEqual(set(table), set(APPS), "APPTABLE lists an unexpected module")
        # the add-manifest loop really consumes the table with --priv-app only for priv-app rows
        self.assertIn('[[ "$part" == priv-app ]] && pa=(--priv-app)', SRC)
        self.assertIn('--app-name "$soong" --app-id "$app_id" "${pa[@]}"', SRC)

    def test_priv_app_only_where_needed(self):
        # priv-app ONLY for the apps whose own manifests request privileged/signature permissions
        # (setupwizard: provisioning; launcher: MODIFY_QUIET_MODE; dialer: CALL_PRIVILEGED et al).
        table = workflow_app_table()
        priv = {m for m, (_, _, part) in table.items() if part == "priv-app"}
        self.assertEqual(priv, {"setupwizard", "launcher", "dialer"}, priv)

    def test_phh_su_added(self):
        self.assertIn("--add-manifest scripts/gsi/phh-su/manifest.json", SRC, "phh-su not added")

    def test_spark_boot_animation_at_device_resolution(self):
        self.assertIn('make-earthos-bootanimation.py --out "$WORK/bootanim/bootanimation.zip" '
                      '--width 1080 --height 2340', SRC, "spark boot animation not at 1080x2340")
        self.assertIn("make-bootanim-manifest.py", SRC, "boot animation add-manifest not built")
        self.assertIn("--exclude /system/product/media/bootanimation.zip", SRC,
                      "base product boot animation not replaced by the EarthOS one")

    def test_all_additions_go_to_the_erofs_build_and_compare(self):
        # Both build and compare receive "${add[@]}" AND "${props[@]}" (the branding
        # --system-prop-add lines), so the apps + phh-su + overlays + props are verified, not hidden.
        self.assertIn('"${excl[@]}" "${add[@]}" "${props[@]}" --partition-bytes', SRC,
                      "the EROFS build does not receive the additions and branding props")
        self.assertIn('"${excl[@]}" "${add[@]}" "${props[@]}" --expect-release', SRC,
                      "compare does not receive the additions and branding props")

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


BRANDING = os.path.join(REPO, "scripts", "rom", "earthos-branding")
OVERLAYS = os.path.join(BRANDING, "overlays")
EROFS_PY = os.path.join(REPO, "scripts", "gsi", "make-erofs-system.py")
REMOVE_GOOGLE = os.path.join(REPO, "scripts", "gsi", "devices", "jkm-lx2", "remove-google-earthos.txt")
HAS_PIL = importlib.util.find_spec("PIL") is not None


class BrandingOverlaySources(unittest.TestCase):
    """The EarthOS static RROs: sources, targets, and the build script (the 1.2 SystemUI
    overlay is covered by test_earthos_suite.py)."""

    def _manifest(self, name):
        import xml.etree.ElementTree as ET
        path = os.path.join(OVERLAYS, name, "AndroidManifest.xml")
        self.assertTrue(os.path.isfile(path), path)
        return ET.parse(path).getroot()

    A = "{http://schemas.android.com/apk/res/android}"

    def test_framework_overlay_is_static_on_android(self):
        root = self._manifest("treble-overlay-earthos-framework")
        self.assertEqual(root.get("package"), "com.experience.overlay.framework")
        ov = root.find("overlay")
        self.assertEqual(ov.get(self.A + "targetPackage"), "android")
        self.assertEqual(ov.get(self.A + "isStatic"), "true")
        self.assertGreaterEqual(int(ov.get(self.A + "priority")), 1000,
                                "priority must beat the base GSI's own treble overlays")
        app = root.find("application")
        self.assertEqual(app.get(self.A + "hasCode"), "false", "must be resources-only")

    def test_settingsprovider_overlay_is_static_on_settingsprovider(self):
        root = self._manifest("treble-overlay-earthos-settingsprovider")
        self.assertEqual(root.get("package"), "com.experience.overlay.settingsprovider")
        ov = root.find("overlay")
        self.assertEqual(ov.get(self.A + "targetPackage"), "com.android.providers.settings")
        self.assertEqual(ov.get(self.A + "isStatic"), "true")
        self.assertGreaterEqual(int(ov.get(self.A + "priority")), 1000)

    def test_framework_palette_resources(self):
        # Only resources Android 13 framework-res really has: the monet-fallback tonal palettes
        # and the device-default accents. Primary = the EarthOS spark orange family.
        xml = read(os.path.join(OVERLAYS, "treble-overlay-earthos-framework", "res", "values", "colors.xml"))
        for shade in (0, 10, 50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 1000):
            for fam in (1, 2, 3):
                self.assertIn(f'name="system_accent{fam}_{shade}"', xml, f"accent{fam}_{shade} missing")
        for name in ("accent_device_default_light", "accent_device_default_dark",
                     "accent_primary_device_default", "accent_secondary_device_default",
                     "accent_tertiary_device_default"):
            self.assertIn(f'name="{name}"', xml, name)
        # neutrals carry surfaces/text and must NOT be overlaid (the comment may explain that)
        self.assertNotIn('name="system_neutral', xml, "neutral palettes must not be overlaid")

    def test_settingsprovider_device_name(self):
        xml = read(os.path.join(OVERLAYS, "treble-overlay-earthos-settingsprovider", "res", "values", "strings.xml"))
        self.assertIn('name="def_device_name"', xml)
        self.assertIn(">EarthOS One<", xml)

    def test_build_script_compiles_links_signs_and_embeds_default_wallpaper(self):
        sh = read(os.path.join(BRANDING, "build-overlays.sh"))
        for needle in ("aapt2\" compile", "aapt2\" link", "zipalign", "apksigner\" sign",
                       "treble-overlay-earthos-framework", "treble-overlay-earthos-settingsprovider",
                       "drawable-nodpi/default_wallpaper.png", "make-earthos-wallpaper.py",
                       "isStatic", "targetPackage"):
            self.assertIn(needle, sh, needle)
        # minSdk/targetSdk = the Android 13 base; version = EarthOS 1.2
        self.assertIn("SDK=33", sh)
        self.assertIn("VERSION_NAME=1.2", sh)


class BrandingProps(unittest.TestCase):
    """make-branding-props.py: the Harmony identity, and only safe keys (EarthOS 1.2)."""

    PROPS_PY = os.path.join(BRANDING, "make-branding-props.py")

    def _run(self, *args, ok=True):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "branding.props")
            r = subprocess.run([sys.executable, "-I", self.PROPS_PY, *args, "--out", out],
                               capture_output=True, text=True)
            if not ok:
                self.assertNotEqual(r.returncode, 0, r.stdout)
                return None
            self.assertEqual(r.returncode, 0, r.stderr)
            props = {}
            for line in open(out):
                line = line.strip()
                if line and not line.startswith("#"):
                    k, _, v = line.partition("=")
                    props[k] = v
            return props

    def test_identity_props(self):
        p = self._run("--build-id", "202701021234")
        self.assertEqual(p["ro.product.system.manufacturer"], "Harmony")
        self.assertEqual(p["ro.product.system.brand"], "Harmony")
        self.assertEqual(p["ro.product.system.model"], "EarthOS One")
        self.assertEqual(p["ro.product.system.name"], "earthos")
        self.assertEqual(p["ro.product.system.device"], "genesis")
        self.assertEqual(p["ro.build.display.id"], "EarthOS 1.2 (EOS13.202701021234)")
        self.assertEqual(p["ro.build.flavor"], "earthos-user")
        # the load-bearing namespace (do-not-rename)
        self.assertEqual(p["ro.experience.os"], "EarthOS")
        self.assertEqual(p["ro.experience.version"], "1.2")
        # the EarthOS 1.2 default sounds (filenames only, never paths)
        self.assertEqual(p["ro.config.ringtone"], "Spark.ogg")
        self.assertEqual(p["ro.config.notification_sound"], "Glint.ogg")
        self.assertEqual(p["ro.config.alarm_alert"], "Dawnrise.ogg")

    def test_forbidden_fields_never_set(self):
        p = self._run("--build-id", "202701021234")
        for k in p:
            self.assertNotIn("fingerprint", k, k)
            self.assertNotIn("security_patch", k, k)
        self.assertNotIn("ro.build.version.sdk", p)
        self.assertNotIn("ro.build.version.release", p)
        self.assertNotIn("ro.system.build.date.utc", p)

    def test_bad_build_id_rejected(self):
        self._run("--build-id", "20270102", ok=False)        # not 12 digits
        self._run("--build-id", "2027010212a4", ok=False)


class BrandingManifest(unittest.TestCase):
    """make-branding-manifest.py lays the overlays flat in /system/product/overlay and the
    wallpaper variants in /system/product/media/earthos-wallpapers, all pinned."""

    MAN_PY = os.path.join(BRANDING, "make-branding-manifest.py")

    def test_manifest_shape(self):
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            apks = []
            for n in ("treble-overlay-earthos-framework", "treble-overlay-earthos-settingsprovider"):
                p = os.path.join(d, n + ".apk")
                open(p, "wb").write(b"APK" + n.encode())
                apks.append(p)
            wdir = os.path.join(d, "wp")
            os.makedirs(wdir)
            open(os.path.join(wdir, "earthos-spark-bloom.png"), "wb").write(b"PNGBYTES")
            out = os.path.join(d, "branding")
            r = subprocess.run([sys.executable, "-I", self.MAN_PY, "--overlay", apks[0],
                                "--overlay", apks[1], "--wallpapers-dir", wdir, "--out-dir", out],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            man = json.load(open(os.path.join(out, "branding-add.json")))
            paths = [f["path"] for f in man["files"]]
            self.assertIn("/system/product/overlay/treble-overlay-earthos-framework.apk", paths)
            self.assertIn("/system/product/overlay/treble-overlay-earthos-settingsprovider.apk", paths)
            self.assertIn("/system/product/media/earthos-wallpapers/earthos-spark-bloom.png", paths)
            self.assertEqual([x["path"] for x in man["dirs"]], ["/system/product/media/earthos-wallpapers"])
            # new paths, never replacements; everything system_file, 0644/0755, root:root, pinned
            for p in paths + ["/system/product/media/earthos-wallpapers"]:
                self.assertIn(p, man["refuse_if_present"], p)
            for f in man["files"]:
                self.assertEqual(f["selinux"], "u:object_r:system_file:s0")
                self.assertEqual(f["mode"], "0644")
                payload = os.path.join(out, f["payload"])
                self.assertEqual(f["sha256"], hashlib.sha256(open(payload, "rb").read()).hexdigest())
                self.assertEqual(f["size"], os.path.getsize(payload))

    def test_rejects_badly_named_overlay(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "NotAnOverlay.apk")
            open(p, "wb").write(b"X")
            r = subprocess.run([sys.executable, "-I", self.MAN_PY, "--overlay", p, "--out-dir", d],
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)


class WallpaperGenerator(unittest.TestCase):
    WP_PY = os.path.join(BRANDING, "make-earthos-wallpaper.py")

    def test_generator_exists_and_wired(self):
        self.assertTrue(os.path.isfile(self.WP_PY))
        # variants in the build job; the default inside the overlay APK via build-overlays.sh
        self.assertIn("make-earthos-wallpaper.py", SRC)
        self.assertIn('--variants-dir "$WORK/wallpapers"', SRC)

    @unittest.skipUnless(HAS_PIL, "Pillow not installed")
    def test_renders_default_and_variants(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            default = os.path.join(d, "default_wallpaper.png")
            r = subprocess.run([sys.executable, "-I", self.WP_PY, "--default-out", default,
                                "--variants-dir", d, "--width", "108", "--height", "234"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            names = ["earthos-spark-indigo.png", "earthos-spark-bloom.png", "earthos-spark-teal.png"]
            for n in [os.path.basename(default)] + names:
                img = Image.open(os.path.join(d, n))
                self.assertEqual(img.size, (108, 234), n)


class WorkflowBranding(unittest.TestCase):
    """EarthOS 1.2 in jkm-lx2-earthos.yml: overlays built and embedded, props set and verified,
    wallpapers shipped, Google debloat deliberate and reported."""

    def test_apps_job_builds_the_overlays(self):
        self.assertIn("scripts/rom/earthos-branding/build-overlays.sh", SRC)
        self.assertIn("--version-name 1.2 --version-code 12", SRC)

    def test_build_job_stages_branding(self):
        self.assertIn("make-branding-manifest.py", SRC)
        self.assertIn('--overlay "$APKS/treble-overlay-earthos-framework.apk"', SRC)
        self.assertIn('--overlay "$APKS/treble-overlay-earthos-settingsprovider.apk"', SRC)
        self.assertIn('make-branding-props.py --build-id "$BUILD_ID"', SRC)
        self.assertIn("--version 1.2", SRC)
        self.assertIn('--add-manifest "$WORK/branding/branding-add.json"', SRC)

    def test_props_fed_to_build_and_compare_from_the_same_file(self):
        # ro.build.display.id carries spaces, so the props cannot ride the whitespace-split ADD
        # env: both steps rebuild the array from the same branding.props file.
        self.assertEqual(SRC.count('props+=(--system-prop-add "$line")'), 2,
                         "build AND compare must rebuild the props array from branding.props")
        self.assertEqual(SRC.count('done < "$WORK/branding/branding.props"'), 2)

    def test_image_asserts_exact_experience_keys_and_identity(self):
        # The old "no ro.experience.* at all" grep was REPLACED deliberately by an exact
        # expectation: exactly the two declared keys, never loosened to "any".
        self.assertNotIn("unexpected Experience properties", SRC)
        self.assertIn("grep -qx 'ro.experience.os=EarthOS'", SRC)
        self.assertIn("grep -qx 'ro.experience.version=1.2'", SRC)
        self.assertIn('[[ "$n" == 2 ]]', SRC)
        self.assertIn("grep -qx 'ro.product.system.manufacturer=Harmony'", SRC)
        self.assertIn(r"ro\.build\.display\.id=EarthOS 1\.2 (EOS13\.", SRC)

    def test_google_debloat_filtered_and_reported(self):
        self.assertIn("remove-google-earthos.txt", SRC)
        # filtered against the mounted base (missing paths tolerated), recorded, published
        self.assertIn('if sudo test -e "$WORK/base/${p#/}"; then', SRC)
        self.assertIn("google-removed.txt", SRC)
        self.assertIn("google-skipped.txt", SRC)
        self.assertIn("google-apps.txt", SRC)
        self.assertIn("google-apps.txt system-build.prop > SHA256SUMS", SRC)
        # the google excludes are added BEFORE EXCLUDES is exported, so compare sees them too
        self.assertLess(SRC.index("remove-google-earthos.txt"), SRC.index('echo "EXCLUDES=${excl[*]}"'))

    def test_display_version_is_1_2_but_manifest_version_stays_earthos(self):
        self.assertIn("EarthOS 1.2", SRC)
        self.assertNotIn("EarthOS 1.1 (", SRC, "a stale 1.1 display id survives in the workflow")
        self.assertIn("MANIFEST_VERSION: EarthOS\n", SRC)


class DebloatSafetyList(unittest.TestCase):
    """remove-google-earthos.txt never lists the hard keeps or a sole provider."""

    NEVER = ("Phonesky", "PrebuiltGmsCore", "GmsCore", "GoogleServicesFramework", "WebView",
             "TrichromeLibrary", "Chrome", "YouTube", "LatinIMEGooglePrebuilt", "Gboard",
             "GoogleDialer", "Bugle", "Contacts", "Aperture", "TalkBack", "DeskClock",
             "Calculator", "GoogleExtShared", "GoogleExtServices", "ConfigUpdater",
             "PermissionController", "DocumentsUI")

    def test_list_exists_and_paths_sane(self):
        lines = [line.split("#")[0].strip() for line in read(REMOVE_GOOGLE).splitlines()]
        paths = [line for line in lines if line]
        self.assertGreater(len(paths), 10)
        for p in paths:
            self.assertTrue(p.startswith("/system/"), p)
            base = p.rsplit("/", 1)[-1]
            for keep in self.NEVER:
                self.assertNotEqual(base.lower(), keep.lower(), f"{p} removes a hard keep")
                self.assertNotIn("youtube", base.lower(), p)
            # never a bare partition dir or a wildcard
            self.assertNotIn("*", p)
            self.assertGreaterEqual(p.count("/"), 3, p)

    def test_workflow_never_embeds_youtube(self):
        # No proprietary Google APK is downloaded or embedded; YouTube comes from the Play Store.
        # (The workflow may MENTION YouTube in comments, but never next to a fetch or an APK.)
        for line in SRC.lower().splitlines():
            if "youtube" in line:
                for banned in ("curl", "wget", ".apk", "download"):
                    self.assertNotIn(banned, line, line)


class CompareAllowsOnlyDeclaredExperienceProps(unittest.TestCase):
    """make-erofs-system.py compare: ro.experience.* keys pass ONLY when declared via
    --system-prop-add (each then verified byte-level); otherwise the check still fails."""

    def _compare(self, base_prop, img_prop, *args):
        with tempfile.TemporaryDirectory() as d:
            for tree, content in (("base", base_prop), ("img", img_prop)):
                os.makedirs(os.path.join(d, tree, "system"))
                open(os.path.join(d, tree, "system", "build.prop"), "w").write(content)
            report = os.path.join(d, "report.json")
            subprocess.run([sys.executable, "-I", EROFS_PY, "compare", "--base", os.path.join(d, "base"),
                            "--image-dir", os.path.join(d, "img"), "--report", report, *args],
                           capture_output=True, text=True)
            return json.load(open(report))["checks"]

    BASE = "ro.system.build.date.utc=5\nro.product.system.brand=google\n"

    def test_declared_keys_allowed_and_verified(self):
        img = self.BASE.replace("brand=google", "brand=Harmony") + \
            "ro.experience.os=EarthOS\nro.experience.version=1.2\n"
        checks = self._compare(self.BASE, img,
                               "--system-prop-add", "ro.product.system.brand=Harmony",
                               "--system-prop-add", "ro.experience.os=EarthOS",
                               "--system-prop-add", "ro.experience.version=1.2")
        exp = next(c for c in checks if c["check"].startswith("no ro.experience.* properties"))
        self.assertTrue(exp["ok"], exp)
        self.assertIn("beyond the --system-prop-add keys", exp["check"])  # narrowed, not dropped
        for kv in ("ro.product.system.brand=Harmony", "ro.experience.os=EarthOS",
                   "ro.experience.version=1.2"):
            self.assertTrue(next(c for c in checks if c["check"].startswith(kv))["ok"], kv)
        # and the whole build.prop is still byte-compared (base + exactly these lines)
        ident = next(c for c in checks if c["check"].startswith("every kept path identical"))
        self.assertTrue(ident["ok"], ident)

    def test_undeclared_experience_key_still_fails(self):
        img = self.BASE + "ro.experience.sneaky=1\n"
        checks = self._compare(self.BASE, img)
        exp = next(c for c in checks if c["check"].startswith("no ro.experience.* properties"))
        self.assertFalse(exp["ok"], "an undeclared ro.experience.* key must still fail compare")
        self.assertEqual(exp["check"], "no ro.experience.* properties")  # wording unchanged w/o props


class BootAnimationV2(unittest.TestCase):
    """The reworked three-act spark assembly animation (format contract unchanged)."""

    GEN = os.path.join(REPO, "scripts", "gsi", "make-earthos-bootanimation.py")

    def test_three_acts_in_source(self):
        src = read(self.GEN)
        for needle in ("N_FLY", "N_MERGE", "N_LOOP", "N_OUTRO", "STOPS_COOL", "STOPS_PINK",
                       "fly inward", "pinkish", "c 1 0 part0", "c 0 0 part1", "c 1 0 part2"):
            self.assertIn(needle, src, needle)
        # original artwork only: no third-party brand string in the generator
        self.assertNotIn("gemini", src.lower())

    def test_workflow_still_builds_it_at_device_resolution(self):
        self.assertIn('make-earthos-bootanimation.py --out "$WORK/bootanim/bootanimation.zip" '
                      '--width 1080 --height 2340', SRC)


if __name__ == "__main__":
    unittest.main()

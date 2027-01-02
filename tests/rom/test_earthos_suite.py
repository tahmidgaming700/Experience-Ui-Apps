"""EarthOS 1.2: the full seventeen-app suite + the Altura-design deep system layer in
.github/workflows/jkm-lx2-earthos.yml.

Structural checks (no root / no network / no image build):
  * all seventeen suite modules are gradle-built, testkey-signed and embedded, with the placement
    rule respected (priv-app ONLY where the app's own AndroidManifest requests privileged/signature
    permissions that need it) and each priv-app choice backed by the real manifest;
  * no user-visible "Experience" label survives in any embedded app;
  * 1.2 removes NOTHING new from the base (the 1.1 debloat lists are byte-identical — the base
    dialer/SMS/camera stay as side-by-side fallbacks until the owner confirms the EarthOS ones
    on the device; stripping duplicates is the 1.3 decision);
  * the version is 1.2 everywhere it shows;
  * the deep system layer: the SystemUI quick-settings overlay (verified A13 resource names only),
    the framework overlay's Altura horizon-cut icon mask / power menu / typography configs, the
    fonts_customization.xml method (safe, merged, validated), and the original synthesized sounds.

Run: python3 -m pytest tests/rom/test_earthos_suite.py -q
"""
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
WF = os.path.join(REPO, ".github", "workflows", "jkm-lx2-earthos.yml")
SUITE = os.path.join(REPO, "apps", "experience-suite")
BRANDING = os.path.join(REPO, "scripts", "rom", "earthos-branding")
OVERLAYS = os.path.join(BRANDING, "overlays")
DOC = os.path.join(REPO, "docs", "releases", "jkm-lx2-earthos.md")

sys.path.insert(0, HERE)
from test_earthos_rom import APPS, workflow_app_table  # noqa: E402


def read(p):
    with open(p) as f:
        return f.read()


SRC = read(WF)
A = "{http://schemas.android.com/apk/res/android}"


class FullSuiteEmbedded(unittest.TestCase):
    """All seventeen modules built, signed, verified, added and placement-checked in CI."""

    def test_seventeen_modules(self):
        self.assertEqual(len(APPS), 17)
        # the authoritative MODULES map of collect-app-prebuilts.sh is covered (minus nothing),
        # plus the two 1.1 standalone embeds; never tvlauncher / updater / desktopkit / desktopos
        collect = read(os.path.join(REPO, "scripts", "rom", "collect-app-prebuilts.sh"))
        for m in re.findall(r"\[([a-z]+)\]=Experience", collect):
            self.assertIn(m, APPS, f"collect-app-prebuilts module {m} missing from EarthOS 1.2")
        for banned in (":tvlauncher:", ":updater:", ":desktopkit:", ":desktopos:",
                       "ExperienceUpdater.apk", "ExperienceDesktopKit", "ExperienceDesktopOs",
                       "ExperienceTvLauncher"):
            self.assertNotIn(banned, SRC, f"{banned} must not be built or embedded")

    def test_every_module_exists_and_is_a_gradle_app(self):
        for m in APPS:
            self.assertTrue(os.path.isfile(os.path.join(SUITE, m, "build.gradle.kts")), m)
            self.assertTrue(os.path.isfile(os.path.join(SUITE, m, "src", "main", "AndroidManifest.xml")), m)

    def test_built_signed_verified_added(self):
        for m, (app_id, soong, part) in APPS.items():
            self.assertIn(f":{m}:assembleRelease", SRC, m)
            self.assertIn(f"[{m}]={soong}", SRC, f"{m}: missing from the signing SOONG map")
            # the staging step verifies the signed APK arrived from the apps job
            self.assertGreaterEqual(SRC.count(soong), 3, f"{m}: {soong} not verified/placed")
        # the ADD loop covers every module dir and both deep-layer manifests
        self.assertIn('add+=(--add-manifest "$WORK/apps/$m/add.json")', SRC)
        for extra in ("bootanim-add.json", "branding-add.json", "fonts-add.json", "sounds-add.json"):
            self.assertIn(extra, SRC, extra)
        # the static checks assert every APK really landed at its placement
        for m, (app_id, soong, part) in APPS.items():
            self.assertIn(f"{part}/{soong}", SRC, f"{m}: landing check missing for /system/{part}/{soong}")

    def test_placement_rule_backed_by_real_manifests(self):
        table = workflow_app_table()
        self.assertEqual({m: v for m, v in table.items()}, APPS)
        perms = {}
        for m in APPS:
            root = ET.parse(os.path.join(SUITE, m, "src", "main", "AndroidManifest.xml")).getroot()
            perms[m] = {u.get(A + "name") for u in root.findall("uses-permission")}
        # every priv-app really requests a privileged/signature permission that needs priv-app
        self.assertIn("android.permission.MODIFY_QUIET_MODE", perms["launcher"])
        self.assertIn("android.permission.CALL_PRIVILEGED", perms["dialer"])
        self.assertIn("android.permission.READ_PRIVILEGED_PHONE_STATE", perms["dialer"])
        self.assertIn("android.permission.NETWORK_SETUP_WIZARD", perms["setupwizard"])
        # and no other module requests one of the priv-app-only markers
        priv_markers = {"android.permission.CALL_PRIVILEGED", "android.permission.MODIFY_QUIET_MODE",
                        "android.permission.READ_PRIVILEGED_PHONE_STATE",
                        "android.permission.MODIFY_PHONE_STATE",
                        "android.permission.NETWORK_SETUP_WIZARD",
                        "android.permission.MANAGE_ROLE_HOLDERS"}
        for m, (_, _, part) in APPS.items():
            if part == "app" and m != "settings":   # settings: deliberate 1.1 placement, documented
                self.assertFalse(perms[m] & priv_markers, f"{m} requests {perms[m] & priv_markers}")
        # the deliberate exceptions are documented in the workflow
        self.assertIn("it DOES request privileged permissions", SRC,
                      "settings placement rationale comment missing")
        self.assertIn("MANAGE_EXTERNAL_STORAGE is signature|appop", SRC,
                      "files placement rationale comment missing")

    def test_no_user_visible_experience_label(self):
        # Display labels are EarthOS-branded; "Experience" never shows to the user (ids stay
        # com.experience.* — load-bearing, never renamed).
        for m in APPS:
            strings = os.path.join(SUITE, m, "src", "main", "res", "values", "strings.xml")
            self.assertTrue(os.path.isfile(strings), strings)
            for s in ET.parse(strings).getroot().findall("string"):
                self.assertNotIn("Experience", (s.text or ""),
                                 f"{m}: user-visible 'Experience' in <string name={s.get('name')}>")


class NothingNewRemoved(unittest.TestCase):
    """EarthOS 1.2 removes NOTHING new from the base: the 1.1 removal lists are byte-identical and
    the workflow's only literal excludes are the 1.1 replacements. The base dialer/SMS/camera stay
    as side-by-side fallbacks (a never-device-tested sole dialer is a no-calls risk); stripping the
    duplicates is the 1.3 decision — when it is taken, update these pins deliberately."""

    PINS = {
        "scripts/gsi/devices/jkm-lx2/remove-pe13.txt":
            "4bbbba4b45914d3ab63048ec7d0d4e81b538aa59b6a7ebef3c72e290fcdc7f7e",
        "scripts/gsi/devices/jkm-lx2/remove-google-earthos.txt":
            "e8affd30129688909734dd02ea851d7b22ce378a4a65fa464ec8717d533fd6c2",
    }

    def test_removal_lists_unchanged_from_1_1(self):
        for rel, want in self.PINS.items():
            got = hashlib.sha256(open(os.path.join(REPO, rel), "rb").read()).hexdigest()
            self.assertEqual(got, want, f"{rel} changed — 1.2 must remove nothing new from the base")

    def test_only_replacement_excludes_in_workflow(self):
        # literal --exclude lines: only the boot animation replacement; every other exclude comes
        # from the two pinned lists or from the fonts merge (a replace of the same path, fed from
        # make-fonts-manifest.py's excludes.txt, never a removal)
        literal = re.findall(r'excl\+=\(--exclude (/[^\s")]+)\)', SRC)
        self.assertEqual(literal, ["/system/product/media/bootanimation.zip"], literal)
        self.assertIn('done < "$WORK/fonts/excludes.txt"', SRC)
        self.assertIn("remove-pe13.txt", SRC)
        self.assertIn("remove-google-earthos.txt", SRC)


class Version12Everywhere(unittest.TestCase):
    def test_branding_props_default(self):
        self.assertIn('VERSION_DEFAULT = "1.2"', read(os.path.join(BRANDING, "make-branding-props.py")))

    def test_workflow_asserts(self):
        self.assertIn("grep -qx 'ro.experience.version=1.2'", SRC)
        self.assertIn(r"ro\.build\.display\.id=EarthOS 1\.2 (EOS13\.", SRC)
        self.assertIn("--version 1.2", SRC)
        self.assertIn("--version-name 1.2 --version-code 12", SRC)
        self.assertIn("EarthOS 1.2 (Android 13 on a Pixel Experience 13 base, keeps data)", SRC)

    def test_release_doc(self):
        doc = read(DOC)
        self.assertIn("EarthOS 1.2", doc)
        self.assertIn("Altura design", doc)
        self.assertIn("design/altura-design.md", doc, "Altura design doc reference missing")
        for needle in ("side-by-side", "1.3 decision", "com.experience.dialer",
                       "com.experience.launcher", "only where", "not boot-tested"):
            self.assertIn(needle.lower(), doc.lower(), needle)

    def test_overlay_manifests_are_1_2(self):
        for name in ("treble-overlay-earthos-framework", "treble-overlay-earthos-settingsprovider",
                     "treble-overlay-earthos-systemui"):
            self.assertIn('android:versionName="1.2"', read(os.path.join(OVERLAYS, name, "AndroidManifest.xml")),
                          name)


class SystemUiOverlay(unittest.TestCase):
    """The 1.2 quick-settings restyle: static RRO on com.android.systemui, and ONLY resource names
    verified to exist in Android 13 SystemUI (frameworks/base android-13 / lineage-20.0)."""

    VERIFIED_INTEGERS = {"quick_settings_num_columns", "quick_settings_max_rows",
                         "quick_qs_panel_max_tiles", "quick_qs_panel_max_rows",
                         "quick_settings_min_num_tiles"}
    VERIFIED_DIMENS = {"qs_tile_height", "qs_corner_radius", "qs_tile_margin_horizontal",
                       "qs_tile_margin_vertical", "qs_tile_margin_top_bottom", "qs_tile_padding",
                       "qs_panel_padding", "qs_brightness_margin_top", "qs_brightness_margin_bottom"}

    def test_manifest(self):
        root = ET.parse(os.path.join(OVERLAYS, "treble-overlay-earthos-systemui",
                                     "AndroidManifest.xml")).getroot()
        self.assertEqual(root.get("package"), "com.experience.overlay.systemui")
        ov = root.find("overlay")
        self.assertEqual(ov.get(A + "targetPackage"), "com.android.systemui")
        self.assertEqual(ov.get(A + "isStatic"), "true")
        self.assertGreaterEqual(int(ov.get(A + "priority")), 1001)
        self.assertEqual(root.find("application").get(A + "hasCode"), "false")

    def test_only_verified_resource_names(self):
        values = os.path.join(OVERLAYS, "treble-overlay-earthos-systemui", "res", "values")
        for fn in os.listdir(values):
            root = ET.parse(os.path.join(values, fn)).getroot()
            for item in root:
                name, kind = item.get("name"), item.tag
                allowed = self.VERIFIED_INTEGERS if kind == "integer" else self.VERIFIED_DIMENS
                self.assertIn(kind, ("integer", "dimen"), f"{fn}: unexpected <{kind}>")
                self.assertIn(name, allowed, f"{fn}: {name} is not a VERIFIED A13 SystemUI resource")

    def test_big_toggle_grid(self):
        ints = ET.parse(os.path.join(OVERLAYS, "treble-overlay-earthos-systemui", "res", "values",
                                     "integers.xml")).getroot()
        vals = {i.get("name"): i.text for i in ints}
        self.assertEqual(vals["quick_settings_num_columns"], "2")
        dims = ET.parse(os.path.join(OVERLAYS, "treble-overlay-earthos-systemui", "res", "values",
                                     "dimens.xml")).getroot()
        dvals = {d.get("name"): d.text for d in dims}
        self.assertEqual(dvals["qs_tile_height"], "96dp")
        self.assertEqual(dvals["qs_corner_radius"], "48dp")

    def test_built_and_embedded(self):
        sh = read(os.path.join(BRANDING, "build-overlays.sh"))
        self.assertIn("treble-overlay-earthos-systemui", sh)
        self.assertIn('--overlay "$APKS/treble-overlay-earthos-systemui.apk"', SRC)
        self.assertIn("treble-overlay-earthos-systemui.apk", SRC)


class FrameworkDeepLayer(unittest.TestCase):
    """The framework overlay's 1.2 additions: Altura horizon-cut icon mask, power menu, rounded
    corners, typography configs (verified A13 framework names; valid GlobalActions keys only)."""

    ALTURA_MASK = ("M0,34 A34,34 0 0 1 34,0 L86,0 A14,14 0 0 1 100,14 L100,66 "
                   "A34,34 0 0 1 66,100 L14,100 A14,14 0 0 1 0,86 Z")
    VALID_ACTIONS = {"power", "restart", "screenshot", "lockdown", "emergency", "logout",
                     "users", "bugreport", "airplane", "silent", "settings", "voiceassist",
                     "assist"}

    def _values(self, fn):
        return ET.parse(os.path.join(OVERLAYS, "treble-overlay-earthos-framework", "res",
                                     "values", fn)).getroot()

    def test_altura_horizon_cut_icon_mask(self):
        cfg = self._values("config.xml")
        mask = next(s.text for s in cfg.findall("string") if s.get("name") == "config_icon_mask")
        self.assertEqual(" ".join(mask.split()), self.ALTURA_MASK)

    def test_power_menu_actions(self):
        cfg = self._values("config.xml")
        arr = next(a for a in cfg.findall("string-array") if a.get("name") == "config_globalActionsList")
        items = [i.text for i in arr.findall("item")]
        self.assertEqual(items, ["power", "restart", "screenshot", "lockdown", "emergency"])
        for i in items:
            self.assertIn(i, self.VALID_ACTIONS, i)

    def test_typography_points_at_earthos_families(self):
        cfg = self._values("config.xml")
        vals = {s.get("name"): s.text for s in cfg.findall("string")}
        self.assertEqual(vals["config_bodyFontFamily"], "earthos-sans")
        self.assertEqual(vals["config_bodyFontFamilyMedium"], "earthos-sans-medium")
        self.assertEqual(vals["config_headlineFontFamily"], "earthos-sans")
        self.assertEqual(vals["config_headlineFontFamilyMedium"], "earthos-sans-medium")

    def test_rounded_corners(self):
        dims = self._values("dimens.xml")
        vals = {d.get("name"): d.text for d in dims.findall("dimen")}
        self.assertEqual(set(vals), {"rounded_corner_radius"})
        self.assertEqual(vals["rounded_corner_radius"], "24dp")


class FontsMethod(unittest.TestCase):
    """make-fonts-manifest.py: the safe GSI font method — new named families, strict validation,
    merge-not-clobber; the workflow pins the OFL Inter bytes."""

    PY = os.path.join(BRANDING, "make-fonts-manifest.py")

    def _run(self, base, ok=True):
        with tempfile.TemporaryDirectory() as d:
            font = os.path.join(d, "InterVariable.ttf")
            with open(font, "wb") as f:
                f.write(b"\x00\x01\x00\x00" + b"F" * 64)
            lic = os.path.join(d, "LICENSE.txt")
            open(lic, "w").write("OFL\n")
            out = os.path.join(d, "out")
            r = subprocess.run([sys.executable, "-I", self.PY, "--font", font, "--license", lic,
                                "--base", base, "--out-dir", out], capture_output=True, text=True)
            if not ok:
                self.assertNotEqual(r.returncode, 0, r.stdout)
                return None, None, r
            self.assertEqual(r.returncode, 0, r.stderr)
            man = json.load(open(os.path.join(out, "fonts-add.json")))
            excl = read(os.path.join(out, "excludes.txt")).split()
            xml = read(os.path.join(out, "payload", "system", "product", "etc",
                                    "fonts_customization.xml"))
            return man, (excl, xml), r

    def test_fresh_base(self):
        with tempfile.TemporaryDirectory() as b:
            os.makedirs(os.path.join(b, "system", "product", "media"))
            man, (excl, xml), _ = self._run(b)
            self.assertEqual(excl, [], "no base file -> nothing to replace")
            paths = [f["path"] for f in man["files"]]
            self.assertIn("/system/product/fonts/InterVariable.ttf", paths)
            self.assertIn("/system/product/fonts/InterVariable-LICENSE.txt", paths)
            self.assertIn("/system/product/etc/fonts_customization.xml", paths)
            self.assertEqual([d["path"] for d in man["dirs"]],
                             ["/system/product/fonts", "/system/product/etc"])
            root = ET.fromstring(xml)
            self.assertEqual(root.tag, "fonts-modification")
            self.assertEqual(root.get("version"), "1")
            fams = {f.get("name"): f for f in root.findall("family")}
            self.assertEqual(set(fams), {"earthos-sans", "earthos-sans-medium"})
            for f in fams.values():
                self.assertEqual(f.get("customizationType"), "new-named-family")
                for font in f.findall("font"):
                    self.assertEqual(font.text.strip(), "InterVariable.ttf")

    def test_merges_base_customization(self):
        with tempfile.TemporaryDirectory() as b:
            etc = os.path.join(b, "system", "product", "etc")
            os.makedirs(etc)
            os.makedirs(os.path.join(b, "system", "product", "fonts"))
            open(os.path.join(etc, "fonts_customization.xml"), "w").write(
                '<?xml version="1.0" encoding="utf-8"?>\n<fonts-modification version="1">\n'
                '  <family customizationType="new-named-family" name="base-sans">\n'
                '    <font weight="400">BaseSans.ttf</font>\n  </family>\n'
                '</fonts-modification>\n')
            man, (excl, xml), _ = self._run(b)
            self.assertEqual(excl, ["/system/product/etc/fonts_customization.xml"],
                             "a base customization must be REPLACED (merged), never clobbered")
            names = [f.get("name") for f in ET.fromstring(xml).findall("family")]
            self.assertEqual(names, ["base-sans", "earthos-sans", "earthos-sans-medium"])
            self.assertIn("BaseSans.ttf", xml, "the base family must survive the merge verbatim")
            self.assertNotIn("/system/product/etc/fonts_customization.xml",
                             man["refuse_if_present"])

    def test_refuses_malformed_base(self):
        with tempfile.TemporaryDirectory() as b:
            etc = os.path.join(b, "system", "product", "etc")
            os.makedirs(etc)
            open(os.path.join(etc, "fonts_customization.xml"), "w").write("<broken")
            self._run(b, ok=False)

    def test_refuses_non_font(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as b:
            os.makedirs(os.path.join(b, "system"))
            font = os.path.join(d, "x.ttf")
            open(font, "wb").write(b"NOPE")
            lic = os.path.join(d, "L.txt")
            open(lic, "w").write("x")
            r = subprocess.run([sys.executable, "-I", self.PY, "--font", font, "--license", lic,
                                "--base", b, "--out-dir", os.path.join(d, "o")],
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)

    def test_workflow_pins_the_ofl_inter_release(self):
        for needle in ("INTER_ZIP_SHA256=", "INTER_TTF_SHA256=", "INTER_LICENSE_SHA256=",
                       "rsms/inter/releases/download", "make-fonts-manifest.py",
                       'done < "$WORK/fonts/excludes.txt"', "InterVariable.ttf"):
            self.assertIn(needle, SRC, needle)


class OriginalSounds(unittest.TestCase):
    """make-earthos-sounds.py (stdlib synthesis, no copied audio) + make-sounds-manifest.py +
    the ro.config.* defaults."""

    def _module(self):
        spec = importlib.util.spec_from_file_location(
            "earthos_sounds", os.path.join(BRANDING, "make-earthos-sounds.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_synthesizes_valid_wav(self):
        mod = self._module()
        left, right = mod.notification()     # the short one: fast enough for a unit test
        self.assertEqual(len(left), len(right))
        self.assertGreater(len(left), int(1.0 * mod.RATE))
        self.assertTrue(any(abs(v) > 0.01 for v in left), "silence is not a chime")
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "Glint.wav")
            mod.write_wav(out, left, right)
            hdr = open(out, "rb").read(12)
            self.assertEqual(hdr[:4], b"RIFF")
            self.assertEqual(hdr[8:12], b"WAVE")

    def test_deterministic_no_randomness(self):
        src = read(os.path.join(BRANDING, "make-earthos-sounds.py"))
        self.assertNotIn("import random", src, "the synthesis must be deterministic")
        self.assertNotIn("import numpy", src, "stdlib only")

    def test_sounds_manifest_paths(self):
        py = os.path.join(BRANDING, "make-sounds-manifest.py")
        with tempfile.TemporaryDirectory() as d:
            base = os.path.join(d, "base")
            os.makedirs(os.path.join(base, "system", "product", "media"))
            sounds = os.path.join(d, "sounds")
            for kind, name in (("ringtones", "Spark.ogg"), ("notifications", "Glint.ogg"),
                               ("alarms", "Dawnrise.ogg")):
                os.makedirs(os.path.join(sounds, kind))
                open(os.path.join(sounds, kind, name), "wb").write(b"OggS")
            out = os.path.join(d, "out")
            r = subprocess.run([sys.executable, "-I", py, "--sounds-dir", sounds, "--base", base,
                                "--out-dir", out], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            man = json.load(open(os.path.join(out, "sounds-add.json")))
            paths = [f["path"] for f in man["files"]]
            self.assertEqual(sorted(paths), sorted([
                "/system/product/media/audio/ringtones/Spark.ogg",
                "/system/product/media/audio/notifications/Glint.ogg",
                "/system/product/media/audio/alarms/Dawnrise.ogg"]))
            self.assertIn({"path": "/system/product/media/audio", "mode": "0755", "uid": 0,
                           "gid": 0, "selinux": "u:object_r:system_file:s0"}, man["dirs"])

    def test_props_match_filenames(self):
        props = read(os.path.join(BRANDING, "make-branding-props.py"))
        for kv in ('RINGTONE = "Spark.ogg"', 'NOTIFICATION = "Glint.ogg"', 'ALARM = "Dawnrise.ogg"'):
            self.assertIn(kv, props)
        # the workflow synthesizes, encodes and embeds them
        for needle in ("make-earthos-sounds.py", "libvorbis", "make-sounds-manifest.py",
                       "ffmpeg"):
            self.assertIn(needle, SRC, needle)

    def test_no_copied_audio_fetched(self):
        # the only binary fetches in the whole workflow are the pinned base GSI, the AOSP test
        # keys and the pinned OFL font; no audio is ever downloaded
        for line in SRC.splitlines():
            if "curl" in line:
                self.assertNotRegex(line, r"\.(ogg|mp3|wav|flac)", line)


class HonestyAndSizeGuard(unittest.TestCase):
    def test_boot_tested_stays_false(self):
        self.assertNotIn("--boot-tested", SRC)
        doc = read(DOC)
        self.assertIn("boot_tested", doc)
        self.assertIn("likeliest bootloop", doc)
        self.assertIn("flash-back", doc.lower())

    def test_partition_and_disk_guards_hold(self):
        self.assertIn('PARTITION_BYTES: "2508193792"', SRC, "stock partition size changed")
        self.assertIn('MIN_FREE_MB: "48"', SRC)
        self.assertIn(">= 14 )) ||", SRC.replace("  ", " "))
        # the size estimate for the 1.2 additions is documented at the guard
        self.assertIn("~= 60 MB", SRC)

    def test_systemui_code_untouched_claim_is_config_only(self):
        # honesty: the deep layer is config-level; the workflow never carries SystemUI code
        self.assertIn("config-level restyle only", SRC)


if __name__ == "__main__":
    unittest.main()

"""Static checks that the EarthOS OTA update feature is folded into EarthOS Settings through a
SHARED core, not duplicated.

  python3 -m pytest tests/androui/test_settings_earthos_update.py -q

Stdlib only. There is no Android SDK here, so this cannot compile the modules; instead it checks the
structure that makes "fold the updater into Settings, safely" true:

  * :updater-core is a LIBRARY module (in settings.gradle.kts, but NOT in the cross-checked
    experienceApps / experienceStandaloneApps app lists, so it is never collected as an app);
  * the reusable OTA logic (logic/*.kt) and the segmented download engine (download/Segmenter.kt)
    now live in :updater-core, and NO LONGER in the standalone :updater app (so they are not
    duplicated); the standalone updater keeps building and depends on the core;
  * BOTH :settings and :updater depend on project(":updater-core");
  * Settings' "EarthOS Update" screen drives the flow THROUGH the shared core
    (com.experience.updater.logic.* / com.experience.updater.download.Segmenter — Manifests,
    Selection, RecoveryPaths, Segmenter), reads the Pixel Experience manifest, and is reachable
    from System > EarthOS Update;
  * honesty: nothing claims boot_tested=true;
  * every touched Kotlin source has balanced braces/parens/brackets.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SUITE = os.path.join(REPO, "apps", "experience-suite")
CORE = os.path.join(SUITE, "updater-core")
UPDATER = os.path.join(SUITE, "updater")
SETTINGS = os.path.join(SUITE, "settings")


def slurp(path):
    with open(path) as f:
        return f.read()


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
        elif text[i:i + 3] == '"""':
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


LOGIC_FILES = [
    "AlturaReleases.kt", "BetaEnroll.kt", "DeviceGate.kt", "InstallRecords.kt", "InstallSteps.kt",
    "Manifests.kt", "Model.kt", "OsLane.kt", "RecoveryPaths.kt", "Selection.kt",
]


class SharedCoreModule(unittest.TestCase):
    def test_updater_core_is_a_library_not_an_app(self):
        s = slurp(os.path.join(SUITE, "settings.gradle.kts"))
        # Included so Gradle sees it.
        self.assertIn('"updater-core"', s)
        self.assertRegex(s, r'include\(":\$it"\)')  # the library include loop
        # But NOT an app: it must stay out of both cross-checked app lists.
        rom = re.search(r"val experienceApps = listOf\((.*?)\)", s, re.S).group(1)
        standalone = re.search(r"val experienceStandaloneApps = listOf\((.*?)\)", s, re.S).group(1)
        self.assertNotIn("updater-core", rom.replace('"', "").replace(" ", "").split(","))
        self.assertNotIn("updater-core", standalone.replace('"', "").replace(" ", "").split(","))
        b = slurp(os.path.join(CORE, "build.gradle.kts"))
        self.assertIn("alias(libs.plugins.android.library)", b)
        self.assertIn('namespace = "com.experience.updater.core"', b)
        self.assertNotRegex(b, r"applicationId\s*=")

    def test_reusable_logic_moved_into_the_core(self):
        core_logic = os.path.join(CORE, "src", "main", "java", "com", "experience", "updater", "logic")
        for f in LOGIC_FILES:
            self.assertTrue(os.path.isfile(os.path.join(core_logic, f)), f"{f} must live in :updater-core")
        seg = os.path.join(CORE, "src", "main", "java", "com", "experience", "updater", "download", "Segmenter.kt")
        self.assertTrue(os.path.isfile(seg), "the segmented download engine must live in :updater-core")

    def test_logic_is_not_duplicated_in_the_standalone_updater(self):
        # The standalone app must NOT keep its own copy of the moved files (that would be duplication).
        self.assertFalse(
            os.path.isdir(os.path.join(UPDATER, "src", "main", "java", "com", "experience", "updater", "logic")),
            "the updater must not keep its own logic/ copy",
        )
        self.assertFalse(
            os.path.isfile(os.path.join(UPDATER, "src", "main", "java", "com", "experience", "updater", "download", "Segmenter.kt")),
            "the updater must not keep its own Segmenter.kt copy",
        )

    def test_both_apps_depend_on_the_core(self):
        self.assertIn('project(":updater-core")', slurp(os.path.join(UPDATER, "build.gradle.kts")))
        self.assertIn('project(":updater-core")', slurp(os.path.join(SETTINGS, "build.gradle.kts")))

    def test_standalone_updater_still_an_app_built_by_ci(self):
        # The pe13/pe-pure ROMs embed the updater APK; the updater workflow must still build it.
        s = slurp(os.path.join(SUITE, "settings.gradle.kts"))
        standalone = re.search(r"val experienceStandaloneApps = listOf\((.*?)\)", s, re.S).group(1)
        self.assertIn("updater", standalone.replace('"', "").replace(" ", "").split(","))
        b = slurp(os.path.join(UPDATER, "build.gradle.kts"))
        self.assertIn('applicationId = "com.experience.updater"', b)


class SettingsUsesSharedCore(unittest.TestCase):
    ENGINE = os.path.join(SETTINGS, "src", "main", "java", "com", "experience", "settings", "earthos", "EarthOsUpdate.kt")
    PAGE = os.path.join(SETTINGS, "src", "main", "java", "com", "experience", "settings", "ui", "pages", "EarthOsUpdatePage.kt")

    def test_engine_drives_the_flow_through_the_shared_core(self):
        src = slurp(self.ENGINE)
        # It imports the shared core, not a second copy of the logic.
        for imp in (
            "com.experience.updater.logic.Manifests",
            "com.experience.updater.logic.Selection",
            "com.experience.updater.logic.RecoveryPaths",
            "com.experience.updater.download.Segmenter",
        ):
            self.assertIn("import " + imp, src, f"EarthOsUpdate must use the shared core {imp}")
        # The same flow the standalone updater runs: parse, select, segment-download, reboot-to-recovery.
        self.assertIn("Manifests.parse(", src)
        self.assertIn("Selection.evaluate(", src)
        self.assertIn("Segmenter.fetch(", src)
        self.assertIn("RecoveryPaths.rootScriptFor(", src)
        # Reads the owner's Pixel Experience manifest.
        self.assertIn("Source.PixelExperience", src)

    def test_screen_is_wired_and_reachable(self):
        self.assertTrue(os.path.isfile(self.PAGE))
        pages = slurp(os.path.join(SETTINGS, "src", "main", "java", "com", "experience", "settings", "Pages.kt"))
        self.assertIn("EARTHOS_UPDATE(", pages)
        content = slurp(os.path.join(SETTINGS, "src", "main", "java", "com", "experience", "settings", "ui", "pages", "PageContent.kt"))
        self.assertIn("Page.EARTHOS_UPDATE -> EarthOsUpdatePage(onBack)", content)
        system = slurp(os.path.join(SETTINGS, "src", "main", "java", "com", "experience", "settings", "ui", "pages", "SystemPage.kt"))
        self.assertIn("onOpen(Page.EARTHOS_UPDATE)", system)

    def test_honesty_no_boot_tested_true(self):
        for p in (self.ENGINE, self.PAGE):
            self.assertNotRegex(slurp(p), r"(?i)boot.tested\s*=\s*true")


class BraceBalance(unittest.TestCase):
    def test_touched_kotlin_is_balanced(self):
        roots = [
            os.path.join(CORE, "src", "main", "java"),
            os.path.join(SETTINGS, "src", "main", "java", "com", "experience", "settings", "earthos"),
            os.path.join(SETTINGS, "src", "main", "java", "com", "experience", "settings", "ui", "pages", "EarthOsUpdatePage.kt"),
        ]
        files = []
        for r in roots:
            if os.path.isfile(r):
                files.append(r)
            else:
                for d, _s, fs in os.walk(r):
                    files += [os.path.join(d, f) for f in fs if f.endswith(".kt")]
        self.assertTrue(files)
        for f in files:
            code = strip_kotlin(slurp(f))
            for open_c, close_c in (("{", "}"), ("(", ")"), ("[", "]")):
                self.assertEqual(code.count(open_c), code.count(close_c), f"{open_c}{close_c} unbalanced in {os.path.relpath(f, REPO)}")


if __name__ == "__main__":
    unittest.main()

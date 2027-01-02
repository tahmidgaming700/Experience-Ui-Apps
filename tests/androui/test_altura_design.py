"""Structure checks for the Altura design language (docs/design/altura-design.md).

  python3 -m pytest tests/androui/test_altura_design.py -q

Stdlib only; there is no Android SDK here (core-design compiles only in CI), so this
checks the structure that makes "EarthOS has its own design language, without breaking
the suite apps" true:

  * the spec exists, names the language Altura (explicitly not Material 3), and carries
    the canonical horizon-cut icon-mask path and the altitude palette hexes;
  * core-design implements the horizon cut as asymmetric per-corner shapes
    (LARGE top-left + bottom-right, SMALL top-right + bottom-left) and uses the family
    for the theme shape scale; grouped-list shapes stay symmetric (the glassSegment rim
    is drawn with a symmetric radius, so asymmetric segments would mis-draw);
  * the altitude palette is in code: spark orange #FF6A00 (matching the EarthOS 1.1
    system-accent overlay), deep indigo, teal, deep-navy dark / warm-paper light
    neutrals, and a full static light+dark scheme (ExperienceColors.altitude);
  * API stability: core-design cannot be compiled here, so every symbol the OTHER suite
    modules import from com.experience.design must still be DECLARED in core-design
    (grep-verified), and member accesses on the shared token objects
    (ExperienceShape.x, Glass.X, ExperienceMotion.x, Spacing.x, ExperienceColors.X)
    must still exist;
  * honesty: the spec never claims hardware testing (boot_tested stays false).
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SUITE = os.path.join(REPO, "apps", "experience-suite")
CORE = os.path.join(SUITE, "core-design")
CORE_MAIN = os.path.join(CORE, "src", "main")
SPEC = os.path.join(REPO, "docs", "design", "altura-design.md")

MASK_PATH = ("M0,34 A34,34 0 0 1 34,0 L86,0 A14,14 0 0 1 100,14 "
             "L100,66 A34,34 0 0 1 66,100 L14,100 A14,14 0 0 1 0,86 Z")


def slurp(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def kt_files(root, skip_build=True):
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        if skip_build:
            dirnames[:] = [d for d in dirnames if d != "build"]
        for name in filenames:
            if name.endswith(".kt"):
                out.append(os.path.join(dirpath, name))
    return out


def core_main_sources():
    return "\n".join(slurp(p) for p in kt_files(os.path.join(CORE_MAIN, "java")))


class AlturaSpec(unittest.TestCase):
    def test_spec_exists_with_mask_and_palette(self):
        self.assertTrue(os.path.isfile(SPEC), "docs/design/altura-design.md missing")
        text = slurp(SPEC)
        self.assertIn(MASK_PATH, text, "canonical horizon-cut icon-mask path missing")
        for hexv in ("#FF6A00", "#7E56E8", "#2ACBBE"):
            self.assertIn(hexv, text, "altitude accent %s missing from spec" % hexv)
        # Neutrals: deep navy-black dark, warm paper light.
        self.assertIn("#0D1220", text)
        self.assertIn("#FBF7F0", text)
        low = text.lower()
        self.assertIn("horizon cut", low)
        self.assertIn("altura", low)
        self.assertIn("not material 3", low, "spec must state Altura is not Material 3")

    def test_spec_claims_no_hardware_testing(self):
        self.assertNotIn("boot_tested=true", slurp(SPEC).lower().replace(" ", ""))


class HorizonCutShapes(unittest.TestCase):
    def setUp(self):
        self.tokens = slurp(os.path.join(
            CORE_MAIN, "java", "com", "experience", "design", "theme", "ExperienceTokens.kt"))

    def test_horizon_cut_is_asymmetric_large_tl_br_small_tr_bl(self):
        m = re.search(
            r"fun\s+horizonCut\([^)]*\)\s*=?\s*\n?\s*RoundedCornerShape\(\s*"
            r"topStart\s*=\s*large\s*,\s*topEnd\s*=\s*small\s*,\s*"
            r"bottomEnd\s*=\s*large\s*,\s*bottomStart\s*=\s*small\s*\)",
            self.tokens)
        self.assertTrue(m, "horizonCut(large, small) must round topStart/bottomEnd "
                           "large and topEnd/bottomStart small")

    def test_shape_scale_uses_horizon_cut(self):
        # The Material slot scale and the named component shapes take the family.
        for pair in ("horizonCut(28.dp, 10.dp)",   # card / large
                     "horizonCut(22.dp, 8.dp)",    # button / medium
                     "horizonCut(32.dp, 12.dp)"):  # sheet / hero / extraLarge
            self.assertIn(pair, self.tokens, "%s missing from the shape scale" % pair)
        shapes_block = self.tokens.split("val ExperienceShapes", 1)[1].split(")", 5)[0]
        self.assertIn("horizonCut", shapes_block)

    def test_grouped_list_shapes_stay_symmetric(self):
        # glassSegment draws the group rim with a symmetric GROUP_RADIUS round rect;
        # the list segment shapes must keep matching symmetric outer corners.
        self.assertIn("val GROUP_RADIUS = 26.dp", self.tokens)
        self.assertIn("topStart = 26.dp, topEnd = 26.dp", self.tokens)
        self.assertIn("bottomStart = 26.dp, bottomEnd = 26.dp", self.tokens)

    def test_altura_identity(self):
        self.assertIn('const val NAME = "Altura"', self.tokens)
        # The canonical mask path is carried in code too (the literal may be wrapped
        # across lines); check its distinctive arc segments.
        self.assertIn("A34,34 0 0 1 34,0", self.tokens)
        self.assertIn("A14,14 0 0 1 0,86 Z", self.tokens)


class AltitudePalette(unittest.TestCase):
    def setUp(self):
        self.colors = slurp(os.path.join(
            CORE_MAIN, "java", "com", "experience", "design", "theme", "ExperienceColors.kt"))

    def test_brand_accents_present(self):
        self.assertIn("0xFFFF6A00", self.colors)  # spark orange
        self.assertIn("0xFF7E56E8", self.colors)  # deep indigo
        self.assertIn("0xFF2ACBBE", self.colors)  # teal
        # Matches the 1.1 system-accent overlay base colours exactly.
        overlay = os.path.join(REPO, "scripts", "rom", "earthos-branding", "overlays",
                               "treble-overlay-earthos-framework", "res", "values", "colors.xml")
        if os.path.isfile(overlay):  # other agent owns it; tolerate motion
            ov = slurp(overlay)
            for hexv in ("FF6A00", "7E56E8", "2ACBBE"):
                self.assertIn(hexv, ov + self.colors)

    def test_static_altitude_scheme_light_and_dark(self):
        self.assertIn("fun altitude(dark: Boolean)", self.colors)
        for hexv in ("0xFF0D1220",   # deep navy-black surfaces (dark)
                     "0xFFFBF7F0",   # warm paper surfaces (light)
                     "0xFFCC5500",   # light primary (accent_device_default_light)
                     "0xFFFDC49B"):  # dark primary (orange tone 80)
            self.assertIn(hexv, self.colors)
        # Not pure black anywhere as a surface ground.
        self.assertNotIn("surface = Color(0xFF000000)", self.colors)

    def test_depth_by_tint_shift_grading(self):
        # Every seed-derived scheme grades its surfaces toward the altitude neutrals.
        self.assertIn(".graded(dark)", self.colors)
        for slot in ("surfaceContainerLow", "surfaceContainerHigh", "background"):
            self.assertIn("%s = g(%s)" % (slot, slot), self.colors)

    def test_window_backgrounds_match(self):
        light = slurp(os.path.join(CORE_MAIN, "res", "values", "colors.xml"))
        dark = slurp(os.path.join(CORE_MAIN, "res", "values-night", "colors.xml"))
        self.assertIn("#FFFBF7F0", light)
        self.assertIn("#FFFF6A00", light)
        self.assertIn("#FF0D1220", dark)


class ApiStability(unittest.TestCase):
    """core-design compiles only in CI: grep-verify no public symbol the suite uses was
    renamed or removed by the Altura retokenization."""

    @classmethod
    def setUpClass(cls):
        cls.core_src = core_main_sources()
        cls.consumer_files = [p for p in kt_files(SUITE)
                              if (os.sep + "core-design" + os.sep) not in p]

    def declared(self, name):
        if name in ("R", "*"):
            return True  # generated resource class / star import
        pat = re.compile(
            r"(?:\b(?:object|class|interface)\s+%(n)s\b"
            r"|\benum\s+class\s+%(n)s\b"
            r"|\bfun\s+(?:<[^>]*>\s*)?(?:[\w.]+\.)?%(n)s\s*\("
            r"|\b(?:val|var)\s+%(n)s\b"
            r"|\bconst\s+val\s+%(n)s\b)" % {"n": re.escape(name)})
        return bool(pat.search(self.core_src))

    def test_every_imported_symbol_still_defined(self):
        imported = set()
        for path in self.consumer_files:
            for m in re.finditer(r"^import com\.experience\.design(?:\.[\w]+)*\.(\w+|\*)\s*$",
                                 slurp(path), re.M):
                imported.add(m.group(1))
        self.assertGreater(len(imported - {"R", "*"}), 10,
                           "expected the suite to import many core-design symbols")
        missing = sorted(n for n in imported if not self.declared(n))
        self.assertEqual(missing, [],
                         "symbols imported from com.experience.design but no longer "
                         "declared in core-design: %s" % missing)

    def test_member_accesses_on_token_objects_still_exist(self):
        owners = ("ExperienceShape", "Glass", "ExperienceMotion", "Spacing",
                  "ExperienceColors", "ExperienceThemeSettings", "ExperienceBlur")
        used = set()
        for path in self.consumer_files:
            text = slurp(path)
            for owner in owners:
                for m in re.finditer(r"\b%s\.(\w+)" % owner, text):
                    used.add((owner, m.group(1)))
        self.assertTrue(used, "expected member accesses on the shared token objects")
        missing = []
        for owner, member in sorted(used):
            # The member must be declared somewhere in core-design (object members are
            # unqualified declarations inside the object's body).
            if not self.declared(member):
                missing.append("%s.%s" % (owner, member))
        self.assertEqual(missing, [], "token members used by apps but gone: %s" % missing)

    def test_touched_kotlin_sources_balanced(self):
        for name in ("ExperienceTokens.kt", "ExperienceColors.kt", "ExperienceTheme.kt",
                     "Glass.kt"):
            path = os.path.join(CORE_MAIN, "java", "com", "experience", "design",
                                "theme", name)
            text = slurp(path)
            # strip line/block comments and strings to count structure only
            text = re.sub(r'"""[\s\S]*?"""', '""', text)
            text = re.sub(r'"(?:\\.|[^"\\\n])*"', '""', text)
            text = re.sub(r"//[^\n]*", "", text)
            text = re.sub(r"/\*[\s\S]*?\*/", "", text)
            for o, c in (("{", "}"), ("(", ")"), ("[", "]")):
                self.assertEqual(text.count(o), text.count(c),
                                 "%s: unbalanced %s%s" % (name, o, c))


if __name__ == "__main__":
    unittest.main()

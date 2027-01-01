"""Structure tests for the OrangeFox-style Harmony Recovery reskin.

The normal Harmony Recovery and the Internet Recovery both take the base ExperienceTWRP theme
through scripts/twrp/reskin_ramdisk.py -> scripts/twrp/skin.py, so these assert the shared
OrangeFox-style palette and the redesigned control renderers, plus the Internet Recovery theme
XML (twrp/inetrec/theme/inetrec.xml) and the require-skin gate in scripts/twrp/jkm_stock.py.

The look is an original homage (vivid orange on near-black), NOT OrangeFox's own trademarked
logo/assets. boot_tested=false: these are structure/render checks on a PC only.
"""
import importlib.util
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
TWRP = os.path.join(REPO, "scripts", "twrp")
INETREC_XML = os.path.join(REPO, "twrp", "inetrec", "theme", "inetrec.xml")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
ORANGE = "#FF6A00"
OLD_BLUE = "5B7CFA"


class Palette(unittest.TestCase):
    def setUp(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("no Pillow")
        self.skin = load("skin_of", os.path.join(TWRP, "skin.py"))

    def test_palette_is_orange_on_near_black(self):
        s = self.skin
        self.assertEqual(s.ACCENT.upper(), ORANGE)
        self.assertEqual(s.COLORS["accent_color"].upper(), ORANGE)
        self.assertTrue(HEX.match(s.ACCENT) and HEX.match(s.ACCENT_DK) and HEX.match(s.BG))
        # near-black background: every channel is dark
        bg = s.rgb(s.BG)
        self.assertTrue(max(bg) <= 40, bg)
        # accent is a real orange: R clearly dominant, red > green > blue
        r, g, b = s.rgb(s.ACCENT)
        self.assertTrue(r > 200 and r > g > b, (r, g, b))
        # highlight colours are orange-tinted (start from the accent, 8-digit ARGB-ish with alpha)
        for key in ("highlight_color", "caps_highlight_color"):
            self.assertTrue(s.COLORS[key].upper().startswith("#FF6A00"), s.COLORS[key])

    def test_no_legacy_blue_accent(self):
        self.assertNotIn(OLD_BLUE, read(os.path.join(TWRP, "skin.py")).upper())

    def _opaque_pixels(self, im):
        raw = im.convert("RGBA").tobytes()
        return [tuple(raw[i:i + 3]) for i in range(0, len(raw), 4) if raw[i + 3] > 40]

    def test_accent_fill_renders_orange(self):
        px = self._opaque_pixels(self.skin.glass_accent((80, 80)))
        self.assertTrue(px)
        # average of the filled knob is orange
        n = len(px)
        r = sum(p[0] for p in px) / n
        g = sum(p[1] for p in px) / n
        b = sum(p[2] for p in px) / n
        self.assertTrue(r > g > b and r > 150, (r, g, b))

    def test_button_has_an_orange_edge(self):
        # a dark material tile with a crisp orange rim: some strongly-orange pixels must appear
        px = self._opaque_pixels(self.skin.glass_button((320, 130)))
        orange = [p for p in px if p[0] > 150 and p[0] > p[1] + 40 and p[1] >= p[2]]
        self.assertTrue(len(orange) > 40, len(orange))

    def test_emblem_is_original_and_orange(self):
        # the Harmony mark draws orange geometry on transparency (no fox / third-party outline here)
        im = self.skin.draw_mark((160, 160), 160)
        px = self._opaque_pixels(im)
        orange = [p for p in px if p[0] > 150 and p[0] > p[1] and p[1] >= p[2]]
        self.assertTrue(len(orange) > 200, len(orange))

    def test_control_renderers_keep_exact_size(self):
        s = self.skin
        for fn, size in [(s.glass_button, (300, 120)), (s.glass_track, (400, 40)),
                         (s.glass_accent, (60, 60))]:
            self.assertEqual(fn(size).size, size)
        self.assertEqual(s.glass_toggle((48, 48), True, False).size, (48, 48))
        self.assertEqual(s.draw_mark((200, 200), 200).size, (200, 200))


class Reskin(unittest.TestCase):
    def test_reskin_ramdisk_derives_orange(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("no Pillow")
        rr = load("reskin_of", os.path.join(TWRP, "reskin_ramdisk.py"))
        self.assertEqual(rr.COLORS["accent_color"].upper(), ORANGE)
        # the semi-transparent accent is the orange plus an alpha byte
        self.assertTrue(rr.COLORS["accent_color_semitransparent"].upper().startswith("#FF6A00"))

    def test_require_skin_gate_checks_orange(self):
        src = read(os.path.join(TWRP, "jkm_stock.py"))
        self.assertIn('name="accent_color" value="#FF6A00"', src)
        self.assertNotIn(OLD_BLUE, src.upper())


class InternetRecoveryTheme(unittest.TestCase):
    def test_inetrec_uses_orange_press_and_no_blue(self):
        xml = read(INETREC_XML)
        self.assertIn('name="inetrec_press_color" value="#FF6A0038"', xml)
        self.assertNotIn(OLD_BLUE, xml.upper())

    def test_inetrec_still_references_base_accent(self):
        # IR rows/links draw with %accent_color%, which the base reskin turns orange; keep them.
        xml = read(INETREC_XML)
        self.assertIn("%accent_color%", xml)
        self.assertIn("%inetrec_press_color%", xml)


if __name__ == "__main__":
    unittest.main()

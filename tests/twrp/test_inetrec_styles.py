"""Every text/button style used by the Internet Recovery theme must exist in TWRP's own theme.

twres_validate.py only sees TWRP's styles when it has the real base theme (in CI). This test
keeps a copy of the style names that TWRP twrp-11 (8bd48201) gui/theme/common/portrait.xml
defines, so an unknown style fails here first instead of after a 30-minute image build.
"""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
THEME = REPO / "twrp" / "inetrec" / "theme" / "inetrec.xml"

TWRP_PORTRAIT_STYLES = {
    "advanced_listbox", "button_quarter_width", "button_third_width", "checkbox", "console",
    "fab", "fileselector", "input", "listbox", "main_button", "main_button_half_height",
    "main_button_half_height_full_width", "options_listbox", "partitionlist",
    "partitionlist_storage", "patternpassword", "scrolllist", "slider", "slidervalue", "tab",
    "terminal", "text_l", "text_m", "text_m_accent", "text_m_fail", "text_s",
}


class ThemeStyles(unittest.TestCase):
    def test_every_style_exists(self):
        xml = THEME.read_text(encoding="utf-8")
        own = set(re.findall(r'<style\s+name="([^"]+)"', xml))
        used = set(re.findall(r'\bstyle="([^"]+)"', xml))
        unknown = sorted(used - TWRP_PORTRAIT_STYLES - own)
        self.assertEqual(unknown, [], f"styles not defined by TWRP or inetrec.xml: {unknown}")


if __name__ == "__main__":
    unittest.main()

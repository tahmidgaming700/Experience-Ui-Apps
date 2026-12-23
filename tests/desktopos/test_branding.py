"""Checks for scripts/desktopos/make_branding.py (Experience Desktop OS boot menus, boot animation, wallpapers).

  python3 -m unittest discover -s tests/desktopos -p 'test_branding.py' -v

Runs the generator twice into temporary directories and checks: identical bytes, the files and sizes the
remaster pipeline expects, a STORED bootanimation.zip with a valid desc.txt, a GRUB theme.txt whose every
image exists and whose fonts are the ones the base ISO ships, an ASCII console banner that fits the init
script's heredoc, and no other vendor's names in anything generated.

Needs Pillow and fonts-inter (4.0+ds-1). Without them the generator tests are skipped, unless
DESKTOPOS_BRANDING_STRICT=1 (CI), which turns a skip into a failure.
"""
import hashlib
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(REPO, "scripts", "desktopos", "make_branding.py")
README = os.path.join(REPO, "desktop-os", "branding", "README.md")
STRICT = os.environ.get("DESKTOPOS_BRANDING_STRICT") == "1"

# Fonts the base ISO has in /boot/grub/fonts (dejavu_14.pf2, terminus-14.pf2), loaded by android.cfg.
BASE_GRUB_FONTS = {"DejaVu Sans Regular 14", "Terminus Regular 14"}
# Vendor names that must not appear in generated text (the second-to-last one is built so this file does
# not contain the word itself).
FORBIDDEN = ["google", "apple", "youtube", "microsoft", "windows", "ubuntu", "mac" + "os", "gapps", "play store"]
CREDIT = "based on BlissOS 16.9.7 FOSS"
PIECES = ("nw", "n", "ne", "w", "c", "e", "sw", "s", "se")


def _missing_requirements():
    try:
        import PIL  # noqa: F401
    except ImportError:
        return "Pillow is not installed"
    spec = importlib.util.spec_from_file_location("make_branding_req", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for name, digest in mod.INTER_SOURCES.items():
        p = os.path.join(mod.INTER_DIR, name)
        if not os.path.isfile(p):
            return f"{p} missing (install fonts-inter)"
        if hashlib.sha256(read(p, "rb")).hexdigest() != digest:
            return f"{p} is not the pinned fonts-inter 4.0+ds-1 file"
    return None


def read(path, mode="r"):
    with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f:
        return f.read()


def load_module():
    spec = importlib.util.spec_from_file_location("make_branding", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def tree(root):
    out = {}
    for d, _dirs, files in os.walk(root):
        for f in files:
            p = os.path.join(d, f)
            out[os.path.relpath(p, root).replace(os.sep, "/")] = read(p, "rb")
    return out


class BrandingOutput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        why = _missing_requirements()
        if why:
            if STRICT:
                raise AssertionError("DESKTOPOS_BRANDING_STRICT=1 but " + why)
            raise unittest.SkipTest(why)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out1 = os.path.join(cls.tmp.name, "a")
        cls.out2 = os.path.join(cls.tmp.name, "b")
        for out in (cls.out1, cls.out2):
            subprocess.run([sys.executable, SCRIPT, "--out", out], check=True, cwd=cls.tmp.name,
                           stdout=subprocess.DEVNULL)
        cls.files = tree(cls.out1)
        cls.mod = load_module()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def path(self, rel):
        return os.path.join(self.out1, rel)

    def text(self, rel):
        return self.files[rel].decode("ascii")

    # --- determinism and inventory ---------------------------------------------------------

    def test_deterministic(self):
        second = tree(self.out2)
        self.assertEqual(sorted(self.files), sorted(second))
        for rel, data in self.files.items():
            self.assertEqual(data, second[rel], f"{rel} differs between two runs")

    def test_contract_files(self):
        for rel in ("grub/theme/theme.txt", "grub/theme/background.png", "grub/theme/icons/android-x86.png",
                    "isolinux/android-x86.png", "isolinux/android-x86_480p.png", "media/bootanimation.zip",
                    "banner.txt", "info.txt", "SHA256SUMS"):
            self.assertIn(rel, self.files)
        # the base theme's class icons (other projects' and vendors' logos) are not carried over: only the
        # mark (for --class android-x86) and our generic glyphs for submenus, reboot, power off, setup and os
        self.assertEqual(sorted(f for f in self.files if f.startswith("grub/theme/icons/")),
                         ["grub/theme/icons/" + n + ".png"
                          for n in ("android-x86", "forward", "os", "reboot", "setup", "shutdown")])

    def test_sha256sums(self):
        listed = {}
        for line in self.text("SHA256SUMS").splitlines():
            digest, rel = line.split("  ", 1)
            listed[rel] = digest
        self.assertEqual(sorted(listed), sorted(f for f in self.files if f != "SHA256SUMS"))
        for rel, digest in listed.items():
            self.assertEqual(hashlib.sha256(self.files[rel]).hexdigest(), digest, rel)

    # --- pictures ----------------------------------------------------------------------------

    def test_image_sizes(self):
        from PIL import Image
        want = {"isolinux/android-x86.png": (1024, 768), "isolinux/android-x86_480p.png": (640, 480),
                "grub/theme/background.png": (1024, 768)}
        for rel, size in want.items():
            with Image.open(self.path(rel)) as im:
                self.assertEqual(im.format, "PNG")
                self.assertEqual(im.size, size, rel)

    def test_wallpapers(self):
        from PIL import Image, ImageStat
        walls = [f for f in self.files if f.startswith("wallpapers/")]
        names = {re.sub(r"-\d+x\d+\.png$", "", os.path.basename(f)) for f in walls}
        self.assertGreaterEqual(len(names), 4)
        lum = {}
        for n in names:
            for w, h in ((1920, 1080), (3840, 2160)):
                rel = f"wallpapers/{n}-{w}x{h}.png"
                self.assertIn(rel, self.files)
                with Image.open(self.path(rel)) as im:
                    self.assertEqual(im.size, (w, h), rel)
                    self.assertEqual(im.mode, "RGB", rel)
                    if w == 1920:
                        lum[n] = ImageStat.Stat(im.convert("L").resize((96, 54))).mean[0]
        self.assertTrue(any(v > 170 for v in lum.values()), f"no light wallpaper: {lum}")
        self.assertTrue(any(v < 70 for v in lum.values()), f"no dark wallpaper: {lum}")
        self.assertLess(sum(len(self.files[f]) for f in walls), 8 * 1024 * 1024)

    def test_bootanimation(self):
        from PIL import Image
        import io
        path = self.path("media/bootanimation.zip")
        self.assertLess(os.path.getsize(path), 3 * 1024 * 1024)
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            self.assertEqual(infos[0].filename, "desc.txt")
            for zi in infos:
                self.assertEqual(zi.compress_type, zipfile.ZIP_STORED, zi.filename)
                self.assertEqual(zi.date_time, (2026, 1, 1, 0, 0, 0), zi.filename)
            desc = z.read("desc.txt").decode("ascii")
            lines = desc.splitlines()
            self.assertTrue(desc.endswith("\n"))
            m = re.fullmatch(r"(\d+) (\d+) (\d+)", lines[0])
            self.assertIsNotNone(m, lines[0])
            w, h, fps = map(int, m.groups())
            self.assertTrue(0 < fps <= 60)
            parts = []
            for line in lines[1:]:
                pm = re.fullmatch(r"([cp]) (\d+) (\d+) (part\d+)(?: #[0-9A-F]{6})?", line)
                self.assertIsNotNone(pm, line)
                parts.append(pm.group(4))
            self.assertGreaterEqual(len(parts), 2)
            # the looping part (count 0) exists, so the animation runs until boot completes
            self.assertTrue(any(re.match(r"[cp] 0 ", l) for l in lines[1:]))
            names = [zi.filename for zi in infos[1:]]
            for n in names:
                self.assertRegex(n, r"^part\d+/\d{5}\.png$")
                self.assertIn(n.split("/")[0], parts)
            for p in parts:
                frames = sorted(n for n in names if n.startswith(p + "/"))
                self.assertTrue(frames, f"{p} has no frames")
                for n in frames:
                    with Image.open(io.BytesIO(z.read(n))) as im:
                        self.assertEqual(im.format, "PNG")
                        self.assertEqual(im.size, (w, h), n)
            # the loop is seamless: its last frame is the intro's last frame (the resting mark)
            last_intro = sorted(n for n in names if n.startswith("part0/"))[-1]
            last_loop = sorted(n for n in names if n.startswith("part1/"))[-1]
            with Image.open(io.BytesIO(z.read(last_intro))) as ia, Image.open(io.BytesIO(z.read(last_loop))) as ib:
                a, b = ia.convert("RGB"), ib.convert("RGB")
            from PIL import ImageChops
            diff = max(hi for _lo, hi in ImageChops.difference(a, b).getextrema())
            self.assertLessEqual(diff, 24, "loop end differs from the resting mark")

    # --- GRUB ------------------------------------------------------------------------------

    def test_grub_theme_references(self):
        theme_dir = self.path("grub/theme")
        txt = self.text("grub/theme/theme.txt")
        refs = self.mod.theme_files(txt)
        self.assertIn("background.png", refs)
        for ref in refs:
            if "*" in ref:
                found = [k for k in PIECES if os.path.isfile(os.path.join(theme_dir, ref.replace("*", k)))]
                self.assertTrue(found, f"no image for {ref}")
                for k in found:   # every existing piece is a PNG GRUB can read
                    with open(os.path.join(theme_dir, ref.replace("*", k)), "rb") as f:
                        self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")
            else:
                self.assertTrue(os.path.isfile(os.path.join(theme_dir, ref)), ref)
        self.assertTrue(self.mod.theme_fonts(txt))
        self.assertLessEqual(self.mod.theme_fonts(txt), BASE_GRUB_FONTS)
        glob, comps = self.mod.parse_theme(txt)
        types = [t for t, _p in comps]
        self.assertIn("boot_menu", types)
        self.assertIn("progress_bar", types)
        timeout_labels = [p for t, p in comps if t == "label" and p.get("id") == "__timeout__"]
        self.assertEqual(len(timeout_labels), 1)
        self.assertEqual(timeout_labels[0]["text"].count("%d"), 1)
        self.assertEqual(timeout_labels[0]["text"].count("%"), 1)
        self.assertEqual(txt.count("{"), txt.count("}"))
        # GRUB 2.06 (the base's grubx64.efi) reads positions as integers: "50%", "50%-240", "12"
        for _t, props in comps:
            for k in ("left", "top", "width", "height"):
                if k in props:
                    self.assertRegex(props[k], r"^\d+%?([+-]\d+%?)?$", f"{k} = {props[k]}")

    def test_grub_layout_does_not_overlap(self):
        """GRUB 2.06 draws the selection box's border pieces outside the item, so the box must fit the item
        pitch; the countdown label and its bar must sit below the menu and not on each other (both were
        wrong once, seen under OVMF)."""
        from PIL import Image
        _glob, comps = self.mod.parse_theme(self.text("grub/theme/theme.txt"))
        menu = next(p for t, p in comps if t == "boot_menu")
        with Image.open(self.path("grub/theme/select_n.png")) as n, Image.open(self.path("grub/theme/select_s.png")) as s:
            box_extra = n.height + s.height
        self.assertLessEqual(box_extra, int(menu["item_spacing"]))
        H = 768

        def px(v):
            return int(v.rstrip("%")) * H // 100 if v.endswith("%") else int(v)
        menu_bottom = px(menu["top"]) + px(menu["height"])
        label = next(p for t, p in comps if t == "label" and p.get("id") == "__timeout__")
        bar = next(p for t, p in comps if t == "progress_bar")
        self.assertGreaterEqual(px(label["top"]), menu_bottom)
        self.assertGreaterEqual(px(bar["top"]), px(label["top"]) + px(label["height"]))
        # GRUB draws the bar at least 28 px tall: the theme says so, so the layout above holds
        self.assertGreaterEqual(px(bar["height"]), 28)
        with Image.open(self.path("grub/theme/progress_highlight_c.png")) as c:
            self.assertEqual(c.height, px(bar["height"]))
            alpha = [c.getpixel((0, y))[3] for y in range(c.height)]
            self.assertEqual(alpha[0], 0)                      # transparent above and below the stripe
            self.assertEqual(alpha[-1], 0)
            self.assertGreater(max(alpha), 200)
        others = [p for t, p in comps if t == "label" and p.get("id") != "__timeout__"]
        for o in others:
            self.assertGreaterEqual(px(o["top"]), px(bar["top"]) + px(bar["height"]))

    def test_grub_preview_renders(self):
        img = self.mod.render_grub_preview(self.path("grub/theme"))
        self.assertEqual(img.size, (1024, 768))

    # --- text --------------------------------------------------------------------------------

    def test_banner(self):
        raw = self.files["banner.txt"]
        txt = raw.decode("ascii")
        self.assertTrue(txt.endswith("\n"))
        lines = txt.splitlines()
        self.assertGreaterEqual(len(lines), 5)
        for line in lines:
            self.assertLessEqual(len(line), 80, line)
            self.assertNotIn("\t", line)
            self.assertNotEqual(line.strip(), "EOF")   # would end the init script's  cat << "EOF"
            self.assertTrue(all(32 <= ord(c) < 127 for c in line), line)

    def test_info(self):
        txt = self.text("info.txt")
        self.assertTrue(txt.endswith("\n"))
        self.assertEqual(len(txt.splitlines()), 1)
        self.assertIn("Experience Desktop OS " + open(os.path.join(REPO, "desktop-os", "VERSION")).read().strip() + " x86_64", txt)

    def test_no_vendor_names(self):
        texts = {rel: self.text(rel) for rel in self.files
                 if rel.endswith((".txt", ".cfg")) and rel != "SHA256SUMS"}
        texts["make_branding.py"] = read(SCRIPT)
        texts["README.md"] = read(README)
        for rel, t in texts.items():
            low = t.lower()
            # the sources may name the build host ("Debian/Ubuntu package fonts-inter"); outputs may not
            words = FORBIDDEN if rel in self.files else [w for w in FORBIDDEN if w != "ubuntu"]
            for word in words:
                self.assertFalse(word in low, f"{rel} mentions {word!r}")
            # the base may be credited, never used as our brand
            stripped = t.replace(CREDIT, "").replace("BlissOS 16.9.7 FOSS", "")
            if rel != "make_branding.py":
                self.assertNotIn("bliss", stripped.lower(), f"{rel} uses the base's name beyond the credit")
        for rel in self.files:
            self.assertNotRegex(rel.lower(), "|".join(FORBIDDEN + ["bliss"]))


class BrandingStatic(unittest.TestCase):
    """Checks that need no Pillow run."""

    def test_script_has_no_forbidden_word(self):
        src = read(SCRIPT)
        self.assertNotIn("mac" + "OS", src)
        self.assertNotRegex(src, r"(?m)^\s*(import|from) random")   # deterministic: no randomness
        self.assertNotIn("datetime.now", src)

    def test_this_test_file_clean(self):
        self.assertNotIn("mac" + "OS", read(__file__))


if __name__ == "__main__":
    unittest.main()

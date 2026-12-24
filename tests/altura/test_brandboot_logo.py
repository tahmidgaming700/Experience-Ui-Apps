"""Tests for the Altura OS 1.1 boot logo choice in altura/brandboot.

  python3 -m unittest discover -s tests/altura -p 'test_brandboot*.py' -v
  (or: make -C altura/brandboot check)

Logo priority: (1) the user's picture /etc/altura/boot-logo.png, (2) the firmware logo (ACPI BGRT),
(3) the PC maker's name from DMI drawn as plain text ("wordmark"), (4) the Altura OS mark.
Also: brand.json keys (logo_source, reason, firmware, bgrt), the TrueType text renderer with
made-up maker names, placeholder strings, long and non-ASCII names, broken fonts (also under
AddressSanitizer/UBSan), altura-brandglass --convert, the altura-set-boot-logo helper, the polkit
policy and the initramfs hook.

All names are made up ("Example Maker"); all pictures are generated shapes. Standard library only;
needs gcc. The font is DejaVu Sans Bold (fonts-dejavu-core); without it the name tests are skipped
(ALTURA_BRANDBOOT_STRICT=1 or ALTURA_STRICT=1 turns that into a failure).
"""
import json
import os
import random
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import xml.dom.minidom

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_brandboot as tb  # noqa: E402
from test_brandboot import Case, build, fx, MARK, FONT, BB, gradient_logo  # noqa: E402

STRICT = tb.STRICT or os.environ.get("ALTURA_STRICT") == "1"
HELPER = os.path.join(BB, "libexec", "altura-set-boot-logo")
POLICY = os.path.join(BB, "data", "org.altura.bootlogo.policy")
HOOK = os.path.join(BB, "initramfs", "hooks", "altura-brandglass")
PLACEHOLDERS = ["To Be Filled By O.E.M.", "System manufacturer", "Default string", "", "Not Applicable",
                "OEM", "N/A", "   ", "Unknown", "System Product Name", "0123456789", "Chassis Manufacturer"]


def need_font():
    if not os.path.isfile(FONT):
        msg = "font %s not installed (fonts-dejavu-core)" % FONT
        if STRICT:
            raise AssertionError(msg)
        raise unittest.SkipTest(msg)


def disc_png(size=200, colour=(230, 120, 30)):
    r = size / 2.0

    def px(x, y):
        d = ((x - r + 0.5) ** 2 + (y - r + 0.5) ** 2) ** 0.5
        return colour + (255,) if d < r * 0.9 else (0, 0, 0, 0)
    return fx.png(size, size, px)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bin = build("opt")

    def setUp(self):
        self.cases = []
        self.tmp = tempfile.mkdtemp(prefix="abg-logo-")

    def tearDown(self):
        for c in self.cases:
            c.cleanup()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def case(self, vendor=None, product="Example Laptop 15", image=None, status=None, board=None, raw=None):
        dmi = {}
        if vendor is not None:
            dmi["sys_vendor"] = vendor
        if product is not None:
            dmi["product_name"] = product
        if board is not None:
            dmi["board_vendor"] = board
        if raw:
            dmi.update(raw)
        c = Case(image=image, status=status, dmi=dmi)
        self.cases.append(c)
        return c

    def run_ok(self, c, **kw):
        c.run(self.bin, **kw)
        self.assertEqual(c.rc, 0, c.stderr)
        self.assertIsNotNone(c.brand)
        b = c.brand
        lw, lh = fx.png_size(c.pic("logo.png"))
        self.assertEqual((lw, lh), (b["logo_width"], b["logo_height"]))
        self.assertLessEqual(lw, b["render"]["card_width"])
        self.assertLessEqual(lh, b["render"]["card_height"])
        return b

    def user_png(self, data, name="boot-logo.png"):
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as f:
            f.write(data)
        return p


class Wordmark(Base):
    def setUp(self):
        need_font()
        super().setUp()

    def test_maker_name_is_drawn_when_no_firmware_logo(self):
        for width, height in ((1366, 768), (1920, 1080), (640, 360)):
            b = self.run_ok(self.case("Example Maker"), width=width, height=height)
            self.assertEqual(b["logo_source"], "name", b)
            self.assertEqual(b["wordmark"]["state"], "used")
            self.assertEqual(b["wordmark"]["text"], "Example Maker")
            self.assertFalse(b["wordmark"]["truncated"])
            self.assertEqual(b["reason"], "no-bgrt")
            self.assertEqual(b["fallback_reason"], "no-bgrt")
            self.assertEqual(b["card_style"], "dark")
            ratio = b["logo_width"] / b["render"]["card_width"]
            self.assertTrue(0.5 <= ratio <= 0.66, "name should fill about 60%% of the card, got %.2f" % ratio)
            self.assertFalse(os.path.exists(c_pic := self.cases[-1].pic("source-bgrt.png")), c_pic)

    def test_text_pixels_are_light_with_soft_shadow(self):
        c = self.case("EXAMPLE MAKER INC.")
        b = self.run_ok(c, width=1920, height=1080)
        self.assertEqual(b["wordmark"]["text"], "Example Maker")  # same normalisation as the label
        w, h, ch, rows = fx.read_png(c.pic("logo.png"))
        self.assertEqual(ch, 4)
        opaque = light = shadow = 0
        for row in rows:
            for x in range(w):
                r, g, bl, a = row[x * 4:x * 4 + 4]
                if a > 250:
                    opaque += 1
                    light += (r + g + bl) / 3 > 200
                elif 0 < a < 140 and (r + g + bl) / 3 < 40:
                    shadow += 1
        self.assertGreater(opaque, 200)
        self.assertGreater(light / opaque, 0.95, "text is white/light")
        self.assertGreater(shadow, 50, "a subtle dark shadow surrounds the text")

    def test_placeholders_give_the_altura_mark(self):
        for ph in PLACEHOLDERS:
            b = self.run_ok(self.case(ph, product="System Product Name"))
            self.assertEqual(b["logo_source"], "mark", (ph, b))
            self.assertEqual(b["wordmark"]["state"], "no-maker-name", ph)
            self.assertEqual(b["wordmark"]["text"], "")

    def test_board_vendor_used_when_system_vendor_is_placeholder(self):
        b = self.run_ok(self.case("To Be Filled By O.E.M.", board="Example Boards Co., Ltd."))
        self.assertEqual(b["logo_source"], "name")
        self.assertEqual(b["wordmark"]["text"], "Example Boards")

    def test_long_names_shrink_then_get_cut(self):
        b = self.run_ok(self.case("Example Maker Of Very Fine Portable Machines For Everyone"), width=1366, height=768)
        self.assertEqual(b["logo_source"], "name")
        self.assertTrue(b["wordmark"]["truncated"], b["wordmark"])
        self.assertTrue(b["wordmark"]["text"].endswith("\u2026"))
        self.assertLessEqual(b["logo_width"], 0.80 * b["render"]["card_width"])
        self.assertGreaterEqual(b["wordmark"]["font_px"], 0.075 * b["render"]["card_height"] - 0.5)
        # one very long word (no spaces), and the DMI maximum length
        b = self.run_ok(self.case("Examplemakerwithaveryveryverylongname"))
        self.assertTrue(b["wordmark"]["truncated"])
        b = self.run_ok(self.case("X" * 300))
        self.assertEqual(b["logo_source"], "name")
        self.assertLessEqual(len(b["wordmark"]["text"]), 33)
        # medium names are made smaller, not cut
        b = self.run_ok(self.case("Example Maker Systems"))
        self.assertFalse(b["wordmark"]["truncated"])
        self.assertLessEqual(b["logo_width"], 0.80 * b["render"]["card_width"])

    def test_short_names_are_capped_in_height(self):
        b = self.run_ok(self.case("XY"), width=1920, height=1080)
        self.assertEqual(b["logo_source"], "name")
        self.assertLessEqual(b["wordmark"]["font_px"], 0.30 * b["render"]["card_height"] + 0.5)
        self.assertLess(b["logo_width"], 0.6 * b["render"]["card_width"])

    def test_non_ascii_names(self):
        c = self.case(raw={"sys_vendor": "\u00c9xample M\u00e4ker \u00d8st".encode("utf-8")})
        b = self.run_ok(c)
        self.assertEqual(b["logo_source"], "name")
        self.assertEqual(b["wordmark"]["text"], "\u00c9xample M\u00e4ker \u00d8st")
        self.assertEqual(b["vendor"], "\u00c9xample M\u00e4ker \u00d8st")
        with open(os.path.join(c.out, "brand.json"), "rb") as f:
            self.assertTrue(all(x < 0x80 for x in f.read()), "brand.json stays ASCII (\\u escapes)")
        # invalid UTF-8 and control bytes are dropped, the rest is drawn
        b = self.run_ok(self.case(raw={"sys_vendor": b"Exa\xffmple\xc3 M\x01aker\xed\xa0\x80"}))
        self.assertEqual(b["wordmark"]["text"], "Example Maker")
        # a name the font cannot draw (here: CJK, not in DejaVu Sans) gives the mark, not boxes
        b = self.run_ok(self.case(raw={"sys_vendor": "\u4f8b\u5b50\u5236\u9020".encode("utf-8")}))
        self.assertEqual(b["logo_source"], "mark", b)
        self.assertEqual(b["wordmark"]["state"], "name-no-glyphs")
        # a 4-byte character in the label is cut at a character boundary
        b = self.run_ok(self.case("Example", product="\U0001f600" * 40))
        self.assertTrue(b["label"].endswith("..."))

    def test_font_problems_give_the_mark(self):
        bad = os.path.join(self.tmp, "bad.ttf")
        with open(FONT, "rb") as f:
            font = f.read()
        cases = {"missing": None, "garbage": bytes(random.Random(1).randrange(256) for _ in range(5000)),
                 "truncated": font[:3000], "empty": b""}
        for name, data in cases.items():
            path = "/nonexistent/font.ttf"
            if data is not None:
                with open(bad, "wb") as f:
                    f.write(data)
                path = bad
            b = self.run_ok(self.case("Example Maker"), font=path)
            self.assertEqual(b["logo_source"], "mark", (name, b))
            self.assertTrue(b["wordmark"]["state"].startswith(("font-", "name-")), b["wordmark"])

    def test_no_name_option(self):
        b = self.run_ok(self.case("Example Maker"), extra=["--no-name"])
        self.assertEqual(b["logo_source"], "mark")
        self.assertEqual(b["wordmark"]["state"], "disabled")


class Priority(Base):
    def test_user_picture_wins_over_everything(self):
        need_font()
        user = self.user_png(disc_png())
        c = self.case("Example Maker", image=fx.bmp(60, 30, gradient_logo(60, 30)), status="1")
        b = self.run_ok(c, user_logo=user)
        self.assertEqual(b["logo_source"], "user")
        self.assertEqual(b["reason"], "user-logo")
        self.assertEqual(b["fallback_reason"], "user-logo")
        self.assertEqual(b["user_logo"], {"path": user, "state": "used"})
        self.assertEqual(b["bgrt"], "present", "the firmware logo is still examined and reported")
        self.assertEqual(b["wordmark"]["state"], "not-needed")
        self.assertFalse(os.path.exists(c.pic("source-bgrt.png")))
        self.assertEqual(b["keyed"], "alpha")
        # the transparent corners were cropped: the disc fills the logo
        self.assertAlmostEqual(b["logo_width"], b["logo_height"], delta=2)

    def test_bgrt_wins_over_name_and_mark(self):
        need_font()
        c = self.case("Example Maker", image=fx.bmp(60, 30, gradient_logo(60, 30)), status="1")
        b = self.run_ok(c)
        self.assertEqual(b["logo_source"], "bgrt")
        self.assertEqual(b["reason"], "firmware-logo")
        self.assertEqual(b["bgrt"], "present")
        self.assertIsNone(b["fallback_reason"])
        self.assertEqual(b["user_logo"]["state"], "absent")
        self.assertTrue(os.path.exists(c.pic("source-bgrt.png")))

    def test_rejected_firmware_logo_then_name(self):
        need_font()
        c = self.case("Example Maker", image=b"BM" + b"\0" * 10, status="1")
        b = self.run_ok(c)
        self.assertEqual(b["logo_source"], "name")
        self.assertEqual(b["bgrt"], "rejected:bmp-truncated")
        self.assertEqual(b["reason"], "bmp-truncated")
        c = self.case("Example Maker", image=fx.bmp(40, 40, gradient_logo(40, 40)), status="1")
        c.write(c.bgrt, "type", "1")
        b = self.run_ok(c)
        self.assertEqual(b["bgrt"], "rejected:bgrt-not-bmp")

    def test_no_bgrt_bios_mode(self):
        need_font()
        b = self.run_ok(self.case("Example Maker"), efi=False)
        self.assertEqual((b["logo_source"], b["firmware"], b["bgrt"], b["reason"]),
                         ("name", "bios", "absent", "bios-mode"))
        b = self.run_ok(self.case(None, product=None), efi=False)
        self.assertEqual((b["logo_source"], b["reason"]), ("mark", "bios-mode"))

    def test_disabled_bgrt(self):
        b = self.run_ok(self.case(None, image=fx.bmp(40, 40, gradient_logo(40, 40)), status="1"), extra=["--no-bgrt"])
        self.assertEqual(b["logo_source"], "mark")
        self.assertEqual(b["bgrt"], "rejected:disabled")

    def test_broken_user_picture_is_skipped(self):
        c = self.case(None, image=fx.bmp(60, 30, gradient_logo(60, 30)), status="1")
        for data, state in ((b"not a picture", "rejected:png-bad-magic"),
                            (disc_png()[:60], "rejected:png-truncated"),
                            (fx.png(4, 4, lambda x, y: (255, 0, 0, 255)), "rejected:too-small"),
                            (fx.png(40, 40, lambda x, y: (0, 0, 0, 0)), "rejected:blank")):
            b = self.run_ok(c, user_logo=self.user_png(data))
            self.assertEqual(b["logo_source"], "bgrt", (state, b))
            self.assertEqual(b["user_logo"]["state"], state)
        b = self.run_ok(c, extra=["--no-user-logo"])
        self.assertEqual(b["user_logo"]["state"], "disabled")

    def test_user_picture_rgb_and_dark(self):
        user = self.user_png(fx.png(300, 120, lambda x, y: (20, 20, 30) if 20 < x < 280 and 20 < y < 100
                                    else (255, 255, 255), alpha=False))
        b = self.run_ok(self.case(None), user_logo=user, width=1920, height=1080)
        self.assertEqual(b["logo_source"], "user")
        self.assertEqual(b["keyed"], "white")
        self.assertEqual(b["card_style"], "light", "a dark picture gets the light card")
        # large pictures are shrunk to the card, small ones enlarged at most 2x
        big = self.user_png(disc_png(1024))
        b = self.run_ok(self.case(None), user_logo=big, width=1366, height=768)
        self.assertLessEqual(b["logo_height"], b["render"]["card_height"] - 2 * 60 * 1366 / 1920 + 1)
        small = self.user_png(disc_png(20))
        b = self.run_ok(self.case(None), user_logo=small, width=1920, height=1080)
        self.assertLessEqual(b["logo_width"], 2 * 18 + 2)


class Convert(Base):
    def conv(self, data, name="in"):
        src = self.user_png(data, name)
        out = os.path.join(self.tmp, "out", "boot-logo.png")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        r = subprocess.run([self.bin, "--convert", src, out], capture_output=True, text=True, timeout=60)
        return r, out

    def test_png_and_bmp_in_png_out(self):
        r, out = self.conv(disc_png(300))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(fx.png_size(out), (300, 300))
        r, out = self.conv(fx.bmp(2000, 100, gradient_logo(2000, 100)))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(fx.png_size(out), (1024, 51))
        self.assertEqual(r.stdout.strip(), "1024x51")
        w, h, ch, rows = fx.read_png(out)
        self.assertEqual(ch, 4)

    def test_bad_inputs(self):
        for data in (b"", b"hello", b"\xff\xd8\xff\xe0" + b"\0" * 100, b"\x89PNG\r\n\x1a\n" + b"\0" * 40,
                     fx.bmp(4, 4, gradient_logo(4, 4)), b"BM" + b"\xff" * 80):
            r, out = self.conv(data)
            self.assertEqual(r.returncode, 1, (data[:10], r.stderr))
            self.assertFalse(os.path.exists(out))
        big = os.path.join(self.tmp, "big.png")
        with open(big, "wb") as f:
            f.write(b"\x89PNG" + b"\0" * (8 << 20))
        r = subprocess.run([self.bin, "--convert", big, os.path.join(self.tmp, "o.png")], capture_output=True)
        self.assertEqual(r.returncode, 1)
        r = subprocess.run([self.bin, "--convert", big], capture_output=True)
        self.assertEqual(r.returncode, 2)
        r, _ = self.conv(disc_png(50))
        bad = subprocess.run([self.bin, "--convert", os.path.join(self.tmp, "in"), self.tmp + "/"], capture_output=True)
        self.assertEqual(bad.returncode, 2)


class Helper(Base):
    """altura-set-boot-logo with --root (no root rights, no update-initramfs)."""

    def setUp(self):
        super().setUp()
        self.root = os.path.join(self.tmp, "root")
        os.makedirs(self.root)
        self.target = os.path.join(self.root, "etc", "altura", "boot-logo.png")

    def helper(self, *args, pil=True):
        env = dict(os.environ, ALTURA_BRANDGLASS=self.bin)
        if not pil:
            env["ALTURA_BOOTLOGO_NO_PIL"] = "1"
        return subprocess.run([sys.executable, "-I", HELPER, "--root", self.root, "--no-initramfs"] + list(args),
                              capture_output=True, text=True, env=env, timeout=60)

    def test_set_status_reset_without_pillow(self):
        src = self.user_png(fx.bmp(1500, 300, gradient_logo(1500, 300)), "logo.bmp")
        r = self.helper(src, pil=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(fx.png_size(self.target), (1024, 205))
        st = os.stat(self.target)
        self.assertEqual(stat.S_IMODE(st.st_mode), 0o644)
        self.assertEqual([n for n in os.listdir(os.path.dirname(self.target)) if n.startswith(".")], [])
        r = self.helper("--status")
        self.assertTrue(r.stdout.startswith(self.target), r.stdout)
        # the renderer accepts what the helper wrote
        b = self.run_ok(self.case(None), user_logo=self.target)
        self.assertEqual(b["logo_source"], "user")
        r = self.helper("--reset")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(self.target))
        self.assertEqual(self.helper("--status").stdout.strip(), "none")
        self.assertEqual(self.helper("--reset").returncode, 0)

    def test_jpeg_needs_pillow(self):
        jpeg = self.user_png(b"\xff\xd8\xff\xe0" + b"\0" * 200, "photo.jpg")
        r = self.helper(jpeg, pil=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("Pillow", r.stderr)
        self.assertFalse(os.path.exists(self.target))

    def test_with_pillow_if_installed(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")
        src = os.path.join(self.tmp, "photo.jpg")
        Image.new("RGB", (1600, 1200), (200, 60, 40)).save(src, "JPEG")
        r = self.helper(src)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(fx.png_size(self.target), (1024, 768))
        b = self.run_ok(self.case(None), user_logo=self.target)
        self.assertEqual(b["logo_source"], "user")
        # a decompression bomb (huge dimensions, small file) is refused
        bomb = os.path.join(self.tmp, "bomb.png")
        Image.new("1", (12000, 12000)).save(bomb, "PNG")
        r = self.helper(bomb)
        self.assertEqual(r.returncode, 1, r.stdout)

    def test_refusals(self):
        good = self.user_png(disc_png(), "good.png")
        link = os.path.join(self.tmp, "link.png")
        os.symlink(good, link)
        linkdir = os.path.join(self.tmp, "linkdir")
        os.symlink(self.tmp, linkdir)
        text = self.user_png(b"just text, not a picture", "notes.png")
        big = self.user_png(b"\x89PNG\r\n\x1a\n" + b"\0" * (8 << 20), "big.png")
        weird = os.path.join(self.tmp, "a\nb.png")
        shutil.copy(good, weird)
        for args, code in (([link], 1), ([os.path.join(linkdir, "good.png")], 1), ([self.tmp], 1), ([text], 1),
                           ([big], 1), ([weird], 2), (["/proc/self/environ"], 1), (["/nonexistent.png"], 1),
                           ([good, good], 2), (["--bogus"], 2), ([], 2), (["--reset", good], 2),
                           (["-x.png"], 2)):
            r = self.helper(*args)
            self.assertEqual(r.returncode, code, (args, r.stdout, r.stderr))
            self.assertFalse(os.path.exists(self.target), args)
        # names that start with "-" are fine after "--"
        dash = os.path.join(self.tmp, "-dash.png")
        shutil.copy(good, dash)
        r = self.helper("--", dash, pil=False)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_bad_root(self):
        r = subprocess.run([sys.executable, "-I", HELPER, "--root", "relative/dir", "--status"], capture_output=True)
        self.assertEqual(r.returncode, 2)

    def test_no_shell_and_safe_calls(self):
        with open(HELPER) as f:
            src = f.read()
        self.assertTrue(src.startswith("#!/usr/bin/python3 -I\n"))
        self.assertNotIn("shell=True", src)
        self.assertNotIn("os.system", src)
        self.assertIn("O_NOFOLLOW", src)
        self.assertIn('["update-initramfs", "-u"]', src)
        self.assertTrue(os.stat(HELPER).st_mode & 0o111)


class Packaging(unittest.TestCase):
    def test_policy(self):
        doc = xml.dom.minidom.parse(POLICY)
        actions = doc.getElementsByTagName("action")
        self.assertEqual([a.getAttribute("id") for a in actions], ["org.altura.bootlogo.set"])
        d = {n.tagName: n.firstChild.data for n in actions[0].getElementsByTagName("defaults")[0].childNodes
             if n.nodeType == n.ELEMENT_NODE}
        self.assertEqual(d, {"allow_any": "auth_admin", "allow_inactive": "auth_admin",
                             "allow_active": "auth_admin_keep"})
        ann = {a.getAttribute("key"): a.firstChild.data for a in actions[0].getElementsByTagName("annotate")}
        self.assertEqual(ann["org.freedesktop.policykit.exec.path"], "/usr/libexec/altura/altura-set-boot-logo")

    def test_hook_copies_font_and_user_picture(self):
        with open(HOOK) as f:
            hook = f.read()
        self.assertIn("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", hook)
        self.assertIn('copy_file font "${FONT}" /usr/share/altura/brandboot/wordmark.ttf', hook)
        self.assertIn("USER_LOGO=/etc/altura/boot-logo.png", hook)
        self.assertIn('[ ! -L "${USER_LOGO}" ]', hook)

    def test_hook_runs_with_fake_hook_functions(self):
        """Run the hook against a fake root: it copies the font and the picture into DESTDIR."""
        tmp = tempfile.mkdtemp(prefix="abg-hook-")
        try:
            dest = os.path.join(tmp, "dest")
            os.makedirs(dest)
            fake = os.path.join(tmp, "hook-functions")
            with open(fake, "w") as f:
                f.write('copy_exec() { echo "exec $1" >> "%s/log"; }\n'
                        'copy_file() { echo "file $1 $2 ${3:-$2}" >> "%s/log"; }\n' % (tmp, tmp))
            with open(HOOK) as f:
                hook = f.read()
            hook = hook.replace("/usr/share/initramfs-tools/hook-functions", fake)
            hook = hook.replace("BIN=/usr/libexec/altura/altura-brandglass", "BIN=/bin/sh")
            hook = hook.replace("USER_LOGO=/etc/altura/boot-logo.png", "USER_LOGO=%s/boot-logo.png" % tmp)
            with open(os.path.join(tmp, "boot-logo.png"), "wb") as f:
                f.write(disc_png(16))
            path = os.path.join(tmp, "hook")
            with open(path, "w") as f:
                f.write(hook)
            r = subprocess.run(["sh", path], env=dict(os.environ, DESTDIR=dest), capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(os.path.join(tmp, "log")) as f:
                log = f.read()
            self.assertIn("file image %s/boot-logo.png" % tmp, log)
            if os.path.exists("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
                self.assertIn("file font /usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf "
                              "/usr/share/altura/brandboot/wordmark.ttf", log)
            os.unlink(os.path.join(tmp, "boot-logo.png"))
            os.symlink("/etc/hostname", os.path.join(tmp, "boot-logo.png"))
            os.unlink(os.path.join(tmp, "log"))
            r = subprocess.run(["sh", path], env=dict(os.environ, DESTDIR=dest), capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(os.path.join(tmp, "log")) as f:
                self.assertNotIn("boot-logo", f.read(), "a symbolic link is not copied")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_makefile_installs_helper_and_policy(self):
        with open(os.path.join(BB, "Makefile")) as f:
            mk = f.read()
        self.assertIn("libexec/altura-set-boot-logo $(DESTDIR)$(LIBEXEC)/altura-set-boot-logo", mk)
        self.assertIn("data/org.altura.bootlogo.policy $(DESTDIR)$(POLKIT_DIR)/", mk)
        self.assertIn("--no-user-logo --no-name", mk)  # static pictures never depend on the build host


def self_referencing_font(font, gid=36):
    """A copy of the font whose glyph gid (36 is "A" in the usual glyph order) is a composite glyph
    made of copies of itself: a damaged font must not make the renderer loop or recurse deeply."""
    import struct
    data = bytearray(font)
    n = struct.unpack(">H", data[4:6])[0]
    tables = {}
    for i in range(n):
        tag, _, off, length = struct.unpack(">4sIII", data[12 + i * 16:28 + i * 16])
        tables[tag] = (off, length)
    head = tables[b"head"][0]
    long_loca = struct.unpack(">h", data[head + 50:head + 52])[0] != 0
    loca, glyf = tables[b"loca"][0], tables[b"glyf"][0]
    if long_loca:
        a, b = struct.unpack(">II", data[loca + gid * 4:loca + gid * 4 + 8])
    else:
        a, b = (2 * x for x in struct.unpack(">HH", data[loca + gid * 2:loca + gid * 2 + 4]))
    room = b - a
    comps = (room - 10) // 6
    assert comps >= 2, "glyph too small to rewrite"
    g = struct.pack(">hhhhh", -1, 0, 0, 100, 100)
    for i in range(comps):
        flags = 0x0002 | (0x0020 if i < comps - 1 else 0)  # ARGS_ARE_XY_VALUES | MORE_COMPONENTS
        g += struct.pack(">HHbb", flags, gid, 1, 1)
    data[glyf + a:glyf + a + len(g)] = g
    return bytes(data)


class SanitizerLogo(unittest.TestCase):
    """The new code paths under AddressSanitizer + UBSan."""

    @classmethod
    def setUpClass(cls):
        cls.bin = build("asan")

    def run_asan(self, args):
        env = dict(os.environ, ASAN_OPTIONS="detect_leaks=1:abort_on_error=0", UBSAN_OPTIONS="print_stacktrace=1")
        r = subprocess.run([self.bin] + args, capture_output=True, text=True, env=env, timeout=300)
        self.assertNotIn("Sanitizer", r.stderr)
        self.assertNotIn("runtime error", r.stderr)
        return r

    def test_wordmark_fonts_and_pictures(self):
        need_font()
        tmp = tempfile.mkdtemp(prefix="abg-asan-")
        try:
            with open(FONT, "rb") as f:
                font = f.read()
            rnd = random.Random(11)
            fonts = [FONT]
            for i in range(30):  # damaged copies of the real font: cut, and with flipped bytes
                d = bytearray(font[:rnd.choice((12, 100, 400, 5000, len(font)))])
                for _ in range(rnd.randrange(1, 40)):
                    if d:
                        d[rnd.randrange(len(d))] = rnd.randrange(256)
                p = os.path.join(tmp, "f%d.ttf" % i)
                with open(p, "wb") as f:
                    f.write(bytes(d))
                fonts.append(p)
            names = [b"Example Maker", "\u00c9xample M\u00e4ker".encode(), b"X" * 255, b"Exa\xff\xfe\xc3", b"A",
                     "\U0001f600 Example".encode(), b"Example Maker Of Very Fine Portable Machines"]
            for i, font_path in enumerate(fonts):
                c = Case(image=None, status=None, dmi={"sys_vendor": names[i % len(names)]})
                try:
                    r = self.run_asan(["--bgrt-dir", c.bgrt, "--dmi-dir", c.dmi, "--out-dir", c.out, "--fallback", MARK,
                                       "--width", "480", "--height", "270", "--frames", "1", "--font", font_path,
                                       "--user-logo", "/nonexistent"])
                    self.assertEqual(r.returncode, 0, r.stderr[-2000:])
                finally:
                    c.cleanup()
            loop = os.path.join(tmp, "loop.ttf")
            with open(loop, "wb") as f:
                f.write(self_referencing_font(font))
            for binary in (self.bin, build("opt")):
                c = Case(image=None, status=None, dmi={"sys_vendor": "AAAA Example"})
                try:
                    t0 = time.monotonic()
                    r = subprocess.run([binary, "--bgrt-dir", c.bgrt, "--dmi-dir", c.dmi, "--out-dir", c.out,
                                        "--fallback", MARK, "--width", "480", "--height", "270", "--frames", "1",
                                        "--font", loop, "--user-logo", "/nonexistent"],
                                       capture_output=True, text=True, timeout=120)
                    self.assertEqual(r.returncode, 0, r.stderr[-2000:])
                    self.assertNotIn("Sanitizer", r.stderr)
                    if binary != self.bin:
                        self.assertLess(time.monotonic() - t0, 2.0)
                finally:
                    c.cleanup()
            pics = [disc_png(64), disc_png(64)[:100], b"\x89PNG\r\n\x1a\n" + bytes(200),
                    fx.bmp(1100, 20, gradient_logo(1100, 20)), b"BM" + bytes(100)]
            for i, data in enumerate(pics):
                p = os.path.join(tmp, "p%d" % i)
                with open(p, "wb") as f:
                    f.write(data)
                self.run_asan(["--convert", p, os.path.join(tmp, "out.png")])
                c = Case(image=None, status=None)
                try:
                    r = self.run_asan(["--bgrt-dir", c.bgrt, "--dmi-dir", c.dmi, "--out-dir", c.out, "--fallback",
                                       MARK, "--width", "320", "--height", "200", "--frames", "1", "--user-logo", p])
                    self.assertEqual(r.returncode, 0, r.stderr[-2000:])
                finally:
                    c.cleanup()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

"""Tests for the stock-Android-style TWRP skin (scripts/twrp/stock_style.py, twres_validate.py).

Uses a synthetic boot image (header v0, gzip newc ramdisk) with a miniature TWRP theme that has
the same anchors as the real android-11 portrait_hdpi theme. If STOCK_STYLE_IMG points to the
released ExperienceTWRP-jkm-lx2.img, the real image is also built and validated (and, with
Pillow installed, previewed).
Run: python3 -m unittest discover -s tests/twrp -v
"""
import gzip
import hashlib
import importlib.util
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
TWRP = os.path.join(HERE, "..", "..", "scripts", "twrp")


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(TWRP, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ss = load("stock_style")
tv = load("twres_validate")
bootimg = load("bootimg_v0")

UI = """<?xml version="1.0"?>
<recovery>
	<details>
		<resolution width="1080" height="1920"/>
		<themeversion>5</themeversion>
	</details>

	<include>
		<xmlfile name="portrait.xml"/>
	</include>

	<resources>
		<font name="font_m" filename="RobotoCondensed-Regular.ttf" size="42"/>
		<font name="fixed" filename="DroidSansMono.ttf" size="30"/>
		<image name="logo" filename="logo" retainaspect="1"/>
		<image name="folder" filename="folder" retainaspect="1"/>
		<image name="file" filename="file" retainaspect="1"/>
	</resources>

	<variables>
		<variable name="screen_width" value="1080"/>
		<variable name="screen_height" value="1920"/>
		<variable name="center_x" value="540"/>
	</variables>

	<templates>
		<template name="page">
			<background color="#000000"/>

			<image>
				<image resource="logo"/>
				<placement x="0" y="0"/>
			</image>
		</template>
	</templates>
</recovery>
"""


def twrp_page(name, body=""):
    return f'\t\t<page name="{name}">\n\t\t\t<template name="page"/>\n{body}\t\t</page>\n\n'


def goto(target, key=None):
    k = f'\t\t\t\t<touch key="{key}"/>\n' if key else ""
    return f'\t\t\t<action>\n{k}\t\t\t\t<action function="page">{target}</action>\n\t\t\t</action>\n'


TARGETS = ["install", "wipe", "backup", "restore", "mount", "filemanagerlist", "terminalcommand", "settings",
           "advanced", "reboot"]
PORTRAIT = ("""<?xml version="1.0"?>
<recovery>
	<styles>
		<style name="text_m">
			<font resource="font_m" color="#FFFFFF"/>
		</style>
	</styles>

	<pages>
		<page name="main">
			<action>
				<actions>
					<action function="set">tw_clear_destination=main2</action>
					<action function="page">clear_vars</action>
				</actions>
			</action>
		</page>

		<page name="clear_vars">
			<action>
				<action function="page">%tw_clear_destination%</action>
			</action>
		</page>

""" + twrp_page("main2", '\t\t\t<text style="text_m">\n\t\t\t\t<placement x="10" y="10"/>\n'
                         '\t\t\t\t<text>Team Win Recovery Project</text>\n\t\t\t</text>\n'
                + "".join(goto(t, "home" if i == 0 else None) for i, t in enumerate(TARGETS)))
    + "".join(twrp_page(t, goto("main", "home")) for t in TARGETS)
    + twrp_page("action_page", """			<action>
				<condition var1="tw_operation_state" var2="1"/>
				<actions>
					<action function="page">action_complete</action>
				</actions>
			</action>

			<action>
				<condition var1="tw_has_action2" var2="0"/>
				<actions>
					<action function="%tw_action%">%tw_action_param%</action>
				</actions>
			</action>
""")
    + twrp_page("action_complete", goto("main2", "home"))
    + twrp_page("reboot_system_routine", '\t\t\t<action>\n\t\t\t\t<action function="set">tw_action=reboot</action>\n'
                                         '\t\t\t</action>\n' + goto("rebootcheck"))
    + twrp_page("rebootcheck", goto("confirm_action"))
    + twrp_page("confirm_action", goto("action_page"))
    + """	</pages>
</recovery>
""")

SPLASH = """<?xml version="1.0"?>
<recovery>
	<details>
		<resolution width="1080" height="1920"/>
	</details>
	<resources>
		<image name="splashlogo" filename="splashlogo" retainaspect="1"/>
	</resources>
	<pages>
		<page name="splash">
			<image>
				<image resource="splashlogo"/>
				<placement x="540" y="456" placement="4"/>
			</image>
		</page>
	</pages>
</recovery>
"""


def read(p, mode="r"):
    with open(p, mode) as f:
        return f.read()


def write(p, s):
    with open(p, "w") as f:
        f.write(s)


def tiny_png():
    return ss.solid_png(4, 4, (255, 255, 255))


def cpio_entry(ino, name, mode, body=b""):
    return [[ino, mode, 0, 0, 1, 0, len(body), 0, 0, 0, 0, len(name) + 1, 0], name.encode(), body]


def fixture_files():
    return {
        "twres/ui.xml": UI.encode(), "twres/portrait.xml": PORTRAIT.encode(), "twres/splash.xml": SPLASH.encode(),
        "twres/fonts/RobotoCondensed-Regular.ttf": b"fake font", "twres/fonts/DroidSansMono.ttf": b"fake font",
        "twres/images/logo.png": tiny_png(), "twres/images/folder.png": tiny_png(),
        "twres/images/file.png": tiny_png(), "twres/images/splashlogo.png": tiny_png(),
    }


def make_image(path, files=None, recovery=b"\x7fELF TWRP 3.7.0_11-Experience-unofficial"):
    files = fixture_files() if files is None else files
    ents = [cpio_entry(300000, "init.rc", 0o100750, b"on init\n"),
            cpio_entry(300001, "system", 0o40755), cpio_entry(300002, "system/bin", 0o40755),
            cpio_entry(300003, "system/bin/recovery", 0o100755, recovery),
            cpio_entry(300004, "twres", 0o40755), cpio_entry(300005, "twres/fonts", 0o40755),
            cpio_entry(300006, "twres/images", 0o40755)]
    ino = 300007
    for n in sorted(files):
        ents.append(cpio_entry(ino, n, 0o100644, files[n]))
        ino += 1
    ents.append(cpio_entry(ino, "TRAILER!!!", 0o755))
    rd = gzip.compress(ss.write_cpio(ents), 9, mtime=0)
    hdr = bootimg.HDR.pack(b"ANDROID!", 0, 0x10008000, 0, 0x11000000, 0, 0, 0x10000100, 2048, 0, 0,
                           b"", b"buildvariant=eng", b"", b"")
    base = hdr + b"\0" * (2048 - len(hdr))
    img = bootimg.build(base, rd)
    with open(path, "wb") as f:
        f.write(img)
    return img


class PngAndFrames(unittest.TestCase):
    def test_png_roundtrip(self):
        rows = [bytes([10, 20, 30]) * 3, bytes([40, 50, 60]) * 3]
        data = ss.png(3, 2, rows)
        self.assertEqual(ss.png_size(data), (3, 2))
        idat = data[data.index(b"IDAT") + 4:data.index(b"IEND") - 8]
        raw = zlib.decompress(idat)
        self.assertEqual(raw, b"\0" + rows[0] + b"\0" + rows[1])
        self.assertEqual(data[25], 2)  # colour type RGB

    def test_frames_named_contiguously_for_twrp(self):
        files = ss.asset_files()
        frames = sorted(k for k in files if "stock_dots" in k)
        self.assertEqual(frames, ["twres/images/stock_dots%03d.png" % i for i in range(1, ss.FRAMES + 1)])
        self.assertTrue(30 <= ss.FRAMES <= 60)
        sizes = {ss.png_size(files[k]) for k in frames}
        self.assertEqual(sizes, {(ss.FRAME_SIZE, ss.FRAME_SIZE)})
        self.assertEqual(len({hashlib.sha256(files[k]).digest() for k in frames}), ss.FRAMES)

    def _pixels(self, data):
        w, h = ss.png_size(data)
        idat = data[data.index(b"IDAT") + 4:data.index(b"IEND") - 8]
        raw = zlib.decompress(idat)
        stride = w * 3 + 1
        return w, h, [raw[y * stride + 1:(y + 1) * stride] for y in range(h)]

    def test_frame_colours_and_loop(self):
        w, h, rows = self._pixels(ss.dots_frame(0))
        colours = set()
        for r in rows:
            for x in range(0, w * 3, 3):
                px = tuple(r[x:x + 3])
                if px != (0, 0, 0):
                    colours.add(px)
        for dot in ss.DOTS:
            self.assertIn(dot, colours)                      # solid dot centres in Google-style colours
        self.assertEqual(tuple(rows[0][:3]), (0, 0, 0))     # opaque black background
        # periodic: frame n equals frame 0, so looping is seamless
        self.assertEqual(ss.dots_frame(ss.FRAMES), ss.dots_frame(0))
        # top dot of frame 0 is blue
        cx = (ss.FRAME_SIZE - 1) / 2
        top = [tuple(rows[y][int(cx) * 3:int(cx) * 3 + 3]) for y in range(h // 2)]
        self.assertIn(ss.DOTS[0], top)


class Cpio(unittest.TestCase):
    def test_roundtrip_and_add(self):
        ents = [cpio_entry(5, "twres", 0o40755), cpio_entry(6, "twres/images", 0o40755),
                cpio_entry(7, "twres/images/a.png", 0o100644, b"A"), cpio_entry(8, "twres/ui.xml", 0o100644, b"<x/>"),
                cpio_entry(9, "TRAILER!!!", 0o755)]
        data = ss.write_cpio(ents)
        back = ss.parse_cpio(data)
        self.assertEqual([e[1] for e in back], [e[1] for e in ents])
        ss.add_files(back, {"twres/images/b.png": b"BB", "twres/images/c.png": b"C"})
        again = ss.parse_cpio(ss.write_cpio(back))
        names = [e[1] for e in again]
        self.assertEqual(names[:5], [b"twres", b"twres/images", b"twres/images/a.png",
                                     b"twres/images/b.png", b"twres/images/c.png"])
        self.assertEqual(names[-1], b"TRAILER!!!")
        new = [e for e in again if e[1] in (b"twres/images/b.png", b"twres/images/c.png")]
        for e in new:
            self.assertEqual(e[0][1], 0o100644)
            self.assertEqual((e[0][2], e[0][3], e[0][4]), (0, 0, 1))
        self.assertEqual(len({e[0][0] for e in again}), len(again))
        with self.assertRaises(SystemExit):
            ss.add_files(again, {"twres/images/a.png": b"x"})


class Transform(unittest.TestCase):
    def test_theme_transform(self):
        ui, portrait, splash = ss.transform_theme(UI, PORTRAIT, SPLASH)
        self.assertIn('<page name="twrp_main">', portrait)
        self.assertEqual(portrait.count('<page name="main2">'), 1)
        self.assertIn('<template name="stock_header">', ui)
        self.assertIn('<animation name="stock_dots" filename="stock_dots" retainaspect="1"/>', ui)
        self.assertNotIn("splashlogo", splash)
        self.assertIn('var2="openrecoveryscript"', portrait)
        with self.assertRaises(SystemExit):     # never applied twice
            ss.transform_theme(ui, portrait, splash)

    def test_missing_anchor_is_an_error(self):
        with self.assertRaises(SystemExit):
            ss.transform_theme(UI, PORTRAIT.replace('<page name="action_page">', '<page name="other">'), SPLASH)
        bad = PORTRAIT.replace('<condition var1="tw_operation_state" var2="1"/>', '<condition var1="x" var2="1"/>')
        with self.assertRaises(SystemExit):
            ss.transform_theme(UI, bad, SPLASH)


class BuildAndValidate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.src = os.path.join(self.tmp, "in.img")
        self.dst = os.path.join(self.tmp, "out.img")
        make_image(self.src)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_build_changes_only_theme(self):
        rep = ss.build(self.src, self.dst, os.path.join(self.tmp, "r.json"))
        self.assertEqual(ss.compare_images(self.src, self.dst), [])
        self.assertEqual(len(rep["added"]), ss.FRAMES + 3)
        self.assertTrue(rep["warnings"])           # synthetic input is not the pinned release image
        _o, h1, _r, e1 = ss.read_image(self.src)
        _n, h2, _r2, e2 = ss.read_image(self.dst)
        a, b = {e[1]: e for e in e1}, {e[1]: e for e in e2}
        for n in (b"init.rc", b"system/bin/recovery", b"twres/images/logo.png", b"twres/fonts/DroidSansMono.ttf"):
            self.assertEqual(a[n], b[n])
        self.assertEqual(h1["page"], h2["page"])
        # deterministic
        dst2 = os.path.join(self.tmp, "out2.img")
        ss.build(self.src, dst2)
        self.assertEqual(read(self.dst, "rb"), read(dst2, "rb"))

    def test_partition_size_enforced(self):
        old = ss.RECOVERY_RAMDISK_BYTES
        try:
            ss.RECOVERY_RAMDISK_BYTES = 4096
            with self.assertRaises(SystemExit):
                ss.build(self.src, self.dst)
        finally:
            ss.RECOVERY_RAMDISK_BYTES = old

    def test_rejects_other_twrp_version(self):
        make_image(self.src, recovery=b"\x7fELF TWRP 3.6.2_9-0")
        with self.assertRaises(SystemExit):
            ss.build(self.src, self.dst)

    def test_validator_passes_on_built_theme(self):
        ss.build(self.src, self.dst)
        theme, rep = tv.run(self.dst, self.src)
        self.assertEqual(theme.errors, [])
        self.assertEqual(sorted(rep["pages_changed"]), ["action_page", "main2"])
        self.assertIn("twrp_main", rep["pages_added"])
        self.assertTrue(any("main list rows" in n for n in theme.notes))
        self.assertTrue(any("none lost" in n for n in theme.notes))

    def _theme_dir(self, mutate):
        ss.build(self.src, self.dst, twres_out=os.path.join(self.tmp, "t"))
        d = os.path.join(self.tmp, "t")
        mutate(os.path.join(d, "twres"))
        return d

    def test_validator_catches_frame_gap(self):
        d = self._theme_dir(lambda t: os.remove(os.path.join(t, "images", "stock_dots010.png")))
        theme, _ = tv.run(d, self.src)
        self.assertTrue(any("gap" in e for e in theme.errors), theme.errors)

    def test_validator_catches_missing_page_and_image(self):
        def mutate(t):
            p = os.path.join(t, "portrait.xml")
            s = read(p).replace('<action function="page">stock_about</action>',
                                       '<action function="page">stock_nowhere</action>')
            s = s.replace('<icon selected="stock_pad"', '<icon selected="stock_missing"')
            write(p, s)
        theme, _ = tv.run(self._theme_dir(mutate), self.src)
        self.assertTrue(any("stock_nowhere" in e for e in theme.errors), theme.errors)
        self.assertTrue(any("stock_missing" in e for e in theme.errors), theme.errors)

    def test_validator_catches_changed_original_page_and_wipe_data(self):
        def mutate(t):
            p = os.path.join(t, "portrait.xml")
            s = read(p).replace('<page name="wipe">\n\t\t\t<template name="page"/>\n',
                                       '<page name="wipe">\n\t\t\t<template name="page"/>\n'
                                       '\t\t\t<background color="#FF0000"/>\n')
            s = s.replace('<action function="wipe">DATAMEDIA</action>', '<action function="wipe">data</action>')
            write(p, s)
        theme, _ = tv.run(self._theme_dir(mutate), self.src)
        self.assertTrue(any("page wipe changed" in e for e in theme.errors), theme.errors)
        self.assertTrue(any("wipe data" in e for e in theme.errors), theme.errors)

    def test_confirm_yes_rows_clear_of_opening_pages(self):
        ss.build(self.src, self.dst)
        theme, _ = tv.run(self.dst, self.src)
        for page in ("stock_reset_confirm", "stock_sdcard_confirm"):
            self.assertTrue(any(n.startswith(page + ": 'Yes' row at y") for n in theme.notes), theme.notes)

    def test_validator_catches_yes_under_a_row_of_the_opening_page(self):
        # A double tap on "Factory data reset" must not land on "Yes - erase all data".
        def mutate(t):
            p = os.path.join(t, "portrait.xml")
            s = read(p)
            i = s.index('<page name="stock_reset_confirm">')
            j = s.index('<listitem name="Yes - erase all data">', i)
            k = s.rindex('<placement x="0" y="%d"' % ss.CONFIRM_YES_Y, i, j)
            s = s[:k] + '<placement x="0" y="700"' + s[k + len('<placement x="0" y="%d"' % ss.CONFIRM_YES_Y):]
            write(p, s)
        theme, _ = tv.run(self._theme_dir(mutate), self.src)
        self.assertTrue(any("stock_reset_confirm: 'Yes' row at y 700 lies under" in e for e in theme.errors),
                        theme.errors)

    def test_reboot_system_sets_the_reboot_target(self):
        # rebootcheck reboots to %tw_reboot_param% when an OS is installed.
        self.assertIn(("set", "tw_reboot_param=system"), ss.REBOOT_SYSTEM)
        self.assertLess(ss.REBOOT_SYSTEM.index(("set", "tw_reboot_param=system")),
                        ss.REBOOT_SYSTEM.index(("page", "reboot_system_routine")))

    def test_wrapper_script(self):
        r = subprocess.run(["bash", os.path.join(TWRP, "make-stock-style.sh"), self.src, self.dst],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertTrue(os.path.exists(self.dst))
        r = subprocess.run(["bash", os.path.join(TWRP, "make-stock-style.sh"), self.src, self.dst],
                           capture_output=True, text=True, env=dict(os.environ, STOCK_STYLE_STRICT="1"))
        self.assertNotEqual(r.returncode, 0)


@unittest.skipUnless(os.environ.get("STOCK_STYLE_IMG"), "set STOCK_STYLE_IMG to the released ExperienceTWRP-jkm-lx2.img")
class RealImage(unittest.TestCase):
    def test_real_image(self):
        src = os.environ["STOCK_STYLE_IMG"]
        with tempfile.TemporaryDirectory() as tmp:
            dst = os.path.join(tmp, "stock.img")
            rep = ss.build(src, dst)
            self.assertEqual(ss.compare_images(src, dst), [])
            self.assertLessEqual(rep["output_bytes"], ss.RECOVERY_RAMDISK_BYTES)
            theme, d = tv.run(dst, src)
            self.assertEqual(theme.errors, [])
            self.assertEqual(d["pages_removed"], [])
            try:
                import PIL  # noqa: F401
            except ImportError:
                return
            pv = load("stock_style_preview")
            r = pv.Renderer(tv.load_twres(dst))
            im = r.render("main2")
            self.assertEqual(im.size, (1080, 2340))


if __name__ == "__main__":
    unittest.main()

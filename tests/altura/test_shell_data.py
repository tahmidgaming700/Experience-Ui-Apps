"""Checks for the shipped Altura OS shell data and branding: labwc configuration, desktop entries,
deps.txt, the install layout of 'make install', shell scripts, branding files and wallpapers, plus
content rules (no other companies' names or artwork, no forbidden words).

  python3 -m unittest discover -s tests/altura -p 'test_shell*.py' -v
"""
import json
import os
import py_compile
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SHELL = os.path.join(REPO, "altura", "shell")
BRANDING = os.path.join(REPO, "altura", "branding")
DATA = os.path.join(SHELL, "data")
sys.path.insert(0, os.path.join(SHELL, "src"))

from altura_shell import desktopentries  # noqa: E402

# Actions documented in labwc-actions(5) for labwc 0.8.3 (the version in Debian 13).
LABWC_ACTIONS = {
    "Close", "Kill", "Execute", "Exit", "Focus", "Unfocus", "Raise", "Lower", "Iconify", "Move", "MoveToEdge",
    "Resize", "ResizeRelative", "GrowToEdge", "ShrinkToEdge", "MoveTo", "ResizeTo", "MoveToCursor", "MoveRelative",
    "ToggleSnapToEdge", "SnapToEdge", "ToggleSnapToRegion", "SnapToRegion", "UnSnap", "NextWindow",
    "PreviousWindow", "Reconfigure", "ShowMenu", "SetDecorations", "ToggleDecorations", "ToggleFullscreen",
    "ToggleMaximize", "Maximize", "UnMaximize", "ToggleAlwaysOnTop", "ToggleAlwaysOnBottom", "ToggleOmnipresent",
    "ToggleKeybinds", "ToggleTearing", "FocusOutput", "MoveToOutput", "FitToOutput", "GoToDesktop",
    "SendToDesktop", "VirtualOutputAdd", "VirtualOutputRemove", "AutoPlace", "Shade", "Unshade", "ToggleShade",
    "WarpCursor", "EnableTabletMouseEmulation", "DisableTabletMouseEmulation", "ToggleTabletMouseEmulation",
    "ToggleMagnify", "ZoomIn", "ZoomOut", "If", "ForEach", "None",
}
# themerc keys documented in labwc-theme(5) for labwc 0.8.3 that this theme may use.
LABWC_THEME_KEYS = {
    "border.width", "window.titlebar.padding.width", "window.titlebar.padding.height",
    "window.active.border.color", "window.inactive.border.color", "window.active.indicator.toggled-keybind.color",
    "window.active.title.bg.color", "window.inactive.title.bg.color", "window.active.label.text.color",
    "window.inactive.label.text.color", "window.label.text.justify", "window.button.width", "window.button.height",
    "window.button.spacing", "window.button.hover.bg.corner-radius", "window.active.button.unpressed.image.color",
    "window.inactive.button.unpressed.image.color", "window.active.shadow.size", "window.inactive.shadow.size",
    "window.active.shadow.color", "window.inactive.shadow.color", "menu.overlap.x", "menu.overlap.y",
    "menu.width.min", "menu.width.max", "menu.border.width", "menu.border.color", "menu.items.padding.x",
    "menu.items.padding.y", "menu.items.bg.color", "menu.items.text.color", "menu.items.active.bg.color",
    "menu.items.active.text.color", "menu.separator.width", "menu.separator.padding.width",
    "menu.separator.padding.height", "menu.separator.color", "menu.title.bg.color", "menu.title.text.justify",
    "menu.title.text.color", "osd.bg.color", "osd.border.color", "osd.border.width", "osd.label.text.color",
    "osd.window-switcher.width", "osd.window-switcher.padding", "osd.window-switcher.item.padding.x",
    "osd.window-switcher.item.padding.y", "osd.window-switcher.item.active.border.width",
    "osd.window-switcher.preview.border.width", "osd.window-switcher.preview.border.color",
    "snapping.overlay.region.bg.enabled", "snapping.overlay.edge.bg.enabled",
    "snapping.overlay.region.border.enabled", "snapping.overlay.edge.border.enabled",
    "snapping.overlay.region.bg.color", "snapping.overlay.edge.bg.color", "snapping.overlay.region.border.width",
    "snapping.overlay.edge.border.width", "snapping.overlay.region.border.color",
    "snapping.overlay.edge.border.color",
}
OUR_BINS = sorted(os.listdir(os.path.join(SHELL, "bin")))
# Programs the configuration may run that come from deps.txt packages (or the base system).
DEP_PROGRAMS = {"foot", "grim", "slurp", "wpctl", "brightnessctl", "sh", "swaylock", "lxpolkit", "swayidle",
                "labwc", "nautilus", "xdg-open"}


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def own_files():
    roots = [SHELL, BRANDING]
    for root in roots:
        for dirpath, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for f in files:
                yield os.path.join(dirpath, f)
    for f in sorted(os.listdir(HERE)):
        if f.startswith("test_shell") and f.endswith(".py"):
            yield os.path.join(HERE, f)


class LabwcConfigTests(unittest.TestCase):
    def setUp(self):
        self.rc = ET.parse(os.path.join(DATA, "labwc", "rc.xml")).getroot()

    def binds(self):
        return {kb.get("key"): kb for kb in self.rc.iter("keybind")}

    def test_super_alone_toggles_start_on_release(self):
        for key in ("Super_L", "Super_R"):
            kb = self.binds()[key]
            self.assertEqual(kb.get("onRelease"), "yes")
            act = kb.find("action")
            self.assertEqual((act.get("name"), act.get("command")), ("Execute", "altura-shellctl toggle-start"))

    def test_required_bindings(self):
        b = self.binds()
        cmd = lambda k: b[k].find("action").get("command")  # noqa: E731
        name = lambda k: b[k].find("action").get("name")  # noqa: E731
        self.assertEqual(cmd("W-e"), "altura-open-files")
        self.assertEqual(cmd("W-d"), "altura-shellctl show-desktop")
        self.assertEqual(name("A-Tab"), "NextWindow")
        self.assertEqual((name("W-Left"), b["W-Left"].find("action").get("direction")), ("SnapToEdge", "left"))
        self.assertEqual((name("W-Right"), b["W-Right"].find("action").get("direction")), ("SnapToEdge", "right"))
        self.assertEqual(name("W-Up"), "Maximize")
        self.assertEqual(cmd("W-l"), "altura-shellctl power lock")

    def test_theme_and_actions_valid(self):
        theme = self.rc.find("theme")
        self.assertEqual(theme.findtext("name"), "Altura")
        self.assertTrue(os.path.isfile(os.path.join(DATA, "theme", "Altura", "labwc", "themerc")))
        menu = ET.parse(os.path.join(DATA, "labwc", "menu.xml")).getroot()
        for root in (self.rc, menu):
            for act in root.iter("action"):
                self.assertIn(act.get("name"), LABWC_ACTIONS)
                if act.get("name") == "Execute":
                    prog = act.get("command").split()[0]
                    self.assertTrue(prog in OUR_BINS or prog in DEP_PROGRAMS, prog)
        for field in self.rc.iter("field"):
            self.assertIn(field.get("content"), {"type", "identifier", "trimmed_identifier", "desktop_entry_name",
                                                 "title", "workspace", "state", "type_short", "output", "custom"})

    def test_themerc_keys(self):
        for line in read(os.path.join(DATA, "theme", "Altura", "labwc", "themerc")).splitlines():
            if line.strip() and not line.startswith("#"):
                key, sep, value = line.partition(":")
                self.assertEqual(sep, ":", line)
                self.assertIn(key.strip(), LABWC_THEME_KEYS)
                self.assertTrue(value.strip())

    def test_environment_and_autostart(self):
        env = {}
        for line in read(os.path.join(DATA, "labwc", "environment")).splitlines():
            if line and not line.startswith("#"):
                k, sep, v = line.partition("=")
                self.assertEqual(sep, "=")
                self.assertRegex(k, r"^[A-Z_][A-Z0-9_]*$")
                env[k] = v
        self.assertTrue(env["XDG_CURRENT_DESKTOP"].startswith("Altura:"))
        self.assertIn("altura-session-start", read(os.path.join(DATA, "labwc", "autostart")))
        # the keyboard layout comes from /etc/default/keyboard (bin/altura-session), never a fixed default
        self.assertFalse([k for k in env if k.startswith("XKB_")], env)

    def test_session_takes_keyboard_layout_from_system_setting(self):
        session = os.path.join(SHELL, "bin", "altura-session")
        with tempfile.TemporaryDirectory() as tmp:
            kbd = os.path.join(tmp, "keyboard")

            def run(text, **extra):
                with open(kbd, "w") as f:
                    f.write(text)
                env = {k: v for k, v in os.environ.items() if not k.startswith("XKB_")}
                env.update(ALTURA_KEYBOARD_FILE=kbd, ALTURA_SESSION_PRINT_ENV="1", **extra)
                out = subprocess.run(["sh", session], env=env, capture_output=True, text=True, check=True).stdout
                return dict(line.split("=", 1) for line in out.splitlines())
            self.assertEqual(run('XKBMODEL="pc105"\nXKBLAYOUT="de"\nXKBVARIANT="nodeadkeys"\nXKBOPTIONS=""\n'),
                             {"XKB_DEFAULT_MODEL": "pc105", "XKB_DEFAULT_LAYOUT": "de",
                              "XKB_DEFAULT_VARIANT": "nodeadkeys"})
            self.assertEqual(run("# comment\nXKBLAYOUT=fr,us\nXKBOPTIONS='grp:alt_shift_toggle'\n"),
                             {"XKB_DEFAULT_LAYOUT": "fr,us", "XKB_DEFAULT_OPTIONS": "grp:alt_shift_toggle"})
            # a layout chosen by the caller wins
            self.assertEqual(run('XKBLAYOUT="de"\n', XKB_DEFAULT_LAYOUT="gb")["XKB_DEFAULT_LAYOUT"], "gb")
            os.unlink(kbd)
            env = dict(os.environ, ALTURA_KEYBOARD_FILE=kbd, ALTURA_SESSION_PRINT_ENV="1")
            env = {k: v for k, v in env.items() if not k.startswith("XKB_")}
            r = subprocess.run(["sh", session], env=env, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_no_window_rules_for_libadwaita_settings(self):
        # a server-side title bar on the libadwaita Settings window would give it two title bars
        self.assertEqual([r.attrib for r in self.rc.iter("windowRule")
                          if "settings" in (r.get("identifier") or "").lower()], [])


class DesktopFileTests(unittest.TestCase):
    def entries(self):
        d = os.path.join(DATA, "applications")
        return {f: desktopentries.parse_desktop_file(os.path.join(d, f), f, []) for f in sorted(os.listdir(d))}

    def test_entries(self):
        ents = self.entries()
        self.assertEqual(sorted(ents), ["altura-install-android-app.desktop", "altura-run-windows-app.desktop",
                                        "altura-settings.desktop"])
        for did, e in ents.items():
            self.assertIsNotNone(e, did)
            self.assertEqual(e.type, "Application")
            self.assertIn(e.exec_name, OUR_BINS)
        self.assertIn("application/vnd.android.package-archive", ents["altura-install-android-app.desktop"].mime_types)
        self.assertIn("application/x-ms-dos-executable", ents["altura-run-windows-app.desktop"].mime_types)
        self.assertIn("application/x-msi", ents["altura-run-windows-app.desktop"].mime_types)
        # Office documents (.doc/.xls/.ppt/.msg) are subclasses of x-ole-storage: Wine must not claim them
        self.assertNotIn("application/x-ole-storage", ents["altura-run-windows-app.desktop"].mime_types)
        self.assertEqual(ents["altura-settings.desktop"].startup_wm_class, "os.altura.Settings")

    def test_mimeapps_points_at_real_entries(self):
        ids = set(self.entries()) | {"org.gnome.Nautilus.desktop"}
        for line in read(os.path.join(DATA, "xdg", "altura-mimeapps.list")).splitlines():
            if "=" in line and not line.startswith("#"):
                self.assertIn(line.split("=", 1)[1].rstrip(";"), ids)

    @unittest.skipUnless(shutil.which("desktop-file-validate"), "desktop-file-validate not installed")
    def test_desktop_file_validate(self):
        files = [os.path.join(DATA, "applications", f) for f in os.listdir(os.path.join(DATA, "applications"))]
        # (the wayland-sessions file is not validated: display managers use its DesktopNames key, which
        # desktop-file-validate does not know)
        for f in files:
            p = subprocess.run(["desktop-file-validate", f], capture_output=True, text=True)
            errors = [ln for ln in p.stdout.splitlines() if "error:" in ln]
            self.assertEqual(errors, [], f)


class DepsTests(unittest.TestCase):
    def test_names(self):
        names = []
        for line in read(os.path.join(SHELL, "deps.txt")).splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                self.assertRegex(line, r"^[a-z0-9][a-z0-9+.-]+$")
                names.append(line)
        self.assertEqual(len(names), len(set(names)), "duplicates in deps.txt")
        for must in ("labwc", "python3-gi", "gir1.2-gtk-4.0", "gir1.2-gtk4layershell-1.0", "python3-pywayland",
                     "swaybg", "wvkbd", "wlr-randr", "grim", "network-manager", "wireplumber", "brightnessctl",
                     "gir1.2-adw-1", "swaylock", "wine", "flatpak", "pkexec"):
            self.assertIn(must, names)
        self.assertNotIn("waydroid", names)  # not in Debian: the pipeline adds it from the Waydroid repository


class ScriptsAndModulesTests(unittest.TestCase):
    def test_shell_scripts_parse(self):
        for f in OUR_BINS + ["../tools/headless-screenshots.sh"]:
            path = os.path.join(SHELL, "bin", f)
            self.assertTrue(read(path).startswith("#!/bin/sh"), f)
            subprocess.run(["sh", "-n", path], check=True)
            if not f.startswith(".."):
                self.assertTrue(os.access(path, os.X_OK), f)

    def test_all_python_compiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(SHELL, "src")
            for dirpath, _dirs, files in os.walk(src):
                for f in files:
                    if f.endswith(".py"):
                        py_compile.compile(os.path.join(dirpath, f), cfile=os.path.join(tmp, "x.pyc"), doraise=True)
            for f in ("make_branding.py",):
                py_compile.compile(os.path.join(BRANDING, f), cfile=os.path.join(tmp, "x.pyc"), doraise=True)
            py_compile.compile(os.path.join(SHELL, "tools", "make_wallpapers.py"), cfile=os.path.join(tmp, "x.pyc"),
                               doraise=True)

    def test_shellctl_help_without_gtk(self):
        env = dict(os.environ, ALTURA_SHELL_LIB=os.path.join(SHELL, "src"), ALTURA_PYTHON=sys.executable)
        p = subprocess.run([os.path.join(SHELL, "bin", "altura-shellctl"), "--version"], env=env,
                           capture_output=True, text=True, timeout=30)
        with open(os.path.join(REPO, "altura", "VERSION"), encoding="utf-8") as fh:
            version = fh.read().strip()
        self.assertEqual((p.returncode, p.stdout.strip()), (0, version))
        p = subprocess.run([os.path.join(SHELL, "bin", "altura-shellctl"), "power", "dance"], env=env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 2)


    def test_handler_commands_without_display(self):
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tempfile.gettempdir(),
               "ALTURA_SHELL_LIB": os.path.join(SHELL, "src"), "ALTURA_PYTHON": sys.executable}
        for prog, arg in (("altura-run-windows-app", "readme.txt"), ("altura-install-android-app", "x.exe")):
            p = subprocess.run([os.path.join(SHELL, "bin", prog), arg], env=env, capture_output=True, text=True,
                               timeout=30, stdin=subprocess.DEVNULL)
            self.assertEqual(p.returncode, 2, p.stderr)
            self.assertIn("ERROR", p.stderr)
            p = subprocess.run([os.path.join(SHELL, "bin", prog)], env=env, capture_output=True, text=True,
                               timeout=30, stdin=subprocess.DEVNULL)
            self.assertEqual(p.returncode, 2)
            self.assertIn("usage:", p.stderr)


@unittest.skipUnless(shutil.which("make") and shutil.which("install"), "make/install not available")
class InstallLayoutTests(unittest.TestCase):
    def test_make_install(self):
        with tempfile.TemporaryDirectory() as dest:
            subprocess.run(["make", "-s", "-C", SHELL, "install", f"DESTDIR={dest}"], check=True,
                           stdout=subprocess.DEVNULL)
            p = lambda *a: os.path.join(dest, *a)  # noqa: E731
            for b in ("altura-shell", "altura-settings", "altura-run-windows-app", "altura-install-android-app",
                      "altura-shellctl", "altura-session"):
                self.assertTrue(os.access(p("usr", "bin", b), os.X_OK), b)
            for f in ("usr/lib/altura-shell/altura_shell/app.py", "usr/lib/altura-shell/altura_shell/ui/panel.py",
                      "usr/lib/altura-shell/altura_shell/handlers/android_app.py",
                      "usr/share/applications/altura-settings.desktop",
                      "usr/share/applications/altura-run-windows-app.desktop",
                      "usr/share/applications/altura-install-android-app.desktop",
                      "usr/share/wayland-sessions/altura.desktop", "etc/xdg/labwc/rc.xml", "etc/xdg/labwc/autostart",
                      "etc/xdg/labwc/environment", "etc/xdg/labwc/menu.xml", "usr/share/themes/Altura/labwc/themerc",
                      "usr/share/altura/shell/defaults.json", "usr/share/altura/swaylock.conf",
                      "usr/share/altura/protocols/wlr-foreign-toplevel-management-unstable-v1.xml",
                      "usr/share/icons/hicolor/scalable/apps/altura.svg",
                      "usr/share/icons/hicolor/256x256/apps/altura.png",
                      "usr/share/xdg-desktop-portal/altura-portals.conf", "etc/xdg/altura-mimeapps.list",
                      "usr/share/glib-2.0/schemas/90_altura.gschema.override", "usr/share/doc/altura-shell/README.md"):
                self.assertTrue(os.path.isfile(p(f)), f)
            src_py = sorted(os.path.relpath(os.path.join(d, f), os.path.join(SHELL, "src"))
                            for d, _x, fs in os.walk(os.path.join(SHELL, "src")) for f in fs if f.endswith(".py"))
            inst_py = sorted(os.path.relpath(os.path.join(d, f), p("usr", "lib", "altura-shell"))
                             for d, _x, fs in os.walk(p("usr", "lib", "altura-shell")) for f in fs)
            self.assertEqual(src_py, inst_py)
            default_wp = p("usr", "share", "altura", "wallpapers", "altura-glass-dark.jpg")
            self.assertTrue(os.path.islink(default_wp) and os.path.isfile(default_wp))
            with open(p("usr", "share", "altura", "shell", "defaults.json"), encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["wallpaper"], "/usr/share/altura/wallpapers/altura-glass-dark.jpg")


def png_info(path):
    with open(path, "rb") as fh:
        head = fh.read(33)
    assert head[:8] == b"\x89PNG\r\n\x1a\n", path
    w, h, depth, ctype = struct.unpack(">IIBB", head[16:26])
    return w, h, depth, ctype


def jpeg_size(path):
    with open(path, "rb") as fh:
        data = fh.read()
    assert data[:2] == b"\xff\xd8"
    i = 2
    while i < len(data):
        marker, length = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        i += 2 + length
    raise AssertionError("no SOF")


class BrandingTests(unittest.TestCase):
    def test_files(self):
        expected = {"README.md", "make_branding.py", "palette.json", "altura-mark.svg", "altura-mark-64.png",
                    "altura-mark-128.png", "altura-mark-256.png", "altura-mark-512.png"}
        present = {f for f in os.listdir(BRANDING) if f != "__pycache__"}
        self.assertEqual(present, expected)
        for n in (64, 128, 256, 512):
            self.assertEqual(png_info(os.path.join(BRANDING, f"altura-mark-{n}.png")), (n, n, 8, 6))  # RGBA
        svg = ET.parse(os.path.join(BRANDING, "altura-mark.svg")).getroot()
        self.assertEqual(svg.get("viewBox"), "0 0 512 512")
        pal = json.loads(read(os.path.join(BRANDING, "palette.json")))
        self.assertEqual(pal["name"], "Altura OS")
        for v in pal["colors"].values():
            self.assertRegex(v, r"^#[0-9A-F]{6}$")
        self.assertIn(pal["accent_default"], pal["accents"])

    def test_generator_is_deterministic(self):
        try:
            import numpy
            import PIL
        except ImportError:
            self.skipTest("numpy/Pillow not installed")
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, os.path.join(BRANDING, "make_branding.py"), tmp], check=True)
            for f in ("altura-mark.svg", "palette.json"):
                self.assertEqual(read(os.path.join(tmp, f)), read(os.path.join(BRANDING, f)), f)
            same_libs = (PIL.__version__, numpy.__version__) == ("10.2.0", "1.26.4")
            for n in (64, 128, 256, 512):
                a, b = os.path.join(tmp, f"altura-mark-{n}.png"), os.path.join(BRANDING, f"altura-mark-{n}.png")
                if same_libs:
                    with open(a, "rb") as fa, open(b, "rb") as fb:
                        self.assertEqual(fa.read(), fb.read(), n)
                else:
                    self.assertEqual(png_info(a), png_info(b))

    def test_wallpapers(self):
        wp = os.path.join(DATA, "wallpapers")
        files = sorted(os.listdir(wp))
        self.assertEqual(len(files), 9)
        for f in files:
            m = re.fullmatch(r"altura-glass-(dark|dusk|light)-(\d+)x(\d+)\.jpg", f)
            self.assertIsNotNone(m, f)
            self.assertEqual(jpeg_size(os.path.join(wp, f)), (int(m.group(2)), int(m.group(3))))


class ContentRulesTests(unittest.TestCase):
    FORBIDDEN_WORDS = [re.compile("mac" + r"\s?" + "os", re.I)]
    # PC makers and platform companies: their names may only appear as runtime data (DMI) or in tests as
    # fake vendor strings, never in shipped files. MIME type names are technical identifiers and allowed.
    MAKERS = re.compile(r"\b(acer|asus|dell|lenovo|huawei|samsung|toshiba|fujitsu|msi\s+computer|hewlett|"
                        r"apple|google|microsoft)\b", re.I)
    ALLOWED_MAKER_CONTEXT = ("application/vnd.microsoft.portable-executable",)

    def test_no_forbidden_words(self):
        for path in own_files():
            if path.endswith((".png", ".jpg")):
                continue
            text = read(path)
            for rx in self.FORBIDDEN_WORDS:
                self.assertIsNone(rx.search(text), path)
            self.assertNotRegex(text, r"[A-Za-z0-9._%+-]+@(?!example\.)[A-Za-z0-9.-]+\.[a-z]{2,}", path)

    def test_no_maker_names_in_shipped_files(self):
        for path in own_files():
            if path.endswith((".png", ".jpg")) or os.path.basename(path).startswith("test_shell"):
                continue
            text = read(path)
            for ok in self.ALLOWED_MAKER_CONTEXT:
                text = text.replace(ok, "")
            if path.endswith(".xml") and "protocols" in path:
                continue  # upstream protocol text
            self.assertIsNone(self.MAKERS.search(text), f"{path}: {self.MAKERS.search(text)}")

    def test_only_generated_images(self):
        images = sorted(os.path.relpath(p, REPO) for p in own_files()
                        if p.lower().endswith((".png", ".jpg", ".jpeg", ".svg", ".gif", ".webp", ".bmp")))
        allowed = re.compile(r"^altura/(branding/altura-mark(-\d+\.png|\.svg)|"
                             r"shell/data/wallpapers/altura-glass-(dark|dusk|light)-\d+x\d+\.jpg)$")
        for img in images:
            self.assertRegex(img, allowed)


if __name__ == "__main__":
    unittest.main()

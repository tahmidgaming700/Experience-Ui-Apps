"""Unit tests for the altura-shell phone layout logic: layout resolution, boot targets, the pactl audio
backend, the LED-class backlight fallback, the banner file and the compositor name. No GTK, no display.

  python3 -m unittest discover -s tests/altura -p 'test_shell*.py' -v
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SHELL = os.path.join(REPO, "altura", "shell")
SRC = os.path.join(SHELL, "src", "altura_shell")
sys.path.insert(0, os.path.join(SHELL, "src"))

from altura_shell import boottargets, config, controls, layout, theme  # noqa: E402


def put(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class LayoutResolution(unittest.TestCase):
    def test_priority_cli_env_config(self):
        self.assertEqual(layout.resolve(None, {}, {}), "desktop")
        self.assertEqual(layout.resolve(None, {}, {"layout": "auto"}), "desktop")
        self.assertEqual(layout.resolve(None, {}, {"layout": "phone"}), "phone")
        self.assertEqual(layout.resolve(None, {"ALTURA_SHELL_LAYOUT": "phone"}, {"layout": "desktop"}), "phone")
        self.assertEqual(layout.resolve(None, {"ALTURA_SHELL_LAYOUT": "desktop"}, {"layout": "phone"}), "desktop")
        self.assertEqual(layout.resolve("desktop", {"ALTURA_SHELL_LAYOUT": "phone"}, {"layout": "phone"}),
                         "desktop")
        self.assertEqual(layout.resolve("phone", {"ALTURA_SHELL_LAYOUT": "desktop"}, {}), "phone")

    def test_invalid_values_are_ignored(self):
        self.assertEqual(layout.resolve(None, {"ALTURA_SHELL_LAYOUT": "tablet"}, {"layout": "phone"}), "phone")
        self.assertEqual(layout.resolve(None, {"ALTURA_SHELL_LAYOUT": ""}, {"layout": "bogus"}), "desktop")
        self.assertEqual(layout.resolve(None, {"ALTURA_SHELL_LAYOUT": " Phone "}, {}), "phone")

    def test_command_line(self):
        self.assertEqual(layout.parse_args([]), (None, []))
        self.assertEqual(layout.parse_args(["--layout=phone"]), ("phone", []))
        self.assertEqual(layout.parse_args(["--layout", "desktop", "x"]), ("desktop", ["x"]))
        self.assertEqual(layout.parse_args(["--other", "--layout=phone"]), ("phone", ["--other"]))
        for bad in (["--layout"], ["--layout=tablet"], ["--layout", "auto"]):
            with self.assertRaises(layout.UsageError):
                layout.parse_args(bad)

    def test_config_keys(self):
        self.assertEqual(config.BUILTIN["layout"], "auto")
        self.assertEqual(config.BUILTIN["osk"], "auto")
        merged = config.merge(config.BUILTIN, {"layout": "phone", "osk": "wvkbd"})
        self.assertEqual((merged["layout"], merged["osk"]), ("phone", "wvkbd"))
        merged = config.merge(config.BUILTIN, {"layout": "tv", "osk": "other"})
        self.assertEqual((merged["layout"], merged["osk"]), ("auto", "auto"))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "shell.json")
            put(path, json.dumps({"layout": "phone"}))
            cfg = config.load([path])
            self.assertEqual(layout.resolve(None, {}, cfg), "phone")

    def test_unknown_layout_exits_2_without_display(self):
        # A "gi" that cannot be imported comes first on the path: the command line must be checked
        # before GTK is loaded, whatever python3-gi and typelibs the host has (and with no display).
        with tempfile.TemporaryDirectory() as block:
            os.mkdir(os.path.join(block, "gi"))
            put(os.path.join(block, "gi", "__init__.py"), "raise ImportError('gi blocked by the test')\n")
            env = dict(os.environ, ALTURA_SHELL_LIB=os.path.join(SHELL, "src"), ALTURA_PYTHON=sys.executable,
                       ALTURA_NO_PRELOAD="1", PYTHONPATH=block)
            env.pop("WAYLAND_DISPLAY", None)
            for args in (["--layout=tablet"], ["--layout"], ["x", "--layout", "auto"]):
                p = subprocess.run([os.path.join(SHELL, "bin", "altura-shell")] + args, env=env,
                                   capture_output=True, text=True, timeout=60)
                self.assertEqual(p.returncode, 2, p.stderr)
                self.assertIn("altura-shell: ", p.stderr)
                self.assertNotIn("Traceback", p.stderr)
            self.assertIn("unknown layout", p.stderr)
            # a valid layout gets past the check and reaches the GTK import (blocked here)
            p = subprocess.run([os.path.join(SHELL, "bin", "altura-shell"), "--layout=phone"], env=env,
                               capture_output=True, text=True, timeout=60)
            self.assertNotEqual(p.returncode, 2)
            self.assertIn("gi blocked by the test", p.stderr)

    def test_osk_choice(self):
        def which_of(*names):
            return lambda n: f"/usr/bin/{n}" if n in names else None
        self.assertEqual(layout.osk_choice("auto", which_of("squeekboard", "wvkbd-mobintl")), "squeekboard")
        self.assertEqual(layout.osk_choice("auto", which_of("wvkbd-mobintl")), "wvkbd")
        self.assertEqual(layout.osk_choice("wvkbd", which_of("squeekboard", "wvkbd-mobintl")), "wvkbd")
        self.assertEqual(layout.osk_choice("wvkbd", which_of("squeekboard")), "squeekboard")
        self.assertEqual(layout.osk_choice("squeekboard", which_of("wvkbd-mobintl")), "wvkbd")
        self.assertIsNone(layout.osk_choice("auto", which_of()))

    def test_layout_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"XDG_RUNTIME_DIR": tmp}
            path = layout.write_layout_marker("phone", env)
            self.assertEqual(read(path), "phone\n")
            layout.clear_layout_marker(env)
            self.assertFalse(os.path.exists(path))
        self.assertIsNone(layout.write_layout_marker("phone", {}))


class Banner(unittest.TestCase):
    def test_first_line_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "banner")
            self.assertIsNone(layout.read_banner(path))
            put(path, "")
            self.assertIsNone(layout.read_banner(path))
            put(path, "\n  \nA notice for the user.  \nsecond line\n")
            self.assertEqual(layout.read_banner(path), "A notice for the user.")
            put(path, "x" * 500)
            text = layout.read_banner(path)
            self.assertLessEqual(len(text), layout.BANNER_MAX)
            self.assertTrue(text.endswith("\u2026"))
            put(path, "bell\x07 and\ttab\n")
            self.assertEqual(layout.read_banner(path), "bell andtab")

    def test_path_from_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "b")
            put(path, "hello\n")
            self.assertEqual(layout.read_banner(env={"ALTURA_BANNER_FILE": path}), "hello")
            self.assertEqual(layout.banner_path({}), "/run/altura/banner")


class CompositorName(unittest.TestCase):
    def test_sources(self):
        self.assertEqual(layout.compositor_name({"ALTURA_COMPOSITOR": "examplewm", "XDG_CURRENT_DESKTOP": "x"}), "examplewm")
        self.assertEqual(layout.compositor_name({"XDG_CURRENT_DESKTOP": "Altura:labwc:wlroots"}), "labwc")
        self.assertEqual(layout.compositor_name({"XDG_CURRENT_DESKTOP": "Phosh:GNOME"}), "Phosh")
        self.assertEqual(layout.compositor_name({"XDG_CURRENT_DESKTOP": "Altura"}), "an unknown compositor")
        self.assertEqual(layout.compositor_name({}), "an unknown compositor")

    def test_about_page_has_no_fixed_compositor(self):
        src = read(os.path.join(SRC, "ui", "settings_about.py"))
        self.assertNotIn("on labwc", src)
        self.assertIn("layout.compositor_name()", src)


class Switcher(unittest.TestCase):
    def test_items(self):
        class T:
            def __init__(self, uid, app_id, title, ready=True):
                self.uid, self.app_id, self.title, self.ready = uid, app_id, title, ready

        class E:
            name, icon = "Terminal", "utilities-terminal"
        tops = [T(3, "foot", "~"), T(1, "org.example.Calls", ""), T(2, "x", "pending", ready=False)]
        items = layout.switcher_items(tops, lambda a: E() if a == "foot" else None)
        self.assertEqual([i["toplevel"].uid for i in items], [1, 3])
        self.assertEqual(items[0]["name"], "org.example.Calls")
        self.assertEqual(items[0]["title"], "org.example.Calls")
        self.assertEqual(items[1]["icon"], "utilities-terminal")
        self.assertEqual(items[1]["title"], "~")


class BootTargets(unittest.TestCase):
    GOOD = {"id": "other-system", "label": "Restart into the other system",
            "command": ["/usr/libexec/example/switch", "other"], "confirm": "Restart now?"}

    def test_parse_good(self):
        t = boottargets.parse(json.dumps(self.GOOD), "x.json")
        self.assertEqual((t.id, t.label, t.command, t.confirm), (
            "other-system", "Restart into the other system", ["/usr/libexec/example/switch", "other"],
            "Restart now?"))
        self.assertEqual(t.confirm_text(), "Restart now?")
        t2 = boottargets.validate(dict(self.GOOD, confirm=""))
        self.assertEqual(t2.confirm_text(), "Restart into the other system?")
        t3 = boottargets.validate({k: v for k, v in self.GOOD.items() if k != "confirm"})
        self.assertEqual(t3.confirm, "")

    def test_parse_rejects(self):
        bad = [
            "[1, 2]", "{", json.dumps(dict(self.GOOD, id="Bad Id")), json.dumps(dict(self.GOOD, id="")),
            json.dumps(dict(self.GOOD, label="")), json.dumps(dict(self.GOOD, label="a\nb")),
            json.dumps(dict(self.GOOD, label="x" * 81)),
            json.dumps(dict(self.GOOD, command="/usr/bin/true")), json.dumps(dict(self.GOOD, command=[])),
            json.dumps(dict(self.GOOD, command=["true"])), json.dumps(dict(self.GOOD, command=["bin/x"])),
            json.dumps(dict(self.GOOD, command=["/usr/bin/x", 3])),
            json.dumps(dict(self.GOOD, command=["/usr/bin/x", "a\u0000b"])),
            json.dumps(dict(self.GOOD, confirm=5)),
            json.dumps(dict(self.GOOD, id="recovery")),
            json.dumps(dict(self.GOOD, label="Restart into Recovery")),
        ]
        for text in bad:
            with self.assertRaises(ValueError, msg=text):
                boottargets.parse(text)
        with self.assertRaisesRegex(ValueError, "absolute"):
            boottargets.validate(dict(self.GOOD, command=["switch"]))

    def test_load_directory(self):
        with tempfile.TemporaryDirectory() as d:
            put(os.path.join(d, "20-b.json"), json.dumps(dict(self.GOOD, id="b", label="B")))
            put(os.path.join(d, "10-a.json"), json.dumps(dict(self.GOOD, id="a", label="A")))
            put(os.path.join(d, "30-dup.json"), json.dumps(dict(self.GOOD, id="a", label="A again")))
            put(os.path.join(d, "40-bad.json"), json.dumps(dict(self.GOOD, command=["relative"])))
            put(os.path.join(d, "50-broken.json"), "{not json")
            put(os.path.join(d, "README"), "ignored")
            os.mkdir(os.path.join(d, "60-dir.json"))
            targets, errors = boottargets.load(d)
            self.assertEqual([t.id for t in targets], ["a", "b"])
            self.assertEqual(sorted(os.path.basename(p) for p, _r in errors),
                             ["30-dup.json", "40-bad.json", "50-broken.json"])
        self.assertEqual(boottargets.load("/nonexistent/boot-targets.d"), ([], []))

    def test_run_without_shell(self):
        calls = []

        class R:
            def __init__(self, rc, err):
                self.returncode, self.stderr = rc, err

        def runner(argv, **kw):
            calls.append((argv, kw))
            return R(3, "starting\nkernel partition check failed: unknown kernel\n\n")
        t = boottargets.validate(self.GOOD)
        rc, line = boottargets.run(t, runner)
        self.assertEqual((rc, line), (3, "kernel partition check failed: unknown kernel"))
        argv, kw = calls[0]
        self.assertEqual(argv, ["/usr/libexec/example/switch", "other"])
        self.assertFalse(kw.get("shell"))
        self.assertEqual(boottargets.run(t, lambda a, **k: R(0, "")), (0, ""))
        self.assertEqual(boottargets.run(t, lambda a, **k: R(1, ""))[1], "switch failed (exit status 1)")

        def missing(argv, **kw):
            raise FileNotFoundError(2, "No such file or directory")
        rc, line = boottargets.run(t, missing)
        self.assertEqual(rc, 127)
        self.assertIn("/usr/libexec/example/switch", line)

    def test_run_real_process(self):
        with tempfile.TemporaryDirectory() as d:
            script = os.path.join(d, "fail")
            put(script, "#!/bin/sh\necho 'first' >&2\necho \"last: $1\" >&2\nexit 4\n")
            os.chmod(script, 0o755)
            t = boottargets.validate({"id": "t", "label": "T", "command": [script, "a b; echo no"]})
            self.assertEqual(boottargets.run(t), (4, "last: a b; echo no"))

    def test_power_sheet_has_no_recovery_entry(self):
        src = read(os.path.join(SRC, "ui", "flyouts.py"))
        block = src[src.index("class PowerMenu"):src.index("class Toasts")]
        self.assertIn('("shutdown", "Power off"), ("restart", "Restart")', block)
        self.assertIn("boottargets.load", block)
        self.assertIn("boottargets.run", block)
        self.assertNotIn("recovery\"", block.lower())
        self.assertNotIn("shell=True", read(os.path.join(SRC, "boottargets.py")))


class PactlBackend(unittest.TestCase):
    VOL = ("Volume: front-left: 32768 /  50% / -18.06 dB,   front-right: 26214 /  40% / -23.88 dB\n"
           "        balance -0.20\n")
    LIST = """Sink #46
	State: SUSPENDED
	Name: alsa_output.platform-sound.HiFi__hw_0__sink
	Description: Built-in Audio Speaker
	Driver: PipeWire
	Mute: no
	Volume: front-left: 45875 /  70% / -9.29 dB,   front-right: 45875 /  70% / -9.29 dB
	        balance 0.00
	Base Volume: 65536 / 100% / 0.00 dB
	Properties:
		device.class = "sound"

Sink #47
	State: RUNNING
	Name: bluez_output.00_11_22.1
	Description: Headset
	Mute: yes
	Volume: mono: 19661 /  30% / -31.37 dB
"""
    SOURCES = """Source #48
	Name: alsa_output.platform-sound.HiFi__hw_0__sink.monitor
	Description: Monitor of Built-in Audio Speaker
	Mute: no
	Volume: front-left: 65536 / 100% / 0.00 dB
	Properties:
		device.class = "monitor"

Source #49
	Name: alsa_input.platform-sound.HiFi__hw_0__source
	Description: Built-in Audio Microphone
	Mute: no
	Volume: mono: 52429 /  80% / -5.81 dB
"""

    def test_backend_choice(self):
        def which_of(*names):
            return lambda n: f"/usr/bin/{n}" if n in names else None
        env = {"XDG_RUNTIME_DIR": "/run/user/1000"}
        self.assertEqual(controls.pipewire_socket(env), "/run/user/1000/pipewire-0")
        self.assertEqual(controls.pipewire_socket(dict(env, PIPEWIRE_REMOTE="/tmp/pw")), "/tmp/pw")
        self.assertEqual(controls.pipewire_socket({}), "")
        sock = lambda p: p == "/run/user/1000/pipewire-0"  # noqa: E731
        self.assertEqual(controls.audio_backend(which_of("wpctl", "pactl"), env, sock), "wpctl")
        self.assertEqual(controls.audio_backend(which_of("wpctl", "pactl"), env, lambda p: False), "pactl")
        self.assertEqual(controls.audio_backend(which_of("pactl"), env, sock), "pactl")
        self.assertIsNone(controls.audio_backend(which_of("wpctl"), env, lambda p: False))
        self.assertIsNone(controls.audio_backend(which_of(), env, sock))

    def test_commands(self):
        self.assertEqual(controls.pactl_get_volume(), ["pactl", "get-sink-volume", "@DEFAULT_SINK@"])
        self.assertEqual(controls.pactl_get_mute(), ["pactl", "get-sink-mute", "@DEFAULT_SINK@"])
        self.assertEqual(controls.pactl_set_volume(0.456), ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "46%"])
        self.assertEqual(controls.pactl_set_volume(7)[-1], "100%")
        self.assertEqual(controls.pactl_set_volume(-1)[-1], "0%")
        self.assertEqual(controls.pactl_toggle_mute(), ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"])
        self.assertEqual(controls.pactl_set_mute(True, "@DEFAULT_SOURCE@", "source"),
                         ["pactl", "set-source-mute", "@DEFAULT_SOURCE@", "1"])
        self.assertEqual(controls.pactl_set_default("x", "source"), ["pactl", "set-default-source", "x"])
        self.assertEqual(controls.pactl_list("sink"), ["pactl", "list", "sinks"])

    def test_parsers(self):
        self.assertEqual(controls.parse_pactl_volume(self.VOL), 0.45)
        self.assertEqual(controls.parse_pactl_volume("Volume: mono: 65536 / 100% / 0.00 dB"), 1.0)
        self.assertIsNone(controls.parse_pactl_volume("Connection failure: Connection refused"))
        self.assertIsNone(controls.parse_pactl_volume(""))
        self.assertTrue(controls.parse_pactl_mute("Mute: yes\n"))
        self.assertFalse(controls.parse_pactl_mute("Mute: no\n"))
        self.assertIsNone(controls.parse_pactl_mute("garbage"))
        self.assertEqual(controls.parse_volume("pactl", self.VOL + "\nMute: yes\n"), (0.45, True))
        self.assertEqual(controls.parse_volume("pactl", self.VOL), (0.45, False))
        self.assertIsNone(controls.parse_volume("pactl", "Mute: yes"))
        self.assertEqual(controls.parse_volume("wpctl", "Volume: 0.40 [MUTED]"), (0.40, True))
        self.assertIsNone(controls.parse_volume(None, "Volume: 0.40"))

    def test_list_parser(self):
        sinks = controls.parse_pactl_list(self.LIST, "bluez_output.00_11_22.1")
        self.assertEqual(sinks, [
            {"id": "alsa_output.platform-sound.HiFi__hw_0__sink", "name": "Built-in Audio Speaker",
             "default": False, "volume": 0.7, "muted": False},
            {"id": "bluez_output.00_11_22.1", "name": "Headset", "default": True, "volume": 0.3, "muted": True}])
        sources = controls.parse_pactl_list(self.SOURCES, "")
        self.assertEqual([s["name"] for s in sources], ["Built-in Audio Microphone"])
        self.assertEqual(controls.parse_pactl_list("", ""), [])

    def test_volume_argvs(self):
        self.assertIsNone(controls.volume_argvs(None))
        w = controls.volume_argvs("wpctl")
        self.assertEqual(w["get"], [controls.wpctl_get_volume()])
        self.assertEqual(w["set"](0.5)[0], "wpctl")
        p = controls.volume_argvs("pactl")
        self.assertEqual(p["get"], [controls.pactl_get_volume(), controls.pactl_get_mute()])
        self.assertEqual(p["set"](0.5), ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "50%"])
        self.assertEqual(p["toggle_mute"][-1], "toggle")

    def test_sound_page_is_backend_neutral(self):
        src = read(os.path.join(SRC, "ui", "settings_sound.py"))
        self.assertIn("controls.audio_backend()", src)
        self.assertIn("class PactlBackend", src)
        self.assertIn("class WpctlBackend", src)


class LedBacklight(unittest.TestCase):
    def test_selection(self):
        self.assertEqual(controls.led_backlight(["white", "lcd-backlight", "blue", "a-backlight-2"]),
                         "a-backlight-2")
        self.assertEqual(controls.led_backlight(["charging", "lcd-backlight"]), "lcd-backlight")
        self.assertIsNone(controls.led_backlight(["red", "green", "blue"]))
        self.assertIsNone(controls.led_backlight([]))
        self.assertIsNone(controls.brightness_target(["panel0"], ["lcd-backlight"]))
        self.assertEqual(controls.brightness_target([], ["lcd-backlight", "red"]), "lcd-backlight")
        self.assertIs(controls.brightness_target([], ["red"]), False)

    def test_commands(self):
        self.assertEqual(controls.brightness_get(), ["brightnessctl", "-m", "-c", "backlight", "info"])
        self.assertEqual(controls.brightness_get("lcd-backlight"),
                         ["brightnessctl", "-m", "--class=leds", "--device=lcd-backlight", "info"])
        self.assertEqual(controls.brightness_set(40, "lcd-backlight"),
                         ["brightnessctl", "-q", "--class=leds", "--device=lcd-backlight", "set", "40%"])
        self.assertEqual(controls.brightness_set(0), ["brightnessctl", "-q", "-c", "backlight", "set", "1%"])
        self.assertEqual(controls.parse_brightness("lcd-backlight,leds,1023,40%,2047\n"), 40)

    def test_sysfs_listing(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("red", "lcd-backlight", "green"):
                os.mkdir(os.path.join(d, n))
            self.assertEqual(controls.led_backlight(controls.list_leds(d)), "lcd-backlight")
        self.assertEqual(controls.list_leds("/nonexistent/leds"), [])


class PhoneTheme(unittest.TestCase):
    def test_phone_css(self):
        for scheme in ("dark", "light"):
            css = theme.shell_css("sky", scheme, True, phone=True)
            self.assertEqual(css.count("{"), css.count("}"))
            self.assertNotIn("{px", css)
            self.assertIn(".phone-statusbar", css)
            self.assertIn(f"min-height: {theme.PHONE_STATUS_BAR}px", css)
            self.assertIn(f"min-height: {theme.PHONE_NAV_BAR}px", css)
            self.assertNotIn(".phone-statusbar", theme.shell_css("sky", scheme, True))
        self.assertEqual((theme.PHONE_STATUS_BAR, theme.PHONE_NAV_BAR), (32, 48))


class PhoneSourceRules(unittest.TestCase):
    """The phone layout is generic: no device, maker or platform names in its code."""
    FILES = ("layout.py", "boottargets.py", "ui/phone.py", "ui/flyouts.py", "app.py", "controls.py")

    def test_generic_words_only(self):
        # assembled from pieces so that this file itself stays free of these names
        words = ["andr" + "oid", "hal" + "ium", "droi" + "dian", "hua" + "wei", "kir" + "in", "hi" + "si",
                 "j" + "km", "y" + "9", "line" + "age"]
        pat = re.compile(r"\b(" + "|".join(words) + r")\b", re.I)
        for f in self.FILES:
            text = read(os.path.join(SRC, f))
            self.assertIsNone(pat.search(text), f)

    def test_phone_parts_present(self):
        src = read(os.path.join(SRC, "ui", "phone.py"))
        for cls in ("PhoneStatusBar", "PhoneQuickSheet", "PhoneHome", "PhoneNavBar", "PhoneSwitcher"):
            self.assertIn(f"class {cls}", src)
        self.assertIn('"top", ("top", "left", "right"), exclusive=True', src)
        self.assertIn('"top", ("bottom", "left", "right"), exclusive=True', src)
        self.assertIn("HOME_COLUMNS = 4", src)
        start = read(os.path.join(SRC, "ui", "startmenu.py"))
        self.assertIn("Layer.BACKGROUND", start)
        app = read(os.path.join(SRC, "app.py"))
        self.assertIn("layout.resolve(cli_layout", app)
        self.assertIn("layout.parse_args(argv[1:])", app)


if __name__ == "__main__":
    unittest.main()

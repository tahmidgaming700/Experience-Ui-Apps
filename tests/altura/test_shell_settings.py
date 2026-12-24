"""Altura OS Settings: pure logic behind the pages (altura_shell.sysconf) and the privileged helper.

Offline, standard library only. No display, no GTK: the page registry, parsers, validators and file
rewrites are tested directly; external commands go through fake runners and fake pty processes.
Maker names in fixtures are made up ("Example Maker").
"""
import ast
import collections
import json
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(REPO, "altura", "shell")
sys.path.insert(0, os.path.join(SHELL, "src"))

from altura_shell.sysconf import (Result, a11y, about, accounts, apps, audio, brand, child_env,  # noqa: E402
                                  defaultapps, displaycfg, helper, inputcfg, pages, powerinfo, prefs,
                                  sessionhelpers, timeloc, updates, validate)

PW = collections.namedtuple("PW", "pw_name pw_uid pw_gecos")
USERS = {"ana": PW("ana", 1000, "Ana Example,,,"), "root": PW("root", 0, "root"), "nobody": PW("nobody", 65534, "")}
EVIL = ["us;rm -rf /", "$(id)", "`id`", "us\nfr", "../../etc/passwd", "us fr", "-x", "", "us|fr", "a" * 80]
XKB_LST = """! model
  pc105           Generic 105-key PC

! layout
  us              English (US)
  fr              French
  de              German
  ara             Arabic

! variant
  intl            us: English (US, intl., with dead keys)
  dvorak          us: English (Dvorak)
  azerty          fr: French (AZERTY)
  nodeadkeys      de: German (no dead keys)

! option
  grp:alt_shift_toggle Alt+Shift
"""
SUPPORTED = ("en_US.UTF-8 UTF-8\nen_US ISO-8859-1\nfr_FR.UTF-8 UTF-8\nur_PK UTF-8\nde_DE.UTF-8 UTF-8\n"
             "sr_RS@latin UTF-8\n")


def getpwnam(name):
    return USERS[name]


class FakeRunner:
    def __init__(self, responses=None):
        self.calls, self.spawned, self.responses = [], [], responses or {}

    def run(self, argv, input_text=None, timeout=60, env=None):
        self.calls.append(list(argv))
        for prefix, res in self.responses.items():
            if tuple(argv[:len(prefix)]) == prefix:
                return res
        return Result(0, "", "")

    def spawn(self, argv, env=None):
        self.spawned.append(list(argv))
        return True


# ---- page registry -------------------------------------------------------------------------------
class PagesTests(unittest.TestCase):
    def test_registry(self):
        keys = [p[0] for p in pages.PAGES]
        self.assertEqual(len(keys), len(set(keys)))
        for key in ("display", "sound", "notifications", "power", "storage", "network", "bluetooth", "devices",
                    "personalization", "apps", "accounts", "time", "accessibility", "update", "about"):
            self.assertIn(key, keys)
        for _key, _title, _icon, module, _kw in pages.PAGES:
            path = os.path.join(SHELL, "src", "altura_shell", "ui", f"settings_{module}.py")
            if module in ("network", "bluetooth"):
                continue  # written by the network component; Settings shows a placeholder without them
            self.assertTrue(os.path.isfile(path), path)
            tree = ast.parse(open(path, encoding="utf-8").read())
            self.assertIn("build_page", [n.name for n in tree.body if isinstance(n, ast.FunctionDef)], path)

    def test_old_page_names_still_work(self):
        for old, new in (("personalise", "personalization"), ("display", "display"), ("tablet", "devices"),
                         ("apps", "apps"), ("about", "about"), ("wifi", "network"), ("Wi-Fi", "network"),
                         ("battery", "power"), ("keyboard", "devices"), ("language", "time")):
            self.assertEqual(pages.resolve_page(old), new, old)
        self.assertIsNone(pages.resolve_page("nonsense"))
        self.assertIsNone(pages.resolve_page(None))
        for target in pages.ALIASES.values():
            self.assertIn(target, pages.PAGE_KEYS)

    def test_page_from_args(self):
        self.assertEqual(pages.page_from_args(["x", "--page=about"]), "about")
        self.assertEqual(pages.page_from_args(["x", "--page", "sound"]), "sound")
        self.assertIsNone(pages.page_from_args(["x"]))

    def test_search(self):
        self.assertTrue(pages.search_matches("", "Display", ""))
        self.assertTrue(pages.search_matches("refresh rate", "Display", "screen refresh rate"))
        self.assertTrue(pages.search_matches("WIFI", "Network & internet", "wifi wireless"))
        self.assertFalse(pages.search_matches("bluetooth", "Display", "screen"))
        self.assertTrue(pages.search_matches("tap", "Devices", "", extra="Tap to click"))

    def test_settings_app_uses_registry_and_lazy_net_pages(self):
        src = open(os.path.join(SHELL, "src", "altura_shell", "settings_app.py"), encoding="utf-8").read()
        self.assertIn("HANDLES_COMMAND_LINE", src)
        self.assertIn("importlib.import_module", src)
        self.assertIn("is not available", src)
        # Net pages are not imported at module level (a broken page must not break Settings)
        self.assertNotIn("import settings_network", src)
        self.assertNotIn("from .ui import settings_network", src)

    def test_desktop_entry(self):
        text = open(os.path.join(SHELL, "data", "applications", "altura-settings.desktop"), encoding="utf-8").read()
        self.assertIn("Exec=altura-settings", text)
        self.assertIn("StartupWMClass=os.altura.Settings", text)
        for kw in ("wifi", "bluetooth", "display", "sound", "password", "update"):
            self.assertIn(kw, text.split("Keywords=")[1])


# ---- display ------------------------------------------------------------------------------------
WLR_JSON = json.dumps([
    {"name": "eDP-1", "description": "Built-in", "enabled": True, "scale": 1.0, "transform": "normal",
     "modes": [{"width": 1366, "height": 768, "refresh": 60.004, "preferred": True, "current": True},
               {"width": 1366, "height": 768, "refresh": 40.0},
               {"width": 1024, "height": 768, "refresh": 60.0}]},
    {"name": "HDMI-A-1", "description": "Example Monitor", "enabled": True, "scale": 1.25, "transform": "90",
     "modes": [{"width": 1920, "height": 1080, "refresh": 60.0, "current": True},
               {"width": 1920, "height": 1080, "refresh": 75.0, "preferred": True}]}])
WLR_TEXT = """eDP-1 "Built-in panel"
  Make: Example Panel
  Enabled: yes
  Modes:
    1366x768 px, 60.004000 Hz (preferred, current)
    1366x768 px, 40.000000 Hz
    1024x768 px, 60.000000 Hz
  Position: 0,0
  Transform: normal
  Scale: 1.000000
"""


class DisplayTests(unittest.TestCase):
    def test_parse_json_and_text_agree(self):
        j = displaycfg.parse_json(WLR_JSON)[0]
        t = displaycfg.parse_text(WLR_TEXT)[0]
        for o in (j, t):
            self.assertEqual(o["name"], "eDP-1")
            self.assertEqual(displaycfg.resolutions(o), [(1366, 768), (1024, 768)])
            self.assertEqual(displaycfg.refresh_rates(o, (1366, 768)), [60.004, 40.0])
            self.assertEqual(displaycfg.current_mode(o)["width"], 1366)
            self.assertEqual(displaycfg.state_of(o), {"mode": "1366x768" + "@60.004", "scale": 1.0,
                                                      "transform": "normal"})
        self.assertEqual(t["make"], "Example Panel")
        self.assertIsNone(displaycfg.parse_json("not json"))
        self.assertEqual(displaycfg.parse_text(""), [])

    def test_labels_and_pick(self):
        o = displaycfg.parse_json(WLR_JSON)[1]
        self.assertEqual(displaycfg.resolution_label((1920, 1080), o), "1920 x 1080 (recommended)")
        self.assertEqual(displaycfg.pick_mode(o, (1920, 1080)), "1920x1080" + "@75.000")
        self.assertEqual(displaycfg.pick_mode(o, (1920, 1080), 60.0), "1920x1080" + "@60.000")
        self.assertEqual(displaycfg.state_of(o)["transform"], "90")

    def test_apply_argv_validation(self):
        self.assertEqual(displaycfg.apply_argv("eDP-1", "1366x768" + "@60.004", 1.25, "90"),
                         ["wlr-randr", "--output", "eDP-1", "--mode", "1366x768" + "@60.004", "--scale", "1.25",
                          "--transform", "90"])
        self.assertEqual(displaycfg.apply_argv("eDP-1", scale=1.0), ["wlr-randr", "--output", "eDP-1",
                                                                     "--scale", "1"])
        for bad in ("eDP-1;reboot", "$(id)", "", "a b"):
            with self.assertRaises(ValueError):
                displaycfg.apply_argv(bad, scale=1.0)
        for kw in ({"mode": "1366x768;id"}, {"mode": "--help"}, {"scale": 3.0}, {"transform": "sideways"}):
            with self.assertRaises(ValueError):
                displaycfg.apply_argv("eDP-1", **kw)

    def test_brightness(self):
        info = displaycfg.parse_brightnessctl_machine("intel_backlight,backlight,3000,64%,4688\n")
        self.assertEqual(info, {"device": "intel_backlight", "percent": 64, "max": 4688})
        self.assertIsNone(displaycfg.parse_brightnessctl_machine("input2::capslock,leds,0,0%,1\n"))
        self.assertEqual(displaycfg.brightness_argv(0)[-1], "1%")
        self.assertEqual(displaycfg.brightness_argv(250)[-1], "100%")


# ---- sound --------------------------------------------------------------------------------------
WPCTL = """PipeWire 'pipewire-0' [1.4.2, ana@pc, cookie:1]
 └─ Clients:
        33. WirePlumber                         [1.4.2, ana@pc, pid:1]

Audio
 ├─ Devices:
 │      42. Built-in Audio                      [alsa]
 │
 ├─ Sinks:
 │      50. Built-in Audio Analog Stereo        [vol: 0.45]
 │  *   51. HDMI / DisplayPort 1 Output         [vol: 1.00 MUTED]
 │
 ├─ Sources:
 │  *   52. Built-in Audio Analog Stereo        [vol: 0.80]
 │
 ├─ Filters:
 └─ Streams:
        70. Firefox
             71. output_FL       > Built-in Audio:playback_FL	[active]

Video
 ├─ Sinks:
 ├─ Sources:
 │  *   61. Integrated Camera (V4L2)
"""


class SoundTests(unittest.TestCase):
    def test_parse_status(self):
        st = audio.parse_status(WPCTL)
        self.assertEqual([s["id"] for s in st["sinks"]], [50, 51])
        self.assertEqual(audio.default_of(st["sinks"])["id"], 51)
        self.assertTrue(st["sinks"][1]["muted"])
        self.assertEqual(st["sinks"][0]["volume"], 0.45)
        self.assertEqual(st["sinks"][1]["name"], "HDMI / DisplayPort 1 Output")
        self.assertEqual([s["id"] for s in st["sources"]], [52])   # the camera (Video) is not an audio source
        self.assertEqual(audio.parse_status(""), {"sinks": [], "sources": []})

    def test_argv(self):
        self.assertEqual(audio.set_default_argv(51), ["wpctl", "set-default", "51"])
        self.assertEqual(audio.set_volume_argv("@DEFAULT_AUDIO_SINK@", 1.7)[-1], "1.00")
        self.assertEqual(audio.set_mute_argv(52, True), ["wpctl", "set-mute", "52", "1"])
        with self.assertRaises(ValueError):
            audio.set_mute_argv("52; reboot", True)


# ---- preferences, idle, night light -------------------------------------------------------------
class PrefsTests(unittest.TestCase):
    def test_load_save_validates(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "settings.json")
            self.assertEqual(prefs.load(file=f), prefs.DEFAULTS)
            prefs.save({"lock_after": 300, "sleep_after": 7, "night_light": "yes", "bogus": 1,
                        "display_modes": {"eDP-1": {"mode": "1366x768" + "@60.004", "transform": "90"}}}, file=f)
            p = prefs.load(file=f)
            self.assertEqual(p["lock_after"], 300)
            self.assertEqual(p["sleep_after"], prefs.DEFAULTS["sleep_after"])
            self.assertIs(p["night_light"], False)
            self.assertNotIn("bogus", p)
            prefs.save({"display_modes": {"eDP-1;x": {"mode": "1x1"}}}, file=f)
            self.assertIn("eDP-1", prefs.load(file=f)["display_modes"])
            with open(f, "w") as fh:
                fh.write("{broken")
            self.assertEqual(prefs.load(file=f), prefs.DEFAULTS)

    def test_swayidle_argv(self):
        argv = prefs.swayidle_argv(dict(prefs.DEFAULTS))
        self.assertEqual(argv[:2], ["swayidle", "-w"])
        self.assertIn("600", argv)
        self.assertIn("systemctl suspend", argv)
        self.assertIn("before-sleep", argv)
        never = prefs.swayidle_argv(dict(prefs.DEFAULTS, lock_after=0, screen_off_after=0, sleep_after=0))
        self.assertEqual(never, ["swayidle", "-w", "before-sleep", "altura-shellctl power lock"])

    def test_wlsunset_and_modes(self):
        self.assertIsNone(prefs.wlsunset_argv(dict(prefs.DEFAULTS)))
        argv = prefs.wlsunset_argv(dict(prefs.DEFAULTS, night_light=True, night_light_temp=3500))
        self.assertEqual(argv, ["wlsunset", "-t", "3500", "-T", "6500", "-s", "20:00", "-S", "07:00"])
        p = dict(prefs.DEFAULTS, display_modes={"eDP-1": {"mode": "1366x768", "transform": "90"},
                                                "DP-9": {"transform": "180"}})
        self.assertEqual(prefs.display_mode_argvs(p, {"eDP-1"}),
                         [["wlr-randr", "--output", "eDP-1", "--mode", "1366x768", "--transform", "90"]])
        self.assertEqual(prefs.human_timeout(0), "Never")
        self.assertEqual(prefs.human_timeout(60), "1 minute")
        self.assertEqual(prefs.human_timeout(7200), "2 hours")

    def test_session_helpers_with_fake_runner(self):
        r = FakeRunner({("wlr-randr", "--json"): Result(0, WLR_JSON)})
        p = dict(prefs.DEFAULTS, night_light=True, display_modes={"eDP-1": {"transform": "90"}})
        self.assertTrue(sessionhelpers.restart_idle(p, r, which=lambda x: "/usr/bin/" + x, uid=1000))
        self.assertIn(["pkill", "-u", "1000", "-x", "swayidle"], r.calls)
        self.assertEqual(r.spawned[-1][0], "swayidle")
        self.assertTrue(sessionhelpers.restart_night_light(p, r, which=lambda x: "/usr/bin/" + x, uid=1000))
        self.assertEqual(r.spawned[-1][0], "wlsunset")
        self.assertFalse(sessionhelpers.restart_night_light(dict(p, night_light=False), r, which=lambda x: x,
                                                            uid=1000))
        done = sessionhelpers.apply_display_modes(p, r)
        self.assertEqual(done, [(["wlr-randr", "--output", "eDP-1", "--transform", "90"], 0)])

    def test_child_env_drops_layer_shell_preload(self):
        env = child_env({"LD_PRELOAD": "/x/liblayer.so:/y/other.so", "ALTURA_LAYER_SHELL_PRELOADED": "/x/liblayer.so"})
        self.assertEqual(env["LD_PRELOAD"], "/y/other.so")
        self.assertNotIn("ALTURA_LAYER_SHELL_PRELOADED", env)
        self.assertNotIn("LD_PRELOAD", child_env({"LD_PRELOAD": "/a.so", "ALTURA_LAYER_SHELL_PRELOADED": "/a.so"}))


# ---- power --------------------------------------------------------------------------------------
class PowerTests(unittest.TestCase):
    def _supply(self, d, name, **files):
        os.makedirs(os.path.join(d, name))
        for k, v in files.items():
            with open(os.path.join(d, name, k), "w") as fh:
                fh.write(f"{v}\n")

    def test_batteries(self):
        with tempfile.TemporaryDirectory() as d:
            self._supply(d, "AC", type="Mains", online=0)
            self._supply(d, "BAT0", type="Battery", status="Discharging", capacity=57, energy_now=20000000,
                         energy_full=35000000, power_now=10000000, model_name="Example Cell")
            self._supply(d, "hidpp_battery_0", type="Battery", scope="Device", capacity=90, status="Discharging")
            bats, on_ac = powerinfo.read_batteries(d)
            self.assertIs(on_ac, False)
            self.assertEqual(len(bats), 1)   # the mouse battery (scope Device) is not the PC's battery
            b = bats[0]
            self.assertEqual(powerinfo.percent(b), 57)
            self.assertEqual(powerinfo.time_estimate_minutes(b), 120)
            self.assertEqual(powerinfo.describe(b), "57%, on battery, about 2 h 0 min left")
        charging = {"status": "Charging", "capacity": None, "charge_now": 1000, "charge_full": 4000,
                    "current_now": 1500, "energy_now": None, "energy_full": None, "power_now": None}
        self.assertEqual(powerinfo.percent(charging), 25)
        self.assertEqual(powerinfo.time_estimate_minutes(charging), 120)
        self.assertIn("full in about", powerinfo.describe(charging))
        self.assertEqual(powerinfo.read_batteries("/nonexistent"), ([], None))

    def test_logind_dropin_roundtrip(self):
        text = powerinfo.logind_dropin({"lid": "suspend", "power": "poweroff", "junk": "x"})
        self.assertIn("[Login]", text)
        self.assertIn("HandleLidSwitch=suspend", text)
        self.assertEqual(powerinfo.parse_logind(text), {"lid": "suspend", "power": "poweroff"})


# ---- validation and the helper ------------------------------------------------------------------
class ValidateTests(unittest.TestCase):
    def test_hostname(self):
        for ok in ("altura-pc", "PC1", "a"):
            self.assertEqual(validate.hostname(ok), ok)
        for bad in EVIL + ["-pc", "pc-", "my pc", "pc.local", "12345", "x" * 64]:
            with self.assertRaises(validate.Invalid, msg=bad):
                validate.hostname(bad)

    def test_username(self):
        self.assertEqual(validate.username("ana", getpwnam), "ana")
        for bad in ["root", "nobody", "ghost", "Ana", "ana;id"] + EVIL:
            with self.assertRaises(validate.Invalid, msg=bad):
                validate.username(bad, getpwnam)

    def test_realname(self):
        self.assertEqual(validate.realname("Ana Example"), "Ana Example")
        self.assertEqual(validate.realname("Zoë Ünal"), "Zoë Ünal")
        for bad in ("a:b", "a,b", "x\ny", "a=b", " lead", "b" * 65, "back\\slash"):
            with self.assertRaises(validate.Invalid, msg=bad):
                validate.realname(bad)

    def test_keyboard(self):
        layouts, variants = validate.parse_xkb_lst(XKB_LST)
        self.assertEqual(layouts["fr"], "French")
        self.assertEqual(variants["us"]["intl"], "English (US, intl., with dead keys)")
        self.assertNotIn("grp:alt_shift_toggle", layouts)
        self.assertEqual(validate.keyboard("us", "", layouts, variants), ("us", ""))
        self.assertEqual(validate.keyboard("us,ara", ",", layouts, variants), ("us,ara", ","))
        self.assertEqual(validate.keyboard("fr", "azerty", layouts, variants), ("fr", "azerty"))
        for lay, var in [("xx", ""), ("fr", "dvorak"), ("us", "intl,x"), ("us,fr", "intl")] + [(e, "") for e in EVIL]:
            with self.assertRaises(validate.Invalid, msg=(lay, var)):
                validate.keyboard(lay, var, layouts, variants)
        for e in EVIL[:5]:
            with self.assertRaises(validate.Invalid):
                validate.keyboard("us", e, layouts, variants)

    def test_locale(self):
        sup = validate.parse_supported(SUPPORTED)
        self.assertEqual(validate.locale("en_US.UTF-8", ["C", "C.utf8", "en_US.utf8"], sup), ("en_US.UTF-8", False))
        self.assertEqual(validate.locale("fr_FR.UTF-8", ["C.utf8"], sup), ("fr_FR.UTF-8", True))
        self.assertEqual(validate.locale("C.UTF-8", ["C.utf8"], sup), ("C.UTF-8", False))
        for bad in ["en_US", "xx_YY.UTF-8", "en_US.UTF-8; reboot", "../../x", "en_US.UTF-8\nLC_ALL=x"] + EVIL:
            with self.assertRaises(validate.Invalid, msg=bad):
                validate.locale(bad, ["C.utf8"], sup)

    def test_logind_action(self):
        self.assertEqual(validate.logind_action("lid", "ignore"), ("lid", "ignore"))
        for k, a in (("lid", "reboot"), ("HandleLidSwitch", "suspend"), ("lid", "suspend\nKillUserProcesses=yes")):
            with self.assertRaises(validate.Invalid):
                validate.logind_action(k, a)

    def test_greetd_autologin_rewrite(self):
        base = open(os.path.join(REPO, "altura", "rootfs", "overlay", "etc", "greetd", "config.toml"),
                    encoding="utf-8").read()
        on = validate.greetd_with_autologin(base, "ana")
        self.assertEqual(validate.greetd_autologin_user(on), "ana")
        self.assertIn("[default_session]", on)
        again = validate.greetd_with_autologin(on, "ana")
        self.assertEqual(again, on)
        self.assertEqual(again.count("[initial_session]"), 1)
        off = validate.greetd_with_autologin(on, None)
        self.assertIsNone(validate.greetd_autologin_user(off))
        self.assertEqual(off.strip(), base.strip())
        live = open(os.path.join(REPO, "altura", "rootfs", "overlay", "etc", "greetd", "altura-live.toml"),
                    encoding="utf-8").read()
        self.assertEqual(validate.greetd_autologin_user(live), "altura")

    def test_file_rewrites(self):
        kb = 'XKBMODEL="pc105"\nXKBLAYOUT="us"\nXKBVARIANT=""\nXKBOPTIONS=""\n'
        out = validate.set_shell_var(kb, "XKBLAYOUT", "fr")
        self.assertIn('XKBLAYOUT="fr"', out)
        self.assertIn('XKBMODEL="pc105"', out)
        self.assertEqual(validate.get_shell_var(out, "XKBLAYOUT"), "fr")
        self.assertIn('LANG="de_DE.UTF-8"', validate.set_shell_var("", "LANG", "de_DE.UTF-8"))
        hosts = "127.0.0.1\tlocalhost\n127.0.1.1\told\n::1\tlocalhost ip6-localhost\n"
        self.assertIn("127.0.1.1\tnew", validate.hosts_with_hostname(hosts, "new"))
        self.assertNotIn("old", validate.hosts_with_hostname(hosts, "new"))
        added = validate.hosts_with_hostname("127.0.0.1\tlocalhost\n", "pc")
        self.assertEqual(added.splitlines()[1], "127.0.1.1\tpc")
        gen = validate.locale_gen_enabled("# en_US.UTF-8 UTF-8\n# fr_FR.UTF-8 UTF-8\n", "fr_FR.UTF-8")
        self.assertIn("\nfr_FR.UTF-8 UTF-8\n", "\n" + gen)
        self.assertIn("# en_US.UTF-8 UTF-8", gen)


class HelperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        for rel, text in ((helper.GREETD, open(os.path.join(REPO, "altura", "rootfs", "overlay", "etc", "greetd",
                                                            "config.toml"), encoding="utf-8").read()),
                          (helper.XKB_LST, XKB_LST), (helper.SUPPORTED, SUPPORTED),
                          (helper.HOSTS, "127.0.0.1\tlocalhost\n"), (helper.KEYBOARD, 'XKBLAYOUT="us"\n')):
            path = os.path.join(self.root, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                fh.write(text)

    def tearDown(self):
        self.tmp.cleanup()

    def read(self, rel):
        with open(os.path.join(self.root, rel)) as fh:
            return fh.read()

    def test_autologin(self):
        helper.set_autologin(["on", "ana"], self.root, getpwnam)
        self.assertEqual(validate.greetd_autologin_user(self.read(helper.GREETD)), "ana")
        helper.set_autologin(["off"], self.root, getpwnam)
        self.assertIsNone(validate.greetd_autologin_user(self.read(helper.GREETD)))
        for args in (["on", "root"], ["on"], ["maybe"], ["on", "ana", "extra"], ["on", "ana\n[x]"]):
            with self.assertRaises(validate.Invalid, msg=args):
                helper.set_autologin(args, self.root, getpwnam)

    def test_keyboard_hostname_logind(self):
        helper.set_keyboard(["fr", "azerty"], self.root)
        kb = self.read(helper.KEYBOARD)
        self.assertIn('XKBLAYOUT="fr"', kb)
        self.assertIn('XKBVARIANT="azerty"', kb)
        with self.assertRaises(validate.Invalid):
            helper.set_keyboard(['us"; reboot; "'], self.root)
        helper.set_keyboard(["us,fr", ",azerty"], self.root)
        kb = self.read(helper.KEYBOARD)
        self.assertIn('XKBLAYOUT="us,fr"', kb)
        self.assertIn('XKBOPTIONS="grp:alt_shift_toggle"', kb)
        helper.set_keyboard(["de"], self.root)
        self.assertIn('XKBOPTIONS=""', self.read(helper.KEYBOARD))
        self.assertEqual(validate.switch_options("ctrl:nocaps,grp:win_space_toggle", True),
                         "ctrl:nocaps,grp:win_space_toggle")
        self.assertEqual(validate.switch_options("ctrl:nocaps", False), "ctrl:nocaps")
        calls = []
        helper.set_hostname(["glassbook"], self.root, run=lambda a: calls.append(a) or 0)
        self.assertEqual(self.read(helper.HOSTNAME), "glassbook\n")
        self.assertIn("127.0.1.1\tglassbook", self.read(helper.HOSTS))
        self.assertEqual(calls, [])  # never runs hostnamectl against a test root
        with self.assertRaises(validate.Invalid):
            helper.set_hostname(["bad name"], self.root)
        helper.set_logind(["lid", "ignore"], self.root)
        helper.set_logind(["power", "suspend"], self.root)
        self.assertEqual(powerinfo.parse_logind(self.read(helper.LOGIND)), {"lid": "ignore", "power": "suspend"})

    def test_realname_only_for_pkexec_caller(self):
        calls = []
        getpwuid = lambda uid: next(u for u in USERS.values() if u.pw_uid == uid)  # noqa: E731
        helper.set_realname(["Ana Example"], env={"PKEXEC_UID": "1000"}, run=lambda a: calls.append(a) or 0,
                            getpwuid=getpwuid)
        self.assertEqual(calls, [["chfn", "-f", "Ana Example", "ana"]])
        with self.assertRaises(validate.Invalid):
            helper.set_realname(["Ana"], env={}, run=lambda a: 0, getpwuid=getpwuid)
        with self.assertRaises(validate.Invalid):
            helper.set_realname(["a:b"], env={"PKEXEC_UID": "1000"}, run=lambda a: 0, getpwuid=getpwuid)

    def test_main_rejects_unknown_verbs(self):
        self.assertEqual(helper.main(["h"]), 2)
        self.assertEqual(helper.main(["h", "set-timezone", "UTC"]), 2)
        self.assertEqual(helper.main(["h", "sh", "-c", "id"]), 2)

    def test_wrapper_and_policy(self):
        wrapper = open(os.path.join(SHELL, "bin", "altura-settings-helper"), encoding="utf-8").read()
        self.assertTrue(wrapper.startswith("#!/bin/sh"))
        self.assertIn("/usr/bin/python3 -I", wrapper)
        self.assertIn('"/usr/lib/altura-shell"', wrapper)
        self.assertNotIn("PYTHONPATH", wrapper.split("\n", 6)[-1])
        subprocess.run(["sh", "-n", os.path.join(SHELL, "bin", "altura-settings-helper")], check=True)
        root = ET.parse(os.path.join(SHELL, "data", "polkit", "os.altura.settings.policy")).getroot()
        act = root.find("action")
        self.assertEqual(act.get("id"), "os.altura.settings.helper")
        self.assertEqual(act.find("annotate").text, "/usr/libexec/altura/altura-settings-helper")
        self.assertEqual(act.find("defaults/allow_any").text, "auth_admin")
        self.assertIn(act.find("defaults/allow_active").text, ("auth_admin", "auth_admin_keep"))


# ---- boot animation -----------------------------------------------------------------------------
class BrandTests(unittest.TestCase):
    def write(self, d, data):
        p = os.path.join(d, "brand.json")
        with open(p, "w") as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))
        return p

    def test_read_and_explain(self):
        with tempfile.TemporaryDirectory() as d:
            info = brand.read(self.write(d, {"logo_source": "name", "firmware": "bios", "vendor": " Example\nMaker ",
                                             "product": "Glassbook 15", "reason": "bios-mode", "frames": 3}))
            self.assertEqual(info["vendor"], "Example Maker")
            self.assertNotIn("frames", info)
            title, text = brand.explain(info)
            self.assertEqual(title, brand.SOURCES["name"])
            self.assertIn("legacy BIOS mode", text)
            self.assertIn("Example Maker Glassbook 15", text)
            self.assertEqual(brand.read(self.write(d, "[1, 2]")), {})
            self.assertEqual(brand.read(self.write(d, "{bad")), {})
            self.assertEqual(brand.read(os.path.join(d, "missing.json")), {})
        cases = {"user": "picture you chose", "bgrt": "BGRT", "mark": "Altura OS logo"}
        for src, needle in cases.items():
            title, text = brand.explain({"logo_source": src, "firmware": "uefi"})
            self.assertEqual(title, brand.SOURCES[src])
            self.assertIn(needle, text)
        self.assertIn("as text", brand.explain({"logo_source": "name", "firmware": "uefi", "vendor": "X"})[1])
        self.assertEqual(brand.explain({})[0], "Unknown")
        self.assertIn("did not leave a record", brand.explain({})[1])
        self.assertEqual(brand.explain({"logo_source": "fallback"})[0], "The Altura OS logo")   # 1.0 value
        self.assertIn("(BGRT)", brand.explain({"logo_source": "name", "firmware": "uefi", "reason": "no-bgrt"})[1])
        self.assertIn("too small", brand.explain({"logo_source": "name", "firmware": "uefi",
                                                  "reason": "bgrt-too-small"})[1])
        self.assertIn("Details: new-word.", brand.explain({"logo_source": "mark", "reason": "new-word"})[1])
        self.assertNotIn("Details", brand.explain({"logo_source": "user", "reason": "user-logo"})[1])
        self.assertEqual(brand.firmware_label("bios"), "Legacy BIOS")
        self.assertEqual(brand.firmware_label(None), "Unknown")

    def test_logo_argv(self):
        self.assertEqual(brand.set_logo_argv("/home/ana/logo.PNG"),
                         ["pkexec", "/usr/libexec/altura/altura-set-boot-logo", "/home/ana/logo.PNG"])
        self.assertEqual(brand.reset_logo_argv()[-1], "--reset")
        for bad in ("logo.png", "/x/logo.gif", "/x/a\nb.png", "--reset"):
            with self.assertRaises(ValueError):
                brand.set_logo_argv(bad)


# ---- time & language ----------------------------------------------------------------------------
class TimeTests(unittest.TestCase):
    def test_timedatectl(self):
        info = timeloc.parse_show("Timezone=Asia/Karachi\nNTP=yes\nNTPSynchronized=no\n")
        self.assertEqual(info["Timezone"], "Asia/Karachi")
        zones = timeloc.parse_timezones("Africa/Cairo\nAmerica/Argentina/Buenos_Aires\nAsia/Karachi\nUTC\n\n")
        self.assertEqual(len(zones), 4)
        self.assertEqual(timeloc.filter_timezones(zones, "kara"), ["Asia/Karachi"])
        self.assertEqual(timeloc.filter_timezones(zones, "buenos aires"), ["America/Argentina/Buenos_Aires"])
        self.assertEqual(timeloc.filter_timezones(zones, "asia"), ["Asia/Karachi"])
        self.assertEqual(timeloc.filter_timezones(zones, ""), zones)
        self.assertEqual(timeloc.timezone_argv("UTC", zones), ["timedatectl", "set-timezone", "UTC"])
        for bad in ("Mars/Olympus", "UTC; reboot", "../../etc/shadow"):
            with self.assertRaises(ValueError):
                timeloc.timezone_argv(bad, zones)
        self.assertEqual(timeloc.ntp_argv(False)[-1], "false")
        self.assertEqual(timeloc.tz_label("America/New_York"), "America / New York")

    def test_locales_and_keyboard(self):
        names = timeloc.utf8_locales(SUPPORTED, ["C.utf8", "en_US.utf8", "ja_JP.utf8"])
        self.assertIn("fr_FR.UTF-8", names)
        self.assertIn("ja_JP.UTF-8", names)
        self.assertNotIn("en_US", names)
        self.assertNotIn("sr_RS@latin", names)
        self.assertEqual(timeloc.locale_label("ur_PK.UTF-8"), "اردو (PK)")
        self.assertEqual(timeloc.current_keyboard('XKBLAYOUT="de"\nXKBVARIANT="nodeadkeys"\n'), ("de", "nodeadkeys"))
        self.assertEqual(timeloc.current_keyboard(""), ("us", ""))
        layouts, _v = timeloc.keyboard_layouts(XKB_LST)
        self.assertIn("ara", layouts)
        self.assertEqual(timeloc.keyboard_argv("/h", [("us", ""), ("ara", "")]),
                         ["pkexec", "/h", "set-keyboard", "us,ara"])
        self.assertEqual(timeloc.keyboard_argv("/h", [("us", ""), ("fr", "azerty")]),
                         ["pkexec", "/h", "set-keyboard", "us,fr", ",azerty"])


# ---- apps ---------------------------------------------------------------------------------------
class AppsTests(unittest.TestCase):
    def test_default_apps(self):
        argvs = defaultapps.set_argvs("browser", "firefox-esr.desktop")
        self.assertIn(["xdg-mime", "default", "firefox-esr.desktop", "x-scheme-handler/https"], argvs)
        for bad in ("evil.sh", "a b.desktop", "$(id).desktop", "../x.desktop"):
            with self.assertRaises(ValueError):
                defaultapps.set_argvs("browser", bad)
        with self.assertRaises(KeyError):
            defaultapps.mimes_for("nope")
        App = collections.namedtuple("App", "id name mime_types")
        apps_ = [App("b.desktop", "Bravo", ["text/html", "x-scheme-handler/http"]), App("a.desktop", "alpha",
                 ["x-scheme-handler/http"]), App("v.desktop", "Video", ["video/mp4"])]
        self.assertEqual([a.id for a in defaultapps.candidates(apps_, "browser")], ["a.desktop", "b.desktop"])
        self.assertEqual(defaultapps.query_argv("inode/directory"), ["xdg-mime", "query", "default", "inode/directory"])

    def test_startup_apps(self):
        with tempfile.TemporaryDirectory() as d:
            user, sysd = os.path.join(d, "cfg", "autostart"), os.path.join(d, "xdg", "autostart")
            os.makedirs(user)
            os.makedirs(sysd)
            for base, fn, extra in ((sysd, "a.desktop", ""), (sysd, "b.desktop", ""),
                                    (user, "b.desktop", "Hidden=true\n"), (sysd, "c.desktop", "NoDisplay=true\n")):
                with open(os.path.join(base, fn), "w") as fh:
                    fh.write(f"[Desktop Entry]\nType=Application\nName={fn[0].upper()}pp\nExec=true\n{extra}")
            env = {"HOME": d, "XDG_CONFIG_HOME": os.path.join(d, "cfg"), "XDG_CONFIG_DIRS": os.path.join(d, "xdg")}
            items = apps.startup_apps(env)
            self.assertEqual([(e.name, on) for e, on, _p in items], [("App", True), ("Bpp", False)])
            self.assertEqual(items[0][2], os.path.join(user, "a.desktop"))
            text = apps.autostart_override(os.path.join(sysd, "a.desktop"), False)
            self.assertIn("Hidden=true", text)
            self.assertEqual(text.count("Hidden="), 1)
            self.assertEqual(apps.autostart_override(os.path.join(user, "b.desktop"), True).count("Hidden=false"), 1)

    def test_flatpak(self):
        E = collections.namedtuple("E", "id path")
        e = E("org.example.App.desktop", "/var/lib/flatpak/exports/share/applications/org.example.App.desktop")
        self.assertEqual(apps.flatpak_ref(e), "org.example.App")
        self.assertIsNone(apps.flatpak_ref(E("foot.desktop", "/usr/share/applications/foot.desktop")))
        self.assertEqual(apps.flatpak_uninstall_argv("org.example.App", True),
                         ["flatpak", "uninstall", "-y", "--noninteractive", "--user", "org.example.App"])
        for bad in ("--all", "org.example.App;id", "app", ""):
            with self.assertRaises(ValueError):
                apps.flatpak_uninstall_argv(bad, False)
        home = E("x.y.Z.desktop", "/home/ana/.local/share/flatpak/exports/share/applications/x.y.Z.desktop")
        self.assertTrue(apps.is_user_flatpak(home, {"HOME": "/home/ana"}))
        self.assertFalse(apps.is_user_flatpak(e, {"HOME": "/home/ana"}))


# ---- accounts: passwd through a pty (fake) ------------------------------------------------------
class FakePasswd:
    """Plays passwd's side of the dialogue. Records what was typed; never sees argv or env."""
    instances = []

    def __init__(self, current="old-secret", script=None, rc_ok=0):
        self.expected_current, self.typed, self.queue = current, [], []
        self.rc = None
        self.rc_ok = rc_ok
        self.queue.append(b"Changing password for ana.\r\nCurrent password: ")
        self.state = "current"
        FakePasswd.instances.append(self)

    def read(self, timeout):
        if self.queue:
            return self.queue.pop(0)
        return None if self.rc is not None else b""

    def write(self, data):
        text = data.decode().rstrip("\n")
        self.typed.append(text)
        if self.state == "current":
            if text != self.expected_current:
                self.queue.append(b"passwd: Authentication token manipulation error\r\npasswd: password unchanged\r\n")
                self.rc = 10
                return
            self.state = "new"
            self.queue.append(b"New password: ")
        elif self.state == "new":
            self.new = text
            self.state = "retype"
            self.queue.append(b"Retype new password: ")
        elif self.state == "retype":
            if text != self.new:
                self.queue.append(b"Sorry, passwords do not match.\r\npasswd: password unchanged\r\n")
                self.rc = 10
            else:
                self.queue.append(b"passwd: password updated successfully\r\n")
                self.rc = self.rc_ok

    def wait(self):
        return self.rc if self.rc is not None else 1


class AccountsTests(unittest.TestCase):
    def test_change_password_success(self):
        ok, msg = accounts.change_password("old-secret", "n3w secret!", proc_factory=FakePasswd, timeout=5)
        self.assertTrue(ok, msg)
        self.assertEqual(FakePasswd.instances[-1].typed, ["old-secret", "n3w secret!", "n3w secret!"])

    def test_wrong_current_password(self):
        ok, msg = accounts.change_password("wrong", "n3w", proc_factory=FakePasswd, timeout=5)
        self.assertFalse(ok)
        self.assertIn("unchanged", msg)
        self.assertNotIn("wrong", msg)
        self.assertEqual(FakePasswd.instances[-1].typed, ["wrong"])

    def test_rejects_line_breaks_without_running(self):
        n = len(FakePasswd.instances)
        self.assertFalse(accounts.change_password("old", "a\nb", proc_factory=FakePasswd)[0])
        self.assertFalse(accounts.change_password("old", "", proc_factory=FakePasswd)[0])
        self.assertEqual(len(FakePasswd.instances), n)

    def test_passwords_never_on_a_command_line(self):
        src = open(os.path.join(SHELL, "src", "altura_shell", "sysconf", "accounts.py"), encoding="utf-8").read()
        self.assertIn('argv=("passwd",)', src)
        self.assertIn("pty.fork()", src)
        ui = open(os.path.join(SHELL, "src", "altura_shell", "ui", "settings_accounts.py"), encoding="utf-8").read()
        self.assertNotIn('"passwd",', ui)
        self.assertIn("accounts.change_password(", ui)

    def test_dbus_realname(self):
        find, setter = accounts.realname_dbus_argvs(1000, "Ana Example")
        self.assertEqual(find[-1], "1000")
        self.assertEqual(accounts.parse_object_path("(objectpath '/org/freedesktop/Accounts/User1000',)"),
                         "/org/freedesktop/Accounts/User1000")
        self.assertEqual(setter("/org/freedesktop/Accounts/User1000")[-1], "Ana Example")
        self.assertEqual(accounts.gecos_name("Ana Example,,,"), "Ana Example")


# ---- update & security --------------------------------------------------------------------------
class UpdateTests(unittest.TestCase):
    def test_pkcon(self):
        out = ("Transaction:\tGetting updates\nStatus:\tFinished\nResults:\n"
               "Security \tlibexample1-1.2-3+deb13u1.amd64 (debian-security)\n"
               "Normal   \tfirefox-esr-128.6.0esr-1~deb13u1.amd64 (trixie-security)\n")
        pk = updates.parse_get_updates(out)
        self.assertEqual([p["package"] for p in pk], ["libexample1", "firefox-esr"])
        self.assertEqual(pk[0]["kind"], "Security")
        self.assertEqual(pk[1]["version"], "128.6.0esr-1~deb13u1")
        self.assertEqual(updates.split_name_version("libgtk-4-1-4.18.5-1"), ("libgtk-4-1", "4.18.5-1"))
        self.assertEqual(updates.split_name_version("tzdata-2025b-4+deb13u1"), ("tzdata", "2025b-4+deb13u1"))
        self.assertEqual(updates.split_name_version("dpkg-1:1.22.21"), ("dpkg", "1:1.22.21"))
        self.assertEqual(updates.parse_get_updates("Results:\nThere are no updates available at this time.\n"), [])
        self.assertTrue(updates.no_updates("There are no updates available at this time."))
        self.assertEqual(updates.parse_percentage("Percentage:\t42"), 42)
        self.assertIsNone(updates.parse_percentage("Status:\tDownloading"))

    def test_last_update_and_secure_boot(self):
        hist = ("\nStart-Date: 2026-12-01  09:00:00\nCommandline: apt install x\nInstall: x:amd64 (1)\n"
                "End-Date: 2026-12-01  09:00:05\n\nStart-Date: 2026-12-20  10:00:00\nUpgrade: y:amd64 (1, 2)\n"
                "End-Date: 2026-12-20  10:01:02\n\nStart-Date: 2026-12-21  10:00:00\nRemove: z:amd64 (1)\n"
                "End-Date: 2026-12-21  10:00:01\n")
        self.assertEqual(updates.last_update(hist), "2026-12-20  10:01:02")
        self.assertIsNone(updates.last_update(""))
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(updates.secure_boot_state(os.path.join(d, "v"), os.path.join(d, "noefi")), "bios")
            self.assertEqual(updates.secure_boot_state(os.path.join(d, "v"), d), "unknown")
            with open(os.path.join(d, "v"), "wb") as fh:
                fh.write(b"\x06\x00\x00\x00\x01")
            self.assertEqual(updates.secure_boot_state(os.path.join(d, "v"), d), "on")
            with open(os.path.join(d, "v"), "wb") as fh:
                fh.write(b"\x06\x00\x00\x00\x00")
            self.assertEqual(updates.secure_boot_state(os.path.join(d, "v"), d), "off")
        self.assertEqual(set(updates.SECURE_BOOT_TEXT), {"on", "off", "bios", "unknown"})


# ---- about --------------------------------------------------------------------------------------
class AboutTests(unittest.TestCase):
    def test_dmi(self):
        with tempfile.TemporaryDirectory() as d:
            for k, v in (("sys_vendor", "Example Maker"), ("product_name", "Glassbook 15"),
                         ("product_version", "V1.07"), ("board_vendor", "To be filled by O.E.M.")):
                with open(os.path.join(d, k), "w") as fh:
                    fh.write(v + "\n")
            info = about.dmi_info(d)
            self.assertEqual(info["board_vendor"], "")
            self.assertEqual(about.device_name(info), "Example Maker Glassbook 15 (V1.07)")
        self.assertEqual(about.device_name({"vendor": "Example", "product": "Example Book", "version": ""}),
                         "Example Book")
        self.assertEqual(about.device_name({}), "Unknown")
        self.assertEqual(about.firmware_mode("/nonexistent"), "Legacy BIOS")

    def test_lspci_lsblk(self):
        gpus = about.parse_lspci_gpus("00:02.0 VGA compatible controller [0300]: Example Graphics 4400 [8086:0a16] "
                                      "(rev 0b)\n01:00.0 3D controller: Example Discrete GPU\n"
                                      "02:00.0 Network controller: Example Wireless\n")
        self.assertEqual(gpus, ["Example Graphics 4400", "Example Discrete GPU"])
        disks = about.parse_lsblk_disks(
            'NAME="sda" SIZE="500107862016" TYPE="disk" ROTA="1" TRAN="sata" MODEL="Example  HDD"\n'
            'NAME="nvme0n1" SIZE="256060514304" TYPE="disk" ROTA="0" TRAN="nvme" MODEL="Example SSD"\n'
            'NAME="sdb" SIZE="31914983424" TYPE="disk" ROTA="0" TRAN="usb" MODEL="Stick"\n'
            'NAME="zram0" SIZE="100" TYPE="disk" ROTA="0" TRAN="" MODEL=""\n'
            'NAME="loop0" SIZE="100" TYPE="loop" ROTA="0" TRAN="" MODEL=""\nnot a line "\n')
        self.assertEqual([(x["name"], x["kind"], x["model"]) for x in disks],
                         [("sda", "Hard disk", "Example HDD"), ("nvme0n1", "NVMe SSD", "Example SSD")])
        self.assertEqual(len(about.parse_lsblk_disks('NAME="sdb" SIZE="1" TYPE="disk" ROTA="0" TRAN="usb" MODEL=""',
                                                     include_usb=True)), 1)

    def test_copy_text_and_wifi_summary(self):
        self.assertEqual(about.details_text([("Device name", "pc"), ("Empty", ""), ("Kernel", "6.18")]),
                         "Device name: pc\nKernel: 6.18\n")
        self.assertEqual(about.wifi_summary(None), "")

        class Net:
            @staticmethod
            def wifi_summary():
                return {"Adapter": "Example Wireless", "Driver": "exwifi"}
        self.assertEqual(about.wifi_summary(Net), "Adapter: Example Wireless, Driver: exwifi")

        class Broken:
            @staticmethod
            def wifi_summary():
                raise RuntimeError("boom")
        self.assertEqual(about.wifi_summary(Broken), "")

        class NetMod:
            class NetCtl:
                def hardware(self):
                    return {"controllers": [{"description": "Example Wireless N", "pci_id": "abcd:1234",
                                             "driver": ""}], "devices": [], "missing": [1],
                            "rfkill": {"hard": False, "soft": False},
                            "messages": ["Wi-Fi hardware found but no driver loaded."]}
        self.assertEqual(about.wifi_summary(NetMod), "Example Wireless N (no driver loaded). "
                                                     "Wi-Fi hardware found but no driver loaded.")
        ok = {"controllers": [{"description": "Example AC", "driver": "exwifi"}], "messages": ["x"]}
        self.assertEqual(about.hardware_text(ok), "Example AC (driver exwifi)")
        self.assertEqual(about.hardware_text({"messages": []}), "No Wi-Fi adapter found")


# ---- mouse & touchpad, accessibility ------------------------------------------------------------
class InputTests(unittest.TestCase):
    def test_rc_xml_libinput_keeps_keybinds(self):
        system = open(os.path.join(SHELL, "data", "labwc", "rc.xml"), encoding="utf-8").read()
        out = inputcfg.write_settings(system, {"tap": False, "natural_scroll": True, "pointer_speed": 2.5})
        root = ET.fromstring(out)
        self.assertEqual(len(root.findall(".//keybind")), len(ET.fromstring(system).findall(".//{*}keybind")) or
                         len(root.findall(".//keybind")))
        self.assertGreater(len(root.findall(".//keybind")), 5)
        self.assertEqual(inputcfg.read_settings(out), {"tap": False, "natural_scroll": True, "pointer_speed": 1.0})
        again = inputcfg.write_settings(out, {"tap": True, "natural_scroll": False, "pointer_speed": -0.5})
        self.assertEqual(again.count("<libinput>"), 1)
        self.assertEqual(inputcfg.read_settings(again)["pointer_speed"], -0.5)
        self.assertEqual(inputcfg.read_settings("not xml"),
                         {"tap": True, "natural_scroll": False, "pointer_speed": 0.0})
        self.assertIn("<tap>yes</tap>", inputcfg.write_settings("", {}))

    def test_save_starts_from_system_file(self):
        with tempfile.TemporaryDirectory() as d:
            env = {"HOME": d, "XDG_CONFIG_HOME": os.path.join(d, "cfg")}
            path = inputcfg.save({"tap": False}, env, os.path.join(SHELL, "data", "labwc", "rc.xml"))
            text = open(path).read()
            self.assertIn("keybind", text)
            self.assertIn("<tap>no</tap>", text)
        self.assertEqual(inputcfg.reconfigure_argv(), ["labwc", "--reconfigure"])

    def test_a11y(self):
        self.assertEqual(a11y.text_scale_argv(1.25)[-1], "1.25")
        self.assertEqual(a11y.cursor_size_argv(48)[-2:], ["cursor-size", "48"])
        self.assertEqual(a11y.high_contrast_argv(True)[2], a11y.A11Y_IFACE)
        self.assertEqual(a11y.animations_argv(False)[-1], "false")
        for bad in (1.3, "1.0; x"):
            with self.assertRaises(ValueError):
                a11y.text_scale_argv(bad)
        self.assertEqual(a11y.parse_gvalue("uint32 48"), 48)
        self.assertEqual(a11y.parse_gvalue("1.25"), 1.25)
        self.assertIs(a11y.parse_gvalue("true"), True)
        self.assertEqual(a11y.nearest(a11y.TEXT_SCALES, 1.2), 1.25)
        self.assertEqual(a11y.nearest(a11y.TEXT_SCALES, "junk"), 1.0)


class DepsTests(unittest.TestCase):
    def test_deps_list_settings_tools(self):
        def names(path):
            with open(path, encoding="utf-8") as fh:
                return {ln.split("#")[0].strip() for ln in fh if ln.split("#")[0].strip()}
        deps = names(os.path.join(SHELL, "deps.txt"))
        image = deps | names(os.path.join(REPO, "altura", "rootfs", "packages.txt"))
        for pkg in ("wlsunset", "wlopm", "packagekit-tools", "accountsservice", "nm-connection-editor", "xkb-data"):
            self.assertIn(pkg, deps)
        for pkg in ("bluez", "rfkill", "pciutils", "locales", "polkitd", "pkexec", "network-manager", "swayidle"):
            self.assertIn(pkg, image)


if __name__ == "__main__":
    unittest.main()

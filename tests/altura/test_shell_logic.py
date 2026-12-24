"""Unit tests for altura-shell logic: search ranking, pinned config, power commands, hardware detection,
quick-settings parsers, display parsing, About facts, notifications, IPC and the ready-file contract.
No GTK, no display, no network.

  python3 -m unittest discover -s tests/altura -p 'test_shell*.py' -v
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SHELL = os.path.join(REPO, "altura", "shell")
sys.path.insert(0, os.path.join(SHELL, "src"))

from altura_shell import (VERSION, appsupport, config, controls, desktopentries, devices, display, ipc,  # noqa: E402
                          notifications, power, search, session, sysinfo, toplevels)


def put(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def entry(name, generic="", keywords=(), comment="", exec_="prog", did=None, categories=()):
    text = (f"[Desktop Entry]\nType=Application\nName={name}\nExec={exec_}\nGenericName={generic}\n"
            f"Keywords={';'.join(keywords)};\nComment={comment}\nCategories={';'.join(categories)};\n")
    return desktopentries.parse_desktop_text(text, did or name.lower().replace(" ", "-") + ".desktop", locales=[])


APPS = [
    entry("Foot", "Terminal", ["shell", "prompt", "command", "commandline"], exec_="foot",
          did="org.codeberg.dnkl.foot.desktop"),
    entry("XTerm", "Terminal", exec_="xterm"),
    entry("LibreOffice Writer", "Word Processor", ["text", "letter"], exec_="libreoffice --writer"),
    entry("Files", "File Manager", ["folder", "explore"], exec_="nautilus", did="org.gnome.Nautilus.desktop"),
    entry("Firefox ESR", "Web Browser", ["internet", "www"], exec_="firefox-esr", did="firefox-esr.desktop"),
    entry("Altura OS Settings", "Settings", ["wallpaper", "display", "wine"], exec_="altura-settings",
          did="altura-settings.desktop"),
    entry("Text Editor", "Text Editor", ["notepad"], exec_="gnome-text-editor", did="org.gnome.TextEditor.desktop"),
    entry("Café Timer", exec_="cafe"),
]


class VersionTests(unittest.TestCase):
    """The shell reports the Altura OS version (boot test: shell_ready = altura/VERSION)."""
    def test_version_matches_altura_version(self):
        import altura_shell
        with open(os.path.join(REPO, "altura", "VERSION"), encoding="utf-8") as fh:
            want = fh.read().strip()
        self.assertEqual(altura_shell.VERSION_FALLBACK, want)
        if not os.path.exists("/usr/share/altura/VERSION"):
            self.assertEqual(VERSION, want)
        self.assertEqual(notifications.SERVER_INFO[2], VERSION)

    def test_read_version(self):
        import altura_shell
        with tempfile.TemporaryDirectory() as tmp:
            good, bad = os.path.join(tmp, "good"), os.path.join(tmp, "bad")
            put(good, "2.3\n")
            put(bad, "x y; rm\n")
            self.assertEqual(altura_shell._read_version([os.path.join(tmp, "missing"), good]), "2.3")
            self.assertEqual(altura_shell._read_version([bad]), altura_shell.VERSION_FALLBACK)


class SearchTests(unittest.TestCase):
    def ids(self, q, **kw):
        return [e.id for e in search.rank(APPS, q, **kw)]

    def test_exact_and_prefix_first(self):
        self.assertEqual(self.ids("files")[0], "org.gnome.Nautilus.desktop")
        self.assertEqual(self.ids("fir")[0], "firefox-esr.desktop")
        self.assertEqual(self.ids("FIREFOX")[0], "firefox-esr.desktop")

    def test_word_and_camel_case_prefix(self):
        self.assertEqual(self.ids("writer")[0], "libreoffice-writer.desktop")
        self.assertEqual(self.ids("term")[0], "xterm.desktop")  # XTerm -> X + Term

    def test_generic_name_beats_inner_substring(self):
        ids = self.ids("ter")
        self.assertLess(ids.index("org.codeberg.dnkl.foot.desktop"), ids.index("libreoffice-writer.desktop"))

    def test_keywords_exec_and_accents(self):
        self.assertEqual(self.ids("browser")[0], "firefox-esr.desktop")
        self.assertEqual(self.ids("wallpaper"), ["altura-settings.desktop"])
        self.assertEqual(self.ids("nautilus")[0], "org.gnome.Nautilus.desktop")  # exec name
        self.assertEqual(self.ids("cafe"), ["café-timer.desktop"])

    def test_multi_word_requires_all(self):
        self.assertEqual(self.ids("text edit")[0], "org.gnome.TextEditor.desktop")
        self.assertEqual(self.ids("text zzzz"), [])

    def test_no_match_and_empty(self):
        self.assertEqual(self.ids("qqqqq"), [])
        self.assertEqual(self.ids(""), [])
        self.assertEqual(self.ids("   "), [])

    def test_usage_boost_breaks_ties(self):
        plain = self.ids("terminal")
        boosted = self.ids("terminal", usage={"xterm.desktop": 50})
        self.assertEqual(plain[0], "org.codeberg.dnkl.foot.desktop")
        self.assertEqual(boosted[0], "xterm.desktop")

    def test_limit_and_fuzzy(self):
        self.assertEqual(len(search.rank(APPS, "e", limit=2)), 2)
        self.assertIn("firefox-esr.desktop", self.ids("frfx"))


class ConfigTests(unittest.TestCase):
    def test_shipped_defaults_match_builtin(self):
        with open(os.path.join(SHELL, "data", "shell", "defaults.json"), encoding="utf-8") as fh:
            shipped = json.load(fh)
        for key, value in shipped.items():
            self.assertEqual(config.BUILTIN[key], value, key)
        self.assertEqual(config.merge(config.BUILTIN, shipped), dict(config.BUILTIN))

    def test_layers_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            sysf, admin, user = (os.path.join(tmp, n) for n in ("s.json", "a.json", "u.json"))
            put(sysf, json.dumps({"accent": "rose", "clock_24h": False}))
            put(admin, json.dumps({"accent": "mint", "tablet_mode": "on"}))
            put(user, json.dumps({"accent": "not-a-colour", "taskbar_pinned": ["a.desktop"], "color_scheme": 7,
                       "unknown": 1}))
            cfg = config.load([sysf, admin, user])
            self.assertEqual(cfg["accent"], "mint")
            self.assertFalse(cfg["clock_24h"])
            self.assertEqual(cfg["tablet_mode"], "on")
            self.assertEqual(cfg["taskbar_pinned"], ["a.desktop"])
            self.assertEqual(cfg["color_scheme"], "dark")
            self.assertNotIn("unknown", cfg)
            put(user, "{broken json")
            self.assertEqual(config.load([user])["accent"], "sky")

    def test_save_user_is_merging_and_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"HOME": tmp}
            path = config.user_config_path(env)
            self.assertEqual(path, os.path.join(tmp, ".config", "altura", "shell.json"))
            config.save_user({"accent": "violet"}, env=env)
            config.save_user({"color_scheme": "light", "accent": "bogus"}, env=env)
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            self.assertEqual((data["accent"], data["color_scheme"], data["version"]), ("violet", "light", 1))
            self.assertEqual([n for n in os.listdir(os.path.dirname(path)) if n.startswith(".shell.")], [])

    def test_pin_helpers(self):
        p = ["a.desktop", "b.desktop"]
        self.assertEqual(config.pin(p, "c.desktop"), ["a.desktop", "b.desktop", "c.desktop"])
        self.assertEqual(config.pin(p, "b.desktop", 0), ["b.desktop", "a.desktop"])
        self.assertEqual(config.unpin(p, "a.desktop"), ["b.desktop"])
        self.assertEqual(config.unpin(p, "zzz.desktop"), p)
        self.assertEqual(config.move(p, "a.desktop", 1), ["b.desktop", "a.desktop"])
        self.assertEqual(config.move(p, "a.desktop", -5), p)
        self.assertEqual(config.move(p, "x.desktop", 1), p)
        self.assertEqual(p, ["a.desktop", "b.desktop"])  # inputs are not mutated

    def test_resolve_pinned_skips_missing_apps(self):
        got = config.resolve_pinned(["missing.desktop", "firefox-esr.desktop", "org.gnome.Nautilus.desktop"], APPS)
        self.assertEqual([e.id for e in got], ["firefox-esr.desktop", "org.gnome.Nautilus.desktop"])

    def test_usage(self):
        u = config.record_launch({}, "a.desktop")
        u = config.record_launch(u, "a.desktop")
        self.assertEqual(u, {"a.desktop": 2})
        self.assertEqual(config.record_launch({"a.desktop": 1000}, "a.desktop")["a.desktop"], 1000)

    def test_accent_tables_cover_palette(self):
        with open(os.path.join(REPO, "altura", "branding", "palette.json"), encoding="utf-8") as fh:
            pal = json.load(fh)
        self.assertEqual(sorted(pal["accents"]), sorted(config.ACCENTS))
        for name, hexv in config.ACCENTS.items():
            self.assertEqual(pal["colors"][name].upper(), hexv.upper())
        self.assertEqual(sorted(config.ADW_ACCENTS), sorted(config.ACCENTS))


class PowerTests(unittest.TestCase):
    def test_mapping(self):
        have = lambda n: "/usr/bin/" + n  # noqa: E731
        self.assertEqual(power.command_for("sleep", {}, have), ["systemctl", "suspend"])
        self.assertEqual(power.command_for("restart", {}, have), ["systemctl", "reboot"])
        self.assertEqual(power.command_for("shutdown", {}, have), ["systemctl", "poweroff"])
        self.assertEqual(power.command_for("lock", {}, have, exists=lambda p: True),
                         ["swaylock", "-f", "-C", power.SWAYLOCK_CONFIG])
        self.assertEqual(power.command_for("lock", {}, have, exists=lambda p: False), ["swaylock", "-f"])
        self.assertEqual(power.command_for("lock", {}, lambda n: None), ["loginctl", "lock-session"])
        self.assertEqual(power.command_for("signout", {"LABWC_PID": "42"}, have), ["labwc", "--exit"])
        self.assertEqual(power.command_for("signout", {"XDG_SESSION_ID": "3"}, have),
                         ["loginctl", "terminate-session", "3"])
        self.assertEqual(power.command_for("signout", {}, have), ["loginctl", "terminate-session", "self"])

    def test_no_root_and_unknown(self):
        for action in power.ACTIONS:
            argv = power.command_for(action, {}, lambda n: "/usr/bin/" + n)
            self.assertNotIn(argv[0], ("sudo", "pkexec", "su", "doas"))
            self.assertIn(action, power.LABELS)
            self.assertIn(action, power.ICONS)
        with self.assertRaises(ValueError):
            power.command_for("format-disk", {})
        self.assertTrue(power.needs_confirmation("shutdown"))
        self.assertFalse(power.needs_confirmation("lock"))


def bitmap(bits):
    """Kernel bitmap text (64-bit words, most significant first) for a set of bit numbers."""
    words = [0] * (max(bits) // 64 + 1 if bits else 1)
    for b in bits:
        words[b // 64] |= 1 << (b % 64)
    return " ".join(format(w, "x") for w in reversed(words))


def device_block(name, handlers, ev, key=(), abs_=(), prop=()):
    lines = [f'N: Name="{name}"', f"H: Handlers={handlers}", f"B: PROP={bitmap(set(prop))}",
             f"B: EV={bitmap(set(ev))}"]
    if key:
        lines.append(f"B: KEY={bitmap(set(key))}")
    if abs_:
        lines.append(f"B: ABS={bitmap(set(abs_))}")
    return "I: Bus=0011 Vendor=0001 Product=0001 Version=ab41\n" + "\n".join(lines) + "\n"


REAL_KEYBOARD = """I: Bus=0011 Vendor=0001 Product=0001 Version=ab41
N: Name="AT Translated Set 2 keyboard"
P: Phys=isa0060/serio0/input0
H: Handlers=sysrq kbd leds event0
B: PROP=0
B: EV=120013
B: KEY=402000000 3803078f800d001 feffffdfffefffff fffffffffffffffe
B: MSC=10
B: LED=7
"""
POWER_BUTTON = device_block("Power Button", "kbd event1", {0, 1}, key={116})
TOUCHSCREEN = device_block("ELAN Touchscreen", "event5", {0, 1, 3}, key={330}, abs_={0, 1, 0x2f, 0x35, 0x36, 0x39},
                           prop={1})
TOUCHPAD = device_block("SYNA Touchpad", "mouse0 event6", {0, 1, 3}, key={272, 325, 330},
                        abs_={0, 1, 0x2f, 0x35, 0x36, 0x39}, prop={0, 2})


class DeviceTests(unittest.TestCase):
    def test_bitmap_parse(self):
        self.assertEqual(devices._bitmap("1 0"), {64})
        self.assertEqual(devices._bitmap("5"), {0, 2})
        self.assertEqual(devices._bitmap(""), set())
        self.assertEqual(devices._bitmap(bitmap({3, 70, 130})), {3, 70, 130})

    def test_classification(self):
        text = "\n".join([REAL_KEYBOARD, POWER_BUTTON, TOUCHSCREEN, TOUCHPAD])
        s = devices.input_summary(text)
        self.assertEqual(s["keyboards"], ["AT Translated Set 2 keyboard"])
        self.assertEqual(s["touchscreens"], ["ELAN Touchscreen"])
        self.assertFalse(devices.auto_tablet(text))  # keyboard present
        self.assertTrue(devices.auto_tablet("\n".join([POWER_BUTTON, TOUCHSCREEN])))
        self.assertFalse(devices.auto_tablet("\n".join([POWER_BUTTON, TOUCHPAD])))
        self.assertFalse(devices.auto_tablet(""))

    def test_tablet_setting(self):
        self.assertTrue(devices.tablet_active("on", ""))
        self.assertFalse(devices.tablet_active("off", TOUCHSCREEN))
        self.assertTrue(devices.tablet_active("auto", TOUCHSCREEN))

    def test_batteries(self):
        with tempfile.TemporaryDirectory() as root:
            def mk(name, **files):
                os.makedirs(os.path.join(root, name))
                for k, v in files.items():
                    with open(os.path.join(root, name, k), "w") as fh:
                        fh.write(v + "\n")
            mk("AC", type="Mains", online="1")
            mk("BAT0", type="Battery", capacity="57", status="Discharging", present="1")
            mk("hidpp_battery_0", type="Battery", scope="Device", capacity="90", status="Discharging")
            mk("BAT1", type="Battery", present="0", capacity="0", status="Unknown")
            self.assertEqual(devices.batteries(root), [{"name": "BAT0", "capacity": 57, "status": "Discharging"}])
        self.assertEqual(devices.batteries("/nonexistent"), [])
        self.assertEqual(devices.battery_icon(57, "Discharging"), "battery-level-60-symbolic")
        self.assertEqual(devices.battery_icon(4, "Charging"), "battery-level-0-charging-symbolic")
        self.assertEqual(devices.battery_icon(100, "Full"), "battery-level-100-charged-symbolic")
        self.assertEqual(devices.battery_icon(None, "Unknown"), "battery-missing-symbolic")


class ControlsTests(unittest.TestCase):
    def test_volume(self):
        self.assertEqual(controls.parse_wpctl_volume("Volume: 0.40\n"), (0.40, False))
        self.assertEqual(controls.parse_wpctl_volume("Volume: 1.00 [MUTED]\n"), (1.0, True))
        self.assertIsNone(controls.parse_wpctl_volume("Translate ID error"))
        self.assertEqual(controls.wpctl_set_volume(1.7)[-1], "1.00")
        self.assertEqual(controls.wpctl_set_volume(-1)[-1], "0.00")
        self.assertEqual(controls.volume_icon(0.5, True), "audio-volume-muted-symbolic")
        self.assertEqual(controls.volume_icon(0.2, False), "audio-volume-low-symbolic")
        self.assertEqual(controls.volume_icon(0.9, False), "audio-volume-high-symbolic")

    def test_network(self):
        out = "wifi:connected:Home\\: 5 GHz\nethernet:unavailable:\nloopback:connected (externally):lo\n"
        self.assertEqual(controls.parse_nmcli_devices(out), {"kind": "wifi", "connection": "Home: 5 GHz"})
        self.assertEqual(controls.parse_nmcli_devices(out + "ethernet:connected:Wired connection 1\n"),
                         {"kind": "ethernet", "connection": "Wired connection 1"})
        self.assertEqual(controls.parse_nmcli_devices(""), {"kind": "none", "connection": ""})
        self.assertEqual(controls.parse_wifi_signal(" :40:Other\n*:81:Home\n"), 81)
        self.assertIsNone(controls.parse_wifi_signal(""))
        self.assertEqual(controls.network_icon("wifi", 81), "network-wireless-signal-excellent-symbolic")
        self.assertEqual(controls.network_icon("none"), "network-offline-symbolic")
        self.assertEqual(controls.nmcli_set_wifi(False), ["nmcli", "radio", "wifi", "off"])

    def test_brightness_and_gsettings(self):
        self.assertEqual(controls.parse_brightness("intel_backlight,backlight,400,40%,1000\n"), 40)
        self.assertIsNone(controls.parse_brightness("garbage"))
        self.assertEqual(controls.brightness_set(0)[-1], "1%")
        argvs = controls.gsettings_appearance("light", "pink")
        self.assertIn(["gsettings", "set", "org.gnome.desktop.interface", "color-scheme", "default"], argvs)
        self.assertIn(["gsettings", "set", "org.gnome.desktop.interface", "accent-color", "pink"], argvs)


class DisplayTests(unittest.TestCase):
    def test_json(self):
        data = [{"name": "eDP-1", "description": "Panel", "enabled": True, "scale": 1.25,
                 "modes": [{"width": 1920, "height": 1200, "refresh": 60.0, "current": True},
                           {"width": 1280, "height": 800, "refresh": 60.0, "current": False}]}]
        self.assertEqual(display.parse_json(json.dumps(data)),
                         [{"name": "eDP-1", "description": "Panel", "enabled": True, "scale": 1.25,
                           "mode": (1920, 1200, 60.0)}])
        self.assertIsNone(display.parse_json("not json"))

    def test_text(self):
        text = ('HEADLESS-1 "Headless output 1"\n  Enabled: yes\n  Modes:\n    1920x1080 px (current)\n'
                '  Scale: 1.500000\nHDMI-A-1 "Monitor"\n  Enabled: no\n  Modes:\n'
                '    2560x1440 px, 59.951000 Hz (preferred, current)\n')
        outs = display.parse_text(text)
        self.assertEqual([(o["name"], o["enabled"], o["scale"], o["mode"]) for o in outs],
                         [("HEADLESS-1", True, 1.5, (1920, 1080, 0.0)), ("HDMI-A-1", False, 1.0, (2560, 1440, 59.951))])

    def test_scale_argv(self):
        self.assertEqual(display.scale_argv("eDP-1", 1.5), ["wlr-randr", "--output", "eDP-1", "--scale", "1.5"])
        with self.assertRaises(ValueError):
            display.scale_argv("eDP-1", 3.3)
        with self.assertRaises(ValueError):
            display.scale_argv("--help; rm", 1.0)
        self.assertEqual(display.nearest_scale(1.2), 1.25)


class SysinfoTests(unittest.TestCase):
    def test_os_release(self):
        osr = sysinfo.parse_os_release('NAME="Altura OS"\nID=altura\nID_LIKE=debian\nVERSION_ID="1.0"\n'
                                       'PRETTY_NAME="Altura OS 1.0"\n# c\nBAD\n')
        self.assertEqual(osr, {"NAME": "Altura OS", "ID": "altura", "ID_LIKE": "debian", "VERSION_ID": "1.0",
                               "PRETTY_NAME": "Altura OS 1.0"})

    def test_cpu_mem(self):
        cpu = "processor\t: 0\nmodel name\t: Example CPU @ 2.0GHz\nprocessor\t: 1\nmodel name\t: Example CPU @ 2.0GHz\n"
        self.assertEqual(sysinfo.parse_cpuinfo(cpu), ("Example CPU @ 2.0GHz", 2))
        self.assertEqual(sysinfo.parse_meminfo_kib("MemTotal:       16303532 kB\n"), 16303532)
        self.assertEqual(sysinfo.human_bytes(16303532 * 1024), "15.5 GB")
        self.assertEqual(sysinfo.human_bytes(12), "12 B")

    def test_brand_json_and_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "brand.json")
            put(p, json.dumps({"vendor": " Example Computers ", "product": "Glassbook 14", "logo_source": "bgrt",
                       "frames": 30}))
            self.assertEqual(sysinfo.brand_info(p), {"vendor": "Example Computers", "product": "Glassbook 14",
                                                     "logo_source": "bgrt"})
            put(p, "[1, 2]")
            self.assertEqual(sysinfo.brand_info(p), {})
            put(p, "{bad")
            self.assertEqual(sysinfo.brand_info(p), {})
            v = os.path.join(tmp, "VERSION")
            put(v, "1.0\n")
            self.assertEqual(sysinfo.altura_version((os.path.join(tmp, "none"), v)), "1.0")
        self.assertEqual(sysinfo.brand_info("/nonexistent/brand.json"), {})


class AppSupportTests(unittest.TestCase):
    def test_waydroid(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "waydroid.cfg")
            self.assertEqual(appsupport.waydroid_status(lambda n: None, cfg)["installed"], False)
            st = appsupport.waydroid_status(lambda n: "/usr/bin/waydroid", cfg)
            self.assertEqual((st["installed"], st["initialised"]), (True, False))
            images = os.path.join(tmp, "images")
            os.makedirs(images)
            put(cfg, f"[waydroid]\nimages_path = {images}\n")
            self.assertFalse(appsupport.waydroid_status(lambda n: "/x", cfg)["initialised"])
            for n in ("system.img", "vendor.img"):
                put(os.path.join(images, n), "")
            self.assertTrue(appsupport.waydroid_status(lambda n: "/x", cfg)["initialised"])

    def test_flathub(self):
        with tempfile.TemporaryDirectory() as tmp:
            sysrepo = os.path.join(tmp, "config")
            put(sysrepo, '[core]\nrepo_version=1\n\n[remote "flathub"]\nurl=https://dl.flathub.org/repo/\n')
            env = {"HOME": tmp}
            self.assertTrue(appsupport.flathub_configured((sysrepo,), env))
            self.assertFalse(appsupport.flathub_configured((os.path.join(tmp, "none"),), env))
            self.assertEqual(appsupport.flatpak_status(lambda n: None, (sysrepo,), env),
                             {"installed": False, "flathub": False})


class NotificationStoreTests(unittest.TestCase):
    def test_store(self):
        s = notifications.Store(limit=3)
        a = s.add("App", 0, "", "One", "<b>Bold</b> &amp; text<br/>line", ["default", "Open", "x", "X"])
        self.assertEqual((a.id, a.body), (1, "Bold & text\nline"))
        self.assertEqual(a.actions, [("default", "Open"), ("x", "X")])
        b = s.add("App", 0, "", "Two", "", [])
        c = s.add("App", b.id, "", "Two again", "", [])
        self.assertEqual(c.id, b.id)
        self.assertEqual(len(s), 2)
        for i in range(5):
            s.add("App", 0, "", f"n{i}", "", [])
        self.assertEqual(len(s), 3)
        self.assertTrue(s.remove(s.items[0].id))
        self.assertFalse(s.remove(9999))
        self.assertEqual(len(s.clear()), 2)
        self.assertEqual(len(s), 0)
        self.assertIn("org.freedesktop.Notifications", notifications.INTROSPECTION)


class ToplevelTests(unittest.TestCase):
    def test_parse_states(self):
        import struct
        self.assertEqual(toplevels.parse_states(struct.pack("<3I", 0, 2, 3)), {0, 2, 3})
        self.assertEqual(toplevels.parse_states(b""), set())
        self.assertEqual(toplevels.parse_states(b"\x02\x00\x00\x00\x01"), {2})

    def test_protocol_xml_shipped(self):
        import xml.etree.ElementTree as ET
        root = ET.parse(os.path.join(SHELL, "protocols", toplevels.PROTO_FILE)).getroot()
        names = [i.get("name") for i in root.iter("interface")]
        self.assertEqual(names, ["zwlr_foreign_toplevel_manager_v1", "zwlr_foreign_toplevel_handle_v1"])


class IpcAndSessionTests(unittest.TestCase):
    def test_socket_round_trip(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            env = {"XDG_RUNTIME_DIR": tmp, "WAYLAND_DISPLAY": "wayland-1"}
            path = ipc.socket_path(env)
            self.assertEqual(path, os.path.join(tmp, "altura-shell-wayland-1.sock"))
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(path)
            srv.listen(1)
            got = {}

            def serve():
                conn, _ = srv.accept()
                got["cmd"] = conn.recv(100).decode()
                conn.sendall(b"pong\n")
                conn.close()
            t = threading.Thread(target=serve)
            t.start()
            self.assertEqual(ipc.send("ping", env), "pong")
            t.join(5)
            srv.close()
            self.assertEqual(got["cmd"], "ping\n")
            with self.assertRaises(ValueError):
                ipc.send("rm -rf", env)
            with self.assertRaises(OSError):
                ipc.send("ping", {"XDG_RUNTIME_DIR": tmp, "WAYLAND_DISPLAY": "none"})

    def test_ready_file_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"XDG_RUNTIME_DIR": tmp}
            path = session.write_ready(env)
            self.assertEqual(path, os.path.join(tmp, "altura-shell.ready"))
            with open(path, encoding="utf-8") as fh:
                self.assertEqual(fh.read().strip(), VERSION)
            session.clear_ready(env)
            self.assertFalse(os.path.exists(path))

    def test_runtime_dir_fallback_is_private(self):
        self.assertEqual(ipc.runtime_dir({"XDG_RUNTIME_DIR": "/run/user/1000"}), "/run/user/1000")
        with tempfile.TemporaryDirectory() as tmp:
            path = ipc.runtime_dir({}, tmp=tmp)
            self.assertEqual(path, os.path.join(tmp, "altura-%d" % os.getuid()))
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o700)
            self.assertEqual(ipc.runtime_dir({}, tmp=tmp), path)  # existing private directory: fine
            os.chmod(path, 0o777)
            with self.assertRaises(PermissionError):
                ipc.runtime_dir({}, tmp=tmp)
            os.rmdir(path)
            os.symlink(tmp, path)  # someone else could plant a symlink at the predictable path
            with self.assertRaises(PermissionError):
                ipc.runtime_dir({}, tmp=tmp)

    def test_layer_shell_preload_is_not_inherited(self):
        lib = "/usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so.0"
        env = {"LD_PRELOAD": lib, session.LAYER_SHELL_MARKER: lib, "HOME": "/home/u"}
        self.assertTrue(session.strip_layer_shell_preload(env))
        self.assertEqual(env, {"HOME": "/home/u"})
        env = {"LD_PRELOAD": lib + ":/opt/other.so", session.LAYER_SHELL_MARKER: lib}
        session.strip_layer_shell_preload(env)
        self.assertEqual(env, {"LD_PRELOAD": "/opt/other.so"})
        env = {"LD_PRELOAD": "/opt/user.so"}  # not started through bin/altura-shell: leave it alone
        self.assertFalse(session.strip_layer_shell_preload(env))
        self.assertEqual(env, {"LD_PRELOAD": "/opt/user.so"})

    def test_programs_started_by_the_shell_get_no_preload(self):
        """End to end without GTK: bin/altura-shell sets the preload and the marker; after the shell's
        strip step, children (subprocess, and the C environment that GIO launches read) have neither."""
        with tempfile.TemporaryDirectory() as tmp:
            fake_lib = os.path.join(tmp, "libgtk4-layer-shell.so.0")
            with open(fake_lib, "wb"):
                pass
            fake_python = os.path.join(tmp, "python")
            with open(fake_python, "w") as f:
                f.write('#!/bin/sh\necho "LD_PRELOAD=$LD_PRELOAD"\necho "%s=$%s"\n' % ((session.LAYER_SHELL_MARKER,) * 2))
            os.chmod(fake_python, 0o755)
            env = dict(os.environ, ALTURA_LAYER_SHELL_LIB=fake_lib, ALTURA_PYTHON=fake_python)
            env.pop("LD_PRELOAD", None)
            env.pop("ALTURA_NO_PRELOAD", None)
            out = subprocess.run(["sh", os.path.join(SHELL, "bin", "altura-shell")], env=env, capture_output=True,
                                 text=True, check=True).stdout
            seen = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
            self.assertEqual(seen.get(session.LAYER_SHELL_MARKER), fake_lib)
            self.assertEqual(seen.get("LD_PRELOAD"), fake_lib)
            code = ("import ctypes, os, subprocess, sys\n"
                    "from altura_shell import session\n"
                    "session.strip_layer_shell_preload()\n"
                    "libc = ctypes.CDLL(None); libc.getenv.restype = ctypes.c_char_p\n"
                    "print('C', libc.getenv(b'LD_PRELOAD'), libc.getenv(b'%s'))\n"
                    "print('CHILD', subprocess.run(['sh', '-c', 'echo \"[$LD_PRELOAD][$%s]\"'],"
                    " capture_output=True, text=True).stdout.strip())\n") % ((session.LAYER_SHELL_MARKER,) * 2)
            # LD_PRELOAD here names an empty file: the dynamic loader ignores it (with a warning on stderr)
            cenv = dict(os.environ, PYTHONPATH=os.path.join(SHELL, "src"), LD_PRELOAD=fake_lib,
                        **{session.LAYER_SHELL_MARKER: fake_lib})
            out = subprocess.run([sys.executable, "-c", code], env=cenv, capture_output=True, text=True,
                                 check=True).stdout
            self.assertIn("C None None", out)
            self.assertIn("CHILD [][]", out)

    def test_shell_strips_preload_before_gtk_init(self):
        with open(os.path.join(SHELL, "src", "altura_shell", "app.py"), encoding="utf-8") as fh:
            src = fh.read()
        main = src[src.index("def main("):]
        self.assertLess(main.index("session.strip_layer_shell_preload()"), main.index("Gtk.init()"))
        with open(os.path.join(SHELL, "bin", "altura-shell"), encoding="utf-8") as fh:
            self.assertIn("ALTURA_LAYER_SHELL_PRELOADED", fh.read())

    def test_settings_is_single_instance(self):
        with open(os.path.join(SHELL, "src", "altura_shell", "settings_app.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("NON_UNIQUE", src)
        self.assertIn("HANDLES_COMMAND_LINE", src)

    def test_wallpapers(self):
        wp = os.path.join(SHELL, "data", "wallpapers")
        designs = session.wallpaper_designs(wp)
        self.assertEqual(sorted(designs), ["altura-glass-dark", "altura-glass-dusk", "altura-glass-light"])
        for paths in designs.values():
            self.assertEqual(len(paths), 3)
        dark = designs["altura-glass-dark"]
        self.assertTrue(session.pick_variant(dark, 1920, 1080).endswith("3840x2160.jpg"))
        self.assertTrue(session.pick_variant(dark, 1280, 800).endswith("2560x1600.jpg"))
        self.assertTrue(session.pick_variant(dark, 1080, 2340).endswith("1080x2400.jpg"))
        self.assertEqual(session.swaybg_argv("/nonexistent.jpg"), ["swaybg", "-c", session.FALLBACK_COLOR])
        self.assertEqual(session.swaybg_argv(dark[0])[:3], ["swaybg", "-m", "fill"])
        self.assertTrue(config.BUILTIN["wallpaper"].startswith("/usr/share/altura/wallpapers/altura-glass-dark"))

    def test_apply_appearance_runs_gsettings(self):
        calls = []
        session.apply_appearance(dict(config.BUILTIN, accent="rose", color_scheme="light"),
                                 run=lambda argv, **kw: calls.append(argv))
        self.assertTrue(all(c[0] == "gsettings" for c in calls))
        self.assertIn("pink", calls[-1])


class ThemeTests(unittest.TestCase):
    def test_css_is_balanced_for_every_combination(self):
        from altura_shell import theme
        for accent in config.ACCENTS:
            for scheme in ("dark", "light"):
                for tablet in (False, True):
                    css = theme.shell_css(accent, scheme, tablet)
                    self.assertEqual(css.count("{"), css.count("}"))
                    self.assertIn(config.ACCENTS[accent], css)
                    self.assertNotIn("{px", css)
        self.assertIn("rgba(61, 139, 255, 0.5)", theme.rgba("#3D8BFF", 0.5))


if __name__ == "__main__":
    unittest.main()

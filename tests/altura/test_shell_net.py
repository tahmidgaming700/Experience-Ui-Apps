"""Unit tests for the Wi-Fi (netctl) and Bluetooth (btctl) backends of altura-shell, with fake runners:
nmcli terse parsing, security detection, merging, connect command construction (no secrets on the
command line), error mapping, rfkill and missing-driver detection, bluetoothctl parsing.
No GTK, no display, no network, no NetworkManager.

  python3 -m unittest discover -s tests/altura -p 'test_shell_net.py' -v
"""
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "altura", "shell", "src"))

from altura_shell import btctl, controls, netctl  # noqa: E402
from altura_shell.netctl import Result  # noqa: E402

WIFI_LIST = "\n".join([
    # IN-USE:BSSID:SSID:CHAN:FREQ:RATE:SIGNAL:SECURITY:DEVICE  (nmcli -t -e yes)
    r"*:AA\:BB\:CC\:00\:00\:01:Home Net:6:2437 MHz:130 Mbit/s:62:WPA2:wlan0",
    r" :AA\:BB\:CC\:00\:00\:02:Home Net:44:5220 MHz:540 Mbit/s:80:WPA2:wlan0",
    r" :AA\:BB\:CC\:00\:00\:03:Cafe\: Free\\Wifi:1:2412 MHz:54 Mbit/s:40::wlan0",
    r" :AA\:BB\:CC\:00\:00\:04::11:2462 MHz:54 Mbit/s:70:WPA2:wlan0",
    r" :AA\:BB\:CC\:00\:00\:05:Office:36:5180 MHz:270 Mbit/s:55:WPA2 802.1X:wlan0",
    r" :AA\:BB\:CC\:00\:00\:06:NewRouter:149:5745 MHz:866 Mbit/s:90:WPA3:wlan0",
    r" :AA\:BB\:CC\:00\:00\:07:Mixed:1:2412 MHz:130 Mbit/s:30:WPA2 WPA3:wlan0",
    r" :AA\:BB\:CC\:00\:00\:08:Airport:6:2437 MHz:54 Mbit/s:20:OWE:wlan0",
    r" :AA\:BB\:CC\:00\:00\:09:Old:6:2437 MHz:54 Mbit/s:15:WEP:wlan0",
    r" :AA\:BB\:CC\:00\:00\:0A:Legacy:6:2437 MHz:54 Mbit/s:35:WPA1 WPA2:wlan0",
    r" :AA\:BB\:CC\:00\:00\:0B:SixG:37:6135 MHz:1200 Mbit/s:45:WPA3:wlan0",
    r" :AA\:BB\:CC\:00\:00\:0C:--:6:2437 MHz:54 Mbit/s:10:--:wlan0",
    "",
])

LSPCI = """\
02:00.0 Network controller [0280]: Broadcom Inc. and subsidiaries BCM43142 802.11b/g/n [14e4:4365] (rev 01)
\tSubsystem: Example Maker Device [1025:0806]
\tKernel modules: bcma
03:00.0 Network controller [0280]: Qualcomm Atheros QCA9565 / AR9565 Wireless Network Adapter [168c:0036] (rev 01)
\tSubsystem: Example Maker Device [1025:0807]
\tKernel driver in use: ath9k
\tKernel modules: ath9k
04:00.0 Network controller [0280]: Example Wireless Chip [abcd:1234]
\tSubsystem: Example Maker Device [1025:0808]
"""


class FakeRunner:
    """Answers argv by the first matching (predicate, Result) rule; records every call."""

    def __init__(self, rules=()):
        self.rules = list(rules)
        self.calls = []
        self.files_seen = {}

    def add(self, match, rc=0, out="", err="", hook=None):
        self.rules.append((match, Result(rc, out, err), hook))
        return self

    def __call__(self, argv, timeout=None, input=None):  # noqa: A002
        self.calls.append(list(argv))
        joined = " ".join(argv)
        for match, res, hook in self.rules:
            if (callable(match) and match(argv)) or (isinstance(match, str) and match in joined):
                if hook:
                    hook(argv)
                return res
        return Result(127, "", f"{argv[0]}: command not found")


def make_sysfs(tmp, rfkill=(), ifaces=None):
    base = os.path.join(tmp, "class", "rfkill")
    os.makedirs(base, exist_ok=True)
    for i, (typ, name, soft, hard) in enumerate(rfkill):
        d = os.path.join(base, f"rfkill{i}")
        os.makedirs(d)
        for f, v in (("type", typ), ("name", name), ("soft", str(int(soft))), ("hard", str(int(hard)))):
            with open(os.path.join(d, f), "w") as fh:
                fh.write(v + "\n")
    for iface, driver in (ifaces or {}).items():
        drv = os.path.join(tmp, "bus", "pci", "drivers", driver)
        os.makedirs(drv, exist_ok=True)
        dev = os.path.join(tmp, "class", "net", iface, "device")
        os.makedirs(dev, exist_ok=True)
        os.symlink(drv, os.path.join(dev, "driver"))
    return tmp


class TerseParsing(unittest.TestCase):
    def test_split_terse_escapes(self):
        self.assertEqual(netctl.split_terse(r"a\:b:c\\d:"), ["a:b", "c\\d", ""])
        self.assertEqual(netctl.split_field_value(r"IP4.DNS[2]:fe80\:\:1"), ("IP4.DNS", "fe80::1"))

    def test_wifi_list_merge_hidden_and_order(self):
        nets, hidden = netctl.parse_wifi_list(WIFI_LIST, saved_ssids=["Old"])
        ssids = [n["ssid"] for n in nets]
        self.assertEqual(hidden, 2)                      # empty SSID and "--"
        self.assertEqual(ssids.count("Home Net"), 1)     # two access points merged
        self.assertEqual(ssids[0], "Home Net")           # in use first
        self.assertEqual(ssids[1], "Old")                # then saved
        home = nets[0]
        self.assertTrue(home["in_use"])
        self.assertEqual(home["signal"], 62)             # the access point in use is kept
        self.assertEqual(home["bands"], {"2.4 GHz", "5 GHz"})
        self.assertEqual(home["ap_count"], 2)
        self.assertIn("Cafe: Free\\Wifi", ssids)         # escaped ':' and '\\'
        self.assertEqual(home["bssid"], "AA:BB:CC:00:00:01")
        neighbours = netctl.parse_wifi_list(WIFI_LIST.replace("*:", " :"))[0]
        self.assertEqual(neighbours[0]["signal"], 90)    # nothing in use: strongest first
        self.assertEqual(next(n for n in neighbours if n["ssid"] == "Home Net")["signal"], 80)
        rest = [n["signal"] for n in nets[2:]]
        self.assertEqual(rest, sorted(rest, reverse=True))

    def test_security_kinds(self):
        nets = {n["ssid"]: n for n in netctl.parse_wifi_list(WIFI_LIST)[0]}
        kinds = {s: nets[s]["security"]["kind"] for s in nets}
        self.assertEqual(kinds["Home Net"], "wpa-psk")
        self.assertEqual(kinds["Cafe: Free\\Wifi"], "open")
        self.assertEqual(kinds["Office"], "enterprise")
        self.assertEqual(kinds["NewRouter"], "wpa3")
        self.assertEqual(kinds["Mixed"], "wpa2-wpa3")
        self.assertEqual(kinds["Airport"], "owe")
        self.assertEqual(kinds["Old"], "wep")
        self.assertEqual(nets["Legacy"]["security"]["label"], "WPA/WPA2")
        self.assertEqual(nets["SixG"]["band"], "6 GHz")
        self.assertFalse(nets["Airport"]["security"]["needs_password"])
        self.assertFalse(nets["Airport"]["security"]["secure"])
        self.assertTrue(nets["Office"]["security"]["needs_password"])
        self.assertEqual(netctl.parse_security("--")["kind"], "open")
        self.assertEqual(netctl.parse_security("WPA3 802.1X")["label"], "WPA3 Enterprise")

    def test_radio(self):
        r = netctl.parse_radio("enabled:disabled:enabled:enabled\n")
        self.assertEqual((r["wifi_hw"], r["wifi"]), (True, False))
        r = netctl.parse_radio("missing:enabled:missing:enabled\n")
        self.assertIsNone(r["wifi_hw"])
        self.assertTrue(r["wifi_hw_missing"])

    def test_saved_and_ssid_records(self):
        text = "\n".join([
            r"Home Net:11111111-1111-1111-1111-111111111111:802-11-wireless:yes:yes:wlan0:1700000000",
            r"Wired connection 1:22222222-2222-2222-2222-222222222222:802-3-ethernet:yes:no::1600000000",
            r"Work 1:33333333-3333-3333-3333-333333333333:802-11-wireless:yes:no::1650000000",
        ])
        saved = netctl.parse_saved(text)
        self.assertEqual([p["name"] for p in saved], ["Home Net", "Work 1"])
        recs = netctl.parse_ssid_records("\n".join([
            "connection.uuid:33333333-3333-3333-3333-333333333333",
            r"802-11-wireless.ssid:Work\: Guest",
            "802-11-wireless.hidden:yes",
            "connection.uuid:11111111-1111-1111-1111-111111111111",
            "802-11-wireless.ssid:Home Net",
            "802-11-wireless.hidden:no",
        ]))
        self.assertEqual(recs["33333333-3333-3333-3333-333333333333"], {"ssid": "Work: Guest", "hidden": True})
        self.assertFalse(recs["11111111-1111-1111-1111-111111111111"]["hidden"])

    def test_device_show(self):
        d = netctl.parse_device_show("\n".join([
            "GENERAL.CONNECTION:Home Net", "GENERAL.STATE:100 (connected)",
            r"GENERAL.HWADDR:AA\:BB\:CC\:DD\:EE\:FF",
            "IP4.ADDRESS[1]:192.168.1.23/24", "IP4.GATEWAY:192.168.1.1",
            "IP4.DNS[1]:192.168.1.1", "IP4.DNS[2]:9.9.9.9",
            r"IP6.ADDRESS[1]:fe80\:\:1/64", "IP6.GATEWAY:--",
        ]))
        self.assertEqual(d["ip4"], ["192.168.1.23/24"])
        self.assertEqual(d["gateway"], "192.168.1.1")
        self.assertEqual(d["dns"], ["192.168.1.1", "9.9.9.9"])
        self.assertEqual(d["ip6"], ["fe80::1/64"])
        self.assertEqual(d["hwaddr"], "AA:BB:CC:DD:EE:FF")

    def test_old_controls_api_still_works(self):
        self.assertEqual(controls.parse_nmcli_devices("wifi:connected:Home\\: Net\n")["connection"], "Home: Net")
        self.assertEqual(controls.network_icon("wifi", 80), "network-wireless-signal-excellent-symbolic")
        self.assertEqual(controls.nmcli_set_wifi(True), ["nmcli", "radio", "wifi", "on"])


class Diagnostics(unittest.TestCase):
    def test_lspci_missing_driver(self):
        devs = netctl.parse_lspci(LSPCI)
        self.assertEqual([d["pci_id"] for d in devs], ["14e4:4365", "168c:0036", "abcd:1234"])
        self.assertEqual(devs[0]["driver"], "")
        self.assertEqual(devs[0]["modules"], ["bcma"])
        self.assertEqual(devs[1]["driver"], "ath9k")
        msg = netctl.missing_driver_message(devs[0])
        self.assertIn("Wi-Fi hardware found but no driver loaded", msg)
        self.assertIn("14e4:4365", msg)
        self.assertIn("broadcom-sta-dkms", msg)
        self.assertIn("no driver for it", netctl.missing_driver_message(devs[2]))
        self.assertIn("no driver for it", msg)          # bcma is a bus driver, not a Wi-Fi driver
        with_wl = dict(devs[0], modules=["bcma", "wl"])
        self.assertIn("matching module (wl)", netctl.missing_driver_message(with_wl))

    def test_rfkill(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_sysfs(tmp, [("wlan", "phy0", False, True), ("bluetooth", "hci0", True, False)])
            ents = netctl.read_rfkill(tmp)
            w = netctl.rfkill_summary(ents, "wlan")
            self.assertTrue(w["hard"])
            self.assertIn("Wi-Fi is turned off by a hardware switch or key", w["message"])
            b = netctl.rfkill_summary(ents, "bluetooth")
            self.assertTrue(b["soft"])
            self.assertFalse(b["hard"])
            self.assertTrue(netctl.airplane_from_rfkill(ents))
        self.assertEqual(netctl.read_rfkill("/nonexistent"), [])
        self.assertFalse(netctl.airplane_from_rfkill([]))

    def test_hardware_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_sysfs(tmp, [("wlan", "phy0", False, False)], ifaces={"wlp3s0": "ath9k"})
            run = FakeRunner().add("lspci", out=LSPCI).add(
                "device", out="wlp3s0:wifi:disconnected:\nlo:loopback:connected (externally):lo\n")
            rep = netctl.NetCtl(run, sysfs=tmp).hardware()
            self.assertEqual(rep["devices"][0]["driver"], "ath9k")
            self.assertEqual([d["pci_id"] for d in rep["missing"]], ["14e4:4365", "abcd:1234"])
            self.assertTrue(any("14e4:4365" in m for m in rep["messages"]))
            self.assertIn(["lspci", "-nnk", "-d", "::0280"], run.calls)

    NOTE = ("state=platform-hard-block\nplatform_rfkill=example-wireless\nplatform_driver=example-wmi\n"
            "platform_module=example_wmi\nphy=phy0\nphy_hard=0\nphy_soft=0\naction=none\n"
            "message=The laptop's firmware driver (example-wmi) reports the Wi-Fi radio as switched off by "
            "hardware, but the Wi-Fi card itself is not switched off.\n"
            "fix=Try once: start with the kernel argument altura.rfkill_quirk=unload (press E in the boot menu).\n")

    def test_rfkill_note_replaces_hardware_switch_advice(self):
        """Review finding: in the platform-switch case the list told the user to press a key and never
        mentioned the misreporting driver that altura-rfkill-check found at boot."""
        with tempfile.TemporaryDirectory() as tmp:
            make_sysfs(tmp, [("wlan", "example-wireless", False, True), ("wlan", "phy0", False, False)],
                       ifaces={"wlp3s0": "ath9k"})
            note = os.path.join(tmp, "rfkill-note")
            with open(note, "w") as f:
                f.write(self.NOTE)
            run = FakeRunner().add("lspci", out="").add("device", out="wlp3s0:wifi:unavailable:\n").add(
                "radio", out="disabled:disabled:missing:enabled\n")
            ctl = netctl.NetCtl(run, sysfs=tmp, rfkill_note=note)
            rep = ctl.hardware()
            self.assertTrue(rep["rfkill"]["hard"])
            self.assertEqual(rep["rfkill"]["quirk"]["platform_module"], "example_wmi")
            self.assertIn("firmware driver (example-wmi)", rep["rfkill"]["message"])
            self.assertIn("altura.rfkill_quirk=unload", rep["rfkill"]["message"])
            self.assertNotIn("Use the wireless switch", rep["rfkill"]["message"])
            self.assertIn("altura.rfkill_quirk=unload", ctl.radio()["rfkill"]["message"])
            # no note: the generic advice
            rep2 = netctl.NetCtl(run, sysfs=tmp, rfkill_note=os.path.join(tmp, "none")).hardware()
            self.assertIn("hardware switch or key", rep2["rfkill"]["message"])
            self.assertNotIn("quirk", rep2["rfkill"])
            # a note but nothing hard-blocked any more (e.g. the module was unloaded): nothing changes
            ok = netctl.rfkill_summary([{"type": "wlan", "hard": False, "soft": False}])
            self.assertIs(netctl.apply_rfkill_note(ok, netctl.read_rfkill_note(note)), ok)
            # other or broken note contents are ignored
            with open(note, "w") as f:
                f.write("state=other\nmessage=x\n")
            self.assertIsNone(netctl.read_rfkill_note(note))
            with open(note, "w") as f:
                f.write("garbage without equals\n")
            self.assertIsNone(netctl.read_rfkill_note(note))

    def test_rfkill_note_keys_match_the_boot_script(self):
        script = os.path.join(REPO, "altura", "rootfs", "overlay", "usr", "libexec", "altura",
                              "altura-rfkill-check")
        with open(script) as f:
            text = f.read()
        self.assertIn(netctl.RFKILL_NOTE.rsplit("/", 1)[1], text)
        self.assertIn('RUN=${ALTURA_RUN_DIR:-' + netctl.RFKILL_NOTE.rsplit("/", 1)[0] + '}', text)
        for key in ("state=platform-hard-block", "message=", "fix=", "platform_module="):
            self.assertIn(f'echo "{key}', text)

    def test_wifi_state(self):
        self.assertEqual(netctl.wifi_state({"error_kind": "service", "devices": []}), "service")
        self.assertEqual(netctl.wifi_state({"radio": {"wifi": True}, "devices": []}), "nohw")
        self.assertEqual(netctl.wifi_state({"radio": {"wifi": False, "wifi_hw": False},
                                            "devices": [{"type": "wifi"}]}), "hardblock")
        self.assertEqual(netctl.wifi_state({"radio": {"wifi": False, "wifi_hw": True},
                                            "devices": [{"type": "wifi"}]}), "off")
        self.assertEqual(netctl.wifi_state({"radio": {"wifi": True, "wifi_hw": True},
                                            "devices": [{"type": "wifi"}]}), "list")


class Errors(unittest.TestCase):
    def test_mapping(self):
        cases = {
            "Error: Connection activation failed: Secrets were required, but not provided.": "auth",
            "Error: 802-11-wireless-security.psk: property is invalid.": "auth",
            "Error: No network with SSID 'Foo' found.": "notfound",
            "Error: Connection activation failed: IP configuration could not be reserved "
            "(no available address, timeout, etc.).": "ip",
            "Error: NetworkManager is not running.": "service",
            "Error: Not authorized to control networking.": "auth-admin",
            "Error: Timeout expired (45 seconds)": "timeout",
            "nmcli: command not found": "missing",
        }
        for text, kind in cases.items():
            self.assertEqual(netctl.friendly_error(text)[1], kind, text)
        msg, kind = netctl.friendly_error("Error: something odd happened")
        self.assertEqual(kind, "error")
        self.assertIn("something odd happened", msg)
        self.assertNotIn("Error:", msg)

    def test_password_validation(self):
        self.assertIsNotNone(netctl.validate_password("wpa-psk", "short"))
        self.assertIsNone(netctl.validate_password("wpa-psk", "longenough"))
        self.assertIsNone(netctl.validate_password("wpa3", "a" * 64))
        self.assertIsNotNone(netctl.validate_password("wpa-psk", "x" * 64))
        self.assertEqual(netctl.wep_key_type("abcde"), "key")
        self.assertEqual(netctl.wep_key_type("0123456789"), "key")
        self.assertEqual(netctl.wep_key_type("my passphrase"), "key")   # 13 characters
        self.assertEqual(netctl.wep_key_type("longer passphrase"), "passphrase")


UUID = "12345678-1234-1234-1234-123456789abc"


class Connect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        for n in os.listdir(self.tmp):
            os.unlink(os.path.join(self.tmp, n))
        os.rmdir(self.tmp)

    def runner(self, up_rc=0, up_err="", saved=""):
        run = FakeRunner()
        seen = {}

        def capture(argv):
            if "passwd-file" in argv:
                path = argv[argv.index("passwd-file") + 1]
                st = os.stat(path)
                with open(path) as f:
                    seen["file"] = (oct(st.st_mode & 0o777), f.read())
        run.add(lambda a: a[1:3] == ["connection", "add"], out=f"Connection 'x' ({UUID}) successfully added.\n")
        run.add(lambda a: "up" in a, rc=up_rc, err=up_err, hook=capture)
        run.add(lambda a: a[1:3] == ["connection", "delete"])
        run.add(lambda a: a[-2:] == ["connection", "show"], out=saved)
        run.add(lambda a: "connection" in a and "show" in a, out="")
        run.seen = seen
        return run

    def test_new_network_secret_via_passwd_file(self):
        run = self.runner()
        ctl = netctl.NetCtl(run, secret_dir=self.tmp)
        self.assertEqual(ctl.connect("Home: Net", "hunter22secret", security="wpa-psk"), UUID)
        for argv in run.calls:
            self.assertNotIn("hunter22secret", " ".join(argv))      # never on a command line
        add = next(a for a in run.calls if a[1:3] == ["connection", "add"])
        self.assertEqual(add[add.index("ssid") + 1], "Home: Net")
        self.assertEqual(add[add.index("wifi-sec.key-mgmt") + 1], "wpa-psk")
        up = next(a for a in run.calls if "up" in a)
        self.assertEqual(up[up.index("uuid") + 1], UUID)
        self.assertEqual(run.seen["file"], ("0o600", "802-11-wireless-security.psk:hunter22secret\n"))
        self.assertEqual(os.listdir(self.tmp), [])                    # secret file removed

    def test_wrong_password_removes_new_profile(self):
        err = "Error: Connection activation failed: Secrets were required, but not provided."
        run = self.runner(up_rc=4, up_err=err)
        ctl = netctl.NetCtl(run, secret_dir=self.tmp)
        with self.assertRaises(netctl.NetError) as cm:
            ctl.connect("Cafe", "wrongpassword", security="wpa2-wpa3")
        self.assertEqual(cm.exception.kind, "auth")
        self.assertIn(["nmcli", "connection", "delete", "uuid", UUID], run.calls)
        self.assertEqual(os.listdir(self.tmp), [])

    def test_saved_network_uses_profile(self):
        saved = rf"Home:{UUID}:802-11-wireless:yes:no::1700000000" + "\n"
        run = self.runner(saved=saved)
        ctl = netctl.NetCtl(run, secret_dir=self.tmp)
        ctl.connect("Home")
        self.assertFalse(any(a[1:3] == ["connection", "add"] for a in run.calls))
        up = next(a for a in run.calls if "up" in a)
        self.assertNotIn("passwd-file", up)
        self.assertEqual(up[up.index("uuid") + 1], UUID)

    def test_short_password_rejected_before_running(self):
        run = self.runner()
        with self.assertRaises(netctl.NetError):
            netctl.NetCtl(run, secret_dir=self.tmp).connect("X", "short", security="wpa-psk")
        self.assertEqual(run.calls, [])

    def test_profile_argv(self):
        a = netctl.add_profile_argv("Hid", "wpa3", hidden=True)
        self.assertIn("802-11-wireless.hidden", a)
        self.assertEqual(a[a.index("wifi-sec.key-mgmt") + 1], "sae")
        a = netctl.add_profile_argv("Corp", "enterprise", username="jo")
        self.assertEqual(a[a.index("802-1x.identity") + 1], "jo")
        self.assertNotIn("wifi-sec.key-mgmt", netctl.add_profile_argv("Open", "open"))
        self.assertEqual(netctl.secret_lines("enterprise", "pw"), ["802-1x.password:pw"])
        self.assertEqual(netctl.secret_lines("wep", "abcde"), ["802-11-wireless-security.wep-key0:abcde"])
        self.assertEqual(netctl.secret_lines("owe", "x"), [])

    @staticmethod
    def nm_unescape(value):
        """Model of NetworkManager 1.52 nm_utils_buf_utf8safe_unescape(..., STRIP_SPACES), which
        nmcli applies to every passwd-file value."""
        sp = " \t\n\v\f\r"
        value = value.lstrip(sp)
        out, keep, i = [], 0, 0
        ctrl = {"b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}
        while i < len(value):
            ch = value[i]
            if ch != "\\" or i + 1 == len(value):
                out.append(ch)
                i += 1
                if ch not in sp:
                    keep = len(out)
                continue
            nxt = value[i + 1]
            if nxt in "01234567":
                j = i + 1
                while j < len(value) and j < i + 4 and value[j] in "01234567":
                    j += 1
                out.append(chr(int(value[i + 1:j], 8)))
                i = j
            else:
                out.append(ctrl.get(nxt, nxt))
                i += 2
            keep = len(out)
        return "".join(out[:keep])

    def test_secret_escaping_round_trips_through_nmcli(self):
        """Review finding: 'Ab\\cd1234' reached NetworkManager as 'Abcd1234' and surrounding
        spaces were dropped, so the right password failed as 'wrong password'."""
        for pw in ["Ab\\cd1234", " pass word ", "\tlead tab", "trail\\", "\\\\x\\041",
                   "plain-123", "colon:inside", "ümlaut pass", "   ", "a\nb"]:
            for kind, key in (("wpa-psk", "802-11-wireless-security.psk"),
                              ("wep", "802-11-wireless-security.wep-key0"),
                              ("enterprise", "802-1x.password")):
                (line,) = netctl.secret_lines(kind, pw)
                self.assertNotIn("\n", line)
                k, v = line.split(":", 1)
                self.assertEqual(k, key)
                self.assertEqual(self.nm_unescape(v), pw, repr(pw))
        self.assertEqual(netctl.passwd_file_escape("Ab\\cd"), "Ab\\\\cd")
        self.assertEqual(netctl.passwd_file_escape(" a b "), "\\040a b\\040")
        self.assertEqual(netctl.passwd_file_escape("plain"), "plain")

    def test_hidden_open_and_wep_key_type(self):
        run = self.runner()
        ctl = netctl.NetCtl(run, secret_dir=self.tmp)
        ctl.connect("Secret", None, hidden=True)
        add = next(a for a in run.calls if a[1:3] == ["connection", "add"])
        self.assertIn("802-11-wireless.hidden", add)
        run2 = self.runner()
        netctl.NetCtl(run2, secret_dir=self.tmp).connect("Old", "abcde", security="wep")
        add = next(a for a in run2.calls if a[1:3] == ["connection", "add"])
        self.assertEqual(add[add.index("wifi-sec.wep-key-type") + 1], "key")


class Snapshot(unittest.TestCase):
    def test_full_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_sysfs(tmp, [("wlan", "phy0", False, False)], ifaces={"wlan0": "iwlwifi"})
            run = FakeRunner()
            run.add(lambda a: a[-1] == "radio", out="enabled:enabled:missing:enabled\n")
            run.add(lambda a: a[-1] == "device" and "-f" in a,
                    out="wlan0:wifi:connected:Home Net\nenp2s0:ethernet:unavailable:\n")
            run.add(lambda a: a[-2:] == ["connection", "show"],
                    out=f"Home Net:{UUID}:802-11-wireless:yes:yes:wlan0:1700000000\n")
            run.add(lambda a: "connection" in a and "show" in a,
                    out=f"connection.uuid:{UUID}\n802-11-wireless.ssid:Home Net\n802-11-wireless.hidden:no\n")
            run.add(lambda a: "list" in a, out=WIFI_LIST)
            run.add(lambda a: "show" in a and "device" in a,
                    out="GENERAL.CONNECTION:Home Net\nIP4.ADDRESS[1]:10.0.0.5/24\nIP4.GATEWAY:10.0.0.1\n")
            snap = netctl.NetCtl(run, sysfs=tmp).snapshot()
            self.assertIsNone(snap["error"])
            self.assertEqual(netctl.wifi_state(snap), "list")
            self.assertEqual(snap["networks"][0]["uuid"], UUID)
            self.assertTrue(snap["networks"][0]["saved"])
            cur = snap["current"]
            self.assertEqual(cur["ssid"], "Home Net")
            self.assertEqual(cur["ip4"], ["10.0.0.5/24"])
            self.assertEqual(cur["band"], "2.4 GHz")
            self.assertEqual(snap["devices"][0]["driver"], "iwlwifi")

    def test_nm_not_running(self):
        run = FakeRunner().add("nmcli", rc=8, err="Error: NetworkManager is not running.\n")
        snap = netctl.NetCtl(run, sysfs="/nonexistent").snapshot()
        self.assertEqual(snap["error_kind"], "service")
        self.assertEqual(netctl.wifi_state(snap), "service")

    def test_airplane_uses_rfkill_then_nmcli(self):
        run = FakeRunner().add("rfkill", rc=1, err="rfkill: cannot open /dev/rfkill").add("nmcli radio all")
        netctl.NetCtl(run).set_airplane(True)
        self.assertEqual(run.calls[-1], ["nmcli", "radio", "all", "off"])
        run = FakeRunner().add("rfkill").add("nmcli")
        netctl.NetCtl(run).set_airplane(False)
        self.assertEqual(run.calls, [["rfkill", "unblock", "all"], ["nmcli", "radio", "wifi", "on"]])

    def test_default_runner_missing_program_and_timeout(self):
        self.assertEqual(netctl.default_runner(["/nonexistent/prog"]).rc, 127)
        self.assertEqual(netctl.default_runner(["sleep", "5"], timeout=0.2).rc, 124)


BT_SHOW = """\
Controller 00:1A:7D:DA:71:13 (public)
\tName: altura
\tAlias: altura
\tPowered: yes
\tDiscoverable: no
\tPairable: yes
\tDiscovering: no
\tPowerState: on
"""
BT_DEVICES = """\
[NEW] Device 11:22:33:44:55:66 Example Buds
Device 11:22:33:44:55:66 Example Buds
Device AA:BB:CC:DD:EE:01 Example Mouse
Device 7C:00:00:00:00:02 7C-00-00-00-00-02
"""
BT_INFO = {
    "11:22:33:44:55:66": "Device 11:22:33:44:55:66 (public)\n\tName: Example Buds\n\tAlias: Example Buds\n"
                         "\tIcon: audio-headphones\n\tPaired: yes\n\tBonded: yes\n\tTrusted: yes\n"
                         "\tConnected: yes\n\tBattery Percentage: 0x50 (80)\n",
    "AA:BB:CC:DD:EE:01": "Device AA:BB:CC:DD:EE:01 (random)\n\tName: Example Mouse\n\tIcon: input-mouse\n"
                         "\tPaired: no\n\tTrusted: no\n\tConnected: no\n",
    "7C:00:00:00:00:02": "Device 7C:00:00:00:00:02 (random)\n\tPaired: no\n\tConnected: no\n",
}


class Bluetooth(unittest.TestCase):
    def runner(self):
        run = FakeRunner()
        run.add(lambda a: a[1:] == ["show"], out=BT_SHOW)
        run.add(lambda a: a[1:] == ["devices"], out=BT_DEVICES)
        for mac, text in BT_INFO.items():
            run.add(lambda a, m=mac: a[1:] == ["info", m], out=text)
        run.add(lambda a: "pair" in a, out="Attempting to pair with AA:BB:CC:DD:EE:01\nPairing successful\n")
        run.add(lambda a: "trust" in a, out="Changing AA:BB:CC:DD:EE:01 trust succeeded\n")
        run.add(lambda a: "connect" in a, out="Attempting to connect\nConnection successful\n")
        return run

    def test_parsing(self):
        st = btctl.parse_show("\x1b[0;94m" + BT_SHOW + "\x1b[0m")
        self.assertTrue(st["present"] and st["powered"])
        self.assertEqual(st["address"], "00:1A:7D:DA:71:13")
        self.assertFalse(btctl.parse_show("No default controller available\n")["present"])
        self.assertEqual(len(btctl.parse_devices(BT_DEVICES)), 3)
        info = btctl.parse_info(BT_INFO["11:22:33:44:55:66"])
        self.assertEqual((info["paired"], info["connected"], info["battery"]), (True, True, 80))
        self.assertEqual(btctl.device_icon("input-mouse")[0], "input-mouse-symbolic")
        self.assertEqual(btctl.device_icon("weird")[0], "bluetooth-symbolic")
        empty = btctl.parse_info("Device 7C:00:00:00:00:02 (random)\n\tName: \n\tAlias: \n\tPaired: no\n")
        self.assertEqual((empty["name"], empty["alias"]), ("", ""))   # empty values do not swallow the next line

    def test_devices_sorted(self):
        devs = btctl.BtCtl(self.runner(), sysfs="/nonexistent").devices()
        self.assertEqual([d["name"] for d in devs][:2], ["Example Buds", "Example Mouse"])
        self.assertTrue(devs[0]["connected"])
        self.assertEqual(devs[0]["type"], "Headphones")
        self.assertTrue(devs[2]["unnamed"])

    def test_pair_trust_connect(self):
        run = self.runner()
        btctl.BtCtl(run, sysfs="/nonexistent").pair_and_connect("AA:BB:CC:DD:EE:01")
        verbs = [next(x for x in ("pair", "trust", "connect") if x in a) for a in run.calls]
        self.assertEqual(verbs, ["pair", "trust", "connect"])
        self.assertIn("NoInputNoOutput", run.calls[0])

    def test_errors(self):
        run = FakeRunner().add("pair", rc=1, out="Failed to pair: org.bluez.Error.AuthenticationFailed\n")
        with self.assertRaises(btctl.BtError) as cm:
            btctl.BtCtl(run, sysfs="/nonexistent").pair_and_connect("AA:BB:CC:DD:EE:01")
        self.assertEqual(cm.exception.kind, "auth")
        # bluetoothctl sometimes exits 0 after printing a failure
        run = FakeRunner().add("connect", rc=0, out="Failed to connect: org.bluez.Error.Failed "
                                                    "br-connection-page-timeout\n")
        with self.assertRaises(btctl.BtError) as cm:
            btctl.BtCtl(run, sysfs="/nonexistent").connect("AA:BB:CC:DD:EE:01")
        self.assertEqual(cm.exception.kind, "timeout")

    def test_snapshot_and_state(self):
        snap = btctl.BtCtl(self.runner(), sysfs="/nonexistent").snapshot()
        self.assertEqual(btctl.bt_state(snap), "list")
        run = FakeRunner().add("show", rc=1, out="No default controller available\n")
        snap = btctl.BtCtl(run, sysfs="/nonexistent").snapshot()
        self.assertEqual(btctl.bt_state(snap), "nohw")
        run = FakeRunner().add("show", rc=124, err="timed out")
        snap = btctl.BtCtl(run, sysfs="/nonexistent").snapshot()
        self.assertEqual(btctl.bt_state(snap), "service")

    def test_power_on_unblocks_soft_rfkill(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_sysfs(tmp, [("bluetooth", "hci0", True, False)])
            run = FakeRunner().add("rfkill").add("power", out="Changing power on succeeded\n")
            btctl.BtCtl(run, sysfs=tmp).set_powered(True)
            self.assertEqual(run.calls[0], ["rfkill", "unblock", "bluetooth"])
        with tempfile.TemporaryDirectory() as tmp:
            make_sysfs(tmp, [("bluetooth", "hci0", False, True)])
            with self.assertRaises(btctl.BtError):
                btctl.BtCtl(FakeRunner(), sysfs=tmp).set_powered(True)


class NoSecretsOrNamesInSource(unittest.TestCase):
    def test_sources_do_not_pass_password_argument(self):
        src = os.path.join(REPO, "altura", "shell", "src", "altura_shell", "netctl.py")
        with open(src) as f:
            text = f.read()
        # "nmcli device wifi connect SSID password PW" would show the password in ps
        self.assertIsNone(re.search(r'"password",\s*password', text))


if __name__ == "__main__":
    unittest.main()


class QuickSettingsTileBeforeFirstSnapshot(unittest.TestCase):
    """Until the first Wi-Fi snapshot arrives, the Wi-Fi tile uses the shell's status poll: it must
    show a Wi-Fi connection's name only (seen in QEMU: "Wired connection 1" on the Wi-Fi tile of a
    machine without Wi-Fi)."""
    def test_wired_name_not_on_wifi_tile(self):
        path = os.path.join(REPO, "altura", "shell", "src", "altura_shell", "ui", "flyouts.py")
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        block = src[src.index("if self.wifi_list.snap is None:"):]
        block = block[:block.index("self.dark[0]")]
        self.assertIn('st.get("network_kind") == "wifi"', block)
        self.assertNotIn('set_label(st.get("network_name")', block)

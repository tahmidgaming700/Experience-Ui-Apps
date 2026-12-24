"""Bluetooth control for the Altura OS shell and Settings, through BlueZ's bluetoothctl.

Plain Python with an injectable runner (argv, timeout, input) -> Result like netctl; methods block,
so the UI calls them from a worker thread. bluetoothctl is used in its one-shot command mode
("bluetoothctl power on", "bluetoothctl --timeout 8 scan on", ...), which BlueZ 5.82 supports.

Pairing registers a NoInputNoOutput agent ("just works" pairing): mice, headphones, speakers and most
game controllers pair like that. Devices that require typing a PIN (some keyboards) need a full
pairing agent; for those the error message points to bluetoothctl in a terminal.
"""
import re

from .netctl import TIMEOUT, Result, default_runner, read_rfkill, rfkill_summary  # noqa: F401

BTCTL = "bluetoothctl"
SCAN_SECONDS = 8
PAIR_TIMEOUT = 30
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x01|\x02|\r")
MAC = r"[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}"

# BlueZ "Icon" property -> (symbolic icon, type label)
ICONS = {
    "audio-headset": ("audio-headset-symbolic", "Headset"),
    "audio-headphones": ("audio-headphones-symbolic", "Headphones"),
    "audio-card": ("audio-speakers-symbolic", "Speaker"),
    "input-keyboard": ("input-keyboard-symbolic", "Keyboard"),
    "input-mouse": ("input-mouse-symbolic", "Mouse"),
    "input-tablet": ("input-tablet-symbolic", "Tablet"),
    "input-gaming": ("input-gaming-symbolic", "Game controller"),
    "phone": ("phone-symbolic", "Phone"),
    "computer": ("computer-symbolic", "Computer"),
    "camera-photo": ("camera-photo-symbolic", "Camera"),
    "camera-video": ("camera-video-symbolic", "Camera"),
    "printer": ("printer-symbolic", "Printer"),
    "multimedia-player": ("multimedia-player-symbolic", "Media player"),
    "video-display": ("video-display-symbolic", "Display"),
}


class BtError(Exception):
    def __init__(self, message, detail="", kind="error"):
        super().__init__(message)
        self.detail = detail
        self.kind = kind


def clean(text):
    return ANSI.sub("", text or "")


def parse_show(text):
    """'bluetoothctl show' -> {'present', 'address', 'name', 'powered', 'discoverable', 'discovering',
    'pairable'}"""
    t = clean(text)
    out = {"present": False, "address": "", "name": "", "powered": False, "discoverable": False,
           "discovering": False, "pairable": False, "power_state": ""}
    m = re.search(r"Controller\s+(" + MAC + ")", t)
    if not m:
        return out
    out["present"], out["address"] = True, m.group(1).upper()
    for key, field in (("Name", "name"), ("Alias", "alias")):
        mm = re.search(rf"^[ \t]*{key}:[ \t]*(.*)$", t, re.M)
        if mm:
            out[field] = mm.group(1).strip()
    for key in ("Powered", "Discoverable", "Discovering", "Pairable"):
        mm = re.search(rf"^[ \t]*{key}:[ \t]*(yes|no)[ \t]*$", t, re.M)
        if mm:
            out[key.lower()] = mm.group(1) == "yes"
    mm = re.search(r"^\s*PowerState:\s*(\S+)", t, re.M)
    if mm:
        out["power_state"] = mm.group(1)
    return out


def parse_devices(text):
    """'bluetoothctl devices' -> [(mac, name)] (ignores [NEW]/[CHG]/[DEL] event lines)."""
    out, seen = [], set()
    for line in clean(text).splitlines():
        m = re.match(r"^\s*Device\s+(" + MAC + r")\s*(.*)$", line)
        if not m:
            continue
        mac = m.group(1).upper()
        if mac in seen:
            continue
        seen.add(mac)
        out.append((mac, m.group(2).strip()))
    return out


def parse_info(text):
    """'bluetoothctl info MAC' -> dict"""
    t = clean(text)
    d = {"name": "", "alias": "", "icon": "", "paired": False, "bonded": False, "trusted": False,
         "connected": False, "blocked": False, "battery": None}
    for key, field in (("Name", "name"), ("Alias", "alias"), ("Icon", "icon")):
        m = re.search(rf"^[ \t]*{key}:[ \t]*(.*)$", t, re.M)
        if m:
            d[field] = m.group(1).strip()
    for key in ("Paired", "Bonded", "Trusted", "Connected", "Blocked"):
        m = re.search(rf"^[ \t]*{key}:[ \t]*(yes|no)[ \t]*$", t, re.M)
        if m:
            d[key.lower()] = m.group(1) == "yes"
    m = re.search(r"Battery Percentage:\s*0x[0-9a-fA-F]+\s*\((\d+)\)", t)
    if m:
        d["battery"] = int(m.group(1))
    return d


def device_icon(icon):
    return ICONS.get(icon or "", ("bluetooth-symbolic", "Device"))


def looks_like_mac_name(name, mac):
    """BlueZ shows unnamed devices with their address ('AA-BB-CC-...'): hide those from 'nearby'."""
    n = (name or "").replace("-", ":").upper()
    return not name or n == mac.upper()


ERRORS = (
    (r"No default controller available|No adapter|org\.bluez\.Error\.NotReady",
     "No Bluetooth adapter is available.", "nohw"),
    (r"org\.bluez\.Error\.Blocked|rfkill|Blocked through rfkill",
     "Bluetooth is turned off (airplane mode, a switch or a key).", "blocked"),
    (r"AuthenticationFailed|AuthenticationRejected|AuthenticationCanceled|Authentication Failed",
     "Pairing failed. Put the device in pairing mode and try again. If it asks for a PIN, pair it with "
     "bluetoothctl in a terminal.", "auth"),
    (r"AuthenticationTimeout|ConnectionAttemptFailed|Page Timeout|br-connection-page-timeout|"
     r"Host is down|timed out",
     "The device did not answer. Make sure it is on, nearby and in pairing mode.", "timeout"),
    (r"org\.bluez\.Error\.AlreadyExists", "The device is already paired.", "exists"),
    (r"not available|Device .* not available|DoesNotExist",
     "The device is no longer in range. Scan again.", "notfound"),
    (r"br-connection-profile-unavailable|profile-unavailable|NotSupported",
     "This device type is not supported for connecting (no matching profile).", "profile"),
    (r"Waiting to connect to bluetoothd|Failed to connect to bluetoothd|org\.bluez was not provided",
     "The Bluetooth service (bluetoothd) is not running.", "service"),
    (r"command not found", "The Bluetooth tool (bluetoothctl) is not installed.", "missing"),
)


def friendly_error(text, rc=None):
    t = clean(text)
    for rx, msg, kind in ERRORS:
        if re.search(rx, t, re.IGNORECASE):
            return msg, kind
    lines = [ln.strip() for ln in t.splitlines() if ln.strip() and not ln.startswith("[")]
    return "Bluetooth action failed: " + (lines[-1] if lines else "unknown error"), "error"


class BtCtl:
    def __init__(self, runner=None, sysfs="/sys"):
        self.run = runner or default_runner
        self.sysfs = sysfs

    def _bt(self, args, timeout=TIMEOUT, ok_text=None):
        r = self.run([BTCTL] + list(args), timeout=timeout)
        out = clean(r.out) + "\n" + clean(r.err)
        failed = r.rc != 0 or re.search(r"^\s*(Failed to|No default controller|org\.bluez\.Error)", out, re.M)
        if ok_text and re.search(ok_text, out):
            failed = False
        if failed:
            msg, kind = friendly_error(out, r.rc)
            raise BtError(msg, out.strip(), kind)
        return r

    def adapter(self):
        """Adapter state; {'present': False} when there is none or bluetoothd is not running."""
        # without bluetoothd, bluetoothctl waits for it for ever: keep the timeout short
        r = self.run([BTCTL, "show"], timeout=6)
        st = parse_show(r.out)
        st["rfkill"] = rfkill_summary(read_rfkill(self.sysfs), "bluetooth")
        if not st["present"]:
            if r.rc == 124:
                st["error"], st["error_kind"] = "The Bluetooth service (bluetoothd) is not running.", "service"
            else:
                st["error"], st["error_kind"] = friendly_error(r.out + "\n" + r.err, r.rc)
        return st

    def set_powered(self, on):
        if on:
            rf = rfkill_summary(read_rfkill(self.sysfs), "bluetooth")
            if rf["hard"]:
                raise BtError(rf["message"], "", "blocked")
            if rf["soft"]:
                self.run(["rfkill", "unblock", "bluetooth"], timeout=TIMEOUT)
        self._bt(["power", "on" if on else "off"], ok_text=r"Changing power (on|off) succeeded")

    def scan(self, seconds=SCAN_SECONDS):
        """Discover nearby devices for a few seconds (blocks for that long)."""
        self.run([BTCTL, "--timeout", str(int(seconds)), "scan", "on"], timeout=seconds + 10)

    def devices(self, with_info=True, limit=40):
        """Known devices (paired and recently discovered) -> list of dicts, paired first."""
        r = self._bt(["devices"])
        devs = []
        for mac, name in parse_devices(r.out)[:limit]:
            d = {"mac": mac, "name": name, "paired": False, "connected": False, "trusted": False, "icon": "",
                 "battery": None}
            if with_info:
                ri = self.run([BTCTL, "info", mac], timeout=TIMEOUT)
                if ri.rc == 0:
                    info = parse_info(ri.out)
                    d.update(paired=info["paired"] or info["bonded"], connected=info["connected"],
                             trusted=info["trusted"], icon=info["icon"], battery=info["battery"])
                    d["name"] = info["alias"] or info["name"] or name
            d["icon_name"], d["type"] = device_icon(d["icon"])
            d["unnamed"] = looks_like_mac_name(d["name"], mac)
            devs.append(d)
        return sorted(devs, key=lambda d: (not d["connected"], not d["paired"], d["unnamed"], d["name"].lower()))

    def pair_and_connect(self, mac):
        """Pair (NoInputNoOutput agent), trust (so it reconnects by itself) and connect."""
        self._bt(["--agent", "NoInputNoOutput", "--timeout", str(PAIR_TIMEOUT), "pair", mac],
                 timeout=PAIR_TIMEOUT + 10, ok_text=r"Pairing successful|AlreadyExists")
        self._bt(["trust", mac], ok_text=r"trust succeeded")
        self.connect(mac)

    def connect(self, mac):
        self._bt(["--timeout", "20", "connect", mac], timeout=30, ok_text=r"Connection successful")

    def disconnect(self, mac):
        self._bt(["disconnect", mac], ok_text=r"Successful disconnected|Disconnection successful")

    def remove(self, mac):
        self._bt(["remove", mac], ok_text=r"Device has been removed")

    def snapshot(self, scan=False):
        """Adapter + devices for a worker thread. Never raises."""
        snap = {"adapter": None, "devices": [], "error": None, "error_kind": None}
        try:
            snap["adapter"] = self.adapter()
            if snap["adapter"]["present"]:
                if scan and snap["adapter"]["powered"]:
                    self.scan()
                snap["devices"] = self.devices()
            else:
                snap["error"] = snap["adapter"].get("error") or "No Bluetooth adapter is available."
                snap["error_kind"] = snap["adapter"].get("error_kind") or "nohw"
        except BtError as exc:
            snap["error"], snap["error_kind"] = str(exc), exc.kind
        return snap


def bt_state(snap):
    """'service', 'nohw', 'hardblock', 'off', 'list'"""
    ad = snap.get("adapter") or {}
    if not ad.get("present"):
        if snap.get("error_kind") in ("service", "missing"):
            return "service"
        if (ad.get("rfkill") or {}).get("hard"):
            return "hardblock"
        return "nohw"
    if (ad.get("rfkill") or {}).get("hard"):
        return "hardblock"
    if not ad.get("powered"):
        return "off"
    return "list"

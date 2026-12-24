"""NetworkManager control for the Altura OS shell and Settings, through nmcli.

Everything here is plain Python (no GTK), so it can be tested with a fake runner. Every program is
started through an injectable *runner* (argv, timeout, input) -> Result, with a timeout, so a hung
nmcli never blocks for ever. The UI calls these methods from a worker thread and hands the results
to the GTK main loop with GLib.idle_add (see ui/wifi_list.py); nothing here may touch GTK.

nmcli is always run in terse, escaped mode (-t -e yes) with explicit fields, in the C.UTF-8 locale,
so its output is stable and an SSID may contain ':' or '\\'.

Passwords are never put on a command line (where every user could read them with ps): a new network
gets a profile without secrets ("nmcli connection add"), then "nmcli connection up ... passwd-file F"
reads the secret from a 0600 file in $XDG_RUNTIME_DIR that is deleted right after. NetworkManager
stores secrets it receives this way in the profile (root-only file) when the user may modify system
connections, which polkit allows for the active local session on Debian.
"""
import collections
import os
import re
import subprocess
import tempfile

Result = collections.namedtuple("Result", "rc out err")

NMCLI = "nmcli"
WAIT = 45                  # seconds nmcli waits for an activation
TIMEOUT = 20               # seconds for ordinary nmcli calls
CONNECT_TIMEOUT = WAIT + 15
SYSFS = "/sys"
WIFI_PCI_CLASS = "0280"    # PCI class "Network controller" (Wi-Fi cards); Ethernet is 0200

# What a Wi-Fi controller without a driver usually needs, by PCI vendor ID. Only kernel module and
# Debian package names (technical identifiers) are given; the vendor itself is not named.
DRIVER_HINTS = {
    "14e4": "Controllers with this vendor ID use brcmfmac or b43 (packages firmware-brcm80211, "
            "firmware-b43-installer) or the proprietary 'wl' module (package broadcom-sta-dkms, non-free; it "
            "must be built for the running kernel).",
    "8086": "Controllers with this vendor ID use the iwlwifi module and need firmware-iwlwifi (non-free-firmware).",
    "168c": "Controllers with this vendor ID use ath9k (no firmware needed) or ath10k/ath11k "
            "(firmware-atheros, non-free-firmware).",
    "17cb": "Controllers with this vendor ID use ath10k/ath11k/ath12k and need firmware-atheros "
            "(non-free-firmware).",
    "10ec": "Controllers with this vendor ID use rtw88/rtw89/rtl8xxx modules and need firmware-realtek "
            "(non-free-firmware).",
    "14c3": "Controllers with this vendor ID use the mt76 modules and need firmware-mediatek (non-free-firmware).",
    "1814": "Controllers with this vendor ID use the rt2800 modules and need firmware-misc-nonfree.",
}

# lspci lists these bus drivers as "Kernel modules" of some Wi-Fi chips; they do not drive the radio
BUS_MODULES = {"bcma", "ssb"}

ENV_DROP = ("LD_PRELOAD", "LANGUAGE")


def _env():
    env = {k: v for k, v in os.environ.items() if k not in ENV_DROP}
    env["LC_ALL"] = "C.UTF-8"   # stable English messages, but SSIDs stay UTF-8
    return env


def default_runner(argv, timeout=TIMEOUT, input=None):  # noqa: A002 (mirrors subprocess.run)
    try:
        p = subprocess.run(argv, input=input, capture_output=True, text=True, timeout=timeout, env=_env(),
                           stdin=None if input is not None else subprocess.DEVNULL)
        return Result(p.returncode, p.stdout or "", p.stderr or "")
    except FileNotFoundError:
        return Result(127, "", f"{argv[0]}: command not found")
    except subprocess.TimeoutExpired:
        return Result(124, "", f"{argv[0]}: timed out after {timeout} s")
    except OSError as exc:
        return Result(126, "", f"{argv[0]}: {exc}")


class NetError(Exception):
    """An nmcli failure with a message a person can understand (str(exc)); .detail keeps nmcli's text."""

    def __init__(self, message, detail="", kind="error"):
        super().__init__(message)
        self.detail = detail
        self.kind = kind


# ---- terse output parsing ----------------------------------------------------------------------------

def split_terse(line):
    """Split one 'nmcli -t -e yes' line on unescaped ':' and undo '\\:' and '\\\\' escapes."""
    parts, cur, i = [], [], 0
    while i < len(line):
        c = line[i]
        if c == "\\" and i + 1 < len(line):
            cur.append(line[i + 1])
            i += 2
            continue
        if c == ":":
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    parts.append("".join(cur))
    return parts


def split_field_value(line):
    """'IP4.ADDRESS[1]:10.0.0.2/24' -> ('IP4.ADDRESS', '10.0.0.2/24') (multi-line nmcli -t output)."""
    parts = split_terse(line)
    if len(parts) < 2:
        return None, None
    key = re.sub(r"\[\d+\]$", "", parts[0])
    return key, ":".join(parts[1:])


def _blank(v):
    v = (v or "").strip()
    return "" if v == "--" else v


def parse_security(text):
    """nmcli SECURITY ('WPA2 WPA3', 'WPA1 WPA2 802.1X', 'OWE', 'WEP', '' ...) -> dict with
    kind ('open', 'owe', 'wep', 'wpa-psk', 'wpa2-wpa3', 'wpa3', 'enterprise'), label and needs_password."""
    tokens = set(_blank(text).upper().split())
    if "802.1X" in tokens:
        kind, label = "enterprise", ("WPA3 Enterprise" if "WPA3" in tokens else "WPA2 Enterprise")
    elif "WPA3" in tokens and ("WPA2" in tokens or "WPA1" in tokens):
        kind, label = "wpa2-wpa3", "WPA2/WPA3"
    elif "WPA3" in tokens:
        kind, label = "wpa3", "WPA3"
    elif "WPA2" in tokens and "WPA1" in tokens:
        kind, label = "wpa-psk", "WPA/WPA2"
    elif "WPA2" in tokens:
        kind, label = "wpa-psk", "WPA2"
    elif "WPA1" in tokens:
        kind, label = "wpa-psk", "WPA"
    elif any(t.startswith("OWE") for t in tokens):
        kind, label = "owe", "Enhanced open (OWE)"
    elif "WEP" in tokens:
        kind, label = "wep", "WEP (insecure)"
    else:
        kind, label = "open", "Open"
    return {"kind": kind, "label": label, "secure": kind not in ("open", "owe"),
            "needs_password": kind in ("wep", "wpa-psk", "wpa2-wpa3", "wpa3", "enterprise")}


def band_of(freq_mhz):
    if not freq_mhz:
        return ""
    if freq_mhz < 3000:
        return "2.4 GHz"
    if freq_mhz < 5925:
        return "5 GHz"
    return "6 GHz"


def _int(text):
    m = re.search(r"\d+", text or "")
    return int(m.group(0)) if m else 0


WIFI_FIELDS = "IN-USE,BSSID,SSID,CHAN,FREQ,RATE,SIGNAL,SECURITY,DEVICE"


def parse_wifi_list(text, saved_ssids=()):
    """Parse 'nmcli -t -e yes -f WIFI_FIELDS device wifi list'. Access points with the same SSID are
    merged (the one in use is kept, else the strongest); hidden networks (empty SSID)
    are dropped and counted. Returns (networks, hidden_count), networks sorted: in use, saved, signal."""
    saved = set(saved_ssids)
    by_ssid = {}
    hidden = 0
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        p = split_terse(line)
        if len(p) < 9:
            continue
        in_use, bssid, ssid, chan, freq, rate, signal, security, device = p[:9]
        ssid = _blank(ssid)
        if not ssid:
            hidden += 1
            continue
        freq_mhz = _int(freq)
        net = {"ssid": ssid, "bssid": _blank(bssid), "in_use": in_use.strip() == "*", "signal": _int(signal),
               "channel": _int(chan), "freq": freq_mhz, "band": band_of(freq_mhz), "rate": _blank(rate),
               "security": parse_security(security), "device": _blank(device), "saved": ssid in saved,
               "bands": {band_of(freq_mhz)} - {""}, "ap_count": 1}
        old = by_ssid.get(ssid)
        if old is None:
            by_ssid[ssid] = net
            continue
        # the access point in use wins (its signal and band are the real ones), otherwise the strongest
        better = (net["in_use"], net["signal"]) > (old["in_use"], old["signal"])
        keep = net if better else old
        keep["bands"] = old["bands"] | net["bands"]
        keep["ap_count"] = old["ap_count"] + 1
        by_ssid[ssid] = keep
    nets = sorted(by_ssid.values(), key=lambda n: (not n["in_use"], not n["saved"], -n["signal"], n["ssid"].lower()))
    return nets, hidden


def parse_radio(text):
    """'nmcli -t -f WIFI-HW,WIFI,WWAN-HW,WWAN radio' -> dict of booleans (None if unknown)."""
    line = next((ln for ln in (text or "").splitlines() if ln.strip()), "")
    p = split_terse(line)
    names = ("wifi_hw", "wifi", "wwan_hw", "wwan")
    out = {}
    for i, name in enumerate(names):
        v = p[i].strip() if i < len(p) else ""
        # NetworkManager 1.50+ prints "missing" for WIFI-HW/WWAN-HW when there is no such hardware
        out[name] = None if v in ("", "missing") else v == "enabled"
        if name.endswith("_hw"):
            out[name + "_missing"] = v == "missing"
    return out


def parse_devices(text):
    """'nmcli -t -e yes -f DEVICE,TYPE,STATE,CONNECTION device' -> list of dicts."""
    out = []
    for line in (text or "").splitlines():
        p = split_terse(line)
        if len(p) < 4:
            continue
        out.append({"device": p[0], "type": p[1], "state": p[2], "connection": _blank(p[3])})
    return out


def parse_saved(text):
    """'nmcli -t -e yes -f NAME,UUID,TYPE,AUTOCONNECT,ACTIVE,DEVICE,TIMESTAMP connection show' ->
    Wi-Fi profiles only (type 802-11-wireless)."""
    out = []
    for line in (text or "").splitlines():
        p = split_terse(line)
        if len(p) < 7 or p[2] not in ("802-11-wireless", "wifi"):
            continue
        out.append({"name": p[0], "uuid": p[1], "autoconnect": p[3] == "yes", "active": p[4] == "yes",
                    "device": _blank(p[5]), "timestamp": _int(p[6]), "ssid": p[0]})
    return out


def parse_ssid_records(text):
    """'nmcli -t -e yes -f connection.uuid,802-11-wireless.ssid,802-11-wireless.hidden connection show
    uuid A uuid B' prints field:value lines for each profile in turn -> {uuid: {'ssid', 'hidden'}}."""
    out, cur = {}, None
    for line in (text or "").splitlines():
        key, val = split_field_value(line)
        if key == "connection.uuid":
            cur = out.setdefault(val, {"ssid": "", "hidden": False})
        elif cur is not None and key == "802-11-wireless.ssid":
            cur["ssid"] = _blank(val)
        elif cur is not None and key == "802-11-wireless.hidden":
            cur["hidden"] = val.strip() == "yes"
    return out


def parse_device_show(text):
    """'nmcli -t -e yes -f GENERAL.CONNECTION,IP4.ADDRESS,... device show IFACE' -> details dict."""
    d = {"connection": "", "ip4": [], "gateway": "", "dns": [], "ip6": [], "hwaddr": "", "state": ""}
    for line in (text or "").splitlines():
        key, val = split_field_value(line)
        val = _blank(val)
        if not key or not val:
            continue
        if key == "GENERAL.CONNECTION":
            d["connection"] = val
        elif key == "GENERAL.STATE":
            d["state"] = val
        elif key == "GENERAL.HWADDR":
            d["hwaddr"] = val
        elif key == "IP4.ADDRESS":
            d["ip4"].append(val)
        elif key == "IP4.GATEWAY":
            d["gateway"] = val
        elif key in ("IP4.DNS", "IP6.DNS"):
            d["dns"].append(val)
        elif key == "IP6.ADDRESS":
            d["ip6"].append(val)
        elif key == "IP6.GATEWAY" and not d["gateway"]:
            d["gateway"] = val
    return d


def parse_lspci(text):
    """'lspci -nnk' blocks -> list of {'slot', 'description', 'class', 'pci_id', 'vendor_id', 'driver',
    'modules'}. Lines starting with a tab belong to the device above them."""
    devs, cur = [], None
    head = re.compile(r"^(\S+)\s+(.*?)\s*\[([0-9a-fA-F]{4})\]:\s*(.*?)\s*\[([0-9a-fA-F]{4}):([0-9a-fA-F]{4})\]")
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        if not line[0].isspace():
            m = head.match(line)
            if not m:
                cur = None
                continue
            cur = {"slot": m.group(1), "class_name": m.group(2), "class": m.group(3).lower(),
                   "description": m.group(4), "vendor_id": m.group(5).lower(), "device_id": m.group(6).lower(),
                   "pci_id": f"{m.group(5).lower()}:{m.group(6).lower()}", "driver": "", "modules": []}
            devs.append(cur)
            continue
        if cur is None:
            continue
        s = line.strip()
        if s.startswith("Kernel driver in use:"):
            cur["driver"] = s.split(":", 1)[1].strip()
        elif s.startswith("Kernel modules:"):
            cur["modules"] = [x.strip() for x in s.split(":", 1)[1].split(",") if x.strip()]
    return devs


def missing_driver_message(dev):
    """Plain explanation for a Wi-Fi controller that has no driver bound."""
    msg = f"Wi-Fi hardware found but no driver loaded ({dev['description']}, PCI ID {dev['pci_id']})."
    mods = [m for m in dev["modules"] if m not in BUS_MODULES]
    if mods:
        msg += (f" The kernel has a matching module ({', '.join(mods)}) but it is not in use: "
                "its firmware may be missing, or it is blocked.")
    else:
        msg += " The running kernel has no driver for it."
    hint = DRIVER_HINTS.get(dev["vendor_id"])
    if hint:
        msg += " " + hint
    return msg


def read_rfkill(sysfs=SYSFS):
    """/sys/class/rfkill/rfkill*/{type,name,soft,hard} -> list of dicts."""
    base = os.path.join(sysfs, "class", "rfkill")
    out = []
    try:
        names = sorted(os.listdir(base), key=lambda n: (len(n), n))
    except OSError:
        return out

    def rd(d, f):
        try:
            with open(os.path.join(base, d, f)) as fh:
                return fh.read().strip()
        except OSError:
            return ""
    for n in names:
        if not n.startswith("rfkill"):
            continue
        out.append({"id": n, "type": rd(n, "type"), "name": rd(n, "name"),
                    "soft": rd(n, "soft") == "1", "hard": rd(n, "hard") == "1"})
    return out


def rfkill_summary(entries, kind="wlan"):
    """-> {'present', 'soft', 'hard', 'message'} for one radio type ('wlan' or 'bluetooth')."""
    ents = [e for e in entries if e["type"] == kind]
    what = "Wi-Fi" if kind == "wlan" else "Bluetooth"
    hard = any(e["hard"] for e in ents)
    soft = bool(ents) and all(e["soft"] for e in ents)
    if hard:
        msg = (f"{what} is turned off by a hardware switch or key. Use the wireless switch or the "
               "airplane/wireless key (often Fn plus a key with an antenna symbol), or check the firmware setup.")
    elif soft:
        msg = f"{what} is turned off in software (airplane mode or rfkill)."
    elif ents:
        msg = f"{what} is not blocked."
    else:
        msg = ""
    return {"present": bool(ents), "soft": soft, "hard": hard, "message": msg}


RFKILL_NOTE = "/run/altura/rfkill-note"   # written at boot by altura-rfkill-check (altura/rootfs)


def read_rfkill_note(path=RFKILL_NOTE):
    """The boot-time note about a platform rfkill quirk (key=value lines), or None.

    altura-rfkill-check writes it when a laptop firmware ("platform") driver reports Wi-Fi as
    hard-blocked while the Wi-Fi card's own switch is not: then "press the Wi-Fi key" is the
    wrong advice, and the note's message and fix are shown instead."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read(16384)
    except OSError:
        return None
    note = {}
    for line in text.splitlines():
        k, sep, v = line.partition("=")
        if sep and k.strip():
            note[k.strip()] = v.strip()[:1000]
    if note.get("state") != "platform-hard-block" or not note.get("message"):
        return None
    return note


def apply_rfkill_note(summary, note):
    """Replace the generic hardware-switch advice of a Wi-Fi rfkill summary with the note's."""
    if not note or not summary or not summary.get("hard"):
        return summary
    out = dict(summary)
    out["quirk"] = note
    out["message"] = " ".join(x for x in (note.get("message"), note.get("fix")) if x)
    return out


def airplane_from_rfkill(entries):
    """Airplane mode = every radio is blocked (there is at least one radio)."""
    radios = [e for e in entries if e["type"] in ("wlan", "bluetooth", "wwan")]
    return bool(radios) and all(e["soft"] or e["hard"] for e in radios)


# ---- error messages ------------------------------------------------------------------------------------

ERRORS = (
    (r"Secrets were required, but not provided|secrets? (were|was) not provided|no secrets|"
     r"802-1x\.(password|identity)|4-way handshake|supplicant[- ](disconnect|timeout)",
     "Wrong password, or no password was given. Check it and try again.", "auth"),
    (r"802-11-wireless-security\.psk: property is invalid|psk.*invalid",
     "The password must be 8 to 63 characters (or 64 hexadecimal digits).", "auth"),
    (r"wep-key.*invalid", "That WEP key is not valid (5 or 13 characters, or 10 or 26 hexadecimal digits).", "auth"),
    (r"No network with SSID|network could not be found|Wi-Fi network could not be found|no such network|"
     r"ssid not found",
     "The network was not found. Move closer to it or check the name.", "notfound"),
    (r"IP configuration could not be reserved|no available address|DHCP|ip-config-unavailable",
     "Joined the network but did not get an address from it (DHCP). Try again or restart the router.", "ip"),
    (r"Wi-Fi is disabled|wireless is disabled|radio.*disabled|rfkill", "Wi-Fi is turned off.", "radio"),
    (r"No Wi-Fi device found|no suitable device|Device '.*' not found",
     "No Wi-Fi hardware is available.", "nohw"),
    (r"Not authorized|Insufficient privileges|permission denied|org\.freedesktop\.NetworkManager\.\w+.*denied",
     "You are not allowed to change network settings.", "auth-admin"),
    (r"NetworkManager is not running|Could not create NMClient|could not connect to NetworkManager",
     "The network service (NetworkManager) is not running.", "service"),
    (r"timed out|Timeout|timeout expired", "The network did not answer in time. Try again.", "timeout"),
    (r"command not found", "The network tool (nmcli) is not installed.", "missing"),
)


def friendly_error(text, rc=None):
    """Map nmcli's stderr to (message, kind)."""
    t = text or ""
    for rx, msg, kind in ERRORS:
        if re.search(rx, t, re.IGNORECASE):
            return msg, kind
    if rc == 127:
        return "The network tool (nmcli) is not installed.", "missing"
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    last = lines[-1] if lines else "unknown error"
    last = re.sub(r"^Error:\s*", "", last)
    return f"Could not complete the network action: {last}", "error"


def wep_key_type(key):
    """'key' for 5/13 ASCII characters or 10/26 hex digits, otherwise 'passphrase'."""
    if len(key) in (5, 13) or (len(key) in (10, 26) and re.fullmatch(r"[0-9A-Fa-f]+", key)):
        return "key"
    return "passphrase"


def validate_password(kind, password):
    """None if acceptable for the security kind, otherwise a message."""
    if kind in ("wpa-psk", "wpa2-wpa3", "wpa3"):
        if len(password) == 64 and re.fullmatch(r"[0-9A-Fa-f]{64}", password):
            return None
        if not 8 <= len(password) <= 63:
            return "The password must be 8 to 63 characters."
    if kind in ("wep", "enterprise") and not password:
        return "Enter the password."
    return None


# ---- command construction (pure, tested) ----------------------------------------------------------------

def add_profile_argv(ssid, security_kind, hidden=False, username="", ifname=None):
    """argv that creates a Wi-Fi profile WITHOUT its secret (the secret goes through passwd-file)."""
    argv = [NMCLI, "connection", "add", "type", "wifi", "con-name", ssid, "ifname", ifname or "*",
            "ssid", ssid, "connection.autoconnect", "yes"]
    if hidden:
        argv += ["802-11-wireless.hidden", "yes"]
    if security_kind in ("wpa-psk", "wpa2-wpa3"):
        argv += ["wifi-sec.key-mgmt", "wpa-psk"]
    elif security_kind == "wpa3":
        argv += ["wifi-sec.key-mgmt", "sae"]
    elif security_kind == "owe":
        argv += ["wifi-sec.key-mgmt", "owe"]
    elif security_kind == "wep":
        argv += ["wifi-sec.key-mgmt", "none"]
    elif security_kind == "enterprise":
        # PEAP with MSCHAPv2 is what most enterprise/campus networks use; other methods (TLS with a
        # certificate, a CA certificate) are set in "Advanced network settings" (nm-connection-editor).
        argv += ["wifi-sec.key-mgmt", "wpa-eap", "802-1x.eap", "peap", "802-1x.phase2-auth", "mschapv2",
                 "802-1x.identity", username]
    return argv


_PASSWD_SPACE = " \t\n\v\f\r"


def passwd_file_escape(value):
    """Escape a secret for nmcli's passwd-file format.

    nmcli (NetworkManager 1.52, nmc_utils_parse_passwd_file) unescapes each value with
    nm_utils_buf_utf8safe_unescape(..., STRIP_SPACES): a backslash escapes the next character
    ("\\NNN" is an octal byte, "\\n"/"\\t"... are control characters) and unescaped leading and
    trailing white space is dropped. So "Ab\\cd" would arrive as "Abcd" and " pass " as "pass".
    Backslashes are doubled; leading/trailing white space and any line break or control
    character (which would end the line) become 3-digit octal escapes."""
    out = []
    n = len(value)
    lead = n - len(value.lstrip(_PASSWD_SPACE))
    trail = n - len(value.rstrip(_PASSWD_SPACE))
    for i, ch in enumerate(value):
        if ch == "\\":
            out.append("\\\\")
        elif ord(ch) < 0x20 or ord(ch) == 0x7f or ((i < lead or i >= n - trail) and ch in _PASSWD_SPACE):
            out.append(f"\\{ord(ch):03o}")
        else:
            out.append(ch)
    return "".join(out)


def secret_lines(security_kind, password):
    """Lines for an nmcli passwd-file ('setting.property:value'), values escaped for nmcli."""
    if not password:
        return []
    value = passwd_file_escape(password)
    if security_kind in ("wpa-psk", "wpa2-wpa3", "wpa3"):
        return [f"802-11-wireless-security.psk:{value}"]
    if security_kind == "wep":
        return [f"802-11-wireless-security.wep-key0:{value}"]
    if security_kind == "enterprise":
        return [f"802-1x.password:{value}"]
    return []


def _runtime_dir():
    d = os.environ.get("XDG_RUNTIME_DIR")
    if d and os.path.isdir(d) and os.access(d, os.W_OK):
        return d
    return None


def write_passwd_file(lines, directory=None):
    """Write secrets to a new 0600 file (in $XDG_RUNTIME_DIR, a per-user tmpfs, when there is one) and
    return its path. The caller deletes it."""
    fd, path = tempfile.mkstemp(prefix="altura-net-", suffix=".secret", dir=directory or _runtime_dir())
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write("\n".join(lines) + "\n")
    except BaseException:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise
    return path


# ---- the controller ------------------------------------------------------------------------------------

class NetCtl:
    """nmcli-backed Wi-Fi/wired control. Methods block (call them in a worker thread) and raise NetError."""

    def __init__(self, runner=None, sysfs=SYSFS, secret_dir=None, rfkill_note=RFKILL_NOTE):
        self.run = runner or default_runner
        self.sysfs = sysfs
        self.secret_dir = secret_dir
        self.rfkill_note = rfkill_note

    def _wifi_rfkill(self, entries):
        return apply_rfkill_note(rfkill_summary(entries, "wlan"), read_rfkill_note(self.rfkill_note))

    # -- helpers
    def _nm(self, args, timeout=TIMEOUT, check=True):
        r = self.run([NMCLI] + list(args), timeout=timeout)
        if check and r.rc != 0:
            msg, kind = friendly_error(r.err or r.out, r.rc)
            raise NetError(msg, (r.err or r.out).strip(), kind)
        return r

    # -- radios
    def radio(self):
        """-> {'wifi': bool, 'wifi_hw': bool, 'wwan': ..., 'airplane': bool, 'rfkill': summary}"""
        r = self._nm(["-t", "-f", "WIFI-HW,WIFI,WWAN-HW,WWAN", "radio"])
        st = parse_radio(r.out)
        rf = read_rfkill(self.sysfs)
        st["rfkill"] = self._wifi_rfkill(rf)
        # NetworkManager's own "radio wifi off" does not block rfkill, so it is not airplane mode
        st["airplane"] = airplane_from_rfkill(rf)
        return st

    def set_wifi(self, on):
        self._nm(["radio", "wifi", "on" if on else "off"])

    def set_airplane(self, on):
        """Block or unblock every radio (Wi-Fi, Bluetooth, mobile broadband). rfkill needs write access
        to /dev/rfkill, which logind gives the active local user; without rfkill, fall back to nmcli."""
        r = self.run(["rfkill", "block" if on else "unblock", "all"], timeout=TIMEOUT)
        if r.rc != 0:
            self._nm(["radio", "all", "off" if on else "on"])
        elif not on:
            self._nm(["radio", "wifi", "on"], check=False)

    # -- scanning and listing
    def rescan(self, ssid=None):
        args = ["device", "wifi", "rescan"] + (["ssid", ssid] if ssid else [])
        r = self._nm(args, check=False)
        # "Scanning not allowed immediately following previous scan" is fine: results are fresh
        return r.rc == 0

    def saved(self):
        """Saved Wi-Fi profiles with their real SSID (a profile name need not be the SSID)."""
        r = self._nm(["-t", "-e", "yes", "-f", "NAME,UUID,TYPE,AUTOCONNECT,ACTIVE,DEVICE,TIMESTAMP",
                      "connection", "show"])
        profs = parse_saved(r.out)
        if profs:
            args = ["-t", "-e", "yes", "-f", "connection.uuid,802-11-wireless.ssid,802-11-wireless.hidden",
                    "connection", "show"]
            for p in profs:
                args += ["uuid", p["uuid"]]
            r2 = self._nm(args, check=False)
            recs = parse_ssid_records(r2.out) if r2.rc == 0 else {}
            for p in profs:
                rec = recs.get(p["uuid"])
                if rec and rec["ssid"]:
                    p["ssid"] = rec["ssid"]
                p["hidden"] = bool(rec and rec["hidden"])
        return sorted(profs, key=lambda p: (not p["active"], -p["timestamp"], p["name"].lower()))

    def networks(self, rescan="auto", saved=None):
        """-> (networks, hidden_count). rescan: 'auto' | 'yes' | 'no'."""
        if saved is None:
            saved = self.saved()
        r = self._nm(["-t", "-e", "yes", "-f", WIFI_FIELDS, "device", "wifi", "list", "--rescan", rescan],
                     timeout=TIMEOUT + 10)
        nets, hidden = parse_wifi_list(r.out, [p["ssid"] for p in saved])
        by_ssid = {p["ssid"]: p for p in saved}
        for n in nets:
            p = by_ssid.get(n["ssid"])
            n["uuid"] = p["uuid"] if p else ""
        return nets, hidden

    def devices(self):
        r = self._nm(["-t", "-e", "yes", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"])
        devs = parse_devices(r.out)
        for d in devs:
            d["driver"] = self.driver_of(d["device"])
        return devs

    def driver_of(self, iface):
        try:
            return os.path.basename(os.readlink(os.path.join(self.sysfs, "class", "net", iface, "device", "driver")))
        except OSError:
            return ""

    def device_details(self, iface):
        r = self._nm(["-t", "-e", "yes", "-f",
                      "GENERAL.CONNECTION,GENERAL.STATE,GENERAL.HWADDR,IP4.ADDRESS,IP4.GATEWAY,IP4.DNS,"
                      "IP6.ADDRESS,IP6.GATEWAY,IP6.DNS", "device", "show", iface])
        return parse_device_show(r.out)

    def wired(self):
        """-> list of {'device', 'state', 'connection', 'connected', 'details', 'driver'}"""
        out = []
        for d in self.devices():
            if d["type"] != "ethernet":
                continue
            item = dict(d, connected=d["state"].startswith("connected"), details=None)
            if item["connected"]:
                try:
                    item["details"] = self.device_details(d["device"])
                except NetError:
                    pass
            out.append(item)
        return out

    def current(self, networks=None, devices=None):
        """Details of the active Wi-Fi connection, or None."""
        devs = devices if devices is not None else self.devices()
        wifi = [d for d in devs if d["type"] == "wifi" and d["state"].startswith("connected")]
        if not wifi:
            return None
        dev = wifi[0]
        info = {"device": dev["device"], "connection": dev["connection"], "ssid": dev["connection"],
                "signal": None, "band": "", "freq": 0, "security": None, "channel": 0, "rate": ""}
        if networks is None:
            try:
                networks, _h = self.networks(rescan="no")
            except NetError:
                networks = []
        for n in networks:
            if n["in_use"]:
                info.update(ssid=n["ssid"], signal=n["signal"], band=n["band"], freq=n["freq"],
                            security=n["security"], channel=n["channel"], rate=n["rate"])
                break
        try:
            info.update(self.device_details(dev["device"]))
        except NetError:
            pass
        return info

    # -- connecting
    def connect(self, ssid, password=None, hidden=False, security=None, username="", known_uuid=None):
        """Join a network. Saved networks are brought up by profile; new ones get a profile without
        secrets and the secret goes through a 0600 passwd-file. security: a parse_security() kind;
        for hidden networks without one, 'wpa-psk' if a password is given, otherwise 'open'."""
        kind = security or ("wpa-psk" if password else "open")
        if password:
            bad = validate_password(kind, password)
            if bad:
                raise NetError(bad, "", "auth")
        uuid = known_uuid
        if uuid is None and not hidden:
            uuid = next((p["uuid"] for p in self.saved() if p["ssid"] == ssid), None)
        created = False
        if uuid is None:
            args = add_profile_argv(ssid, kind, hidden=hidden, username=username)[1:]
            if kind == "wep" and password:
                args += ["wifi-sec.wep-key-type", wep_key_type(password)]
            r = self._nm(args)
            m = re.search(r"\(([0-9a-fA-F-]{36})\)", r.out)
            if not m:
                raise NetError("Could not create the network profile.", r.out.strip())
            uuid, created = m.group(1), True
        lines = secret_lines(kind, password)
        path = write_passwd_file(lines, self.secret_dir) if lines else None
        try:
            args = ["-w", str(WAIT), "connection", "up", "uuid", uuid]
            if path:
                args += ["passwd-file", path]
            r = self.run([NMCLI] + args, timeout=CONNECT_TIMEOUT)
        finally:
            if path:
                try:
                    os.unlink(path)
                except OSError:
                    pass
        if r.rc != 0:
            if created:   # like "nmcli device wifi connect": do not leave a broken profile behind
                self.run([NMCLI, "connection", "delete", "uuid", uuid], timeout=TIMEOUT)
            msg, k = friendly_error(r.err or r.out, r.rc)
            raise NetError(msg, (r.err or r.out).strip(), k)
        return uuid

    def disconnect(self, iface=None):
        if iface is None:
            wifi = [d for d in self.devices() if d["type"] == "wifi" and d["state"].startswith("connected")]
            if not wifi:
                return
            iface = wifi[0]["device"]
        self._nm(["device", "disconnect", iface])

    def forget(self, uuid):
        self._nm(["connection", "delete", "uuid", uuid])

    def set_autoconnect(self, uuid, on):
        self._nm(["connection", "modify", "uuid", uuid, "connection.autoconnect", "yes" if on else "no"])

    # -- diagnostics
    def hardware(self):
        """Wi-Fi hardware report: {'devices': [...], 'controllers': [...], 'missing': [...],
        'rfkill': summary, 'messages': [...]}. Never raises."""
        rep = {"devices": [], "controllers": [], "missing": [], "rfkill": None, "messages": [],
               "nm_running": True}
        try:
            rep["devices"] = [d for d in self.devices() if d["type"] == "wifi"]
        except NetError as exc:
            rep["nm_running"] = exc.kind not in ("service", "missing")
            rep["messages"].append(str(exc))
        r = self.run(["lspci", "-nnk", "-d", f"::{WIFI_PCI_CLASS}"], timeout=TIMEOUT)
        if r.rc == 0:
            ctrls = [d for d in parse_lspci(r.out) if d["class"] == WIFI_PCI_CLASS]
            rep["controllers"] = ctrls
            rep["missing"] = [d for d in ctrls if not d["driver"]]
            for d in rep["missing"]:
                rep["messages"].append(missing_driver_message(d))
        rf = read_rfkill(self.sysfs)
        rep["rfkill"] = self._wifi_rfkill(rf)
        if rep["rfkill"]["hard"] or rep["rfkill"]["soft"]:
            rep["messages"].append(rep["rfkill"]["message"])
        if not rep["devices"] and not rep["controllers"]:
            rep["messages"].append("No Wi-Fi hardware found. USB Wi-Fi adapters appear here once their driver "
                                   "is loaded.")
        return rep

    def snapshot(self, rescan="auto"):
        """Everything the Wi-Fi list shows, in one call (for a worker thread). Never raises."""
        snap = {"radio": None, "networks": [], "hidden": 0, "saved": [], "devices": [], "current": None,
                "hardware": None, "error": None, "error_kind": None}
        try:
            snap["radio"] = self.radio()
            snap["devices"] = self.devices()
        except NetError as exc:
            snap["error"], snap["error_kind"] = str(exc), exc.kind
            snap["hardware"] = self.hardware()
            return snap
        wifi_devs = [d for d in snap["devices"] if d["type"] == "wifi"]
        if not wifi_devs or not snap["radio"].get("wifi") or snap["radio"].get("wifi_hw") is False:
            snap["hardware"] = self.hardware()
        try:
            snap["saved"] = self.saved()
        except NetError:
            pass
        if wifi_devs and snap["radio"].get("wifi"):
            try:
                snap["networks"], snap["hidden"] = self.networks(rescan=rescan, saved=snap["saved"])
            except NetError as exc:
                snap["error"], snap["error_kind"] = str(exc), exc.kind
            snap["current"] = self.current(snap["networks"], snap["devices"])
        return snap


def wifi_state(snap):
    """Which view the Wi-Fi list shows for a snapshot: 'service', 'nohw', 'hardblock', 'off', 'list'."""
    if snap.get("error_kind") in ("service", "missing") and not snap.get("devices"):
        return "service"
    radio = snap.get("radio") or {}
    hw = snap.get("hardware") or {}
    if (hw.get("rfkill") or {}).get("hard") or radio.get("wifi_hw") is False:
        return "hardblock"
    if not any(d["type"] == "wifi" for d in snap.get("devices") or []):
        return "nohw"
    if not radio.get("wifi"):
        return "off"
    return "list"


def signal_icon(signal):
    if signal is None:
        return "network-wireless-symbolic"
    if signal >= 75:
        return "network-wireless-signal-excellent-symbolic"
    if signal >= 50:
        return "network-wireless-signal-good-symbolic"
    if signal >= 25:
        return "network-wireless-signal-ok-symbolic"
    return "network-wireless-signal-weak-symbolic"

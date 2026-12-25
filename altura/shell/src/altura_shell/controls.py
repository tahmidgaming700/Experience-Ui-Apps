"""Parsers and argv builders for the quick-settings backends (nmcli, wpctl or pactl, brightnessctl,
gsettings). Pure functions; the UI runs the commands asynchronously."""
import os
import re
import shutil

SINK = "@DEFAULT_AUDIO_SINK@"
PA_SINK = "@DEFAULT_SINK@"
PA_SOURCE = "@DEFAULT_SOURCE@"
LEDS_ROOT = "/sys/class/leds"


# ---- audio backend ---------------------------------------------------------------------------------
def pipewire_socket(env=None):
    """Path of the PipeWire socket the session would use ($PIPEWIRE_REMOTE or pipewire-0)."""
    env = os.environ if env is None else env
    remote = env.get("PIPEWIRE_REMOTE") or "pipewire-0"
    if os.path.isabs(remote):
        return remote
    run = env.get("PIPEWIRE_RUNTIME_DIR") or env.get("XDG_RUNTIME_DIR") or ""
    return os.path.join(run, remote) if run else ""


def audio_backend(which=shutil.which, env=None, exists=os.path.exists):
    """'wpctl' when wpctl is installed and a PipeWire socket exists, else 'pactl' when pactl is installed,
    else None."""
    sock = pipewire_socket(env)
    if which("wpctl") and sock and exists(sock):
        return "wpctl"
    if which("pactl"):
        return "pactl"
    return None


def pactl_get_volume(target=PA_SINK, kind="sink"):
    return ["pactl", f"get-{kind}-volume", target]


def pactl_get_mute(target=PA_SINK, kind="sink"):
    return ["pactl", f"get-{kind}-mute", target]


def pactl_set_volume(fraction, target=PA_SINK, kind="sink"):
    fraction = max(0.0, min(1.0, float(fraction)))
    return ["pactl", f"set-{kind}-volume", target, f"{int(round(fraction * 100))}%"]


def pactl_set_mute(muted, target=PA_SINK, kind="sink"):
    return ["pactl", f"set-{kind}-mute", target, "1" if muted else "0"]


def pactl_toggle_mute(target=PA_SINK, kind="sink"):
    return ["pactl", f"set-{kind}-mute", target, "toggle"]


def pactl_set_default(name, kind="sink"):
    return ["pactl", f"set-default-{kind}", name]


def pactl_get_default(kind="sink"):
    return ["pactl", f"get-default-{kind}"]


def pactl_list(kind="sink"):
    return ["pactl", "list", f"{kind}s"]


_PCT = re.compile(r"(\d+)%")


def parse_pactl_volume(text):
    """'Volume: front-left: 32768 /  50% / -18.06 dB,   front-right: ...' -> 0.5 (the mean of the channel
    percentages as a fraction). None if unparsable."""
    for line in (text or "").splitlines():
        if "Volume:" not in line or line.strip().lower().startswith("base volume"):
            continue
        pcts = [int(p) for p in _PCT.findall(line.split("Volume:", 1)[1])]
        if pcts:
            return round(sum(pcts) / len(pcts) / 100.0, 2)
    return None


def parse_pactl_mute(text):
    """'Mute: yes' -> True, 'Mute: no' -> False, else None."""
    m = re.search(r"Mute:\s*(yes|no)\b", text or "", re.I)
    if not m:
        return None
    return m.group(1).lower() == "yes"


def parse_pactl_list(text, default_name=""):
    """`pactl list sinks` (or sources) -> list of {'id': name, 'name': description, 'default', 'volume',
    'muted'} (the same keys as sysconf.audio.parse_status items; the id is the pactl name).
    Monitor sources ('Monitor of ...', class monitor) are skipped."""
    items, cur = [], None

    def flush():
        if cur and cur.get("id") and not cur.get("monitor"):
            items.append({"id": cur["id"], "name": cur.get("name") or cur["id"],
                          "default": cur["id"] == default_name, "volume": cur.get("volume"),
                          "muted": bool(cur.get("muted"))})
    for raw in (text or "").splitlines():
        line = raw.strip()
        if re.match(r"^(Sink|Source) #\d+", raw):
            flush()
            cur = {}
            continue
        if cur is None:
            continue
        key, sep, value = line.partition(":")
        if not sep:
            continue
        key, value = key.strip(), value.strip()
        if key == "Name":
            cur["id"] = value
            if value.endswith(".monitor"):
                cur["monitor"] = True
        elif key == "Description":
            cur["name"] = value
        elif key == "Mute":
            cur["muted"] = value.lower() == "yes"
        elif key == "Volume" and "volume" not in cur:
            cur["volume"] = parse_pactl_volume("Volume: " + value)
        elif key == "device.class" and value.strip('"') == "monitor":
            cur["monitor"] = True
    flush()
    return items


def volume_argvs(backend):
    """{'get': [argv, ...], 'set': fn(fraction) -> argv, 'toggle_mute': argv} for 'wpctl' or 'pactl';
    None for no backend. 'get' lists the commands whose joined output parse_volume() reads."""
    if backend == "wpctl":
        return {"get": [wpctl_get_volume()], "set": wpctl_set_volume, "toggle_mute": wpctl_toggle_mute()}
    if backend == "pactl":
        return {"get": [pactl_get_volume(), pactl_get_mute()], "set": pactl_set_volume,
                "toggle_mute": pactl_toggle_mute()}
    return None


def parse_volume(backend, text):
    """(fraction, muted) from the joined output of volume_argvs(backend)['get'], or None."""
    if backend == "wpctl":
        return parse_wpctl_volume(text)
    if backend == "pactl":
        vol = parse_pactl_volume(text)
        if vol is None:
            return None
        return (vol, bool(parse_pactl_mute(text)))
    return None


def wpctl_get_volume():
    return ["wpctl", "get-volume", SINK]


def wpctl_set_volume(fraction):
    fraction = max(0.0, min(1.0, float(fraction)))
    return ["wpctl", "set-volume", SINK, f"{fraction:.2f}"]


def wpctl_toggle_mute():
    return ["wpctl", "set-mute", SINK, "toggle"]


def parse_wpctl_volume(text):
    """'Volume: 0.40 [MUTED]' -> (0.40, True). None if unparsable."""
    m = re.search(r"Volume:\s*([0-9]*\.?[0-9]+)", text or "")
    if not m:
        return None
    return (float(m.group(1)), "[MUTED]" in text)


def volume_icon(volume, muted):
    if volume is None:
        return "audio-volume-muted-symbolic"
    if muted or volume <= 0.0:
        return "audio-volume-muted-symbolic"
    if volume < 0.34:
        return "audio-volume-low-symbolic"
    if volume < 0.67:
        return "audio-volume-medium-symbolic"
    return "audio-volume-high-symbolic"


def nmcli_status():
    return ["nmcli", "-t", "-f", "TYPE,STATE,CONNECTION", "device"]


def nmcli_wifi_radio():
    return ["nmcli", "radio", "wifi"]


def nmcli_set_wifi(on):
    return ["nmcli", "radio", "wifi", "on" if on else "off"]


def nmcli_wifi_signal():
    return ["nmcli", "-t", "-f", "IN-USE,SIGNAL,SSID", "device", "wifi", "list", "--rescan", "no"]


def _split_terse(line):
    parts, cur, i = [], [], 0
    while i < len(line):
        if line[i] == "\\" and i + 1 < len(line):
            cur.append(line[i + 1])
            i += 2
            continue
        if line[i] == ":":
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(line[i])
        i += 1
    parts.append("".join(cur))
    return parts


def parse_nmcli_devices(text):
    """-> {'kind': 'wifi'|'ethernet'|'none', 'connection': str}"""
    best = {"kind": "none", "connection": ""}
    for line in (text or "").splitlines():
        parts = _split_terse(line)
        if len(parts) < 3:
            continue
        dtype, state, conn = parts[0], parts[1], parts[2]
        if not state.startswith("connected") or dtype not in ("ethernet", "wifi"):
            continue
        if dtype == "ethernet":
            return {"kind": "ethernet", "connection": conn}
        if dtype == "wifi" and best["kind"] == "none":
            best = {"kind": "wifi", "connection": conn}
    return best


def parse_wifi_signal(text):
    for line in (text or "").splitlines():
        parts = _split_terse(line)
        if len(parts) >= 2 and parts[0] == "*" and parts[1].isdigit():
            return int(parts[1])
    return None


def network_icon(kind, signal=None):
    if kind == "ethernet":
        return "network-wired-symbolic"
    if kind == "wifi":
        if signal is None:
            return "network-wireless-symbolic"
        if signal >= 75:
            return "network-wireless-signal-excellent-symbolic"
        if signal >= 50:
            return "network-wireless-signal-good-symbolic"
        if signal >= 25:
            return "network-wireless-signal-ok-symbolic"
        return "network-wireless-signal-weak-symbolic"
    return "network-offline-symbolic"


def led_backlight(names):
    """First LED-class device (sorted) whose name contains 'backlight' (phones often expose the panel
    backlight as an LED, for example 'lcd-backlight'), or None."""
    for n in sorted(names or []):
        if "backlight" in n:
            return n
    return None


def list_leds(root=LEDS_ROOT):
    try:
        return sorted(os.listdir(root))
    except OSError:
        return []


def brightness_target(backlights, leds):
    """None (use the backlight class, as before) when there is a backlight-class device; else the
    LED-class device to use, or False when there is nothing to control."""
    if backlights:
        return None
    led = led_backlight(leds)
    return led if led else False


def brightness_get(led=None):
    if led:
        return ["brightnessctl", "-m", "--class=leds", f"--device={led}", "info"]
    return ["brightnessctl", "-m", "-c", "backlight", "info"]


def brightness_set(percent, led=None):
    percent = max(1, min(100, int(round(percent))))
    if led:
        return ["brightnessctl", "-q", "--class=leds", f"--device={led}", "set", f"{percent}%"]
    return ["brightnessctl", "-q", "-c", "backlight", "set", f"{percent}%"]


def parse_brightness(text):
    """'intel_backlight,backlight,400,40%,1000' -> 40 (percent) or None."""
    for line in (text or "").splitlines():
        parts = line.split(",")
        if len(parts) >= 5 and parts[3].endswith("%"):
            try:
                return int(parts[3][:-1])
            except ValueError:
                return None
    return None


def gsettings_appearance(color_scheme, adw_accent, icon_theme_dark="Papirus-Dark", icon_theme_light="Papirus"):
    """argv lists that make GTK/libadwaita apps follow the Altura OS appearance."""
    dark = color_scheme == "dark"
    iface = "org.gnome.desktop.interface"
    return [
        ["gsettings", "set", iface, "color-scheme", "prefer-dark" if dark else "default"],
        ["gsettings", "set", iface, "gtk-theme", "Adwaita-dark" if dark else "Adwaita"],
        ["gsettings", "set", iface, "icon-theme", icon_theme_dark if dark else icon_theme_light],
        ["gsettings", "set", iface, "accent-color", adw_accent],
    ]

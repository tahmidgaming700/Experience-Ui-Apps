"""Parsers and argv builders for the quick-settings backends (nmcli, wpctl, brightnessctl, gsettings).
Pure functions; the UI runs the commands asynchronously."""
import re

SINK = "@DEFAULT_AUDIO_SINK@"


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


def brightness_get():
    return ["brightnessctl", "-m", "-c", "backlight", "info"]


def brightness_set(percent):
    percent = max(1, min(100, int(round(percent))))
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

"""Hardware detection for tablet mode and the tray. Reads /proc and /sys only; pure Python."""
import os

EV_KEY, EV_ABS = 1, 3
INPUT_PROP_DIRECT = 1
ABS_X, ABS_MT_POSITION_X = 0, 0x35
# A real keyboard has letter keys; power buttons, lid switches and hotkey devices do not.
LETTER_KEYS = (16, 17, 18, 30, 31, 32, 44, 45, 57)  # Q W E A S D Z X Space


def _bitmap(value, word_bits=64):
    """Kernel bitmap text ('1 0 fffffffe') -> set of bit numbers. Words are listed most significant first."""
    bits = set()
    words = (value or "").split()
    for idx, word in enumerate(reversed(words)):
        try:
            n = int(word, 16)
        except ValueError:
            continue
        b = 0
        while n:
            if n & 1:
                bits.add(idx * word_bits + b)
            n >>= 1
            b += 1
    return bits


def parse_input_devices(text):
    """Parse /proc/bus/input/devices into a list of dicts: name, handlers, ev, key, abs, prop (bit sets)."""
    devices, cur = [], None
    for line in text.splitlines() + [""]:
        line = line.strip()
        if not line:
            if cur:
                devices.append(cur)
            cur = None
            continue
        if cur is None:
            cur = {"name": "", "handlers": [], "ev": set(), "key": set(), "abs": set(), "prop": set()}
        tag, _, rest = line.partition(": ")
        if tag == "N":
            cur["name"] = rest.partition("=")[2].strip('"')
        elif tag == "H":
            cur["handlers"] = rest.partition("=")[2].split()
        elif tag == "B":
            key, _, val = rest.partition("=")
            key = key.lower()
            if key in ("ev", "key", "abs", "prop"):
                cur[key] = _bitmap(val)
    return devices


def is_keyboard(dev):
    return EV_KEY in dev["ev"] and all(k in dev["key"] for k in LETTER_KEYS)


def is_touchscreen(dev):
    """Direct-input absolute device (touchscreen or pen display), not a touchpad (touchpads are indirect)."""
    return (EV_ABS in dev["ev"] and INPUT_PROP_DIRECT in dev["prop"]
            and (ABS_MT_POSITION_X in dev["abs"] or ABS_X in dev["abs"]) and not is_keyboard(dev))


def input_summary(text):
    devs = parse_input_devices(text)
    return {
        "keyboards": [d["name"] for d in devs if is_keyboard(d)],
        "touchscreens": [d["name"] for d in devs if is_touchscreen(d)],
    }


def auto_tablet(text):
    """Tablet layout should be on automatically: a touchscreen and no physical keyboard."""
    s = input_summary(text)
    return bool(s["touchscreens"]) and not s["keyboards"]


def read_input_devices(path="/proc/bus/input/devices"):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def tablet_active(setting, devices_text=None):
    """setting is 'on', 'off' or 'auto'."""
    if setting == "on":
        return True
    if setting == "off":
        return False
    return auto_tablet(read_input_devices() if devices_text is None else devices_text)


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def batteries(root="/sys/class/power_supply"):
    """System batteries (not mice/keyboards): list of dicts name, capacity (int or None), status."""
    out = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    for name in names:
        base = os.path.join(root, name)
        if _read(os.path.join(base, "type")) != "Battery":
            continue
        if _read(os.path.join(base, "scope")) == "Device":
            continue
        if _read(os.path.join(base, "present")) == "0":
            continue
        cap = _read(os.path.join(base, "capacity"))
        out.append({"name": name, "capacity": int(cap) if cap.isdigit() else None,
                    "status": _read(os.path.join(base, "status")) or "Unknown"})
    return out


def battery_icon(capacity, status):
    if capacity is None:
        return "battery-missing-symbolic"
    level = max(0, min(100, int(round(capacity / 10.0)) * 10))
    charging = status in ("Charging", "Full")
    if status == "Full":
        return "battery-level-100-charged-symbolic"
    return f"battery-level-{level}{'-charging' if charging else ''}-symbolic"


def backlights(root="/sys/class/backlight"):
    try:
        return sorted(os.listdir(root))
    except OSError:
        return []

"""Power & battery logic: batteries from /sys/class/power_supply, logind button/lid actions."""
import os

from . import read_text

POWER_SUPPLY = "/sys/class/power_supply"
BUTTON_ACTIONS = (("suspend", "Sleep"), ("hibernate", "Hibernate"), ("poweroff", "Shut down"),
                  ("lock", "Lock the screen"), ("ignore", "Do nothing"))
LOGIND_KEYS = {"lid": "HandleLidSwitch", "lid-ac": "HandleLidSwitchExternalPower", "power": "HandlePowerKey"}


def _int(text):
    try:
        return int(text.strip())
    except (ValueError, AttributeError):
        return None


def read_batteries(root=POWER_SUPPLY):
    out, on_ac = [], None
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return [], None
    for name in names:
        d = os.path.join(root, name)
        kind = read_text(os.path.join(d, "type")).strip()
        if kind == "Mains":
            online = _int(read_text(os.path.join(d, "online")))
            if online is not None:
                on_ac = bool(online) or bool(on_ac)
            continue
        if kind != "Battery" or read_text(os.path.join(d, "scope")).strip() == "Device":
            continue
        vals = {k: _int(read_text(os.path.join(d, k))) for k in
                ("capacity", "energy_now", "energy_full", "power_now", "charge_now", "charge_full", "current_now")}
        status = read_text(os.path.join(d, "status")).strip() or "Unknown"
        out.append({"name": name, "status": status, **vals,
                    "model": read_text(os.path.join(d, "model_name")).strip()})
    return out, on_ac


def time_estimate_minutes(bat):
    """Minutes to empty (discharging) or to full (charging), or None."""
    now, full, rate = bat.get("energy_now"), bat.get("energy_full"), bat.get("power_now")
    if now is None or rate is None:
        now, full, rate = bat.get("charge_now"), bat.get("charge_full"), bat.get("current_now")
    if not rate or now is None:
        return None
    if bat["status"] == "Discharging":
        return int(now / rate * 60)
    if bat["status"] == "Charging" and full:
        return int(max(0, full - now) / rate * 60)
    return None


def percent(bat):
    if bat.get("capacity") is not None:
        return max(0, min(100, bat["capacity"]))
    now, full = bat.get("energy_now"), bat.get("energy_full")
    if now is None or not full:
        now, full = bat.get("charge_now"), bat.get("charge_full")
    if now is None or not full:
        return None
    return max(0, min(100, round(now * 100 / full)))


def describe(bat):
    pct = percent(bat)
    mins = time_estimate_minutes(bat)
    parts = [f"{pct}%" if pct is not None else "Unknown charge"]
    status = {"Discharging": "on battery", "Charging": "charging", "Full": "fully charged",
              "Not charging": "plugged in, not charging"}.get(bat["status"], bat["status"].lower())
    parts.append(status)
    if mins is not None and mins < 48 * 60:
        h, m = divmod(mins, 60)
        left = (f"{h} h {m} min" if h else f"{m} min")
        parts.append(f"about {left} left" if bat["status"] == "Discharging" else f"full in about {left}")
    return ", ".join(parts)


def logind_dropin(settings):
    """Text of /etc/systemd/logind.conf.d/50-altura-settings.conf for {'lid': 'suspend', ...}."""
    lines = ["# Written by Altura OS Settings (altura-settings-helper). Edit there, not here.", "[Login]"]
    for key in ("lid", "lid-ac", "power"):
        if key in settings:
            lines.append(f"{LOGIND_KEYS[key]}={settings[key]}")
    return "\n".join(lines) + "\n"


def parse_logind(text):
    out = {}
    rev = {v: k for k, v in LOGIND_KEYS.items()}
    for line in (text or "").splitlines():
        k, sep, v = line.strip().partition("=")
        if sep and k in rev:
            out[rev[k]] = v.strip()
    return out

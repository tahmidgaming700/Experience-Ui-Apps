"""Settings that live outside the shell's own shell.json: ~/.config/altura/settings.json.

config.py drops keys it does not know, so the new system settings (idle timeouts, night light,
display modes, on-screen keyboard) are kept here. `altura-settings --session-helpers` applies them at
sign-in (swayidle, wlsunset, display modes) and Settings applies them again when they change.
"""
import json
import os
import re
import tempfile

from . import config_home

TIMEOUT_CHOICES = (0, 60, 120, 300, 600, 900, 1800, 3600)   # seconds; 0 = never
LID_ACTIONS = ("suspend", "hibernate", "poweroff", "lock", "ignore")
NIGHT_TEMPS = (3000, 3500, 4000, 4500, 5000)
DEFAULTS = {
    "lock_after": 600,         # lock the screen after this much idle time
    "screen_off_after": 900,   # turn screens off
    "sleep_after": 1800,       # suspend (on AC and battery alike)
    "night_light": False,
    "night_light_temp": 4000,
    "night_light_from": "20:00",
    "night_light_to": "07:00",
    "osk_enabled": False,
    "display_modes": {},       # output -> {"mode": wlr-randr mode string, "transform": "normal"}
}
_HHMM = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
_MODE = re.compile(r"[0-9]{2,5}x[0-9]{2,5}(@[0-9]{1,3}(\.[0-9]{1,3})?)?")
TRANSFORMS = ("normal", "90", "180", "270", "flipped", "flipped-90", "flipped-180", "flipped-270")
_OUTPUT = re.compile(r"[A-Za-z0-9._-]{1,64}")


def _valid_modes(v):
    if not isinstance(v, dict):
        return False
    for k, m in v.items():
        if not (isinstance(k, str) and _OUTPUT.fullmatch(k) and isinstance(m, dict)):
            return False
        if "mode" in m and not (isinstance(m["mode"], str) and _MODE.fullmatch(m["mode"])):
            return False
        if "transform" in m and m["transform"] not in TRANSFORMS:
            return False
    return True


VALIDATORS = {
    "lock_after": lambda v: v in TIMEOUT_CHOICES,
    "screen_off_after": lambda v: v in TIMEOUT_CHOICES,
    "sleep_after": lambda v: v in TIMEOUT_CHOICES,
    "night_light": lambda v: isinstance(v, bool),
    "night_light_temp": lambda v: v in NIGHT_TEMPS,
    "night_light_from": lambda v: isinstance(v, str) and bool(_HHMM.fullmatch(v)),
    "night_light_to": lambda v: isinstance(v, str) and bool(_HHMM.fullmatch(v)),
    "osk_enabled": lambda v: isinstance(v, bool),
    "display_modes": _valid_modes,
}


def path(env=None):
    return os.path.join(config_home(env), "altura", "settings.json")


def _merge(base, layer):
    out = dict(base)
    for k, v in (layer or {}).items():
        if k in VALIDATORS and VALIDATORS[k](v):
            out[k] = v
    return out


def load(env=None, file=None):
    try:
        with open(file or path(env), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    return _merge(DEFAULTS, data if isinstance(data, dict) else {})


def save(changes, env=None, file=None):
    file = file or path(env)
    cur = load(env, file)
    cur = _merge(cur, changes)
    os.makedirs(os.path.dirname(file), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".settings.", dir=os.path.dirname(file))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(cur, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, file)
    return cur


def swayidle_argv(p):
    """swayidle command for the idle settings. Screens are switched off with wlopm (wlr output power)."""
    argv = ["swayidle", "-w"]
    if p["lock_after"]:
        argv += ["timeout", str(p["lock_after"]), "altura-shellctl power lock"]
    if p["screen_off_after"]:
        argv += ["timeout", str(p["screen_off_after"]), "wlopm --off '*'", "resume", "wlopm --on '*'"]
    if p["sleep_after"]:
        argv += ["timeout", str(p["sleep_after"]), "systemctl suspend"]
    argv += ["before-sleep", "altura-shellctl power lock"]
    return argv


def wlsunset_argv(p):
    """wlsunset with a fixed evening/morning schedule (no location needed). None when night light is off."""
    if not p["night_light"]:
        return None
    return ["wlsunset", "-t", str(p["night_light_temp"]), "-T", "6500",
            "-s", p["night_light_from"], "-S", p["night_light_to"]]


def display_mode_argvs(p, present_outputs):
    out = []
    for name, m in sorted(p["display_modes"].items()):
        if name not in present_outputs:
            continue
        argv = ["wlr-randr", "--output", name]
        if m.get("mode"):
            argv += ["--mode", m["mode"]]
        if m.get("transform"):
            argv += ["--transform", m["transform"]]
        if len(argv) > 3:
            out.append(argv)
    return out


def human_timeout(seconds):
    if not seconds:
        return "Never"
    if seconds < 3600:
        n = seconds // 60
        return f"{n} minute" + ("s" if n != 1 else "")
    n = seconds // 3600
    return f"{n} hour" + ("s" if n != 1 else "")

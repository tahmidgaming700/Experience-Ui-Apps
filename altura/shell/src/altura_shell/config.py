"""Altura OS shell settings: system defaults, admin overrides and the user's file. Pure Python."""
import json
import os
import tempfile

SYSTEM_DEFAULTS = "/usr/share/altura/shell/defaults.json"
ADMIN_OVERRIDES = "/etc/altura/shell.json"
ACCENTS = {
    "sky": "#3D8BFF", "cyan": "#3CD6E8", "violet": "#8B5CF6",
    "rose": "#F472B6", "mint": "#34D399", "amber": "#FBBF24",
}
# libadwaita 1.6+ accent names (org.gnome.desktop.interface accent-color) closest to ours.
ADW_ACCENTS = {"sky": "blue", "cyan": "teal", "violet": "purple", "rose": "pink", "mint": "green", "amber": "yellow"}
BUILTIN = {
    "version": 1,
    "taskbar_pinned": ["org.gnome.Nautilus.desktop", "firefox-esr.desktop", "chromium.desktop",
                       "foot.desktop", "org.codeberg.dnkl.foot.desktop", "altura-settings.desktop"],
    "start_pinned": ["org.gnome.Nautilus.desktop", "firefox-esr.desktop", "chromium.desktop",
                     "org.gnome.TextEditor.desktop", "foot.desktop", "org.codeberg.dnkl.foot.desktop",
                     "altura-settings.desktop",
                     "org.gnome.Software.desktop", "org.gnome.Calculator.desktop", "org.gnome.Loupe.desktop",
                     "org.gnome.Papers.desktop", "org.gnome.Evince.desktop", "vlc.desktop",
                     "org.gnome.Totem.desktop", "libreoffice-startcenter.desktop", "gimp.desktop",
                     "org.gnome.Characters.desktop", "org.gnome.SystemMonitor.desktop",
                     "org.gnome.DiskUtility.desktop"],
    "accent": "sky",
    "color_scheme": "dark",
    "tablet_mode": "auto",
    "wallpaper": "/usr/share/altura/wallpapers/altura-glass-dark.jpg",
    "clock_24h": True,
    "do_not_disturb": False,
    "display_scales": {},
    "usage": {},
    # "auto" = desktop; "phone" = status bar, home grid, navigation bar (see layout.py)
    "layout": "auto",
    # on-screen keyboard for touch layouts: "auto" prefers squeekboard, else wvkbd
    "osk": "auto",
}
VALIDATORS = {
    "taskbar_pinned": lambda v: isinstance(v, list) and all(isinstance(x, str) and x.endswith(".desktop") for x in v),
    "start_pinned": lambda v: isinstance(v, list) and all(isinstance(x, str) and x.endswith(".desktop") for x in v),
    "accent": lambda v: v in ACCENTS,
    "color_scheme": lambda v: v in ("dark", "light"),
    "tablet_mode": lambda v: v in ("auto", "on", "off"),
    "wallpaper": lambda v: isinstance(v, str) and v.startswith("/"),
    "clock_24h": lambda v: isinstance(v, bool),
    "do_not_disturb": lambda v: isinstance(v, bool),
    "display_scales": lambda v: isinstance(v, dict) and all(
        isinstance(k, str) and isinstance(x, (int, float)) and x in (1.0, 1.25, 1.5, 1.75, 2.0) for k, x in v.items()),
    "usage": lambda v: isinstance(v, dict) and all(isinstance(k, str) and isinstance(n, int) for k, n in v.items()),
    "layout": lambda v: v in ("auto", "desktop", "phone"),
    "osk": lambda v: v in ("auto", "squeekboard", "wvkbd"),
}


def user_config_path(env=None):
    env = os.environ if env is None else env
    base = env.get("XDG_CONFIG_HOME") or os.path.join(env.get("HOME", os.path.expanduser("~")), ".config")
    return os.path.join(base, "altura", "shell.json")


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def merge(base, layer):
    out = dict(base)
    for key, value in layer.items():
        check = VALIDATORS.get(key)
        if check is not None and check(value):
            out[key] = value
    return out


def load(paths=None, env=None):
    """Merged settings. paths: list of files lowest priority first (default: system, admin, user)."""
    if paths is None:
        paths = [SYSTEM_DEFAULTS, ADMIN_OVERRIDES, user_config_path(env)]
    cfg = dict(BUILTIN)
    for p in paths:
        cfg = merge(cfg, _read_json(p))
    return cfg


def save_user(changes, path=None, env=None):
    """Merge valid `changes` into the user's file atomically. Returns the dict written."""
    path = path or user_config_path(env)
    current = merge({}, _read_json(path))
    current = merge(current, changes)
    current["version"] = 1
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".shell.", dir=os.path.dirname(path))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(current, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)
    return current


def pin(pinned, desktop_id, index=None):
    out = [x for x in pinned if x != desktop_id]
    if index is None or index >= len(out):
        out.append(desktop_id)
    else:
        out.insert(max(0, index), desktop_id)
    return out


def unpin(pinned, desktop_id):
    return [x for x in pinned if x != desktop_id]


def move(pinned, desktop_id, delta):
    if desktop_id not in pinned:
        return list(pinned)
    out = list(pinned)
    i = out.index(desktop_id)
    j = max(0, min(len(out) - 1, i + delta))
    out.insert(j, out.pop(i))
    return out


def resolve_pinned(pinned, apps):
    """Pinned ids that exist as visible apps, in pinned order (missing apps are skipped)."""
    by_id = {a.id: a for a in apps}
    return [by_id[x] for x in pinned if x in by_id]


def record_launch(usage, desktop_id, cap=1000):
    out = dict(usage)
    out[desktop_id] = min(cap, out.get(desktop_id, 0) + 1)
    return out

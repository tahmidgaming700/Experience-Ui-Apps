"""Apps page logic: startup apps (~/.config/autostart), installed apps and Flatpak uninstall."""
import os
import re

from . import config_home
from .. import desktopentries

_FLATPAK_REF = re.compile(r"[A-Za-z][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+){2,}")


def autostart_dirs(env=None):
    env = os.environ if env is None else env
    dirs = [os.path.join(config_home(env), "autostart")]
    for d in (env.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":"):
        if d:
            dirs.append(os.path.join(d, "autostart"))
    return dirs


def startup_apps(env=None, locales=None):
    """[(entry, enabled, user_path)] for autostart entries (user dir shadows system dirs)."""
    seen, out = set(), []
    dirs = autostart_dirs(env)
    for d in dirs:
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for fn in names:
            if not fn.endswith(".desktop") or fn in seen:
                continue
            seen.add(fn)
            e = desktopentries.parse_desktop_file(os.path.join(d, fn), fn, locales or ["C"])
            if e is None or e.type != "Application" or e.no_display:
                continue
            enabled = not e.hidden
            out.append((e, enabled, os.path.join(dirs[0], fn)))
    out.sort(key=lambda t: t[0].name.lower())
    return out


def autostart_override(source_path, enabled):
    """Text for ~/.config/autostart/<id>: a copy of the entry with Hidden set (spec: Hidden=true disables)."""
    try:
        with open(source_path, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError:
        lines = ["[Desktop Entry]", "Type=Application", f"Name={os.path.basename(source_path)}", "Exec=true"]
    out, in_main, done = [], False, False
    for line in lines:
        s = line.strip()
        if s.startswith("["):
            if in_main and not done:
                out.append(f"Hidden={'false' if enabled else 'true'}")
                done = True
            in_main = s == "[Desktop Entry]"
        elif in_main and s.startswith("Hidden="):
            continue
        out.append(line)
    if not done:
        out.append(f"Hidden={'false' if enabled else 'true'}")
    return "\n".join(out) + "\n"


def flatpak_ref(entry):
    """Flatpak app id for desktop entries exported by Flatpak, else None."""
    path = entry.path or ""
    if "/flatpak/exports/share/applications/" in path:
        ref = entry.id[:-len(".desktop")] if entry.id.endswith(".desktop") else entry.id
        return ref if _FLATPAK_REF.fullmatch(ref) else None
    return None


def flatpak_uninstall_argv(ref, user_install):
    if not _FLATPAK_REF.fullmatch(ref or ""):
        raise ValueError(f"bad flatpak ref {ref!r}")
    return ["flatpak", "uninstall", "-y", "--noninteractive", "--user" if user_install else "--system", ref]


def is_user_flatpak(entry, env=None):
    env = os.environ if env is None else env
    home = env.get("HOME") or os.path.expanduser("~")
    return (entry.path or "").startswith(os.path.join(home, ".local", "share", "flatpak"))

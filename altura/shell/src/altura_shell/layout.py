"""Shell layout selection (desktop or phone) and small session facts used by the phone layout.
Pure Python (no GTK), so it is unit-tested without a display.

Layout resolution, highest priority first:
  1. the command line: --layout=desktop|phone (or --layout desktop|phone)
  2. the environment: ALTURA_SHELL_LAYOUT=desktop|phone
  3. the settings file: "layout": "auto" | "desktop" | "phone"   ("auto" means desktop)
"""
import os
import shutil

LAYOUTS = ("desktop", "phone")
CONFIG_LAYOUTS = ("auto",) + LAYOUTS
DEFAULT_LAYOUT = "desktop"
ENV_LAYOUT = "ALTURA_SHELL_LAYOUT"

OSK_CHOICES = ("auto", "squeekboard", "wvkbd")
SQUEEKBOARD = "squeekboard"
WVKBD = "wvkbd-mobintl"

# A one-line notice another system component may write (for example "do not do X now").
# The shell shows only the first line of the file; it adds no meaning of its own.
BANNER_FILE = "/run/altura/banner"
ENV_BANNER = "ALTURA_BANNER_FILE"
BANNER_MAX = 160

LAYOUT_MARKER = "altura-shell.layout"


class UsageError(ValueError):
    """A bad command-line value (the shell exits with status 2)."""


def parse_args(argv):
    """argv (without the program name) -> (layout or None, remaining args).
    Raises UsageError for a --layout without a value or with an unknown value."""
    layout = None
    rest = []
    args = list(argv)
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--layout":
            if i + 1 >= len(args):
                raise UsageError("--layout needs a value: desktop or phone")
            value = args[i + 1]
            i += 2
        elif a.startswith("--layout="):
            value = a.split("=", 1)[1]
            i += 1
        else:
            rest.append(a)
            i += 1
            continue
        if value not in LAYOUTS:
            raise UsageError(f"unknown layout {value!r}: use desktop or phone")
        layout = value
    return layout, rest


def resolve(cli=None, env=None, cfg=None):
    """The layout to use: 'desktop' or 'phone'. Invalid environment or settings values are ignored."""
    if cli in LAYOUTS:
        return cli
    env = os.environ if env is None else env
    value = (env.get(ENV_LAYOUT) or "").strip().lower()
    if value in LAYOUTS:
        return value
    setting = (cfg or {}).get("layout", "auto")
    if setting in LAYOUTS:
        return setting
    return DEFAULT_LAYOUT


def osk_choice(setting="auto", which=shutil.which):
    """Which on-screen keyboard to use: 'squeekboard', 'wvkbd' or None (none installed).
    'auto' prefers squeekboard (it shows itself when a text field gets focus); an explicit choice that is
    not installed falls back to the other keyboard."""
    have_sq = which(SQUEEKBOARD) is not None
    have_wv = which(WVKBD) is not None
    if setting == "wvkbd":
        order = (("wvkbd", have_wv), ("squeekboard", have_sq))
    else:
        order = (("squeekboard", have_sq), ("wvkbd", have_wv))
    for name, present in order:
        if present:
            return name
    return None


def banner_path(env=None):
    env = os.environ if env is None else env
    return env.get(ENV_BANNER) or BANNER_FILE


def read_banner(path=None, env=None, limit=BANNER_MAX):
    """First non-empty line of the banner file (stripped, at most `limit` characters), or None when the
    file is missing, unreadable or empty."""
    path = path or banner_path(env)
    try:
        with open(path, "rb") as fh:
            data = fh.read(4096)
    except OSError:
        return None
    text = data.decode("utf-8", "replace")
    for line in text.splitlines():
        line = "".join(ch for ch in line if ch.isprintable()).strip()
        if line:
            return line if len(line) <= limit else line[: limit - 1].rstrip() + "\u2026"
    return None


def compositor_name(env=None):
    """Compositor name for Settings > About: $ALTURA_COMPOSITOR, else the first entry of
    $XDG_CURRENT_DESKTOP that is not the desktop's own name or a generic library name."""
    env = os.environ if env is None else env
    explicit = (env.get("ALTURA_COMPOSITOR") or "").strip()
    if explicit:
        return explicit
    skip = {"altura", "wlroots", "gnome", ""}
    for part in (env.get("XDG_CURRENT_DESKTOP") or "").split(":"):
        if part.strip().lower() not in skip:
            return part.strip()
    return "an unknown compositor"


def write_layout_marker(layout, env=None):
    """$XDG_RUNTIME_DIR/altura-shell.layout = the active layout (written next to altura-shell.ready, so
    session tests can tell which layout came up). Returns the path, or None if it cannot be written."""
    env = os.environ if env is None else env
    run = env.get("XDG_RUNTIME_DIR")
    if not run or not os.path.isdir(run):
        return None
    path = os.path.join(run, LAYOUT_MARKER)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(layout + "\n")
        os.replace(tmp, path)
    except OSError:
        return None
    return path


def clear_layout_marker(env=None):
    env = os.environ if env is None else env
    run = env.get("XDG_RUNTIME_DIR")
    if run:
        try:
            os.unlink(os.path.join(run, LAYOUT_MARKER))
        except OSError:
            pass


def switcher_items(toplevels, find_entry=None):
    """Cards for the phone app switcher from ToplevelManager.toplevels values: list of dicts
    {'toplevel', 'title', 'icon', 'name'} in opening order. Toplevels that are not ready yet are skipped."""
    out = []
    for t in sorted(toplevels, key=lambda t: t.uid):
        if not getattr(t, "ready", True):
            continue
        entry = find_entry(t.app_id) if find_entry else None
        name = entry.name if entry else (t.app_id or t.title or "App")
        out.append({"toplevel": t, "title": t.title or name, "name": name,
                    "icon": (entry.icon if entry else "") or t.app_id or "application-x-executable"})
    return out

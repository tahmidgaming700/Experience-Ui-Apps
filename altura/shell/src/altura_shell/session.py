"""Session helpers without GTK: wallpaper (swaybg), appearance (gsettings), the shell-ready marker."""
import os
import signal
import subprocess

from . import VERSION, config, controls, ipc

READY_NAME = "altura-shell.ready"
WALLPAPER_DIR = "/usr/share/altura/wallpapers"
FALLBACK_COLOR = "#0A0F24"


LAYER_SHELL_MARKER = "ALTURA_LAYER_SHELL_PRELOADED"


def runtime_dir(env=None):
    return ipc.runtime_dir(env)


def strip_layer_shell_preload(env=None):
    """bin/altura-shell preloads libgtk4-layer-shell for the shell process only and names the library in
    $ALTURA_LAYER_SHELL_PRELOADED. Remove it (and the marker) from env, so programs the shell starts do
    not inherit it: with libgtk-4 preloaded, GTK3 apps (Firefox ESR and others) deadlock at gtk_init.
    Changing os.environ also calls unsetenv/putenv, so GIO launches (which read the C environment) are
    covered too. Returns True when something was removed."""
    env = os.environ if env is None else env
    lib = env.pop(LAYER_SHELL_MARKER, None)
    if not lib:
        return False
    rest = [p for p in env.get("LD_PRELOAD", "").replace(" ", ":").split(":") if p and p != lib]
    if rest:
        env["LD_PRELOAD"] = ":".join(rest)
    else:
        env.pop("LD_PRELOAD", None)
    return True


def write_ready(env=None, version=VERSION):
    """Contract: $XDG_RUNTIME_DIR/altura-shell.ready contains the shell version once the panel is mapped."""
    path = os.path.join(runtime_dir(env), READY_NAME)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(version + "\n")
    os.replace(tmp, path)
    return path


def clear_ready(env=None):
    try:
        os.unlink(os.path.join(runtime_dir(env), READY_NAME))
    except OSError:
        pass


def wallpaper_dir(env=None):
    """First $XDG_DATA_DIRS/altura/wallpapers that exists (normally /usr/share/altura/wallpapers)."""
    env = os.environ if env is None else env
    for d in (env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"):
        cand = os.path.join(d, "altura", "wallpapers")
        if d and os.path.isdir(cand):
            return cand
    return WALLPAPER_DIR


def list_wallpapers(directory=None):
    directory = directory or wallpaper_dir()
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return []
    return [os.path.join(directory, n) for n in names if n.lower().endswith((".jpg", ".jpeg", ".png"))]


def swaybg_argv(path, exists=os.path.isfile):
    if path and exists(path):
        return ["swaybg", "-m", "fill", "-i", path]
    return ["swaybg", "-c", FALLBACK_COLOR]


def _pidfile(env=None):
    return os.path.join(runtime_dir(env), "altura-swaybg.pid")


def start_wallpaper(path=None, env=None):
    """(Re)start swaybg with the configured wallpaper. Only kills the swaybg this helper started."""
    env = os.environ if env is None else env
    path = path or config.load(env=env)["wallpaper"]
    pidfile = _pidfile(env)
    try:
        with open(pidfile, encoding="utf-8") as fh:
            old = int(fh.read().strip())
        with open(f"/proc/{old}/comm", encoding="utf-8") as fh:
            if fh.read().strip() == "swaybg":
                os.kill(old, signal.SIGTERM)
    except (OSError, ValueError):
        pass
    try:
        p = subprocess.Popen(swaybg_argv(path), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    except FileNotFoundError:
        return None
    with open(pidfile, "w", encoding="utf-8") as fh:
        fh.write(str(p.pid))
    return p.pid


def apply_appearance(cfg=None, run=subprocess.run):
    cfg = cfg or config.load()
    for argv in controls.gsettings_appearance(cfg["color_scheme"], config.ADW_ACCENTS[cfg["accent"]]):
        try:
            run(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass


def _size_of(name):
    import re
    m = re.search(r"-(\d+)x(\d+)\.(?:jpe?g|png)$", name, re.I)
    return (int(m.group(1)), int(m.group(2))) if m else None


def wallpaper_designs(directory=None, listing=None):
    """{design_name: [paths with a WxH suffix]} for the shipped wallpapers (symlinks skipped)."""
    paths = list_wallpapers(directory) if listing is None else listing
    out = {}
    for p in paths:
        if listing is None and os.path.islink(p):
            continue
        name = os.path.basename(p)
        size = _size_of(name)
        if size is None:
            continue
        design = name[: name.rindex("-")]
        out.setdefault(design, []).append(p)
    return {k: sorted(v) for k, v in sorted(out.items())}


def pick_variant(paths, screen_w, screen_h):
    """The variant whose aspect ratio is closest to the screen's; larger wins ties."""
    want = screen_w / float(screen_h or 1)
    best, key = None, None
    for p in paths:
        size = _size_of(os.path.basename(p))
        if not size:
            continue
        k = (abs(size[0] / float(size[1]) - want), -size[0] * size[1])
        if key is None or k < key:
            best, key = p, k
    return best

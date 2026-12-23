"""Status of Windows-program support (Wine), Android apps (Waydroid) and Flathub. Pure Python."""
import configparser
import os
import shutil

WAYDROID_CFG = "/var/lib/waydroid/waydroid.cfg"
WAYDROID_DEFAULT_IMAGES = ("/var/lib/waydroid/images", "/usr/share/waydroid-extra/images", "/etc/waydroid-extra/images")
FLATPAK_SYSTEM_REPO_CONFIG = "/var/lib/flatpak/repo/config"


def waydroid_images_path(cfg_path=WAYDROID_CFG):
    parser = configparser.ConfigParser(interpolation=None)
    try:
        if not parser.read(cfg_path, encoding="utf-8"):
            return None
    except configparser.Error:
        return None
    return parser.get("waydroid", "images_path", fallback=None)


def waydroid_status(which=shutil.which, cfg_path=WAYDROID_CFG, isfile=os.path.isfile):
    """{'installed': bool, 'initialised': bool, 'images_path': str|None}"""
    installed = which("waydroid") is not None
    images = waydroid_images_path(cfg_path) if installed else None
    initialised = bool(images) and isfile(os.path.join(images, "system.img")) and isfile(
        os.path.join(images, "vendor.img"))
    return {"installed": installed, "initialised": initialised, "images_path": images}


def wine_binary(which=shutil.which):
    """Debian's wine package installs wine-stable and points /usr/bin/wine at it via alternatives."""
    for name in ("wine", "wine-stable"):
        if which(name):
            return name
    return None


def wine_status(which=shutil.which):
    name = wine_binary(which)
    return {"installed": name is not None, "path": which(name) if name else None, "command": name}


def flathub_configured(paths=(FLATPAK_SYSTEM_REPO_CONFIG,), env=None):
    env = os.environ if env is None else env
    home = env.get("HOME", os.path.expanduser("~"))
    user_cfg = os.path.join(env.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share"),
                            "flatpak", "repo", "config")
    for p in list(paths) + [user_cfg]:
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                if '[remote "flathub"]' in fh.read():
                    return True
        except OSError:
            continue
    return False


def flatpak_status(which=shutil.which, paths=(FLATPAK_SYSTEM_REPO_CONFIG,), env=None):
    installed = which("flatpak") is not None
    return {"installed": installed, "flathub": installed and flathub_configured(paths, env)}

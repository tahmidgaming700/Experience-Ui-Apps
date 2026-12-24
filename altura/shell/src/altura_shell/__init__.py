"""Altura OS desktop shell: taskbar, Start menu, tray, notifications, desktop and settings."""
import os

# The Altura OS version: the image's /usr/share/altura/VERSION (installed from altura/VERSION by
# "make install"), or altura/VERSION when run from the repository. The literal is only the last
# resort; tests/altura/test_shell_logic.py checks that it matches altura/VERSION.
VERSION_FALLBACK = "1.1"


def _read_version(paths):
    for p in paths:
        try:
            with open(p, encoding="utf-8") as f:
                v = f.read().strip()
        except OSError:
            continue
        if v and len(v) <= 32 and all(c.isalnum() or c in ".-+~" for c in v):
            return v
    return VERSION_FALLBACK


VERSION = _read_version([
    "/usr/share/altura/VERSION",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "VERSION"),
])
APP_ID = "os.altura.Shell"
SETTINGS_APP_ID = "os.altura.Settings"

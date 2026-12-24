"""`altura-settings --session-helpers`: (re)start swayidle and wlsunset and apply saved display modes.

Run at sign-in (from altura-session-start) and by Settings whenever an idle or night light setting
changes. Only ever touches processes of the calling user.
"""
import os
import shutil

from . import DEFAULT, prefs
from .. import display


def restart_idle(p, runner=DEFAULT, which=shutil.which, uid=None):
    uid = os.getuid() if uid is None else uid
    runner.run(["pkill", "-u", str(uid), "-x", "swayidle"], timeout=10)
    if which("swayidle"):
        return runner.spawn(prefs.swayidle_argv(p))
    return False


def restart_night_light(p, runner=DEFAULT, which=shutil.which, uid=None):
    uid = os.getuid() if uid is None else uid
    runner.run(["pkill", "-u", str(uid), "-x", "wlsunset"], timeout=10)
    argv = prefs.wlsunset_argv(p)
    if argv and which("wlsunset"):
        return runner.spawn(argv)
    return False


def apply_display_modes(p, runner=DEFAULT):
    res = runner.run(display.list_argv(), timeout=10)
    outs = display.parse_json(res.out) if res.ok else None
    if outs is None:
        res = runner.run(display.list_text_argv(), timeout=10)
        outs = display.parse_text(res.out) if res.ok else []
    done = []
    for argv in prefs.display_mode_argvs(p, {o["name"] for o in outs}):
        done.append((argv, runner.run(argv, timeout=10).rc))
    return done


def main(runner=DEFAULT):
    p = prefs.load()
    apply_display_modes(p, runner)
    restart_idle(p, runner)
    restart_night_light(p, runner)
    return 0

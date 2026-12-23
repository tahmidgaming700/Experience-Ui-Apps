"""altura-install-android-app: install an Android package (.apk) into Waydroid.

Altura OS is not Android. Android apps run in Waydroid, a container. If Waydroid has not been
initialised yet, its Android images (LineageOS-based, about 1 GB) must be downloaded first; this only
happens after the user confirms, and 'waydroid init' runs through pkexec (administrator password).
"""
import os
import sys
import time

TITLE = "Android app"
USAGE = "usage: altura-install-android-app FILE.apk"
DOWNLOAD_TEXT = (
    "Android apps run in Waydroid, a container on Altura OS. Before the first app can be installed, "
    "Waydroid has to download its Android system images (LineageOS-based, about 1 GB) from the "
    "Waydroid download servers, then set them up. You will be asked for the administrator password.\n\n"
    "Download and set up Android app support now?")


def parse_args(argv):
    args = list(argv[1:])
    if args and args[0] == "--":
        args = args[1:]
    if len(args) != 1 or args[0] in ("-h", "--help"):
        raise ValueError(USAGE)
    target = args[0]
    if target.startswith("file://"):
        from urllib.parse import unquote, urlparse
        target = unquote(urlparse(target).path)
    if not target.lower().endswith(".apk"):
        raise ValueError(f"{os.path.basename(target)} is not an Android package (.apk).")
    return os.path.abspath(target)


def session_running(status_text):
    for line in (status_text or "").splitlines():
        key, _, value = line.partition(":")
        if key.strip() == "Session":
            return value.strip().upper() == "RUNNING"
    return False


def workflow(argv, env, runner, ui, status=None, isfile=os.path.isfile, sleep=time.sleep, wait_s=90):
    from altura_shell.appsupport import waydroid_status
    try:
        apk = parse_args(argv)
    except ValueError as exc:
        ui.error(TITLE, str(exc))
        return 2
    if not isfile(apk):
        ui.error(TITLE, f"The file {apk} does not exist.")
        return 2
    st = status() if status else waydroid_status(which=runner.which)
    if not st["installed"]:
        ui.error(TITLE, "Android app support (Waydroid) is not installed on this system, so "
                        f"{os.path.basename(apk)} cannot be installed.")
        return 3
    if not st["initialised"]:
        if not ui.confirm("Set up Android app support?", DOWNLOAD_TEXT, ok_label="Download (about 1 GB)"):
            return 1
        with ui.progress("Setting up Android app support",
                         "Downloading and unpacking the Android images. This can take a while."):
            rc, _out, err = runner.run(["pkexec", "waydroid", "init"])
        if rc != 0:
            ui.error(TITLE, "Android app support could not be set up.\n\n" + (err or "")[-800:])
            return 4
    rc, out, _err = runner.run(["waydroid", "status"], timeout=20)
    if not session_running(out):
        runner.spawn(["waydroid", "session", "start"], env=env)
        with ui.progress("Starting Android app support", "Starting the Android container..."):
            deadline = wait_s
            while deadline > 0:
                sleep(2)
                deadline -= 2
                rc, out, _err = runner.run(["waydroid", "status"], timeout=20)
                if session_running(out):
                    break
        if not session_running(out):
            ui.error(TITLE, "The Android container did not start. Try again, or run "
                            "'waydroid session start' in a terminal to see why.")
            return 5
    with ui.progress("Installing Android app", f"Installing {os.path.basename(apk)}..."):
        rc, _out, err = runner.run(["waydroid", "app", "install", apk], timeout=600)
    if rc != 0:
        ui.error(TITLE, f"{os.path.basename(apk)} could not be installed.\n\n" + (err or "")[-800:])
        return 6
    ui.info("App installed", f"{os.path.basename(apk)} was installed. It appears in Start > All apps.")
    return 0


def main(argv=None, env=None):
    from .common import Runner, make_ui, run_with_ui
    argv = sys.argv if argv is None else argv
    env = dict(os.environ) if env is None else env
    ui = make_ui(TITLE, env)
    return run_with_ui(ui, lambda u: workflow(argv, env, Runner(), u))

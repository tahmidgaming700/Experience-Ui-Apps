"""altura-run-windows-app: open a Windows program (.exe, .msi, .bat, .com) with Wine.

Uses one Wine prefix per user (~/.local/share/altura/wine/default unless ALTURA_WINEPREFIX is set).
The first run creates the prefix with 'wineboot --init' behind a progress dialog. Wine runs many, but
not all, Windows programs; programs with kernel anti-cheat do not run.
"""
import os
import sys

TITLE = "Windows program"
EXTENSIONS = (".exe", ".msi", ".bat", ".com")
USAGE = "usage: altura-run-windows-app FILE.exe|FILE.msi [ARGUMENTS...]"


def prefix_dir(env):
    if env.get("ALTURA_WINEPREFIX"):
        return env["ALTURA_WINEPREFIX"]
    home = env.get("HOME", os.path.expanduser("~"))
    data = env.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    return os.path.join(data, "altura", "wine", "default")


def prefix_ready(prefix, exists=os.path.exists):
    return exists(os.path.join(prefix, "system.reg"))


def parse_args(argv):
    """-> (path, extra_args) or raises ValueError with a user-facing message."""
    args = list(argv[1:])
    if args and args[0] == "--":
        args = args[1:]
    if not args or args[0] in ("-h", "--help"):
        raise ValueError(USAGE)
    target = args[0]
    if target.startswith("file://"):
        from urllib.parse import unquote, urlparse
        target = unquote(urlparse(target).path)
    if not target.lower().endswith(EXTENSIONS):
        raise ValueError(f"{os.path.basename(target)} is not a Windows program (.exe, .msi, .bat or .com).")
    return os.path.abspath(target), args[1:]


def launch_argv(path, extra, wine="wine"):
    if path.lower().endswith(".msi"):
        return [wine, "msiexec", "/i", path] + list(extra)
    return [wine, "start", "/unix", path] + list(extra)


def wine_env(env, prefix):
    out = dict(env)
    out["WINEPREFIX"] = prefix
    out.setdefault("WINEDEBUG", "-all")
    return out


def workflow(argv, env, runner, ui, isfile=os.path.isfile, exists=os.path.exists, makedirs=os.makedirs):
    try:
        path, extra = parse_args(argv)
    except ValueError as exc:
        ui.error(TITLE, str(exc))
        return 2
    if not isfile(path):
        ui.error(TITLE, f"The file {path} does not exist.")
        return 2
    from altura_shell.appsupport import wine_binary
    wine = wine_binary(runner.which)
    if wine is None:
        ui.error(TITLE, "Windows program support (Wine) is not installed on this system, so "
                        f"{os.path.basename(path)} cannot be opened.")
        return 3
    prefix = prefix_dir(env)
    wenv = wine_env(env, prefix)
    if not prefix_ready(prefix, exists):
        makedirs(os.path.dirname(prefix), exist_ok=True)
        with ui.progress("Setting up Windows program support",
                         "This happens once and can take a minute or two. Wine may ask whether to "
                         "install its .NET (Mono) or web (Gecko) components."):
            rc, _out, err = runner.run([wine, "wineboot", "--init"], env=wenv)
        if rc != 0 or not prefix_ready(prefix, exists):
            ui.error(TITLE, "Windows program support could not be set up.\n\n" + (err or "")[-800:])
            return 4
    runner.spawn(launch_argv(path, extra, wine), env=wenv, cwd=os.path.dirname(path))
    return 0


def main(argv=None, env=None):
    from .common import Runner, make_ui, run_with_ui
    argv = sys.argv if argv is None else argv
    env = dict(os.environ) if env is None else env
    ui = make_ui(TITLE, env)
    return run_with_ui(ui, lambda u: workflow(argv, env, Runner(), u))

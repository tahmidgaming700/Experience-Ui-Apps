"""altura-shellctl: control the running shell and session helpers (no GTK import)."""
import os
import subprocess
import sys

from . import VERSION, config, ipc, power, session

USAGE = f"""usage: altura-shellctl COMMAND [ARG]

Shell commands (sent to the running altura-shell):
  {', '.join(ipc.COMMANDS)}
Session commands:
  wallpaper [PATH]     set (and remember) the wallpaper, restart swaybg; without PATH re-apply
  apply-appearance     push dark/light and accent to GTK/libadwaita apps (gsettings)
  apply-display        re-apply the display scales saved in Settings (wlr-randr)
  power ACTION         one of: {', '.join(power.ACTIONS)}
  --version
"""


def main(argv=None):
    argv = sys.argv if argv is None else argv
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(USAGE)
        return 0 if len(argv) >= 2 else 2
    cmd, rest = argv[1], argv[2:]
    if cmd == "--version":
        print(VERSION)
        return 0
    if cmd == "wallpaper":
        if rest:
            path = os.path.abspath(rest[0])
            if not os.path.isfile(path):
                print(f"altura-shellctl: no such file: {path}", file=sys.stderr)
                return 1
            config.save_user({"wallpaper": path})
        session.start_wallpaper()
        return 0
    if cmd == "apply-appearance":
        session.apply_appearance()
        return 0
    if cmd == "apply-display":
        from . import display
        for output, scale in config.load().get("display_scales", {}).items():
            try:
                subprocess.call(display.scale_argv(output, float(scale)), stderr=subprocess.DEVNULL)
            except (ValueError, OSError):
                pass
        return 0
    if cmd == "power":
        if not rest or rest[0] not in power.ACTIONS:
            print(f"altura-shellctl: power needs one of {', '.join(power.ACTIONS)}", file=sys.stderr)
            return 2
        return subprocess.call(power.command_for(rest[0]))
    if cmd in ipc.COMMANDS:
        try:
            print(ipc.send(cmd))
            return 0
        except OSError as exc:
            print(f"altura-shellctl: shell not reachable ({exc})", file=sys.stderr)
            return 1
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

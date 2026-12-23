"""Power and session commands for the Start menu user/power menu. No root needed: logind/polkit
allow suspend/reboot/poweroff for the active local session."""
import os
import shutil

ACTIONS = ("lock", "sleep", "restart", "shutdown", "signout")
LABELS = {"lock": "Lock", "sleep": "Sleep", "restart": "Restart", "shutdown": "Shut down",
          "signout": "Sign out"}
ICONS = {"lock": "system-lock-screen-symbolic", "sleep": "weather-clear-night-symbolic",
         "restart": "system-reboot-symbolic", "shutdown": "system-shutdown-symbolic",
         "signout": "system-log-out-symbolic"}
SWAYLOCK_CONFIG = "/usr/share/altura/swaylock.conf"


def command_for(action, env=None, which=shutil.which, exists=os.path.exists):
    """argv for a power action. Raises ValueError for unknown actions."""
    env = os.environ if env is None else env
    if action == "lock":
        if which("swaylock"):
            argv = ["swaylock", "-f"]
            if exists(SWAYLOCK_CONFIG):
                argv += ["-C", SWAYLOCK_CONFIG]
            return argv
        return ["loginctl", "lock-session"]
    if action == "sleep":
        return ["systemctl", "suspend"]
    if action == "restart":
        return ["systemctl", "reboot"]
    if action == "shutdown":
        return ["systemctl", "poweroff"]
    if action == "signout":
        if env.get("LABWC_PID") and which("labwc"):
            return ["labwc", "--exit"]
        sid = env.get("XDG_SESSION_ID")
        return ["loginctl", "terminate-session", sid if sid else "self"]
    raise ValueError(f"unknown power action: {action!r}")


def needs_confirmation(action):
    return action in ("restart", "shutdown", "signout")

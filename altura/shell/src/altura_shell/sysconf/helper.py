"""Altura OS Settings privileged helper, run through pkexec (polkit action os.altura.settings.helper).

Installed as /usr/libexec/altura/altura-settings-helper. Accepts only these verbs; every argument is
validated before anything is written:

  set-autologin on USER | off      greetd [initial_session] in /etc/greetd/config.toml
  set-hostname NAME                hostnamectl (or /etc/hostname) and the 127.0.1.1 line of /etc/hosts
  set-keyboard LAYOUT [VARIANT]    XKBLAYOUT/XKBVARIANT in /etc/default/keyboard (used at next sign-in)
  set-locale LOCALE                locale-gen if needed, LANG in /etc/default/locale (next sign-in)
  set-logind lid|lid-ac|power ACTION   /etc/systemd/logind.conf.d/50-altura-settings.conf
  set-realname NAME                full name of the user who ran pkexec (chfn -f)
"""
import os
import pwd
import subprocess
import sys
import tempfile

from . import powerinfo, validate

GREETD = "etc/greetd/config.toml"
KEYBOARD = "etc/default/keyboard"
LOCALE = "etc/default/locale"
LOCALE_GEN = "etc/locale.gen"
SUPPORTED = "usr/share/i18n/SUPPORTED"
XKB_LST = "usr/share/X11/xkb/rules/evdev.lst"
LOGIND = "etc/systemd/logind.conf.d/50-altura-settings.conf"
HOSTS = "etc/hosts"
HOSTNAME = "etc/hostname"
USAGE = "usage: altura-settings-helper set-autologin on USER|off | set-hostname NAME | " \
        "set-keyboard LAYOUT [VARIANT] | set-locale LOCALE | set-logind KEY ACTION | set-realname NAME"


def _read(root, rel):
    try:
        with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _write(root, rel, text, mode=0o644):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".altura-", dir=os.path.dirname(path))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def _run(argv):
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=300).returncode
    except (OSError, subprocess.TimeoutExpired):
        return 127


def set_autologin(args, root="/", getpwnam=pwd.getpwnam):
    if args == ["off"]:
        user = None
    elif len(args) == 2 and args[0] == "on":
        user = validate.username(args[1], getpwnam)
    else:
        raise validate.Invalid("set-autologin needs 'on USER' or 'off'")
    text = _read(root, GREETD)
    if not text:
        raise validate.Invalid("/etc/greetd/config.toml is missing; is greetd installed?")
    _write(root, GREETD, validate.greetd_with_autologin(text, user))
    return f"automatic login {'on for ' + user if user else 'off'}"


def set_hostname(args, root="/", run=_run):
    if len(args) != 1:
        raise validate.Invalid("set-hostname needs NAME")
    name = validate.hostname(args[0])
    if root != "/" or run(["hostnamectl", "set-hostname", name]) != 0:
        _write(root, HOSTNAME, name + "\n")
    _write(root, HOSTS, validate.hosts_with_hostname(_read(root, HOSTS), name))
    return f"device name set to {name}"


def set_keyboard(args, root="/"):
    if len(args) not in (1, 2):
        raise validate.Invalid("set-keyboard needs LAYOUT [VARIANT]")
    layouts, variants = validate.parse_xkb_lst(_read(root, XKB_LST))
    layout, variant = validate.keyboard(args[0], args[1] if len(args) == 2 else "", layouts, variants)
    text = _read(root, KEYBOARD) or "XKBMODEL=\"pc105\"\nXKBOPTIONS=\"\"\nBACKSPACE=\"guess\"\n"
    text = validate.set_shell_var(text, "XKBLAYOUT", layout)
    text = validate.set_shell_var(text, "XKBVARIANT", variant)
    text = validate.set_shell_var(text, "XKBOPTIONS", validate.switch_options(
        validate.get_shell_var(text, "XKBOPTIONS") or "", "," in layout))
    _write(root, KEYBOARD, text)
    return f"keyboard layout {layout}" + (f" ({variant})" if variant else "")


def set_locale(args, root="/", run=_run):
    if len(args) != 1:
        raise validate.Invalid("set-locale needs LOCALE")
    try:
        available = subprocess.run(["locale", "-a"], capture_output=True, text=True, timeout=30).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        available = []
    name, needs_gen = validate.locale(args[0], available, validate.parse_supported(_read(root, SUPPORTED)))
    if needs_gen:
        _write(root, LOCALE_GEN, validate.locale_gen_enabled(_read(root, LOCALE_GEN), name))
        if run(["locale-gen"]) != 0:
            raise validate.Invalid("locale-gen failed")
    _write(root, LOCALE, validate.set_shell_var(_read(root, LOCALE), "LANG", name))
    return f"language set to {name}"


def set_logind(args, root="/"):
    if len(args) != 2:
        raise validate.Invalid("set-logind needs KEY ACTION")
    key, action = validate.logind_action(args[0], args[1])
    cur = powerinfo.parse_logind(_read(root, LOGIND))
    cur[key] = action
    _write(root, LOGIND, powerinfo.logind_dropin(cur))
    return f"{key} action set to {action} (applies after the next restart)"


def set_realname(args, root="/", env=None, run=_run, getpwuid=pwd.getpwuid):
    env = os.environ if env is None else env
    if len(args) != 1:
        raise validate.Invalid("set-realname needs NAME")
    name = validate.realname(args[0])
    uid = env.get("PKEXEC_UID", "")
    if not uid.isdigit():
        raise validate.Invalid("set-realname must be run through pkexec")
    user = getpwuid(int(uid)).pw_name
    if run(["chfn", "-f", name, user]) != 0:
        raise validate.Invalid("chfn failed")
    return f"full name of {user} set"


VERBS = {"set-autologin": set_autologin, "set-hostname": set_hostname, "set-keyboard": set_keyboard,
         "set-locale": set_locale, "set-logind": set_logind, "set-realname": set_realname}


def main(argv):
    if len(argv) < 2 or argv[1] not in VERBS:
        print(USAGE, file=sys.stderr)
        return 2
    if os.geteuid() != 0:
        print("altura-settings-helper: must run as root (through pkexec)", file=sys.stderr)
        return 1
    try:
        print(VERBS[argv[1]](argv[2:]))
    except validate.Invalid as exc:
        print(f"altura-settings-helper: {exc}", file=sys.stderr)
        return 3
    except OSError as exc:
        print(f"altura-settings-helper: {exc}", file=sys.stderr)
        return 4
    return 0

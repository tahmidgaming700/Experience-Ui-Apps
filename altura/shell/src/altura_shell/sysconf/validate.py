"""Validation and file rewriting for altura-settings-helper (runs as root through pkexec).

Everything here is pure: values are checked against strict patterns and against lists read from the
system (users, keyboard layouts, supported locales); file contents are produced as strings.
"""
import re

from .powerinfo import BUTTON_ACTIONS, LOGIND_KEYS

HOSTNAME = re.compile(r"(?=.{1,63}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
USERNAME = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
LAYOUT = re.compile(r"[a-z][a-z0-9_]{0,15}(?:,[a-z][a-z0-9_]{0,15}){0,3}")
VARIANT = re.compile(r"[A-Za-z0-9_-]{0,32}(?:,[A-Za-z0-9_-]{0,32}){0,3}")
LOCALE = re.compile(r"[a-z]{2,3}(?:_[A-Z]{2})?(?:\.(?:UTF-8|utf8))?(?:@[a-z]{1,16})?")
REALNAME = re.compile(r"[^\x00-\x1f\x7f:,=\\]{0,64}")


class Invalid(ValueError):
    pass


def hostname(name):
    if not isinstance(name, str) or not HOSTNAME.fullmatch(name) or name.isdigit():
        raise Invalid("A device name can use letters A-Z, digits and hyphens, up to 63 characters, "
                      "and cannot start or end with a hyphen.")
    return name


def username(name, getpwnam, min_uid=1000):
    if not isinstance(name, str) or not USERNAME.fullmatch(name):
        raise Invalid(f"not a valid user name: {name!r}")
    try:
        pw = getpwnam(name)
    except KeyError:
        raise Invalid(f"no such user: {name}") from None
    if pw.pw_uid < min_uid or pw.pw_uid >= 60000:
        raise Invalid(f"{name} is not a regular user account")
    return name


def realname(name):
    if not isinstance(name, str) or not REALNAME.fullmatch(name) or name != name.strip():
        raise Invalid("A name cannot contain : , = or \\ and is at most 64 characters.")
    return name


def parse_xkb_lst(text):
    """/usr/share/X11/xkb/rules/evdev.lst -> ({layout: description}, {layout: {variant: description}})"""
    layouts, variants, section = {}, {}, None
    for line in (text or "").splitlines():
        if line.startswith("! "):
            section = line[2:].strip()
            continue
        parts = line.split(None, 1)
        if not parts:
            continue
        if section == "layout":
            layouts[parts[0]] = parts[1].strip() if len(parts) > 1 else parts[0]
        elif section == "variant" and len(parts) > 1:
            layout, _, desc = parts[1].partition(":")
            variants.setdefault(layout.strip(), {})[parts[0]] = desc.strip()
    return layouts, variants


def keyboard(layout, variant, layouts, variants):
    if not isinstance(layout, str) or not LAYOUT.fullmatch(layout):
        raise Invalid(f"not a keyboard layout: {layout!r}")
    variant = variant or ""
    if not isinstance(variant, str) or not VARIANT.fullmatch(variant):
        raise Invalid(f"not a keyboard variant: {variant!r}")
    ls = layout.split(",")
    vs = variant.split(",") if variant else [""] * len(ls)
    if len(vs) != len(ls):
        raise Invalid("give one variant (may be empty) per layout")
    for lay, var in zip(ls, vs):
        if lay not in layouts:
            raise Invalid(f"unknown keyboard layout: {lay}")
        if var and var not in variants.get(lay, {}):
            raise Invalid(f"unknown variant {var} for layout {lay}")
    return layout, variant


SWITCH_OPTION = "grp:alt_shift_toggle"


def switch_options(options, several_layouts):
    """XKBOPTIONS with a layout-switch key (Alt+Shift) when there are several layouts, and without our
    switch option when there is one. Other options (and a switch the user chose) are kept."""
    opts = [o for o in (options or "").split(",") if o]
    if several_layouts:
        if not any(o.startswith("grp:") for o in opts):
            opts.append(SWITCH_OPTION)
    else:
        opts = [o for o in opts if o != SWITCH_OPTION]
    return ",".join(opts)


def parse_supported(text):
    """/usr/share/i18n/SUPPORTED lines 'en_US.UTF-8 UTF-8' -> {'en_US.UTF-8': 'UTF-8'}"""
    out = {}
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) == 2 and not line.startswith("#"):
            out[parts[0]] = parts[1]
    return out


def normalise_locale(name):
    return name.replace(".utf8", ".UTF-8")


def locale(name, available, supported):
    """available: `locale -a` names (C.utf8, en_US.utf8...), supported: parse_supported() result."""
    if not isinstance(name, str) or not (LOCALE.fullmatch(name) or name in ("C.UTF-8", "C.utf8")):
        raise Invalid(f"not a locale name: {name!r}")
    norm = normalise_locale(name)
    avail = {normalise_locale(a) for a in available}
    if norm in avail:
        return norm, False
    if norm in supported:
        if supported[norm] != "UTF-8":
            raise Invalid("only UTF-8 locales can be chosen")
        return norm, True          # needs locale-gen
    raise Invalid(f"unknown locale: {name}")


def logind_action(key, action):
    if key not in LOGIND_KEYS:
        raise Invalid(f"unknown power key: {key!r}")
    if action not in [a for a, _l in BUTTON_ACTIONS]:
        raise Invalid(f"unknown action: {action!r}")
    return key, action


# ---- file rewrites ---------------------------------------------------------------------------
def greetd_with_autologin(text, user):
    """greetd config.toml text with its [initial_session] table removed and, if user, a new one added."""
    lines, out, skip = (text or "").splitlines(), [], False
    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            skip = s == "[initial_session]"
            if skip:
                while out and (out[-1].startswith("# Automatic login") or not out[-1].strip()):
                    out.pop()
                continue
        if not skip:
            out.append(line)
    while out and not out[-1].strip():
        out.pop()
    if user:
        out += ["", "# Automatic login (Altura OS Settings > Accounts). greetd starts this once per boot.",
                "[initial_session]", 'command = "systemd-cat --identifier=altura-session altura-session"',
                f'user = "{user}"']
    return "\n".join(out) + "\n"


def greetd_autologin_user(text):
    in_init = False
    for line in (text or "").splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            in_init = s == "[initial_session]"
        elif in_init:
            m = re.match(r'user\s*=\s*"([^"]*)"', s)
            if m:
                return m.group(1)
    return None


def set_shell_var(text, key, value):
    """Set KEY="value" in a shell-style /etc/default file, keeping other lines."""
    out, done = [], False
    for line in (text or "").splitlines():
        if re.match(rf"\s*{re.escape(key)}=", line):
            if not done:
                out.append(f'{key}="{value}"')
                done = True
            continue
        out.append(line)
    if not done:
        out.append(f'{key}="{value}"')
    return "\n".join(out) + "\n"


def get_shell_var(text, key):
    for line in (text or "").splitlines():
        m = re.match(rf'\s*{re.escape(key)}=(.*)$', line)
        if m:
            return m.group(1).strip().strip('"').strip("'")
    return None


def hosts_with_hostname(text, name):
    """/etc/hosts with the 127.0.1.1 line pointing at name (Debian convention)."""
    out, done = [], False
    for line in (text or "").splitlines():
        if line.split()[:1] == ["127.0.1.1"]:
            if not done:
                out.append(f"127.0.1.1\t{name}")
                done = True
            continue
        out.append(line)
    if not done:
        idx = next((i + 1 for i, line in enumerate(out) if line.split()[:1] == ["127.0.0.1"]), len(out))
        out.insert(idx, f"127.0.1.1\t{name}")
    return "\n".join(out) + "\n"


def locale_gen_enabled(text, name, charset="UTF-8"):
    """/etc/locale.gen with 'name charset' uncommented (added if missing)."""
    want = f"{name} {charset}"
    out, done = [], False
    for line in (text or "").splitlines():
        if line.strip().lstrip("#").strip() == want:
            if not done:
                out.append(want)
                done = True
            continue
        out.append(line)
    if not done:
        out.append(want)
    return "\n".join(out) + "\n"

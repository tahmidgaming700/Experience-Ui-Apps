"""Freedesktop .desktop file parsing and application discovery (Desktop Entry Specification 1.5).

Pure Python, no GTK, so it can be unit-tested and used by command-line helpers.
"""
import os
import shlex
import shutil

DEPRECATED_CODES = {"%d", "%D", "%n", "%N", "%v", "%m"}


class DesktopEntry:
    __slots__ = ("id", "path", "type", "name", "generic_name", "comment", "icon", "exec", "try_exec",
                 "path_dir", "terminal", "categories", "keywords", "mime_types", "no_display", "hidden",
                 "only_show_in", "not_show_in", "startup_wm_class", "actions")

    def __init__(self, **kw):
        for slot in self.__slots__:
            setattr(self, slot, kw.get(slot))

    def __repr__(self):
        return f"DesktopEntry({self.id!r}, {self.name!r})"

    @property
    def exec_name(self):
        """Basename of the program in Exec (e.g. 'firefox-esr'), or ''."""
        try:
            argv = split_exec(self.exec or "")
        except ValueError:
            return ""
        prog = argv[0] if argv else ""
        if prog == "env":
            rest = [a for a in argv[1:] if "=" not in a and not a.startswith("-")]
            prog = rest[0] if rest else ""
        return os.path.basename(prog)


def _unescape(value):
    out, i = [], 0
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value):
            nxt = value[i + 1]
            out.append({"s": " ", "n": "\n", "t": "\t", "r": "\r", "\\": "\\"}.get(nxt, "\\" + nxt))
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _split_list(value):
    items, cur, i = [], [], 0
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value) and value[i + 1] == ";":
            cur.append(";")
            i += 2
            continue
        if ch == ";":
            items.append(_unescape("".join(cur)))
            cur = []
        else:
            cur.append(ch)
        i += 1
    if cur:
        items.append(_unescape("".join(cur)))
    return [x for x in items if x != ""]


def locale_candidates(env=None):
    """['de_DE@euro', 'de_DE', 'de@euro', 'de'] style list from LC_ALL / LC_MESSAGES / LANG."""
    env = os.environ if env is None else env
    raw = env.get("LC_ALL") or env.get("LC_MESSAGES") or env.get("LANG") or ""
    if not raw or raw in ("C", "POSIX") or raw.startswith("C."):
        return []
    modifier = ""
    if "@" in raw:
        raw, modifier = raw.split("@", 1)
    raw = raw.split(".")[0]
    lang, _, country = raw.partition("_")
    out = []
    if country and modifier:
        out.append(f"{lang}_{country}@{modifier}")
    if country:
        out.append(f"{lang}_{country}")
    if modifier:
        out.append(f"{lang}@{modifier}")
    out.append(lang)
    return out


def parse_groups(text):
    """Return {group: {key: value}} keeping localized keys like 'Name[de]' as-is."""
    groups, current = {}, None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1]
            if current in groups:  # duplicate group: spec says invalid; keep the first
                current = None
            else:
                groups[current] = {}
            continue
        if current is None or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        groups[current].setdefault(key, value)
    return groups


def _localized(group, key, locales):
    for loc in locales:
        val = group.get(f"{key}[{loc}]")
        if val is not None:
            return val
    return group.get(key)


def _bool(value):
    return (value or "").strip().lower() == "true"


def parse_desktop_text(text, desktop_id="", path="", locales=None):
    """Parse the [Desktop Entry] group. Returns DesktopEntry or None if the file is not a valid entry."""
    locales = locale_candidates() if locales is None else locales
    groups = parse_groups(text)
    g = groups.get("Desktop Entry")
    if g is None:
        return None
    etype = g.get("Type", "")
    name = _localized(g, "Name", locales)
    if not etype or name is None:
        return None
    actions = []
    for act in _split_list(g.get("Actions", "")):
        ag = groups.get(f"Desktop Action {act}")
        if ag and ag.get("Exec") and _localized(ag, "Name", locales):
            actions.append((act, _unescape(_localized(ag, "Name", locales)), _unescape(ag["Exec"])))
    keywords = _localized(g, "Keywords", locales)
    return DesktopEntry(
        id=desktop_id, path=path, type=etype, name=_unescape(name),
        generic_name=_unescape(_localized(g, "GenericName", locales) or ""),
        comment=_unescape(_localized(g, "Comment", locales) or ""),
        icon=_unescape(g.get("Icon", "")), exec=_unescape(g.get("Exec", "")),
        try_exec=_unescape(g.get("TryExec", "")), path_dir=_unescape(g.get("Path", "")),
        terminal=_bool(g.get("Terminal")), categories=_split_list(g.get("Categories", "")),
        keywords=_split_list(keywords or ""), mime_types=_split_list(g.get("MimeType", "")),
        no_display=_bool(g.get("NoDisplay")), hidden=_bool(g.get("Hidden")),
        only_show_in=_split_list(g.get("OnlyShowIn", "")), not_show_in=_split_list(g.get("NotShowIn", "")),
        startup_wm_class=g.get("StartupWMClass", ""), actions=actions)


def parse_desktop_file(path, desktop_id=None, locales=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read(1 << 20)
    except OSError:
        return None
    return parse_desktop_text(text, desktop_id or os.path.basename(path), path, locales)


def xdg_application_dirs(env=None):
    """Application directories in priority order (highest first)."""
    env = os.environ if env is None else env
    home = env.get("HOME", os.path.expanduser("~"))
    data_home = env.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    data_dirs = [d for d in (env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if d]
    out = []
    for d in [data_home] + data_dirs:
        p = os.path.join(d, "applications")
        if p not in out:
            out.append(p)
    return out


def current_desktops(env=None):
    env = os.environ if env is None else env
    return [d for d in (env.get("XDG_CURRENT_DESKTOP") or "").split(":") if d]


def should_show(entry, desktops, which=shutil.which, check_try_exec=True):
    """True if the entry belongs in menus for the given XDG_CURRENT_DESKTOP list."""
    if entry is None or entry.type != "Application" or entry.hidden or entry.no_display:
        return False
    if not entry.exec:
        return False
    desk = {d.lower() for d in desktops}
    if entry.only_show_in and not desk.intersection(d.lower() for d in entry.only_show_in):
        return False
    if entry.not_show_in and desk.intersection(d.lower() for d in entry.not_show_in):
        return False
    if check_try_exec and entry.try_exec:
        te = entry.try_exec
        if os.path.isabs(te):
            if not os.access(te, os.X_OK):
                return False
        elif which(te) is None:
            return False
    return True


def scan_dir(base):
    """Yield (desktop_id, path) for every .desktop file below base (ids join subdirs with '-')."""
    if not os.path.isdir(base):
        return
    for root, dirs, files in os.walk(base):
        dirs.sort()
        for fn in sorted(files):
            if not fn.endswith(".desktop"):
                continue
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, base)
            yield rel.replace(os.sep, "-"), path


def load_applications(env=None, desktops=None, which=shutil.which, check_try_exec=True, locales=None):
    """All visible applications, sorted by name. Earlier dirs shadow later ones with the same id,
    including when the earlier one is hidden (that is how users hide system entries)."""
    env = os.environ if env is None else env
    desktops = current_desktops(env) if desktops is None else desktops
    locales = locale_candidates(env) if locales is None else locales
    seen, apps = set(), []
    for base in xdg_application_dirs(env):
        for did, path in scan_dir(base):
            if did in seen:
                continue
            seen.add(did)
            entry = parse_desktop_file(path, did, locales)
            if should_show(entry, desktops, which, check_try_exec):
                apps.append(entry)
    apps.sort(key=lambda e: (e.name.casefold(), e.id))
    return apps


def split_exec(exec_value):
    """Split an Exec value per the spec's quoting rules (double quotes, backslash escapes inside)."""
    args, cur, i, in_q, have = [], [], 0, False, False
    s = exec_value
    while i < len(s):
        ch = s[i]
        if in_q:
            if ch == "\\" and i + 1 < len(s) and s[i + 1] in '"`$\\':
                cur.append(s[i + 1])
                i += 2
                continue
            if ch == '"':
                in_q = False
            else:
                cur.append(ch)
        else:
            if ch == '"':
                in_q, have = True, True
            elif ch in " \t":
                if cur or have:
                    args.append("".join(cur))
                cur, have = [], False
            else:
                cur.append(ch)
        i += 1
    if in_q:
        raise ValueError("unterminated quote in Exec")
    if cur or have:
        args.append("".join(cur))
    return args


def expand_exec(entry, files=(), terminal_cmd=("foot", "-e")):
    """argv to launch an entry, with field codes expanded. files: paths or URIs."""
    argv = split_exec(entry.exec or "")
    out = []
    for arg in argv:
        if arg in ("%f", "%u"):
            if files:
                out.append(files[0])
        elif arg in ("%F", "%U"):
            out.extend(files)
        elif arg == "%i":
            if entry.icon:
                out.extend(["--icon", entry.icon])
        elif arg == "%c":
            out.append(entry.name)
        elif arg == "%k":
            if entry.path:
                out.append(entry.path)
        elif arg in DEPRECATED_CODES:
            continue
        else:
            out.append(_expand_inline(arg, entry, files))
    if entry.terminal:
        out = list(terminal_cmd) + out
    return out


def _expand_inline(arg, entry, files):
    res, i = [], 0
    while i < len(arg):
        if arg[i] == "%" and i + 1 < len(arg):
            code = arg[i:i + 2]
            if code == "%%":
                res.append("%")
            elif code in ("%f", "%u") and files:
                res.append(files[0])
            elif code == "%c":
                res.append(entry.name)
            elif code == "%k":
                res.append(entry.path or "")
            # other codes inside a word are dropped
            i += 2
            continue
        res.append(arg[i])
        i += 1
    return "".join(res)


def find_for_app_id(apps, app_id):
    """Best desktop entry for a Wayland app_id (or X11 WM_CLASS), or None."""
    if not app_id:
        return None
    want = app_id.lower()
    if want.endswith(".desktop"):
        want = want[:-8]
    by_id = {a.id[:-8].lower(): a for a in apps if a.id.endswith(".desktop")}
    if want in by_id:
        return by_id[want]
    for a in apps:
        if a.startup_wm_class and a.startup_wm_class.lower() == want:
            return a
    for key, a in by_id.items():  # reverse-DNS ids: org.gnome.Nautilus -> nautilus
        if key.rsplit(".", 1)[-1] == want:
            return a
    for a in apps:
        if a.exec_name.lower() == want:
            return a
    return None


def quote_argv(argv):
    return " ".join(shlex.quote(a) for a in argv)

"""Extra power-menu entries ("boot targets") supplied by the system image.

Each file /usr/share/altura/boot-targets.d/*.json holds one object:

    {"id": "other-system", "label": "Restart into the other system",
     "command": ["/usr/libexec/example/switch", "other"],
     "confirm": "The device restarts now. Continue?"}

Rules (an entry that breaks one is skipped and reported):
  * id: 1-64 characters, lower-case letters, digits, '.', '_' or '-', unique across files;
  * label: non-empty text, at most 80 characters;
  * command: a non-empty list of strings, command[0] an absolute path, no NUL characters;
  * confirm: optional text shown before running (a default question is used when it is empty);
  * entries that would restart into a recovery system are refused (the shell offers none).

The command runs with subprocess, without a shell. Pure Python (no GTK).
"""
import json
import os
import re
import subprocess

DIRECTORY = "/usr/share/altura/boot-targets.d"
MAX_FILE = 64 * 1024
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
LABEL_MAX = 80
CONFIRM_MAX = 400


class BootTarget:
    __slots__ = ("id", "label", "command", "confirm", "source")

    def __init__(self, id, label, command, confirm="", source=""):  # noqa: A002 - matches the JSON key
        self.id = id
        self.label = label
        self.command = list(command)
        self.confirm = confirm
        self.source = source

    def confirm_text(self):
        return self.confirm or f"{self.label}?"

    def __eq__(self, other):
        return isinstance(other, BootTarget) and (self.id, self.label, self.command, self.confirm) == (
            other.id, other.label, other.command, other.confirm)

    def __repr__(self):
        return f"BootTarget({self.id!r}, {self.label!r}, {self.command!r})"


def validate(data, source=""):
    """dict -> BootTarget. Raises ValueError with a reason."""
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    tid = data.get("id")
    if not isinstance(tid, str) or not ID_RE.match(tid):
        raise ValueError("id must be 1-64 characters: a-z, 0-9, '.', '_' or '-'")
    label = data.get("label")
    if not isinstance(label, str) or not label.strip() or len(label) > LABEL_MAX or "\n" in label:
        raise ValueError(f"label must be one line of 1-{LABEL_MAX} characters")
    cmd = data.get("command")
    if not isinstance(cmd, list) or not cmd or not all(isinstance(x, str) for x in cmd):
        raise ValueError("command must be a non-empty list of strings")
    if any("\0" in x for x in cmd):
        raise ValueError("command contains a NUL character")
    if not os.path.isabs(cmd[0]):
        raise ValueError("command[0] must be an absolute path")
    confirm = data.get("confirm", "")
    if confirm is None:
        confirm = ""
    if not isinstance(confirm, str) or len(confirm) > CONFIRM_MAX:
        raise ValueError(f"confirm must be text of at most {CONFIRM_MAX} characters")
    if "recovery" in tid or "recovery" in label.lower():
        raise ValueError("recovery entries are not offered by the shell")
    return BootTarget(tid, label.strip(), cmd, confirm.strip(), source)


def parse(text, source=""):
    """JSON text -> BootTarget. Raises ValueError."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"invalid JSON: {exc}") from None
    return validate(data, source)


def load(directory=DIRECTORY):
    """(targets, errors): targets in file-name order; errors is a list of (path, reason)."""
    targets, errors, seen = [], [], set()
    try:
        names = sorted(n for n in os.listdir(directory) if n.endswith(".json"))
    except OSError:
        return targets, errors
    for name in names:
        path = os.path.join(directory, name)
        try:
            if not os.path.isfile(path):
                continue
            if os.path.getsize(path) > MAX_FILE:
                raise ValueError("file is too large")
            with open(path, encoding="utf-8") as fh:
                target = parse(fh.read(), path)
        except (OSError, UnicodeDecodeError) as exc:
            errors.append((path, f"cannot read: {exc}"))
            continue
        except ValueError as exc:
            errors.append((path, str(exc)))
            continue
        if target.id in seen:
            errors.append((path, f"duplicate id {target.id!r}"))
            continue
        seen.add(target.id)
        targets.append(target)
    return targets, errors


def last_line(text):
    """Last non-empty line of a command's stderr (stripped), or ''."""
    for line in reversed((text or "").splitlines()):
        if line.strip():
            return line.strip()
    return ""


def run(target, runner=subprocess.run, timeout=None):
    """Run the target's command without a shell. Returns (returncode, last stderr line).
    A command that cannot be started gives (127, reason)."""
    try:
        res = runner(list(target.command), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.PIPE, text=True, timeout=timeout, shell=False)
    except subprocess.TimeoutExpired:
        return 124, f"{target.command[0]} did not finish in time"
    except OSError as exc:
        return 127, f"cannot run {target.command[0]}: {exc.strerror or exc}"
    rc = res.returncode
    line = last_line(res.stderr)
    if rc != 0 and not line:
        line = f"{os.path.basename(target.command[0])} failed (exit status {rc})"
    return rc, line

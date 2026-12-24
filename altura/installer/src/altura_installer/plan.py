"""Installation plan: the JSON document the installer UI writes and the install helper reads.

Standard library only (no GTK), so both the UI and the root-side helper can import it.

    from altura_installer.plan import Plan, validate_plan, write_plan_file, load_plan

Format (version 1):

    {"version": 1, "mode": "erase" | "free_space" | "partition", "disk": "/dev/sda",
     "partition": "/dev/sda5"            (mode "partition" only; reformatted),
     "free_region_start_bytes": N        (mode "free_space" only),
     "locale": "en_US.UTF-8", "keyboard": {"layout": "us", "variant": ""},
     "timezone": "Asia/Dhaka",
     "user": {"full_name": "...", "username": "...", "password": "...", "autologin": false},
     "hostname": "altura-pc", "swap": "file" | "none"}

The password is plain text, so the file must only ever exist with mode 0600 (write_plan_file
does that) and the helper deletes it after reading.
"""
from __future__ import annotations

import dataclasses
import json
import os
import re
import stat
import tempfile
import unicodedata
from typing import Any

PLAN_VERSION = 1
MODES = ("erase", "free_space", "partition")
SWAP_CHOICES = ("file", "none")
# smallest disk / region / partition the installer accepts: 29 GiB (same as the 1.0 docs)
MIN_DISK_BYTES = 29 * 1024 ** 3  # 31138512896

# user names that must not be chosen: the live user, root and Debian's system accounts
RESERVED_USERNAMES = frozenset("""
root altura daemon bin sys sync games man lp mail news uucp proxy www-data backup list irc gnats
nobody nogroup _apt systemd-network systemd-resolve systemd-timesync systemd-journal
systemd-coredump messagebus polkitd avahi colord geoclue pulse rtkit saned sddm greeter _greetd
lightdm gdm usbmux dnsmasq tss uuidd tcpdump sshd statd cups-pk-helper speech-dispatcher
fwupd-refresh _flatpak flatpak admin sudo users staff adm wheel disk kmem dialout cdrom floppy
tape audio video plugdev netdev bluetooth lpadmin input render kvm sgx shadow utmp tty voice
operator src
""".split())

_USERNAME_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
_HOST_LABEL_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
_LOCALE_RE = re.compile(r"^[A-Za-z]{2,3}(_[A-Z]{2})?(\.(UTF-8|utf8))?(@[a-z]+)?$|^C\.UTF-8$")
_KEYMAP_RE = re.compile(r"^[A-Za-z0-9_()+-]{1,40}$")
_TZ_RE = re.compile(r"^[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+){0,2}$")
_DEV_RE = re.compile(r"^/dev/[A-Za-z0-9_./-]+$")


class PlanError(ValueError):
    """Raised by Plan.from_dict / load_plan / check_plan; .problems lists every issue."""

    def __init__(self, problems):
        if isinstance(problems, str):
            problems = [problems]
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


@dataclasses.dataclass
class Keyboard:
    layout: str = "us"
    variant: str = ""


@dataclasses.dataclass
class User:
    full_name: str = ""
    username: str = ""
    password: str = ""
    autologin: bool = False

    def __repr__(self):  # never print the password
        return (f"User(full_name={self.full_name!r}, username={self.username!r}, "
                f"password=<{len(self.password)} chars>, autologin={self.autologin!r})")


@dataclasses.dataclass
class Plan:
    mode: str = "erase"
    disk: str = ""
    partition: str | None = None
    free_region_start_bytes: int | None = None
    locale: str = "en_US.UTF-8"
    keyboard: Keyboard = dataclasses.field(default_factory=Keyboard)
    timezone: str = "Etc/UTC"
    user: User = dataclasses.field(default_factory=User)
    hostname: str = "altura-pc"
    swap: str = "file"
    version: int = PLAN_VERSION

    # ---- conversion ---------------------------------------------------------------------------
    def to_dict(self) -> dict:
        d = {"version": self.version, "mode": self.mode, "disk": self.disk,
             "locale": self.locale,
             "keyboard": {"layout": self.keyboard.layout, "variant": self.keyboard.variant},
             "timezone": self.timezone,
             "user": {"full_name": self.user.full_name, "username": self.user.username,
                      "password": self.user.password, "autologin": bool(self.user.autologin)},
             "hostname": self.hostname, "swap": self.swap}
        if self.mode == "partition":
            d["partition"] = self.partition
        if self.mode == "free_space":
            d["free_region_start_bytes"] = self.free_region_start_bytes
        return d

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=1, sort_keys=True)

    def redacted(self) -> dict:
        """to_dict() with the password replaced (for logs)."""
        d = self.to_dict()
        d["user"]["password"] = "***"
        return d

    @classmethod
    def from_dict(cls, d: Any) -> "Plan":
        """Build a Plan from parsed JSON. Raises PlanError on wrong types / missing fields
        (value checks are done by validate_plan)."""
        if not isinstance(d, dict):
            raise PlanError("the plan must be a JSON object")
        problems = []

        def get(obj, key, typ, required=True, default=None, where=""):
            if key not in obj or obj[key] is None:
                if required:
                    problems.append(f"missing field {where}{key}")
                return default
            v = obj[key]
            if typ is int and isinstance(v, bool):
                problems.append(f"field {where}{key} must be an integer")
                return default
            if not isinstance(v, typ):
                problems.append(f"field {where}{key} has the wrong type")
                return default
            return v

        version = get(d, "version", int, default=PLAN_VERSION)
        mode = get(d, "mode", str, default="")
        kb = get(d, "keyboard", dict, default={})
        us = get(d, "user", dict, default={})
        plan = cls(
            version=version, mode=mode, disk=get(d, "disk", str, default=""),
            partition=get(d, "partition", str, required=(mode == "partition")),
            free_region_start_bytes=get(d, "free_region_start_bytes", int,
                                        required=(mode == "free_space")),
            locale=get(d, "locale", str, default=""),
            keyboard=Keyboard(layout=get(kb, "layout", str, default="", where="keyboard."),
                              variant=get(kb, "variant", str, required=False, default="",
                                          where="keyboard.")),
            timezone=get(d, "timezone", str, default=""),
            user=User(full_name=get(us, "full_name", str, required=False, default="",
                                    where="user."),
                      username=get(us, "username", str, default="", where="user."),
                      password=get(us, "password", str, default="", where="user."),
                      autologin=get(us, "autologin", bool, required=False, default=False,
                                    where="user.")),
            hostname=get(d, "hostname", str, default=""),
            swap=get(d, "swap", str, required=False, default="file"),
        )
        if problems:
            raise PlanError(problems)
        return plan

    @classmethod
    def from_json(cls, text: str) -> "Plan":
        try:
            data = json.loads(text)
        except ValueError as e:
            raise PlanError(f"the plan is not valid JSON: {e}") from None
        return cls.from_dict(data)


# ---- single-field checks (return None when fine, else a sentence for the user) ----------------
def validate_username(name: str) -> str | None:
    if not name:
        return "Enter a user name."
    if name in RESERVED_USERNAMES or name.startswith("systemd-"):
        return f"The user name \u201c{name}\u201d is reserved by the system. Choose another one."
    if len(name) > 32:
        return "The user name can have at most 32 characters."
    if not _USERNAME_RE.match(name):
        return ("Use only lower-case letters (a-z), digits, \u201c-\u201d and \u201c_\u201d, "
                "starting with a letter.")
    return None


def validate_full_name(name: str) -> str | None:
    if any(c in name for c in ":,\n\r\t\0"):
        return "The name cannot contain \u201c:\u201d, \u201c,\u201d or line breaks."
    if len(name) > 128:
        return "The name is too long."
    return None


def validate_password(password: str) -> str | None:
    if not password:
        return "Enter a password."
    if any(c in password for c in "\n\r\0"):
        return "The password cannot contain line breaks."
    if len(password) > 512:
        return "The password is too long."
    return None


def password_strength(password: str) -> str:
    """'weak' | 'fair' | 'good' (a hint only; any non-empty password is accepted)."""
    classes = sum(bool(re.search(p, password)) for p in (r"[a-z]", r"[A-Z]", r"[0-9]", r"[^A-Za-z0-9]"))
    if len(password) >= 12 and classes >= 3:
        return "good"
    if len(password) >= 8 and classes >= 2:
        return "fair"
    return "weak"


def validate_hostname(name: str) -> str | None:
    if not name:
        return "Enter a computer name."
    if len(name) > 63:
        return "The computer name can have at most 63 characters."
    if not _HOST_LABEL_RE.match(name):
        return ("Use only lower-case letters (a-z), digits and \u201c-\u201d; "
                "the name cannot start or end with \u201c-\u201d.")
    return None


def suggest_username(full_name: str) -> str:
    """'Tahmid Rahman' -> 'tahmid' (empty string if nothing usable)."""
    first = (full_name.strip().split() or [""])[0]
    ascii_ = unicodedata.normalize("NFKD", first).encode("ascii", "ignore").decode().lower()
    ascii_ = re.sub(r"[^a-z0-9_-]", "", ascii_)
    ascii_ = re.sub(r"^[^a-z_]+", "", ascii_)[:32]
    if not ascii_ or validate_username(ascii_):
        return ""
    return ascii_


def suggest_hostname(username: str, product: str = "") -> str:
    """'tahmid' -> 'tahmid-pc' (or 'tahmid-<product>' when a short product word is given)."""
    base = re.sub(r"[^a-z0-9-]", "", (username or "altura").lower()).strip("-") or "altura"
    suffix = re.sub(r"[^a-z0-9-]", "-", (product or "pc").lower()).strip("-")[:20] or "pc"
    name = f"{base}-{suffix}"[:63].strip("-")
    return name if validate_hostname(name) is None else "altura-pc"


def validate_locale(locale: str) -> str | None:
    if not locale or not _LOCALE_RE.match(locale):
        return f"Unknown language setting \u201c{locale}\u201d."
    return None


def validate_timezone(tz: str, zoneinfo_dir: str | None = None) -> str | None:
    if not tz or ".." in tz or not _TZ_RE.match(tz):
        return f"Unknown time zone \u201c{tz}\u201d."
    if zoneinfo_dir and os.path.isdir(zoneinfo_dir):
        if not os.path.isfile(os.path.join(zoneinfo_dir, tz)):
            return f"Unknown time zone \u201c{tz}\u201d."
    return None


def validate_keyboard(layout: str, variant: str = "") -> str | None:
    if not layout or not _KEYMAP_RE.match(layout):
        return f"Unknown keyboard layout \u201c{layout}\u201d."
    if variant and not _KEYMAP_RE.match(variant):
        return f"Unknown keyboard variant \u201c{variant}\u201d."
    return None


def validate_device(path: str | None) -> bool:
    return bool(path) and bool(_DEV_RE.match(path)) and ".." not in path


# ---- whole plan --------------------------------------------------------------------------------
def validate_plan(plan: "Plan | dict", zoneinfo_dir: str | None = None) -> list[str]:
    """Return a list of problems (empty list = the plan is valid).

    Checks the values only; whether the disk/partition/region exists and is big enough is
    checked by the helper against a fresh probe (backend.safety)."""
    if isinstance(plan, dict):
        try:
            plan = Plan.from_dict(plan)
        except PlanError as e:
            return e.problems
    problems = []
    if plan.version != PLAN_VERSION:
        problems.append(f"unsupported plan version {plan.version}")
    if plan.mode not in MODES:
        problems.append(f"unknown mode \u201c{plan.mode}\u201d")
    if not validate_device(plan.disk):
        problems.append(f"invalid disk \u201c{plan.disk}\u201d")
    if plan.mode == "partition":
        if not validate_device(plan.partition):
            problems.append(f"invalid partition \u201c{plan.partition}\u201d")
        elif plan.partition == plan.disk:
            problems.append("the partition must not be the whole disk")
    if plan.mode == "free_space":
        if plan.free_region_start_bytes is None or plan.free_region_start_bytes < 0:
            problems.append("free_region_start_bytes is missing or negative")
    if plan.swap not in SWAP_CHOICES:
        problems.append(f"unknown swap choice \u201c{plan.swap}\u201d")
    for msg in (validate_locale(plan.locale),
                validate_keyboard(plan.keyboard.layout, plan.keyboard.variant),
                validate_timezone(plan.timezone, zoneinfo_dir),
                validate_hostname(plan.hostname),
                validate_username(plan.user.username),
                validate_full_name(plan.user.full_name),
                validate_password(plan.user.password)):
        if msg:
            problems.append(msg)
    return problems


def check_plan(plan: "Plan | dict", zoneinfo_dir: str | None = None) -> Plan:
    """validate_plan, raising PlanError instead of returning problems."""
    if isinstance(plan, dict):
        plan = Plan.from_dict(plan)
    problems = validate_plan(plan, zoneinfo_dir)
    if problems:
        raise PlanError(problems)
    return plan


# ---- files -------------------------------------------------------------------------------------
def write_plan_file(plan: Plan, path: str | None = None) -> str:
    """Write the plan as JSON to a new mode-0600 file and return its path. Without a path, a
    temp file (altura-plan-*.json in $XDG_RUNTIME_DIR, else /tmp) is created."""
    data = plan.to_json().encode()
    if path is None:
        tmpdir = os.environ.get("XDG_RUNTIME_DIR")
        if not tmpdir or not os.path.isdir(tmpdir):
            tmpdir = "/tmp"  # not $TMPDIR: the root helper only reads plans from these two places
        fd, path = tempfile.mkstemp(prefix="altura-plan-", suffix=".json", dir=tmpdir)
    else:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, data)
    finally:
        os.close(fd)
    return path


def load_plan(path: str, delete: bool = False, owner_uid: int | None = None,
              allowed_dirs: "tuple[str, ...] | None" = None) -> Plan:
    """Read a plan file: a regular file (not a symbolic link, FIFO or device) that only its owner
    can read. With owner_uid it must also belong to that user, and with allowed_dirs it must sit
    directly in one of those directories (the root helper uses both with PKEXEC_UID).

    With delete=True the file is removed after reading (it holds the password), but ONLY if it
    passed those checks: a root helper must never delete a file it refused (e.g. /etc/shadow)."""
    parent, name = os.path.split(os.path.abspath(path))
    try:
        dfd = os.open(parent or "/", os.O_RDONLY | os.O_DIRECTORY)
    except OSError as e:
        raise PlanError(f"cannot read the plan {path}: {e.strerror}") from None
    try:
        if allowed_dirs is not None:
            real = os.readlink(f"/proc/self/fd/{dfd}") if os.path.isdir("/proc/self/fd") \
                else os.path.realpath(parent)
            if real not in {os.path.normpath(d) for d in allowed_dirs}:
                raise PlanError(f"{path}: plan files are only read from {', '.join(allowed_dirs)}")
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
        except OSError as e:
            raise PlanError(f"cannot read the plan {path}: {e.strerror}") from None
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise PlanError(f"{path} is not a regular file")
            if st.st_mode & 0o077:
                raise PlanError(f"{path} must not be readable by other users (chmod 600)")
            if owner_uid is not None and st.st_uid != owner_uid:
                raise PlanError(f"{path} must belong to the user who started the installer")
            try:
                with os.fdopen(fd, encoding="utf-8") as f:
                    fd = None
                    text = f.read(1 << 20)
            except (OSError, UnicodeDecodeError) as e:
                raise PlanError(f"cannot read the plan {path}: {e}") from None
        finally:
            if fd is not None:
                os.close(fd)
        if delete:  # checks passed: this is a plan file; remove exactly the file that was read
            try:
                cur = os.stat(name, dir_fd=dfd, follow_symlinks=False)
                if (cur.st_dev, cur.st_ino) == (st.st_dev, st.st_ino):
                    os.unlink(name, dir_fd=dfd)
            except OSError:
                pass
    finally:
        os.close(dfd)
    return Plan.from_json(text)

"""Accounts page logic: change the password by talking to passwd(1) through a pseudo-terminal.

Passwords are never put on a command line or in the environment; they are written to the pty only
when passwd asks for them. The pty part is injectable so the dialogue can be tested with a fake.
"""
import os
import pty
import re
import select
import time

PROMPT_CURRENT = re.compile(rb"(current|old).*password.*:\s*$", re.I | re.S)
PROMPT_NEW = re.compile(rb"new.*password.*:\s*$", re.I | re.S)
PROMPT_RETYPE = re.compile(rb"(retype|again|repeat|re-enter|confirm).*password.*:\s*$", re.I | re.S)
SUCCESS = re.compile(rb"(updated successfully|password changed|successfully)", re.I)


class PtyProcess:
    """Real passwd on a pseudo-terminal."""

    def __init__(self, argv=("passwd",)):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:  # child
            env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "LANG": "C"}
            try:
                os.execvpe(argv[0], list(argv), env)
            finally:
                os._exit(127)

    def read(self, timeout):
        r, _w, _x = select.select([self.fd], [], [], timeout)
        if not r:
            return b""
        try:
            return os.read(self.fd, 4096)
        except OSError:
            return None   # EOF (EIO on Linux)

    def write(self, data):
        os.write(self.fd, data)

    def wait(self):
        _pid, status = os.waitpid(self.pid, 0)
        try:
            os.close(self.fd)
        except OSError:
            pass
        return os.waitstatus_to_exitcode(status)


def change_password(current, new, proc_factory=PtyProcess, timeout=30.0):
    """Returns (ok, message). The message is what passwd printed (prompts removed)."""
    if not new or "\n" in new or "\n" in (current or ""):
        return False, "Passwords cannot be empty or contain line breaks."
    proc = proc_factory()
    buf, transcript, sent = b"", b"", []
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        chunk = proc.read(0.5)
        if chunk is None:
            break
        if not chunk:
            continue
        buf += chunk
        transcript += chunk
        tail = buf[-200:]
        if PROMPT_RETYPE.search(tail):
            proc.write(new.encode() + b"\n")
            sent.append("retype")
            buf = b""
        elif PROMPT_NEW.search(tail):
            proc.write(new.encode() + b"\n")
            sent.append("new")
            buf = b""
        elif PROMPT_CURRENT.search(tail):
            if "current" in sent:     # asked again: the current password was wrong
                break
            proc.write((current or "").encode() + b"\n")
            sent.append("current")
            buf = b""
    rc = proc.wait()
    text = _clean(transcript)
    ok = rc == 0 and ("new" in sent)
    if ok:
        return True, "Your password has been changed."
    return False, text or "passwd did not change the password."


def _clean(data):
    lines = []
    for line in data.decode("utf-8", "replace").replace("\r", "").splitlines():
        s = line.strip()
        if not s or s.lower().endswith("password:") or s.lower().startswith("changing password"):
            continue
        lines.append(s)
    return "\n".join(lines[-4:])


def realname_dbus_argvs(uid, name):
    """accountsservice: find the user object, then SetRealName (polkit lets users change their own)."""
    find = ["gdbus", "call", "--system", "--dest", "org.freedesktop.Accounts", "--object-path",
            "/org/freedesktop/Accounts", "--method", "org.freedesktop.Accounts.FindUserById", str(int(uid))]
    return find, lambda path: ["gdbus", "call", "--system", "--dest", "org.freedesktop.Accounts",
                               "--object-path", path, "--method", "org.freedesktop.Accounts.User.SetRealName",
                               name]


def parse_object_path(text):
    m = re.search(r"objectpath '([^']+)'", text or "")
    return m.group(1) if m else None


def gecos_name(gecos):
    return (gecos or "").split(",")[0].strip()

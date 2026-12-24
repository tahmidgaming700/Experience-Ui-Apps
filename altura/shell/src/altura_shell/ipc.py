"""Tiny line-based control socket: $XDG_RUNTIME_DIR/altura-shell.sock. The client side has no GTK
import so keybindings (Super key -> 'toggle-start') stay fast."""
import os
import socket
import stat

COMMANDS = ("ping", "toggle-start", "show-start", "hide-start", "toggle-quick-settings",
            "show-wifi", "show-bluetooth", "toggle-calendar", "toggle-notifications", "show-desktop",
            "reload", "version", "quit")


def runtime_dir(env=None, tmp="/tmp"):
    """$XDG_RUNTIME_DIR, or (when a session has none) a private <tmp>/altura-<uid> directory.

    The fallback path is predictable, so it is created with mode 0700 and refused (OSError) unless it
    is a real directory (not a symlink) owned by this user with no group/other access."""
    env = os.environ if env is None else env
    if env.get("XDG_RUNTIME_DIR"):
        return env["XDG_RUNTIME_DIR"]
    uid = os.getuid()
    path = os.path.join(tmp, f"altura-{uid}")
    try:
        os.mkdir(path, 0o700)
    except FileExistsError:
        pass
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != uid or st.st_mode & 0o077:
        raise PermissionError(f"altura-shell: unsafe runtime directory {path} (set XDG_RUNTIME_DIR)")
    return path


def socket_path(env=None):
    env = os.environ if env is None else env
    runtime = runtime_dir(env)
    display = env.get("WAYLAND_DISPLAY", "wayland-0").replace("/", "_")
    return os.path.join(runtime, f"altura-shell-{display}.sock")


def send(command, env=None, timeout=2.0):
    """Send one command; returns the reply line, or raises OSError if the shell is not running."""
    if command not in COMMANDS:
        raise ValueError(f"unknown command {command!r}; known: {', '.join(COMMANDS)}")
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(socket_path(env))
        s.sendall(command.encode() + b"\n")
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(4096)
            if not chunk:
                break
            data += chunk
        return data.decode(errors="replace").strip()
    finally:
        s.close()


class Server:
    """GLib-integrated server. handler(command) -> reply string."""

    def __init__(self, handler, env=None):
        self.handler = handler
        self.path = socket_path(env)
        self.sock = None

    def start(self):
        from gi.repository import GLib
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(self.path)
        os.chmod(self.path, 0o600)
        self.sock.listen(8)
        self.sock.setblocking(False)
        GLib.io_add_watch(self.sock.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, self._accept)

    def _accept(self, _fd, _cond):
        try:
            conn, _ = self.sock.accept()
        except BlockingIOError:
            return True
        conn.settimeout(1.0)
        try:
            data = b""
            while not data.endswith(b"\n") and len(data) < 1024:
                chunk = conn.recv(1024)
                if not chunk:
                    break
                data += chunk
            cmd = data.decode(errors="replace").strip()
            reply = self.handler(cmd) if cmd in COMMANDS else f"error unknown command {cmd!r}"
            conn.sendall((reply or "ok").encode() + b"\n")
        except OSError:
            pass
        finally:
            conn.close()
        return True

    def stop(self):
        if self.sock is not None:
            self.sock.close()
            try:
                os.unlink(self.path)
            except OSError:
                pass

"""Open-window list for the taskbar via wlr-foreign-toplevel-management-unstable-v1 (labwc supports it).

Uses python3-pywayland on its own Wayland connection, integrated into the GLib main loop. The protocol
bindings are generated at runtime from the shipped XML with pywayland's scanner and cached in
$XDG_CACHE_HOME/altura-shell/. If pywayland or the protocol is unavailable, a slower fallback polls
'wlrctl toplevel list' (no per-window state; click focuses).
"""
import hashlib
import importlib.util
import os
import struct
import subprocess
import sys
import tempfile

PROTO_FILE = "wlr-foreign-toplevel-management-unstable-v1.xml"
PROTO_DIRS = ("/usr/share/altura/protocols",
              os.path.join(os.path.dirname(__file__), "..", "..", "protocols"))
STATE_MAXIMIZED, STATE_MINIMIZED, STATE_ACTIVATED, STATE_FULLSCREEN = 0, 1, 2, 3


def parse_states(raw):
    """wl_array of uint32 (bytes) -> set of state numbers."""
    if not raw:
        return set()
    n = len(raw) // 4
    return set(struct.unpack(f"<{n}I", bytes(raw[:n * 4])))


def _find_xml():
    data_dirs = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    dirs = [os.path.join(d, "altura", "protocols") for d in data_dirs if d] + list(PROTO_DIRS)
    for d in dirs:
        p = os.path.normpath(os.path.join(d, PROTO_FILE))
        if os.path.isfile(p):
            return p
    return None


def load_protocol_module(cache_root=None):
    """Generate (once) and import the pywayland bindings for the protocol. Returns the module."""
    import pywayland
    from pywayland.scanner import Protocol
    xml = _find_xml()
    if xml is None:
        raise ImportError("protocol XML not found")
    with open(xml, "rb") as fh:
        digest = hashlib.sha256(fh.read() + pywayland.__version__.encode()).hexdigest()[:16]
    cache_root = cache_root or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "altura-shell")
    target = os.path.join(cache_root, f"wlr_ftl_{digest}.py")
    if not os.path.isfile(target):
        os.makedirs(cache_root, exist_ok=True)
        proto = Protocol.parse_file(xml)
        imports = {i.name: proto.name for i in proto.interface}
        imports.update({"wl_output": "wayland", "wl_seat": "wayland", "wl_surface": "wayland"})
        with tempfile.TemporaryDirectory(dir=cache_root) as tmp:
            proto.output(tmp, imports)
            gen = os.path.join(tmp, proto.name + ".py")
            with open(gen, encoding="utf-8") as fh:
                code = fh.read().replace("from .wayland import", "from pywayland.protocol.wayland import")
            part = target + ".part"
            with open(part, "w", encoding="utf-8") as fh:
                fh.write(code)
            os.replace(part, target)
    spec = importlib.util.spec_from_file_location("altura_wlr_ftl", target)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["altura_wlr_ftl"] = mod
    spec.loader.exec_module(mod)
    return mod


class Toplevel:
    _next = 1

    def __init__(self, handle):
        self.handle = handle
        self.uid = Toplevel._next
        Toplevel._next += 1
        self.title = ""
        self.app_id = ""
        self.states = set()
        self.ready = False

    @property
    def activated(self):
        return STATE_ACTIVATED in self.states

    @property
    def minimized(self):
        return STATE_MINIMIZED in self.states

    def __repr__(self):
        return f"Toplevel({self.app_id!r}, {self.title!r}, {sorted(self.states)})"


class ToplevelManager:
    """Keeps self.toplevels (uid -> Toplevel) current and calls on_change() after each batch."""

    def __init__(self, on_change):
        self.on_change = on_change
        self.toplevels = {}
        self.display = None
        self.seat = None
        self.manager = None
        self.backend = "none"
        self._watch = None
        self._poll = None

    # ---- setup -------------------------------------------------------------------------------
    def start(self):
        try:
            return self._start_wayland()
        except Exception as exc:  # noqa: BLE001 - any failure falls back
            print(f"altura-shell: foreign-toplevel unavailable ({exc}); trying wlrctl", file=sys.stderr)
        return self._start_wlrctl()

    def _start_wayland(self):
        from gi.repository import GLib
        from pywayland.client import Display
        from pywayland.protocol.wayland import WlSeat
        mod = load_protocol_module()
        Manager = mod.ZwlrForeignToplevelManagerV1
        display = Display()
        display.connect()
        registry = display.get_registry()
        self.registry = registry  # pywayland needs a live WlRegistry to build new_id proxies
        found = {}

        def on_global(reg, name, interface, version):
            if interface == Manager.name:
                found["mgr"] = (name, version)
            elif interface == "wl_seat" and "seat" not in found:
                found["seat"] = (name, version)
        registry.dispatcher["global"] = on_global
        display.roundtrip()
        if "mgr" not in found:
            display.disconnect()
            raise RuntimeError("compositor has no zwlr_foreign_toplevel_manager_v1")
        self.manager = registry.bind(found["mgr"][0], Manager, min(3, found["mgr"][1]))
        if "seat" in found:
            self.seat = registry.bind(found["seat"][0], WlSeat, 1)
        self.manager.dispatcher["toplevel"] = self._on_toplevel
        self.display = display
        display.roundtrip()
        display.roundtrip()
        fd = display.get_fd()
        self._watch = GLib.io_add_watch(fd, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_ERR | GLib.IO_HUP,
                                        self._on_fd)
        self.backend = "wlr-foreign-toplevel"
        self.on_change()
        return True

    def _on_fd(self, _fd, cond):
        from gi.repository import GLib
        if cond & (GLib.IO_ERR | GLib.IO_HUP):
            self.backend = "none"
            return False
        try:
            self.display.dispatch(block=True)
            self.display.flush()
        except Exception as exc:  # noqa: BLE001
            print(f"altura-shell: toplevel dispatch failed: {exc}", file=sys.stderr)
            return False
        return True

    def _on_toplevel(self, _mgr, handle):
        t = Toplevel(handle)
        self.toplevels[t.uid] = t

        def title(_h, value):
            t.title = value or ""

        def app_id(_h, value):
            t.app_id = value or ""

        def state(_h, raw):
            t.states = parse_states(raw)

        def done(_h):
            t.ready = True
            self.on_change()

        def closed(_h):
            self.toplevels.pop(t.uid, None)
            try:
                handle.destroy()
            except Exception:  # noqa: BLE001
                pass
            self.on_change()
        handle.dispatcher["title"] = title
        handle.dispatcher["app_id"] = app_id
        handle.dispatcher["state"] = state
        handle.dispatcher["done"] = done
        handle.dispatcher["closed"] = closed

    def _flush(self):
        if self.display is not None:
            self.display.flush()

    # ---- actions -----------------------------------------------------------------------------
    def activate(self, t):
        if self.backend == "wlrctl":
            subprocess.Popen(["wlrctl", "toplevel", "focus", f"app_id:{t.app_id}", f"title:{t.title}"])
            return
        if self.seat is None:
            return
        if t.minimized:
            t.handle.unset_minimized()
        t.handle.activate(self.seat)
        self._flush()

    def minimize(self, t):
        if self.backend == "wlrctl":
            subprocess.Popen(["wlrctl", "toplevel", "minimize", f"app_id:{t.app_id}", f"title:{t.title}"])
            return
        t.handle.set_minimized()
        self._flush()

    def close(self, t):
        if self.backend == "wlrctl":
            subprocess.Popen(["wlrctl", "toplevel", "close", f"app_id:{t.app_id}", f"title:{t.title}"])
            return
        t.handle.close()
        self._flush()

    def toggle(self, t):
        """Taskbar click: focused -> minimise, otherwise -> bring to front."""
        if t.activated and not t.minimized:
            self.minimize(t)
        else:
            self.activate(t)

    def show_desktop(self):
        """Minimise everything; if everything already is, restore what we minimised last time."""
        visible = [t for t in self.toplevels.values() if not t.minimized]
        if visible:
            self._restore = [t.uid for t in visible]
            for t in visible:
                self.minimize(t)
        else:
            for uid in getattr(self, "_restore", []):
                t = self.toplevels.get(uid)
                if t is not None:
                    self.activate(t)
            self._restore = []

    # ---- fallback ------------------------------------------------------------------------------
    def _start_wlrctl(self):
        from gi.repository import GLib
        import shutil
        if shutil.which("wlrctl") is None:
            self.backend = "none"
            return False
        self.backend = "wlrctl"
        self._poll = GLib.timeout_add_seconds(2, self._poll_wlrctl)
        self._poll_wlrctl()
        return True

    def _poll_wlrctl(self):
        try:
            out = subprocess.run(["wlrctl", "toplevel", "list"], capture_output=True, text=True,
                                 timeout=2).stdout
        except (OSError, subprocess.TimeoutExpired):
            return True
        new = {}
        for i, line in enumerate(out.splitlines()):
            app_id, _, title = line.partition(": ")
            t = Toplevel(None)
            t.uid = 1_000_000 + i
            t.app_id, t.title, t.ready = app_id.strip(), title.strip(), True
            new[t.uid] = t
        key = lambda d: [(t.app_id, t.title) for t in d.values()]  # noqa: E731
        if key(new) != key(self.toplevels):
            self.toplevels = new
            self.on_change()
        return True

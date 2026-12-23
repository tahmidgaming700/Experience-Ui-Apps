"""Runner and user-interface abstractions shared by the handlers, so the workflows can be tested
with fakes. The real UI is GTK 4 (dialogs on the main thread, workflow on a worker thread); without a
display a console UI is used."""
import contextlib
import os
import shutil
import subprocess
import sys
import threading


class Runner:
    def which(self, name):
        return shutil.which(name)

    def run(self, argv, env=None, timeout=None):
        """Run and wait. Returns (returncode, stdout, stderr); (127, '', msg) if not runnable."""
        try:
            p = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=timeout)
            return p.returncode, p.stdout, p.stderr
        except FileNotFoundError as exc:
            return 127, "", str(exc)
        except subprocess.TimeoutExpired:
            return 124, "", "timed out"

    def spawn(self, argv, env=None, cwd=None):
        """Start detached; the handler can exit while the program keeps running."""
        subprocess.Popen(argv, env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


class ConsoleUI:
    def __init__(self, stream=None, stdin=None):
        self.out = stream or sys.stderr
        self.stdin = stdin or sys.stdin

    def info(self, title, text):
        print(f"{title}: {text}", file=self.out)

    def error(self, title, text):
        print(f"ERROR: {title}: {text}", file=self.out)

    def confirm(self, title, text, ok_label="Continue"):
        print(f"{title}\n{text}", file=self.out)
        if not self.stdin or not self.stdin.isatty():
            print("Not confirmed (no terminal to ask).", file=self.out)
            return False
        print(f"{ok_label}? [y/N] ", end="", file=self.out, flush=True)
        return self.stdin.readline().strip().lower() in ("y", "yes")

    @contextlib.contextmanager
    def progress(self, title, text):
        print(f"{title}: {text} ...", file=self.out)
        yield
        print(f"{title}: done", file=self.out)


class GtkUI:
    """Dialogs for a workflow running in a worker thread. Call run(workflow) from the main thread."""

    def __init__(self, app_title):
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Gdk", "4.0")
        from gi.repository import GLib, Gtk
        self.GLib, self.Gtk = GLib, Gtk
        self.app_title = app_title
        self._loop = GLib.MainLoop()
        self._progress_win = None
        self.result = 1

    def run(self, workflow):
        self.Gtk.init()
        from altura_shell import theme
        theme.install_app_css(self.Gtk)

        def worker():
            try:
                self.result = workflow(self)
            finally:
                self.GLib.idle_add(self._loop.quit)
        threading.Thread(target=worker, daemon=True).start()
        self._loop.run()
        return self.result

    def _call(self, fn):
        done = threading.Event()
        box = {}

        def wrapper():
            fn(box, done)
            return False
        self.GLib.idle_add(wrapper)
        done.wait()
        return box.get("value")

    def _dialog(self, title, text, buttons, default, icon):
        Gtk = self.Gtk

        def build(box, done):
            win = Gtk.Window(title=self.app_title, modal=True, resizable=False)
            win.add_css_class("altura-dialog")
            outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
            outer.set_margin_top(24), outer.set_margin_bottom(20), outer.set_margin_start(24), outer.set_margin_end(24)
            head = Gtk.Box(spacing=14)
            img = Gtk.Image.new_from_icon_name(icon)
            img.set_pixel_size(40)
            head.append(img)
            t = Gtk.Label(label=title, xalign=0, wrap=True)
            t.add_css_class("title-2")
            head.append(t)
            outer.append(head)
            body = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=60, selectable=True)
            outer.append(body)
            row = Gtk.Box(spacing=10, halign=Gtk.Align.END)
            for idx, label in enumerate(buttons):
                b = Gtk.Button(label=label)
                if idx == default:
                    b.add_css_class("suggested-action")

                def clicked(_b, i=idx):
                    box["value"] = i
                    win.destroy()
                b.connect("clicked", clicked)
                row.append(b)
            outer.append(row)
            win.set_child(outer)

            def closed(_w):
                box.setdefault("value", None)
                done.set()
            win.connect("destroy", closed)
            win.present()
        return self._call(build)

    def info(self, title, text):
        self._dialog(title, text, ["OK"], 0, "dialog-information-symbolic")

    def error(self, title, text):
        self._dialog(title, text, ["Close"], 0, "dialog-error-symbolic")

    def confirm(self, title, text, ok_label="Continue"):
        return self._dialog(title, text, ["Cancel", ok_label], 1, "dialog-question-symbolic") == 1

    @contextlib.contextmanager
    def progress(self, title, text):
        Gtk, GLib = self.Gtk, self.GLib
        state = {}

        def show(box, done):
            win = Gtk.Window(title=self.app_title, resizable=False, deletable=False)
            outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            outer.set_margin_top(24), outer.set_margin_bottom(24), outer.set_margin_start(24), outer.set_margin_end(24)
            t = Gtk.Label(label=title, xalign=0)
            t.add_css_class("title-3")
            outer.append(t)
            outer.append(Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=56))
            bar = Gtk.ProgressBar()
            outer.append(bar)
            win.set_child(outer)
            state["src"] = GLib.timeout_add(120, lambda: (bar.pulse(), True)[1])
            state["win"] = win
            win.present()
            done.set()
        self._call(show)
        try:
            yield
        finally:
            def hide(box, done):
                GLib.source_remove(state["src"])
                state["win"].destroy()
                done.set()
            self._call(hide)


def make_ui(app_title, env=None):
    env = os.environ if env is None else env
    if env.get("WAYLAND_DISPLAY") or env.get("DISPLAY"):
        try:
            return GtkUI(app_title)
        except (ImportError, ValueError):
            pass
    return ConsoleUI()


def run_with_ui(ui, workflow):
    """Run workflow(ui) -> int; GTK UIs need their own loop."""
    if isinstance(ui, GtkUI):
        return ui.run(workflow)
    return workflow(ui)

"""Desktop layer: shortcut icons above the wallpaper (swaybg draws the wallpaper itself)."""
import os
import subprocess

from gi.repository import Gdk, Gtk, Pango

from .. import desktopentries
from .base import icon_image, layer_window, spawn


def xdg_desktop_dir():
    try:
        out = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=2).stdout.strip()
        if out and out != os.path.expanduser("~"):
            return out
    except (OSError, subprocess.TimeoutExpired):
        pass
    return os.path.expanduser("~/Desktop")


class Desktop:
    def __init__(self, shell):
        self.shell = shell
        self.win = layer_window(shell.app, "altura-desktop", "bottom", ("top", "bottom", "left", "right"))
        root = Gtk.Box(hexpand=True, vexpand=True)
        root.add_css_class("altura")
        self.flow = Gtk.FlowBox(orientation=Gtk.Orientation.VERTICAL, selection_mode=Gtk.SelectionMode.NONE,
                                max_children_per_line=8, valign=Gtk.Align.START, halign=Gtk.Align.START,
                                row_spacing=6, column_spacing=6, margin_top=14, margin_start=14)
        root.append(self.flow)
        menu = Gtk.GestureClick(button=3)
        menu.connect("released", self._context)
        root.add_controller(menu)
        self.root = root
        self.win.set_child(root)

    def present(self):
        self.win.present()

    def items(self):
        out = [("Home", "user-home", lambda: spawn(["altura-open-files"])),
               ("Settings", "altura-settings", self.shell.open_settings)]
        d = xdg_desktop_dir()
        if os.path.isdir(d):
            for name in sorted(os.listdir(d)):
                if name.endswith(".desktop"):
                    e = desktopentries.parse_desktop_file(os.path.join(d, name))
                    if e and e.type == "Application" and not e.hidden:
                        out.append((e.name, e.icon, lambda e=e: self.shell.launch(e)))
        return out

    def rebuild(self):
        child = self.flow.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.flow.remove(child)
            child = nxt
        for label, icon, cb in self.items():
            b = Gtk.Button()
            b.add_css_class("flat-tile")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            box.add_css_class("desktop-icon")
            box.set_size_request(88, -1)
            box.append(icon_image(icon, 48))
            box.append(Gtk.Label(label=label, max_width_chars=12, ellipsize=Pango.EllipsizeMode.END,
                                 justify=Gtk.Justification.CENTER))
            b.set_child(box)
            b.connect("clicked", lambda _b, cb=cb: cb())
            self.flow.append(b)

    def _context(self, gesture, _n, x, y):
        pop = Gtk.Popover(has_arrow=False)
        pop.set_parent(self.root)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        pop.set_pointing_to(rect)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.add_css_class("altura")
        for label, cb in (("Change wallpaper", lambda: self.shell.open_settings("personalise")),
                          ("Display settings", lambda: self.shell.open_settings("display")),
                          ("Open terminal", lambda: spawn(["foot"]))):
            btn = Gtk.Button(label=label)
            btn.add_css_class("flat-tile")
            btn.connect("clicked", lambda _b, cb=cb: (pop.popdown(), cb()))
            box.append(btn)
        pop.set_child(box)
        pop.connect("closed", lambda p: p.unparent())
        pop.popup()

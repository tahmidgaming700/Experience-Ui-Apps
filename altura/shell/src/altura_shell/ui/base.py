"""Shared GTK helpers: layer-shell setup, icons, app launching, flyout windows."""
import os
import subprocess

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402

from .. import desktopentries  # noqa: E402

MARK_ICON = "altura"
TERMINAL = ("foot", "-e")


def layer_window(app, namespace, layer, anchors, keyboard="none", exclusive=False, margins=None):
    win = Gtk.Window(application=app)
    win.add_css_class("altura-layer")
    win.set_decorated(False)
    LayerShell.init_for_window(win)
    LayerShell.set_namespace(win, namespace)
    LayerShell.set_layer(win, {"background": LayerShell.Layer.BACKGROUND, "bottom": LayerShell.Layer.BOTTOM,
                               "top": LayerShell.Layer.TOP, "overlay": LayerShell.Layer.OVERLAY}[layer])
    edges = {"top": LayerShell.Edge.TOP, "bottom": LayerShell.Edge.BOTTOM,
             "left": LayerShell.Edge.LEFT, "right": LayerShell.Edge.RIGHT}
    for name in anchors:
        LayerShell.set_anchor(win, edges[name], True)
    for name, value in (margins or {}).items():
        LayerShell.set_margin(win, edges[name], value)
    LayerShell.set_keyboard_mode(win, {"none": LayerShell.KeyboardMode.NONE,
                                       "exclusive": LayerShell.KeyboardMode.EXCLUSIVE,
                                       "on_demand": LayerShell.KeyboardMode.ON_DEMAND}[keyboard])
    if exclusive:
        LayerShell.auto_exclusive_zone_enable(win)
    return win


def icon_image(icon, size):
    """Gtk.Image for an icon name or absolute path; falls back to a generic app icon."""
    img = Gtk.Image()
    img.set_pixel_size(size)
    if icon and os.path.isabs(icon) and os.path.isfile(icon):
        img.set_from_file(icon)
        return img
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    if icon and theme.has_icon(icon):
        img.set_from_icon_name(icon)
    else:
        img.set_from_icon_name("application-x-executable")
    return img


def symbolic(name, size=16):
    img = Gtk.Image.new_from_icon_name(name)
    img.set_pixel_size(size)
    return img


def spawn(argv, cwd=None):
    try:
        subprocess.Popen(argv, cwd=cwd or os.path.expanduser("~"), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError as exc:
        print(f"altura-shell: cannot start {argv[:1]}: {exc}")
        return False


def launch_entry(entry, files=()):
    """Launch a desktop entry. GIO handles field codes and startup notification; Terminal=true apps
    run in foot."""
    if entry.terminal:
        return spawn(desktopentries.expand_exec(entry, list(files), TERMINAL), entry.path_dir or None)
    try:
        info = Gio.DesktopAppInfo.new_from_filename(entry.path)
        if info is not None:
            ctx = Gdk.Display.get_default().get_app_launch_context()
            return info.launch_uris(list(files), ctx)
    except GLib.Error as exc:
        print(f"altura-shell: GIO launch failed for {entry.id}: {exc.message}")
    try:
        return spawn(desktopentries.expand_exec(entry, list(files), TERMINAL), entry.path_dir or None)
    except ValueError:
        return False


class Flyout:
    """A full-area overlay surface with a transparent click-catcher and a card anchored to a corner.
    Clicking outside the card or pressing Escape closes it."""

    def __init__(self, shell, namespace, halign, valign, dim=False, keyboard="exclusive"):
        self.shell = shell
        self.win = layer_window(shell.app, namespace, "overlay", ("top", "bottom", "left", "right"),
                                keyboard=keyboard)
        root = Gtk.Overlay()
        root.add_css_class("altura")
        catcher = Gtk.Box(hexpand=True, vexpand=True)
        if dim:
            catcher.add_css_class("backdrop")
        click = Gtk.GestureClick()
        click.connect("released", lambda *_a: self.hide())
        catcher.add_controller(click)
        root.set_child(catcher)
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=halign, valign=valign)
        self.card.add_css_class("flyout")
        self.card.set_margin_bottom(10)
        self.card.set_margin_end(10)
        self.card.set_margin_start(10)
        self.card.set_margin_top(10)
        root.add_overlay(self.card)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.win.add_controller(keys)
        self.win.set_child(root)
        self.visible = False

    def _on_key(self, _ctl, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape:
            self.hide()
            return True
        return self.on_key(keyval)

    def on_key(self, _keyval):
        return False

    def on_show(self):
        pass

    def show(self):
        self.shell.close_flyouts(except_=self)
        self.on_show()
        self.win.set_visible(True)
        self.win.present()
        self.visible = True

    def hide(self):
        if self.visible:
            self.win.set_visible(False)
            self.visible = False
            self.on_hide()

    def on_hide(self):
        pass

    def toggle(self):
        if self.visible:
            self.hide()
        else:
            self.show()

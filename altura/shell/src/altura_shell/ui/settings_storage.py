"""Settings > Storage: space used on the system disk and in the home folder."""
import os
import shutil

from gi.repository import Gtk

from . import settings_common as c
from ..sysinfo import human_bytes


def usage(path):
    try:
        u = shutil.disk_usage(path)
    except OSError:
        return None
    return {"total": u.total, "used": u.total - u.free, "free": u.free}


def same_fs(a, b):
    try:
        return os.stat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return False


def _usage_row(title, path, icon):
    u = usage(path)
    r = c.row(title, "Unknown" if u is None else
              f"{human_bytes(u['used'])} used of {human_bytes(u['total'])} - {human_bytes(u['free'])} free", icon)
    if u and u["total"]:
        bar = Gtk.LevelBar(min_value=0, max_value=1, valign=Gtk.Align.CENTER)
        bar.set_value(u["used"] / u["total"])
        bar.set_size_request(200, -1)
        bar.add_css_class("usage-bar")
        r.add_suffix(bar)
    return r


def build_page(win):
    home = os.path.expanduser("~")
    g = c.group("Disks", "Space on this PC's drives")
    g.add(_usage_row("System disk", "/", "drive-harddisk-system-symbolic"))
    if not same_fs("/", home):
        g.add(_usage_row("Home folder", home, "user-home-symbolic"))
    tools = c.group("Manage storage")
    if c.have("gnome-disks"):
        tools.add(c.button_row("Disks", "Partitions, formatting and drive health", "Open",
                               lambda: win.runner.spawn(["gnome-disks"]), "drive-harddisk-symbolic"))
    tools.add(c.button_row("Home folder", home, "Open", lambda: c.open_uri(win, home), "folder-symbolic"))
    tools.add(c.button_row("Trash", "Files you deleted", "Open", lambda: c.open_uri(win, "trash:///"),
                           "user-trash-symbolic"))
    return c.page(g, tools)

"""Bottom taskbar: Start, search, pinned and running apps, tray, clock."""
import time

from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango

from .. import config, desktopentries
from .base import icon_image, launch_entry, layer_window, symbolic

HEIGHT, HEIGHT_TABLET = 52, 64


def blurred_strip(path, screen_w, screen_h, strip_h):
    """The part of the wallpaper (as swaybg 'fill' shows it) behind a bottom strip, blurred.
    Returns a Gdk.Texture or None. Layer shells cannot blur what is behind them, but the taskbar
    reserves its area, so only the wallpaper is ever behind it."""
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file(path)
    except GLib.Error:
        return None
    w, h = pb.get_width(), pb.get_height()
    if w < 2 or h < 2 or screen_w < 2 or screen_h < 2:
        return None
    scale = max(screen_w / w, screen_h / h)
    ox = (w * scale - screen_w) / 2.0
    oy = (h * scale - screen_h) / 2.0
    sx, sy = int(ox / scale), int((oy + screen_h - strip_h) / scale)
    sw, sh = max(1, int(screen_w / scale)), max(1, int(strip_h / scale))
    sx, sy = max(0, min(w - sw, sx)), max(0, min(h - sh, sy))
    sub = pb.new_subpixbuf(sx, sy, sw, sh)
    small = sub.scale_simple(max(2, screen_w // 24), max(2, strip_h // 12), GdkPixbuf.InterpType.TILES)
    big = small.scale_simple(screen_w, strip_h, GdkPixbuf.InterpType.BILINEAR)
    return Gdk.Texture.new_for_pixbuf(big)


class Panel:
    def __init__(self, shell):
        self.shell = shell
        self.win = layer_window(shell.app, "altura-panel", "top", ("bottom", "left", "right"), exclusive=True)
        self.win.connect("map", self._on_map)
        root = Gtk.Overlay()
        root.add_css_class("altura")
        self.glass = Gtk.Picture(content_fit=Gtk.ContentFit.FILL, can_shrink=True, hexpand=True)
        root.set_child(self.glass)
        bar = Gtk.CenterBox()
        bar.add_css_class("panel")
        root.add_overlay(bar)
        root.set_measure_overlay(bar, True)
        self.bar = bar

        left = Gtk.Box(spacing=6, margin_start=10, valign=Gtk.Align.CENTER)
        self.start_btn = Gtk.Button(tooltip_text="Start")
        self.start_btn.add_css_class("taskbar-button")
        self.start_icon = icon_image("altura", 28)
        self.start_btn.set_child(self.start_icon)
        self.start_btn.connect("clicked", lambda *_a: shell.start.toggle())
        left.append(self.start_btn)
        self.search_btn = Gtk.Button(tooltip_text="Search apps", hexpand=False, halign=Gtk.Align.START)
        self.search_btn.add_css_class("search-pill")
        sb = Gtk.Box(spacing=8)
        sb.append(symbolic("system-search-symbolic", 16))
        sl = Gtk.Label(label="Search", xalign=0)
        sl.add_css_class("dim")
        sb.append(sl)
        self.search_btn.set_child(sb)
        self.search_btn.set_size_request(220, -1)
        self.search_btn.connect("clicked", lambda *_a: shell.start.show(search=True))
        left.append(self.search_btn)
        bar.set_start_widget(left)

        self.apps_box = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
        bar.set_center_widget(self.apps_box)

        right = Gtk.Box(spacing=2, margin_end=10, valign=Gtk.Align.CENTER)
        self.kbd_btn = Gtk.Button(tooltip_text="On-screen keyboard", visible=False)
        self.kbd_btn.add_css_class("tray-button")
        self.kbd_btn.set_child(symbolic("input-keyboard-symbolic", 18))
        self.kbd_btn.connect("clicked", lambda *_a: shell.toggle_osk())
        right.append(self.kbd_btn)

        self.status_btn = Gtk.Button(tooltip_text="Quick settings")
        self.status_btn.add_css_class("tray-button")
        st = Gtk.Box(spacing=10)
        self.net_icon = symbolic("network-offline-symbolic", 17)
        self.vol_icon = symbolic("audio-volume-medium-symbolic", 17)
        self.bat_box = Gtk.Box(spacing=3, visible=False)
        self.bat_icon = symbolic("battery-level-50-symbolic", 17)
        self.bat_label = Gtk.Label(label="")
        self.bat_box.append(self.bat_icon)
        self.bat_box.append(self.bat_label)
        st.append(self.net_icon)
        st.append(self.vol_icon)
        st.append(self.bat_box)
        self.status_btn.set_child(st)
        self.status_btn.connect("clicked", lambda *_a: shell.quick.toggle())
        right.append(self.status_btn)

        self.clock_btn = Gtk.Button(tooltip_text="Calendar")
        self.clock_btn.add_css_class("tray-button")
        cb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.time_label = Gtk.Label(xalign=1)
        self.date_label = Gtk.Label(xalign=1)
        self.date_label.add_css_class("dim")
        cb.append(self.time_label)
        cb.append(self.date_label)
        self.clock_btn.set_child(cb)
        self.clock_btn.connect("clicked", lambda *_a: shell.calendar.toggle())
        right.append(self.clock_btn)

        self.notif_btn = Gtk.Button(tooltip_text="Notifications")
        self.notif_btn.add_css_class("tray-button")
        nov = Gtk.Overlay()
        nov.set_child(symbolic("preferences-system-notifications-symbolic", 18))
        self.badge = Gtk.Label(label="", halign=Gtk.Align.END, valign=Gtk.Align.START, visible=False)
        self.badge.add_css_class("badge")
        nov.add_overlay(self.badge)
        self.notif_btn.set_child(nov)
        self.notif_btn.connect("clicked", lambda *_a: shell.notif_center.toggle())
        right.append(self.notif_btn)
        bar.set_end_widget(right)

        self.win.set_child(root)
        self._ready_written = False
        self.set_tablet(False)
        self.update_clock()

    # ---- lifecycle -----------------------------------------------------------------------------
    def present(self):
        self.win.present()

    def _on_map(self, *_a):
        if not self._ready_written:
            GLib.timeout_add(200, self._write_ready)

    def _write_ready(self):
        self._ready_written = True
        self.shell.on_panel_mapped()
        return False

    def set_tablet(self, tablet):
        self.height = HEIGHT_TABLET if tablet else HEIGHT
        self.win.set_size_request(-1, self.height)
        self.kbd_btn.set_visible(tablet)
        self.search_btn.set_visible(not tablet)
        self.update_glass()

    def update_glass(self):
        cfg = self.shell.cfg
        mon = self.shell.monitor_size()
        tex = blurred_strip(cfg["wallpaper"], mon[0], mon[1], self.height) if mon else None
        self.glass.set_paintable(tex)
        self.bar.remove_css_class("panel-glass")
        if tex is not None:
            self.bar.add_css_class("panel-glass")

    # ---- clock / status ------------------------------------------------------------------------
    def update_clock(self):
        now = time.localtime()
        fmt = "%H:%M" if self.shell.cfg.get("clock_24h", True) else "%I:%M %p"
        self.time_label.set_label(time.strftime(fmt, now).lstrip("0") if fmt.startswith("%I") else
                                  time.strftime(fmt, now))
        self.date_label.set_label(time.strftime("%a %d %b", now))
        self.clock_btn.set_tooltip_text(time.strftime("%A, %d %B %Y", now))

    def set_network(self, icon, tooltip):
        self.net_icon.set_from_icon_name(icon)
        self.net_icon.set_tooltip_text(tooltip)

    def set_volume(self, icon, tooltip):
        self.vol_icon.set_from_icon_name(icon)
        self.vol_icon.set_tooltip_text(tooltip)

    def set_battery(self, info):
        if not info:
            self.bat_box.set_visible(False)
            return
        self.bat_box.set_visible(True)
        self.bat_icon.set_from_icon_name(info["icon"])
        self.bat_label.set_label(f"{info['capacity']}%" if info["capacity"] is not None else "")

    def set_notification_count(self, n, dnd=False):
        self.badge.set_visible(n > 0)
        self.badge.set_label(str(n) if n < 100 else "99+")
        self.notif_btn.get_child().get_child().set_from_icon_name(
            "notifications-disabled-symbolic" if dnd else "preferences-system-notifications-symbolic")

    # ---- apps ----------------------------------------------------------------------------------
    def rebuild_apps(self):
        shell = self.shell
        child = self.apps_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.apps_box.remove(child)
            child = nxt
        groups = []  # (key, entry or None, [toplevels])
        index = {}
        for entry in config.resolve_pinned(shell.cfg["taskbar_pinned"], shell.apps):
            index[entry.id] = len(groups)
            groups.append([entry.id, entry, []])
        for t in sorted(shell.toplevels.toplevels.values(), key=lambda t: t.uid):
            if not t.ready and shell.toplevels.backend != "wlrctl":
                continue
            entry = desktopentries.find_for_app_id(shell.apps, t.app_id)
            key = entry.id if entry else f"app:{t.app_id or t.title}"
            if key not in index:
                index[key] = len(groups)
                groups.append([key, entry, []])
            groups[index[key]][2].append(t)
        for key, entry, wins in groups:
            self.apps_box.append(self._app_button(key, entry, wins))

    def _app_button(self, key, entry, wins):
        shell = self.shell
        btn = Gtk.Button()
        btn.add_css_class("taskbar-button")
        if any(w.activated and not w.minimized for w in wins):
            btn.add_css_class("active")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        icon = entry.icon if entry else (wins[0].app_id if wins else "")
        box.append(icon_image(icon, 28 if self.height == HEIGHT else 36))
        ind = Gtk.Box(halign=Gtk.Align.CENTER)
        ind.add_css_class("run-indicator")
        if any(w.activated for w in wins):
            ind.add_css_class("active")
        ind.set_opacity(1.0 if wins else 0.0)
        box.append(ind)
        btn.set_child(box)
        name = entry.name if entry else (wins[0].app_id or wins[0].title)
        btn.set_tooltip_text(wins[0].title if len(wins) == 1 and wins[0].title else name)

        def clicked(_b):
            if not wins:
                shell.launch(entry)
            elif len(wins) == 1:
                shell.toplevels.toggle(wins[0])
            else:
                self._window_popover(btn, wins).popup()
        btn.connect("clicked", clicked)
        middle = Gtk.GestureClick(button=2)
        middle.connect("released", lambda *_a: entry and shell.launch(entry))
        btn.add_controller(middle)
        right = Gtk.GestureClick(button=3)
        right.connect("released", lambda *_a: self._context_popover(btn, key, entry, wins).popup())
        btn.add_controller(right)
        return btn

    def _popover(self, parent):
        pop = Gtk.Popover(has_arrow=False, position=Gtk.PositionType.TOP)
        pop.set_parent(parent)
        pop.connect("closed", lambda p: GLib.idle_add(p.unparent))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.add_css_class("altura")
        pop.set_child(box)
        return pop, box

    def _item(self, box, pop, label, icon, cb):
        b = Gtk.Button()
        b.add_css_class("flat-tile")
        row = Gtk.Box(spacing=10)
        if icon:
            row.append(symbolic(icon, 16))
        row.append(Gtk.Label(label=label, xalign=0, max_width_chars=40, ellipsize=Pango.EllipsizeMode.END))
        b.set_child(row)

        def go(_b):
            pop.popdown()
            cb()
        b.connect("clicked", go)
        box.append(b)

    def _window_popover(self, parent, wins):
        pop, box = self._popover(parent)
        for w in wins:
            self._item(box, pop, w.title or w.app_id or "Window", None,
                       lambda w=w: self.shell.toplevels.activate(w))
        return pop

    def _context_popover(self, parent, key, entry, wins):
        shell = self.shell
        pop, box = self._popover(parent)
        if entry is not None:
            self._item(box, pop, entry.name, None, lambda: shell.launch(entry))
            if entry.id in shell.cfg["taskbar_pinned"]:
                self._item(box, pop, "Unpin from taskbar", "view-pin-symbolic",
                           lambda: shell.update_cfg(taskbar_pinned=config.unpin(shell.cfg["taskbar_pinned"], entry.id)))
            else:
                self._item(box, pop, "Pin to taskbar", "view-pin-symbolic",
                           lambda: shell.update_cfg(taskbar_pinned=config.pin(shell.cfg["taskbar_pinned"], entry.id)))
        if wins:
            label = "Close window" if len(wins) == 1 else f"Close all {len(wins)} windows"
            self._item(box, pop, label, "window-close-symbolic",
                       lambda: [shell.toplevels.close(w) for w in wins])
        return pop

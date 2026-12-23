"""Quick settings, calendar and notification centre flyouts, and notification toasts."""
import time

from gi.repository import GLib, Gtk, Pango

from .base import Flyout, icon_image, layer_window, symbolic


class QuickSettings(Flyout):
    def __init__(self, shell):
        super().__init__(shell, "altura-quick-settings", Gtk.Align.END, Gtk.Align.END)
        self.card.set_spacing(14)
        self.card.set_size_request(380, -1)
        grid = Gtk.Grid(column_spacing=10, row_spacing=10, column_homogeneous=True)
        self.wifi = self._toggle("network-wireless-symbolic", "Wi-Fi", "")
        self.dark = self._toggle("weather-clear-night-symbolic", "Dark mode", "")
        self.tablet = self._toggle("input-tablet-symbolic", "Tablet mode", "")
        self.dnd = self._toggle("notifications-disabled-symbolic", "Do not disturb", "")
        grid.attach(self.wifi[0], 0, 0, 1, 1)
        grid.attach(self.dark[0], 1, 0, 1, 1)
        grid.attach(self.tablet[0], 0, 1, 1, 1)
        grid.attach(self.dnd[0], 1, 1, 1, 1)
        self.card.append(grid)
        self._guard = False
        for btn, _sub in (self.wifi, self.dark, self.tablet, self.dnd):
            btn.connect("toggled", lambda b: b.add_css_class("on") if b.get_active() else b.remove_css_class("on"))
        self.wifi[0].connect("toggled", lambda b: self._guard or shell.set_wifi(b.get_active()))
        self.dark[0].connect("toggled", lambda b: self._guard or shell.update_cfg(
            color_scheme="dark" if b.get_active() else "light"))
        self.tablet[0].connect("toggled", lambda b: self._guard or shell.update_cfg(
            tablet_mode="on" if b.get_active() else "off"))
        self.dnd[0].connect("toggled", lambda b: self._guard or shell.update_cfg(do_not_disturb=b.get_active()))

        self.vol_row, self.vol_scale, self.vol_icon = self._slider("audio-volume-medium-symbolic")
        self.vol_scale.connect("value-changed", lambda s: self._guard or shell.set_volume(s.get_value() / 100.0))
        mute = Gtk.GestureClick()
        mute.connect("released", lambda *_a: shell.toggle_mute())
        self.vol_icon.add_controller(mute)
        self.card.append(self.vol_row)
        self.bri_row, self.bri_scale, _ = self._slider("display-brightness-symbolic")
        self.bri_scale.connect("value-changed", lambda s: self._guard or shell.set_brightness(s.get_value()))
        self.card.append(self.bri_row)

        foot = Gtk.Box(spacing=8)
        self.bat_label = Gtk.Label(xalign=0, hexpand=True)
        self.bat_label.add_css_class("dim")
        foot.append(self.bat_label)
        sb = Gtk.Button(tooltip_text="All settings")
        sb.add_css_class("tray-button")
        sb.set_child(symbolic("emblem-system-symbolic", 18))
        sb.connect("clicked", lambda *_a: (self.hide(), shell.open_settings()))
        foot.append(sb)
        self.card.append(foot)

    def _toggle(self, icon, title, subtitle):
        b = Gtk.ToggleButton()
        b.add_css_class("qs-toggle")
        box = Gtk.Box(spacing=10)
        box.append(symbolic(icon, 18))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        texts.append(Gtk.Label(label=title, xalign=0))
        sub = Gtk.Label(label=subtitle, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=14)
        sub.add_css_class("dim")
        texts.append(sub)
        box.append(texts)
        b.set_child(box)
        return b, sub

    def _slider(self, icon):
        row = Gtk.Box(spacing=12)
        img = symbolic(icon, 18)
        row.append(img)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        scale.set_hexpand(True)
        scale.set_draw_value(False)
        row.append(scale)
        return row, scale, img

    def on_show(self):
        self.refresh()

    def refresh(self):
        s = self.shell
        st = s.status
        self._guard = True
        try:
            self.wifi[0].set_active(bool(st.get("wifi_on")))
            self.wifi[1].set_label(st.get("network_name") or ("On" if st.get("wifi_on") else "Off"))
            self.wifi[0].set_sensitive(st.get("wifi_available", True))
            self.dark[0].set_active(s.cfg["color_scheme"] == "dark")
            self.dark[1].set_label("On" if s.cfg["color_scheme"] == "dark" else "Off")
            self.tablet[0].set_active(s.tablet)
            self.tablet[1].set_label(("Auto: " if s.cfg["tablet_mode"] == "auto" else "") + ("On" if s.tablet else "Off"))
            self.dnd[0].set_active(s.cfg["do_not_disturb"])
            self.dnd[1].set_label("On" if s.cfg["do_not_disturb"] else "Off")
            vol = st.get("volume")
            self.vol_row.set_sensitive(vol is not None)
            if vol is not None:
                self.vol_scale.set_value(round(vol[0] * 100))
                self.vol_icon.set_from_icon_name(st.get("volume_icon", "audio-volume-medium-symbolic"))
            bri = st.get("brightness")
            self.bri_row.set_visible(bri is not None)
            if bri is not None:
                self.bri_scale.set_value(bri)
            bat = st.get("battery")
            self.bat_label.set_label(f"Battery {bat['capacity']}% ({bat['status'].lower()})" if bat and
                                     bat.get("capacity") is not None else "")
        finally:
            self._guard = False


class CalendarFlyout(Flyout):
    def __init__(self, shell):
        super().__init__(shell, "altura-calendar", Gtk.Align.END, Gtk.Align.END)
        self.card.set_spacing(8)
        self.card.set_size_request(340, -1)
        self.clock = Gtk.Label(xalign=0)
        self.clock.add_css_class("big-clock")
        self.date = Gtk.Label(xalign=0)
        self.date.add_css_class("dim")
        self.card.append(self.clock)
        self.card.append(self.date)
        self.cal = Gtk.Calendar()
        self.card.append(self.cal)

    def on_show(self):
        now = time.localtime()
        self.clock.set_label(time.strftime("%H:%M" if self.shell.cfg["clock_24h"] else "%I:%M %p", now))
        self.date.set_label(time.strftime("%A, %d %B %Y", now))
        self.cal.select_day(GLib.DateTime.new_now_local())


class NotificationCenter(Flyout):
    def __init__(self, shell):
        super().__init__(shell, "altura-notifications", Gtk.Align.END, Gtk.Align.END)
        self.card.set_spacing(10)
        self.card.set_size_request(380, 420)
        head = Gtk.Box()
        t = Gtk.Label(label="Notifications", xalign=0, hexpand=True)
        t.add_css_class("section-title")
        head.append(t)
        clear = Gtk.Button(label="Clear all")
        clear.add_css_class("pill-button")
        clear.connect("clicked", lambda *_a: shell.notif_server.dismiss_all())
        head.append(clear)
        self.card.append(head)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sc = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc.set_child(self.list)
        self.card.append(sc)
        self.empty = Gtk.Label(label="No new notifications", vexpand=True)
        self.empty.add_css_class("dim")
        self.card.append(self.empty)

    def rebuild(self):
        child = self.list.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.list.remove(child)
            child = nxt
        items = self.shell.notif_store.items
        for n in items:
            self.list.append(notification_card(self.shell, n))
        self.empty.set_visible(not items)

    def on_show(self):
        self.rebuild()


def notification_card(shell, n, toast=False):
    card = Gtk.Box(spacing=12)
    card.add_css_class("toast" if toast else "notif-card")
    card.append(icon_image(n.icon or "dialog-information", 32))
    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
    meta = Gtk.Label(label=f"{n.app_name or 'App'} · {time.strftime('%H:%M', time.localtime(n.time))}", xalign=0)
    meta.add_css_class("dim")
    texts.append(meta)
    summ = Gtk.Label(label=n.summary, xalign=0, wrap=True, max_width_chars=34)
    summ.add_css_class("section-title")
    texts.append(summ)
    if n.body:
        texts.append(Gtk.Label(label=n.body, xalign=0, wrap=True, max_width_chars=38, lines=4,
                               ellipsize=Pango.EllipsizeMode.END))
    acts = [a for a in n.actions if a[0] != "default"]
    if acts:
        row = Gtk.Box(spacing=6)
        for key, label in acts[:3]:
            b = Gtk.Button(label=label)
            b.add_css_class("pill-button")
            b.connect("clicked", lambda _b, k=key: (shell.notif_server.invoke_action(n.id, k),
                                                     shell.notif_server.dismiss(n.id)))
            row.append(b)
        texts.append(row)
    card.append(texts)
    close = Gtk.Button(valign=Gtk.Align.START)
    close.add_css_class("tray-button")
    close.set_child(symbolic("window-close-symbolic", 14))
    close.connect("clicked", lambda *_a: shell.notif_server.dismiss(n.id))
    card.append(close)
    click = Gtk.GestureClick()
    click.connect("released", lambda *_a: (shell.notif_server.invoke_action(n.id, "default"))
                  if any(a[0] == "default" for a in n.actions) else None)
    card.add_controller(click)
    return card


class Toasts:
    """Shows the newest notification for a few seconds in the top-right corner."""

    def __init__(self, shell):
        self.shell = shell
        self.win = layer_window(shell.app, "altura-toast", "overlay", ("top", "right"),
                                margins={"top": 12, "right": 12})
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.box.add_css_class("altura")
        self.box.set_size_request(380, -1)
        self.win.set_child(self.box)
        self._timer = None
        self.current = None

    def show(self, n):
        if self.shell.cfg["do_not_disturb"] and n.urgency < 2:
            return
        child = self.box.get_first_child()
        if child is not None:
            self.box.remove(child)
        self.box.append(notification_card(self.shell, n, toast=True))
        self.current = n.id
        self.win.set_visible(True)
        self.win.present()
        if self._timer:
            GLib.source_remove(self._timer)
        timeout = n.timeout_ms if n.timeout_ms and n.timeout_ms > 0 else 6000
        self._timer = None if n.urgency >= 2 and n.timeout_ms <= 0 else GLib.timeout_add(min(timeout, 15000), self.hide)

    def hide(self, nid=None):
        if nid is not None and nid != self.current:
            return False
        self.win.set_visible(False)
        self._timer = None
        self.current = None
        return False

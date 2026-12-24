"""Quick settings, calendar and notification centre flyouts, and notification toasts."""
import time

from gi.repository import GLib, Gtk, Pango

from .. import btctl, netctl
from .base import Flyout, icon_image, layer_window, symbolic
from .wifi_list import BluetoothList, WifiList, ensure_css


class QuickSettings(Flyout):
    """Quick settings: tiles (Wi-Fi and Bluetooth with an arrow that opens their device list inside the
    flyout, like a phone), volume, brightness, battery. Pages: 'main', 'wifi', 'bluetooth'."""

    def __init__(self, shell):
        super().__init__(shell, "altura-quick-settings", Gtk.Align.END, Gtk.Align.END)
        ensure_css()
        self.card.set_size_request(380, -1)
        self.pages = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT, vhomogeneous=False,
                               hhomogeneous=True, interpolate_size=True, transition_duration=180)
        self.card.append(self.pages)
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.pages.add_named(main, "main")

        grid = Gtk.Grid(column_spacing=10, row_spacing=10, column_homogeneous=True)
        wifi_tile, wifi_btn, wifi_sub, self.wifi_arrow = self._split_toggle(
            "network-wireless-symbolic", "Wi-Fi", "Show Wi-Fi networks", lambda: self.show_page("wifi"))
        bt_tile, bt_btn, bt_sub, self.bt_arrow = self._split_toggle(
            "bluetooth-active-symbolic", "Bluetooth", "Show Bluetooth devices", lambda: self.show_page("bluetooth"))
        self.wifi = (wifi_btn, wifi_sub)
        self.bt = (bt_btn, bt_sub)
        self.dark = self._toggle("weather-clear-night-symbolic", "Dark mode", "")
        self.tablet = self._toggle("input-tablet-symbolic", "Tablet mode", "")
        self.dnd = self._toggle("notifications-disabled-symbolic", "Do not disturb", "")
        grid.attach(wifi_tile, 0, 0, 1, 1)
        grid.attach(bt_tile, 1, 0, 1, 1)
        grid.attach(self.dark[0], 0, 1, 1, 1)
        grid.attach(self.tablet[0], 1, 1, 1, 1)
        grid.attach(self.dnd[0], 0, 2, 1, 1)
        main.append(grid)
        self._guard = False
        for btn, _sub in (self.wifi, self.bt, self.dark, self.tablet, self.dnd):
            btn.connect("toggled", self._paint_toggle)
        self.wifi[0].connect("toggled", lambda b: self._guard or self._set_wifi(b.get_active()))
        self.bt[0].connect("toggled", lambda b: self._guard or self.bt_list.set_powered(b.get_active()))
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
        main.append(self.vol_row)
        self.bri_row, self.bri_scale, _ = self._slider("display-brightness-symbolic")
        self.bri_scale.connect("value-changed", lambda s: self._guard or shell.set_brightness(s.get_value()))
        main.append(self.bri_row)

        foot = Gtk.Box(spacing=8)
        self.bat_label = Gtk.Label(xalign=0, hexpand=True)
        self.bat_label.add_css_class("dim")
        foot.append(self.bat_label)
        sb = Gtk.Button(tooltip_text="All settings")
        sb.add_css_class("tray-button")
        sb.set_child(symbolic("emblem-system-symbolic", 18))
        sb.connect("clicked", lambda *_a: (self.hide(), shell.open_settings()))
        foot.append(sb)
        main.append(foot)

        # Wi-Fi page
        self.wifi_list = WifiList(mode="flyout", on_status=self._wifi_status, max_height=330)
        self.wifi_switch, wifi_page = self._detail_page(
            "Wi-Fi", self.wifi_list, lambda on: self._set_wifi(on), self.wifi_list.rescan,
            "More Wi-Fi settings", "network", "Search again")
        self.pages.add_named(wifi_page, "wifi")
        # Bluetooth page
        self.bt_list = BluetoothList(mode="flyout", on_status=self._bt_status, max_height=330)
        self.bt_switch, bt_page = self._detail_page(
            "Bluetooth", self.bt_list, lambda on: self.bt_list.set_powered(on), self.bt_list.scan,
            "More Bluetooth settings", "bluetooth", "Search for devices")
        self.pages.add_named(bt_page, "bluetooth")
        self.pages.set_visible_child_name("main")

    @staticmethod
    def _paint_toggle(b):
        if b.get_active():
            b.add_css_class("on")
        else:
            b.remove_css_class("on")
        arrow = getattr(b, "arrow", None)
        if arrow is not None:
            if b.get_active():
                arrow.add_css_class("on")
            else:
                arrow.remove_css_class("on")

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

    def _split_toggle(self, icon, title, arrow_tip, on_arrow):
        """A toggle tile with an arrow button on its right that opens the device list."""
        b, sub = self._toggle(icon, title, "")
        b.set_hexpand(True)
        sub.set_max_width_chars(10)
        arrow = Gtk.Button(tooltip_text=arrow_tip)
        arrow.add_css_class("qs-toggle")
        arrow.add_css_class("qs-arrow")
        arrow.set_child(symbolic("go-next-symbolic", 14))
        arrow.connect("clicked", lambda *_a: on_arrow())
        b.arrow = arrow
        tile = Gtk.Box(spacing=2)
        tile.add_css_class("qs-split")
        tile.append(b)
        tile.append(arrow)
        return tile, b, sub, arrow

    def _slider(self, icon):
        row = Gtk.Box(spacing=12)
        img = symbolic(icon, 18)
        row.append(img)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        scale.set_hexpand(True)
        scale.set_draw_value(False)
        row.append(scale)
        return row, scale, img

    def _detail_page(self, title, lst, on_switch, on_search, more_label, settings_page, search_tip):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        head = Gtk.Box(spacing=6)
        back = Gtk.Button(tooltip_text="Back")
        back.add_css_class("tray-button")
        back.set_child(symbolic("go-previous-symbolic", 16))
        back.connect("clicked", lambda *_a: self.show_page("main"))
        head.append(back)
        t = Gtk.Label(label=title, xalign=0, hexpand=True)
        t.add_css_class("section-title")
        head.append(t)
        head.append(lst.spinner)
        search = Gtk.Button(tooltip_text=search_tip)
        search.add_css_class("tray-button")
        search.set_child(symbolic("view-refresh-symbolic", 16))
        search.connect("clicked", lambda *_a: on_search())
        head.append(search)
        sw = Gtk.Switch(valign=Gtk.Align.CENTER)
        sw.connect("notify::active", lambda s, _p: self._guard or on_switch(s.get_active()))
        head.append(sw)
        page.append(head)
        page.append(lst)
        more = Gtk.Button(label=more_label, halign=Gtk.Align.END)
        more.add_css_class("pill-button")
        more.connect("clicked", lambda *_a: (self.hide(), self.shell.open_settings(settings_page)))
        page.append(more)
        return sw, page

    def show_page(self, name):
        """'main', 'wifi' or 'bluetooth'. Shows the flyout if it is hidden."""
        if not self.visible:
            self.show()
        self.pages.set_visible_child_name(name)
        if name == "bluetooth" and self.bt_list.snap and btctl.bt_state(self.bt_list.snap) == "list":
            self.bt_list.scan()

    def _set_wifi(self, on):
        set_wifi = getattr(self.shell, "set_wifi", None)
        if set_wifi is not None:
            set_wifi(on)
            GLib.timeout_add(1500, lambda: (self.wifi_list.refresh(), False)[1])
        else:
            self.wifi_list.set_wifi(on)

    def _wifi_status(self, snap):
        state = netctl.wifi_state(snap)
        cur = snap.get("current")
        self._guard = True
        try:
            on = state == "list"
            self.wifi[0].set_active(on)
            self.wifi_switch.set_active(on)
            self.wifi_switch.set_sensitive(state in ("list", "off"))
            self.wifi[0].set_sensitive(state in ("list", "off"))
            self.wifi[1].set_label(cur["ssid"] if cur else {"list": "Not connected", "off": "Off",
                                                            "nohw": "No hardware", "hardblock": "Blocked",
                                                            "service": "Unavailable"}[state])
        finally:
            self._guard = False

    def _bt_status(self, snap):
        state = btctl.bt_state(snap)
        connected = [d for d in snap.get("devices") or [] if d["connected"]]
        self._guard = True
        try:
            self.bt[0].set_active(state == "list")
            self.bt_switch.set_active(state == "list")
            self.bt[0].set_sensitive(state in ("list", "off"))
            self.bt_switch.set_sensitive(state in ("list", "off"))
            self.bt[1].set_label(connected[0]["name"] if connected else {
                "list": "On", "off": "Off", "nohw": "Unavailable", "hardblock": "Blocked",
                "service": "Unavailable"}[state])
        finally:
            self._guard = False

    def on_show(self):
        self.pages.set_visible_child_name("main")
        self.refresh()
        self.wifi_list.refresh(periodic=True)
        self.bt_list.refresh()

    def on_hide(self):
        self.wifi_list.hide_panel()
        self.pages.set_visible_child_name("main")

    def refresh(self):
        s = self.shell
        st = s.status
        self._guard = True
        try:
            if self.wifi_list.snap is None:   # until the first Wi-Fi snapshot, use the shell's poll
                # (only a Wi-Fi connection's name: a wired connection must not look like Wi-Fi, and
                # "radio enabled" does not mean there is a Wi-Fi card)
                wifi_name = st.get("network_name") if st.get("network_kind") == "wifi" else ""
                self.wifi[0].set_active(bool(st.get("wifi_on")))
                self.wifi[1].set_label(wifi_name or ("Checking…" if st.get("wifi_on") else "Off"))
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

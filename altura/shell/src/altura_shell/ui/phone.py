"""Phone layout: status bar, quick sheet, home screen, navigation bar and app switcher.

Generic touch layout for small portrait screens (no device-specific code). Used when the layout resolves to
'phone' (layout.py). Sizes are logical pixels: status bar 32, navigation bar 48 (theme.PHONE_*).
"""
import time

from gi.repository import Gtk, Pango

from .. import desktopentries, layout, theme
from .base import Flyout, icon_image, layer_window, symbolic
from .flyouts import QuickSettings, notification_card
from .startmenu import StartMenu

HOME_COLUMNS = 4
SWITCHER_COLUMNS = 2
SWIPE_OPEN = 24  # logical pixels of downward drag on the status bar that open the quick sheet


class PhoneStatusBar:
    """Top bar: time on the left; network, volume and battery on the right; a tap or a swipe down opens
    the quick sheet. When the banner file (layout.read_banner) has text, a second line shows it.
    Offers the same methods as the desktop taskbar (ui.panel.Panel), so the shell's status polling works
    unchanged."""

    def __init__(self, shell, banner_file=None):
        self.shell = shell
        self.banner_file = banner_file
        self.height = theme.PHONE_STATUS_BAR
        self.win = layer_window(shell.app, "altura-statusbar", "top", ("top", "left", "right"), exclusive=True)
        self.win.connect("map", self._on_map)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.add_css_class("altura")
        bar = Gtk.CenterBox()
        bar.add_css_class("phone-statusbar")
        bar.set_size_request(-1, theme.PHONE_STATUS_BAR)
        self.time_label = Gtk.Label(xalign=0)
        bar.set_start_widget(self.time_label)
        right = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        self.badge = Gtk.Label(label="", visible=False)
        self.badge.add_css_class("badge")
        right.append(self.badge)
        self.net_icon = symbolic("network-offline-symbolic", 15)
        self.vol_icon = symbolic("audio-volume-medium-symbolic", 15)
        self.bat_box = Gtk.Box(spacing=3, visible=False)
        self.bat_icon = symbolic("battery-level-50-symbolic", 15)
        self.bat_label = Gtk.Label(label="")
        self.bat_box.append(self.bat_icon)
        self.bat_box.append(self.bat_label)
        right.append(self.net_icon)
        right.append(self.vol_icon)
        right.append(self.bat_box)
        bar.set_end_widget(right)
        root.append(bar)
        self.banner = Gtk.Label(xalign=0, wrap=True, visible=False, ellipsize=Pango.EllipsizeMode.END, lines=2)
        self.banner.add_css_class("phone-banner")
        root.append(self.banner)
        click = Gtk.GestureClick()
        click.connect("released", lambda *_a: shell.quick.toggle())
        root.add_controller(click)
        drag = Gtk.GestureDrag()
        drag.connect("drag-end", self._drag_end)
        root.add_controller(drag)
        self.win.set_child(root)
        self._ready_written = False
        self.update_clock()
        self.update_banner()

    # ---- lifecycle -----------------------------------------------------------------------------
    def present(self):
        self.win.present()

    def _on_map(self, *_a):
        if not self._ready_written:
            from gi.repository import GLib
            GLib.timeout_add(200, self._write_ready)

    def _write_ready(self):
        self._ready_written = True
        self.shell.on_panel_mapped()
        return False

    def _drag_end(self, _g, _dx, dy):
        if dy >= SWIPE_OPEN and not self.shell.quick.visible:
            self.shell.quick.show()

    # ---- the taskbar interface used by the shell -------------------------------------------------
    def set_tablet(self, _tablet):
        pass

    def update_glass(self):
        pass

    def rebuild_apps(self):
        pass

    def update_clock(self):
        now = time.localtime()
        if self.shell.cfg.get("clock_24h", True):
            self.time_label.set_label(time.strftime("%H:%M", now))
        else:
            self.time_label.set_label(time.strftime("%I:%M %p", now).lstrip("0"))

    def update_banner(self):
        text = layout.read_banner(self.banner_file)
        self.banner.set_label(text or "")
        self.banner.set_visible(bool(text))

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
        self.badge.set_visible(n > 0 and not dnd)
        self.badge.set_label(str(n) if n < 100 else "99+")


class PhoneQuickSheet(QuickSettings):
    """The quick settings pulled down from the status bar, full width, with the notification list below.
    Also serves as the shell's notification centre in the phone layout (rebuild())."""

    def __init__(self, shell):
        super().__init__(shell)
        self.card.add_css_class("phone-sheet")
        self.card.set_halign(Gtk.Align.FILL)
        self.card.set_valign(Gtk.Align.START)
        self.card.set_size_request(-1, -1)
        for side in ("top", "start", "end"):
            getattr(self.card, f"set_margin_{side}")(0)
        self.tablet[0].set_visible(False)  # the phone layout is always a touch layout
        head = Gtk.Box(spacing=8, margin_top=10)
        t = Gtk.Label(label="Notifications", xalign=0, hexpand=True)
        t.add_css_class("section-title")
        head.append(t)
        clear = Gtk.Button(label="Clear all")
        clear.add_css_class("pill-button")
        clear.connect("clicked", lambda *_a: shell.notif_server.dismiss_all())
        head.append(clear)
        self.card.append(head)
        self.notif_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                max_content_height=360)
        sc.set_child(self.notif_list)
        self.card.append(sc)
        self.notif_empty = Gtk.Label(label="No new notifications")
        self.notif_empty.add_css_class("dim")
        self.card.append(self.notif_empty)

    def rebuild(self):
        child = self.notif_list.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.notif_list.remove(child)
            child = nxt
        items = self.shell.notif_store.items
        for n in items:
            self.notif_list.append(notification_card(self.shell, n))
        self.notif_empty.set_visible(not items)

    def on_show(self):
        super().on_show()
        self.rebuild()


class PhoneHome:
    """The home screen: the Start menu in tablet mode with 4 columns on the background layer."""

    def __init__(self, shell, columns=HOME_COLUMNS):
        self.menu = StartMenu(shell, columns=columns, home=True)

    def present(self):
        self.menu.show()


class PhoneNavBar:
    """Bottom bar: Home (show the home screen, minimise app windows), Switcher, Keyboard."""

    def __init__(self, shell):
        self.shell = shell
        self.win = layer_window(shell.app, "altura-navbar", "top", ("bottom", "left", "right"), exclusive=True)
        box = Gtk.Box(homogeneous=True)
        box.add_css_class("altura")
        box.add_css_class("phone-navbar")
        box.set_size_request(-1, theme.PHONE_NAV_BAR)
        for icon, tip, cb in (("view-app-grid-symbolic", "Open apps", shell.toggle_switcher),
                              ("go-home-symbolic", "Home", shell.go_home),
                              ("input-keyboard-symbolic", "Keyboard", shell.toggle_osk)):
            b = Gtk.Button(tooltip_text=tip)
            b.add_css_class("nav-button")
            b.set_child(symbolic(icon, 22))
            b.connect("clicked", lambda _b, cb=cb: cb())
            box.append(b)
        self.win.set_child(box)

    def present(self):
        self.win.present()


class PhoneSwitcher(Flyout):
    """Full-screen list of open app windows (foreign-toplevel): tap a card to switch to it, the close
    button asks the app to close."""

    def __init__(self, shell):
        super().__init__(shell, "altura-switcher", Gtk.Align.FILL, Gtk.Align.FILL, dim=True)
        self.card.set_spacing(12)
        head = Gtk.Box(spacing=8)
        t = Gtk.Label(label="Open apps", xalign=0, hexpand=True)
        t.add_css_class("section-title")
        head.append(t)
        self.close_all = Gtk.Button(label="Close all")
        self.close_all.add_css_class("pill-button")
        self.close_all.connect("clicked", lambda *_a: self._close_all())
        head.append(self.close_all)
        self.card.append(head)
        self.grid = Gtk.Grid(column_homogeneous=True, row_spacing=10, column_spacing=10, valign=Gtk.Align.START)
        sc = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc.set_child(self.grid)
        self.card.append(sc)
        self.empty = Gtk.Label(label="No open apps", vexpand=True)
        self.empty.add_css_class("dim")
        self.card.append(self.empty)

    def items(self):
        shell = self.shell
        return layout.switcher_items(shell.toplevels.toplevels.values(),
                                     lambda app_id: desktopentries.find_for_app_id(shell.apps, app_id))

    def rebuild(self):
        child = self.grid.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.grid.remove(child)
            child = nxt
        items = self.items()
        for i, it in enumerate(items):
            self.grid.attach(self._card(it), i % SWITCHER_COLUMNS, i // SWITCHER_COLUMNS, 1, 1)
        self.empty.set_visible(not items)
        self.close_all.set_visible(bool(items))

    def _card(self, it):
        t = it["toplevel"]
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True)
        card.add_css_class("switcher-card")
        top = Gtk.Box(spacing=6)
        top.append(icon_image(it["icon"], 32))
        name = Gtk.Label(label=it["name"], xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        name.add_css_class("title")
        top.append(name)
        close = Gtk.Button(tooltip_text="Close", valign=Gtk.Align.START)
        close.add_css_class("tray-button")
        close.set_child(symbolic("window-close-symbolic", 14))
        close.connect("clicked", lambda *_a: self.shell.toplevels.close(t))
        top.append(close)
        card.append(top)
        title = Gtk.Label(label=it["title"], xalign=0, wrap=True, lines=3, ellipsize=Pango.EllipsizeMode.END,
                          vexpand=True, valign=Gtk.Align.START)
        title.add_css_class("dim")
        card.append(title)
        tap = Gtk.GestureClick()
        tap.connect("released", lambda *_a: self._activate(t))
        card.add_controller(tap)
        return card

    def _activate(self, t):
        self.hide()
        self.shell.toplevels.activate(t)

    def _close_all(self):
        for it in self.items():
            self.shell.toplevels.close(it["toplevel"])

    def on_show(self):
        self.rebuild()

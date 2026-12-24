"""Settings > Time & language: time zone, automatic time, 24-hour clock, language and keyboard layout."""
import time

from gi.repository import Adw, GLib, Gtk

from . import settings_common as c
from ..sysconf import read_text, timeloc

HELPER = "/usr/libexec/altura/altura-settings-helper"


class TimePage:
    def __init__(self, win):
        self.win = win
        self.zones = []
        self.page = c.page(self._time(), self._language())
        c.run(win, ["timedatectl", "show"], self._got_show, timeout=10)
        c.run(win, ["timedatectl", "list-timezones"], self._got_zones, timeout=20)
        GLib.timeout_add_seconds(1, self._tick)

    def _time(self):
        g = c.group("Date & time")
        self.now_row = c.row("Current date and time", "", "preferences-system-time-symbolic")
        g.add(self.now_row)
        self.ntp = c.switch_row("Set the time automatically", "From time servers on the internet", True, self._set_ntp)
        self.ntp.set_sensitive(False)
        g.add(self.ntp)
        self.tz_row = c.row("Time zone", "Loading...", "mark-location-symbolic")
        self.tz_btn = c.button("Change...", self._choose_zone)
        self.tz_btn.set_sensitive(False)
        self.tz_row.add_suffix(self.tz_btn)
        g.add(self.tz_row)
        g.add(c.switch_row("24-hour clock", "13:00 instead of 1:00 PM in the taskbar",
                           self.win.cfg.get("clock_24h", True), lambda on: self.win.save(clock_24h=on)))
        return g

    def _tick(self):
        if self.page.get_root() is None and self.now_row.get_subtitle():
            return False
        fmt = "%A %d %B %Y, %H:%M:%S" if self.win.cfg.get("clock_24h", True) else "%A %d %B %Y, %I:%M:%S %p"
        c.set_subtitle(self.now_row, time.strftime(fmt))
        return True

    def _got_show(self, r):
        info = timeloc.parse_show(r.out) if r.ok else {}
        if not info:
            c.set_subtitle(self.tz_row, "timedatectl is not available")
            return
        c.set_subtitle(self.tz_row, timeloc.tz_label(info.get("Timezone", "UTC")))
        self._ntp_guard = True
        self.ntp.set_active(info.get("NTP") == "yes")
        self._ntp_guard = False
        self.ntp.set_sensitive(info.get("CanNTP", "yes") == "yes")
        sync = info.get("NTPSynchronized") == "yes"
        self.ntp.set_subtitle("From time servers on the internet" + (" (synchronised)" if sync else ""))

    def _got_zones(self, r):
        self.zones = timeloc.parse_timezones(r.out) if r.ok else []
        self.tz_btn.set_sensitive(bool(self.zones))

    def _set_ntp(self, on):
        if getattr(self, "_ntp_guard", False):
            return
        c.run(self.win, timeloc.ntp_argv(on), lambda r: self.win.toast(
            ("Automatic time on" if on else "Automatic time off") if r.ok else f"Not changed: {c.error_text(r)}"),
            timeout=120)

    def _choose_zone(self):
        def chosen(zone):
            try:
                argv = timeloc.timezone_argv(zone, self.zones)
            except ValueError as exc:
                self.win.toast(str(exc))
                return
            c.run(self.win, argv, lambda r: (self.win.toast(f"Time zone: {timeloc.tz_label(zone)}") if r.ok
                                             else self.win.toast(f"Not changed: {c.error_text(r)}"),
                                             c.run(self.win, ["timedatectl", "show"], self._got_show)), timeout=120)
        list_dialog(self.win, "Time zone", "Search for a city or region",
                    [(timeloc.tz_label(z), z) for z in self.zones], chosen,
                    filter_fn=lambda q, items: [(timeloc.tz_label(z), z)
                                                for z in timeloc.filter_timezones([i[1] for i in items], q, 2000)])

    def _language(self):
        g = c.group("Language & region", "Changes apply at the next sign-in. Needs the administrator password.")
        cur = ""
        for line in read_text("/etc/default/locale").splitlines():
            if line.startswith("LANG="):
                cur = line.split("=", 1)[1].strip().strip('"')
        self.lang_row = c.row("Language", timeloc.locale_label(cur) + f" ({cur})" if cur else "Not set",
                              "preferences-desktop-locale-symbolic")
        self.lang_row.add_suffix(c.button("Change...", self._choose_locale))
        g.add(self.lang_row)
        g.add(c.button_row("Keyboard layout", "Set in Devices > Keyboard", "Open",
                           lambda: self.win.show_page("devices"), "input-keyboard-symbolic"))
        return g

    def _choose_locale(self):
        def work():
            r = self.win.runner.run(["locale", "-a"], timeout=20)
            return timeloc.utf8_locales(available=r.out.split() if r.ok else [])

        def got(names):
            if isinstance(names, Exception) or not names:
                self.win.toast("No languages found (/usr/share/i18n/SUPPORTED is missing)")
                return

            def chosen(name):
                c.run(self.win, ["pkexec", HELPER, "set-locale", name],
                      lambda r: (c.set_subtitle(self.lang_row, f"{timeloc.locale_label(name)} ({name}) - from the "
                                                "next sign-in"), self.win.toast("Language saved")) if r.ok
                      else self.win.toast(f"Not changed: {c.error_text(r)}"), timeout=600)
            list_dialog(self.win, "Language", "Search languages",
                        [(f"{timeloc.locale_label(n)} - {n}", n) for n in names], chosen)
        c.in_thread(work, got)


def list_dialog(win, title, placeholder, items, on_choose, filter_fn=None):
    """Searchable list in a small window. items: [(label, value)]."""
    dlg = Adw.Window(transient_for=win, modal=True, default_width=460, default_height=560, title=title)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    tv = Adw.ToolbarView(content=box)
    tv.add_top_bar(Adw.HeaderBar())
    entry = Gtk.SearchEntry(placeholder_text=placeholder, margin_start=12, margin_end=12, margin_top=6,
                            margin_bottom=6)
    lb = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
    lb.add_css_class("navigation-sidebar")

    def fill(q=""):
        child = lb.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            lb.remove(child)
            child = nxt
        shown = filter_fn(q, items) if (filter_fn and q) else [i for i in items if q.lower() in i[0].lower()]
        for label, value in shown[:600]:
            row = Gtk.ListBoxRow()
            row.value = value
            row.set_child(Gtk.Label(label=label, xalign=0, margin_start=8, margin_top=6, margin_bottom=6))
            lb.append(row)
    fill()
    entry.connect("search-changed", lambda e: fill(e.get_text()))
    box.append(entry)
    box.append(Gtk.ScrolledWindow(vexpand=True, child=lb))
    use = Gtk.Button(label="Choose", margin_start=12, margin_end=12, margin_top=6, margin_bottom=12)
    use.add_css_class("suggested-action")
    use.add_css_class("pill")
    box.append(use)
    dlg.set_content(tv)

    def go(*_a):
        row = lb.get_selected_row()
        if row is not None:
            dlg.close()
            on_choose(row.value)
    use.connect("clicked", go)
    lb.connect("row-activated", go)
    dlg.present()
    return dlg


def build_page(win):
    return TimePage(win).page

"""Install Altura OS: the GTK 4 + libadwaita window (runs as the live user).

The pages only show things and collect choices; all decisions are in logic.py / lists.py and
the disk work is done by the root helper:

    pkexec /usr/libexec/altura/altura-install-helper --probe
    pkexec /usr/libexec/altura/altura-install-helper --install PLANFILE   (JSON progress lines)

Works with libadwaita 1.5 and 1.7 (newer widgets are looked up with getattr).
Environment (development and screenshots only):
    ALTURA_INSTALLER_FAKE=1|error|hold   sample disks + fake helper (nothing is changed)
    ALTURA_INSTALLER_PAGE=<page>         start on a page with sample answers (fake mode only)
    ALTURA_INSTALLER_MODE / _DISK        preselect the install type / disk (fake mode only)
    ALTURA_INSTALL_HELPER=<path>         another helper program
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Graphene", "1.0")
gi.require_version("Gsk", "4.0")
from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gsk, Gtk  # noqa: E402

from .. import plan as planmod  # noqa: E402
from . import fake, lists, logic, style, sysinfo  # noqa: E402

APP_ID = "org.altura.Installer"
HELPER = "/usr/libexec/altura/altura-install-helper"
PAGES = ("welcome", "keyboard", "timezone", "disk", "user", "summary", "progress", "done")
TITLES = {"welcome": "Welcome", "keyboard": "Keyboard", "timezone": "Time zone", "disk": "Disk",
          "user": "Your account", "summary": "Summary", "progress": "Installing", "done": "Finished"}
SLIDES = (
    ("Glass, everywhere", "Experience UI puts translucent panels, rounded cards and your accent colour "
     "on the taskbar, Start menu, quick settings and every Altura app."),
    ("Your apps, your way", "Pin apps to the taskbar, search with one key and switch between windows "
     "with Alt+Tab. Windows apps can run through Wine, Android apps through Waydroid."),
    ("Made for touch too", "Tablet mode makes every target bigger and shows the on-screen keyboard when "
     "you tap a text field."),
    ("Private by default", "Altura OS has no account sign-in, no ads and no tracking. Your files stay on "
     "this computer."),
    ("Every system in the boot menu", "When the computer starts, the boot menu shows Altura OS and any "
     "other system on this PC for 5 seconds, so you can always choose."),
)


def fake_mode():
    return fake.mode()


def helper_argv(*args):
    if fake_mode():
        return [sys.executable, "-m", "altura_installer.ui.fake", *args]
    helper = os.environ.get("ALTURA_INSTALL_HELPER", HELPER)
    return ["pkexec", helper, *args]


def label(text="", css=(), wrap=True, xalign=0.0, selectable=False, markup=False, hexpand=False):
    lab = Gtk.Label(xalign=xalign, hexpand=hexpand)
    if markup:
        lab.set_markup(text)
    else:
        lab.set_text(text)
    lab.set_wrap(wrap)
    if wrap:
        lab.set_wrap_mode(2)  # Pango.WrapMode.WORD_CHAR
    lab.set_selectable(selectable)
    for c in css:
        lab.add_css_class(c)
    return lab


def card(*children, css=(), spacing=10):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    box.add_css_class("glass-card")
    for c in css:
        box.add_css_class(c)
    for ch in children:
        box.append(ch)
    return box


def make_spinner():
    cls = getattr(Adw, "Spinner", None)  # libadwaita 1.6+
    if cls is not None:
        sp = cls()
    else:
        sp = Gtk.Spinner()
        sp.start()
    sp.set_size_request(32, 32)
    return sp


def rgba(spec):
    c = Gdk.RGBA()
    c.parse(spec)
    return c


def esc(text):
    return GLib.markup_escape_text(str(text))


class DiskBar(Gtk.Widget):
    """Proportional bar of a disk's partitions and free space (drawn with GtkSnapshot, no cairo)."""

    __gtype_name__ = "AlturaDiskBar"

    def __init__(self, segments, height=30):
        super().__init__()
        self.segments = segments
        self.colours = []
        self.bar_height = height
        self.set_hexpand(True)

    def set_colours(self, colours):
        self.colours = colours
        self.queue_draw()

    def do_measure(self, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            return 120, 600, -1, -1
        return self.bar_height, self.bar_height, -1, -1

    def do_snapshot(self, snap):
        w, h = self.get_width(), self.get_height()
        if w <= 0 or h <= 0:
            return
        outer = Gsk.RoundedRect()
        outer.init_from_rect(Graphene.Rect().init(0, 0, w, h), h / 2.6)
        snap.push_rounded_clip(outer)
        gap = 2.0
        for i, seg in enumerate(self.segments):
            x = seg["x"] * w
            sw = max(1.0, seg["width"] * w - (gap if i < len(self.segments) - 1 else 0))
            col = self.colours[i] if i < len(self.colours) else "rgba(255,255,255,0.2)"
            snap.append_color(rgba(col), Graphene.Rect().init(x, 0, sw, h))
        snap.pop()


class InstallerWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Install Altura OS", default_width=1180, default_height=760,
                         width_request=360, height_request=480)
        self.add_css_class("altura-installer")
        self.set_icon_name("altura")
        self.app = app
        self.probe = None
        self.probe_error = None
        self.probe_running = False
        self.proc = None
        self.installing = False
        self.cancel_requested = False
        self.answered = None     # None until the helper's confirm question was answered: "go" / "cancel"
        self.parser = None
        self.log_lines = []
        self.error_log_path = logic.DEFAULT_LOG
        self.page_index = 0
        self.state = {"locale": None, "layout": None, "variant": "", "timezone": None, "disk": None,
                      "mode": None, "partition": None, "free_region_start_bytes": None, "full_name": "",
                      "username": "", "password": "", "password2": "", "hostname": "altura-pc",
                      "autologin": False, "swap": "file"}
        self.username_edited = False
        self.checks = []
        self.plan_problems = []
        self.hostname_edited = False

        self.toasts = Adw.ToastOverlay()
        tv = Adw.ToolbarView()
        self.toasts.set_child(tv)
        self.set_content(self.toasts)

        header = Adw.HeaderBar()
        self.header_title = Adw.WindowTitle(title="Install Altura OS", subtitle="")
        header.set_title_widget(self.header_title)
        tv.add_top_bar(header)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT, transition_duration=220,
                               vexpand=True, hexpand=True)
        tv.set_content(self.stack)

        bottom = Gtk.Box(spacing=12)
        bottom.add_css_class("nav-bar")
        self.back_btn = Gtk.Button(label="Back")
        self.back_btn.add_css_class("nav")
        self.back_btn.set_tooltip_text("Previous step (Alt+Left)")
        self.back_btn.connect("clicked", lambda *_: self.go(-1))
        self.cancel_btn = Gtk.Button(label="Cancel")
        self.cancel_btn.add_css_class("nav")
        self.cancel_btn.connect("clicked", self.on_cancel_install)
        self.dots = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, hexpand=True)
        self.dot_widgets = []
        for _ in PAGES[:6]:
            d = Gtk.Box()
            d.add_css_class("step-dot")
            self.dots.append(d)
            self.dot_widgets.append(d)
        self.step_label = label("", css=("dim",), wrap=False, xalign=0.5)
        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        mid.append(self.dots)
        mid.append(self.step_label)
        self.next_btn = Gtk.Button(label="Next")
        self.next_btn.add_css_class("nav")
        self.next_btn.add_css_class("suggested-action")
        self.next_btn.set_tooltip_text("Next step (Alt+Right)")
        self.next_btn.connect("clicked", lambda *_: self.on_next())
        bottom.append(self.back_btn)
        bottom.append(self.cancel_btn)
        bottom.append(mid)
        bottom.append(self.next_btn)
        self.bottom = bottom
        tv.add_bottom_bar(bottom)

        self.pages = {}
        for name in PAGES:
            builder = getattr(self, f"build_{name}")
            widget = builder()
            self.pages[name] = widget
            self.stack.add_named(widget, name)

        sc = Gtk.ShortcutController()
        sc.set_scope(Gtk.ShortcutScope.GLOBAL)
        sc.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string("<Alt>Left"),
                                         Gtk.CallbackAction.new(lambda *_: self._shortcut(-1))))
        sc.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string("<Alt>Right"),
                                         Gtk.CallbackAction.new(lambda *_: self._shortcut(1))))
        self.add_controller(sc)
        self.connect("close-request", self.on_close_request)
        self.show_page(0)

    # ---- page scaffolding ----------------------------------------------------------------------
    def page_shell(self, title, subtitle, icon=None, clamp=860):
        outer = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        cl = Adw.Clamp(maximum_size=clamp, tightening_threshold=clamp - 120)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_top=8, margin_bottom=24,
                      margin_start=20, margin_end=20)
        head = Gtk.Box(spacing=16)
        if icon:
            img = Gtk.Image.new_from_icon_name(icon)
            img.set_pixel_size(40)
            img.set_valign(Gtk.Align.CENTER)
            head.append(img)
        tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        tbox.append(label(title, css=("page-title",)))
        if subtitle:
            tbox.append(label(subtitle, css=("page-subtitle",)))
        head.append(tbox)
        box.append(head)
        cl.set_child(box)
        outer.set_child(cl)
        return outer, box

    def picker(self, height=260):
        """A searchable list in a card: returns (card, search_entry, listbox)."""
        search = Gtk.SearchEntry(placeholder_text="Search")
        lb = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        lb.add_css_class("picker")
        sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, min_content_height=height,
                                max_content_height=height, vexpand=True)
        sw.set_child(lb)
        search.connect("search-changed", lambda *_: lb.invalidate_filter())
        search.set_key_capture_widget(None)
        c = card(search, sw)
        return c, search, lb, sw

    @staticmethod
    def text_row(title, subtitle="", data=None):
        row = Gtk.ListBoxRow()
        b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=4, margin_bottom=4)
        b.append(label(title, wrap=False))
        if subtitle:
            b.append(label(subtitle, css=("dim", "caption"), wrap=False))
        row.set_child(b)
        row.data = data
        return row

    # ---- 1 Welcome -----------------------------------------------------------------------------
    def build_welcome(self):
        outer, box = self.page_shell("Install Altura OS",
                                     "Put Altura OS on this computer's disk. It takes about 10 to 20 minutes.")
        hero = Gtk.Box(spacing=18)
        mark = style.mark_path()
        if mark:
            img = Gtk.Image.new_from_file(mark)
        else:
            img = Gtk.Image.new_from_icon_name("altura")
        img.set_pixel_size(84)
        img.set_valign(Gtk.Align.START)
        hero.append(img)
        tb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True)
        tb.append(label("Want to look around first?", css=("section-title",)))
        tb.append(label(hexpand=True, text="You can keep trying Altura OS from this USB stick: close this window and use it as "
                        "long as you like. Nothing on the computer is changed until you press Install on "
                        "the last step.", css=("dim",)))
        hero.append(tb)
        box.append(card(hero, css=("note",)))

        box.append(label("Before you start", css=("section-title",)))
        self.checks_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.checks_box.add_css_class("boxed-list")
        box.append(self.checks_box)
        self.refresh_checks()
        box.append(label("Language", css=("section-title",)))
        self.locales = lists.locale_list()
        c, self.locale_search, self.locale_list, _sw = self.picker(200)
        self.locale_search.set_placeholder_text("Search languages")
        default = lists.default_locale(available=[x[0] for x in self.locales])
        sel = None
        for code, native, english in self.locales:
            sub = english if native != english else ""
            row = self.text_row(native, f"{sub}  \u00b7  {code}" if sub else code, data=(code, native, english))
            self.locale_list.append(row)
            if code == default:
                sel = row
        self.locale_list.set_filter_func(
            lambda row: lists.match(self.locale_search.get_text(), *row.data))
        self.locale_list.connect("row-selected", self.on_locale_selected)
        box.append(c)
        if sel:
            self.locale_list.select_row(sel)
            GLib.timeout_add(150, self._scroll_to_row, self.locale_list, sel)

        return outer

    def refresh_checks(self):
        live = sysinfo.live_device()
        largest = sysinfo.largest_disk_bytes(exclude=live)
        if fake_mode():
            largest = max(logic.usable_disks(fake.fake_probe()), key=lambda d: d["size_bytes"])["size_bytes"]
        ram, battery, secure = sysinfo.ram_bytes(), sysinfo.on_battery(), sysinfo.secure_boot_enabled()
        if fake_mode():  # screenshot knob: ALTURA_INSTALLER_FAKE_CHECKS=battery,secureboot,lowram
            extra = os.environ.get("ALTURA_INSTALLER_FAKE_CHECKS", "").split(",")
            battery = True if "battery" in extra else battery
            secure = True if "secureboot" in extra else secure
            ram = 2 * 1024 ** 3 if "lowram" in extra else ram
        self.checks = logic.check_requirements(largest, ram, battery, secure)
        child = self.checks_box.get_first_child()
        while child:
            nxt = child.get_next_sibling()
            self.checks_box.remove(child)
            child = nxt
        icons = {"ok": ("emblem-ok-symbolic", "ok-icon"), "warn": ("dialog-warning-symbolic", "warn-icon"),
                 "error": ("dialog-error-symbolic", "error-icon"), "info": ("dialog-information-symbolic", "info-icon")}
        for _key, status, title, text in self.checks:
            row = Adw.ActionRow(title=title, subtitle=text)
            row.set_subtitle_lines(0)
            name, cls = icons[status]
            img = Gtk.Image.new_from_icon_name(name)
            img.add_css_class(cls)
            img.set_pixel_size(20)
            row.add_prefix(img)
            self.checks_box.append(row)

    def on_locale_selected(self, _lb, row):
        if row is None:
            return
        self.state["locale"] = row.data[0]
        self.update_nav()

    @staticmethod
    def _scroll_to_row(lb, row, tries=[0]):  # noqa: B006 - retry counter shared on purpose
        """Scroll the list's own scroller (not the page) so that the selected row is visible."""
        sw = lb.get_ancestor(Gtk.ScrolledWindow)
        if sw is None:
            return False
        if row.get_height() <= 0:  # not allocated yet (page still sliding in): try again a few times
            tries[0] += 1
            return tries[0] % 20 != 0
        ok, pt = row.compute_point(lb, Graphene.Point().init(0, 0))
        if ok:
            adj = sw.get_vadjustment()
            adj.set_value(max(0.0, pt.y - (adj.get_page_size() - row.get_height()) / 2))
        return False

    # ---- 2 Keyboard ----------------------------------------------------------------------------
    def build_keyboard(self):
        outer, box = self.page_shell("Keyboard layout", "Choose the layout printed on your keyboard.",
                                     icon="input-keyboard-symbolic")
        self.layouts, self.variants = lists.keyboard_lists()
        cols = Gtk.Box(spacing=14, homogeneous=True)
        lc, self.layout_search, self.layout_list, _ = self.picker(300)
        self.layout_search.set_placeholder_text("Search layouts")
        for name, desc in self.layouts:
            self.layout_list.append(self.text_row(desc, name, data=(name, desc)))
        self.layout_list.set_filter_func(lambda row: lists.match(self.layout_search.get_text(), *row.data))
        self.layout_list.connect("row-selected", self.on_layout_selected)
        cols.append(lc)
        vc, self.variant_search, self.variant_list, _ = self.picker(300)
        self.variant_search.set_placeholder_text("Search variants")
        self.variant_list.set_filter_func(lambda row: lists.match(self.variant_search.get_text(), *row.data))
        self.variant_list.connect("row-selected", self.on_variant_selected)
        cols.append(vc)
        box.append(cols)
        self.test_entry = Gtk.Entry(placeholder_text="Type here to test your keyboard")
        self.test_entry.add_css_class("test-entry")
        box.append(card(label("Test", css=("section-title",)), self.test_entry,
                        label("The test field uses the layout of this live session. The layout you choose "
                              "above is used by the installed system and its login screen.",
                              css=("dim", "caption"))))
        return outer

    def select_default_layout(self):
        want = self.state["layout"] or lists.default_layout(self.state["locale"] or "en_US.UTF-8", self.layouts)
        row = self.layout_list.get_first_child()
        while row:
            if getattr(row, "data", None) and row.data[0] == want:
                self.layout_list.select_row(row)
                GLib.timeout_add(150, self._scroll_to_row, self.layout_list, row)
                break
            row = row.get_next_sibling()

    def on_layout_selected(self, _lb, row):
        if row is None:
            return
        layout = row.data[0]
        changed = layout != self.state["layout"]
        self.state["layout"] = layout
        if changed:
            self.state["variant"] = ""
        self._clear(self.variant_list)
        default = self.text_row(f"{row.data[1]} (default)", "no variant", data=("", row.data[1]))
        self.variant_list.append(default)
        sel = default
        for name, desc in self.variants.get(layout, []):
            r = self.text_row(desc, name, data=(name, desc))
            self.variant_list.append(r)
            if name == self.state["variant"]:
                sel = r
        self.variant_list.select_row(sel)
        self.update_nav()

    def on_variant_selected(self, _lb, row):
        if row is None:
            return
        self.state["variant"] = row.data[0]

    # ---- 3 Time zone ---------------------------------------------------------------------------
    def build_timezone(self):
        outer, box = self.page_shell("Time zone", "Choose the city nearest to you that has your time.",
                                     icon="preferences-system-time-symbolic")
        self.zones = lists.timezone_list()
        self.tz_preview = label("", css=("section-title",))
        self.tz_preview_sub = label("", css=("dim",))
        box.append(card(self.tz_preview, self.tz_preview_sub))
        c, self.tz_search, self.tz_list, _ = self.picker(330)
        self.tz_search.set_placeholder_text("Search cities, e.g. Dhaka")
        for region, city, tz in self.zones:
            self.tz_list.append(self.text_row(city, tz, data=(region, city, tz)))
        self.tz_list.set_filter_func(lambda row: lists.match(self.tz_search.get_text(), *row.data))
        self.tz_list.set_header_func(self._tz_header)
        self.tz_list.connect("row-selected", self.on_tz_selected)
        box.append(c)
        GLib.timeout_add_seconds(20, self._tick_tz)
        return outer

    @staticmethod
    def _tz_header(row, before):
        if before is None or before.data[0] != row.data[0]:
            row.set_header(label(row.data[0].replace("_", " "), css=("region-header",)))
        else:
            row.set_header(None)

    def select_default_timezone(self):
        if self.state["timezone"]:
            want = self.state["timezone"]
        else:
            out = None
            if shutil.which("timedatectl") and not fake_mode():
                try:
                    out = subprocess.run(["timedatectl", "show", "-p", "Timezone", "--value"], capture_output=True,
                                         text=True, timeout=3).stdout
                except (OSError, subprocess.SubprocessError):
                    out = None
            current = lists.current_timezone(out)
            want = lists.guess_timezone(current, self.state["locale"], self.zones)
        row = self.tz_list.get_first_child()
        while row:
            if getattr(row, "data", None) and row.data[2] == want:
                self.tz_list.select_row(row)
                GLib.timeout_add(150, self._scroll_to_row, self.tz_list, row)
                break
            row = row.get_next_sibling()

    def on_tz_selected(self, _lb, row):
        if row is None:
            return
        self.state["timezone"] = row.data[2]
        self._tick_tz()
        self.update_nav()

    def _tick_tz(self):
        tz = self.state.get("timezone")
        if tz:
            self.tz_preview.set_text(f"{tz.replace('_', ' ')}")
            prev = lists.local_time_preview(tz)
            self.tz_preview_sub.set_text(f"Local time there: {prev}" if prev else "")
        return True

    # ---- 4 Disk --------------------------------------------------------------------------------
    def build_disk(self):
        outer, box = self.page_shell("Where should Altura OS go?",
                                     "Choose a disk, then how to use it. The USB stick you started from is "
                                     "not listed.", icon="drive-harddisk-symbolic")
        self.disk_area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.append(self.disk_area)
        return outer

    def start_probe(self):
        if self.probe_running:
            return
        self.probe_running = True
        self.probe_error = None
        self._clear(self.disk_area)
        sp = make_spinner()
        sp.set_halign(Gtk.Align.CENTER)
        b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=30, margin_bottom=30)
        b.append(sp)
        b.append(label("Looking at the disks\u2026", xalign=0.5, css=("dim",)))
        self.disk_area.append(card(b))
        self.update_nav()
        try:
            proc = Gio.Subprocess.new(helper_argv("--probe"),
                                      Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
        except GLib.Error as e:
            self._probe_done(None, f"Cannot start the disk check: {e.message}")
            return

        def done(p, res):
            try:
                _ok, out, err = p.communicate_utf8_finish(res)
            except GLib.Error as e:
                self._probe_done(None, e.message)
                return
            status = p.get_exit_status() if p.get_if_exited() else 1
            if status != 0:
                msg = logic.exit_message(status) if status in (126, 127) else ""
                self._probe_done(None, (msg + "\n" + (err or "").strip()).strip()
                                 or f"The disk check failed (exit status {status}).")
                return
            try:
                self._probe_done(logic.parse_probe_output(out), None)
            except ValueError as e:
                self._probe_done(None, f"{e}.\n{(err or '').strip()}".strip())
        proc.communicate_utf8_async(None, None, done)

    def _probe_done(self, probe, error):
        self.probe_running = False
        self.probe = probe
        self.probe_error = error
        self.render_disks()
        self.update_nav()

    @staticmethod
    def _clear(box):
        child = box.get_first_child()
        while child:
            nxt = child.get_next_sibling()
            box.remove(child)
            child = nxt

    def render_disks(self):
        self._clear(self.disk_area)
        if self.probe_error or self.probe is None:
            retry = Gtk.Button(label="Try again", halign=Gtk.Align.START)
            retry.add_css_class("pill")
            retry.connect("clicked", lambda *_: self.start_probe())
            self.disk_area.append(card(label("The disks could not be read", css=("section-title",)),
                                       label(self.probe_error or "Unknown error", css=("dim",), selectable=True),
                                       retry, css=("danger",)))
            return
        disks = logic.usable_disks(self.probe)
        minimum = logic.min_bytes(self.probe)
        if not disks:
            self.disk_area.append(card(label("No disk found", css=("section-title",)),
                                       label("No disk other than the USB stick was found. Connect a disk and "
                                             "press Refresh.", css=("dim",))))
        if self.state["disk"] not in [d["path"] for d in disks]:
            big = [d for d in disks if int(d.get("size_bytes") or 0) >= minimum]
            self.state["disk"] = big[0]["path"] if big else None
            self.state["mode"] = None
        group = None
        self.disk_bars = {}
        for d in disks:
            rb = Gtk.CheckButton()
            if group:
                rb.set_group(group)
            else:
                group = rb
            title = Gtk.Box(spacing=10)
            title.append(rb)
            tl = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
            tl.append(label(logic.disk_title(d), css=("option-title",)))
            kind = "removable disk" if d.get("removable") else "internal disk"
            pt = {"gpt": "GPT", "msdos": "MBR"}.get(d.get("partition_table"), "no partition table")
            tl.append(label(f"{logic.human_size(d.get('size_bytes'))}, {kind}, {pt}", css=("dim",)))
            title.append(tl)
            segs = logic.disk_segments(d)
            bar = DiskBar(segs)
            legend = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=14, row_spacing=4,
                                 max_children_per_line=3, min_children_per_line=1, homogeneous=False)
            items = []
            for seg in segs:
                item = Gtk.Box(spacing=6)
                dot = Gtk.Box(valign=Gtk.Align.CENTER)
                dot.add_css_class("legend-dot")
                item.append(dot)
                lab = label("", css=("caption",), wrap=True)
                item.append(lab)
                legend.append(item)
                items.append((dot, lab))
            self.disk_bars[d["path"]] = (bar, segs, items)
            c = card(title, bar, legend)
            c.disk_path = d["path"]
            small = int(d.get("size_bytes") or 0) < minimum
            if small:
                rb.set_sensitive(False)
                c.append(label(f"Too small: Altura OS needs {logic.gib_text(minimum)}.", css=("warn-text",)))
            rb.set_active(d["path"] == self.state["disk"])
            rb.connect("toggled", self.on_disk_toggled, d["path"])
            click = Gtk.GestureClick()
            click.connect("released", lambda *_a, b=rb: b.set_active(True) if b.get_sensitive() else None)
            c.add_controller(click)
            if d["path"] == self.state["disk"]:
                c.add_css_class("selected")
            self.disk_area.append(c)
        refresh = Gtk.Button(label="Refresh", halign=Gtk.Align.START)
        refresh.add_css_class("pill")
        refresh.set_tooltip_text("Look at the disks again (for example after connecting one)")
        refresh.connect("clicked", lambda *_: self.start_probe())
        self.options_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.disk_area.append(self.options_box)
        self.disk_area.append(refresh)
        self.render_options()

    def _segment_colours(self, disk, segs):
        mode = self.state["mode"] if self.state["disk"] == disk["path"] else None
        roles = logic.segment_roles(disk, segs, mode, self.state["partition"])
        others = style.SEGMENT_COLOURS["other"]
        out = []
        for role in roles:
            if role.startswith("other"):
                out.append(others[int(role[5:] or 0) % len(others)])
            else:
                out.append(style.SEGMENT_COLOURS[role])
        return out, roles

    _paint_providers = {}

    def _paint(self, widget, colour):
        key = "c" + "".join(ch for ch in colour if ch.isalnum())
        if key not in self._paint_providers:
            prov = Gtk.CssProvider()
            text = f".{key} {{ background-color: {colour}; }}"
            try:
                prov.load_from_string(text)
            except AttributeError:  # GTK < 4.12
                prov.load_from_data(text.encode())
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
            self._paint_providers[key] = prov
        widget.add_css_class(key)
        return key

    def refresh_bar_colours(self):
        for path, (bar, segs, items) in getattr(self, "disk_bars", {}).items():
            disk = logic.find_disk(self.probe, path)
            if not disk:
                continue
            colours, roles = self._segment_colours(disk, segs)
            bar.set_colours(colours)
            for (dot, lab), seg, col, role in zip(items, segs, colours, roles):
                for c in getattr(dot, "paint_classes", []):
                    dot.remove_css_class(c)
                dot.paint_classes = [self._paint(dot, col)]
                lab.set_text(logic.legend_text(seg, role))

    def on_disk_toggled(self, btn, path):
        if not btn.get_active():
            return
        if self.state["disk"] != path:
            self.state["disk"] = path
            self.state["mode"] = None
            self.state["partition"] = None
        child = self.disk_area.get_first_child()
        while child:
            if hasattr(child, "disk_path"):
                if child.disk_path == path:
                    child.add_css_class("selected")
                else:
                    child.remove_css_class("selected")
            child = child.get_next_sibling()
        self.render_options()

    def render_options(self):
        self._clear(self.options_box)
        disk = logic.find_disk(self.probe, self.state["disk"]) if self.probe else None
        if not disk:
            self.refresh_bar_colours()
            self.update_nav()
            return
        minimum = logic.min_bytes(self.probe)
        opts = logic.disk_options(disk, minimum)
        if self.state["mode"] is None or not opts.get(self.state["mode"], {}).get("available"):
            self.state["mode"] = next((m for m in ("free_space", "erase") if opts[m]["available"]), None)
        c = card(label(f"How should {disk.get('path')} be used?", css=("section-title",)), spacing=6)
        group = None
        specs = (("erase", "Erase disk and install Altura OS",
                  "Deletes everything on this disk and gives all of it to Altura OS."),
                 ("free_space", "Install alongside other systems",
                  "Uses the free space on this disk; the other systems and files are kept and you choose "
                  "between them when the computer starts."),
                 ("partition", "Replace a partition (advanced)",
                  "Erases one partition and installs Altura OS in it; the other partitions are kept."))
        for mode, title, text in specs:
            o = opts[mode]
            rb = Gtk.CheckButton()
            if group:
                rb.set_group(group)
            else:
                group = rb
            row = Gtk.Box(spacing=12)
            row.add_css_class("option-row")
            row.append(rb)
            tb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
            tb.append(label(title, css=("option-title",)))
            if mode == "free_space" and o["available"]:
                text = (f"Uses the largest free space ({logic.human_size(o['region']['size_bytes'])}); the other "
                        "systems and files are kept and you choose between them when the computer starts.")
            tb.append(label(text if o["available"] else o["reason"], css=("dim",)))
            row.append(tb)
            rb.set_sensitive(o["available"])
            rb.set_active(self.state["mode"] == mode)
            rb.connect("toggled", self.on_mode_toggled, mode)
            click = Gtk.GestureClick()
            click.connect("released", lambda *_a, b=rb: b.set_active(True) if b.get_sensitive() else None)
            row.add_controller(click)
            c.append(row)
        self.options_box.append(c)
        mode = self.state["mode"]
        if mode == "erase":
            warn = Gtk.Box(spacing=12)
            img = Gtk.Image.new_from_icon_name("dialog-warning-symbolic")
            img.set_pixel_size(28)
            img.set_valign(Gtk.Align.START)
            warn.append(img)
            warn.append(label(logic.erase_warning(disk), css=("bold-action",), hexpand=True))
            wc = card(warn, css=("danger",))
            self.options_box.append(wc)
            GLib.timeout_add(250, self.scroll_into_view, wc)
        elif mode == "free_space":
            o = opts["free_space"]
            self.state["free_region_start_bytes"] = o["region"]["start_bytes"]
            self.options_box.append(card(label(
                f"Altura OS will use {logic.human_size(o['region']['size_bytes'])} of free space (green in the "
                "bar). Nothing is erased.", css=("section-title",)), css=("note",)))
        elif mode == "partition":
            cands = opts["partition"]["candidates"]
            if self.state["partition"] not in [p["path"] for p in cands]:
                self.state["partition"] = logic.default_partition(cands)
            pc = card(label("Which partition should be replaced?", css=("section-title",)), spacing=4)
            pg = Gtk.CheckButton()  # invisible group leader, so that no partition has to be preselected
            pc.group_leader = pg
            for p in cands:
                rb = Gtk.CheckButton(label=f"{logic.partition_title(p)} \u2014 {logic.partition_detail(p)}")
                rb.set_group(pg)
                rb.set_active(p["path"] == self.state["partition"])
                rb.connect("toggled", self.on_partition_toggled, p["path"])
                pc.append(rb)
            self.options_box.append(pc)
            part = logic.find_partition(disk, self.state["partition"])
            if part:
                txt = (f"{logic.partition_title(part)} ({logic.partition_detail(part)}) will be erased. "
                       "All files on it will be deleted.")
                if part.get("os"):
                    txt += f" {part['os']} will no longer start."
                wc = card(label(txt, css=("bold-action",), hexpand=True), css=("danger",))
                self.options_box.append(wc)
                GLib.timeout_add(250, self.scroll_into_view, wc)
        self.refresh_bar_colours()
        self.update_nav()

    @staticmethod
    def scroll_into_view(widget):
        """Scroll the page so that widget (a warning card) is fully visible."""
        sw = widget.get_ancestor(Gtk.ScrolledWindow)
        if sw is None or sw.get_child() is None or widget.get_height() <= 0:
            return False
        ok, pt = widget.compute_point(sw.get_child(), Graphene.Point().init(0, 0))
        if not ok:
            return False
        adj = sw.get_vadjustment()
        bottom = pt.y + widget.get_height() + 24
        if bottom > adj.get_value() + adj.get_page_size():
            adj.set_value(min(adj.get_upper() - adj.get_page_size(), bottom - adj.get_page_size()))
        return False

    def on_mode_toggled(self, btn, mode):
        if btn.get_active() and self.state["mode"] != mode:
            self.state["mode"] = mode
            GLib.idle_add(lambda: self.render_options() and False)

    def on_partition_toggled(self, btn, path):
        if btn.get_active() and self.state["partition"] != path:
            self.state["partition"] = path
            GLib.idle_add(lambda: self.render_options() and False)

    # ---- 5 User --------------------------------------------------------------------------------
    def build_user(self):
        outer, box = self.page_shell("Who will use this computer?",
                                     "This account is the administrator of the installed system.",
                                     icon="avatar-default-symbolic")
        grp = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        grp.add_css_class("boxed-list")
        self.e_full = Adw.EntryRow(title="Your name")
        self.e_user = Adw.EntryRow(title="User name (for logging in)")
        self.e_pass = Adw.PasswordEntryRow(title="Password")
        self.e_pass2 = Adw.PasswordEntryRow(title="Confirm password")
        self.e_host = Adw.EntryRow(title="Computer name (on the network)")
        self.e_host.set_text(self.state["hostname"])
        switch_cls = getattr(Adw, "SwitchRow", None)
        if switch_cls is not None:
            self.sw_auto = switch_cls(title="Log in automatically",
                                      subtitle="Start without asking for the password")
            self.sw_auto.connect("notify::active", self.on_user_changed)
        else:  # pragma: no cover - libadwaita < 1.4
            self.sw_auto = Adw.ActionRow(title="Log in automatically")
            sw = Gtk.Switch(valign=Gtk.Align.CENTER)
            sw.connect("notify::active", self.on_user_changed)
            self.sw_auto.add_suffix(sw)
            self.sw_auto.get_active = sw.get_active
        for w in (self.e_full, self.e_user, self.e_pass, self.e_pass2, self.e_host, self.sw_auto):
            grp.append(w)
        self.e_full.connect("changed", self.on_full_changed)
        self.e_user.connect("changed", self.on_username_changed)
        self.e_host.connect("changed", self.on_hostname_changed)
        self.e_pass.connect("changed", self.on_user_changed)
        self.e_pass2.connect("changed", self.on_user_changed)
        box.append(grp)
        self.user_msgs = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.append(self.user_msgs)
        return outer

    def on_full_changed(self, *_):
        if not self.username_edited:
            self._setting_user = True
            self.e_user.set_text(planmod.suggest_username(self.e_full.get_text()))
            self._setting_user = False
        self.on_user_changed()

    def on_username_changed(self, *_):
        if not getattr(self, "_setting_user", False):
            self.username_edited = bool(self.e_user.get_text())
        if not self.hostname_edited:
            self._setting_host = True
            u = self.e_user.get_text().strip()
            self.e_host.set_text(planmod.suggest_hostname(u) if u else "altura-pc")
            self._setting_host = False
        self.on_user_changed()

    def on_hostname_changed(self, *_):
        if not getattr(self, "_setting_host", False):
            self.hostname_edited = True
        self.on_user_changed()

    def user_problems(self):
        """[(level, text)] for the messages under the form; level 'error' blocks Next."""
        s = self.state
        out = []
        full_err = planmod.validate_full_name(s["full_name"])
        if full_err:
            out.append(("error", full_err))
        if s["username"] or s["full_name"]:
            err = planmod.validate_username(s["username"])
            if err:
                out.append(("error", err))
        else:
            out.append(("hint", "Enter your name; a user name is suggested from it."))
        if s["password"]:
            strength = planmod.password_strength(s["password"])
            if len(s["password"]) < 8:
                out.append(("warn", "This password is short. 8 characters or more are safer."))
            elif strength == "fair":
                out.append(("hint", "Password strength: fair. Mixing upper- and lower-case letters, digits and "
                                    "symbols makes it stronger."))
            else:
                out.append(("ok", "Password strength: good."))
            if s["password2"] and s["password2"] != s["password"]:
                out.append(("error", "The passwords do not match."))
            elif not s["password2"]:
                out.append(("hint", "Type the password again to confirm it."))
        else:
            out.append(("hint", "Choose a password. You need it to log in and to change system settings."))
        err = planmod.validate_hostname(s["hostname"])
        if err:
            out.append(("error", err))
        if s["autologin"]:
            out.append(("warn", "Anyone who can switch on this computer will see your files without a password."))
        return out

    def user_ok(self):
        s = self.state
        return (not any(level == "error" for level, _t in self.user_problems())
                and bool(s["username"]) and bool(s["password"]) and s["password"] == s["password2"])

    def on_user_changed(self, *_):
        s = self.state
        s["full_name"] = self.e_full.get_text().strip()
        s["username"] = self.e_user.get_text().strip()
        s["password"] = self.e_pass.get_text()
        s["password2"] = self.e_pass2.get_text()
        s["hostname"] = self.e_host.get_text().strip()
        s["autologin"] = bool(self.sw_auto.get_active())
        self._clear(self.user_msgs)
        icons = {"error": ("dialog-error-symbolic", "error-icon", "error-text"),
                 "warn": ("dialog-warning-symbolic", "warn-icon", "warn-text"),
                 "hint": ("dialog-information-symbolic", "info-icon", "dim"),
                 "ok": ("emblem-ok-symbolic", "ok-icon", "dim")}
        for level, text in self.user_problems():
            name, icls, tcls = icons[level]
            b = Gtk.Box(spacing=8)
            img = Gtk.Image.new_from_icon_name(name)
            img.add_css_class(icls)
            img.set_valign(Gtk.Align.START)
            b.append(img)
            b.append(label(text, css=(tcls,)))
            self.user_msgs.append(b)
        for row, bad in ((self.e_user, s["username"] and planmod.validate_username(s["username"])),
                         (self.e_host, planmod.validate_hostname(s["hostname"])),
                         (self.e_pass2, s["password2"] and s["password2"] != s["password"])):
            if bad:
                row.add_css_class("error")
            else:
                row.remove_css_class("error")
        self.update_nav()

    # ---- 6 Summary -----------------------------------------------------------------------------
    def build_summary(self):
        outer, box = self.page_shell("Ready to install", "Check your choices. Nothing has been changed yet.",
                                     icon="emblem-default-symbolic")
        self.summary_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.append(self.summary_box)
        return outer

    def current_plan(self):
        return logic.build_plan(self.state)

    def render_summary(self):
        self._clear(self.summary_box)
        plan = self.current_plan().to_dict()
        layout_name = next((d for n, d in self.layouts if n == self.state["layout"]), None)
        variant_name = next((d for n, d in self.variants.get(self.state["layout"], []) if n == self.state["variant"]),
                            None)
        summ = logic.summarize(plan, self.probe or {}, locale_name=lists.locale_display(plan["locale"]),
                               layout_name=layout_name, variant_name=variant_name)
        act = summ["action"]
        b = Gtk.Box(spacing=12)
        img = Gtk.Image.new_from_icon_name("dialog-warning-symbolic" if act["destructive"] else "emblem-ok-symbolic")
        img.set_pixel_size(28)
        img.set_valign(Gtk.Align.START)
        b.append(img)
        b.append(label(f"<b>{esc(act['text'])}</b>", markup=True, css=("bold-action",), hexpand=True))
        self.summary_box.append(card(b, css=("danger",) if act["destructive"] else ("note",)))
        grp = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        grp.add_css_class("boxed-list")
        for title, value in summ["rows"]:
            row = Adw.ActionRow(title=title, subtitle=value)
            row.set_subtitle_lines(0)
            row.add_css_class("property")
            grp.append(row)
        self.summary_box.append(grp)
        problems = planmod.validate_plan(self.current_plan(), lists.ZONEINFO_DIR
                                         if os.path.isdir(lists.ZONEINFO_DIR) else None)
        self.plan_problems = problems
        if problems:
            self.summary_box.append(card(label("Please go back and fix: " + "; ".join(problems), css=("error-text",)),
                                         css=("danger",)))
        self.next_btn.set_label("Erase and install" if act["confirm"] else "Install")
        self.update_nav()

    def ask_confirm(self):
        plan = self.current_plan().to_dict()
        act = logic.destructive_action(plan, self.probe or {})
        if not act["confirm"]:
            self.start_install()
            return
        heading = "Erase and install Altura OS?"
        body = act["text"] + "\n\nThis cannot be undone."
        alert = getattr(Adw, "AlertDialog", None)
        if alert is not None:
            d = alert(heading=heading, body=body)
        else:  # pragma: no cover - libadwaita < 1.5
            d = Adw.MessageDialog(transient_for=self, heading=heading, body=body)
        d.add_response("cancel", "Go back")
        d.add_response("install", "Erase and install")
        d.set_response_appearance("install", Adw.ResponseAppearance.DESTRUCTIVE)
        d.set_default_response("cancel")
        d.set_close_response("cancel")
        d.connect("response", lambda _d, r: self.start_install() if r == "install" else None)
        if alert is not None:
            d.present(self)
        else:
            d.present()

    # ---- 7 Progress ----------------------------------------------------------------------------
    def build_progress(self):
        outer, box = self.page_shell("Installing Altura OS",
                                     "You can keep using the computer. Do not switch it off.",
                                     icon="system-software-install-symbolic")
        self.p_label = label("Starting\u2026", css=("section-title",))
        self.p_bar = Gtk.ProgressBar(show_text=False)
        self.p_msg = label("", css=("dim",))
        self.p_steps = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        top = card(self.p_label, self.p_bar, self.p_msg, self.p_steps)
        box.append(top)
        self.slides = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=600)
        for i, (t, x) in enumerate(SLIDES):
            s = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            s.add_css_class("slide")
            s.append(label(t, css=("slide-title",)))
            s.append(label(x))
            self.slides.add_named(s, str(i))
        box.append(self.slides)
        self.log_view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                                     wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.log_view.add_css_class("log")
        sw = Gtk.ScrolledWindow(min_content_height=170, max_content_height=170)
        sw.set_child(self.log_view)
        self.log_scroller = sw
        exp = Gtk.Expander(label="Show details")
        exp.set_child(sw)
        box.append(card(exp))
        self.render_steps(None)
        return outer

    def render_steps(self, current):
        self._clear(self.p_steps)
        icons = {"done": ("emblem-ok-symbolic", "ok-icon"), "active": ("media-playback-start-symbolic", "info-icon"),
                 "pending": ("content-loading-symbolic", "dim")}
        for _name, text, st in logic.step_states(current):
            row = Gtk.Box(spacing=10)
            name, cls = icons[st]
            img = Gtk.Image.new_from_icon_name(name)
            img.add_css_class(cls)
            row.append(img)
            row.append(label(text, css=("dim",) if st == "pending" else ()))
            self.p_steps.append(row)

    def append_log(self, text):
        self.log_lines.append(text)
        buf = self.log_view.get_buffer()
        buf.insert(buf.get_end_iter(), text + "\n")
        adj = self.log_scroller.get_vadjustment()
        GLib.idle_add(lambda: adj.set_value(adj.get_upper()) or False)

    def _rotate_slide(self):
        if not self.installing:
            return False
        cur = int(self.slides.get_visible_child_name() or "0")
        self.slides.set_visible_child_name(str((cur + 1) % len(SLIDES)))
        return True

    def start_install(self):
        problems = planmod.validate_plan(self.current_plan())
        if problems:
            self.toasts.add_toast(Adw.Toast(title="; ".join(problems)))
            return
        try:
            path = planmod.write_plan_file(self.current_plan())
        except OSError as e:
            self.toasts.add_toast(Adw.Toast(title=f"Cannot write the plan: {e}"))
            return
        self.plan_path = path
        self.parser = logic.ProgressParser()
        self.log_lines = []
        self.log_view.get_buffer().set_text("")
        self.installing = True
        self.cancel_requested = False
        self.answered = None
        self.exit_status = None
        self.stdout_eof = False
        self.result_error = None
        self.show_page(PAGES.index("progress"))
        try:
            # --confirm-stdin: the helper (root) stops before it touches the disk and waits for our
            # "go" / "cancel" on stdin. That is the only way Cancel can work: this window runs as
            # the live user and cannot signal a root process.
            self.proc = Gio.Subprocess.new(helper_argv("--install", path, "--confirm-stdin"),
                                           Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE
                                           | Gio.SubprocessFlags.STDERR_PIPE)
        except GLib.Error as e:
            self._remove_plan()
            self.installing = False
            self.finish(False, f"Cannot start the installer: {e.message}")
            return
        GLib.timeout_add_seconds(8, self._rotate_slide)
        self.err_parser = logic.ProgressParser()  # only its line splitting is used for stderr
        self.proc.get_stdout_pipe().read_bytes_async(4096, GLib.PRIORITY_DEFAULT, None, self._on_out_chunk)
        self.proc.get_stderr_pipe().read_bytes_async(4096, GLib.PRIORITY_DEFAULT, None, self._on_err_chunk)
        self.proc.wait_async(None, self._on_exit)
        self.update_nav()

    def _remove_plan(self):
        # the helper deletes the plan after reading it; remove it here too if it never ran
        try:
            os.unlink(self.plan_path)
        except (OSError, AttributeError):
            pass

    def _on_out_chunk(self, stream, res):
        try:
            data = stream.read_bytes_finish(res).get_data() or b""
        except GLib.Error as e:
            self.append_log(f"(cannot read the installer output: {e.message})")
            data = b""
        if not data:  # end of output
            for ev in self.parser.finish():
                self.handle_event(ev)
            self.stdout_eof = True
            self._maybe_finish()
            return
        for ev in self.parser.feed(bytes(data)):
            self.handle_event(ev)
        stream.read_bytes_async(4096, GLib.PRIORITY_DEFAULT, None, self._on_out_chunk)

    def _on_err_chunk(self, stream, res):
        try:
            data = stream.read_bytes_finish(res).get_data() or b""
        except GLib.Error:
            data = b""
        events = self.err_parser.feed(bytes(data)) if data else self.err_parser.finish()
        for ev in events:  # stderr is shown as log text only, never as progress
            self.append_log(ev.get("text") or ev.get("message") or "")
        if data:
            stream.read_bytes_async(4096, GLib.PRIORITY_DEFAULT, None, self._on_err_chunk)

    def handle_event(self, ev):
        t = ev["type"]
        if t == "log":
            self.append_log(ev["text"])
        elif t == "progress":
            self.p_label.set_text(ev["label"])
            self.p_bar.set_fraction(ev["fraction"])
            self.p_msg.set_text(ev["message"])
            self.render_steps(ev["step"])
            self.step_label.set_text(f"{int(round(ev['fraction'] * 100))} %")
            self.update_nav()
        elif t == "confirm":
            self.answer_helper("cancel" if self.cancel_requested else "go")
        elif t == "done":
            self.p_bar.set_fraction(1.0)
            self.render_steps("done")
        elif t == "error":
            self.result_error = ev["message"]
            self.error_log_path = ev.get("log") or logic.DEFAULT_LOG

    def _on_exit(self, proc, res):
        try:
            proc.wait_finish(res)
        except GLib.Error:
            pass
        self.exit_status = proc.get_exit_status() if proc.get_if_exited() else 1
        self._maybe_finish()

    def _maybe_finish(self):
        if self.exit_status is None or not self.stdout_eof or not self.installing:
            return
        self.installing = False
        self._remove_plan()
        ok = self.exit_status == 0 and self.parser.finished and not self.result_error
        if ok:
            self.finish(True, "")
        else:
            msg = self.result_error or logic.exit_message(self.exit_status) or \
                "The installer stopped before it was finished."
            self.finish(False, msg)

    def answer_helper(self, word):
        """Answer the helper's confirm question once, then close its stdin. Both this and
        on_cancel_install run on the main loop, so a click is either before the answer (the helper
        is told "cancel") or after it (the button is already disabled): no race."""
        if self.answered is not None or self.proc is None:
            return
        self.answered = word
        self.append_log(f"Answer to the installer: {word}")
        pipe = self.proc.get_stdin_pipe()
        if pipe is not None:
            try:
                pipe.write_bytes(GLib.Bytes.new((word + "\n").encode()), None)
                pipe.close(None)
            except GLib.Error as e:  # the helper is gone; its exit is handled by _on_exit
                self.append_log(f"(could not answer the installer: {e.message})")
        self.update_nav()

    def can_cancel(self):
        return bool(self.proc is not None and self.installing and self.answered is None
                    and not self.cancel_requested
                    and not (self.parser and self.parser.started_partitioning))

    def on_cancel_install(self, *_):
        if not self.can_cancel():
            return
        self.cancel_requested = True
        self.append_log("Cancel requested.")
        if self.parser is not None and self.parser.waiting_for_go:
            self.answer_helper("cancel")
        # otherwise the helper is still checking the disks; it is told "cancel" when it asks
        self.toasts.add_toast(Adw.Toast(title="Cancelling\u2026 nothing on your disks will be changed."))
        self.update_nav()

    def on_close_request(self, *_):
        if self.installing:
            self.toasts.add_toast(Adw.Toast(title="Please wait until the installation has finished."))
            return True
        return False

    # ---- 8 Done --------------------------------------------------------------------------------
    def build_done(self):
        outer, box = self.page_shell("", "")
        self.done_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.append(self.done_box)
        return outer

    def finish(self, ok, message):
        self._clear(self.done_box)
        status = Adw.StatusPage()
        btns = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        if ok:
            status.set_icon_name("emblem-ok-symbolic")
            status.add_css_class("done-ok")
            status.set_title("Altura OS is installed")
            status.set_description("Restart the computer to start using it. Remove the USB stick when the screen "
                                   "goes dark. When the computer starts, the boot menu shows Altura OS and any "
                                   "other system for 5 seconds.")
            r = Gtk.Button(label="Restart now")
            r.add_css_class("big")
            r.add_css_class("suggested-action")
            r.connect("clicked", self.on_restart)
            k = Gtk.Button(label="Keep trying Altura OS")
            k.add_css_class("big")
            k.connect("clicked", lambda *_: self.close())
            btns.append(k)
            btns.append(r)
            status.set_child(btns)
            self.done_box.append(card(status))
        else:
            status.set_icon_name("dialog-error-symbolic")
            status.add_css_class("done-fail")
            status.set_title("The installation was cancelled" if self.answered == "cancel"
                             else "The installation did not finish")
            status.set_description(esc(message))
            show = Gtk.Button(label="Show log")
            show.add_css_class("big")
            copy = Gtk.Button(label="Copy log")
            copy.add_css_class("big")
            close = Gtk.Button(label="Close")
            close.add_css_class("big")
            close.connect("clicked", lambda *_: self.close())
            btns.append(show)
            btns.append(copy)
            btns.append(close)
            status.set_child(btns)
            self.done_box.append(card(status, css=("danger",)))
            if self.parser is not None and self.parser.started_partitioning:
                text = ("The disk was already being changed, so it may be only partly set up. You can try again, "
                        "or keep using Altura OS from the USB stick.")
            else:
                text = "Nothing on your disks was changed. You can try again, or keep using Altura OS from the USB stick."
            note = label(text, css=("dim",))
            self.done_box.append(note)
            tv = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
            tv.add_css_class("log")
            sw = Gtk.ScrolledWindow(min_content_height=240, max_content_height=240, visible=False)
            sw.set_child(tv)
            self.done_box.append(sw)

            def show_log(*_):
                tv.get_buffer().set_text(self.read_log())
                sw.set_visible(not sw.get_visible())
                show.set_label("Hide log" if sw.get_visible() else "Show log")

            def copy_log(*_):
                Gdk.Display.get_default().get_clipboard().set(self.read_log())
                self.toasts.add_toast(Adw.Toast(title="The log was copied."))
            show.connect("clicked", show_log)
            copy.connect("clicked", copy_log)
            if fake_mode() and os.environ.get("ALTURA_INSTALLER_SHOWLOG"):  # screenshot knob
                GLib.timeout_add(300, lambda: show_log() and False)
        self.show_page(PAGES.index("done"))

    def read_log(self):
        path = self.error_log_path or logic.DEFAULT_LOG
        head = ""
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()[-200000:]
            return f"{path}:\n{text}"
        except OSError as e:
            head = (f"({path} cannot be read: {e.strerror}. Open a terminal and run: sudo cat {path})\n\n"
                    "Installer output:\n")
        return head + "\n".join(self.log_lines)

    def on_restart(self, *_):
        if fake_mode():
            print("altura-installer (fake mode): would run systemctl reboot")
            self.close()
            return
        try:
            Gio.Subprocess.new(["systemctl", "reboot"], Gio.SubprocessFlags.NONE)
        except GLib.Error as e:
            self.toasts.add_toast(Adw.Toast(title=f"Cannot restart: {e.message}"))

    # ---- navigation ----------------------------------------------------------------------------
    def page_ok(self, name):
        s = self.state
        if name == "welcome":
            return bool(s["locale"]) and not logic.requirements_block(self.checks)
        if name == "keyboard":
            return bool(s["layout"])
        if name == "timezone":
            return bool(s["timezone"])
        if name == "disk":
            if not self.probe or not s["disk"] or not s["mode"]:
                return False
            if s["mode"] == "partition":
                return bool(s["partition"])
            return True
        if name == "user":
            return self.user_ok()
        if name == "summary":
            return not getattr(self, "plan_problems", None)
        return False

    def update_nav(self):
        name = PAGES[self.page_index]
        in_flow = self.page_index < PAGES.index("progress")
        self.back_btn.set_visible(in_flow)
        self.back_btn.set_sensitive(self.page_index > 0)
        self.next_btn.set_visible(in_flow)
        self.next_btn.set_sensitive(self.page_ok(name))
        if name == "summary":
            self.next_btn.remove_css_class("suggested-action")
            self.next_btn.add_css_class("destructive-action" if self.state["mode"] in ("erase", "partition")
                                        else "suggested-action")
        else:
            self.next_btn.remove_css_class("destructive-action")
            self.next_btn.add_css_class("suggested-action")
            self.next_btn.set_label("Next")
        prog = name == "progress"
        self.cancel_btn.set_visible(prog)
        self.cancel_btn.set_sensitive(prog and self.can_cancel())
        self.dots.set_visible(in_flow)
        self.bottom.set_visible(name != "done")

    def show_page(self, index):
        self.page_index = index
        name = PAGES[index]
        self.stack.set_visible_child_name(name)
        total = PAGES.index("progress")
        if index < total:
            self.header_title.set_subtitle(f"Step {index + 1} of {total} \u00b7 {TITLES[name]}")
            self.step_label.set_text(f"Step {index + 1} of {total}")
        else:
            self.header_title.set_subtitle(TITLES[name])
            self.step_label.set_text("")
        for i, d in enumerate(self.dot_widgets):
            for c in ("done", "current"):
                d.remove_css_class(c)
            if i < index:
                d.add_css_class("done")
            elif i == index:
                d.add_css_class("current")
        if name == "keyboard":
            self.select_default_layout()
        elif name == "timezone":
            self.select_default_timezone()
        elif name == "disk" and self.probe is None and not self.probe_running:
            self.start_probe()
        elif name == "user":
            GLib.idle_add(lambda: self.e_full.grab_focus() and False)
            self.on_user_changed()
        elif name == "summary":
            self.render_summary()
        self.update_nav()

    def go(self, delta):
        idx = self.page_index + delta
        if 0 <= idx < PAGES.index("progress"):
            self.show_page(idx)

    def _shortcut(self, delta):
        if self.page_index >= PAGES.index("progress"):
            return True
        if delta > 0 and not self.next_btn.get_sensitive():
            return True
        if delta > 0:
            self.on_next()
        else:
            self.go(-1)
        return True

    def on_next(self):
        name = PAGES[self.page_index]
        if not self.page_ok(name):
            return
        if name == "summary":
            self.ask_confirm()
            return
        self.go(1)

    # ---- fake / screenshot presets ---------------------------------------------------------------
    def apply_preset(self, page):
        s = self.state
        s.update({"locale": s["locale"] or "en_US.UTF-8", "layout": "us", "timezone": "Asia/Dhaka"})
        self.e_full.set_text("Example User")
        self.e_pass.set_text("correct horse battery")
        self.e_pass2.set_text("correct horse battery")
        s["disk"] = os.environ.get("ALTURA_INSTALLER_DISK") or s["disk"] or "/dev/sda"
        s["mode"] = os.environ.get("ALTURA_INSTALLER_MODE") or None
        if page in ("summary", "progress", "done"):
            self.probe = fake.fake_probe()
            disk = logic.find_disk(self.probe, s["disk"])
            opts = logic.disk_options(disk)
            s["mode"] = s["mode"] or "erase"
            if s["mode"] == "free_space":
                s["free_region_start_bytes"] = opts["free_space"]["region"]["start_bytes"]
            if s["mode"] == "partition":
                s["partition"] = opts["partition"]["candidates"][-1]["path"]
        if page == "user":
            self.e_pass2.set_text("correct horse")
        if page == "progress":
            self.render_summary()
            self.start_install()
            return
        self.show_page(PAGES.index(page))
        if page == "summary" and os.environ.get("ALTURA_INSTALLER_CONFIRM"):
            GLib.timeout_add(500, lambda: self.ask_confirm() and False)


class InstallerApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.NON_UNIQUE if fake_mode()
                         else Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.win = None

    def do_activate(self):
        if self.win:
            self.win.present()
            return
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        prov = Gtk.CssProvider()
        text = style.css(style.wallpaper_path())
        try:
            prov.load_from_string(text)
        except AttributeError:  # GTK < 4.12
            prov.load_from_data(text.encode())
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        self.win = InstallerWindow(self)
        page = os.environ.get("ALTURA_INSTALLER_PAGE")
        if fake_mode() and page in PAGES and page != "welcome":
            self.win.apply_preset(page)
        if os.environ.get("ALTURA_INSTALLER_MAXIMIZE", "1") != "0":
            self.win.maximize()
        self.win.present()


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if os.geteuid() == 0 and not fake_mode():
        print("altura-installer: run this as the normal (live) user; it asks for admin rights itself",
              file=sys.stderr)
    app = InstallerApp()
    return app.run([argv[0]])

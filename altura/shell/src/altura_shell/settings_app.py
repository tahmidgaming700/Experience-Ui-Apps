"""Altura OS Settings: the system settings app (GTK 4 + libadwaita).

One window: a searchable sidebar grouped like a modern PC settings app, and pages built by
ui/settings_<module>.py (each exposes build_page(win)). Network & internet and Bluetooth pages come
from ui/settings_network.py and ui/settings_bluetooth.py; if they cannot be imported, a placeholder is
shown instead. Single instance: `altura-settings --page=NAME` raises the open window on that page.
"""
import importlib
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import SETTINGS_APP_ID, VERSION, config  # noqa: E402
from .sysconf import DEFAULT as DEFAULT_RUNNER, prefs as sysprefs  # noqa: E402
from .sysconf.pages import (ALIASES, PAGE_KEYS, PAGES, SECTIONS, page_from_args, resolve_page,  # noqa: E402,F401
                            search_matches)

GLASS_CSS = """
window.altura-settings {
  background-image: linear-gradient(135deg, alpha(@accent_bg_color, 0.16), transparent 45%),
                    linear-gradient(315deg, alpha(@accent_bg_color, 0.10), transparent 40%);
}
window.altura-settings .sidebar-pane, window.altura-settings .content-pane,
window.altura-settings toolbarview, window.altura-settings headerbar,
window.altura-settings .navigation-sidebar { background: transparent; box-shadow: none; }
window.altura-settings .sidebar-pane { background-color: alpha(@window_fg_color, 0.035);
  border-right: 1px solid alpha(@window_fg_color, 0.08); }
window.altura-settings .navigation-sidebar > row { border-radius: 10px; margin: 1px 8px; }
window.altura-settings .navigation-sidebar > row:selected { background-color: alpha(@accent_bg_color, 0.28); }
window.altura-settings .sidebar-section { font-size: 11px; font-weight: 700; opacity: 0.6;
  margin: 12px 18px 4px 18px; }
window.altura-settings list.boxed-list { background-color: alpha(@window_fg_color, 0.045);
  border: 1px solid alpha(@window_fg_color, 0.09); border-radius: 14px; box-shadow: none; }
window.altura-settings list.boxed-list > row { background: transparent; }
window.altura-settings entry.settings-search { border-radius: 999px; margin: 0 12px 6px 12px; }
.wallpaper-thumb { border-radius: 14px; }
.wallpaper-button { padding: 4px; border-radius: 18px; background: transparent; }
.wallpaper-button.selected { box-shadow: 0 0 0 3px @accent_bg_color; }
.accent-dot { min-width: 34px; min-height: 34px; border-radius: 999px; padding: 0; }
.accent-dot:checked { box-shadow: 0 0 0 3px @window_bg_color, 0 0 0 5px @window_fg_color; }
.about-title { font-size: 26px; font-weight: 800; }
.usage-bar { min-height: 10px; }
.usage-bar trough, .usage-bar progress { min-height: 10px; border-radius: 6px; }
.big-number { font-size: 30px; font-weight: 800; }
"""


def load_page_module(module):
    """Import ui/settings_<module>.py; returns (module, None) or (None, error text)."""
    try:
        return importlib.import_module(f"altura_shell.ui.settings_{module}"), None
    except Exception as exc:  # noqa: BLE001 - a broken or missing page must not break Settings
        return None, f"{type(exc).__name__}: {exc}"


def collect_row_titles(widget, limit=400):
    out, stack = [], [widget]
    while stack and len(out) < limit:
        w = stack.pop()
        if isinstance(w, Adw.PreferencesRow):
            t = w.get_title() or ""
            if isinstance(w, Adw.ActionRow):
                t += " " + (w.get_subtitle() or "")[:80]
            out.append(t)
        elif isinstance(w, Adw.PreferencesGroup):
            out.append(w.get_title() or "")
        child = w.get_first_child()
        while child is not None:
            stack.append(child)
            child = child.get_next_sibling()
    return " ".join(out)


class SettingsWindow(Adw.ApplicationWindow):
    def __init__(self, app, page, runner=None):
        super().__init__(application=app, title="Altura OS Settings", default_width=1080, default_height=740,
                         width_request=360, height_request=420)
        self.add_css_class("altura-settings")
        self.runner = runner or DEFAULT_RUNNER
        self.cfg = config.load()
        self.prefs = sysprefs.load()
        self.built = {}
        self.search_extra = {}

        split = Adw.NavigationSplitView()
        self.split = split
        self.search = Gtk.SearchEntry(placeholder_text="Find a setting")
        self.search.add_css_class("settings-search")
        self.search.connect("search-changed", lambda *_a: self.side_list.invalidate_filter())
        self.search.connect("activate", self._search_activate)
        # typing anywhere in the window (outside a text field) searches; Ctrl+F focuses the search
        self.search.set_key_capture_widget(self)
        keys = Gtk.ShortcutController()
        keys.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string("<Control>f"),
                                           Gtk.CallbackAction.new(lambda *_a: self.search.grab_focus() or True)))
        self.add_controller(keys)
        side_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        side_list.add_css_class("navigation-sidebar")
        self.rows = {}
        for section, items in SECTIONS:
            for key, title, icon, _mod, kw in items:
                r = Gtk.ListBoxRow()
                r.key, r.section, r.title, r.keywords = key, section, title, kw
                b = Gtk.Box(spacing=12, margin_top=7, margin_bottom=7, margin_start=6)
                b.append(Gtk.Image.new_from_icon_name(icon))
                b.append(Gtk.Label(label=title, xalign=0))
                r.set_child(b)
                side_list.append(r)
                self.rows[key] = r
        side_list.set_filter_func(self._filter)
        side_list.set_header_func(self._header)
        side_list.connect("row-selected", self._on_row)
        self.side_list = side_list

        side_tv = Adw.ToolbarView()
        side_tv.add_top_bar(Adw.HeaderBar())
        brand = Gtk.Box(spacing=10, margin_start=18, margin_bottom=10, margin_top=2)
        mark = Gtk.Image.new_from_icon_name("altura")
        mark.set_pixel_size(30)
        brand.append(mark)
        bl = Gtk.Label(label="Settings", xalign=0)
        bl.add_css_class("title-3")
        brand.append(bl)
        sbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        sbox.append(brand)
        sbox.append(self.search)
        self.no_match = Gtk.Label(label="No settings match", margin_top=24, visible=False)
        self.no_match.add_css_class("dim-label")
        scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER, child=side_list)
        sbox.append(self.no_match)
        sbox.append(scroller)
        side_tv.set_content(sbox)
        split.set_sidebar(Adw.NavigationPage(title="Settings", child=side_tv))

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=120)
        self.toasts = Adw.ToastOverlay(child=self.stack)
        content_tv = Adw.ToolbarView()
        content_tv.add_top_bar(Adw.HeaderBar())
        content_tv.set_content(self.toasts)
        self.content_page = Adw.NavigationPage(title="Settings", child=content_tv)
        split.set_content(self.content_page)
        split.set_min_sidebar_width(250)
        split.set_max_sidebar_width(300)
        self.set_content(split)
        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 680sp"))
        bp.add_setter(split, "collapsed", True)
        self.add_breakpoint(bp)
        self.show_page(resolve_page(page) or "display")
        # Build the other pages while idle so that search also finds the rows inside them.
        self._pending = [k for k in PAGE_KEYS if k not in ("network", "bluetooth")]
        GLib.timeout_add(600, self._prebuild)

    # ---- pages -----------------------------------------------------------------------------------
    def _build(self, key):
        if key in self.built:
            return self.built[key]
        spec = next(p for p in PAGES if p[0] == key)
        mod, err = load_page_module(spec[3])
        widget = None
        if mod is not None and hasattr(mod, "build_page"):
            try:
                widget = mod.build_page(self)
            except Exception as exc:  # noqa: BLE001
                err = f"{type(exc).__name__}: {exc}"
                print(f"altura-settings: page {key} failed: {err}", file=sys.stderr)
        if widget is None:
            widget = self._placeholder(spec[1], err or "This page is not available.")
        self.built[key] = widget
        self.stack.add_named(widget, key)
        return widget

    def _placeholder(self, title, err):
        st = Adw.StatusPage(title=f"{title} is not available",
                            description="This part of Settings could not be loaded on this system.\n"
                                        + GLib.markup_escape_text(err[:300]),
                            icon_name="dialog-information-symbolic")
        return st

    def _prebuild(self):
        while self._pending:
            key = self._pending.pop(0)
            if key not in self.built:
                self._build(key)
                self.search_extra[key] = collect_row_titles(self.built[key])
                return True
        return False

    def show_page(self, key):
        key = resolve_page(key) or key
        if key in self.rows:
            self.side_list.select_row(self.rows[key])

    def _on_row(self, _lb, r):
        if r is None:
            return
        self._build(r.key)
        self.stack.set_visible_child_name(r.key)
        self.content_page.set_title(r.title)
        self.split.set_show_content(True)

    # ---- sidebar search --------------------------------------------------------------------------
    def _filter(self, r):
        ok = search_matches(self.search.get_text(), r.title, r.keywords, self.search_extra.get(r.key, ""))
        GLib.idle_add(self._update_no_match)
        return ok

    def _update_no_match(self):
        q = self.search.get_text()
        any_ok = any(search_matches(q, r.title, r.keywords, self.search_extra.get(r.key, ""))
                     for r in self.rows.values())
        self.no_match.set_visible(not any_ok)
        return False

    def _search_activate(self, _e):
        q = self.search.get_text()
        for key in PAGE_KEYS:
            r = self.rows[key]
            if search_matches(q, r.title, r.keywords, self.search_extra.get(key, "")):
                self.side_list.select_row(r)
                return

    def _header(self, r, before):
        if before is None or before.section != r.section:
            lab = Gtk.Label(label=r.section.upper(), xalign=0)
            lab.add_css_class("sidebar-section")
            r.set_header(lab)
        else:
            r.set_header(None)

    # ---- services for pages ----------------------------------------------------------------------
    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(text), timeout=4))

    def save(self, **changes):
        config.save_user(changes)
        self.cfg = config.load()

    def save_prefs(self, **changes):
        self.prefs = sysprefs.save(changes)
        return self.prefs

    def confirm(self, heading, body, ok_label, on_ok, destructive=False):
        dlg = Adw.MessageDialog(transient_for=self, heading=heading, body=body)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("ok", ok_label)
        dlg.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE if destructive
                                    else Adw.ResponseAppearance.SUGGESTED)
        dlg.connect("response", lambda _d, r: r == "ok" and on_ok())
        dlg.present()
        return dlg


def apply_accent_css(name):
    hexv = config.ACCENTS.get(name, config.ACCENTS["sky"])
    css = f"@define-color accent_bg_color {hexv};\n@define-color accent_color {hexv};\n"
    if (Gtk.get_major_version(), Gtk.get_minor_version()) >= (4, 16):  # CSS variables (libadwaita 1.6+)
        css += f":root {{ --accent-bg-color: {hexv}; --accent-color: {hexv}; }}\n"
    prov = getattr(apply_accent_css, "_prov", None)
    if prov is None:
        prov = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        apply_accent_css._prov = prov
    _load_css(prov, css)


def _load_css(prov, css):
    try:
        prov.load_from_string(css)
    except (AttributeError, GLib.Error):
        try:
            prov.load_from_data(css.encode())
        except (TypeError, GLib.Error):
            prov.load_from_data(css, -1)


def main(argv=None):
    argv = sys.argv if argv is None else argv
    if "--version" in argv[1:]:
        print(VERSION)
        return 0
    if "--session-helpers" in argv[1:]:
        from .sysconf import sessionhelpers
        return sessionhelpers.main()
    GLib.set_prgname("altura-settings")
    # Single instance: a second 'altura-settings [--page=...]' (Super+I, Start menu, tray) raises the
    # open window and switches page instead of opening another window.
    app = Adw.Application(application_id=SETTINGS_APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
    state = {}

    def startup(_a):
        cfg = config.load()
        Adw.StyleManager.get_default().set_color_scheme(
            Adw.ColorScheme.FORCE_DARK if cfg["color_scheme"] == "dark" else Adw.ColorScheme.FORCE_LIGHT)
        prov = Gtk.CssProvider()
        _load_css(prov, GLASS_CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        apply_accent_css(cfg["accent"])

    def show(a, page):
        win = state.get("win")
        if win is None:
            win = state["win"] = SettingsWindow(a, page)
            win.connect("destroy", lambda *_x: state.pop("win", None))
        elif page:
            win.show_page(page)
        win.present()

    def command_line(a, cmdline):
        show(a, page_from_args(cmdline.get_arguments()))
        return 0
    app.connect("startup", startup)
    app.connect("activate", lambda a: show(a, None))
    app.connect("command-line", command_line)
    return app.run(argv)

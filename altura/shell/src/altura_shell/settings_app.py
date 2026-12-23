"""Altura OS Settings: Personalise, Display, Tablet & touch, Apps, About (GTK 4 + libadwaita)."""
import os
import subprocess
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from . import SETTINGS_APP_ID, VERSION, appsupport, config, devices, display, session, sysinfo  # noqa: E402

PAGES = (("personalise", "Personalise", "applications-graphics-symbolic"),
         ("display", "Display", "video-display-symbolic"),
         ("tablet", "Tablet & touch", "input-tablet-symbolic"),
         ("apps", "Apps", "view-app-grid-symbolic"),
         ("about", "About", "help-about-symbolic"))
ACCENT_NAMES = {"sky": "Sky", "cyan": "Cyan", "violet": "Violet", "rose": "Rose", "mint": "Mint", "amber": "Amber"}
CSS = """
.wallpaper-thumb { border-radius: 14px; }
.wallpaper-button { padding: 4px; border-radius: 18px; background: transparent; }
.wallpaper-button.selected { box-shadow: 0 0 0 3px @accent_bg_color; }
.accent-dot { min-width: 34px; min-height: 34px; border-radius: 999px; padding: 0; }
.accent-dot:checked { box-shadow: 0 0 0 3px @window_bg_color, 0 0 0 5px @window_fg_color; }
.about-title { font-size: 26px; font-weight: 800; }
"""


def run_async(argv, callback=None, env=None):
    try:
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        for k, v in (env or {}).items():
            launcher.setenv(k, v, True)
        proc = launcher.spawnv(argv)
    except GLib.Error as exc:
        if callback:
            callback(127, exc.message)
        return

    def done(p, res):
        try:
            _ok, out, _err = p.communicate_utf8_finish(res)
        except GLib.Error:
            out = ""
        if callback:
            callback(p.get_exit_status() if p.get_if_exited() else 1, out or "")
    proc.communicate_utf8_async(None, None, done)


def spawn(argv, env=None):
    try:
        subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        print(f"altura-settings: cannot start {argv[0]}: {exc}", file=sys.stderr)


def row(title, subtitle="", icon=None):
    r = Adw.ActionRow(title=title, subtitle=subtitle)
    r.set_subtitle_selectable(True)
    if icon:
        r.add_prefix(Gtk.Image.new_from_icon_name(icon))
    return r


def status_row(title, ok, text_ok, text_bad):
    r = row(title, text_ok if ok else text_bad)
    img = Gtk.Image.new_from_icon_name("emblem-ok-symbolic" if ok else "dialog-information-symbolic")
    if ok:
        img.add_css_class("success")
    r.add_suffix(img)
    return r


class SettingsWindow(Adw.ApplicationWindow):
    def __init__(self, app, page):
        super().__init__(application=app, title="Altura OS Settings", default_width=1000, default_height=700,
                         width_request=360, height_request=420)
        self.cfg = config.load()
        self.pages = {}
        split = Adw.NavigationSplitView()
        side_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        side_list.add_css_class("navigation-sidebar")
        for key, label, icon in PAGES:
            r = Gtk.ListBoxRow()
            r.key = key
            b = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8, margin_start=6)
            b.append(Gtk.Image.new_from_icon_name(icon))
            b.append(Gtk.Label(label=label, xalign=0))
            r.set_child(b)
            side_list.append(r)
        side_tv = Adw.ToolbarView()
        side_tv.add_top_bar(Adw.HeaderBar())
        brand = Gtk.Box(spacing=10, margin_start=16, margin_bottom=10, margin_top=4)
        mark = Gtk.Image.new_from_icon_name("altura")
        mark.set_pixel_size(32)
        brand.append(mark)
        bl = Gtk.Label(label="Altura OS", xalign=0)
        bl.add_css_class("title-3")
        brand.append(bl)
        sbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        sbox.append(brand)
        sbox.append(side_list)
        side_tv.set_content(sbox)
        split.set_sidebar(Adw.NavigationPage(title="Settings", child=side_tv))

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.toasts = Adw.ToastOverlay(child=self.stack)
        content_tv = Adw.ToolbarView()
        self.header = Adw.HeaderBar()
        content_tv.add_top_bar(self.header)
        content_tv.set_content(self.toasts)
        self.content_page = Adw.NavigationPage(title="Personalise", child=content_tv)
        split.set_content(self.content_page)
        split.set_min_sidebar_width(220)
        self.set_content(split)
        self.split = split

        builders = {"personalise": self.build_personalise, "display": self.build_display,
                    "tablet": self.build_tablet, "apps": self.build_apps, "about": self.build_about}
        for key, label, _icon in PAGES:
            pg = builders[key]()
            self.pages[key] = pg
            self.stack.add_titled(pg, key, label)
        side_list.connect("row-selected", self._on_row)
        self.side_list = side_list
        self.show_page(page if page in self.pages else "personalise")
        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 640sp"))
        bp.add_setter(split, "collapsed", True)
        self.add_breakpoint(bp)

    def show_page(self, key):
        if key in self.pages:
            self.side_list.select_row(self.side_list.get_row_at_index([k for k, _l, _i in PAGES].index(key)))

    def _on_row(self, _lb, r):
        if r is None:
            return
        self.stack.set_visible_child_name(r.key)
        self.content_page.set_title(dict((k, l) for k, l, _i in PAGES)[r.key])
        self.split.set_show_content(True)

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=text, timeout=3))

    def save(self, **changes):
        config.save_user(changes)
        self.cfg = config.load()

    # ---- Personalise ---------------------------------------------------------------------------
    def build_personalise(self):
        page = Adw.PreferencesPage()
        g = Adw.PreferencesGroup(title="Wallpaper", description="Original Altura OS glass wallpapers, or any image.")
        self.wp_flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                                   min_children_per_line=2, column_spacing=8, row_spacing=8, homogeneous=True)
        g.add(self.wp_flow)
        choose = Gtk.Button(label="Choose an image...", halign=Gtk.Align.START, margin_top=8)
        choose.add_css_class("pill")
        choose.connect("clicked", self._choose_wallpaper)
        g.add(choose)
        page.add(g)
        self._fill_wallpapers()

        g2 = Adw.PreferencesGroup(title="Colours")
        dark = Adw.SwitchRow(title="Dark mode", subtitle="Dark panels and apps. Altura OS is dark by default.")
        dark.set_active(self.cfg["color_scheme"] == "dark")
        dark.connect("notify::active", self._on_dark)
        g2.add(dark)
        acc_row = Adw.ActionRow(title="Accent colour", subtitle="Used by the taskbar, Start menu and apps")
        box = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        first = None
        for name, hexv in config.ACCENTS.items():
            b = Gtk.ToggleButton(tooltip_text=ACCENT_NAMES[name])
            b.add_css_class("accent-dot")
            prov = Gtk.CssProvider()
            css = f".accent-{name} {{ background: {hexv}; }}"
            try:
                prov.load_from_string(css)
            except AttributeError:
                prov.load_from_data(css.encode())
            b.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            b.add_css_class(f"accent-{name}")
            if first is None:
                first = b
            else:
                b.set_group(first)
            b.set_active(self.cfg["accent"] == name)
            b.connect("toggled", lambda btn, n=name: btn.get_active() and self._on_accent(n))
            box.append(b)
        acc_row.add_suffix(box)
        g2.add(acc_row)
        page.add(g2)
        return page

    def _fill_wallpapers(self):
        child = self.wp_flow.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.wp_flow.remove(child)
            child = nxt
        mon = Gdk.Display.get_default().get_monitors()
        w, h = (1920, 1080)
        if mon.get_n_items():
            geo = mon.get_item(0).get_geometry()
            w, h = geo.width, geo.height
        current = os.path.realpath(self.cfg["wallpaper"])
        for design, paths in session.wallpaper_designs().items():
            path = session.pick_variant(paths, w, h)
            self.wp_flow.append(self._thumb(path, design, current in [os.path.realpath(p) for p in paths]))
        if not session.wallpaper_designs() and os.path.isfile(self.cfg["wallpaper"]):
            self.wp_flow.append(self._thumb(self.cfg["wallpaper"], "Current", True))

    def _thumb(self, path, label, selected):
        b = Gtk.Button(tooltip_text=label.replace("-", " ").title())
        b.add_css_class("wallpaper-button")
        b.add_css_class("flat")
        if selected:
            b.add_css_class("selected")
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 220, 124, False)
            pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pb))
        except GLib.Error:
            pic = Gtk.Picture()
        pic.set_size_request(200, 112)
        pic.set_content_fit(Gtk.ContentFit.COVER)
        pic.add_css_class("wallpaper-thumb")
        pic.set_overflow(Gtk.Overflow.HIDDEN)
        b.set_child(pic)
        b.connect("clicked", lambda *_a: self._set_wallpaper(path))
        return b

    def _set_wallpaper(self, path):
        run_async(["altura-shellctl", "wallpaper", path], lambda rc, out: (
            self.toast("Wallpaper changed") if rc == 0 else self.toast("Could not change the wallpaper"),
            self._reload_wallpapers()))

    def _reload_wallpapers(self):
        self.cfg = config.load()
        self._fill_wallpapers()

    def _choose_wallpaper(self, _b):
        dlg = Gtk.FileDialog(title="Choose a wallpaper")
        filt = Gtk.FileFilter()
        filt.set_name("Images")
        for mt in ("image/jpeg", "image/png", "image/webp"):
            filt.add_mime_type(mt)
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(filt)
        dlg.set_filters(store)

        def done(d, res):
            try:
                f = d.open_finish(res)
            except GLib.Error:
                return
            if f is not None and f.get_path():
                self._set_wallpaper(f.get_path())
        dlg.open(self, None, done)

    def _on_dark(self, sw, _p):
        scheme = "dark" if sw.get_active() else "light"
        self.save(color_scheme=scheme)
        Adw.StyleManager.get_default().set_color_scheme(
            Adw.ColorScheme.FORCE_DARK if scheme == "dark" else Adw.ColorScheme.FORCE_LIGHT)
        run_async(["altura-shellctl", "apply-appearance"])

    def _on_accent(self, name):
        self.save(accent=name)
        apply_accent_css(name)
        run_async(["altura-shellctl", "apply-appearance"])

    # ---- Display -------------------------------------------------------------------------------
    def build_display(self):
        page = Adw.PreferencesPage()
        self.display_group = Adw.PreferencesGroup(
            title="Screens", description="Scaling makes text and controls bigger. Changes apply at once and "
                                         "are restored when you sign in.")
        page.add(self.display_group)
        self.display_rows = []
        self._load_outputs()
        return page

    def _load_outputs(self):
        def got_json(rc, out):
            outs = display.parse_json(out) if rc == 0 else None
            if outs is None:
                run_async(display.list_text_argv(), lambda rc2, out2: self._show_outputs(
                    display.parse_text(out2) if rc2 == 0 else []))
            else:
                self._show_outputs(outs)
        run_async(display.list_argv(), got_json)

    def _show_outputs(self, outs):
        for r in self.display_rows:
            self.display_group.remove(r)
        self.display_rows = []
        if not outs:
            r = row("No screens found", "wlr-randr could not list the outputs of this session.")
            self.display_group.add(r)
            self.display_rows.append(r)
            return
        labels = [f"{int(s * 100)}%" for s in display.SCALES]
        for o in outs:
            mode = o["mode"]
            if mode:
                sub = f"{mode[0]} x {mode[1]}" + (f" at {mode[2]:.0f} Hz" if mode[2] else "")
            else:
                sub = "Mode unknown"
            exp = Adw.ComboRow(title=f"{o['name']}", subtitle=f"{o['description'] or 'Screen'} - {sub}")
            exp.set_model(Gtk.StringList.new(labels))
            exp.set_selected(display.SCALES.index(display.nearest_scale(o["scale"])))

            def changed(combo, _p, name=o["name"]):
                scale = display.SCALES[combo.get_selected()]
                run_async(display.scale_argv(name, scale), lambda rc, out: self.toast(
                    f"{name}: scale {int(scale * 100)}%" if rc == 0 else f"Could not change {name}"))
                scales = dict(self.cfg.get("display_scales", {}))
                scales[name] = scale
                self.save(display_scales=scales)
            exp.connect("notify::selected", changed)
            self.display_group.add(exp)
            self.display_rows.append(exp)

    # ---- Tablet --------------------------------------------------------------------------------
    def build_tablet(self):
        page = Adw.PreferencesPage()
        g = Adw.PreferencesGroup(
            title="Tablet layout",
            description="Bigger touch targets in the taskbar and Start menu, a full-screen Start menu and an "
                        "on-screen keyboard button.")
        combo = Adw.ComboRow(title="Tablet layout", subtitle="Automatic: on when there is a touchscreen and no "
                                                             "keyboard is connected")
        modes = ["auto", "on", "off"]
        combo.set_model(Gtk.StringList.new(["Automatic", "Always on", "Off"]))
        combo.set_selected(modes.index(self.cfg["tablet_mode"]))
        combo.connect("notify::selected", lambda c, _p: (self.save(tablet_mode=modes[c.get_selected()]),
                                                          self.toast("Tablet layout updated")))
        g.add(combo)
        page.add(g)
        s = devices.input_summary(devices.read_input_devices())
        g2 = Adw.PreferencesGroup(title="Detected input devices")
        g2.add(row("Touchscreens", ", ".join(s["touchscreens"]) or "None found", "input-touchpad-symbolic"))
        g2.add(row("Keyboards", ", ".join(s["keyboards"]) or "None found", "input-keyboard-symbolic"))
        auto = devices.auto_tablet(devices.read_input_devices())
        g2.add(row("Automatic choice", "Tablet layout" if auto else "Desktop layout", "computer-symbolic"))
        page.add(g2)
        return page

    # ---- Apps ----------------------------------------------------------------------------------
    def build_apps(self):
        page = Adw.PreferencesPage()
        self.apps_page = page
        self._apps_groups = []
        self._fill_apps()
        return page

    def _fill_apps(self):
        for grp in self._apps_groups:
            self.apps_page.remove(grp)
        self._apps_groups = []
        wine = appsupport.wine_status()
        g = Adw.PreferencesGroup(
            title="Windows programs",
            description="Windows programs (.exe, .msi) open with Wine. Many run well, but not all of them do, "
                        "and games with anti-cheat do not run.")
        self.wine_row = status_row("Wine", wine["installed"], "Installed", "Not installed")
        g.add(self.wine_row)
        if wine["installed"]:
            run_async([wine["command"], "--version"], lambda rc, out: rc == 0 and self.wine_row.set_subtitle(
                f"Installed ({out.strip()})"))
            from .handlers.windows_app import prefix_dir, prefix_ready
            env = dict(os.environ)
            prefix = prefix_dir(env)
            pr = row("Windows environment", "Created" if prefix_ready(prefix) else
                     "Created the first time you open a Windows program")
            g.add(pr)
            b = Gtk.Button(label="Wine settings", valign=Gtk.Align.CENTER)
            b.connect("clicked", lambda *_a: spawn([wine["command"], "winecfg"], dict(env, WINEPREFIX=prefix)))
            pr.add_suffix(b)
        self.apps_page.add(g)
        self._apps_groups.append(g)

        wd = appsupport.waydroid_status()
        g2 = Adw.PreferencesGroup(
            title="Android apps",
            description="Altura OS is not Android. Android apps run in Waydroid, a container. Its first setup "
                        "downloads Android system images (LineageOS-based, about 1 GB) after you confirm.")
        g2.add(status_row("Waydroid", wd["installed"], "Installed", "Not installed"))
        if wd["installed"]:
            ir = status_row("Android system images", wd["initialised"], "Downloaded and set up",
                            "Not downloaded yet")
            if not wd["initialised"]:
                b = Gtk.Button(label="Set up...", valign=Gtk.Align.CENTER)
                b.add_css_class("suggested-action")
                b.connect("clicked", self._waydroid_setup)
                ir.add_suffix(b)
            else:
                b = Gtk.Button(label="Open Android", valign=Gtk.Align.CENTER)
                b.connect("clicked", lambda *_a: spawn(["waydroid", "show-full-ui"]))
                ir.add_suffix(b)
            g2.add(ir)
        self.apps_page.add(g2)
        self._apps_groups.append(g2)

        fp = appsupport.flatpak_status()
        g3 = Adw.PreferencesGroup(title="Flathub", description="Linux apps from Flathub, installed with Flatpak.")
        g3.add(status_row("Flatpak", fp["installed"], "Installed", "Not installed"))
        if fp["installed"]:
            fr = status_row("Flathub", fp["flathub"], "Added", "Not added")
            b = Gtk.Button(label="Browse Flathub" if fp["flathub"] else "Add Flathub", valign=Gtk.Align.CENTER)
            b.connect("clicked", self._flathub)
            fr.add_suffix(b)
            g3.add(fr)
        self.apps_page.add(g3)
        self._apps_groups.append(g3)

    def _waydroid_setup(self, _b):
        dlg = Adw.MessageDialog(transient_for=self, heading="Download Android system images?",
                                body="Waydroid will download its Android system images (LineageOS-based, about "
                                     "1 GB) from the Waydroid download servers and set them up. You will be "
                                     "asked for the administrator password.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("go", "Download")
        dlg.set_response_appearance("go", Adw.ResponseAppearance.SUGGESTED)

        def resp(_d, r):
            if r != "go":
                return
            self.toast("Downloading Android system images... this can take a while")
            run_async(["pkexec", "waydroid", "init"], lambda rc, out: (
                self.toast("Android app support is ready" if rc == 0 else "Android setup failed"),
                self._fill_apps()))
        dlg.connect("response", resp)
        dlg.present()

    def _flathub(self, _b):
        if appsupport.flatpak_status()["flathub"]:
            if os.path.exists("/usr/share/applications/org.gnome.Software.desktop"):
                spawn(["gnome-software", "--mode=overview"])
            else:
                spawn(["xdg-open", "https://flathub.org/"])
            return
        run_async(["flatpak", "remote-add", "--user", "--if-not-exists", "flathub",
                   "https://dl.flathub.org/repo/flathub.flatpakrepo"],
                  lambda rc, out: (self.toast("Flathub added" if rc == 0 else "Could not add Flathub"),
                                   self._fill_apps()))

    # ---- About ---------------------------------------------------------------------------------
    def build_about(self):
        info = sysinfo.collect()
        page = Adw.PreferencesPage()
        head = Adw.PreferencesGroup()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER, margin_top=12)
        img = Gtk.Image.new_from_icon_name("altura")
        img.set_pixel_size(112)
        box.append(img)
        t = Gtk.Label(label=info["name"])
        t.add_css_class("about-title")
        box.append(t)
        v = Gtk.Label(label=f"Version {info['version'] or 'unknown'} - shell {VERSION}")
        v.add_css_class("dim-label")
        box.append(v)
        head.add(box)
        page.add(head)
        g = Adw.PreferencesGroup(title="This PC")
        brand = info["brand"]
        if brand.get("vendor") or brand.get("product"):
            g.add(row("Device", " ".join(x for x in (brand.get("vendor"), brand.get("product")) if x),
                      "computer-symbolic"))
            src = brand.get("logo_source")
            if src:
                g.add(row("Boot logo", "Maker logo read from this PC's firmware" if src == "bgrt"
                          else "Altura OS logo (no firmware logo found)", "image-x-generic-symbolic"))
        g.add(row("Processor", info["cpu"], "system-run-symbolic"))
        g.add(row("Memory", info["memory"], "drive-harddisk-symbolic"))
        g.add(row("Computer name", info["hostname"], "network-workgroup-symbolic"))
        page.add(g)
        g2 = Adw.PreferencesGroup(title="Software")
        osr = info["os_release"]
        g2.add(row("Operating system", info["name"]))
        g2.add(row("Kernel", info["kernel"]))
        g2.add(row("Architecture", info["machine"]))
        if "debian" in osr.get("ID_LIKE", "").split() or osr.get("ID") == "debian":
            g2.add(row("Package base", "Debian 13 (trixie) packages"))
        g2.add(row("Desktop", f"altura-shell {VERSION} on labwc (Wayland)"))
        page.add(g2)
        return page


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
    try:
        prov.load_from_string(css)
    except (AttributeError, GLib.Error):
        try:
            prov.load_from_data(css.encode())
        except GLib.Error:
            pass


def page_from_args(args):
    """The --page=<key> value from a command line (None if absent)."""
    page = None
    for a in args[1:]:
        if a.startswith("--page="):
            page = a.split("=", 1)[1]
    return page


def main(argv=None):
    argv = sys.argv if argv is None else argv
    if "--version" in argv[1:]:
        print(VERSION)
        return 0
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
        try:
            prov.load_from_string(CSS)
        except AttributeError:
            prov.load_from_data(CSS.encode())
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

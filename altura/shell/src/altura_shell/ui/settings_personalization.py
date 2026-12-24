"""Settings > Personalization: wallpaper, dark/light, accent colour, taskbar & Start, tablet layout and
the boot animation logo (/run/altura/brand.json, altura-set-boot-logo)."""
import os

from gi.repository import Adw, Gdk, GdkPixbuf, GLib, Gtk

from . import settings_common as c
from .. import config, session
from ..sysconf import brand

ACCENT_NAMES = {"sky": "Sky", "cyan": "Cyan", "violet": "Violet", "rose": "Rose", "mint": "Mint", "amber": "Amber"}


class PersonalizationPage:
    def __init__(self, win):
        self.win = win
        self.page = Adw.PreferencesPage()
        self.page.add(self._wallpaper())
        self.page.add(self._colours())
        self.page.add(self._taskbar())
        self.page.add(self._boot())

    # ---- wallpaper -------------------------------------------------------------------------------
    def _wallpaper(self):
        g = c.group("Wallpaper", "Original Altura OS glass wallpapers, or any picture.")
        self.wp_flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                                   min_children_per_line=2, column_spacing=8, row_spacing=8, homogeneous=True)
        g.add(self.wp_flow)
        choose = Gtk.Button(label="Choose a picture...", halign=Gtk.Align.START, margin_top=8)
        choose.add_css_class("pill")
        choose.connect("clicked", lambda *_a: c.file_dialog(self.win, "Choose a wallpaper",
                                                            ("image/jpeg", "image/png", "image/webp"),
                                                            self._set_wallpaper))
        g.add(choose)
        self._fill_wallpapers()
        return g

    def _fill_wallpapers(self):
        child = self.wp_flow.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.wp_flow.remove(child)
            child = nxt
        w, h = 1920, 1080
        disp = Gdk.Display.get_default()
        mon = disp.get_monitors() if disp else None
        if mon is not None and mon.get_n_items():
            geo = mon.get_item(0).get_geometry()
            w, h = geo.width, geo.height
        current = os.path.realpath(self.win.cfg["wallpaper"])
        designs = session.wallpaper_designs()
        for design, paths in designs.items():
            path = session.pick_variant(paths, w, h)
            self.wp_flow.append(self._thumb(path, design, current in [os.path.realpath(p) for p in paths],
                                            session.pick_variant(paths, 1920, 1080)))
        if not designs and os.path.isfile(self.win.cfg["wallpaper"]):
            self.wp_flow.append(self._thumb(self.win.cfg["wallpaper"], "Current", True))

    def _thumb(self, path, label, selected, thumb_path=None):
        b = Gtk.Button(tooltip_text=label.replace("-", " ").title())
        b.add_css_class("wallpaper-button")
        b.add_css_class("flat")
        if selected:
            b.add_css_class("selected")
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(thumb_path or path, 220, 124, False)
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
        def done(r):
            self.win.toast("Wallpaper changed" if r.ok else "Could not change the wallpaper")
            self.win.cfg = config.load()
            self._fill_wallpapers()
        c.run(self.win, ["altura-shellctl", "wallpaper", path], done)

    # ---- colours ---------------------------------------------------------------------------------
    def _colours(self):
        g = c.group("Colours")
        g.add(c.switch_row("Dark mode", "Dark panels and apps. Altura OS is dark by default.",
                           self.win.cfg["color_scheme"] == "dark", self._on_dark))
        acc_row = Adw.ActionRow(title="Accent colour", subtitle="Used by the taskbar, Start menu and apps")
        box = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        first = None
        for name, hexv in config.ACCENTS.items():
            b = Gtk.ToggleButton(tooltip_text=ACCENT_NAMES.get(name, name))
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
            b.set_active(self.win.cfg["accent"] == name)
            b.connect("toggled", lambda btn, n=name: btn.get_active() and self._on_accent(n))
            box.append(b)
        acc_row.add_suffix(box)
        g.add(acc_row)
        return g

    def _on_dark(self, on):
        scheme = "dark" if on else "light"
        self.win.save(color_scheme=scheme)
        Adw.StyleManager.get_default().set_color_scheme(
            Adw.ColorScheme.FORCE_DARK if on else Adw.ColorScheme.FORCE_LIGHT)
        c.run(self.win, ["altura-shellctl", "apply-appearance"])

    def _on_accent(self, name):
        from ..settings_app import apply_accent_css
        self.win.save(accent=name)
        apply_accent_css(name)
        c.run(self.win, ["altura-shellctl", "apply-appearance"])

    # ---- taskbar & Start -------------------------------------------------------------------------
    def _taskbar(self):
        g = c.group("Taskbar & Start", "Pin apps by right-clicking them in the taskbar or the Start menu.")
        modes = ["auto", "on", "off"]
        g.add(c.combo_row("Tablet layout", "Bigger taskbar and a full-screen Start menu",
                          ["Automatic", "Always on", "Off"], modes.index(self.win.cfg["tablet_mode"]),
                          lambda i: (self.win.save(tablet_mode=modes[i]), self.win.toast("Tablet layout updated"))))
        g.add(c.switch_row("24-hour clock", "Clock in the taskbar", self.win.cfg.get("clock_24h", True),
                           lambda on: self.win.save(clock_24h=on)))

        def reset():
            base = config.load([config.SYSTEM_DEFAULTS, config.ADMIN_OVERRIDES])
            self.win.save(taskbar_pinned=base["taskbar_pinned"], start_pinned=base["start_pinned"])
            self.win.toast("Pinned apps reset")
        g.add(c.button_row("Pinned apps", "Put back the pinned apps Altura OS started with", "Reset", reset,
                           "view-pin-symbolic"))
        return g

    # ---- boot animation --------------------------------------------------------------------------
    def _boot(self):
        g = c.group("Boot animation", "The glass animation shown while the PC starts can show this PC's logo, "
                                      "its maker and model name, or a picture you choose.")
        info = brand.read()
        title, text = brand.explain(info)
        self.boot_row = c.row("Logo shown at the last start", title, "image-x-generic-symbolic")
        g.add(self.boot_row)
        expl = Gtk.Label(label=text, wrap=True, xalign=0, margin_top=10, margin_bottom=4, margin_start=4)
        expl.add_css_class("dim-label")
        if info:
            fw = brand.firmware_label(info.get("firmware"))
            device = " ".join(x for x in (info.get("vendor"), info.get("product")) if x)
            g.add(c.row("Firmware", fw + (f" - {device}" if device else ""), "computer-symbolic"))
        g.add(expl)
        btns = Gtk.Box(spacing=8, margin_top=8)
        pick = Gtk.Button(label="Use a picture...")
        pick.add_css_class("pill")
        pick.connect("clicked", lambda *_a: c.file_dialog(self.win, "Choose a boot logo",
                                                          ("image/png", "image/jpeg", "image/bmp"),
                                                          self._set_logo))
        reset = Gtk.Button(label="Use the PC's logo or name")
        reset.add_css_class("pill")
        reset.connect("clicked", lambda *_a: self._run_logo(brand.reset_logo_argv(),
                                                            "The boot animation uses the PC's logo or name again."))
        btns.append(pick)
        btns.append(reset)
        g.add(btns)
        if not os.path.exists(brand.SET_LOGO_HELPER):
            pick.set_sensitive(False)
            reset.set_sensitive(False)
            note = Gtk.Label(label="Changing the logo needs altura-set-boot-logo, which is not installed.",
                             xalign=0, wrap=True, margin_top=6)
            note.add_css_class("dim-label")
            g.add(note)
        return g

    def _set_logo(self, path):
        try:
            argv = brand.set_logo_argv(path)
        except ValueError as exc:
            self.win.toast(str(exc))
            return
        self._run_logo(argv, "Saved. The picture is shown from the next start.")

    def _run_logo(self, argv, ok_text):
        def done(r):
            if r.ok:
                self.win.toast(ok_text)
                return
            dlg = Adw.MessageDialog(transient_for=self.win, heading="The boot logo was not changed",
                                    body=(r.err or r.out or "altura-set-boot-logo failed.").strip()[:800])
            dlg.add_response("ok", "OK")
            dlg.present()
        c.run(self.win, argv, done, timeout=600)


def build_page(win):
    return PersonalizationPage(win).page

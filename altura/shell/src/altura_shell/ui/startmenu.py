"""Start menu: search, pinned grid, all apps, user and power menu.

The phone layout reuses it as the home screen: StartMenu(shell, columns=4, home=True) puts it on the
background layer (under app windows), always in tablet mode, with the wallpaper behind the grid; hiding
it only resets it to the pinned grid, and the power button opens shell.power_menu."""
import os
import pwd

from gi.repository import Gdk, GLib, Gtk, Pango

from .. import config, power, search
from .base import Flyout, icon_image, symbolic

COLUMNS = 6


def user_display_name():
    try:
        pw = pwd.getpwuid(os.getuid())
        gecos = (pw.pw_gecos or "").split(",")[0].strip()
        return gecos or pw.pw_name
    except KeyError:
        return os.environ.get("USER", "User")


class StartMenu(Flyout):
    def __init__(self, shell, columns=None, home=False):
        self.columns = columns
        self.home = home
        super().__init__(shell, "altura-home" if home else "altura-start", Gtk.Align.CENTER, Gtk.Align.END,
                         dim=not home, keyboard="on_demand" if home else "exclusive")
        if home:
            self._make_home()
        self.card.set_spacing(12)
        self.entry = Gtk.SearchEntry(placeholder_text="Search apps, settings and files")
        self.entry.add_css_class("search")
        self.entry.connect("search-changed", self._on_search)
        self.entry.connect("activate", self._on_activate)
        self.entry.connect("stop-search", lambda *_a: self.hide())
        down = Gtk.EventControllerKey()
        down.connect("key-pressed", self._entry_key)
        self.entry.add_controller(down)
        self.card.append(self.entry)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=120,
                               vexpand=True)
        self.card.append(self.stack)

        # home: pinned grid
        home = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        head = Gtk.Box()
        t = Gtk.Label(label="Pinned", xalign=0, hexpand=True)
        t.add_css_class("section-title")
        head.append(t)
        all_btn = Gtk.Button()
        all_btn.add_css_class("pill-button")
        ab = Gtk.Box(spacing=6)
        ab.append(Gtk.Label(label="All apps"))
        ab.append(symbolic("go-next-symbolic", 14))
        all_btn.set_child(ab)
        all_btn.connect("clicked", lambda *_a: self.stack.set_visible_child_name("all"))
        head.append(all_btn)
        home.append(head)
        first = columns or COLUMNS
        self.grid = Gtk.FlowBox(max_children_per_line=first, min_children_per_line=first,
                                selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                                row_spacing=4, column_spacing=4, valign=Gtk.Align.START)
        sc = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc.set_child(self.grid)
        home.append(sc)
        self.stack.add_named(home, "home")

        # all apps
        allp = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        head2 = Gtk.Box()
        t2 = Gtk.Label(label="All apps", xalign=0, hexpand=True)
        t2.add_css_class("section-title")
        head2.append(t2)
        back = Gtk.Button()
        back.add_css_class("pill-button")
        bb = Gtk.Box(spacing=6)
        bb.append(symbolic("go-previous-symbolic", 14))
        bb.append(Gtk.Label(label="Back"))
        back.set_child(bb)
        back.connect("clicked", lambda *_a: self.stack.set_visible_child_name("home"))
        head2.append(back)
        allp.append(head2)
        self.all_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.all_list.add_css_class("transparent")
        self.all_list.connect("row-activated", self._row_activated)
        sc2 = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc2.set_child(self.all_list)
        allp.append(sc2)
        self.stack.add_named(allp, "all")

        # search results
        res = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.res_title = Gtk.Label(label="Best match", xalign=0)
        self.res_title.add_css_class("section-title")
        res.append(self.res_title)
        self.res_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.res_list.connect("row-activated", self._row_activated)
        sc3 = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc3.set_child(self.res_list)
        res.append(sc3)
        self.no_results = Gtk.Label(label="No apps match your search.", xalign=0, visible=False)
        self.no_results.add_css_class("dim")
        res.append(self.no_results)
        self.stack.add_named(res, "search")

        # user bar
        ub = Gtk.Box(spacing=8)
        ub.add_css_class("user-bar")
        user = Gtk.Box(spacing=10, hexpand=True)
        user.append(symbolic("avatar-default-symbolic", 30))
        user.append(Gtk.Label(label=user_display_name(), xalign=0))
        ub.append(user)
        settings_btn = Gtk.Button(tooltip_text="Altura OS Settings")
        settings_btn.add_css_class("tray-button")
        settings_btn.set_child(symbolic("emblem-system-symbolic", 18))
        settings_btn.connect("clicked", lambda *_a: (self.hide(), shell.open_settings()))
        ub.append(settings_btn)
        if home:
            # phone: Power off / Restart / boot targets in the power sheet (flyouts.PowerMenu)
            self.power_btn = Gtk.Button(tooltip_text="Power")
            self.power_btn.add_css_class("tray-button")
            self.power_btn.set_child(symbolic("system-shutdown-symbolic", 18))
            self.power_btn.connect("clicked", lambda *_a: shell.power_menu.show())
        else:
            self.power_btn = Gtk.MenuButton(tooltip_text="Power", direction=Gtk.ArrowType.UP)
            self.power_btn.add_css_class("tray-button")
            self.power_btn.set_child(symbolic("system-shutdown-symbolic", 18))
            self.power_btn.set_popover(self._power_popover())
        ub.append(self.power_btn)
        self.card.append(ub)
        self._results = []
        self.set_tablet(False)

    # ---- home screen (phone layout) ------------------------------------------------------------
    def _make_home(self):
        from gi.repository import Gtk4LayerShell as LayerShell
        LayerShell.set_layer(self.win, LayerShell.Layer.BACKGROUND)
        root = self.win.get_child()
        root.add_css_class("phone-home")
        catcher = root.get_child()
        catcher.add_css_class("phone-home-bg")
        self.wallpaper = Gtk.Picture(hexpand=True, vexpand=True, can_shrink=True)
        try:
            self.wallpaper.set_content_fit(Gtk.ContentFit.COVER)
        except AttributeError:  # GTK < 4.8
            self.wallpaper.set_keep_aspect_ratio(False)
        catcher.append(self.wallpaper)
        self._wallpaper_path = None
        self.set_wallpaper(self.shell.cfg.get("wallpaper"))

    def set_wallpaper(self, path):
        if not self.home or path == self._wallpaper_path:
            return
        self._wallpaper_path = path
        if path and os.path.isfile(path):
            self.wallpaper.set_filename(path)
        else:
            self.wallpaper.set_paintable(None)

    # ---- sizing --------------------------------------------------------------------------------
    def set_tablet(self, tablet):
        tablet = tablet or self.home
        self.tablet = tablet
        if tablet:
            self.card.set_halign(Gtk.Align.FILL)
            self.card.set_valign(Gtk.Align.FILL)
            self.card.set_size_request(-1, -1)
            if self.columns:
                self.grid.set_min_children_per_line(self.columns)
            self.grid.set_max_children_per_line(self.columns or 8)
        else:
            self.card.set_halign(Gtk.Align.CENTER)
            self.card.set_valign(Gtk.Align.END)
            self.card.set_size_request(660, 640)
            if self.columns:
                self.grid.set_min_children_per_line(self.columns)
            self.grid.set_max_children_per_line(self.columns or COLUMNS)

    # ---- content -------------------------------------------------------------------------------
    def rebuild(self):
        shell = self.shell
        if self.home:
            self.set_wallpaper(shell.cfg.get("wallpaper"))
        child = self.grid.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.grid.remove(child)
            child = nxt
        for entry in config.resolve_pinned(shell.cfg["start_pinned"], shell.apps):
            self.grid.append(self._tile(entry))
        self.all_list.remove_all()
        letter = None
        for entry in shell.apps:
            first = (entry.name[:1] or "#").upper()
            first = first if first.isalpha() else "#"
            if first != letter:
                letter = first
                hdr = Gtk.ListBoxRow(activatable=False, selectable=False)
                lab = Gtk.Label(label=letter, xalign=0)
                lab.add_css_class("letter-header")
                hdr.set_child(lab)
                self.all_list.append(hdr)
            self.all_list.append(self._row(entry))

    def _tile(self, entry):
        btn = Gtk.Button(tooltip_text=entry.comment or entry.name)
        btn.add_css_class("flat-tile")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.add_css_class("app-tile")
        box.append(icon_image(entry.icon, 44 if self.home else (56 if self.tablet else 40)))
        lab = Gtk.Label(label=entry.name, max_width_chars=8 if self.home else 11, ellipsize=Pango.EllipsizeMode.END,
                        justify=Gtk.Justification.CENTER)
        box.append(lab)
        btn.set_child(box)
        btn.connect("clicked", lambda *_a: self._launch(entry))
        self._add_context(btn, entry)
        return btn

    def _row(self, entry):
        row = Gtk.ListBoxRow()
        row.entry = entry
        box = Gtk.Box(spacing=12)
        box.add_css_class("app-row")
        box.append(icon_image(entry.icon, 32))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        texts.append(Gtk.Label(label=entry.name, xalign=0, ellipsize=Pango.EllipsizeMode.END))
        if entry.generic_name or entry.comment:
            sub = Gtk.Label(label=entry.generic_name or entry.comment, xalign=0,
                            ellipsize=Pango.EllipsizeMode.END, max_width_chars=60)
            sub.add_css_class("dim")
            texts.append(sub)
        box.append(texts)
        row.set_child(box)
        self._add_context(row, entry)
        return row

    def _add_context(self, widget, entry):
        click = Gtk.GestureClick(button=3)
        click.connect("released", lambda *_a: self._context(widget, entry))
        widget.add_controller(click)

    def _context(self, widget, entry):
        shell = self.shell
        pop = Gtk.Popover(has_arrow=False)
        pop.set_parent(widget)
        pop.connect("closed", lambda p: GLib.idle_add(p.unparent))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.add_css_class("altura")

        def item(label, cb):
            b = Gtk.Button(label=label)
            b.add_css_class("flat-tile")
            b.connect("clicked", lambda *_a: (pop.popdown(), cb()))
            box.append(b)
        sp, tp = shell.cfg["start_pinned"], shell.cfg["taskbar_pinned"]
        if entry.id in sp:
            item("Unpin from Start", lambda: shell.update_cfg(start_pinned=config.unpin(sp, entry.id)))
        else:
            item("Pin to Start", lambda: shell.update_cfg(start_pinned=config.pin(sp, entry.id)))
        if entry.id in tp:
            item("Unpin from taskbar", lambda: shell.update_cfg(taskbar_pinned=config.unpin(tp, entry.id)))
        else:
            item("Pin to taskbar", lambda: shell.update_cfg(taskbar_pinned=config.pin(tp, entry.id)))
        pop.set_child(box)
        pop.popup()

    def _power_popover(self):
        pop = Gtk.Popover(has_arrow=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.add_css_class("altura")
        for action in power.ACTIONS:
            b = Gtk.Button()
            b.add_css_class("flat-tile")
            row = Gtk.Box(spacing=12)
            row.add_css_class("power-item")
            row.append(symbolic(power.ICONS[action], 16))
            row.append(Gtk.Label(label=power.LABELS[action], xalign=0))
            b.set_child(row)
            b.connect("clicked", lambda _b, a=action: (pop.popdown(), self.hide(), self.shell.power(a)))
            box.append(b)
        pop.set_child(box)
        return pop

    # ---- search --------------------------------------------------------------------------------
    def _on_search(self, entry):
        text = entry.get_text().strip()
        if not text:
            self.stack.set_visible_child_name("home")
            return
        self.stack.set_visible_child_name("search")
        self.res_list.remove_all()
        self._results = search.rank(self.shell.apps, text, self.shell.cfg.get("usage", {}), limit=30)
        for e in self._results:
            self.res_list.append(self._row(e))
        self.no_results.set_visible(not self._results)
        self.res_title.set_visible(bool(self._results))
        first = self.res_list.get_row_at_index(0)
        if first is not None:
            self.res_list.select_row(first)

    def _on_activate(self, _entry):
        row = self.res_list.get_selected_row()
        if row is not None and getattr(row, "entry", None):
            self._launch(row.entry)
        elif self._results:
            self._launch(self._results[0])

    def _entry_key(self, _ctl, keyval, _code, _state):
        if keyval in (Gdk.KEY_Down, Gdk.KEY_Up) and self.stack.get_visible_child_name() == "search":
            row = self.res_list.get_selected_row()
            idx = row.get_index() if row else -1
            idx = idx + (1 if keyval == Gdk.KEY_Down else -1)
            nxt = self.res_list.get_row_at_index(max(0, idx))
            if nxt is not None:
                self.res_list.select_row(nxt)
            return True
        return False

    def _row_activated(self, _lb, row):
        if getattr(row, "entry", None):
            self._launch(row.entry)

    def _launch(self, entry):
        self.hide()
        self.shell.launch(entry)

    # ---- show/hide -----------------------------------------------------------------------------
    def show(self, search=False):
        if self.home:
            self.on_show()
            self.win.set_visible(True)
            self.win.present()
            self.visible = True
            if search:
                self.entry.grab_focus()
            return
        super().show()
        self.entry.grab_focus()

    def hide(self):
        if self.home:
            # the home screen never goes away; it goes back to the pinned grid
            self.on_show()
            return
        super().hide()

    def on_show(self):
        self.entry.set_text("")
        self.stack.set_visible_child_name("home")
        if isinstance(self.power_btn, Gtk.MenuButton):
            self.power_btn.popdown()

    def on_key(self, keyval):
        ch = Gdk.keyval_to_unicode(keyval)
        if ch and chr(ch).isprintable() and not self.entry.has_focus():
            self.entry.grab_focus()
            self.entry.set_text(self.entry.get_text() + chr(ch))
            self.entry.set_position(-1)
            return True
        return False

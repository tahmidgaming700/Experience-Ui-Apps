"""Settings > Devices: printers, mouse & touchpad (labwc libinput), keyboard layouts, tablet & touch."""
from gi.repository import Adw, GLib, Gtk

from . import settings_common as c
from .. import devices
from ..sysconf import inputcfg, read_text, timeloc

HELPER = "/usr/libexec/altura/altura-settings-helper"


def _printers(win):
    g = c.group("Printers & scanners")
    if c.have("system-config-printer"):
        g.add(c.button_row("Printers", "Add, remove and set up printers", "Open",
                           lambda: win.runner.spawn(["system-config-printer"]), "printer-symbolic"))
    else:
        g.add(c.button_row("Printers", "Printers are managed by CUPS in the web browser (localhost:631)",
                           "Open", lambda: c.open_uri(win, "http://localhost:631/printers/"), "printer-symbolic"))
    return g


def _mouse(win):
    g = c.group("Mouse & touchpad", "Saved in ~/.config/labwc/rc.xml and applied at once.")
    cur = inputcfg.read_settings(inputcfg.load_text())
    state = dict(cur)

    def save(**ch):
        state.update(ch)

        def work():
            inputcfg.save(state)
            return win.runner.run(inputcfg.reconfigure_argv(), timeout=10)
        c.in_thread(work, lambda r: win.toast("Saved" if getattr(r, "ok", False)
                                              else "Saved; applies at next sign-in"))
    g.add(c.switch_row("Tap to click", "Tap the touchpad instead of pressing it", cur["tap"],
                       lambda on: save(tap=on)))
    g.add(c.switch_row("Natural scrolling", "Content moves with your fingers, like on a phone",
                       cur["natural_scroll"], lambda on: save(natural_scroll=on)))
    sp = Adw.ActionRow(title="Pointer speed")
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -1.0, 1.0, 0.1)
    scale.set_value(cur["pointer_speed"])
    scale.set_size_request(240, -1)
    scale.set_valign(Gtk.Align.CENTER)
    scale.add_mark(0.0, Gtk.PositionType.BOTTOM, None)
    pending = {"id": 0}

    def changed(s):
        if pending["id"]:
            GLib.source_remove(pending["id"])

        def fire():
            pending["id"] = 0
            save(pointer_speed=round(s.get_value(), 2))
            return False
        pending["id"] = GLib.timeout_add(400, fire)
    scale.connect("value-changed", changed)
    sp.add_prefix(Gtk.Label(label="Slow"))
    sp.add_suffix(scale)
    sp.add_suffix(Gtk.Label(label="Fast"))
    g.add(sp)
    return g


class KeyboardGroup:
    """Keyboard layouts (up to 4). Written to /etc/default/keyboard by the helper; next sign-in."""

    def __init__(self, win):
        self.win = win
        self.group = c.group("Keyboard", "Layouts apply to the desktop at the next sign-in. With several layouts, "
                                         "switch with Alt+Shift. Needs the administrator password.")
        self.layouts, self.variants = timeloc.keyboard_layouts()
        layout, variant = timeloc.current_keyboard(read_text("/etc/default/keyboard"))
        lays = layout.split(",")
        vars_ = variant.split(",") if variant else [""] * len(lays)
        vars_ += [""] * (len(lays) - len(vars_))
        self.current = list(zip(lays, vars_))
        self.rows = []
        self.fill()

    def label(self, lay, var):
        name = self.layouts.get(lay, lay)
        return name + (f" ({self.variants.get(lay, {}).get(var, var)})" if var else "")

    def fill(self, pending=False):
        c.clear_group(self.group, self.rows)
        for idx, (lay, var) in enumerate(self.current):
            r = c.row(self.label(lay, var), ("Main layout" if idx == 0 else f"Layout {idx + 1}")
                      + (" - from the next sign-in" if pending else ""), "input-keyboard-symbolic")
            if self.layouts:
                r.add_suffix(c.button("Change", lambda idx=idx: choose_layout(
                    self.win, self.layouts, self.variants, lambda lv, idx=idx: self.replace(idx, lv)),
                    icon="document-edit-symbolic"))
            if len(self.current) > 1:
                r.add_suffix(c.button("Remove", lambda idx=idx: self.save(
                    [x for k, x in enumerate(self.current) if k != idx]), icon="list-remove-symbolic"))
            self.group.add(r)
            self.rows.append(r)
        if self.layouts and len(self.current) < 4:
            add = c.button_row("Add a layout", "For typing in another language", "Add...",
                               lambda: choose_layout(self.win, self.layouts, self.variants,
                                                     lambda lv: self.save(self.current + [lv])),
                               "list-add-symbolic")
            self.group.add(add)
            self.rows.append(add)
        if not self.layouts:
            r = c.row("Layouts cannot be changed here", "The keyboard layout list (xkb-data) is not installed.")
            self.group.add(r)
            self.rows.append(r)

    def replace(self, idx, lv):
        new = list(self.current)
        new[idx] = lv
        self.save(new)

    def save(self, new):
        if not new or len(new) > 4 or len(set(new)) != len(new):
            self.win.toast("That layout is already in the list")
            return
        argv = timeloc.keyboard_argv(HELPER, new)

        def done(r):
            if r.ok:
                self.current = new
                self.fill(pending=True)
                self.win.toast("Keyboard layouts saved. They apply at the next sign-in.")
            else:
                self.win.toast(f"Not changed: {c.error_text(r)}")
        c.run(self.win, argv, done, timeout=300)


def choose_layout(win, layouts, variants, on_choose):
    """Searchable layout list; on_choose((layout, variant))."""
    items = [(d, k, "") for k, d in layouts.items() if k != "custom"]
    for lay, vs in variants.items():
        for v, d in vs.items():
            items.append((f"{layouts.get(lay, lay)} - {d}", lay, v))
    items.sort(key=lambda t: t[0].lower())
    dlg = Adw.Window(transient_for=win, modal=True, default_width=460, default_height=560,
                     title="Keyboard layout")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    tv = Adw.ToolbarView(content=box)
    tv.add_top_bar(Adw.HeaderBar())
    entry = Gtk.SearchEntry(placeholder_text="Search layouts", margin_start=12, margin_end=12, margin_top=6,
                            margin_bottom=6)
    lb = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
    lb.add_css_class("navigation-sidebar")
    for label, lay, var in items:
        row = Gtk.ListBoxRow()
        row.data = (label, lay, var)
        row.set_child(Gtk.Label(label=label, xalign=0, margin_start=8, margin_top=6, margin_bottom=6,
                                ellipsize=3))
        lb.append(row)
    lb.set_filter_func(lambda row: entry.get_text().lower() in row.data[0].lower())
    entry.connect("search-changed", lambda *_a: lb.invalidate_filter())
    box.append(entry)
    box.append(Gtk.ScrolledWindow(vexpand=True, child=lb))
    use = Gtk.Button(label="Use this layout", margin_start=12, margin_end=12, margin_top=6, margin_bottom=12)
    use.add_css_class("suggested-action")
    use.add_css_class("pill")
    box.append(use)
    dlg.set_content(tv)

    def go(*_a):
        row = lb.get_selected_row()
        if row is None:
            return
        dlg.close()
        on_choose((row.data[1], row.data[2]))
    use.connect("clicked", go)
    lb.connect("row-activated", go)
    dlg.present()
    return dlg


def _tablet(win):
    g = c.group("Tablet & touch", "Bigger touch targets in the taskbar and Start menu, a full-screen Start menu "
                                  "and an on-screen keyboard button.")
    modes = ["auto", "on", "off"]
    g.add(c.combo_row("Tablet layout", "Automatic: on when there is a touchscreen and no keyboard",
                      ["Automatic", "Always on", "Off"], modes.index(win.cfg["tablet_mode"]),
                      lambda i: (win.save(tablet_mode=modes[i]), win.toast("Tablet layout updated"))))
    devs = devices.read_input_devices()
    s = devices.input_summary(devs)
    g.add(c.row("Touchscreens", ", ".join(s["touchscreens"]) or "None found", "input-tablet-symbolic"))
    g.add(c.row("Keyboards", ", ".join(s["keyboards"]) or "None found", "input-keyboard-symbolic"))
    g.add(c.row("Automatic choice", "Tablet layout" if devices.auto_tablet(devs) else "Desktop layout",
                "computer-symbolic"))
    return g


def build_page(win):
    return c.page(_mouse(win), KeyboardGroup(win).group, _printers(win), _tablet(win))

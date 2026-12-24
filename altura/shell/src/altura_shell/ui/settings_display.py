"""Settings > Display: resolution, refresh rate, scale and rotation per screen (wlr-randr), with a
15-second "Keep these settings?" revert; brightness (brightnessctl); night light (wlsunset)."""
from gi.repository import Adw, GLib, Gtk

from . import settings_common as c
from .. import display as legacy_display
from ..sysconf import displaycfg as dc, prefs, sessionhelpers

REVERT_SECONDS = 15


class DisplayPage:
    def __init__(self, win):
        self.win = win
        self.page = Adw.PreferencesPage()
        self.screens = c.group("Screens", "Changes apply at once. You have 15 seconds to keep them; "
                                          "otherwise the previous settings come back.")
        self.page.add(self.screens)
        self.screen_rows = []
        self.outputs = []
        self._add_brightness()
        self._add_night_light()
        self.load()

    # ---- screens ---------------------------------------------------------------------------------
    def load(self):
        def work():
            r = self.win.runner.run(legacy_display.list_argv(), timeout=10)
            outs = dc.parse_json(r.out) if r.ok else None
            if outs is None:
                r = self.win.runner.run(legacy_display.list_text_argv(), timeout=10)
                outs = dc.parse_text(r.out) if r.ok else []
            return outs
        c.clear_group(self.screens, self.screen_rows)
        sp = c.spinner_row("Screens")
        self.screens.add(sp)
        self.screen_rows.append(sp)
        c.in_thread(work, self.show)

    def show(self, outs):
        c.clear_group(self.screens, self.screen_rows)
        self.outputs = outs if isinstance(outs, list) else []
        if not self.outputs:
            r = c.row("No screens found", "wlr-randr could not list the screens of this session.",
                      "video-display-symbolic")
            self.screens.add(r)
            self.screen_rows.append(r)
            return
        for o in self.outputs:
            self._add_output(o)

    def _add_output(self, o):
        title = o["name"] + (f" - {o['description']}" if o["description"] else "")
        exp = Adw.ExpanderRow(title=GLib.markup_escape_text(title))
        exp.add_prefix(Gtk.Image.new_from_icon_name("video-display-symbolic"))
        cur = dc.current_mode(o)
        sub = f"{cur['width']} x {cur['height']}" + (f", {cur['refresh']:.0f} Hz" if cur and cur["refresh"] else "") \
            if cur else "Mode unknown"
        exp.set_subtitle(GLib.markup_escape_text(sub + f", scale {int(round(o['scale'] * 100))}%"
                                                 + ("" if o["enabled"] else " (off)")))
        exp.set_expanded(len(self.outputs) == 1)
        sizes = dc.resolutions(o) or ([(cur["width"], cur["height"])] if cur else [])
        state = dc.state_of(o)
        cur_size = (cur["width"], cur["height"]) if cur else (sizes[0] if sizes else None)
        res_row = c.combo_row("Resolution", "", [dc.resolution_label(s, o) for s in sizes],
                              sizes.index(cur_size) if cur_size in sizes else 0, lambda i: None)
        rates = dc.refresh_rates(o, cur_size) if cur_size else []
        rate_row = c.combo_row("Refresh rate", "", [f"{r:.2f} Hz" for r in rates] or ["Default"],
                               rates.index(round(cur["refresh"], 3)) if cur and round(cur["refresh"], 3) in rates
                               else 0, lambda i: None)
        scale_row = c.combo_row("Scale", "Makes text, apps and controls bigger",
                                [f"{int(s * 100)}%" for s in dc.SCALES], dc.SCALES.index(state["scale"]),
                                lambda i: None)
        rot_keys = [k for k, _l in dc.ROTATIONS]
        rot_row = c.combo_row("Orientation", "", [label for _k, label in dc.ROTATIONS],
                              rot_keys.index(state["transform"]) if state["transform"] in rot_keys else 0,
                              lambda i: None)
        apply_btn = c.button("Apply", lambda: None, suggested=True)
        act = Adw.ActionRow(title="Apply these settings")
        act.add_suffix(apply_btn)
        for r in (res_row, rate_row, scale_row, rot_row, act):
            exp.add_row(r)

        def size_changed(i):
            if not sizes:
                return
            new_rates = dc.refresh_rates(o, sizes[i])
            rate_row.set_model(Gtk.StringList.new([f"{r:.2f} Hz" for r in new_rates] or ["Default"]))
            c.set_combo_quiet(rate_row, 0)
            rate_row._rates = new_rates
        rate_row._rates = rates
        res_row.connect("notify::selected", lambda w, _p: size_changed(w.get_selected()))

        def apply():
            size = sizes[res_row.get_selected()] if sizes else None
            rts = getattr(rate_row, "_rates", [])
            rate = rts[rate_row.get_selected()] if rts and rate_row.get_selected() < len(rts) else None
            new = {"mode": dc.pick_mode(o, size, rate) if size else None,
                   "scale": dc.SCALES[scale_row.get_selected()],
                   "transform": rot_keys[rot_row.get_selected()]}
            self.apply(o["name"], state, new)
        apply_btn.connect("clicked", lambda *_a: apply())
        self.screens.add(exp)
        self.screen_rows.append(exp)

    def apply(self, name, old, new):
        try:
            argv = dc.apply_argv(name, new["mode"] if new["mode"] != old["mode"] else None, new["scale"],
                                 new["transform"])
            back = dc.apply_argv(name, old["mode"] if new["mode"] != old["mode"] else None, old["scale"],
                                 old["transform"])
        except ValueError as exc:
            self.win.toast(str(exc))
            return

        def done(res):
            if not res.ok:
                self.win.toast(f"Could not change {name}: {c.error_text(res)}")
                self.load()
                return
            self._ask_keep(name, old, new, back)
        c.run(self.win, argv, done)

    def _ask_keep(self, name, old, new, back_argv):
        left = [REVERT_SECONDS]
        dlg = Adw.MessageDialog(transient_for=self.win, heading="Keep these display settings?",
                                body=f"The previous settings come back in {left[0]} seconds.")
        dlg.add_response("revert", "Revert")
        dlg.add_response("keep", "Keep changes")
        dlg.set_response_appearance("keep", Adw.ResponseAppearance.SUGGESTED)
        state = {"done": False}

        def finish(keep):
            if state["done"]:
                return
            state["done"] = True
            if keep:
                self._persist(name, new)
                self.win.toast(f"{name}: display settings kept")
                self.load()
            else:
                c.run(self.win, back_argv, lambda _r: (self.win.toast("Previous display settings restored"),
                                                       self.load()))
            dlg.close()

        def tick():
            if state["done"]:
                return False
            left[0] -= 1
            if left[0] <= 0:
                finish(False)
                return False
            dlg.set_body(f"The previous settings come back in {left[0]} seconds.")
            return True
        dlg.connect("response", lambda _d, r: finish(r == "keep"))
        GLib.timeout_add_seconds(1, tick)
        dlg.present()

    def _persist(self, name, new):
        scales = dict(self.win.cfg.get("display_scales", {}))
        scales[name] = new["scale"]
        self.win.save(display_scales=scales)
        modes = dict(self.win.prefs["display_modes"])
        entry = {"transform": new["transform"]}
        if new["mode"]:
            entry["mode"] = new["mode"]
        modes[name] = entry
        self.win.save_prefs(display_modes=modes)

    # ---- brightness ------------------------------------------------------------------------------
    def _add_brightness(self):
        self.bright_group = c.group("Brightness")
        self.bright_row = c.row("Screen brightness", "Looking for a backlight...", "display-brightness-symbolic")
        self.bright_group.add(self.bright_row)
        self.page.add(self.bright_group)

        def got(res):
            info = dc.parse_brightnessctl_machine(res.out) if res.ok else None
            if not info:
                c.set_subtitle(self.bright_row, "This screen has no adjustable backlight (or brightnessctl is "
                                                "not installed). External monitors are set with their own buttons.")
                return
            c.set_subtitle(self.bright_row, f"{info['percent']}%")
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 100, 1)
            scale.set_value(info["percent"])
            scale.set_size_request(260, -1)
            scale.set_valign(Gtk.Align.CENTER)
            pending = {"id": 0}

            def changed(s):
                v = int(s.get_value())
                c.set_subtitle(self.bright_row, f"{v}%")
                if pending["id"]:
                    GLib.source_remove(pending["id"])

                def fire():
                    pending["id"] = 0
                    c.run(self.win, dc.brightness_argv(v))
                    return False
                pending["id"] = GLib.timeout_add(150, fire)
            scale.connect("value-changed", changed)
            self.bright_row.add_suffix(scale)
        c.run(self.win, ["brightnessctl", "-m", "-c", "backlight"], got, timeout=10)

    # ---- night light -----------------------------------------------------------------------------
    def _add_night_light(self):
        g = c.group("Night light", "Warmer colours in the evening make it easier to fall asleep. Uses a fixed "
                                   "schedule; no location is needed.")
        p = self.win.prefs
        if not c.have("wlsunset"):
            g.add(c.row("Night light", "Not available: wlsunset is not installed.", "night-light-symbolic"))
            self.page.add(g)
            return
        sw = c.switch_row("Night light", "From the evening until the morning", p["night_light"],
                          lambda on: self._night(night_light=on))
        g.add(sw)
        temps = list(prefs.NIGHT_TEMPS)
        g.add(c.combo_row("Strength", "", [f"{t} K" + (" (warmest)" if t == temps[0] else "") for t in temps],
                          temps.index(p["night_light_temp"]),
                          lambda i: self._night(night_light_temp=temps[i])))
        hours = [f"{h:02d}:00" for h in range(24)]
        g.add(c.combo_row("Turn on at", "", hours, hours.index(p["night_light_from"])
                          if p["night_light_from"] in hours else 20,
                          lambda i: self._night(night_light_from=hours[i])))
        g.add(c.combo_row("Turn off at", "", hours, hours.index(p["night_light_to"])
                          if p["night_light_to"] in hours else 7,
                          lambda i: self._night(night_light_to=hours[i])))
        self.page.add(g)

    def _night(self, **changes):
        p = self.win.save_prefs(**changes)
        c.in_thread(lambda: sessionhelpers.restart_night_light(p, self.win.runner))


def build_page(win):
    return DisplayPage(win).page

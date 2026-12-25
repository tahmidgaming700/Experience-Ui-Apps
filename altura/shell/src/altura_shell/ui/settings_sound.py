"""Settings > Sound: output and input device, volume and mute. Works with WirePlumber (wpctl) or with a
PulseAudio-compatible server (pactl), whichever controls.audio_backend() finds."""
from gi.repository import Adw, GLib, Gtk

from . import settings_common as c
from .. import controls
from ..sysconf import audio


class WpctlBackend:
    name = "wpctl"
    service = "Sound service (PipeWire/WirePlumber) is not running."
    targets = {"sinks": "@DEFAULT_AUDIO_SINK@", "sources": "@DEFAULT_AUDIO_SOURCE@"}

    def status(self, runner):
        res = runner.run(["wpctl", "status"], timeout=10)
        return res.ok, (audio.parse_status(res.out) if res.ok else {"sinks": [], "sources": []})

    def set_default(self, _kind, item):
        return audio.set_default_argv(item["id"])

    def set_volume(self, kind, fraction):
        return audio.set_volume_argv(self.targets[kind], fraction)

    def set_mute(self, kind, muted):
        return audio.set_mute_argv(self.targets[kind], muted)


class PactlBackend:
    name = "pactl"
    service = "Sound service (pactl) is not answering."
    kinds = {"sinks": "sink", "sources": "source"}
    targets = {"sinks": controls.PA_SINK, "sources": controls.PA_SOURCE}

    def status(self, runner):
        out, ok = {}, True
        for kind, k in self.kinds.items():
            default = runner.run(controls.pactl_get_default(k), timeout=10)
            listing = runner.run(controls.pactl_list(k), timeout=10)
            ok = ok and listing.ok
            out[kind] = controls.parse_pactl_list(listing.out if listing.ok else "",
                                                  default.out.strip() if default.ok else "")
        return ok, out

    def set_default(self, kind, item):
        return controls.pactl_set_default(item["id"], self.kinds[kind])

    def set_volume(self, kind, fraction):
        return controls.pactl_set_volume(fraction, self.targets[kind], self.kinds[kind])

    def set_mute(self, kind, muted):
        return controls.pactl_set_mute(muted, self.targets[kind], self.kinds[kind])


def backend_for(name):
    return {"wpctl": WpctlBackend, "pactl": PactlBackend}.get(name, lambda: None)()


class SoundPage:
    def __init__(self, win):
        self.win = win
        self.backend = backend_for(controls.audio_backend())
        self.page = Adw.PreferencesPage()
        self.out_group = c.group("Output", "Where sound plays")
        self.in_group = c.group("Input", "The microphone apps use")
        self.page.add(self.out_group)
        self.page.add(self.in_group)
        more = c.group("More sound settings")
        if c.have("pavucontrol"):
            more.add(c.button_row("Volume mixer", "Per-app volume and device profiles", "Open",
                                  lambda: win.runner.spawn(["pavucontrol"]), "multimedia-volume-control-symbolic"))
        self.page.add(more)
        self.rows = {"sinks": [], "sources": []}
        self.load()

    def load(self):
        if self.backend is None:
            self.show((False, {"sinks": [], "sources": []}))
            return
        c.in_thread(lambda: self.backend.status(self.win.runner), self.show)

    def show(self, res):
        if isinstance(res, Exception):
            res = (False, {"sinks": [], "sources": []})
        ok, st = res
        for kind, grp, label in (("sinks", self.out_group, "speakers"), ("sources", self.in_group, "microphone")):
            c.clear_group(grp, self.rows[kind])
            items = st.get(kind) or []
            if not items:
                if self.backend is None:
                    msg = "No sound service found (neither wpctl nor pactl is available)."
                else:
                    msg = self.backend.service if not ok else f"No {label} found."
                r = c.row(f"No {label}", msg, "audio-card-symbolic")
                grp.add(r)
                self.rows[kind].append(r)
                continue
            default = audio.default_of(items)
            dev = c.combo_row("Device", "", [i["name"] for i in items], items.index(default),
                              lambda i, items=items, kind=kind: self._set_default(kind, items[i]))
            grp.add(dev)
            self.rows[kind].append(dev)
            vol = Adw.ActionRow(title="Volume")
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
            scale.set_size_request(260, -1)
            scale.set_valign(Gtk.Align.CENTER)
            scale.set_value(round((default["volume"] or 0) * 100))
            scale.set_draw_value(True)
            scale.set_value_pos(Gtk.PositionType.RIGHT)
            pending = {"id": 0}

            def changed(s, kind=kind, pending=pending):
                if pending["id"]:
                    GLib.source_remove(pending["id"])

                def fire():
                    pending["id"] = 0
                    c.run(self.win, self.backend.set_volume(kind, s.get_value() / 100))
                    return False
                pending["id"] = GLib.timeout_add(120, fire)
            scale.connect("value-changed", changed)
            vol.add_suffix(scale)
            grp.add(vol)
            self.rows[kind].append(vol)
            mute = c.switch_row("Mute", "", default["muted"],
                                lambda on, kind=kind: c.run(self.win, self.backend.set_mute(kind, on)))
            grp.add(mute)
            self.rows[kind].append(mute)

    def _set_default(self, kind, item):
        c.run(self.win, self.backend.set_default(kind, item),
              lambda r: (self.win.toast(f"Using {item['name']}" if r.ok else c.error_text(r)), self.load()))


def build_page(win):
    return SoundPage(win).page

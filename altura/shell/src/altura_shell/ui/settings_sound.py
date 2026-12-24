"""Settings > Sound: output and input device, volume and mute (wpctl / WirePlumber)."""
from gi.repository import Adw, GLib, Gtk

from . import settings_common as c
from ..sysconf import audio


class SoundPage:
    def __init__(self, win):
        self.win = win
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
        c.run(self.win, ["wpctl", "status"], self.show, timeout=10)

    def show(self, res):
        st = audio.parse_status(res.out) if res.ok else {"sinks": [], "sources": []}
        for kind, grp, target, label in (("sinks", self.out_group, "@DEFAULT_AUDIO_SINK@", "speakers"),
                                         ("sources", self.in_group, "@DEFAULT_AUDIO_SOURCE@", "microphone")):
            c.clear_group(grp, self.rows[kind])
            items = st[kind]
            if not items:
                msg = ("Sound service (PipeWire/WirePlumber) is not running." if not res.ok
                       else f"No {label} found.")
                r = c.row(f"No {label}", msg, "audio-card-symbolic")
                grp.add(r)
                self.rows[kind].append(r)
                continue
            default = audio.default_of(items)
            dev = c.combo_row("Device", "", [i["name"] for i in items], items.index(default),
                              lambda i, items=items: self._set_default(items[i]))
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

            def changed(s, target=target):
                if pending["id"]:
                    GLib.source_remove(pending["id"])

                def fire():
                    pending["id"] = 0
                    c.run(self.win, audio.set_volume_argv(target, s.get_value() / 100))
                    return False
                pending["id"] = GLib.timeout_add(120, fire)
            scale.connect("value-changed", changed)
            vol.add_suffix(scale)
            grp.add(vol)
            self.rows[kind].append(vol)
            mute = c.switch_row("Mute", "", default["muted"],
                                lambda on, target=target: c.run(self.win, audio.set_mute_argv(target, on)))
            grp.add(mute)
            self.rows[kind].append(mute)

    def _set_default(self, item):
        c.run(self.win, audio.set_default_argv(item["id"]),
              lambda r: (self.win.toast(f"Using {item['name']}" if r.ok else c.error_text(r)), self.load()))


def build_page(win):
    return SoundPage(win).page

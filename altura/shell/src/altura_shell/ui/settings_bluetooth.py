"""Altura OS Settings > Bluetooth (libadwaita page).

    page = settings_bluetooth.build_page(app_window)   # -> Gtk.Widget (Adw.PreferencesPage)

Bluetooth on/off, your (paired) devices with connect/disconnect and remove, and "Add device", which
searches for nearby devices; choosing one pairs, trusts and connects it.
"""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from .. import btctl  # noqa: E402
from .wifi_list import BluetoothList  # noqa: E402


class BluetoothPage:
    def __init__(self, app_window, ctl=None):
        self.win = app_window
        self.ctl = ctl or btctl.BtCtl()
        self._guard = False
        self.page = Adw.PreferencesPage(title="Bluetooth", icon_name="bluetooth-active-symbolic")

        g = Adw.PreferencesGroup()
        self.switch = Adw.SwitchRow(title="Bluetooth", subtitle="")
        self.switch.add_prefix(Gtk.Image.new_from_icon_name("bluetooth-active-symbolic"))
        self.switch.connect("notify::active", self._on_switch)
        g.add(self.switch)
        self.page.add(g)

        self.g_dev = Adw.PreferencesGroup(
            title="Devices",
            description="Choose a device to connect or disconnect it. To add one, put it in pairing mode and "
                        "choose Add device.")
        suffix = Gtk.Box(spacing=6)
        self.list = BluetoothList(ctl=self.ctl, mode="settings", parent_getter=lambda: self.win,
                                  on_status=self._status, max_height=0, show_remove=True)
        suffix.append(self.list.spinner)
        self.add_btn = Gtk.Button(label="Add device", valign=Gtk.Align.CENTER)
        self.add_btn.add_css_class("suggested-action")
        self.add_btn.add_css_class("pill")
        self.add_btn.connect("clicked", lambda *_a: self.list.scan())
        suffix.append(self.add_btn)
        self.g_dev.set_header_suffix(suffix)
        self.g_dev.add(self.list)
        self.page.add(self.g_dev)

        g_note = Adw.PreferencesGroup()
        note = Adw.ActionRow(title="Devices that ask for a PIN",
                             subtitle="Most headphones, speakers, mice and game controllers pair here. If a device "
                                      "shows or asks for a PIN, pair it with “bluetoothctl” in a terminal.")
        note.set_subtitle_lines(0)
        note.add_prefix(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
        g_note.add(note)
        self.page.add(g_note)

    def _on_switch(self, sw, _p):
        if not self._guard:
            self.list.set_powered(sw.get_active())

    def _status(self, snap):
        state = btctl.bt_state(snap)
        ad = snap.get("adapter") or {}
        self._guard = True
        try:
            self.switch.set_active(state == "list")
            self.switch.set_sensitive(state in ("list", "off"))
            name = ad.get("alias") or ad.get("name") or ""
            self.switch.set_subtitle({"list": f"On · this PC appears as “{name}”" if name else "On",
                                      "off": "Off",
                                      "nohw": "No Bluetooth adapter found",
                                      "hardblock": "Blocked by a hardware switch or key",
                                      "service": "The Bluetooth service is not running"}[state])
            self.add_btn.set_sensitive(state == "list")
        finally:
            self._guard = False


def build_page(app_window, ctl=None):
    """The 'Bluetooth' page for Altura OS Settings."""
    page = BluetoothPage(app_window, ctl=ctl)
    page.page.bluetooth_page = page
    return page.page

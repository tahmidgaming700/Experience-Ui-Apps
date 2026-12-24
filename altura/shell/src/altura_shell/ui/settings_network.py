"""Altura OS Settings > Network & internet (libadwaita page).

    page = settings_network.build_page(app_window)   # -> Gtk.Widget (Adw.PreferencesPage)

Wi-Fi switch and network list, current connection details, saved networks (Forget), wired
connections, airplane mode, Wi-Fi hardware diagnostics (drivers, missing driver with PCI ID, rfkill)
and a button for nm-connection-editor (VPN, static addresses, proxies, enterprise certificates).
app_window may provide toast(text); everything slow runs in worker threads.
"""
import shutil
import subprocess

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from .. import netctl  # noqa: E402
from .wifi_list import WifiList, present_alert, run_in_thread  # noqa: E402

EDITOR = "nm-connection-editor"


def _row(title, subtitle="", icon=None):
    r = Adw.ActionRow(title=title, subtitle=subtitle)
    r.set_subtitle_selectable(True)
    if icon:
        r.add_prefix(Gtk.Image.new_from_icon_name(icon))
    return r


class _Rows:
    """A PreferencesGroup whose rows are replaced when their content key changes."""

    def __init__(self, group):
        self.group = group
        self.rows = []
        self.key = None

    def set(self, key, rows):
        if key == self.key:
            return
        self.key = key
        for r in self.rows:
            self.group.remove(r)
        self.rows = list(rows)
        for r in self.rows:
            self.group.add(r)


def _spawn(argv):
    try:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except OSError:
        return False


class NetworkPage:
    def __init__(self, app_window, ctl=None):
        self.win = app_window
        self.ctl = ctl or netctl.NetCtl()
        self._guard = False
        self._hw_loaded = False
        self.page = Adw.PreferencesPage(title="Network & internet", icon_name="network-wireless-symbolic")

        # Wi-Fi
        self.g_wifi = Adw.PreferencesGroup(title="Wi-Fi", description="Choose a network to connect to it.")
        self.wifi_list = WifiList(ctl=self.ctl, mode="settings", parent_getter=lambda: self.win,
                                  on_status=self._status, max_height=0)
        suffix = Gtk.Box(spacing=6)
        suffix.append(self.wifi_list.spinner)
        rescan = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Search again", valign=Gtk.Align.CENTER)
        rescan.add_css_class("flat")
        rescan.connect("clicked", lambda *_a: self.wifi_list.rescan())
        suffix.append(rescan)
        self.g_wifi.set_header_suffix(suffix)
        self.wifi_switch = Adw.SwitchRow(title="Wi-Fi", subtitle="")
        self.wifi_switch.connect("notify::active", self._on_wifi_switch)
        self.g_wifi.add(self.wifi_switch)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=12)
        box.append(self.wifi_list)
        self.g_wifi.add(box)
        self.page.add(self.g_wifi)

        # current connection
        self.g_cur = Adw.PreferencesGroup(title="Current connection")
        self.cur_rows = _Rows(self.g_cur)
        self.page.add(self.g_cur)
        self.g_cur.set_visible(False)

        # saved networks
        self.g_saved = Adw.PreferencesGroup(title="Saved networks",
                                            description="Altura OS joins these automatically when they are in range.")
        self.saved_rows = _Rows(self.g_saved)
        self.page.add(self.g_saved)

        # wired
        self.g_wired = Adw.PreferencesGroup(title="Wired (Ethernet)")
        self.wired_rows = _Rows(self.g_wired)
        self.page.add(self.g_wired)

        # airplane mode
        g_air = Adw.PreferencesGroup()
        self.airplane = Adw.SwitchRow(title="Airplane mode",
                                      subtitle="Turns off Wi-Fi, Bluetooth and mobile broadband")
        self.airplane.add_prefix(Gtk.Image.new_from_icon_name("airplane-mode-symbolic"))
        self.airplane.connect("notify::active", self._on_airplane)
        g_air.add(self.airplane)
        self.page.add(g_air)

        # hardware diagnostics
        self.g_hw = Adw.PreferencesGroup(title="Wi-Fi hardware",
                                         description="Drivers and switches, to find out why Wi-Fi does not work.")
        again = Gtk.Button(label="Check again", valign=Gtk.Align.CENTER)
        again.add_css_class("flat")
        again.connect("clicked", lambda *_a: self.load_hardware())
        self.g_hw.set_header_suffix(again)
        self.hw_rows = _Rows(self.g_hw)
        self.page.add(self.g_hw)

        # advanced
        g_adv = Adw.PreferencesGroup()
        have_editor = shutil.which(EDITOR) is not None
        adv = _row("Advanced network settings",
                   "VPN, fixed IP addresses, DNS, proxies and enterprise certificates" if have_editor
                   else "Install nm-connection-editor for VPN, fixed IP addresses and enterprise networks",
                   "preferences-system-network-symbolic")
        open_btn = Gtk.Button(label="Open", valign=Gtk.Align.CENTER, sensitive=have_editor)
        open_btn.connect("clicked", lambda *_a: _spawn([EDITOR]) or self._toast("Could not start " + EDITOR))
        adv.add_suffix(open_btn)
        adv.set_activatable_widget(open_btn)
        g_adv.add(adv)
        self.page.add(g_adv)
        self.page.connect("map", lambda *_a: self._hw_loaded or self.load_hardware())

    def _toast(self, text):
        if hasattr(self.win, "toast"):
            self.win.toast(text)

    # -- switches
    def _on_wifi_switch(self, sw, _p):
        if not self._guard:
            self.wifi_list.set_wifi(sw.get_active())

    def _on_airplane(self, sw, _p):
        if self._guard:
            return
        on = sw.get_active()
        self.wifi_list.act(self.ctl.set_airplane, on)

    # -- status from the Wi-Fi list
    def _status(self, snap):
        state = netctl.wifi_state(snap)
        radio = snap.get("radio") or {}
        self._guard = True
        try:
            self.wifi_switch.set_active(state == "list")
            self.wifi_switch.set_sensitive(state in ("list", "off"))
            self.wifi_switch.set_subtitle({"list": "On", "off": "Off", "nohw": "No Wi-Fi hardware found",
                                           "hardblock": "Blocked by a hardware switch or key",
                                           "service": "NetworkManager is not running"}[state])
            if radio:
                self.airplane.set_active(bool(radio.get("airplane")))
        finally:
            self._guard = False
        self._show_current(snap.get("current"))
        self._show_saved(snap.get("saved") or [])
        if snap.get("hardware"):
            self._show_hardware(snap["hardware"])
        run_in_thread(self.ctl.wired, lambda res, err: self._show_wired(res if err is None else None))

    def _show_current(self, cur):
        self.g_cur.set_visible(bool(cur))
        if not cur:
            self.cur_rows.set(None, [])
            return
        sec = cur.get("security") or {}
        items = [("Network", cur.get("ssid") or cur.get("connection") or "", "network-wireless-symbolic")]
        if cur.get("signal") is not None:
            items.append(("Signal", f"{cur['signal']}%", netctl.signal_icon(cur["signal"])))
        if cur.get("band"):
            items.append(("Band", f"{cur['band']}" + (f", channel {cur['channel']}" if cur.get("channel") else "")
                          + (f", {cur['rate']}" if cur.get("rate") else ""), None))
        if sec:
            items.append(("Security", sec.get("label", ""), None))
        items.append(("IP address", ", ".join(cur.get("ip4") or []) or "None (not assigned yet)", None))
        if cur.get("ip6"):
            items.append(("IPv6 address", ", ".join(cur["ip6"]), None))
        items.append(("Gateway", cur.get("gateway") or "None", None))
        items.append(("DNS servers", ", ".join(cur.get("dns") or []) or "None", None))
        if cur.get("hwaddr"):
            items.append(("Hardware address", cur["hwaddr"], None))
        items.append(("Device", cur.get("device", ""), None))
        key = tuple((t, s) for t, s, _i in items if t != "Signal") + (((cur.get("signal") or 0) // 10),)
        self.cur_rows.set(key, [_row(t, s, i) for t, s, i in items])

    def _show_saved(self, saved):
        key = tuple((p["uuid"], p["ssid"], p["active"]) for p in saved)
        rows = []
        for p in saved:
            sub = "Connected" if p["active"] else ("Hidden network" if p.get("hidden") else "")
            if p["name"] != p["ssid"]:
                sub = (sub + " · " if sub else "") + f"profile “{p['name']}”"
            r = _row(p["ssid"], sub, "network-wireless-symbolic")
            b = Gtk.Button(label="Forget", valign=Gtk.Align.CENTER)
            b.add_css_class("flat")
            b.connect("clicked", lambda _b, p=p: self._ask_forget(p))
            r.add_suffix(b)
            rows.append(r)
        if not rows:
            rows = [_row("No saved networks", "Networks you join are saved here.")]
        self.saved_rows.set(key, rows)

    def _ask_forget(self, p):
        present_alert(self.win, f"Forget “{p['ssid']}”?",
                      "Altura OS will no longer join this network by itself, and its password is deleted.", None,
                      [("cancel", "Cancel"), ("forget", "Forget")],
                      lambda rid: rid == "forget" and self.wifi_list.forget(p["uuid"]), destructive="forget")

    def _show_wired(self, wired):
        if wired is None:
            self.wired_rows.set("err", [_row("Wired status unavailable", "NetworkManager did not answer.")])
            return
        key = tuple((w["device"], w["state"], w["connection"], tuple((w.get("details") or {}).get("ip4") or []))
                    for w in wired)
        rows = []
        for w in wired:
            d = w.get("details") or {}
            if w["connected"]:
                sub = f"Connected ({w['connection']})"
                if d.get("ip4"):
                    sub += f" · {', '.join(d['ip4'])}"
                if d.get("gateway"):
                    sub += f" · gateway {d['gateway']}"
            elif w["state"] == "unavailable":
                sub = "Cable unplugged"
            else:
                sub = w["state"].capitalize()
            if w.get("driver"):
                sub += f" · driver {w['driver']}"
            rows.append(_row(f"Ethernet ({w['device']})", sub, "network-wired-symbolic"))
        if not rows:
            rows = [_row("No Ethernet port found", "USB Ethernet adapters appear here when plugged in.",
                         "network-wired-disconnected-symbolic")]
        self.wired_rows.set(key, rows)

    # -- hardware diagnostics
    def load_hardware(self):
        self._hw_loaded = True
        run_in_thread(self.ctl.hardware, lambda res, err: res is not None and self._show_hardware(res))

    def _show_hardware(self, rep):
        rows = []
        for d in rep.get("devices") or []:
            rows.append(_row(f"Wi-Fi adapter {d['device']}",
                             f"Driver: {d.get('driver') or 'unknown'} · {d['state']}",
                             "network-wireless-symbolic"))
        for c in rep.get("controllers") or []:
            if c["driver"]:
                rows.append(_row(c["description"], f"PCI ID {c['pci_id']} · driver {c['driver']}",
                                 "emblem-ok-symbolic"))
        for c in rep.get("missing") or []:
            r = _row(c["description"], netctl.missing_driver_message(c), "dialog-warning-symbolic")
            r.set_subtitle_lines(0)
            rows.append(r)
        rf = rep.get("rfkill") or {}
        if rf.get("present"):
            title = ("Wireless switch: the laptop's firmware driver reports a block" if rf.get("quirk")
                     else "Wireless switch")
            r = _row(title, rf.get("message", ""),
                     "dialog-warning-symbolic" if rf.get("hard") or rf.get("soft") else "emblem-ok-symbolic")
            r.set_subtitle_lines(0)
            rows.append(r)
        if not rep.get("devices") and not rep.get("controllers"):
            r = _row("No Wi-Fi hardware found",
                     "No Wi-Fi adapter is known to the system. USB adapters appear once their driver is loaded.",
                     "dialog-warning-symbolic")
            r.set_subtitle_lines(0)
            rows.append(r)
        if not rep.get("nm_running", True):
            rows.append(_row("NetworkManager is not running", "Wi-Fi cannot be used until it runs.",
                             "dialog-error-symbolic"))
        key = tuple((r.get_title(), r.get_subtitle()) for r in rows)
        self.hw_rows.set(key, rows)


def build_page(app_window, ctl=None):
    """The 'Network & internet' page for Altura OS Settings."""
    page = NetworkPage(app_window, ctl=ctl)
    page.page.network_page = page   # keep the controller object alive with the widget
    return page.page

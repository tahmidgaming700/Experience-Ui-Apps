"""Reusable Wi-Fi and Bluetooth device lists (GTK 4) for the quick settings flyout and Altura OS Settings.

WifiList and BluetoothList work in two modes:
  * "flyout"   - inside the shell's layer-shell quick settings (plain GTK, glass CSS). A normal dialog
                 window would open *behind* an overlay-layer surface, so passwords are asked inline.
  * "settings" - inside Altura OS Settings (libadwaita). Passwords are asked in an Adw dialog
                 (Adw.AlertDialog on libadwaita >= 1.5, Adw.MessageDialog before).

All nmcli/bluetoothctl work runs in a worker thread (run_in_thread); results come back to the GTK main
loop with GLib.idle_add, so the UI never blocks. While a list is mapped it refreshes every 10 s.
"""
import threading

from gi.repository import Gdk, GLib, Gtk, Pango

from .. import btctl, netctl

REFRESH_SECONDS = 10
LOCK_ICON = "changes-prevent-symbolic"

CSS = """
.net-list row.net-row { padding: 6px 8px; border-radius: 12px; }
.net-list.compact row.net-row { padding: 4px 6px; }
.net-title { font-weight: 600; }
.net-error { color: #ff8a8a; }
.net-empty-icon { opacity: 0.55; }
.net-empty-title { font-weight: 700; font-size: 15px; }
.net-panel { border-radius: 14px; padding: 12px; background-color: alpha(currentColor, 0.06);
  border: 1px solid alpha(currentColor, 0.12); }
.net-small-button { padding: 2px 10px; min-height: 26px; }
.net-section { font-weight: 700; opacity: 0.75; margin-top: 6px; }
.net-settings label.dim { opacity: 0.6; }
.qs-split > button.qs-toggle:first-child { border-top-right-radius: 5px; border-bottom-right-radius: 5px; }
.qs-split > button.qs-toggle.qs-arrow { border-top-left-radius: 5px; border-bottom-left-radius: 5px;
  padding-left: 7px; padding-right: 7px; min-width: 0; }
"""
_css_done = False


def ensure_css():
    global _css_done
    if _css_done:
        return
    display = Gdk.Display.get_default()
    if display is None:
        return
    prov = Gtk.CssProvider()
    try:
        prov.load_from_string(CSS)          # GTK >= 4.12
    except AttributeError:
        prov.load_from_data(CSS, -1)
    Gtk.StyleContext.add_provider_for_display(display, prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
    _css_done = True


def run_in_thread(fn, on_done, *args):
    """Run fn(*args) in a daemon thread; on_done(result, error) runs in the GTK main loop."""
    def work():
        try:
            res, err = fn(*args), None
        except Exception as exc:  # noqa: BLE001 - shown to the user, never crash the shell
            res, err = None, exc
        GLib.idle_add(lambda: (on_done(res, err), False)[1])
    t = threading.Thread(target=work, daemon=True)
    t.start()
    return t


def clear(box):
    child = box.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        box.remove(child)
        child = nxt


def label(text="", css=(), xalign=0.0, wrap=False, ellipsize=False, **kw):
    lb = Gtk.Label(label=text, xalign=xalign, **kw)
    if wrap:
        lb.set_wrap(True)
        lb.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        lb.set_max_width_chars(36)   # a wrapping label otherwise asks for its whole text width
    if ellipsize:
        lb.set_ellipsize(Pango.EllipsizeMode.END)
    for c in css:
        lb.add_css_class(c)
    return lb


def icon(name, size=16, css=()):
    img = Gtk.Image.new_from_icon_name(name)
    img.set_pixel_size(size)
    for c in css:
        img.add_css_class(c)
    return img


def button(text, css=(), cb=None, icon_name=None, tooltip=None):
    b = Gtk.Button(label=text) if text else Gtk.Button()
    if icon_name and not text:
        b.set_icon_name(icon_name)
    if tooltip:
        b.set_tooltip_text(tooltip)
    for c in css:
        b.add_css_class(c)
    if cb:
        b.connect("clicked", lambda *_a: cb())
    return b


def present_alert(parent, heading, body, extra, responses, on_response, default=None, destructive=None):
    """Show an Adw alert dialog (AlertDialog if available, else MessageDialog). responses: [(id, label)].
    on_response(response_id). Returns the dialog."""
    import gi
    gi.require_version("Adw", "1")
    from gi.repository import Adw
    if hasattr(Adw, "AlertDialog"):
        dlg = Adw.AlertDialog(heading=heading, body=body)
    else:  # libadwaita < 1.5
        dlg = Adw.MessageDialog(transient_for=parent, modal=True, heading=heading, body=body)
    for rid, text in responses:
        dlg.add_response(rid, text)
    if default:
        dlg.set_default_response(default)
        dlg.set_response_appearance(default, Adw.ResponseAppearance.SUGGESTED)
    if destructive:
        dlg.set_response_appearance(destructive, Adw.ResponseAppearance.DESTRUCTIVE)
    dlg.set_close_response(responses[0][0])
    if extra is not None:
        dlg.set_extra_child(extra)
    dlg.connect("response", lambda _d, rid: on_response(rid))
    if hasattr(Adw, "AlertDialog") and isinstance(dlg, Adw.AlertDialog):
        dlg.present(parent)
    else:
        dlg.present()
    return dlg


class _ListBase(Gtk.Box):
    """Stack of 'list' and empty-state pages, an error line, a spinner and the periodic refresh."""

    def __init__(self, mode="flyout", parent_getter=None, on_status=None, max_height=320):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        ensure_css()
        self.mode = mode
        self.add_css_class("net-settings" if mode == "settings" else "net-flyout")
        self.parent_getter = parent_getter or (lambda: self.get_root())
        self.on_status = on_status
        self._busy = False
        self._pending = None
        self._timer = None
        self.snap = None
        self.spinner = Gtk.Spinner()
        self.error = label("", css=("net-error",), wrap=True)
        self.error.set_visible(False)
        self.append(self.error)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, vhomogeneous=False,
                               interpolate_size=True)
        self.append(self.stack)
        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.listbox.add_css_class("net-list")
        if mode == "settings":
            self.listbox.add_css_class("boxed-list")
        else:
            self.listbox.add_css_class("compact")
        self.listbox.connect("row-activated", lambda _lb, row: self._activate(row))
        self.scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           propagate_natural_height=True)
        if max_height:
            self.scroller.set_max_content_height(max_height)
        else:
            self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.NEVER)
        self.scroller.set_child(self.listbox)
        self.list_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.stack.add_named(self.list_page, "list")
        loading = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=18, margin_bottom=18)
        sp = Gtk.Spinner(spinning=True, halign=Gtk.Align.CENTER)
        sp.set_size_request(24, 24)
        loading.append(sp)
        loading.append(label("Looking for networks…" if isinstance(self, WifiList) else "Looking for devices…",
                             css=("dim",), xalign=0.5))
        self.stack.add_named(loading, "loading")
        self.empty = {}
        self.stack.set_visible_child_name("loading")
        self.connect("map", lambda *_a: self._on_map())
        self.connect("unmap", lambda *_a: self._on_unmap())

    # -- empty states
    def _empty_page(self, key, icon_name, title):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=14, margin_bottom=14)
        img = icon(icon_name, 48, css=("net-empty-icon",))
        page.append(img)
        head = label(title, css=("net-empty-title",), xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER)
        page.append(head)
        desc = label("", css=("dim",), xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER)
        desc.set_max_width_chars(38 if self.mode == "flyout" else 60)
        head.set_max_width_chars(38 if self.mode == "flyout" else 60)
        page.img, page.head, page.default = img, head, (icon_name, title)
        page.append(desc)
        extra = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, halign=Gtk.Align.CENTER)
        page.append(extra)
        self.stack.add_named(page, key)
        self.empty[key] = (page, desc, extra)
        return page, desc, extra

    def show_empty(self, key, text, title=None, icon_name=None):
        page = self.empty[key][0]
        page.head.set_label(title or page.default[1])
        page.img.set_from_icon_name(icon_name or page.default[0])
        self.empty[key][1].set_label(text)
        self.empty[key][1].set_visible(bool(text))
        self.stack.set_visible_child_name(key)

    def show_error(self, text, toast=False):
        self.error.set_label(text or "")
        self.error.set_visible(bool(text))
        if text and toast and self.mode == "settings":
            win = self.parent_getter()
            if win is not None and hasattr(win, "toast"):
                try:
                    win.toast(text)
                except Exception:  # noqa: BLE001
                    pass

    # -- refresh plumbing
    def _on_map(self):
        self.refresh()
        if self._timer is None:
            self._timer = GLib.timeout_add_seconds(REFRESH_SECONDS, self._tick)

    def _on_unmap(self):
        if self._timer is not None:
            GLib.source_remove(self._timer)
            self._timer = None

    def _tick(self):
        if self.get_mapped():
            self.refresh(periodic=True)
        return True

    def refresh(self, periodic=False, **kw):
        if self._busy:
            self._pending = kw or self._pending or {}
            return
        self._busy = True
        self.spinner.set_spinning(True)
        run_in_thread(lambda: self._snapshot(periodic=periodic, **kw), self._done)

    def _done(self, snap, err):
        self._busy = False
        self.spinner.set_spinning(False)
        if err is not None:
            self.show_error(str(err))
        elif snap is not None:
            self.snap = snap
            self.apply(snap)
            if self.on_status:
                self.on_status(snap)
        if self._pending is not None:
            kw, self._pending = self._pending, None
            self.refresh(**kw)

    def _snapshot(self, periodic=False, **kw):
        raise NotImplementedError

    def apply(self, snap):
        raise NotImplementedError

    def _activate(self, row):
        pass

    def act(self, fn, *args, after=None, busy_text=None):
        """Run a backend action in a thread, show its error, then refresh."""
        self.show_error("")
        self.spinner.set_spinning(True)

        def done(_res, err):
            self.spinner.set_spinning(False)
            if after:
                after(err)
            if err is not None and not getattr(err, "_handled", False):
                self.show_error(str(err), toast=True)
            self.refresh()
        run_in_thread(fn, done, *args)


class WifiList(_ListBase):
    """List of Wi-Fi networks: signal, lock, connected state; click to connect; hidden networks."""

    def __init__(self, ctl=None, mode="flyout", parent_getter=None, on_status=None, max_height=320):
        super().__init__(mode=mode, parent_getter=parent_getter, on_status=on_status, max_height=max_height)
        self.ctl = ctl or netctl.NetCtl()
        self.connecting = None
        # inline password / hidden-network panel (flyout mode)
        self.panel = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        self.list_page.append(self.panel)
        self.list_page.append(self.scroller)
        self.hidden_btn = button("Hidden network…", css=("flat",) if mode == "settings" else ("pill-button",),
                                 cb=self.ask_hidden)
        self.hidden_btn.set_halign(Gtk.Align.START)
        self.list_page.append(self.hidden_btn)
        self.no_nets = label("No networks found. Wi-Fi networks in range appear here.", css=("dim",), wrap=True)
        self.no_nets.set_visible(False)
        self.list_page.insert_child_after(self.no_nets, self.scroller)
        # empty states
        _p, _d, extra = self._empty_page("off", "network-wireless-offline-symbolic", "Wi-Fi is off")
        extra.append(button("Turn on Wi-Fi", css=("suggested-action", "pill") if mode == "settings"
                            else ("pill-button",), cb=lambda: self.set_wifi(True)))
        self._empty_page("nohw", "network-wireless-offline-symbolic", "No Wi-Fi hardware found")
        self._empty_page("hardblock", "airplane-mode-symbolic", "Wi-Fi is blocked")
        self._empty_page("service", "network-error-symbolic", "Network service not running")

    # -- data
    def _snapshot(self, periodic=False, rescan=None):
        if rescan is None:
            rescan = "no" if periodic else "auto"
        return self.ctl.snapshot(rescan=rescan)

    def rescan(self):
        self.refresh(rescan="yes")

    def apply(self, snap):
        state = netctl.wifi_state(snap)
        hw = snap.get("hardware") or {}
        if state == "service":
            self.show_empty("service", snap.get("error") or "")
            return
        if state == "hardblock":
            rf = hw.get("rfkill") or {}
            self.show_empty("hardblock", rf.get("message") or netctl.rfkill_summary(
                [{"type": "wlan", "hard": True, "soft": False}])["message"])
            return
        if state == "nohw":
            msgs = [m for m in hw.get("messages", []) if m]
            if hw.get("missing"):
                self.show_empty("nohw", "\n\n".join(msgs), title="Wi-Fi driver missing",
                                icon_name="dialog-warning-symbolic")
            else:
                self.show_empty("nohw", "\n\n".join(msgs) or "No Wi-Fi adapter was detected.")
            return
        if state == "off":
            self.show_empty("off", "Turn it on to see networks near you.")
            return
        self.show_error(snap.get("error") or "" if snap.get("error_kind") not in ("service",) else "")
        self.stack.set_visible_child_name("list")
        clear(self.listbox)
        nets = snap.get("networks") or []
        for n in nets:
            self.listbox.append(self._row(n))
        self.no_nets.set_visible(not nets)
        self.scroller.set_visible(bool(nets))

    def _row(self, n):
        row = Gtk.ListBoxRow()
        row.add_css_class("net-row")
        row.net = n
        box = Gtk.Box(spacing=12)
        box.append(icon(netctl.signal_icon(n["signal"]), 20))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        texts.append(label(n["ssid"], css=("net-title",), ellipsize=True))
        sec = n["security"]
        if self.connecting == n["ssid"]:
            sub = "Connecting…"
        elif n["in_use"]:
            sub = "Connected" + (f" · {sec['label']}" if sec["secure"] else "")
        elif n["saved"]:
            sub = "Saved · " + (sec["label"] if sec["secure"] else "Open")
        else:
            sub = sec["label"] if sec["secure"] else ("Open (not secured)" if sec["kind"] == "open" else sec["label"])
        if self.mode == "settings" and n.get("band"):
            sub += f" · {', '.join(sorted(n['bands'])) or n['band']} · {n['signal']}%"
        texts.append(label(sub, css=("dim",), ellipsize=True))
        box.append(texts)
        if self.connecting == n["ssid"]:
            box.append(Gtk.Spinner(spinning=True))
        if sec["secure"]:
            box.append(icon(LOCK_ICON, 14, css=("dim",)))
        if n["in_use"]:
            box.append(button("Disconnect", css=("net-small-button", "pill-button" if self.mode == "flyout"
                                                 else "flat"), cb=lambda: self.disconnect()))
        row.set_child(box)
        row.set_tooltip_text(f"{n['ssid']} - {sec['label']}, signal {n['signal']}%"
                             + (f", {n['band']}" if n.get("band") else ""))
        return row

    # -- actions
    def set_wifi(self, on):
        self.act(self.ctl.set_wifi, on)

    def disconnect(self):
        self.act(self.ctl.disconnect)

    def forget(self, uuid):
        self.act(self.ctl.forget, uuid)

    def _activate(self, row):
        n = getattr(row, "net", None)
        if n is None or n["in_use"] or self.connecting:
            return
        sec = n["security"]
        if n["saved"] or not sec["needs_password"]:
            self.connect_to(n["ssid"], None, security=sec["kind"], uuid=n.get("uuid") or None, net=n)
        else:
            self.ask_password(n)

    def connect_to(self, ssid, password, security=None, hidden=False, username="", uuid=None, net=None):
        self.connecting = ssid
        self.hide_panel()
        if self.snap:
            self.apply(self.snap)

        def after(err):
            self.connecting = None
            if err is not None and getattr(err, "kind", "") == "auth" and net is not None:
                err._handled = True
                self.ask_password(net, error=str(err))
        self.act(lambda: self.ctl.connect(ssid, password, hidden=hidden, security=security, username=username,
                                          known_uuid=uuid), after=after)

    # -- password entry
    def _password_widgets(self, need_user=False, need_ssid=False):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        ssid = user = None
        if need_ssid:
            ssid = Gtk.Entry(placeholder_text="Network name (SSID)")
            box.append(ssid)
        if need_user:
            user = Gtk.Entry(placeholder_text="User name")
            box.append(user)
        pw = Gtk.PasswordEntry(show_peek_icon=True, placeholder_text="Password" + (" (empty for an open network)"
                                                                                   if need_ssid else ""))
        box.append(pw)
        for e in (ssid, user, pw):
            if e is not None and self.mode == "flyout":
                e.add_css_class("search")
        return box, ssid, user, pw

    def ask_password(self, n, error=None):
        sec = n["security"]
        need_user = sec["kind"] == "enterprise"
        title = f"Connect to “{n['ssid']}”"
        body = error or ("Enter the user name and password for this network." if need_user
                         else f"Enter the password for this network ({sec['label']}).")
        box, _s, user, pw = self._password_widgets(need_user=need_user)

        def go():
            password = pw.get_text()
            if user is not None and not user.get_text().strip():
                return "Enter the user name."
            bad = netctl.validate_password(sec["kind"], password)
            if bad:
                return bad
            name = user.get_text().strip() if user else ""
            self.connect_to(n["ssid"], password, security=sec["kind"], username=name,
                            uuid=n.get("uuid") or None, net=n)
            return None
        self._prompt(title, body, box, go, pw, is_error=bool(error), retry=lambda bad: self.ask_password(n, bad))

    def ask_hidden(self):
        box, ssid, _u, pw = self._password_widgets(need_ssid=True)

        def go():
            name = ssid.get_text().strip()
            if not name:
                return "Enter the network name."
            password = pw.get_text()
            if password and netctl.validate_password("wpa-psk", password):
                return netctl.validate_password("wpa-psk", password)
            self.connect_to(name, password or None, security="wpa-psk" if password else "open", hidden=True)
            return None
        self._prompt("Hidden network", "Enter the name and password of a network that does not broadcast its "
                     "name. WPA2 personal or open networks only; use Advanced network settings for others.",
                     box, go, ssid, retry=lambda bad: self.show_error(bad, toast=True))

    def _prompt(self, title, body, box, go, focus, is_error=False, retry=None):
        if self.mode == "settings":
            def resp(rid):
                if rid == "connect":
                    bad = go()
                    if bad and retry:   # ask again, with the reason
                        GLib.idle_add(lambda: (retry(bad), False)[1])

            for e in self._entries(box):
                e.set_property("activates-default", True)   # Enter confirms (the default response)
            self.dialog = present_alert(self.parent_getter(), title, body, box,
                                        [("cancel", "Cancel"), ("connect", "Connect")], resp, default="connect")
            GLib.idle_add(lambda: (focus.grab_focus(), False)[1])
            return
        # flyout: inline panel
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        panel.add_css_class("net-panel")
        panel.append(label(title, css=("net-title",), ellipsize=True))
        msg = label(body, css=("net-error",) if is_error else ("dim",), wrap=True)
        panel.append(msg)
        panel.append(box)
        btns = Gtk.Box(spacing=8, halign=Gtk.Align.END)

        def ok():
            bad = go()
            if bad:
                msg.set_label(bad)
                msg.remove_css_class("dim")
                msg.add_css_class("net-error")
        btns.append(button("Cancel", css=("pill-button",), cb=self.hide_panel))
        btns.append(button("Connect", css=("pill-button", "suggested-action"), cb=ok))
        panel.append(btns)
        for child in self._entries(box):
            child.connect("activate", lambda *_a: ok())
        self.panel.set_child(panel)
        self.panel.set_reveal_child(True)
        self.stack.set_visible_child_name("list")
        GLib.idle_add(lambda: (focus.grab_focus(), False)[1])

    @staticmethod
    def _entries(box):
        out, c = [], box.get_first_child()
        while c is not None:
            if isinstance(c, (Gtk.Entry, Gtk.PasswordEntry)):
                out.append(c)
            c = c.get_next_sibling()
        return out

    def hide_panel(self):
        self.panel.set_reveal_child(False)


class BluetoothList(_ListBase):
    """Paired and nearby Bluetooth devices; click to connect/disconnect or pair."""

    def __init__(self, ctl=None, mode="flyout", parent_getter=None, on_status=None, max_height=320,
                 show_remove=False):
        super().__init__(mode=mode, parent_getter=parent_getter, on_status=on_status, max_height=max_height)
        self.ctl = ctl or btctl.BtCtl()
        self.show_remove = show_remove
        self.working = None
        self.scanning = False
        self.list_page.append(self.scroller)
        self.nearby_note = label("", css=("dim",), wrap=True)
        self.list_page.append(self.nearby_note)
        _p, _d, extra = self._empty_page("off", "bluetooth-disabled-symbolic", "Bluetooth is off")
        extra.append(button("Turn on Bluetooth", css=("suggested-action", "pill") if mode == "settings"
                            else ("pill-button",), cb=lambda: self.set_powered(True)))
        self._empty_page("nohw", "bluetooth-disabled-symbolic", "No Bluetooth adapter found")
        self._empty_page("hardblock", "airplane-mode-symbolic", "Bluetooth is blocked")
        self._empty_page("service", "dialog-warning-symbolic", "Bluetooth service not running")

    def _snapshot(self, periodic=False, scan=False):
        return self.ctl.snapshot(scan=scan)

    def scan(self):
        self.scanning = True
        self.nearby_note.set_label("Searching for devices… Put your device in pairing mode.")
        self.refresh(scan=True)

    def _done(self, snap, err):
        if self.scanning and snap is not None:
            self.scanning = False
        super()._done(snap, err)

    def apply(self, snap):
        state = btctl.bt_state(snap)
        ad = snap.get("adapter") or {}
        if state != "list":
            text = {"service": snap.get("error") or "",
                    "hardblock": (ad.get("rfkill") or {}).get("message") or "",
                    "nohw": snap.get("error") or "This PC has no Bluetooth adapter, or its driver is not loaded.",
                    "off": "Turn it on to connect headphones, mice, keyboards and phones."}[state]
            self.show_empty(state, text)
            return
        self.stack.set_visible_child_name("list")
        clear(self.listbox)
        devs = snap.get("devices") or []
        paired = [d for d in devs if d["paired"]]
        nearby = [d for d in devs if not d["paired"] and not d["unnamed"]]
        if paired:
            self.listbox.append(self._section("Your devices"))
            for d in paired:
                self.listbox.append(self._row(d))
        if nearby:
            self.listbox.append(self._section("Nearby"))
            for d in nearby:
                self.listbox.append(self._row(d))
        self.scroller.set_visible(bool(paired or nearby))
        if self.scanning:
            self.nearby_note.set_label("Searching for devices… Put your device in pairing mode.")
        elif not paired and not nearby:
            self.nearby_note.set_label("No devices yet. Choose “Add device” or the search button and put your "
                                       "device in pairing mode.")
        else:
            self.nearby_note.set_label("")
        self.nearby_note.set_visible(bool(self.nearby_note.get_label()))

    def _section(self, text):
        row = Gtk.ListBoxRow(activatable=False, selectable=False)
        row.set_child(label(text, css=("net-section", "dim"), margin_start=6))
        return row

    def _row(self, d):
        row = Gtk.ListBoxRow()
        row.add_css_class("net-row")
        row.dev = d
        box = Gtk.Box(spacing=12)
        box.append(icon(d["icon_name"], 20))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        texts.append(label(d["name"], css=("net-title",), ellipsize=True))
        if self.working == d["mac"]:
            sub = "Pairing…" if not d["paired"] else "Working…"
        elif d["connected"]:
            sub = "Connected" + (f" · battery {d['battery']}%" if d.get("battery") is not None else "")
        elif d["paired"]:
            sub = f"{d['type']} · not connected"
        else:
            sub = f"{d['type']} · click to pair"
        texts.append(label(sub, css=("dim",), ellipsize=True))
        box.append(texts)
        if self.working == d["mac"]:
            box.append(Gtk.Spinner(spinning=True))
        if d["paired"] and self.show_remove:
            box.append(button("", icon_name="user-trash-symbolic", tooltip="Remove device",
                              css=("flat", "net-small-button"),
                              cb=lambda m=d["mac"], n=d["name"]: self.ask_remove(m, n)))
        row.set_child(box)
        return row

    def set_powered(self, on):
        self.act(self.ctl.set_powered, on)

    def _activate(self, row):
        d = getattr(row, "dev", None)
        if d is None or self.working:
            return
        self.working = d["mac"]
        if self.snap:
            self.apply(self.snap)
        if d["connected"]:
            fn = self.ctl.disconnect
        elif d["paired"]:
            fn = self.ctl.connect
        else:
            fn = self.ctl.pair_and_connect

        def after(_err):
            self.working = None
        self.act(fn, d["mac"], after=after)

    def ask_remove(self, mac, name):
        if self.mode != "settings":
            self.act(self.ctl.remove, mac)
            return
        present_alert(self.parent_getter(), f"Remove “{name}”?",
                      "The device is unpaired. To use it again, pair it again.", None,
                      [("cancel", "Cancel"), ("remove", "Remove")],
                      lambda rid: rid == "remove" and self.act(self.ctl.remove, mac), destructive="remove")

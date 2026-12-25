"""altura-shell main program.

Two layouts (layout.py): 'desktop' (taskbar, Start menu, desktop icons; the default) and 'phone' (status
bar, pull-down quick sheet, home grid, navigation bar, app switcher; ui/phone.py).
    altura-shell [--layout=desktop|phone]
"""
import os
import signal
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402

from . import (APP_ID, VERSION, config, controls, desktopentries, devices, ipc, layout,  # noqa: E402
               notifications, power, session, theme)
from .toplevels import ToplevelManager  # noqa: E402
from .ui.base import launch_entry, spawn  # noqa: E402
from .ui.desktop import Desktop  # noqa: E402
from .ui.flyouts import CalendarFlyout, NotificationCenter, PowerMenu, QuickSettings, Toasts  # noqa: E402
from .ui.panel import Panel  # noqa: E402
from .ui.startmenu import StartMenu  # noqa: E402

SQUEEKBOARD_BUS = ("sm.puri.OSK0", "/sm/puri/OSK0", "sm.puri.OSK0")


def run_async_many(argvs, callback=None):
    """Run several argv lists one after another without blocking; callback(last returncode, joined
    stdout). Stops at the first failure."""
    outs = []

    def step(i):
        if i >= len(argvs):
            if callback:
                callback(0, "\n".join(outs))
            return

        def done(rc, out):
            outs.append(out)
            if rc != 0:
                if callback:
                    callback(rc, "\n".join(outs))
                return
            step(i + 1)
        run_async(argvs[i], done)
    step(0)


def run_async(argv, callback=None):
    """Run argv without blocking the UI; callback(returncode, stdout) on completion."""
    try:
        proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
    except GLib.Error:
        if callback:
            callback(127, "")
        return

    def done(p, res):
        try:
            _ok, out, _err = p.communicate_utf8_finish(res)
        except GLib.Error:
            out = ""
        if callback:
            callback(p.get_exit_status() if p.get_if_exited() else 1, out or "")
    proc.communicate_utf8_async(None, None, done)


class Shell:
    def __init__(self, app, cli_layout=None):
        self.app = app
        self.cfg = config.load()
        self.layout = layout.resolve(cli_layout, cfg=self.cfg)
        self.phone = self.layout == "phone"
        self.apps = []
        self.status = {}
        self.tablet = False
        self.osk_proc = None
        self.osk_kind = None
        self.audio = None
        self.bri_led = None
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._monitors = []
        self.reload_apps()
        self.notif_store = notifications.Store()
        self.notif_server = notifications.Server(self.notif_store, self._notif_added, self._notif_removed)
        if self.phone:
            self._build_phone()
        else:
            self.desktop = Desktop(self)
            self.panel = Panel(self)
            self.start = StartMenu(self)
            self.quick = QuickSettings(self)
            self.calendar = CalendarFlyout(self)
            self.notif_center = NotificationCenter(self)
            self.toasts = Toasts(self)
            self.flyouts = [self.start, self.quick, self.calendar, self.notif_center]
        self.toplevels = ToplevelManager(self._toplevels_changed)
        self.ipc = ipc.Server(self.handle_command)
        self.apply_tablet()
        self.apply_css()

    def _build_phone(self):
        from .ui import phone
        self.desktop = None
        self.home = phone.PhoneHome(self)
        self.start = self.home.menu
        self.panel = phone.PhoneStatusBar(self)
        self.navbar = phone.PhoneNavBar(self)
        self.quick = phone.PhoneQuickSheet(self)
        self.notif_center = self.quick
        self.calendar = CalendarFlyout(self)
        self.power_menu = PowerMenu(self)
        self.switcher = phone.PhoneSwitcher(self)
        self.toasts = Toasts(self, phone=True)
        self.flyouts = [self.quick, self.calendar, self.power_menu, self.switcher]

    # ---- startup -------------------------------------------------------------------------------
    def start_up(self):
        if self.phone:
            self.start.rebuild()
            self.home.present()
            self.panel.present()
            self.navbar.present()
        else:
            self.desktop.rebuild()
            self.desktop.present()
            self.panel.present()
            self.start.rebuild()
        self.toplevels.start()
        try:
            self.ipc.start()
        except OSError as exc:
            print(f"altura-shell: control socket unavailable: {exc}", file=sys.stderr)
        self.notif_server.start()
        self._watch_app_dirs()
        self._watch_config()
        self.poll_status()
        GLib.timeout_add_seconds(5, self._poll_tick)
        self._schedule_clock()
        GLib.timeout_add_seconds(10, self._tablet_tick)

    def on_panel_mapped(self):
        path = session.write_ready()
        layout.write_layout_marker(self.layout)
        print(f"altura-shell {VERSION}: {'status bar' if self.phone else 'panel'} mapped, layout {self.layout}, "
              f"wrote {path}", file=sys.stderr)

    def monitor_size(self):
        display = Gdk.Display.get_default()
        mons = display.get_monitors()
        if mons.get_n_items() == 0:
            return None
        geo = mons.get_item(0).get_geometry()
        return geo.width, geo.height

    # ---- config / theme ------------------------------------------------------------------------
    def apply_css(self):
        css = theme.shell_css(self.cfg["accent"], self.cfg["color_scheme"], self.tablet, phone=self.phone)
        try:
            self.css.load_from_string(css)
        except AttributeError:
            self.css.load_from_data(css.encode())
        settings = Gtk.Settings.get_default()
        settings.set_property("gtk-application-prefer-dark-theme", self.cfg["color_scheme"] == "dark")

    def update_cfg(self, **changes):
        config.save_user(changes)
        self.reload_cfg()

    def reload_cfg(self):
        old = self.cfg
        self.cfg = config.load()
        if old["wallpaper"] != self.cfg["wallpaper"]:
            self.panel.update_glass()
        if (old["color_scheme"], old["accent"]) != (self.cfg["color_scheme"], self.cfg["accent"]):
            session.apply_appearance(self.cfg)
        self.apply_tablet()
        self.apply_css()
        self.panel.rebuild_apps()
        self.panel.update_clock()
        self.start.rebuild()
        self.panel.set_notification_count(len(self.notif_store), self.cfg["do_not_disturb"])
        if self.quick.visible:
            self.quick.refresh()

    def _watch_config(self):
        path = config.user_config_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._cfg_mon = Gio.File.new_for_path(os.path.dirname(path)).monitor_directory(Gio.FileMonitorFlags.NONE, None)
        self._cfg_pending = None

        def changed(_m, f, _o, _e):
            if f.get_basename() != os.path.basename(path):
                return
            if self._cfg_pending:
                GLib.source_remove(self._cfg_pending)
            self._cfg_pending = GLib.timeout_add(300, self._cfg_fire)
        self._cfg_mon.connect("changed", changed)

    def _cfg_fire(self):
        self._cfg_pending = None
        if config.load() != self.cfg:
            self.reload_cfg()
        return False

    # ---- apps ----------------------------------------------------------------------------------
    def reload_apps(self):
        self.apps = desktopentries.load_applications()

    def _watch_app_dirs(self):
        self._app_mons = []
        self._apps_pending = None
        for d in desktopentries.xdg_application_dirs():
            try:
                os.makedirs(d, exist_ok=True) if d.startswith(os.path.expanduser("~")) else None
                mon = Gio.File.new_for_path(d).monitor_directory(Gio.FileMonitorFlags.NONE, None)
            except (GLib.Error, OSError):
                continue
            mon.connect("changed", self._apps_changed)
            self._app_mons.append(mon)

    def _apps_changed(self, *_a):
        if self._apps_pending:
            GLib.source_remove(self._apps_pending)
        self._apps_pending = GLib.timeout_add(1000, self._apps_fire)

    def _apps_fire(self):
        self._apps_pending = None
        self.reload_apps()
        self.start.rebuild()
        self.panel.rebuild_apps()
        return False

    def launch(self, entry):
        if entry is None:
            return
        launch_entry(entry)
        try:
            self.cfg = dict(self.cfg, usage=config.record_launch(self.cfg.get("usage", {}), entry.id))
            config.save_user({"usage": self.cfg["usage"]})
        except OSError:
            pass

    def open_settings(self, page=None):
        spawn(["altura-settings"] + ([f"--page={page}"] if page else []))

    def power(self, action):
        spawn(power.command_for(action))

    def _toplevels_changed(self):
        self.panel.rebuild_apps()
        if self.phone and self.switcher.visible:
            self.switcher.rebuild()

    # ---- phone navigation ----------------------------------------------------------------------
    def go_home(self):
        """Phone Home button: close sheets, minimise every app window, show the home grid."""
        self.close_flyouts()
        for t in list(self.toplevels.toplevels.values()):
            if not t.minimized:
                self.toplevels.minimize(t)
        self.start.show()

    def toggle_switcher(self):
        self.switcher.toggle()

    # ---- flyouts / ipc -------------------------------------------------------------------------
    def close_flyouts(self, except_=None):
        for f in self.flyouts:
            if f is not except_:
                f.hide()

    def handle_command(self, cmd):
        if cmd == "ping":
            return "pong"
        if cmd == "version":
            return VERSION
        if self.phone and cmd in ("toggle-start", "show-start", "show-desktop"):
            self.go_home()
        elif self.phone and cmd == "hide-start":
            self.start.hide()
        elif cmd == "toggle-start":
            self.start.toggle()
        elif cmd == "show-start":
            self.start.show()
        elif cmd == "hide-start":
            self.start.hide()
        elif cmd == "toggle-quick-settings":
            self.quick.toggle()
        elif cmd == "show-wifi":
            self.quick.show_page("wifi")
        elif cmd == "show-bluetooth":
            self.quick.show_page("bluetooth")
        elif cmd == "toggle-calendar":
            self.calendar.toggle()
        elif cmd == "toggle-notifications":
            self.notif_center.toggle()
        elif cmd == "show-desktop":
            self.close_flyouts()
            self.toplevels.show_desktop()
        elif cmd == "reload":
            self.reload_apps()
            self.reload_cfg()
            if self.desktop is not None:
                self.desktop.rebuild()
        elif cmd == "quit":
            GLib.idle_add(self.app.quit)
        return "ok"

    # ---- notifications -------------------------------------------------------------------------
    def _notif_added(self, n):
        self.panel.set_notification_count(len(self.notif_store), self.cfg["do_not_disturb"])
        self.toasts.show(n)
        if self.notif_center.visible:
            self.notif_center.rebuild()

    def _notif_removed(self, nid):
        self.panel.set_notification_count(len(self.notif_store), self.cfg["do_not_disturb"])
        self.toasts.hide(nid)
        if self.notif_center.visible:
            self.notif_center.rebuild()

    # ---- status polling ------------------------------------------------------------------------
    def _poll_tick(self):
        self.poll_status()
        return True

    def poll_status(self):
        def net(rc, out):
            info = controls.parse_nmcli_devices(out) if rc == 0 else {"kind": "none", "connection": ""}
            self.status["network_name"] = info["connection"]
            self.status["network_kind"] = info["kind"]
            if info["kind"] == "wifi":
                run_async(controls.nmcli_wifi_signal(), lambda rc2, out2: self._set_net(
                    info, controls.parse_wifi_signal(out2) if rc2 == 0 else None))
            else:
                self._set_net(info, None)
        run_async(controls.nmcli_status(), net)

        def radio(rc, out):
            self.status["wifi_available"] = rc == 0
            self.status["wifi_on"] = rc == 0 and out.strip() == "enabled"
        run_async(controls.nmcli_wifi_radio(), radio)

        backend = controls.audio_backend()
        self.audio = backend

        def vol(rc, out):
            v = controls.parse_volume(backend, out) if rc == 0 else None
            self.status["volume"] = v
            icon = controls.volume_icon(v[0], v[1]) if v else "audio-volume-muted-symbolic"
            self.status["volume_icon"] = icon
            self.panel.set_volume(icon, f"Volume {round(v[0] * 100)}%{' (muted)' if v[1] else ''}" if v
                                  else "No sound output")
        argvs = controls.volume_argvs(backend)
        if argvs:
            run_async_many(argvs["get"], vol)
        else:
            vol(1, "")

        target = controls.brightness_target(devices.backlights(), controls.list_leds())
        if target is False:
            self.bri_led = None
            self.status["brightness"] = None
        else:
            self.bri_led = target
            run_async(controls.brightness_get(target), lambda rc, out: self.status.__setitem__(
                "brightness", controls.parse_brightness(out) if rc == 0 else None))
        if self.phone:
            self.panel.update_banner()
        bats = devices.batteries()
        if bats:
            b = bats[0]
            info = dict(b, icon=devices.battery_icon(b["capacity"], b["status"]))
            self.status["battery"] = info
            self.panel.set_battery(info)
        else:
            self.status["battery"] = None
            self.panel.set_battery(None)

    def _set_net(self, info, signal_strength):
        icon = controls.network_icon(info["kind"], signal_strength)
        tip = {"ethernet": "Wired: ", "wifi": "Wi-Fi: "}.get(info["kind"], "Not connected")
        self.panel.set_network(icon, tip + (info["connection"] if info["kind"] != "none" else ""))

    def set_wifi(self, on):
        run_async(controls.nmcli_set_wifi(on), lambda *_a: self.poll_status())

    def set_volume(self, fraction):
        argvs = controls.volume_argvs(self.audio or controls.audio_backend())
        if argvs:
            run_async(argvs["set"](fraction), lambda *_a: self.poll_status())

    def toggle_mute(self):
        argvs = controls.volume_argvs(self.audio or controls.audio_backend())
        if argvs:
            run_async(argvs["toggle_mute"], lambda *_a: (self.poll_status(), self.quick.refresh()))

    def set_brightness(self, percent):
        run_async(controls.brightness_set(percent, self.bri_led))

    def _schedule_clock(self):
        self.panel.update_clock()
        now = GLib.DateTime.new_now_local()
        GLib.timeout_add(max(200, (60 - now.get_second()) * 1000), self._clock_tick)

    def _clock_tick(self):
        self._schedule_clock()
        return False

    # ---- tablet / on-screen keyboard -----------------------------------------------------------
    def _tablet_tick(self):
        if self.cfg["tablet_mode"] == "auto" and not self.phone:
            before = self.tablet
            self.apply_tablet()
            if before != self.tablet:
                self.apply_css()
        return True

    def apply_tablet(self):
        tablet = True if self.phone else devices.tablet_active(self.cfg["tablet_mode"])
        changed = tablet != self.tablet or not hasattr(self, "_tablet_applied")
        self._tablet_applied = True
        self.tablet = tablet
        if changed:
            self.panel.set_tablet(tablet)
            self.start.set_tablet(tablet)
            self.start.rebuild()
            self.panel.rebuild_apps()
            if tablet:
                self._start_osk()
            else:
                self._stop_osk()

    def _start_osk(self):
        self.osk_kind = layout.osk_choice(self.cfg.get("osk", "auto"))
        if self.osk_kind == "squeekboard":
            self._start_squeekboard()
            return
        if self.osk_proc is not None and self.osk_proc.poll() is None:
            return
        import shutil
        import subprocess
        if shutil.which("wvkbd-mobintl") is None:
            return
        self.osk_proc = subprocess.Popen(
            ["wvkbd-mobintl", "--hidden", "-L", "260", "-H", "300", "--bg", "141B3D", "--fg", "2B2F7A",
             "--fg-sp", "1C2150", "--press", "3D8BFF", "--press-sp", "3D8BFF", "--text", "F4F6FF",
             "--text-sp", "B8C2E6", "--fn", "Inter 18"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # squeekboard (input-method based; shows itself when a text field gets focus). The session normally
    # starts it; the shell starts one only when nobody owns its D-Bus name, and stops only that one.
    def _squeekboard_call(self, method, params, timeout=1000):
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        return bus.call_sync(SQUEEKBOARD_BUS[0], SQUEEKBOARD_BUS[1], *method, params, None,
                             Gio.DBusCallFlags.NONE, timeout, None)

    def _squeekboard_running(self):
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            res = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                "NameHasOwner", GLib.Variant("(s)", (SQUEEKBOARD_BUS[0],)),
                                GLib.VariantType("(b)"), Gio.DBusCallFlags.NONE, 1000, None)
            return bool(res.unpack()[0])
        except GLib.Error:
            return False

    def _start_squeekboard(self):
        if self._squeekboard_running() or (self.osk_proc is not None and self.osk_proc.poll() is None):
            return
        import subprocess
        try:
            self.osk_proc = subprocess.Popen(["squeekboard"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as exc:
            print(f"altura-shell: cannot start squeekboard: {exc}", file=sys.stderr)

    def _toggle_squeekboard(self):
        try:
            res = self._squeekboard_call(("org.freedesktop.DBus.Properties", "Get"),
                                         GLib.Variant("(ss)", (SQUEEKBOARD_BUS[2], "Visible")))
            visible = bool(res.unpack()[0])
            self._squeekboard_call((SQUEEKBOARD_BUS[2], "SetVisible"), GLib.Variant("(b)", (not visible,)))
        except GLib.Error as exc:
            print(f"altura-shell: squeekboard not reachable: {exc.message}", file=sys.stderr)

    def _stop_osk(self):
        if self.osk_proc is not None and self.osk_proc.poll() is None:
            self.osk_proc.terminate()
        self.osk_proc = None

    def toggle_osk(self):
        self._start_osk()
        if self.osk_kind == "squeekboard":
            self._toggle_squeekboard()
        elif self.osk_proc is not None:
            os.kill(self.osk_proc.pid, signal.SIGRTMIN)

    def shutdown(self):
        self._stop_osk()
        self.ipc.stop()
        session.clear_ready()
        layout.clear_layout_marker()


def main(argv=None):
    argv = sys.argv if argv is None else argv
    if "--version" in argv:
        print(VERSION)
        return 0
    try:
        cli_layout, _rest = layout.parse_args(argv[1:])
    except layout.UsageError as exc:
        print(f"altura-shell: {exc}", file=sys.stderr)
        return 2
    # The layer-shell preload is for this process only; nothing the shell launches may inherit it.
    session.strip_layer_shell_preload()
    Gtk.init()
    if not LayerShell.is_supported():
        print("altura-shell: the compositor does not support wlr-layer-shell (or gtk4-layer-shell was "
              "not preloaded); run it inside labwc via /usr/bin/altura-shell", file=sys.stderr)
        return 1
    app = Gtk.Application(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
    holder = {}

    def activate(a):
        if "shell" in holder:
            return
        a.hold()
        shell = Shell(a, cli_layout)
        holder["shell"] = shell
        shell.start_up()

    def shutdown(_a):
        if "shell" in holder:
            holder["shell"].shutdown()
    app.connect("activate", activate)
    app.connect("shutdown", shutdown)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (app.quit(), False)[1])
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, lambda: (app.quit(), False)[1])
    return app.run([argv[0]])

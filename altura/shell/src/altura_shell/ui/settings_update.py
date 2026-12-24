"""Settings > Update & security: check for and install updates with PackageKit (pkcon), last update time,
Secure Boot state."""
from gi.repository import GLib, Gtk

from . import settings_common as c
from ..sysconf import updates


class UpdatePage:
    def __init__(self, win):
        self.win = win
        self.busy = False
        g = c.group("Updates", "Altura OS gets its updates from the Debian 13 package archive.")
        last = updates.last_update()
        self.status = c.row("Status", f"Last updated: {last}" if last else "No update has been installed yet",
                            "software-update-available-symbolic")
        g.add(self.status)
        self.progress = Gtk.ProgressBar(show_text=True, margin_top=8, visible=False)
        g.add(self.progress)
        self.list_label = Gtk.Label(xalign=0, wrap=True, margin_top=8, visible=False, selectable=True)
        self.list_label.add_css_class("dim-label")
        g.add(self.list_label)
        box = Gtk.Box(spacing=8, margin_top=10)
        if c.have("pkcon"):
            self.check_btn = Gtk.Button(label="Check for updates")
            self.check_btn.add_css_class("suggested-action")
            self.check_btn.add_css_class("pill")
            self.check_btn.connect("clicked", lambda *_a: self.check())
            self.install_btn = Gtk.Button(label="Install updates", visible=False)
            self.install_btn.add_css_class("pill")
            self.install_btn.connect("clicked", lambda *_a: self.install())
            box.append(self.check_btn)
            box.append(self.install_btn)
        else:
            c.set_subtitle(self.status, (self.status.get_subtitle() or "") + ". PackageKit tools (pkcon) are "
                           "not installed; use Software.")
        if c.have("gnome-software"):
            sw = Gtk.Button(label="Open Software")
            sw.add_css_class("pill")
            sw.connect("clicked", lambda *_a: win.runner.spawn(["gnome-software", "--mode=updates"]))
            box.append(sw)
        g.add(box)
        sec = c.group("Security")
        sb = updates.secure_boot_state()
        sec.add(c.row("Secure Boot", updates.SECURE_BOOT_TEXT[sb], "security-high-symbolic"))
        self.page = c.page(g, sec)

    def _line(self, line):
        pct = updates.parse_percentage(line)
        if pct is not None and 0 <= pct <= 100:
            GLib.idle_add(lambda: (self.progress.set_fraction(pct / 100), self.progress.set_text(f"{pct}%"), False)[2])

    def _busy(self, on, text=""):
        self.busy = on
        self.check_btn.set_sensitive(not on)
        self.install_btn.set_sensitive(not on)
        self.progress.set_visible(on)
        self.progress.set_fraction(0)
        if text:
            c.set_subtitle(self.status, text)

    def check(self):
        if self.busy:
            return
        self._busy(True, "Checking for updates...")

        def work():
            self.win.runner.stream(["pkcon", "refresh"], self._line, timeout=900)
            return self.win.runner.run(["pkcon", "get-updates", "--plain"], timeout=300)

        def done(r):
            self._busy(False)
            if isinstance(r, Exception):
                c.set_subtitle(self.status, f"Could not check: {r}")
                return
            pk = updates.parse_get_updates(r.out)
            if pk:
                c.set_subtitle(self.status, f"{len(pk)} updates available")
                names = ", ".join(p["package"] for p in pk[:40]) + (" ..." if len(pk) > 40 else "")
                self.list_label.set_label(names)
                self.list_label.set_visible(True)
                self.install_btn.set_visible(True)
            elif r.ok or updates.no_updates(r.out):
                c.set_subtitle(self.status, "Altura OS is up to date")
                self.list_label.set_visible(False)
                self.install_btn.set_visible(False)
            else:
                c.set_subtitle(self.status, f"Could not check: {c.error_text(r)}")
        c.in_thread(work, done)

    def install(self):
        if self.busy:
            return
        self._busy(True, "Installing updates... keep the PC switched on")

        def done(r):
            self._busy(False)
            ok = getattr(r, "ok", False)
            c.set_subtitle(self.status, "Updates installed. Restart the PC to finish." if ok
                           else f"Updates were not installed: {c.error_text(r)}")
            if ok:
                self.install_btn.set_visible(False)
                self.list_label.set_visible(False)
        c.in_thread(lambda: self.win.runner.stream(["pkcon", "update", "-y", "--plain"], self._line, timeout=7200),
                    done)


def build_page(win):
    return UpdatePage(win).page

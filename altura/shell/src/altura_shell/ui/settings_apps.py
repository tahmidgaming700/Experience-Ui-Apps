"""Settings > Apps: default apps, startup apps, Windows apps (Wine), Android apps (Waydroid), Flathub and
the list of installed apps (Flatpak apps can be uninstalled here; others open Software)."""
import os
import shutil

from gi.repository import Adw, Gtk

from . import settings_common as c
from .. import appsupport, desktopentries
from ..sysconf import apps as appslogic, defaultapps


class AppsPage:
    def __init__(self, win):
        self.win = win
        self.page = Adw.PreferencesPage()
        self.apps = desktopentries.load_applications()
        self.page.add(self._defaults())
        self.page.add(self._startup())
        self.support_groups = []
        self._support()
        self.installed_group = c.group("Installed apps")
        self.installed_rows = []
        self.page.add(self.installed_group)
        self._installed()

    # ---- default apps ----------------------------------------------------------------------------
    def _defaults(self):
        g = c.group("Default apps", "Which app opens web links, email, folders, music, videos and pictures")
        for key, label, mimes in defaultapps.CATEGORIES:
            cands = defaultapps.candidates(self.apps, key)
            if not cands:
                g.add(c.row(label, "No app for this is installed"))
                continue
            names = [a.name for a in cands]
            combo = c.combo_row(label, "", names, -1, lambda i, key=key, cands=cands: self._set_default(key, cands[i]))
            g.add(combo)

            def got(r, combo=combo, cands=cands):
                cur = r.out.strip() if r.ok else ""
                ids = [a.id for a in cands]
                if cur in ids:
                    c.set_combo_quiet(combo, ids.index(cur))
                else:
                    combo.set_subtitle("Not set" if not cur else GLib_escape(cur))
                    c.set_combo_quiet(combo, Gtk.INVALID_LIST_POSITION)
            c.run(self.win, defaultapps.query_argv(mimes[0]), got, timeout=10)
        return g

    def _set_default(self, key, app):
        c.run_many(self.win, defaultapps.set_argvs(key, app.id),
                   lambda r: self.win.toast(f"{app.name} is now the default" if r is None or r.ok
                                            else c.error_text(r)))

    # ---- startup apps ----------------------------------------------------------------------------
    def _startup(self):
        g = c.group("Startup apps", "Apps that start when you sign in")
        items = appslogic.startup_apps()
        if not items:
            g.add(c.row("No startup apps", "Apps that add themselves to ~/.config/autostart appear here."))
        for entry, enabled, user_path in items:
            def toggle(on, entry=entry, user_path=user_path):
                try:
                    text = appslogic.autostart_override(entry.path, on)
                    os.makedirs(os.path.dirname(user_path), exist_ok=True)
                    with open(user_path, "w", encoding="utf-8") as fh:
                        fh.write(text)
                except OSError as exc:
                    self.win.toast(f"Could not change {entry.name}: {exc}")
            r = c.switch_row(entry.name, entry.comment or "", enabled, toggle)
            g.add(r)
        return g

    # ---- Windows / Android / Flathub -------------------------------------------------------------
    def _support(self):
        for grp in self.support_groups:
            self.page.remove(grp)
        self.support_groups = [self._windows(), self._android(), self._flathub()]
        for grp in self.support_groups:
            self.page.add(grp)
        # keep the installed list last
        if hasattr(self, "installed_group"):
            self.page.remove(self.installed_group)
            self.page.add(self.installed_group)

    def _windows(self):
        wine = appsupport.wine_status()
        g = c.group("Windows apps", "Windows programs (.exe, .msi) open with Wine. Many run well, but not all of "
                                    "them do, and games with anti-cheat do not run.")
        wr = c.status_row("Wine", wine["installed"], "Installed", "Not installed", "application-x-executable-symbolic")
        g.add(wr)
        if not wine["installed"]:
            return g
        c.run(self.win, [wine["command"], "--version"],
              lambda r: r.ok and c.set_subtitle(wr, f"Installed ({r.out.strip()})"), timeout=20)
        from ..handlers.windows_app import prefix_dir, prefix_ready
        env = dict(os.environ)
        prefix = prefix_dir(env)
        ready = prefix_ready(prefix)
        pr = c.row("Windows environment", "Created" if ready else "Created the first time you open a Windows program")
        pr.add_suffix(c.button("Open Wine configuration", lambda: self.win.runner.spawn(
            [wine["command"], "winecfg"], dict(env, WINEPREFIX=prefix))))
        g.add(pr)
        if ready:
            def remove():
                c.in_thread(lambda: shutil.rmtree(prefix, ignore_errors=True),
                            lambda _r: (self.win.toast("Windows apps data removed"), self._support()))
            g.add(c.button_row("Remove Windows apps data", f"Deletes {prefix}, including installed Windows "
                               "programs and their settings", "Remove...",
                               lambda: self.win.confirm("Remove Windows apps data?",
                                                        "All Windows programs installed with Wine and their files in "
                                                        f"{prefix} are deleted. This cannot be undone.",
                                                        "Remove", remove, destructive=True),
                               destructive=True))
        return g

    def _android(self):
        wd = appsupport.waydroid_status()
        g = c.group("Android apps", "Altura OS is not Android. Android apps run in Waydroid, a container. Its first "
                                    "setup downloads Android system images (LineageOS-based, about 1 GB) after you "
                                    "confirm.")
        g.add(c.status_row("Waydroid", wd["installed"], "Installed", "Not installed", "phone-symbolic"))
        if not wd["installed"]:
            return g
        ir = c.status_row("Android system images", wd["initialised"], "Downloaded and set up", "Not downloaded yet")
        if wd["initialised"]:
            ir.add_suffix(c.button("Open Android", lambda: self.win.runner.spawn(["waydroid", "show-full-ui"])))
        else:
            ir.add_suffix(c.button("Set up...", self._waydroid_setup, suggested=True))
        g.add(ir)
        return g

    def _waydroid_setup(self):
        def go():
            self.win.toast("Downloading Android system images... this can take a while")
            c.run(self.win, ["pkexec", "waydroid", "init"],
                  lambda r: (self.win.toast("Android app support is ready" if r.ok else "Android setup failed"),
                             self._support()), timeout=3600)
        self.win.confirm("Download Android system images?",
                         "Waydroid will download its Android system images (LineageOS-based, about 1 GB) from the "
                         "Waydroid download servers and set them up. You will be asked for the administrator "
                         "password.", "Download", go)

    def _flathub(self):
        fp = appsupport.flatpak_status()
        g = c.group("Flathub", "Linux apps from Flathub, installed with Flatpak.")
        g.add(c.status_row("Flatpak", fp["installed"], "Installed", "Not installed", "package-x-generic-symbolic"))
        if fp["installed"]:
            fr = c.status_row("Flathub", fp["flathub"], "Added", "Not added")
            fr.add_suffix(c.button("Browse Flathub" if fp["flathub"] else "Add Flathub", self._flathub_action))
            g.add(fr)
        return g

    def _flathub_action(self):
        if appsupport.flatpak_status()["flathub"]:
            self._open_software()
            return
        c.run(self.win, ["flatpak", "remote-add", "--user", "--if-not-exists", "flathub",
                         "https://dl.flathub.org/repo/flathub.flatpakrepo"],
              lambda r: (self.win.toast("Flathub added" if r.ok else "Could not add Flathub"), self._support()))

    def _open_software(self):
        if c.have("gnome-software"):
            self.win.runner.spawn(["gnome-software", "--mode=installed"])
        else:
            c.open_uri(self.win, "https://flathub.org/")

    # ---- installed apps --------------------------------------------------------------------------
    def _installed(self):
        c.clear_group(self.installed_group, self.installed_rows)
        self.installed_group.set_description(f"{len(self.apps)} apps. Flatpak apps can be uninstalled here; "
                                             "others are removed in Software.")
        exp = Adw.ExpanderRow(title="All apps", subtitle="Show the list")
        exp.add_prefix(Gtk.Image.new_from_icon_name("view-list-symbolic"))
        for a in self.apps:
            r = c.row(a.name, a.comment or a.id)
            img = Gtk.Image.new_from_icon_name(a.icon if a.icon and not a.icon.startswith("/") else
                                               "application-x-executable")
            img.set_pixel_size(24)
            r.add_prefix(img)
            ref = appslogic.flatpak_ref(a)
            if ref:
                r.add_suffix(c.button("Uninstall", lambda a=a, ref=ref: self._uninstall(a, ref)))
            else:
                r.add_suffix(c.button("Open Software", self._open_software, icon="system-software-install-symbolic"))
            exp.add_row(r)
        self.installed_group.add(exp)
        self.installed_rows.append(exp)

    def _uninstall(self, app, ref):
        def go():
            argv = appslogic.flatpak_uninstall_argv(ref, appslogic.is_user_flatpak(app))
            self.win.toast(f"Uninstalling {app.name}...")

            def done(r):
                self.win.toast(f"{app.name} uninstalled" if r.ok else f"Not uninstalled: {c.error_text(r)}")
                self.apps = desktopentries.load_applications()
                self._installed()
            c.run(self.win, argv, done, timeout=900)
        self.win.confirm(f"Uninstall {app.name}?", "The app is removed from this PC. Its data in your home folder "
                         "is kept.", "Uninstall", go, destructive=True)


def GLib_escape(text):
    from gi.repository import GLib
    return GLib.markup_escape_text(text)


def build_page(win):
    return AppsPage(win).page

"""Settings > Accounts: your name, password and automatic login."""
import os
import pwd

from gi.repository import Gtk

from . import settings_common as c
from ..sysconf import accounts, read_text, validate

HELPER = "/usr/libexec/altura/altura-settings-helper"
GREETD_CONFIG = "/etc/greetd/config.toml"


class AccountsPage:
    def __init__(self, win):
        self.win = win
        try:
            self.pw = pwd.getpwuid(os.getuid())
        except KeyError:
            self.pw = None
        self.page = c.page(self._head(), self._info(), self._password(), self._login())

    def _head(self):
        g = c.group()
        user = self.pw.pw_name if self.pw else "unknown"
        name = accounts.gecos_name(self.pw.pw_gecos) if self.pw else ""
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, halign=Gtk.Align.CENTER, margin_bottom=4)
        av = Gtk.Image.new_from_icon_name("avatar-default-symbolic")
        av.set_pixel_size(84)
        head.append(av)
        self.name_label = Gtk.Label(label=name or user)
        self.name_label.add_css_class("title-2")
        head.append(self.name_label)
        sub = Gtk.Label(label=f"Signed in as {user}")
        sub.add_css_class("dim-label")
        head.append(sub)
        g.add(head)
        return g

    def _info(self):
        g = c.group("Your info")
        user = self.pw.pw_name if self.pw else "unknown"
        name = accounts.gecos_name(self.pw.pw_gecos) if self.pw else ""
        self.name_row = c.row("Full name", name or "Not set", "avatar-default-symbolic")
        self.name_row.add_suffix(c.button("Change...", self._change_name))
        g.add(self.name_row)
        g.add(c.row("User name", user, "system-users-symbolic"))
        return g

    def _change_name(self):
        cur = accounts.gecos_name(self.pw.pw_gecos) if self.pw else ""

        def ok(vals):
            name = vals["name"].strip()
            try:
                validate.realname(name)
            except validate.Invalid as exc:
                self.win.toast(str(exc))
                return

            def work():
                r = None
                if os.path.exists("/usr/libexec/accounts-daemon"):
                    find, set_argv = accounts.realname_dbus_argvs(os.getuid(), name)
                    fr = self.win.runner.run(find, timeout=20)
                    path = accounts.parse_object_path(fr.out) if fr.ok else None
                    if path:
                        r = self.win.runner.run(set_argv(path), timeout=120)
                if r is None or not r.ok:
                    r = self.win.runner.run(["pkexec", HELPER, "set-realname", name], timeout=300)
                return r

            def done(r):
                if getattr(r, "ok", False):
                    self.name_label.set_label(name or (self.pw.pw_name if self.pw else ""))
                    c.set_subtitle(self.name_row, name or "Not set")
                    self.win.toast("Name changed")
                else:
                    self.win.toast(f"Name not changed: {c.error_text(r)}")
            c.in_thread(work, done)
        c.entry_dialog(self.win, "Change your name", "The name shown on the sign-in screen and in the Start menu.",
                       [("name", "Full name", False, cur)], "Change", ok)

    def _password(self):
        g = c.group("Password")
        g.add(c.button_row("Password", "Used to sign in, unlock the screen and approve system changes",
                           "Change...", self._change_password, "dialog-password-symbolic"))
        return g

    def _change_password(self):
        def ok(vals):
            if vals["new"] != vals["again"]:
                self.win.toast("The new passwords do not match")
                return
            if len(vals["new"]) < 1:
                self.win.toast("The new password is empty")
                return
            self.win.toast("Changing the password...")
            c.in_thread(lambda: accounts.change_password(vals["current"], vals["new"]), self._pw_done)
        c.entry_dialog(self.win, "Change your password", "Enter your current password, then the new one twice.",
                       [("current", "Current password", True, ""), ("new", "New password", True, ""),
                        ("again", "New password again", True, "")], "Change", ok)

    def _pw_done(self, res):
        ok, msg = res if isinstance(res, tuple) else (False, str(res))
        from gi.repository import Adw
        dlg = Adw.MessageDialog(transient_for=self.win, heading="Password changed" if ok else "Password not changed",
                                body=msg)
        dlg.add_response("ok", "OK")
        dlg.present()

    def _login(self):
        g = c.group("Sign-in options")
        text = read_text(GREETD_CONFIG)
        cur = validate.greetd_autologin_user(text)
        me = self.pw.pw_name if self.pw else ""
        if not text:
            g.add(c.row("Automatic sign-in", "Not available: the greetd login screen is not set up on this system.",
                        "system-lock-screen-symbolic"))
            return g
        sub = "Start the desktop without asking for the password when the PC starts. Anyone with access to the " \
              "PC can then use your account."
        if cur and cur != me:
            sub += f" Currently on for {cur}."
        self.auto = c.switch_row("Automatic sign-in", sub, cur == me, self._autologin)
        g.add(self.auto)
        return g

    def _autologin(self, on):
        if getattr(self, "_reverting", False):
            return
        me = self.pw.pw_name if self.pw else ""
        argv = ["pkexec", HELPER, "set-autologin"] + (["on", me] if on else ["off"])

        def done(r):
            if r.ok:
                self.win.toast("Automatic sign-in on" if on else "Automatic sign-in off")
            else:
                self.win.toast(f"Not changed: {c.error_text(r)}")
                self._reverting = True
                self.auto.set_active(not on)
                self._reverting = False
        c.run(self.win, argv, done, timeout=300)


def build_page(win):
    return AccountsPage(win).page

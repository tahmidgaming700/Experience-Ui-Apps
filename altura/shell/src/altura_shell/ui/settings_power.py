"""Settings > Power & battery: battery state, screen-off/lock/sleep timeouts (swayidle) and the
power button and lid actions (systemd-logind, through altura-settings-helper)."""
from gi.repository import GLib

from . import settings_common as c
from ..sysconf import powerinfo, prefs, read_text, sessionhelpers

HELPER = "/usr/libexec/altura/altura-settings-helper"
LOGIND_DROPIN = "/etc/systemd/logind.conf.d/50-altura-settings.conf"


class PowerPage:
    def __init__(self, win):
        self.win = win
        self.batt_group = c.group("Battery")
        self.batt_rows = []
        groups = [self.batt_group, self._idle_group(), self._buttons_group()]
        self.page = c.page(*groups)
        self.refresh()
        GLib.timeout_add_seconds(30, self.refresh)

    def refresh(self):
        if self.page.get_root() is None and self.batt_rows:
            return False   # window closed
        bats, on_ac = powerinfo.read_batteries()
        c.clear_group(self.batt_group, self.batt_rows)
        if not bats:
            r = c.row("No battery", "This PC runs on mains power" + (" (plugged in)." if on_ac else "."),
                      "ac-adapter-symbolic")
            self.batt_group.add(r)
            self.batt_rows.append(r)
            self.batt_group.set_visible(True)
        for b in bats:
            pct = powerinfo.percent(b)
            pct_n = pct or 0
            level = "full" if pct_n > 80 else "good" if pct_n > 40 else "low" if pct_n > 15 else "caution"
            charging = "-charging" if b["status"] == "Charging" else ""
            r = c.row(b["model"] or "Battery", powerinfo.describe(b), f"battery-{level}{charging}-symbolic")
            self.batt_group.add(r)
            self.batt_rows.append(r)
        return True

    def _idle_group(self):
        g = c.group("Screen and sleep", "When the PC is not used for a while")
        p = self.win.prefs
        labels = [prefs.human_timeout(s) for s in prefs.TIMEOUT_CHOICES]
        for key, title in (("lock_after", "Lock the screen after"), ("screen_off_after", "Turn off the screen after"),
                           ("sleep_after", "Put the PC to sleep after")):
            g.add(c.combo_row(title, "", labels, prefs.TIMEOUT_CHOICES.index(p[key]),
                              lambda i, key=key: self._idle(**{key: prefs.TIMEOUT_CHOICES[i]})))
        if not c.have("swayidle"):
            g.add(c.row("Not active", "swayidle is not installed, so these timeouts are not used.",
                        "dialog-warning-symbolic"))
        return g

    def _idle(self, **changes):
        p = self.win.save_prefs(**changes)
        c.in_thread(lambda: sessionhelpers.restart_idle(p, self.win.runner),
                    lambda ok: self.win.toast("Saved" if ok is True else "Saved; applies at next sign-in"))

    def _buttons_group(self):
        g = c.group("Power button and lid", "Applies after the next restart. Needs the administrator password.")
        cur = powerinfo.parse_logind(read_text(LOGIND_DROPIN))
        acts = [a for a, _l in powerinfo.BUTTON_ACTIONS]
        labels = [label for _a, label in powerinfo.BUTTON_ACTIONS]
        defaults = {"power": "poweroff", "lid": "suspend", "lid-ac": "suspend"}
        for key, title in (("power", "Pressing the power button"), ("lid", "Closing the lid (on battery)"),
                           ("lid-ac", "Closing the lid (plugged in)")):
            val = cur.get(key, defaults[key])
            g.add(c.combo_row(title, "", labels, acts.index(val) if val in acts else 0,
                              lambda i, key=key: self._logind(key, acts[i])))
        return g

    def _logind(self, key, action):
        c.run(self.win, ["pkexec", HELPER, "set-logind", key, action],
              lambda r: self.win.toast("Saved. Applies after the next restart." if r.ok
                                       else f"Not changed: {c.error_text(r)}"), timeout=300)


def build_page(win):
    return PowerPage(win).page

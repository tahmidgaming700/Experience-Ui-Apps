"""Settings > Notifications: do not disturb. The Altura OS notification server has no per-app list."""
from . import settings_common as c


def build_page(win):
    g = c.group("Notifications", "Do not disturb hides notification pop-ups; they still collect in the "
                                 "notification centre (Super+N).")
    g.add(c.switch_row("Do not disturb", "Hide notification pop-ups", win.cfg.get("do_not_disturb", False),
                       lambda on: (win.save(do_not_disturb=on),
                                   win.toast("Do not disturb on" if on else "Do not disturb off"))))
    info = c.group("Per-app settings")
    info.add(c.row("Turning off notifications for single apps", "Not available yet: the Altura OS notification "
                   "server shows every app's notifications. Use do not disturb, or the app's own settings.",
                   "dialog-information-symbolic"))
    return c.page(g, info)

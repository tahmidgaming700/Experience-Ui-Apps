"""Settings > Accessibility: text size, cursor size, high contrast, animations, on-screen keyboard."""
from . import settings_common as c
from ..sysconf import a11y


class A11yPage:
    def __init__(self, win):
        self.win = win
        g = c.group("Vision", "Apply to apps at once; the taskbar follows the next time it starts.")
        self.text = c.combo_row("Text size", "", [f"{int(s * 100)}%" for s in a11y.TEXT_SCALES], 0,
                                lambda i: self._set(a11y.text_scale_argv(a11y.TEXT_SCALES[i])))
        g.add(self.text)
        sizes = [s for s, _l in a11y.CURSOR_SIZES]
        self.cursor = c.combo_row("Mouse pointer size", "Apps use it at once; the desktop after the next sign-in",
                                  [label for _s, label in a11y.CURSOR_SIZES], 0,
                                  lambda i: self._set(a11y.cursor_size_argv(sizes[i])))
        g.add(self.cursor)
        self.hc = c.switch_row("High contrast", "Stronger borders and colours in apps", False,
                               lambda on: self._set(a11y.high_contrast_argv(on)))
        g.add(self.hc)
        self.anim = c.switch_row("Animation effects", "Turn off to reduce motion", True,
                                 lambda on: self._set(a11y.animations_argv(on)))
        g.add(self.anim)
        g2 = c.group("Interaction")
        osk = next((p for p in a11y.OSK_COMMANDS if c.have(p)), None)
        if osk:
            g2.add(c.switch_row("On-screen keyboard", "Show a keyboard on the screen (wvkbd)",
                                win.prefs.get("osk_enabled", False), lambda on: self._osk(osk, on)))
        else:
            g2.add(c.row("On-screen keyboard", "Not available: wvkbd is not installed."))
        self.page = c.page(g, g2)
        self._load()

    def _set(self, argv):
        if getattr(self, "_loading", False):
            return
        c.run(self.win, argv, lambda r: None if r.ok else self.win.toast(f"Not changed: {c.error_text(r)}"))

    def _load(self):
        def work():
            get = lambda s, k: a11y.parse_gvalue(self.win.runner.run(a11y.get_argv(s, k), timeout=10).out)  # noqa
            return {"text": get(a11y.IFACE, "text-scaling-factor"), "cursor": get(a11y.IFACE, "cursor-size"),
                    "hc": get(a11y.A11Y_IFACE, "high-contrast"), "anim": get(a11y.IFACE, "enable-animations")}

        def done(v):
            if isinstance(v, Exception):
                return
            self._loading = True
            sizes = [s for s, _l in a11y.CURSOR_SIZES]
            c.set_combo_quiet(self.text, a11y.TEXT_SCALES.index(a11y.nearest(a11y.TEXT_SCALES, v["text"])))
            c.set_combo_quiet(self.cursor, sizes.index(a11y.nearest(sizes, v["cursor"])))
            self.hc.set_active(v["hc"] is True)
            self.anim.set_active(v["anim"] is not False)
            self._loading = False
        c.in_thread(work, done)

    def _osk(self, prog, on):
        self.win.save_prefs(osk_enabled=on)
        if on:
            self.win.runner.spawn([prog, "-L", "300"])
        else:
            c.run(self.win, ["pkill", "-x", prog])


def build_page(win):
    return A11yPage(win).page

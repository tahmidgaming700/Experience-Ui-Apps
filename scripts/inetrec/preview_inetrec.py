#!/usr/bin/env python3
"""Approximate PNG previews of the Internet Recovery pages (needs Pillow; for review only).

  preview_inetrec.py IMAGE OUT_DIR

IMAGE is a packed Internet Recovery image (or a directory holding twres/). This extends the
layout sketcher of scripts/twrp/stock_style_preview.py with the objects these pages use
(buttons with fill/highlight/image, text boxes, inputs, overlays). There is no TWRP emulator:
fonts, text metrics and the keyboard differ from the phone, the keyboard is drawn as a plain
box, and nothing here was run on a phone. Treat the output as a layout sketch.
"""
import importlib.util
import os
import re
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sp = _load(os.path.join(REPO, "scripts", "twrp", "stock_style_preview.py"), "stock_style_preview")
color = sp.color


class Renderer(sp.Renderer):
    press = None          # (x, y) in theme units: the button under it is drawn highlighted

    def cond_ok(self, node):
        # TWRP compares numbers the atoi way: "87%" counts as 87 (tw_battery)
        saved = self.vars
        self.vars = {k: (re.match(r"-?\d+", v).group(0) if isinstance(v, str) and re.match(r"-?\d+\D", v) else v)
                     for k, v in saved.items()}
        try:
            return super().cond_ok(node)
        finally:
            self.vars = saved

    def obj(self, el):
        if el.tag in ("button", "textbox", "input", "keyboard", "terminal", "fill") and self.cond_ok(el):
            return getattr(self, "draw_" + el.tag)(el)
        return super().obj(el)

    def draw_fill(self, el):
        # TWRP blends a translucent fill over what is already drawn
        x, y, w, h, _ = self.place(el)
        if w > 0 and h > 0:
            self.canvas.alpha_composite(Image.new("RGBA", (w, h), color(self.val(el.get("color")))), (x, y))

    def draw_button(self, el):
        x, y, w, h, pl = self.place(el)
        img = self.find(el, "image")
        if img is not None and img.get("resource"):
            im = self.image(img.get("resource"))
            if pl == 4:
                x, y = x - im.width // 2, y - im.height // 2
            w, h = im.width, im.height
            self.blit(im, x, y)
        fill = self.find(el, "fill")
        if fill is not None and w > 0 and h > 0:
            self.canvas.alpha_composite(Image.new("RGBA", (w, h), color(self.val(fill.get("color")))), (x, y))
        hl = self.find(el, "highlight")
        if self.press and hl is not None:
            px, py = int(self.press[0] * self.sx), int(self.press[1] * self.sy)
            if x <= px < x + w and y <= py < y + h:
                over = Image.new("RGBA", (w, h), color(self.val(hl.get("color"))))
                self.canvas.alpha_composite(over, (x, y))
        label = el.findtext("text")
        f = self.find(el, "font")
        if label and f is not None:
            self.text_at(x + w / 2, y + h / 2, self.val(label), f.get("resource"),
                         self.val(f.get("color") or "%text_button_color%"), 4)

    def draw_textbox(self, el):
        x, y, w, h, _ = self.place(el)
        f = self.find(el, "font")
        font, base, lh = self.font(f.get("resource"))
        if not f.get("color"):
            return              # TWRP's text box without a font colour draws transparent text
        col = self.val(f.get("color"))
        yy = y

        def put(text):          # TWRP clips the list to its box: whole lines only
            if yy + lh <= y + h:
                self.d.text((x, yy + base), text, font=font, fill=color(col), anchor="ls")
        for t in el.findall("text"):
            words, line = self.val(t.text or "").split(" "), ""
            for wd in words:
                cand = (line + " " + wd).strip()
                if self.d.textlength(cand, font=font) > w and line:
                    put(line)
                    yy, line = yy + lh, wd
                else:
                    line = cand
            put(line)
            yy += lh
            if yy > y + h:
                break

    def draw_input(self, el):
        x, y, w, h, _ = self.place(el)
        f = self.find(el, "font")
        if f is not None and f.get("resource"):
            self.text_at(x, y + h / 2, self.val(el.findtext("text")), f.get("resource"), self.val("%text_color%"), 6)

    def draw_keyboard(self, el):
        x, y, w, h, _ = self.place(el)
        self.d.rectangle((x, y, x + w - 1, y + h - 1), fill=(28, 33, 48, 255))
        self.text_at(x + w / 2, y + h / 2, "(TWRP keyboard)", "font_s", "#8E96AD", 4)

    def draw_terminal(self, el):
        x, y, w, h, _ = self.place(el)
        self.d.rectangle((x, y, x + w - 1, y + h - 1), fill=(0, 0, 0, 255))

    def render_with(self, page, vars=None, press=None, overlay=None, **kw):
        self.press = press
        im = self.render(page, vars, **kw)
        if overlay:
            self.canvas = im.convert("RGBA")
            import PIL.ImageDraw
            self.d = PIL.ImageDraw.Draw(self.canvas)
            for c in self.theme.pages["main"][overlay]:
                self.obj(c)
            im = self.canvas.convert("RGB")
        self.press = None
        return im


BASE = {"tw_battery": "87%", "tw_time": "2:05 PM", "tw_no_battery_percent": "0", "tw_inetrec_net": "not connected",
        "tw_reboot_system": "1", "tw_reboot_recovery": "1", "tw_reboot_bootloader": "1", "tw_reboot_poweroff": "1",
        "tw_has_data_media": "1", "tw_samsung_navbar": "0"}
ONLINE = dict(BASE, tw_inetrec_net="wifi: wlan0 192.168.1.23/24")
INFO_LOG = ["Partitions and free space (read-only).", "== mounted file systems (size, used, free)",
            "Filesystem Size Used Available Use% Mounted on", "/dev/block/sda16 1.8G 9.4M 1.8G 1% /cache",
            "/dev/block/mmcblk1p1 29.7G 6.1G 23.6G 21% /external_sd", "== partitions on the phone (name: size)",
            "boot: 32 MB (sdd30)", "cache: 128 MB (sdd31)", "erecovery_ramdisk: 32 MB (sdd23)",
            "...(example lines drawn by the preview)", "Nothing was changed."]
BUILDS = ["01  Example OS 13 (keeps data)", "02  Example OS 14 (erases the phone)"]


def guide_vars(path, topic_id):
    """Variables of the Help pages for one topic of a guide file, laid out as the engine does
    (twrp/inetrec/ramdisk/inetrec/lib/guide.jq: lines as written while they fit)."""
    import json
    with open(path) as f:
        g = json.load(f)
    t = next(t for t in g["topics"] if t["id"] == topic_id)
    paras, cur = [], []
    for line in t["text"].split("\n"):
        if line.strip():
            cur.append(line.rstrip())
        elif cur:
            paras.append(cur)
            cur = []
    if cur:
        paras.append(cur)
    lines = []
    for p in paras:
        lines += ([""] if lines else []) + p
    lines = [x.replace("%", " percent") for x in lines[:60]]
    v = {f"tw_inetrec_hl{i:02d}": (lines[i - 1] if i <= len(lines) else "") for i in range(1, 61)}
    v.update(tw_inetrec_htitle=t["title"], tw_inetrec_hid=t["id"], tw_inetrec_hsize=str(max(1, -(-len(lines) // 12))),
             tw_inetrec_hsrc=f"Built-in guide, saved {g['updated']}", tw_inetrec_apps="get")
    topics = [f"{i:02d}  {x['title']}" for i, x in enumerate(g["topics"], 1)]
    status = (f"Showing the built-in guide (saved {g['updated']}). The online guide could not be read: "
              "not connected.")
    return v, topics, status


def shots(r):
    S = [
        ("01-home", "main2", BASE, {}),
        ("02-home-online-pressed", "main2", ONLINE, dict(press=(500, 332))),
        ("03-startup-menu", "main2", BASE, dict(overlay="inetrec_startup")),
        ("04-disk-tools", "inetrec_disk", BASE, {}),
        ("05-restore-from-backup", "inetrec_backup_hub", BASE, {}),
        ("06-network", "inetrec_net", ONLINE, {}),
        ("07-repair-diagnostics", "inetrec_repair", BASE, {}),
        ("08-partition-info", "inetrec_info", dict(BASE, tw_inetrec_infotitle="Partition info"), dict(log=INFO_LOG)),
        ("09-step-running", "inetrec_run", dict(ONLINE, tw_busy="1", ui_progress="35",
                                                tw_inetrec_running="Downloading and verifying..."),
         dict(log=["Downloading Example-OS-13.zip (812 MB)...", "38% (309 MB)"])),
        ("10-build-list", "inetrec_builds", ONLINE, dict(files_list=BUILDS)),
        ("11-confirm-erase", "inetrec_confirm_erase", dict(ONLINE, tw_inetrec_title="Example OS 14",
                                                          tw_inetrec_compat="ERASES THE PHONE: Format Data runs first",
                                                          tw_inetrec_tested="NOT BOOT-TESTED"), {}),
    ]
    guide = os.path.join(REPO, "twrp", "inetrec", "ramdisk", "inetrec", "etc", "guide.json")
    hv, topics, status = guide_vars(guide, "wifi-problems")
    S += [
        ("12-help-list", "inetrec_help", dict(BASE, tw_inetrec_hstatus=status), dict(files_list=topics)),
        ("13-help-topic", "inetrec_help_topic", dict(BASE, **hv), {}),
        ("14-error-help-for-this", "inetrec_error",
         dict(BASE, tw_inetrec_err="wpa_supplicant did not start: wlan0 could not be switched on. Try USB "
                                   "tethering instead."),
         dict(log=["Starting Wi-Fi and scanning...", "ERROR: wpa_supplicant did not start"])),
    ]
    for name, page, vars_, kw in S:
        yield name, r.render_with(page, vars_, **kw)


def main(argv):
    if len(argv) != 2:
        sys.exit(__doc__)
    r = Renderer(sp.tv.load_twres(argv[0]))
    os.makedirs(argv[1], exist_ok=True)
    for name, im in shots(r):
        p = os.path.join(argv[1], name + ".png")
        im.save(p, optimize=True)
        print(p)


if __name__ == "__main__":
    main(sys.argv[1:])

#!/usr/bin/env python3
"""Approximate PNG previews of the stock-style TWRP theme (needs Pillow; for review only).

  stock_style_preview.py THEME OUT_DIR

THEME is a recovery image or a directory holding twres/. There is no TWRP emulator: this
small renderer reads the theme XML (pages, templates, styles, variables, conditions) and draws
the objects the stock-style pages use - background, fill, text, image, animation, progressbar,
listbox, fileselector, console - at the JKM screen size (1080x2340), scaling theme coordinates
the way TWRP does for a 1080x1920 theme (x * 1.0, y * 1.21875; fonts and retainaspect images
unscaled). Text metrics, list spacing and the TrueType rasteriser differ slightly from TWRP's
minuitwrp; treat the output as a layout sketch, not a screenshot.
"""
import importlib.util
import io
import os
import re
import sys
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FB_W, FB_H = 1080, 2340


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tv = _load("twres_validate")


def color(s):
    s = s.strip().lstrip("#")
    if len(s) == 6:
        s += "FF"
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4, 6))


class Renderer:
    def __init__(self, files):
        self.files = files
        self.theme = tv.Theme(files)
        ui = self.theme.docs["ui.xml"].find("details/resolution")
        self.sx = FB_W / int(ui.get("width"))
        self.sy = FB_H / int(ui.get("height"))
        self.base_vars = dict(self.theme.variables.get("main", {}))
        self._fonts = {}

    # ---------------------------------------------------------- values
    def val(self, s, depth=0):
        if s is None:
            return ""
        s = re.sub(r"\{@[^=}]*=([^}]*)\}", r"\1", s)
        def rep(m):
            v = self.vars.get(m.group(1))
            return v if v is not None else m.group(0)
        out = re.sub(r"%([A-Za-z0-9_.]+)%", rep, s)
        return self.val(out, depth + 1) if out != s and "%" in out and depth < 5 else out

    def num(self, s, default=0):
        v = self.val(s)
        if v in ("", None):
            return default
        if v in self.vars:          # TWRP also resolves bare variable names in attributes
            v = self.vars[v]
        try:
            return int(float(v))
        except ValueError:
            return default

    def cond_ok(self, node):
        conds = list(node.findall("condition")) + [c for cs in node.findall("conditions") for c in cs.findall("condition")]
        for c in conds:
            v1n, op, v2n = c.get("var1"), c.get("op", "="), c.get("var2", "")
            btrue = not op.startswith("!")
            if v2n == "" and op != "modified":
                r = btrue if self.vars.get(v1n, "") != "" else not btrue
            elif v1n == "mounted":
                r = (v2n in self.mounted) == btrue
            elif op == "modified":
                r = False
            else:
                a = self.vars.get(v1n, v1n)
                b = self.vars.get(v2n, re.sub(r"\{@[^=}]*=([^}]*)\}", r"\1", v2n))
                r = not btrue
                if "=" in op and a == b:
                    r = btrue
                elif ">" in op and float(a or 0) > float(b or 0):
                    r = btrue
                elif "<" in op and float(a or 0) < float(b or 0):
                    r = btrue
            if not r:
                return False
        return True

    # ---------------------------------------------------------- resources
    def font(self, name):
        r = self.theme.fonts.get(self.scope, {}).get(name)
        key = (self.scope, name)
        if key not in self._fonts:
            data = self.files["fonts/" + r.get("filename")]
            size = int(r.get("size"))
            f = ImageFont.truetype(io.BytesIO(data), size)
            # as minuitwrp gr_ttf_calcMaxFontHeight: glyph boxes of '!'..'~' plus size/4
            boxes = [f.getbbox(chr(c), anchor="ls") for c in range(33, 127)]
            top, bot = min(b[1] for b in boxes), max(b[3] for b in boxes)
            base = -top + size // 4
            self._fonts[key] = (f, base, base + bot)          # font, baseline offset, max height
        return self._fonts[key]

    def image(self, name, frame=None):
        if frame is None:
            r = self.theme.images.get(self.scope, {}).get(name)
            fn = r.get("filename")
            fn = fn if "." in fn else fn + ".png"
        else:
            r = self.theme.anims.get(self.scope, {}).get(name)
            n = 0
            while "images/%s%03d.png" % (r.get("filename"), n + 1) in self.files:
                n += 1
            fn = "%s%03d.png" % (r.get("filename"), (frame - 1) % n + 1)
        im = Image.open(io.BytesIO(self.files["images/" + fn])).convert("RGBA")
        if r.get("retainaspect") is None and (self.sx != 1 or self.sy != 1):
            im = im.resize((max(1, int(im.width * self.sx)), max(1, int(im.height * self.sy))), Image.LANCZOS)
        return im

    def find(self, node, name):
        """TWRP FindNode: child element, else the element's style (style attr or element tag)."""
        c = node.find(name)
        if c is not None:
            return c
        st = self.theme.styles.get(node.get("style") or node.tag)
        return st.find(name) if st is not None else None

    # ---------------------------------------------------------- drawing
    def place(self, node):
        p = self.find(node, "placement")
        if p is None:
            return 0, 0, 0, 0, 0
        x = int(self.num(p.get("x")) * self.sx) if p.get("x") else 0
        y = int(self.num(p.get("y")) * self.sy) if p.get("y") else 0
        w = int(self.num(p.get("w")) * self.sx) if p.get("w") else 0
        h = int(self.num(p.get("h")) * self.sy) if p.get("h") else 0
        return x, y, w, h, self.num(p.get("placement"), 0)

    def text_at(self, x, y, s, fname, col, placement=0):
        f, base, h = self.font(fname)
        w = self.d.textlength(s, font=f)
        if placement in (4, 5):
            x -= w / 2
        elif placement in (1, 3):
            x -= w
        if placement in (4, 6):
            y -= h / 2
        elif placement in (2, 3):
            y -= h
        self.d.text((x, y + base), s, font=f, fill=color(col), anchor="ls")

    def blit(self, im, x, y, placement=0):
        if placement == 4:
            x, y = x - im.width // 2, y - im.height // 2
        elif placement == 5:
            x -= im.width // 2
        self.canvas.alpha_composite(im, (int(x), int(y)))

    def obj(self, el):
        if el.tag in ("action",) or not self.cond_ok(el):
            return
        if el.tag == "template":
            for c in self.theme.templates[el.get("name")]:
                self.obj(c)
            return
        if el.tag == "background":
            self.d.rectangle((0, 0, FB_W, FB_H), fill=color(self.val(el.get("color"))))
        elif el.tag == "fill":
            x, y, w, h, _ = self.place(el)
            self.d.rectangle((x, y, x + w - 1, y + h - 1), fill=color(self.val(el.get("color"))))
        elif el.tag == "text":
            x, y, _w, _h, pl = self.place(el)
            fnode = self.find(el, "font")
            col = self.val((fnode.get("color") if fnode is not None and fnode.get("color") else None) or el.get("color"))
            self.text_at(x, y, self.val(el.findtext("text")), fnode.get("resource"), col, pl)
        elif el.tag == "image":
            x, y, _w, _h, pl = self.place(el)
            self.blit(self.image(self.find(el, "image").get("resource")), x, y, pl)
        elif el.tag == "animation":
            x, y, _w, _h, pl = self.place(el)
            self.blit(self.image(self.find(el, "resource").get("name"), self.frame), x, y, pl)
        elif el.tag == "progressbar":
            x, y, _w, _h, _ = self.place(el)
            r = self.find(el, "resource")
            e, f = self.image(r.get("empty")), self.image(r.get("full"))
            v = float(self.vars.get(self.find(el, "data").get("name"), 0) or 0)
            self.blit(e, x, y)
            cut = int(f.width * max(0, min(100, v)) / 100)
            if cut:
                self.blit(f.crop((0, 0, cut, f.height)), x, y)
        elif el.tag in ("listbox", "fileselector"):
            self.scroll_list(el)
        elif el.tag == "console":
            x, y, w, h, _ = self.place(el)
            c = self.find(el, "color")
            fname = self.find(el, "font").get("resource")
            f, base, lh = self.font(fname)
            self.d.rectangle((x, y, x + w, y + h), fill=color(self.val(c.get("background"))))
            lines = self.log[-max(1, h // lh):]
            yy = y + h - lh * len(lines)
            for ln in lines:
                self.d.text((x, yy + base), ln, font=f, fill=color(self.val(c.get("foreground"))), anchor="ls")
                yy += lh

    def scroll_list(self, el):
        x, y, w, h, _ = self.place(el)
        fnode = self.find(el, "font")
        f, base, fh = self.font(fnode.get("resource"))
        spacing = int(self.num(fnode.get("spacing")) * self.sy)
        sep = self.find(el, "separator")
        seph = int(self.num(sep.get("height")) * self.sy) if sep is not None else 0
        bg = self.find(el, "background")
        if bg is not None and bg.get("color"):
            self.d.rectangle((x, y, x + w, y + h), fill=color(self.val(bg.get("color"))))
        icon = self.find(el, "icon")
        items = []
        if el.tag == "listbox":
            ic = self.image(icon.get("unselected")) if icon is not None and icon.get("unselected") else None
            items = [(self.val(li.get("name")), ic) for li in el.findall("listitem") if self.cond_ok(li)]
        else:
            fold = self.image(icon.get("folder")) if icon is not None else None
            fil = self.image(icon.get("file")) if icon is not None else None
            # TWRP lists folders first (".." shown as "(Up A Level)"), then files, no trailing "/"
            items = [("(Up A Level)" if n == ".." else n.rstrip("/"), fold if n.endswith("/") or n == ".." else fil)
                     for n in self.files_list]
        icw = max([i.width for _n, i in items if i is not None] or [0])
        ich = max([i.height for _n, i in items if i is not None] or [0])
        ih = max(fh, ich) + spacing + seph
        yy = y
        hdr = self.find(el, "header")
        if hdr is not None and el.findtext("text") is not None:
            hh = max(fh, ich) + spacing
            self.d.rectangle((x, yy, x + w, yy + hh), fill=color(self.val(hdr.get("background"))))
            self.text_at(x + icw + 5, yy + hh / 2, self.val(el.findtext("text")), fnode.get("resource"),
                         self.val(hdr.get("textcolor")), 6)
            sh = int(self.num(hdr.get("separatorheight")) * self.sy)
            self.d.rectangle((x, yy + hh - sh, x + w, yy + hh - 1), fill=color(self.val(hdr.get("separatorcolor"))))
            yy += hh
        hl = self.find(el, "highlight")
        for i, (name, ic) in enumerate(items):
            if yy + ih > y + h + ih // 2:
                break
            sel = (i == self.pressed)
            if sel and hl is not None:
                self.d.rectangle((x, yy, x + w - 1, yy + ih - 1), fill=color(self.val(hl.get("color"))))
            if ic is not None:
                self.blit(ic, x + (icw - ic.width) // 2, yy + (ih - ic.height) // 2)
            col = fnode.get("highlightcolor") if sel and fnode.get("highlightcolor") else fnode.get("color")
            self.text_at(x + icw + 5, yy + ih / 2, name, fnode.get("resource"), self.val(col), 6)
            yy += ih

    def render(self, page, vars=None, frame=1, pressed=None, mounted=("/external_sd",), files_list=(), log=(),
               scope="main"):
        self.vars = dict(self.base_vars if scope == "main" else self.theme.variables.get("splash", {}))
        self.vars.update({"tw_version": "3.7.0_11-Experience-unofficial", "tw_busy": "0", "ui_progress": "0",
                          "tw_operation_status": "0", "tw_has_cancel": "0", "tw_action": "", "tw_action_text2": ""})
        self.vars.update(vars or {})
        self.scope, self.frame, self.pressed = scope, frame, pressed
        self.mounted, self.files_list, self.log = set(mounted), list(files_list), list(log)
        self.canvas = Image.new("RGBA", (FB_W, FB_H), (0, 0, 0, 255))
        self.d = ImageDraw.Draw(self.canvas)
        for c in self.theme.pages[scope][page]:
            self.obj(c)
        return self.canvas.convert("RGB")


LOG = ["Starting TWRP 3.7.0_11-Experience-unofficial on Thu Dec 10 2026",
       "Installing zip file '/external_sd/ExperienceUpdate-jkm-lx2-pe12.1-personal.zip'",
       "(example log lines drawn by the preview renderer)", "Done processing script file"]
ZIP = "ExperienceUpdate-jkm-lx2-pe12.1-personal.zip"


def shots(r):
    S = [
        ("01-main", "main2", {}, {}),
        ("02-main-pressed", "main2", {}, dict(pressed=1)),
        ("03-sdcard-picker", "stock_sdcard", {"tw_stock_zip_dir": "/external_sd"},
         dict(files_list=["..", "Android/", "DCIM/", "Download/", ZIP, "magisk-test.zip"])),
        ("04-sdcard-no-card", "stock_sdcard", {}, dict(mounted=())),
        ("05-sdcard-confirm", "stock_sdcard_confirm", {"tw_file": ZIP, "tw_stock_zip_dir": "/external_sd"}, {}),
        ("06-sideload-waiting", "stock_sideload", {"tw_busy": "1", "tw_has_cancel": "1"},
         dict(log=["Starting ADB sideload feature..."])),
        ("07-sideload-installing", "stock_sideload", {"tw_busy": "1", "tw_has_cancel": "1", "ui_progress": "38"}, {}),
        ("08-installing-f01", "stock_install_run", {"tw_stock_mode": "install", "tw_busy": "1"}, dict(frame=1)),
        ("09-installing-f13-progress", "stock_install_run", {"tw_stock_mode": "install", "tw_busy": "1",
                                                             "ui_progress": "42"}, dict(frame=13)),
        ("10-ors-installing", "action_page", {"tw_action": "openrecoveryscript", "tw_busy": "1",
                                             "tw_action_text2": "Installing Zip", "ui_progress": "65"}, dict(frame=25)),
        ("11-ors-erasing", "action_page", {"tw_action": "openrecoveryscript", "tw_busy": "1"}, dict(frame=37)),
        ("12-reset-confirm", "stock_reset_confirm", {}, {}),
        ("13-reset-erasing", "stock_reset_run", {"tw_stock_mode": "reset", "tw_busy": "1"}, dict(frame=7)),
        ("14-result-update-ok", "stock_result", {"tw_stock_mode": "install", "tw_stock_status": "0"}, dict(log=LOG)),
        ("15-result-update-failed", "stock_result", {"tw_stock_mode": "sideload", "tw_stock_status": "1"},
         dict(log=LOG[:2] + ["E:Error installing zip file", "Updater process ended with ERROR: 1"])),
        ("16-result-wipe-ok", "stock_result", {"tw_stock_mode": "reset", "tw_stock_status": "0"},
         dict(log=["Formatting Data using mkfs.f2fs...", "Done.", "Wiping Cache", "Done."])),
        ("17-advanced-options", "stock_advanced", {}, {}),
        ("18-about", "stock_about", {}, {}),
        ("19-recovery-logs", "stock_logs", {}, dict(log=LOG * 3)),
        ("20-main-after-failed-script", "main2", {"tw_action": "openrecoveryscript", "tw_operation_status": "1"}, {}),
    ]
    for name, page, vars_, kw in S:
        yield name, r.render(page, vars_, **kw)
    yield "21-splash", r.render("splash", {}, scope="splash")


def main(argv):
    if len(argv) != 2:
        sys.exit(__doc__)
    r = Renderer(tv.load_twres(argv[0]))
    os.makedirs(argv[1], exist_ok=True)
    out = []
    for name, im in shots(r):
        p = os.path.join(argv[1], name + ".png")
        im.save(p, optimize=True)
        out.append(p)
    frames = []
    k = 1
    while "images/stock_dots%03d.png" % k in r.files:
        im = r.render("stock_install_run", {"tw_stock_mode": "install", "tw_busy": "1"}, frame=k)
        frames.append(im.resize((FB_W // 2, FB_H // 2), Image.LANCZOS).convert("P", palette=Image.ADAPTIVE, colors=64))
        k += 1
    gif = os.path.join(argv[1], "installing.gif")
    frames[0].save(gif, save_all=True, append_images=frames[1:], duration=67, loop=0, optimize=True)
    out.append(gif)
    print("\n".join(out))


if __name__ == "__main__":
    main(sys.argv[1:])

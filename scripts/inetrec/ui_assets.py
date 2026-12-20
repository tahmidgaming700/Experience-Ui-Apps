#!/usr/bin/env python3
"""Generate the "Recovery Utilities" theme assets of Internet Recovery (JKM-LX2).

  ui_assets.py build [--inter DIR] [--out DIR]   write images, fonts and assets.json
  ui_assets.py check [--inter DIR] [--strict]    regenerate in memory and compare (see below)

Everything here is original artwork drawn with Pillow from simple shapes: rounded tiles with a
two-colour gradient and a white line glyph, a window card, a dropdown menu card, chevrons and a
blurred-shape wallpaper in the Experience palette (scripts/twrp/skin.py). No third-party icon,
logo, wallpaper or font outline is copied.

Fonts: Inter (SIL Open Font License 1.1, no Reserved Font Name) Regular and SemiBold, subset to
Latin-1 plus a little punctuation and converted from CFF to TrueType outlines with fontTools,
because TWRP only loads *.ttf. Source: the Debian/Ubuntu package fonts-inter 4.0+ds-1 (the
same package the build workflow installs); the source files must have the SHA-256 in
INTER_SOURCES. The licence text ships as /inetrec/licenses/Inter-OFL-1.1.txt.

The generated files are committed (twrp/inetrec/theme/images, twrp/inetrec/theme/fonts) with
their SHA-256 in twrp/inetrec/theme/assets.json, and pack_inetrec.py packs and checks exactly
those bytes, so a build never depends on the Pillow/FreeType/fontTools versions of the build
machine. `check` regenerates and compares only when the installed Pillow (images) or fontTools
(fonts) version equals the one recorded in assets.json; otherwise it says what it skipped, and
with --strict a skip is a failure. The build workflow runs `check --strict --inter ...` in a
venv made from scripts/inetrec/ui-assets-requirements.txt (exact versions, pinned by hash), so
every committed picture and font is proven to be this generator's output.

Theme geometry: the TWRP theme is 1080x1920 and the JKM-LX2 panel is 1080x2340, so TWRP
scales theme y by 1.21875 and draws images marked retainaspect at their own pixel size. Every
image here is made at its final pixel size and used with retainaspect="1".
"""
import argparse
import hashlib
import importlib.util
import io
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
THEME_DIR = os.path.join(REPO, "twrp", "inetrec", "theme")
MANIFEST = os.path.join(THEME_DIR, "assets.json")

SY = 2340 / 1920          # theme y -> panel pixels
SS = 4                    # supersampling
ICON = 112                # row icon size in pixels
# Layout shared with inetrec.xml (theme units): the window card and the dropdown menu.
WINDOW = dict(x=36, y=120, w=1008, h=1650)
MENU = dict(x=404, y=92, w=640, h=532)
# fonts-inter 4.0+ds-1 (Ubuntu 24.04 / Debian), /usr/share/fonts/opentype/inter/
INTER_SOURCES = {
    "Inter-Regular.otf": "be6d709dcb730ddaf050cbdae6fe89bd56d5d14dc66885639bbf6f06bd03521b",
    "Inter-SemiBold.otf": "bd68706b7bf8b3c580ae57685a2116bb1704b3a9998309ccfec7cd486f8a593e",
}
FONTS = {"inetrec-Regular.ttf": "Inter-Regular.otf", "inetrec-SemiBold.ttf": "Inter-SemiBold.otf"}
FONT_UNICODES = (list(range(0x20, 0x7F)) + list(range(0xA0, 0x100))
                 + [0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2026, 0x2190, 0x2192])
CAP_BYTES = 400 * 1024    # all generated assets together (pack_inetrec.py enforces it too)


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def palette():
    skin = _load(os.path.join(REPO, "scripts", "twrp", "skin.py"), "skin")
    return dict(bg=rgb(skin.BG), surface=rgb(skin.SURFACE), surface2=rgb(skin.SURFACE2), accent=rgb(skin.ACCENT),
                accent_dk=rgb(skin.ACCENT_DK), text=rgb(skin.TEXT), muted=rgb(skin.MUTED),
                shapes=[rgb(c) for _k, c in skin.SHAPES])


# Tile colours (top, bottom) per icon. Disabled icons are drawn grey.
TINTS = {
    "reinstall": ("#6F8BFF", "#3B51C4"),
    "restore": ("#5FE0CF", "#1F968C"),
    "backup": ("#5FE0CF", "#1F968C"),
    "disk": ("#DDB8FF", "#9468D2"),
    "network": ("#7FA2FF", "#4D6EDC"),
    "wifi": ("#7FA2FF", "#4D6EDC"),
    "usb": ("#7FA2FF", "#4D6EDC"),
    "unplug": ("#9AA3BC", "#5C647C"),
    "repair": ("#FFC86B", "#D69228"),
    "kernel": ("#FFC86B", "#D69228"),
    "diag": ("#FFB4A5", "#E26E60"),
    "log": ("#9AA3BC", "#5C647C"),
    "terminal": ("#3A4258", "#222736"),
    "classic": ("#9AA3BC", "#5C647C"),
    "reset": ("#FF9C8A", "#D2503F"),
    "format": ("#FF9C8A", "#D2503F"),
    "partitions": ("#DDB8FF", "#9468D2"),
    "mount": ("#DDB8FF", "#9468D2"),
    "info": ("#DDB8FF", "#9468D2"),
    "web": ("#5A6178", "#3A4052"),
    "video": ("#5A6178", "#3A4052"),
    "help": ("#7EE0A8", "#2C9A5E"),
}
DISABLED = {"web", "video"}


def glyph(d, name, s, W, lw):
    """Draw the white line glyph of one icon on a supersampled canvas of side s."""
    c = s / 2
    thin = lw * 0.6

    def L(pts, w=lw):
        d.line([(s * x, s * y) for x, y in pts], fill=W, width=int(w), joint="curve")

    def dot(x, y, r):
        d.ellipse([s * (x - r), s * (y - r), s * (x + r), s * (y + r)], fill=W)

    def arrow(x, y0, y1, head):            # vertical arrow from y0 to y1, head at y1
        L([(x, y0), (x, y1 - head * 0.6 * (1 if y1 > y0 else -1))])
        k = 1 if y1 > y0 else -1
        d.polygon([(s * (x - head), s * (y1 - head * k)), (s * (x + head), s * (y1 - head * k)), (s * x, s * y1)],
                  fill=W)

    if name == "reinstall":                 # arrow into an open tray
        arrow(.5, .2, .62, .14)
        L([(.24, .6), (.24, .76), (.76, .76), (.76, .6)])
    elif name in ("restore", "backup"):    # two stacked plates and an arrow
        for y in (.72, .6):
            d.polygon([(s * .22, s * y), (c, s * (y - .1)), (s * .78, s * y), (c, s * (y + .1))],
                      outline=W, width=int(thin))
        if name == "restore":
            arrow(.5, .44, .14, .11)
        else:
            arrow(.5, .14, .44, .11)
    elif name == "disk":                    # drum
        x0, x1 = s * .26, s * .74
        d.ellipse([x0, s * .2, x1, s * .36], outline=W, width=int(thin))
        d.line([(x0, s * .28), (x0, s * .72)], fill=W, width=int(thin))
        d.line([(x1, s * .28), (x1, s * .72)], fill=W, width=int(thin))
        d.arc([x0, s * .64, x1, s * .8], 0, 180, fill=W, width=int(thin))
        d.arc([x0, s * .46, x1, s * .62], 0, 180, fill=W, width=int(thin))
    elif name == "network":                 # three linked nodes
        pts = [(.3, .32), (.7, .32), (.5, .7)]
        L([pts[0], pts[1], pts[2], pts[0]], thin)
        for x, y in pts:
            dot(x, y, .085)
    elif name == "wifi":                    # three arcs and a dot
        for r in (.42, .3, .18):
            d.arc([c - s * r, s * .78 - s * r, c + s * r, s * .78 + s * r], 225, 315, fill=W, width=int(lw))
        dot(.5, .755, .055)
    elif name == "usb":                     # a plug with two pins and a cable
        d.rounded_rectangle([s * .34, s * .36, s * .66, s * .62], radius=s * .04, outline=W, width=int(thin))
        L([(.43, .36), (.43, .22)], thin)
        L([(.57, .36), (.57, .22)], thin)
        L([(.5, .62), (.5, .82)], lw)
    elif name == "unplug":                  # a broken chain link
        d.rounded_rectangle([s * .16, s * .38, s * .46, s * .62], radius=s * .12, outline=W, width=int(thin))
        d.rounded_rectangle([s * .54, s * .38, s * .84, s * .62], radius=s * .12, outline=W, width=int(thin))
        L([(.5, .2), (.5, .3)], thin)
        L([(.5, .7), (.5, .8)], thin)
    elif name in ("repair", "kernel"):     # chip with pins; repair adds a pulse line
        d.rounded_rectangle([s * .3, s * .3, s * .7, s * .7], radius=s * .06, outline=W, width=int(thin))
        for t in (.4, .5, .6):
            for a, b in (((t, .19), (t, .29)), ((t, .71), (t, .81)), ((.19, t), (.29, t)), ((.71, t), (.81, t))):
                L([a, b], thin * .7)
        if name == "repair":
            L([(.35, .52), (.43, .52), (.47, .41), (.53, .61), (.57, .5), (.65, .5)], thin * .8)
        else:
            dot(.5, .5, .07)
    elif name in ("diag", "log"):          # page with a pulse line or text lines
        d.rounded_rectangle([s * .28, s * .18, s * .72, s * .82], radius=s * .05, outline=W, width=int(thin))
        if name == "diag":
            L([(.34, .52), (.42, .52), (.46, .38), (.53, .66), (.57, .5), (.66, .5)], thin * .8)
        else:
            for y in (.34, .46, .58, .7):
                L([(.36, y), (.64 if y < .7 else .52, y)], thin * .8)
    elif name == "terminal":                # prompt and cursor
        L([(.26, .36), (.42, .5), (.26, .64)])
        L([(.5, .66), (.74, .66)])
    elif name == "classic":                 # three sliders
        for y, k in ((.32, .62), (.5, .36), (.68, .55)):
            L([(.24, y), (.76, y)], thin * .8)
            dot(k, y, .07)
    elif name == "reset":                   # phone outline inside a circular arrow
        d.rounded_rectangle([s * .4, s * .3, s * .6, s * .7], radius=s * .04, outline=W, width=int(thin * .8))
        d.arc([s * .18, s * .18, s * .82, s * .82], 200, 500 - 160, fill=W, width=int(thin))
        ang = math.radians(340)
        hx, hy = .5 + .32 * math.cos(ang), .5 + .32 * math.sin(ang)
        d.polygon([(s * (hx - .08), s * (hy - .02)), (s * (hx + .06), s * (hy - .1)), (s * (hx + .04), s * (hy + .06))],
                  fill=W)
    elif name == "format":                  # 3x3 blocks, one cleared
        for i in range(3):
            for j in range(3):
                x, y = .25 + i * .18, .25 + j * .18
                box = [s * x, s * y, s * (x + .14), s * (y + .14)]
                if (i, j) == (2, 0):
                    d.rounded_rectangle(box, radius=s * .02, outline=W, width=int(thin * .6))
                else:
                    d.rounded_rectangle(box, radius=s * .02, fill=W)
    elif name == "partitions":              # ring split into three parts
        r = s * .28
        for a0, a1 in ((-90, 40), (48, 170), (178, 262)):
            d.arc([c - r, c - r, c + r, c + r], a0, a1, fill=W, width=int(lw * 1.1))
    elif name == "mount":                   # folder
        d.polygon([(s * .2, s * .3), (s * .42, s * .3), (s * .48, s * .37), (s * .8, s * .37), (s * .8, s * .74),
                   (s * .2, s * .74)], outline=W, width=int(thin))
        L([(.2, .45), (.8, .45)], thin * .7)
    elif name == "info":                    # i in a ring
        d.ellipse([s * .22, s * .22, s * .78, s * .78], outline=W, width=int(thin))
        dot(.5, .36, .045)
        L([(.5, .46), (.5, .66)], thin)
    elif name == "web":                     # globe
        r = s * .28
        d.ellipse([c - r, c - r, c + r, c + r], outline=W, width=int(thin))
        d.ellipse([c - r * .45, c - r, c + r * .45, c + r], outline=W, width=int(thin * .7))
        L([(.22, .5), (.78, .5)], thin * .7)
    elif name == "video":                   # film frame with a play mark
        d.rounded_rectangle([s * .2, s * .28, s * .8, s * .72], radius=s * .05, outline=W, width=int(thin))
        for x in (.27, .37, .47, .57, .67):
            dot(x + .03, .33, .018)
            dot(x + .03, .67, .018)
        d.polygon([(s * .44, s * .41), (s * .44, s * .59), (s * .59, s * .5)], fill=W)
    elif name == "help":                    # question mark: hook, stem and dot
        hook = [(.5 + .15 * math.cos(math.radians(a)), .36 + .15 * math.sin(math.radians(a)))
                for a in range(180, 406, 5)]
        L(hook + [(.5, .56), (.5, .6)])
        dot(.5, .75, .055)
    else:
        raise ValueError(name)


def icon(name, px=ICON):
    from PIL import Image, ImageDraw
    s = px * SS
    top, bot = (rgb(c) for c in TINTS[name])
    grad = Image.new("RGBA", (1, 256))
    for y in range(256):
        t = y / 255
        grad.putpixel((0, y), tuple(round(top[i] + (bot[i] - top[i]) * t) for i in range(3)) + (255,))
    grad = grad.resize((s, s), Image.BILINEAR)
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * .26), fill=255)
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)
    alpha = 150 if name in DISABLED else 255
    glyph(ImageDraw.Draw(img), name, s, (255, 255, 255, alpha), s * .065)
    return img.resize((px, px), Image.LANCZOS)


def card(w, h, radius, fill, border):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle([0, 0, w * 2 - 1, h * 2 - 1], radius=radius * 2, fill=fill,
                                          outline=border, width=4)
    return img.resize((w, h), Image.LANCZOS)


def chevron(w, h, col, direction):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    m = 4 * SS
    if direction == "right":
        pts = [(m, m), (w * SS - m, h * SS / 2), (m, h * SS - m)]
    elif direction == "left":
        pts = [(w * SS - m, m), (m, h * SS / 2), (w * SS - m, h * SS - m)]
    else:                                   # down
        pts = [(m, m), (w * SS / 2, h * SS - m), (w * SS - m, m)]
    d.line(pts, fill=col + (255,), width=4 * SS, joint="curve")
    return img.resize((w, h), Image.LANCZOS)


def status_wifi(on, pal):
    from PIL import Image, ImageDraw
    w, h = 44, 36
    s = SS
    img = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    col = pal["text"] + (255,) if on else pal["muted"] + (255,)
    cx, cy = w * s / 2, h * s * .92
    for r in (h * s * .86, h * s * .58, h * s * .30):
        d.arc([cx - r, cy - r, cx + r, cy + r], 225, 315, fill=col, width=int(3.2 * s))
    d.ellipse([cx - 3 * s, cy - 6 * s, cx + 3 * s, cy], fill=col)
    if not on:
        d.line([(w * s * .12, h * s * .1), (w * s * .88, h * s * .95)], fill=pal["accent"] + (255,), width=int(3.4 * s))
    return img.resize((w, h), Image.LANCZOS)


def wallpaper(pal):
    from PIL import Image, ImageDraw, ImageFilter
    w, h = 1080, 2340
    k = 4                                   # drawn small, blurred, scaled up: smooth and small
    img = Image.new("RGB", (w // k, h // k), pal["bg"])
    lay = Image.new("RGBA", (w // k, h // k), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for (x, y, r), col in zip(((.12, .1, .5), (.95, .34, .42), (.08, .8, .46), (.9, .97, .38)), pal["shapes"]):
        rr = w // k * r
        d.ellipse([w // k * x - rr, h // k * y - rr, w // k * x + rr, h // k * y + rr], fill=col + (40,))
    lay = lay.filter(ImageFilter.GaussianBlur(36))
    img.paste(lay, (0, 0), lay)
    # Kept as plain RGB: the gradient has only a few hundred colours, so PNG stores it in ~50 KB,
    # and a reduced palette would show contour bands across the screen.
    return img.resize((w, h), Image.BICUBIC)


def images():
    """-> {filename: PIL image}"""
    pal = palette()
    out = {}
    for n in TINTS:
        out[f"inetrec_ic_{n}.png"] = icon(n)
    out["inetrec_wallpaper.png"] = wallpaper(pal)
    out["inetrec_window.png"] = card(WINDOW["w"], round(WINDOW["h"] * SY), 40, pal["surface"] + (232,),
                                     (255, 255, 255, 34))
    out["inetrec_menu.png"] = card(MENU["w"], round(MENU["h"] * SY), 28, pal["surface2"] + (250,),
                                   (255, 255, 255, 46))
    out["inetrec_chevron.png"] = chevron(24, 40, pal["muted"], "right")
    out["inetrec_back.png"] = chevron(24, 40, pal["accent"], "left")
    out["inetrec_caret.png"] = chevron(24, 16, pal["muted"], "down")
    out["inetrec_sb_net_on.png"] = status_wifi(True, pal)
    out["inetrec_sb_net_off.png"] = status_wifi(False, pal)
    return out


def png_bytes(im):
    b = io.BytesIO()
    im.save(b, "PNG", optimize=True)
    return b.getvalue()


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def font_bytes(src):
    """Inter OTF (CFF) -> subset TrueType (glyf) bytes."""
    from fontTools import subset
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import TTFont, newTable
    f = TTFont(src, recalcTimestamp=False)
    opts = subset.Options()
    opts.layout_features = ["kern", "liga"]
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    opts.hinting = False
    s = subset.Subsetter(opts)
    s.populate(unicodes=FONT_UNICODES)
    s.subset(f)
    gs = f.getGlyphSet()
    glyf = newTable("glyf")
    glyf.glyphs, glyf.glyphOrder = {}, f.getGlyphOrder()
    for name in f.getGlyphOrder():
        pen = TTGlyphPen(gs)
        gs[name].draw(Cu2QuPen(pen, 1.0, reverse_direction=True))
        glyf.glyphs[name] = pen.glyph()
    f["glyf"] = glyf
    f["loca"] = newTable("loca")
    del f["CFF "]
    if "VORG" in f:
        del f["VORG"]
    maxp = newTable("maxp")
    maxp.tableVersion = 0x00010000
    for a in ("maxZones", "maxTwilightPoints", "maxStorage", "maxFunctionDefs", "maxInstructionDefs",
              "maxStackElements", "maxSizeOfInstructions"):
        setattr(maxp, a, 0)
    maxp.maxZones = 1
    f["maxp"] = maxp
    f["head"].glyphDataFormat = 0
    f["head"].created = f["head"].modified = 0    # reproducible
    post = f["post"]
    post.formatType, post.extraNames, post.mapping = 2.0, [], {}
    post.glyphOrder = f.getGlyphOrder()
    f.sfntVersion = "\x00\x01\x00\x00"
    b = io.BytesIO()
    f.save(b, reorderTables=True)
    return b.getvalue()


def inter_paths(inter_dir):
    out = {}
    for name, want in INTER_SOURCES.items():
        p = os.path.join(inter_dir, name)
        with open(p, "rb") as fh:
            got = sha256(fh.read())
        if got != want:
            raise SystemExit(f"error: {p} has sha256 {got}, expected {want} (fonts-inter 4.0+ds-1)")
        out[name] = p
    return out


def versions():
    v = {}
    try:
        import PIL
        v["pillow"] = PIL.__version__
    except ImportError:
        v["pillow"] = None
    try:
        import fontTools
        v["fonttools"] = fontTools.version
    except ImportError:
        v["fonttools"] = None
    return v


def load_manifest(path=MANIFEST):
    with open(path) as f:
        return json.load(f)


def build(a):
    out = a.out or THEME_DIR
    os.makedirs(os.path.join(out, "images"), exist_ok=True)
    os.makedirs(os.path.join(out, "fonts"), exist_ok=True)
    files = {}
    for n, im in sorted(images().items()):
        b = png_bytes(im)
        with open(os.path.join(out, "images", n), "wb") as f:
            f.write(b)
        files["images/" + n] = dict(bytes=len(b), sha256=sha256(b))
    src = inter_paths(a.inter)
    for n, s in sorted(FONTS.items()):
        b = font_bytes(src[s])
        with open(os.path.join(out, "fonts", n), "wb") as f:
            f.write(b)
        files["fonts/" + n] = dict(bytes=len(b), sha256=sha256(b), source=s)
    total = sum(v["bytes"] for v in files.values())
    if total > CAP_BYTES:
        raise SystemExit(f"error: generated assets are {total} bytes, cap {CAP_BYTES}")
    man = dict(generator="scripts/inetrec/ui_assets.py", versions=versions(),
               inter_sources=dict(package="fonts-inter 4.0+ds-1", sha256=INTER_SOURCES),
               total_bytes=total, cap_bytes=CAP_BYTES, files=files)
    with open(os.path.join(out, "assets.json"), "w") as f:
        json.dump(man, f, indent=2, sort_keys=True)
        f.write("\n")
    print(f"wrote {len(files)} assets, {total} bytes, to {out}")


def check(a):
    man = load_manifest()
    v = versions()
    problems, skipped = [], []
    # the committed files are exactly the ones assets.json lists
    on_disk = {f"{d}/{n}" for d in ("images", "fonts") for n in os.listdir(os.path.join(THEME_DIR, d))
               if n.startswith("inetrec")}
    for n in sorted(on_disk ^ set(man["files"])):
        problems.append(f"{n}: " + ("not in assets.json" if n in on_disk else "listed in assets.json but missing"))
    for n in sorted(on_disk & set(man["files"])):
        with open(os.path.join(THEME_DIR, n), "rb") as f:
            b = f.read()
        if (len(b), sha256(b)) != (man["files"][n]["bytes"], man["files"][n]["sha256"]):
            problems.append(f"{n}: does not match assets.json")
    if sum(r["bytes"] for r in man["files"].values()) > CAP_BYTES:
        problems.append(f"assets are over the {CAP_BYTES}-byte cap")
    if v["pillow"] == man["versions"]["pillow"]:
        made = images()
        for n, im in made.items():
            rec = man["files"].get("images/" + n)
            if rec is None or rec["sha256"] != sha256(png_bytes(im)):
                problems.append(f"images/{n} differs from the generator output")
        for n in sorted(k for k in man["files"] if k.startswith("images/") and k[7:] not in made):
            problems.append(f"{n}: listed in assets.json but not made by this generator")
    else:
        skipped.append(f"images (Pillow {v['pillow']}, assets made with {man['versions']['pillow']})")
    if v["fonttools"] == man["versions"]["fonttools"] and a.inter:
        src = inter_paths(a.inter)
        for n, s in FONTS.items():
            if man["files"]["fonts/" + n]["sha256"] != sha256(font_bytes(src[s])):
                problems.append(f"fonts/{n} differs from the generator output")
    else:
        skipped.append(f"fonts (fontTools {v['fonttools']}, assets made with {man['versions']['fonttools']}"
                       + ("" if a.inter else "; no --inter") + ")")
    for s in skipped:
        print("skipped: " + s)
        if a.strict:
            problems.append("--strict: could not regenerate " + s)
    for p in problems:
        print("FAIL: " + p)
    sys.exit(1 if problems else 0)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--inter", default="/usr/share/fonts/opentype/inter")
    b.add_argument("--out")
    c = sub.add_parser("check")
    c.add_argument("--inter")
    c.add_argument("--strict", action="store_true",
                   help="fail instead of skipping a regeneration (CI: pinned Pillow/fontTools from "
                        "scripts/inetrec/ui-assets-requirements.txt and fonts-inter)")
    a = ap.parse_args(argv)
    {"build": build, "check": check}[a.cmd](a)


if __name__ == "__main__":
    main()

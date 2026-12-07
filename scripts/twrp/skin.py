#!/usr/bin/env python3
"""Reskin a TWRP theme in place: Liquid Glass / One UI-inspired dark look + Experience logo.

Only recolours theme <variable> values and regenerates image assets at their EXACT
original dimensions. It never changes layout/positions, so the recovery stays
functional. Run against an extracted .../twres directory.

  skin.py <twres_dir> <inter_semibold.otf> <inter_regular.otf>
"""
import os
import re
import sys
import math
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

# One UI-style near-black backdrop; controls are pre-rendered Liquid Glass (translucent
# gradient fill, specular band, bright rim, accent glow). The accent stays Experience blue.
BG = "#05070D"
SURFACE = "#141824"
SURFACE2 = "#1C2130"
ACCENT = "#5B7CFA"
ACCENT_DK = "#3B51C4"
TEXT = "#F4F6FB"
MUTED = "#8E96AD"

# theme variable -> new value (only keys that already exist are replaced)
COLORS = {
    "accent_color": ACCENT,
    "background_color": BG,
    "text_color": TEXT,
    "text_button_color": "#FFFFFF",
    "header_color": "#10162A",
    "fileselector_highlight_color": SURFACE2,
    "fileselector_linecolor": "#222A40",
    "highlight_color": "#5B7CFA40",
    "caps_highlight_color": "#5B7CFA40",
}

SS = 4
# Experience tonal shapes (same mark as the boot animation).
SHAPES = [("circle", "#BAC3FF"), ("squircle", "#DDB8FF"), ("cookie", "#53DBC9"), ("flower", "#FFB4A5")]


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + ((int(h[6:8], 16),) if len(h) == 8 else ())


def shape_pts(kind, cx, cy, r, rot=0.0, n=240):
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        if kind == "circle":
            rr = r
        elif kind == "cookie":
            rr = r * (1 + 0.08 * math.cos(9 * t))
        elif kind == "flower":
            rr = r * (0.84 + 0.16 * math.cos(8 * t))
        elif kind == "squircle":
            c, s = math.cos(t), math.sin(t)
            rr = r / ((abs(c) ** 4 + abs(s) ** 4) ** 0.25)
        else:
            rr = r
        a = t + rot
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def draw_mark(size, box):
    """4-shape Experience cluster centred, fitted into a square of side `box`."""
    img = Image.new("RGBA", (size[0] * SS, size[1] * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy = size[0] * SS / 2, size[1] * SS / 2
    cell = box * SS * 0.26
    r = box * SS * 0.22
    for (kind, col), (dx, dy) in zip(SHAPES, [(-1, -1), (1, -1), (-1, 1), (1, 1)]):
        d.polygon(shape_pts(kind, cx + dx * cell, cy + dy * cell, r, 0.2), fill=rgb(col))
    return img.resize(size, Image.LANCZOS)


def rounded(size, radius, fill, border=None, bw=0):
    img = Image.new("RGBA", (size[0] * SS, size[1] * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, size[0] * SS - 1, size[1] * SS - 1], radius=radius * SS, fill=rgb(fill),
                        outline=rgb(border) if border else None, width=bw * SS)
    return img.resize(size, Image.LANCZOS)


def _vgrad(size, top, bottom):
    """'L' image fading vertically from `top` to `bottom` (0..255)."""
    g = Image.linear_gradient("L").resize(size)
    return g.point(lambda v: int(top + (bottom - top) * v / 255))


def glass(size, radius, tint="#FFFFFF", fill=(0.20, 0.07), glow=None, rim=0.85, sheen=0.20):
    """A Liquid Glass control of exactly `size` on a transparent canvas.

    tint/fill: body colour and its opacity at the top and bottom; glow: optional colour
    pooled at the bottom edge (light passing through the glass); rim: strength of the
    edge light (brightest top-left, weaker bottom-right); sheen: specular band at the top.
    """
    w, h = size[0] * SS, size[1] * SS
    r = min(radius * SS, w // 2, h // 2)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=255)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    # body
    body = Image.new("RGBA", (w, h), rgb(tint)[:3] + (0,))
    body.putalpha(ImageChops.multiply(mask, _vgrad((w, h), 255 * fill[0], 255 * fill[1])))
    img.alpha_composite(body)
    # light pooled at the bottom
    if glow:
        g = Image.new("L", (w, h), 0)
        ImageDraw.Draw(g).ellipse([w * 0.08, h * 0.62, w * 0.92, h * 1.45], fill=150)
        g = ImageChops.multiply(g.filter(ImageFilter.GaussianBlur(h * 0.16)), mask)
        layer = Image.new("RGBA", (w, h), rgb(glow)[:3] + (0,))
        layer.putalpha(g)
        img.alpha_composite(layer)
    # specular band across the top
    sp = Image.new("L", (w, h), 0)
    ImageDraw.Draw(sp).ellipse([-w * 0.15, -h * 0.75, w * 1.15, h * 0.46], fill=int(255 * sheen))
    sp = ImageChops.multiply(sp.filter(ImageFilter.GaussianBlur(h * 0.09)), mask)
    layer = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    layer.putalpha(sp)
    img.alpha_composite(layer)
    # rim light
    if rim:
        bw = max(SS, int(SS * 2.2))
        ring = Image.new("L", (w, h), 0)
        ImageDraw.Draw(ring).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, outline=255, width=bw)
        diag = Image.new("L", (64, 64), 0)
        px = diag.load()
        for y in range(64):
            for x in range(64):
                d = (x / 63 * 0.45 + y / 63 * 0.55)          # 0 top-left .. 1 bottom-right
                px[x, y] = int(255 * rim * (0.16 + 0.84 * abs(1 - 2 * d) ** 1.6 * (1.0 if d < 0.5 else 0.55)))
        ring = ImageChops.multiply(ring, diag.resize((w, h), Image.BICUBIC))
        layer = Image.new("RGBA", (w, h), (255, 255, 255, 0))
        layer.putalpha(ring)
        img.alpha_composite(layer)
    return img.resize(size, Image.LANCZOS)


def glass_button(size):
    """Main menu / action button: a glass card with the accent glowing through its base."""
    return glass(size, 44, fill=(0.17, 0.06), glow=ACCENT)


def glass_track(size):
    return glass(size, size[1] // 2, fill=(0.13, 0.06), rim=0.55, sheen=0.10)


def glass_accent(size, radius=None):
    """Accent-filled glass (slider knob, progress fill)."""
    return glass(size, size[1] // 2 if radius is None else radius, tint=ACCENT, fill=(1.0, 0.82), glow="#9FB4FF", rim=0.9, sheen=0.34)


def glass_toggle(size, on, round_=False):
    """Checkbox / radio at the original canvas size: a glass well, accent-filled when on."""
    box = min(size)
    d = int(box * 0.78)
    ctl = glass_accent((d, d), d // 2 if round_ else d // 3) if on else glass((d, d), d // 2 if round_ else d // 3, fill=(0.14, 0.07), rim=0.7, sheen=0.12)
    if on:
        m = Image.new("RGBA", (d * SS, d * SS), (0, 0, 0, 0))
        dr = ImageDraw.Draw(m)
        if round_:
            dr.ellipse([d * SS * 0.33, d * SS * 0.33, d * SS * 0.67, d * SS * 0.67], fill=(255, 255, 255, 255))
        else:
            dr.line([(d * SS * 0.27, d * SS * 0.52), (d * SS * 0.44, d * SS * 0.68), (d * SS * 0.74, d * SS * 0.34)],
                    fill=(255, 255, 255, 255), width=int(d * SS * 0.10), joint="curve")
        ctl.alpha_composite(m.resize((d, d), Image.LANCZOS))
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    img.alpha_composite(ctl, ((size[0] - d) // 2, (size[1] - d) // 2))
    return img


def main():
    twres, f_semi, f_reg = sys.argv[1], sys.argv[2], sys.argv[3]
    imgs = os.path.join(twres, "images")

    # 1. recolour theme variables
    for xml in ("ui.xml", "landscape.xml", "splash.xml"):
        p = os.path.join(twres, xml)
        if not os.path.exists(p):
            continue
        s = open(p).read()
        for key, val in COLORS.items():
            s = re.sub(r'(<variable name="%s" value=")[^"]*(")' % re.escape(key),
                       lambda m, v=val: m.group(1) + v + m.group(2), s)
        open(p, "w").write(s)

    def size(name):
        return Image.open(os.path.join(imgs, name)).size

    def save(name, im):
        im.save(os.path.join(imgs, name))

    # 2. logos
    save("splashlogo.png", compose_splash(size("splashlogo.png"), f_semi))
    save("logo.png", draw_mark(size("logo.png"), min(size("logo.png"))))
    save("splashteamwin.png", wordmark(size("splashteamwin.png"), "EXPERIENCE UI", f_semi))

    # 3. EMUI-style controls (same sizes, rounded dark)
    for n in ("main_button.png", "main_button_half_width.png", "main_button_half_width_low.png"):
        w, h = size(n)
        save(n, glass_button((w, h)))
    for n in ("tab_3.png", "tab_4.png"):
        save(n, glass_track(size(n)))
    save("slider.png", glass_track(size("slider.png")))
    save("slider_used.png", glass(size("slider_used.png"), size("slider_used.png")[1] // 2, tint=ACCENT, fill=(0.42, 0.24), rim=0.5, sheen=0.12))
    save("slider_touch.png", glass_accent(size("slider_touch.png")))
    save("progress_empty.png", glass_track(size("progress_empty.png")))
    save("progress_fill.png", glass_accent(size("progress_fill.png")))
    print("reskinned:", twres)


def compose_splash(size, font_path):
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    mark = draw_mark((int(size[0] * 0.62), int(size[0] * 0.62)), int(size[0] * 0.62))
    img.alpha_composite(mark, ((size[0] - mark.width) // 2, int(size[1] * 0.06)))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(font_path, int(size[0] * 0.12))
    t = "Experience"
    bb = d.textbbox((0, 0), t, font=f)
    d.text(((size[0] - (bb[2] - bb[0])) / 2 - bb[0], int(size[1] * 0.74)), t, font=f, fill=rgb(TEXT))
    return img


def wordmark(size, text, font_path):
    img = Image.new("RGBA", (size[0] * SS, size[1] * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(font_path, int(size[1] * SS * 0.62))
    bb = d.textbbox((0, 0), text, font=f)
    d.text(((size[0] * SS - (bb[2] - bb[0])) / 2 - bb[0], (size[1] * SS - (bb[3] - bb[1])) / 2 - bb[1]),
           text, font=f, fill=rgb(TEXT))
    return img.resize(size, Image.LANCZOS)


if __name__ == "__main__":
    main()

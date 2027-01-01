#!/usr/bin/env python3
"""OrangeFox-style reskin for the Experience/Harmony TWRP theme (full visual redesign).

This is an ORIGINAL OrangeFox-*style* homage, not OrangeFox itself: no OrangeFox logo, fox
mark, wallpaper or other trademarked asset is copied. The look is the signature one of that
family of recoveries — a vivid orange accent on a near-black material UI — rebuilt from scratch
here for the Harmony brand. It replaces the earlier blue "glass / One UI" recolor, which kept
TWRP's stock controls and only swapped the logo.

Only recolours theme <variable> values and regenerates image assets at their EXACT original
dimensions. It never changes layout/positions, so the recovery stays functional. Run against an
extracted .../twres directory.

  skin.py <twres_dir> <inter_semibold.otf> <inter_regular.otf>

Visual language (OrangeFox-style):
  * near-black backdrop, a single vivid orange accent, soft grey text;
  * flat material controls: dark rounded tiles with a crisp orange edge and a faint orange base
    glow (buttons), dark pill tracks, and solid-orange fills for the swipe slider knob, the
    slider-used bar and the progress bar;
  * orange-ringed checkboxes/radios;
  * an original geometric "Harmony" emblem (a rounded-hex ring with an upward spark) for the
    splash/boot logo and the in-UI logo.

Public API kept for reskin_ramdisk.py and scripts/inetrec/ui_assets.py (names unchanged):
  BG SURFACE SURFACE2 ACCENT ACCENT_DK TEXT MUTED SS SHAPES COLORS rgb shape_pts
  draw_mark rounded glass glass_button glass_track glass_accent glass_toggle
  compose_splash wordmark
"""
import os
import re
import sys
import math
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

# OrangeFox-style palette: near-black material surfaces, one vivid orange accent.
BG = "#0C0D10"          # near-black app background
SURFACE = "#16181F"     # raised card
SURFACE2 = "#1F222B"    # selected / pressed surface
ACCENT = "#FF6A00"      # signature OrangeFox-style orange
ACCENT_DK = "#B84200"   # darker orange (gradients, pressed)
ACCENT_HI = "#FFB066"   # light orange (rim highlight on filled controls)
TEXT = "#F5F6F8"
MUTED = "#9098A6"

# theme variable -> new value (only keys that already exist are replaced)
COLORS = {
    "accent_color": ACCENT,
    "background_color": BG,
    "text_color": TEXT,
    "text_button_color": "#FFFFFF",
    "header_color": "#14161D",
    "fileselector_highlight_color": SURFACE2,
    "fileselector_linecolor": "#2A2E38",
    "highlight_color": "#FF6A0040",
    "caps_highlight_color": "#FF6A0040",
}

SS = 4
# Harmony tonal shapes for the blurred wallpaper (ui_assets.py) — warm orange/amber family so
# the backdrop reads OrangeFox-orange instead of the old cool blues.
SHAPES = [("circle", "#FF8A3D"), ("squircle", "#FFB073"), ("cookie", "#FF6A00"), ("flower", "#C24E12")]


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


def _hexagon(cx, cy, r, rot=0.0):
    return [(cx + r * math.cos(rot + i * math.pi / 3), cy + r * math.sin(rot + i * math.pi / 3)) for i in range(6)]


def draw_mark(size, box):
    """Original Harmony emblem: a rounded orange hexagon ring with an upward spark at its centre.

    Fitted into a square of side `box`, centred on a transparent canvas. Drawn at SS supersample
    and resized down (deterministic, no third-party outline)."""
    img = Image.new("RGBA", (size[0] * SS, size[1] * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy = size[0] * SS / 2, size[1] * SS / 2
    r = box * SS * 0.46
    ring_w = box * SS * 0.11
    # hexagon ring (orange -> darker orange look via two strokes)
    d.polygon(_hexagon(cx, cy, r, -math.pi / 2), outline=rgb(ACCENT_DK), width=int(ring_w * 1.35))
    d.polygon(_hexagon(cx, cy, r, -math.pi / 2), outline=rgb(ACCENT), width=int(ring_w))
    # inner upward spark: a four-point star (two crossed kites) in light orange
    s = box * SS * 0.30
    spark = [(cx, cy - s), (cx + s * 0.30, cy - s * 0.30), (cx + s, cy),
             (cx + s * 0.30, cy + s * 0.30), (cx, cy + s),
             (cx - s * 0.30, cy + s * 0.30), (cx - s, cy), (cx - s * 0.30, cy - s * 0.30)]
    d.polygon(spark, fill=rgb(ACCENT))
    d.polygon([(cx, cy - s * 0.62), (cx + s * 0.18, cy), (cx, cy + s * 0.62), (cx - s * 0.18, cy)],
              fill=rgb(ACCENT_HI))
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
    """An OrangeFox-style *flat* control of exactly `size` on a transparent canvas.

    Despite the legacy name (kept for the callers), this no longer renders frosted glass: it
    paints a flat material surface with a crisp accent edge, the look of OrangeFox's controls.

    tint/fill: body colour and its top/bottom alpha (a dark surface for tracks/buttons, solid
    orange for filled controls); glow: colour of the crisp 2px edge stroke (the orange rim that
    defines OrangeFox buttons and the slider knob); rim: strength of a soft light top-edge for
    unaccented tracks; sheen: a thin specular line just under the top edge.
    """
    w, h = size[0] * SS, size[1] * SS
    r = min(radius * SS, w // 2, h // 2)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=255)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    # flat body: a gentle vertical gradient in the body colour (no frosted specular pool)
    body = Image.new("RGBA", (w, h), rgb(tint)[:3] + (0,))
    body.putalpha(ImageChops.multiply(mask, _vgrad((w, h), 255 * fill[0], 255 * fill[1])))
    img.alpha_composite(body)
    # thin specular line just under the top edge (very subtle)
    if sheen:
        sp = Image.new("L", (w, h), 0)
        ImageDraw.Draw(sp).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, outline=int(255 * sheen),
                                             width=max(SS, int(SS * 1.2)))
        top = Image.new("L", (w, h), 0)
        ImageDraw.Draw(top).rectangle([0, 0, w - 1, int(h * 0.30)], fill=255)
        sp = ImageChops.multiply(ImageChops.multiply(sp, top), mask)
        layer = Image.new("RGBA", (w, h), (255, 255, 255, 0))
        layer.putalpha(sp)
        img.alpha_composite(layer)
    # crisp accent edge (the defining OrangeFox rim)
    if glow:
        bw = max(SS, int(SS * 2.2))
        ring = Image.new("L", (w, h), 0)
        ImageDraw.Draw(ring).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, outline=255, width=bw)
        ring = ImageChops.multiply(ring, mask)
        layer = Image.new("RGBA", (w, h), rgb(glow)[:3] + (0,))
        layer.putalpha(ring)
        img.alpha_composite(layer)
        # faint orange base glow pooled at the bottom (gives the tile some depth)
        g = Image.new("L", (w, h), 0)
        ImageDraw.Draw(g).ellipse([w * 0.10, h * 0.66, w * 0.90, h * 1.5], fill=70)
        g = ImageChops.multiply(g.filter(ImageFilter.GaussianBlur(h * 0.14)), mask)
        layer = Image.new("RGBA", (w, h), rgb(glow)[:3] + (0,))
        layer.putalpha(g)
        img.alpha_composite(layer)
    elif rim:
        bw = max(SS, int(SS * 1.6))
        ring = Image.new("L", (w, h), 0)
        ImageDraw.Draw(ring).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, outline=int(90 * rim), width=bw)
        ring = ImageChops.multiply(ring, mask)
        layer = Image.new("RGBA", (w, h), (255, 255, 255, 0))
        layer.putalpha(ring)
        img.alpha_composite(layer)
    return img.resize(size, Image.LANCZOS)


def glass_button(size):
    """Main menu / action button: a dark material tile with a crisp orange edge and base glow."""
    return glass(size, 26, tint=SURFACE, fill=(0.96, 0.82), glow=ACCENT, sheen=0.16)


def glass_track(size):
    """Slider / progress / tab track: a dark pill with a soft light rim."""
    return glass(size, size[1] // 2, tint=SURFACE, fill=(0.85, 0.72), rim=0.6, sheen=0.10)


def glass_accent(size, radius=None):
    """Accent-filled control (slider knob, progress fill): solid orange with a light-orange rim."""
    return glass(size, size[1] // 2 if radius is None else radius, tint=ACCENT, fill=(1.0, 0.90),
                 glow=ACCENT_HI, sheen=0.30)


def glass_toggle(size, on, round_=False):
    """Checkbox / radio at the original canvas size: a dark well, orange-filled + check when on."""
    box = min(size)
    d = int(box * 0.78)
    if on:
        ctl = glass_accent((d, d), d // 2 if round_ else d // 3)
    else:
        ctl = glass((d, d), d // 2 if round_ else d // 3, tint=SURFACE, fill=(0.92, 0.80), glow=ACCENT, sheen=0.12)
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
    save("splashteamwin.png", wordmark(size("splashteamwin.png"), "HARMONY RECOVERY", f_semi))

    # 3. OrangeFox-style controls (same sizes, flat dark + orange)
    for n in ("main_button.png", "main_button_half_width.png", "main_button_half_width_low.png"):
        w, h = size(n)
        save(n, glass_button((w, h)))
    for n in ("tab_3.png", "tab_4.png"):
        save(n, glass_track(size(n)))
    save("slider.png", glass_track(size("slider.png")))
    save("slider_used.png", glass(size("slider_used.png"), size("slider_used.png")[1] // 2, tint=ACCENT, fill=(0.95, 0.70), glow=ACCENT_HI, sheen=0.16))
    save("slider_touch.png", glass_accent(size("slider_touch.png")))
    save("progress_empty.png", glass_track(size("progress_empty.png")))
    save("progress_fill.png", glass_accent(size("progress_fill.png")))
    print("reskinned (OrangeFox-style):", twres)


def compose_splash(size, font_path):
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    mark = draw_mark((int(size[0] * 0.58), int(size[0] * 0.58)), int(size[0] * 0.58))
    img.alpha_composite(mark, ((size[0] - mark.width) // 2, int(size[1] * 0.08)))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(font_path, int(size[0] * 0.12))
    t = "Harmony"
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

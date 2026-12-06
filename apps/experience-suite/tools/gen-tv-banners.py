#!/usr/bin/env python3
"""Render the Android TV banners of the Experience apps from their launcher icons.

For each module, reads the adaptive icon (res/mipmap-anydpi[-v26]/ic_launcher.xml: a
colour background and a vector foreground), and draws a 320x180 px (xhdpi, 160x90 dp)
banner in the Experience "Liquid Glass" style:

  - a diagonal gradient built from the icon's background colour, with two soft blooms
    and a specular sheen (the same recipe as core-design's AmbientBackdrop / glass);
  - the app icon as a glass squircle on the left (the real foreground paths);
  - the app name in Poppins SemiBold with a small "EXPERIENCE" wordmark above it.

Output: <module>/src/main/res/drawable-<density>/tv_banner.png for mdpi, hdpi, xhdpi
(320x180, the Android TV reference size) and xxhdpi. Rendered at 4x and downsampled
for anti-aliasing. Needs Pillow (python3 -m pip install pillow).

    python3 tools/gen-tv-banners.py            # all TV-visible modules
    python3 tools/gen-tv-banners.py notes clock
"""

import math
import os
import re
import sys
import xml.etree.ElementTree as ET

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

SUITE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANDROID = "{http://schemas.android.com/apk/res/android}"
MODULES = ["tvlauncher", "settings", "files", "gallery", "notes", "clock", "calculator", "converter", "calendar"]
# Banner titles: the launcher label without the "Experience " prefix (the wordmark says it).
TITLES = {"tvlauncher": "TV Home", "settings": "Settings"}
W, H, SS = 320, 180, 4
# 160x90 dp at each density, relative to xhdpi (2x)
DENSITIES = {"mdpi": 0.5, "hdpi": 0.75, "xhdpi": 1.0, "xxhdpi": 1.5}


# ---------------------------------------------------------------- vector paths

def tokens(d):
    for m in re.finditer(r"[A-Za-z]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d):
        yield m.group(0)


def arc_points(x1, y1, rx, ry, phi, large, sweep, x2, y2, steps=24):
    """SVG arc (endpoint form) to points, per SVG 1.1 F.6.5."""
    if rx == 0 or ry == 0:
        return [(x2, y2)]
    rx, ry = abs(rx), abs(ry)
    c, s = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = c * dx + s * dy, -s * dx + c * dy
    lam = (x1p ** 2) / (rx ** 2) + (y1p ** 2) / (ry ** 2)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx ** 2 * ry ** 2 - rx ** 2 * y1p ** 2 - ry ** 2 * x1p ** 2
    den = rx ** 2 * y1p ** 2 + ry ** 2 * x1p ** 2
    coef = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        coef = -coef
    cxp, cyp = coef * rx * y1p / ry, -coef * ry * x1p / rx
    cx, cy = c * cxp - s * cyp + (x1 + x2) / 2, s * cxp + c * cyp + (y1 + y2) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    n = max(4, int(steps * abs(dt) / math.pi))
    pts = []
    for i in range(1, n + 1):
        t = t1 + dt * i / n
        px, py = rx * math.cos(t), ry * math.sin(t)
        pts.append((c * px - s * py + cx, s * px + c * py + cy))
    return pts


def bezier(p0, p1, p2, p3, steps=16):
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        u = 1 - t
        out.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return out


def quad(p0, p1, p2, steps=12):
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        u = 1 - t
        out.append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0], u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))
    return out


def flatten(d):
    """Android pathData (SVG path syntax) to a list of closed polygons."""
    toks = list(tokens(d))
    i, cmd = 0, None
    x = y = sx = sy = 0.0
    last_ctrl = None  # (cmd type, control point) for S/T reflection
    subpaths, cur = [], []

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    while i < len(toks):
        if re.match(r"[A-Za-z]", toks[i]):
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                if cur:
                    subpaths.append(cur)
                cur = []
                x, y = sx, sy
                last_ctrl = None
                continue
        rel = cmd.islower()
        C = cmd.upper()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if C == "M":
            if cur:
                subpaths.append(cur)
            x, y = num() + ox, num() + oy
            sx, sy = x, y
            cur = [(x, y)]
            cmd = "l" if rel else "L"  # subsequent pairs are lineto
            last_ctrl = None
        elif C == "L":
            x, y = num() + ox, num() + oy
            cur.append((x, y))
            last_ctrl = None
        elif C == "H":
            x = num() + (x if rel else 0.0)
            cur.append((x, y))
            last_ctrl = None
        elif C == "V":
            y = num() + (y if rel else 0.0)
            cur.append((x, y))
            last_ctrl = None
        elif C == "C":
            p1 = (num() + ox, num() + oy)
            p2 = (num() + ox, num() + oy)
            p3 = (num() + ox, num() + oy)
            cur += bezier((x, y), p1, p2, p3)
            x, y = p3
            last_ctrl = ("C", p2)
        elif C == "S":
            p1 = (2 * x - last_ctrl[1][0], 2 * y - last_ctrl[1][1]) if last_ctrl and last_ctrl[0] == "C" else (x, y)
            p2 = (num() + ox, num() + oy)
            p3 = (num() + ox, num() + oy)
            cur += bezier((x, y), p1, p2, p3)
            x, y = p3
            last_ctrl = ("C", p2)
        elif C == "Q":
            p1 = (num() + ox, num() + oy)
            p2 = (num() + ox, num() + oy)
            cur += quad((x, y), p1, p2)
            x, y = p2
            last_ctrl = ("Q", p1)
        elif C == "T":
            p1 = (2 * x - last_ctrl[1][0], 2 * y - last_ctrl[1][1]) if last_ctrl and last_ctrl[0] == "Q" else (x, y)
            p2 = (num() + ox, num() + oy)
            cur += quad((x, y), p1, p2)
            x, y = p2
            last_ctrl = ("Q", p1)
        elif C == "A":
            rx, ry, phi = num(), num(), num()
            large, sweep = int(num()), int(num())
            x2, y2 = num() + ox, num() + oy
            cur += arc_points(x, y, rx, ry, phi, large, sweep, x2, y2)
            x, y = x2, y2
            last_ctrl = None
        else:
            raise ValueError(f"unsupported path command {cmd}")
    if cur:
        subpaths.append(cur)
    return [p for p in subpaths if len(p) >= 3]


def signed_area(poly):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1])) / 2


def color(value):
    v = value.lstrip("#")
    if len(v) == 6:
        v = "FF" + v
    if len(v) == 3:
        v = "FF" + "".join(ch * 2 for ch in v)
    a, r, g, b = (int(v[k:k + 2], 16) for k in (0, 2, 4, 6))
    return (r, g, b, a)


def draw_vector(xml_path, size):
    """Renders a <vector> drawable to an RGBA image of size x size (nonzero fill rule
    approximated: subpaths wound against the first one are holes)."""
    root = ET.parse(xml_path).getroot()
    vw = float(root.get(ANDROID + "viewportWidth"))
    vh = float(root.get(ANDROID + "viewportHeight"))
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    def walk(el, tx, ty):
        for child in el:
            tag = child.tag
            if tag == "group":
                walk(child, tx + float(child.get(ANDROID + "translateX", "0")), ty + float(child.get(ANDROID + "translateY", "0")))
            elif tag == "path":
                fill = child.get(ANDROID + "fillColor")
                if not fill or fill.startswith("@"):
                    continue
                polys = flatten(child.get(ANDROID + "pathData"))
                if not polys:
                    continue
                mask = Image.new("L", (size, size), 0)
                ref = math.copysign(1, signed_area(polys[0]) or 1)
                for p in polys:
                    pts = [((px + tx) * size / vw, (py + ty) * size / vh) for px, py in p]
                    m = Image.new("L", (size, size), 0)
                    ImageDraw.Draw(m).polygon(pts, fill=255)
                    if math.copysign(1, signed_area(p) or 1) == ref:
                        mask = ImageChops.lighter(mask, m)
                    else:
                        mask = ImageChops.subtract(mask, m)
                rgba = color(fill)
                layer = Image.new("RGBA", (size, size), rgba[:3] + (0,))
                layer.putalpha(mask.point(lambda v, a=rgba[3]: v * a // 255))
                img.alpha_composite(layer)

    walk(root, 0.0, 0.0)
    return img


# ---------------------------------------------------------------- banner

def resolve_color(module, ref):
    if ref.startswith("#"):
        return color(ref)
    name = ref.split("/")[-1]
    values = os.path.join(SUITE, module, "src", "main", "res", "values")
    for f in sorted(os.listdir(values)):
        for el in ET.parse(os.path.join(values, f)).getroot().iter("color"):
            if el.get("name") == name:
                return color(el.text.strip())
    raise SystemExit(f"{module}: colour {ref} not found")


def app_name(module):
    path = os.path.join(SUITE, module, "src", "main", "res", "values", "strings.xml")
    for el in ET.parse(path).getroot().iter("string"):
        if el.get("name") == "app_name":
            return el.text.strip()
    return module


def mix(a, b, t):
    return tuple(int(round(a[k] + (b[k] - a[k]) * t)) for k in range(3))


def gradient(size, c1, c2):
    w, h = size
    g = Image.new("RGB", (w, h))
    px = g.load()
    for yy in range(h):
        for xx in range(w):
            t = (xx / w * 0.65 + yy / h * 0.35)
            px[xx, yy] = mix(c1, c2, t)
    return g.convert("RGBA")


def bloom(size, center, radius, rgb, alpha):
    w, h = size
    layer = Image.new("RGBA", size, rgb + (0,))
    m = Image.new("L", size, 0)
    cx, cy = center
    ImageDraw.Draw(m).ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=alpha)
    m = m.filter(ImageFilter.GaussianBlur(radius * 0.45))
    layer.putalpha(m)
    return layer


def banner(module):
    res = os.path.join(SUITE, module, "src", "main", "res")
    icon_path = next(p for p in (os.path.join(res, d, "ic_launcher.xml") for d in ("mipmap-anydpi-v26", "mipmap-anydpi")) if os.path.exists(p))
    icon_xml = ET.parse(icon_path).getroot()
    bg_ref = icon_xml.find("background").get(ANDROID + "drawable")
    fg_ref = icon_xml.find("foreground").get(ANDROID + "drawable")
    bg = resolve_color(module, bg_ref)[:3]
    fg_path = os.path.join(res, "drawable", fg_ref.split("/")[-1] + ".xml")

    w, h = W * SS, H * SS
    # light icon colours (Notes) are darkened further so the white title keeps contrast
    lum = (0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]) / 255
    dark = mix(bg, (8, 10, 24), 0.72 if lum > 0.45 else 0.55)
    light = mix(bg, (40, 20, 10), 0.25) if lum > 0.45 else mix(bg, (255, 255, 255), 0.18)
    img = gradient((w, h), dark, light)
    img.alpha_composite(bloom((w, h), (int(w * 0.18), int(h * 0.1)), int(h * 0.75), mix(bg, (255, 255, 255), 0.45), 120))
    img.alpha_composite(bloom((w, h), (int(w * 0.95), int(h * 1.0)), int(h * 0.8), mix(bg, (255, 80, 160), 0.35), 110))
    # specular sheen across the top-left
    sheen = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    sm = Image.new("L", (w, h), 0)
    ImageDraw.Draw(sm).polygon([(0, 0), (int(w * 0.62), 0), (0, int(h * 0.9))], fill=34)
    sheen.putalpha(sm.filter(ImageFilter.GaussianBlur(40 * SS)))
    img.alpha_composite(sheen)

    # glass squircle with the adaptive icon (foreground 108dp viewport: crop the 72dp centre)
    tile = int(104 * SS)
    tx, ty = int(28 * SS), (h - tile) // 2
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([tx, ty + 6 * SS, tx + tile, ty + tile + 6 * SS], radius=int(tile * 0.3), fill=(0, 0, 0, 90))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(8 * SS)))
    sq = Image.new("RGBA", (tile, tile), (0, 0, 0, 0))
    mask = Image.new("L", (tile, tile), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, tile - 1, tile - 1], radius=int(tile * 0.3), fill=255)
    face = Image.new("RGBA", (tile, tile), bg + (255,))
    face.alpha_composite(bloom((tile, tile), (int(tile * 0.2), int(tile * 0.1)), int(tile * 0.7), (255, 255, 255), 70))
    fg_full = int(tile * 108 / 72)
    fg = draw_vector(fg_path, fg_full)
    off = (fg_full - tile) // 2
    face.alpha_composite(fg.crop((off, off, off + tile, off + tile)))
    sq.paste(face, (0, 0), mask)
    border = Image.new("RGBA", (tile, tile), (0, 0, 0, 0))
    ImageDraw.Draw(border).rounded_rectangle([0, 0, tile - 1, tile - 1], radius=int(tile * 0.3), outline=(255, 255, 255, 120), width=2 * SS)
    sq.alpha_composite(border)
    img.alpha_composite(sq, (tx, ty))

    # text
    fonts = os.path.join(SUITE, "core-design", "src", "main", "res", "font")
    title = TITLES.get(module) or re.sub(r"^Experience\s+", "", app_name(module))
    d = ImageDraw.Draw(img)
    x0 = tx + tile + 20 * SS
    max_w = w - x0 - 16 * SS
    size = 34
    while True:
        f = ImageFont.truetype(os.path.join(fonts, "poppins_semibold.ttf"), size * SS)
        if d.textlength(title, font=f) <= max_w or size <= 18:
            break
        size -= 1
    small = ImageFont.truetype(os.path.join(fonts, "poppins_medium.ttf"), 12 * SS)
    mark = "EXPERIENCE"
    d.text((x0, h // 2 - 4 * SS), mark, font=small, fill=(255, 255, 255, 190), anchor="ls", spacing=0)
    d.text((x0, h // 2 + 4 * SS), title, font=f, fill=(255, 255, 255, 255), anchor="lt")

    paths = []
    for density, scale in DENSITIES.items():
        out = img.convert("RGB").resize((round(W * scale), round(H * scale)), Image.LANCZOS)
        out_dir = os.path.join(res, f"drawable-{density}")
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, "tv_banner.png")
        out.save(path, optimize=True)
        paths.append(path)
    return paths


def main(argv):
    for m in argv or MODULES:
        print("\n".join(banner(m)))


if __name__ == "__main__":
    main(sys.argv[1:])

#!/usr/bin/env python3
"""Deterministic generator for the Altura OS logo mark.

Writes, into the directory given as the first argument (default: this script's directory):
  altura-mark.svg               the vector mark (512 x 512 user units)
  altura-mark-{64,128,256,512}.png
  palette.json                  the named Altura OS colours

The SVG and the PNGs are produced from the same point lists, so they show the same geometry. The PNGs
are drawn with Pillow (4x supersampled, then downscaled) and numpy for the gradients; no SVG renderer is
needed. Re-running with the same Pillow/numpy versions gives byte-identical files (see README.md for the
versions used for the committed files).

The mark is original: a rounded squircle tile in deep indigo holding an abstract "A" for Altura: two
round-capped strokes rising to a shared apex (sky/cyan on the left, violet/rose on the right, blending
where they overlap), a frosted glass crossbar and a small light point at the summit.
"""
import json
import math
import os
import sys

PALETTE = {
    "name": "Altura OS",
    "colors": {
        "deep": "#0A0F24",
        "night": "#141B3D",
        "indigo": "#2B2F7A",
        "sky": "#3D8BFF",
        "cyan": "#3CD6E8",
        "violet": "#8B5CF6",
        "rose": "#F472B6",
        "mint": "#34D399",
        "amber": "#FBBF24",
        "snow": "#F4F6FF",
        "mist": "#B8C2E6",
        "danger": "#F87171",
    },
    "accent_default": "sky",
    "accents": ["sky", "cyan", "violet", "rose", "mint", "amber"],
    "glass": {
        "dark_panel": "rgba(20, 27, 61, 0.62)",
        "dark_border": "rgba(255, 255, 255, 0.14)",
        "light_panel": "rgba(244, 246, 255, 0.70)",
        "light_border": "rgba(10, 15, 36, 0.10)",
        "blur_px": 24,
        "corner_radius_px": 18,
    },
}
SIZES = (64, 128, 256, 512)
CANVAS = 512.0


def squircle(cx, cy, a, n=5.0, steps=256):
    pts = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        c, s = math.cos(t), math.sin(t)
        x = cx + a * math.copysign(abs(c) ** (2.0 / n), c)
        y = cy + a * math.copysign(abs(s) ** (2.0 / n), s)
        pts.append((x, y))
    return pts


def rounded_polygon(vertices, radius, arc_steps=24):
    """Polygon with every corner replaced by a circular arc of the given radius."""
    out = []
    n = len(vertices)
    for i in range(n):
        p = vertices[i]
        a = vertices[i - 1]
        b = vertices[(i + 1) % n]
        u1 = _unit(a[0] - p[0], a[1] - p[1])
        u2 = _unit(b[0] - p[0], b[1] - p[1])
        cos_full = max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1]))
        half = math.acos(cos_full) / 2.0
        d = radius / math.tan(half)
        bis = _unit(u1[0] + u2[0], u1[1] + u2[1])
        cdist = radius / math.sin(half)
        c = (p[0] + bis[0] * cdist, p[1] + bis[1] * cdist)
        t1 = (p[0] + u1[0] * d, p[1] + u1[1] * d)
        t2 = (p[0] + u2[0] * d, p[1] + u2[1] * d)
        a1 = math.atan2(t1[1] - c[1], t1[0] - c[0])
        a2 = math.atan2(t2[1] - c[1], t2[0] - c[0])
        delta = a2 - a1
        while delta > math.pi:
            delta -= 2 * math.pi
        while delta < -math.pi:
            delta += 2 * math.pi
        for k in range(arc_steps + 1):
            ang = a1 + delta * k / arc_steps
            out.append((c[0] + radius * math.cos(ang), c[1] + radius * math.sin(ang)))
    return out


def rounded_rect(x0, y0, x1, y1, r):
    return rounded_polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], r)


def circle(cx, cy, r, steps=96):
    return [(cx + r * math.cos(2 * math.pi * i / steps), cy + r * math.sin(2 * math.pi * i / steps))
            for i in range(steps)]


def _unit(x, y):
    length = math.hypot(x, y) or 1.0
    return (x / length, y / length)


def capsule(p1, p2, r, steps=48):
    """A stroke with round caps from p1 to p2 (outline polygon)."""
    ang = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
    pts = []
    for k in range(steps + 1):  # cap around p2
        a = ang - math.pi / 2 + math.pi * k / steps
        pts.append((p2[0] + r * math.cos(a), p2[1] + r * math.sin(a)))
    for k in range(steps + 1):  # cap around p1
        a = ang + math.pi / 2 + math.pi * k / steps
        pts.append((p1[0] + r * math.cos(a), p1[1] + r * math.sin(a)))
    return pts


C = PALETTE["colors"]
APEX, LEFT_FOOT, RIGHT_FOOT = (256, 118), (146, 392), (366, 392)
# Each layer: (id, points, gradient (x1, y1, x2, y2, colour1, colour2), opacity)
LAYERS = [
    ("tile", squircle(256, 256, 244), (40, 20, 470, 500, C["indigo"], C["deep"]), 1.0),
    ("sheen", squircle(256, 236, 214), (256, 30, 256, 260, "#FFFFFF", C["indigo"]), 0.12),
    ("stroke-right", capsule(APEX, RIGHT_FOOT, 46), (256, 118, 366, 392, C["violet"], C["rose"]), 0.92),
    ("stroke-left", capsule(LEFT_FOOT, APEX, 46), (146, 392, 256, 118, C["sky"], C["cyan"]), 0.94),
    ("glass-bar", capsule((118, 300), (394, 300), 30), (256, 270, 256, 330, "#FFFFFF", C["mist"]), 0.34),
    ("orb", circle(256, 118, 16), (244, 104, 270, 132, "#FFFFFF", C["snow"]), 0.90),
]


def svg_text():
    defs, body = [], []
    for ident, pts, (x1, y1, x2, y2, c1, c2), opacity in LAYERS:
        defs.append(
            f'    <linearGradient id="g-{ident}" gradientUnits="userSpaceOnUse" x1="{x1}" y1="{y1}" '
            f'x2="{x2}" y2="{y2}"><stop offset="0" stop-color="{c1}"/><stop offset="1" stop-color="{c2}"/>'
            f'</linearGradient>')
        d = "M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in pts) + " Z"
        body.append(f'  <path id="{ident}" d="{d}" fill="url(#g-{ident})" fill-opacity="{opacity}"/>')
    return ("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
            "<!-- Altura OS logo mark. Generated by make_branding.py; do not edit by hand. -->\n"
            '<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512">\n'
            "  <title>Altura OS</title>\n  <defs>\n" + "\n".join(defs) + "\n  </defs>\n"
            + "\n".join(body) + "\n</svg>\n")


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def render_png(size):
    import numpy as np
    from PIL import Image, ImageDraw

    ss = 4
    big = size * ss
    scale = big / CANVAS
    canvas = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    yy, xx = np.mgrid[0:big, 0:big].astype(np.float64)
    xx = (xx + 0.5) / scale
    yy = (yy + 0.5) / scale
    for _ident, pts, (x1, y1, x2, y2, c1, c2), opacity in LAYERS:
        dx, dy = x2 - x1, y2 - y1
        denom = dx * dx + dy * dy or 1.0
        t = np.clip(((xx - x1) * dx + (yy - y1) * dy) / denom, 0.0, 1.0)
        a, b = np.array(_hex(c1), dtype=np.float64), np.array(_hex(c2), dtype=np.float64)
        rgb = a[None, None, :] * (1 - t[..., None]) + b[None, None, :] * t[..., None]
        mask = Image.new("L", (big, big), 0)
        ImageDraw.Draw(mask).polygon([(x * scale, y * scale) for x, y in pts], fill=int(round(255 * opacity)))
        layer = np.dstack([np.round(rgb).astype(np.uint8), np.asarray(mask, dtype=np.uint8)])
        canvas = Image.alpha_composite(canvas, Image.fromarray(layer, "RGBA"))
    return canvas.resize((size, size), Image.LANCZOS)


def main(argv):
    out = argv[1] if len(argv) > 1 else os.path.dirname(os.path.abspath(__file__))
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "altura-mark.svg"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(svg_text())
    with open(os.path.join(out, "palette.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(PALETTE, fh, indent=2, sort_keys=False)
        fh.write("\n")
    for size in SIZES:
        render_png(size).save(os.path.join(out, f"altura-mark-{size}.png"), optimize=False)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

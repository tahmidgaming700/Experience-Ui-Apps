#!/usr/bin/env python3
"""Deterministic generator for the original Altura OS glass wallpapers.

  python3 altura/shell/tools/make_wallpapers.py [OUTDIR]   (default: altura/shell/data/wallpapers)

Each design is soft light blobs (sums of Gaussians) on a gradient, with frosted glass panes
(rounded, rotated rectangles that brighten and soften what is behind them, with a light rim).
Output: JPEG, quality 88, one file per design and size. Needs numpy and Pillow; same versions give
the same bytes (committed files: Python 3.12.3, numpy 1.26.4, Pillow 10.2.0).
"""
import math
import os
import sys

import numpy as np
from PIL import Image

SIZES = ((3840, 2160), (2560, 1600), (1080, 2400))


def hexrgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float64) / 255.0


DESIGNS = {
    "altura-glass-dark": {
        "top": "#0A0F24", "bottom": "#141B3D",
        "blobs": [((0.18, 0.78), 0.42, "#3D8BFF", 0.85), ((0.80, 0.28), 0.38, "#8B5CF6", 0.80),
                  ((0.62, 0.92), 0.30, "#F472B6", 0.55), ((0.40, 0.18), 0.26, "#3CD6E8", 0.45),
                  ((0.95, 0.85), 0.25, "#2B2F7A", 0.70)],
        "panes": [((0.30, 0.50), (0.34, 0.46), -14.0, 0.14), ((0.66, 0.56), (0.30, 0.40), 10.0, 0.12),
                  ((0.52, 0.30), (0.18, 0.22), 24.0, 0.09)],
        "rim": 0.32,
    },
    "altura-glass-dusk": {
        "top": "#1A0F33", "bottom": "#2B2F7A",
        "blobs": [((0.25, 0.30), 0.40, "#F472B6", 0.80), ((0.75, 0.75), 0.45, "#8B5CF6", 0.85),
                  ((0.55, 0.10), 0.28, "#FBBF24", 0.35), ((0.10, 0.90), 0.30, "#3D8BFF", 0.55)],
        "panes": [((0.58, 0.46), (0.40, 0.50), 8.0, 0.13), ((0.28, 0.62), (0.22, 0.28), -18.0, 0.10)],
        "rim": 0.30,
    },
    "altura-glass-light": {
        "top": "#EEF2FF", "bottom": "#D9E2FF",
        "blobs": [((0.20, 0.75), 0.42, "#7DB3FF", 0.70), ((0.82, 0.30), 0.38, "#C4B5FD", 0.75),
                  ((0.62, 0.90), 0.30, "#F9A8D4", 0.55), ((0.40, 0.15), 0.26, "#99F6E4", 0.50)],
        "panes": [((0.32, 0.48), (0.34, 0.46), -12.0, 0.40), ((0.68, 0.56), (0.30, 0.40), 12.0, 0.34)],
        "rim": 0.55,
    },
}


def render(design, w, h, seed=7):
    d = DESIGNS[design]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float64)
    u, v = (xs + 0.5) / w, (ys + 0.5) / h
    aspect = w / h
    img = hexrgb(d["top"])[None, None, :] * (1 - v[..., None]) + hexrgb(d["bottom"])[None, None, :] * v[..., None]
    for (cx, cy), r, col, a in d["blobs"]:
        dx = (u - cx) * max(aspect, 1.0)
        dy = (v - cy) * max(1.0 / aspect, 1.0)
        g = np.exp(-(dx * dx + dy * dy) / (2 * (r * 0.55) ** 2)) * a
        img = img * (1 - g[..., None]) + hexrgb(col)[None, None, :] * g[..., None]
    base = img.copy()
    short = min(w, h)
    for (cx, cy), (pw, ph), angle, alpha in d["panes"]:
        ang = math.radians(angle)
        px, py = (u - cx) * w, (v - cy) * h
        rx = px * math.cos(ang) + py * math.sin(ang)
        ry = -px * math.sin(ang) + py * math.cos(ang)
        hw, hh = pw * short * 0.5 * (aspect if aspect > 1 else 1.0) * 0.62, ph * short * 0.5
        rad = 0.08 * short
        qx, qy = np.abs(rx) - (hw - rad), np.abs(ry) - (hh - rad)
        outside = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - rad
        aa = 1.5 * short / 1080.0
        inside = np.clip(0.5 - outside / aa, 0, 1)
        rim = np.clip(1 - np.abs(outside + 1.5 * aa) / (1.2 * aa), 0, 1) * np.clip(-ry / hh * 0.5 + 0.6, 0.15, 1)
        frosted = base * 0.82 + 0.18 * base.mean(axis=(0, 1))[None, None, :]
        sheen = np.clip(0.5 - ry / (2 * hh), 0, 1)[..., None] * alpha * 0.6
        layer = np.clip(frosted + (1 - frosted) * (alpha + sheen), 0, 1)
        img = img * (1 - inside[..., None]) + layer * inside[..., None]
        img = img + rim[..., None] * d["rim"] * 0.35
        shadow = np.clip(1 - np.clip(outside / (0.05 * short), 0, 1), 0, 1) * (1 - inside) * 0.10
        img = img * (1 - shadow[..., None])
    rng = np.random.default_rng(seed)
    noise = (rng.random((h, w, 1)) - rng.random((h, w, 1))) / 255.0
    out = np.clip(img + noise, 0, 1)
    return Image.fromarray((out * 255.0 + 0.5).astype(np.uint8), "RGB")


def main(argv):
    out = argv[1] if len(argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data",
                                                     "wallpapers")
    os.makedirs(out, exist_ok=True)
    for design in DESIGNS:
        for w, h in SIZES:
            render(design, w, h).save(os.path.join(out, f"{design}-{w}x{h}.jpg"), quality=88, optimize=True,
                                      progressive=False, subsampling="4:2:0")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

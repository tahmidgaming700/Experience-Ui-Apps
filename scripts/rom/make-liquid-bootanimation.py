#!/usr/bin/env python3
"""Experience UI 1.0.3 boot animation: a Liquid Glass droplet over a drifting aurora.

  make-liquid-bootanimation.py [--out rom/vendor/experience/bootanimation/bootanimation.zip]
                               [--size 720] [--preview-dir DIR]

Three parts (Android 11 bootanimation draws frames centred and unscaled, on black):
  part0  the aurora blooms and a glass droplet condenses out of it          (once)
  part1  the droplet breathes: its outline flows, light moves across the rim (loops)
  part2  the droplet opens into a ring of light and everything fades out     (once)

The glass is rendered, not faked with a flat fill: the droplet magnifies and brightens
the aurora behind it (refraction), carries a bright rim that is strongest where the
light enters and leaves, a soft specular highlight and a coloured glow underneath.

Needs only Pillow. Frames are 256-colour PNGs in a STORED zip with fixed timestamps,
so the output is reproducible.
"""
import argparse
import io
import math
import os
import zipfile

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_OUT = os.path.join(REPO, "rom", "vendor", "experience", "bootanimation", "bootanimation.zip")
FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")

FPS = 30
N_INTRO, N_LOOP, N_OUTRO = 30, 60, 18

# Aurora: (colour, orbit centre x/y, orbit radius x/y, radius, phase, turns per loop)
AURORA = [
    ((70, 110, 255), (0.36, 0.34), (0.10, 0.07), 0.30, 0.00, 1),
    ((176, 92, 255), (0.64, 0.40), (0.08, 0.10), 0.28, 0.33, 1),
    ((40, 214, 200), (0.44, 0.58), (0.11, 0.06), 0.25, 0.62, 1),
    ((255, 110, 170), (0.62, 0.56), (0.07, 0.08), 0.20, 0.85, 2),
]


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def aurora(size, phase, strength):
    """Blurred colour blooms on black, rendered small and scaled up (they are soft)."""
    s = size // 4
    img = Image.new("RGB", (s, s), (0, 0, 0))
    for col, (cx, cy), (ox, oy), r, ph, turns in AURORA:
        a = 2 * math.pi * (phase * turns + ph)
        x, y = (cx + ox * math.cos(a)) * s, (cy + oy * math.sin(a)) * s
        rr = r * s * (0.7 + 0.3 * strength)
        layer = Image.new("RGB", (s, s), (0, 0, 0))
        ImageDraw.Draw(layer).ellipse([x - rr, y - rr, x + rr, y + rr],
                                      fill=tuple(int(c * 0.56 * strength) for c in col))
        img = ImageChops.screen(img, layer.filter(ImageFilter.GaussianBlur(s * 0.085)))
    # keep it inside a soft circle so the square frame never shows on the black screen
    vig = Image.new("L", (s, s), 0)
    ImageDraw.Draw(vig).ellipse([s * 0.10, s * 0.08, s * 0.90, s * 0.88], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(s * 0.10))
    img = Image.composite(img, Image.new("RGB", (s, s), (0, 0, 0)), vig)
    return img.resize((size, size), Image.BICUBIC)


def droplet_mask(size, cx, cy, r, phase, wobble):
    """Flowing blob outline: a circle perturbed by three travelling waves (seamless in phase)."""
    ss = 2
    m = Image.new("L", (size * ss, size * ss), 0)
    pts = []
    for i in range(240):
        t = 2 * math.pi * i / 240
        p = 2 * math.pi * phase
        k = 1 + wobble * (0.050 * math.sin(2 * t + p) + 0.030 * math.sin(3 * t - 2 * p + 1.3)
                          + 0.016 * math.sin(5 * t + 3 * p + 0.4))
        pts.append(((cx + r * k * math.cos(t)) * ss, (cy + r * k * math.sin(t)) * ss))
    ImageDraw.Draw(m).polygon(pts, fill=255)
    return m.resize((size, size), Image.LANCZOS)


def glass(frame, mask, cx, cy, r, phase, alpha=1.0):
    """Composite a liquid glass droplet (shape `mask`) over `frame`."""
    size = frame.size[0]
    if alpha <= 0:
        return frame
    # coloured glow under the droplet
    glow = mask.filter(ImageFilter.GaussianBlur(r * 0.30)).point(lambda v: int(v * 0.30 * alpha))
    tint = frame.filter(ImageFilter.GaussianBlur(r * 0.5)).point(lambda v: min(255, int(v * 1.3) + 14))
    out = Image.composite(tint, frame, glow)

    # refraction: the backdrop seen through the droplet is magnified, flipped and brighter
    box = [int(cx - r * 0.72), int(cy - r * 0.72), int(cx + r * 0.72), int(cy + r * 0.72)]
    lens = frame.crop(box).transpose(Image.ROTATE_180).resize((int(r * 2.6), int(r * 2.6)), Image.BICUBIC)
    lens = lens.filter(ImageFilter.GaussianBlur(r * 0.045)).point(lambda v: min(255, int(v * 0.92) + 14))
    inner = out.copy()
    inner.paste(lens, (int(cx - r * 1.3), int(cy - r * 1.3)))
    body = mask.point(lambda v: int(v * alpha))
    out = Image.composite(inner, out, body)

    # inner shading: darker toward the lower-right edge gives the droplet volume
    edge = ImageChops.subtract(mask, mask.filter(ImageFilter.GaussianBlur(r * 0.20)))
    edge = ImageChops.multiply(edge, mask)
    out = Image.composite(Image.new("RGB", frame.size, (4, 6, 20)), out, edge.point(lambda v: int(v * 0.55 * alpha)))

    # rim light: thin bright edge, strongest where light enters (top-left) and leaves (bottom-right)
    er = mask.filter(ImageFilter.MinFilter(5))
    rim = ImageChops.subtract(mask, er.filter(ImageFilter.GaussianBlur(1.6)))
    rim = ImageChops.multiply(rim, mask)
    a = 2 * math.pi * (phase + 0.62)
    lx, ly = math.cos(a), math.sin(a)
    sweep = Image.new("L", (64, 64), 0)
    px = sweep.load()
    for y in range(64):
        for x in range(64):
            d = ((x - 31.5) * lx + (y - 31.5) * ly) / 31.5
            px[x, y] = int(255 * min(1.0, 0.22 + 0.78 * abs(d) ** 1.5))
    sweep = sweep.resize(frame.size, Image.BICUBIC)
    rim = ImageChops.multiply(rim, sweep).point(lambda v: min(255, int(v * 2.6 * alpha)))
    out = Image.composite(Image.new("RGB", frame.size, (255, 255, 255)), out, rim)

    # specular highlight: a soft arc near the top-left, and a small caustic opposite
    hl = Image.new("L", frame.size, 0)
    d = ImageDraw.Draw(hl)
    hx, hy = cx - r * 0.34, cy - r * 0.44
    d.ellipse([hx - r * 0.34, hy - r * 0.17, hx + r * 0.34, hy + r * 0.17], fill=200)
    qx, qy = cx + r * 0.40, cy + r * 0.50
    d.ellipse([qx - r * 0.16, qy - r * 0.07, qx + r * 0.16, qy + r * 0.07], fill=90)
    hl = ImageChops.multiply(hl.filter(ImageFilter.GaussianBlur(r * 0.085)), mask)
    out = Image.composite(Image.new("RGB", frame.size, (255, 255, 255)), out, hl.point(lambda v: int(v * 0.62 * alpha)))
    return out


def wordmark(size, fonts, alpha):
    """'Experience UI' under the droplet, with a small 'Liquid Glass' caption."""
    big, small = fonts
    layer = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(layer)
    t = "Experience UI"
    bb = d.textbbox((0, 0), t, font=big)
    d.text(((size - (bb[2] - bb[0])) / 2 - bb[0], size * 0.735), t, font=big, fill=int(255 * alpha))
    t2 = "L I Q U I D   G L A S S"
    bb = d.textbbox((0, 0), t2, font=small)
    d.text(((size - (bb[2] - bb[0])) / 2 - bb[0], size * 0.835), t2, font=small, fill=int(150 * alpha))
    return layer


def frame(size, fonts, phase, appear=1.0, out=0.0):
    """One frame. phase: loop position 0..1; appear: intro progress; out: outro progress."""
    cx, cy, r = size / 2, size * 0.43, size * 0.205
    a_in, o = ease(appear), ease(out)
    img = aurora(size, phase, strength=min(1.0, 0.25 + 0.75 * a_in) * (1 - o))
    rr = r * (0.55 + 0.45 * ease(min(1.0, appear * 1.25))) * (1 + 0.9 * o)
    mask = droplet_mask(size, cx, cy, rr, phase, wobble=1.0 + 2.2 * (1 - a_in))
    if o > 0:  # the droplet opens into a ring
        hole = droplet_mask(size, cx, cy, rr * min(0.985, o * 1.25), phase, wobble=1.0)
        mask = ImageChops.subtract(mask, hole)
    img = glass(img, mask, cx, cy, rr, phase, alpha=ease(min(1.0, appear * 1.6)) * (1 - o) ** 1.5)
    text_a = ease((appear - 0.45) / 0.55) * (1 - ease(out * 1.8))
    if text_a > 0:
        img = Image.composite(Image.new("RGB", img.size, (255, 255, 255)), img, wordmark(size, fonts, text_a))
    return img


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--size", type=int, default=720)
    ap.add_argument("--preview-dir")
    a = ap.parse_args()
    s = a.size
    fonts = (ImageFont.truetype(os.path.join(FONTS, "Poppins-Medium.ttf"), int(s * 0.068)),
             ImageFont.truetype(os.path.join(FONTS, "Poppins-Regular.ttf"), int(s * 0.024)))
    parts = {
        # the intro ends exactly where the loop starts (phase 0)
        "part0": [frame(s, fonts, (i - N_INTRO) / N_LOOP % 1.0, appear=(i + 1) / N_INTRO) for i in range(N_INTRO)],
        "part1": [frame(s, fonts, i / N_LOOP) for i in range(N_LOOP)],
        "part2": [frame(s, fonts, i / N_LOOP, out=(i + 1) / N_OUTRO) for i in range(N_OUTRO)],
    }
    desc = f"{s} {s} {FPS}\nc 1 0 part0\nc 0 0 part1\nc 1 0 part2\n"
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with zipfile.ZipFile(a.out, "w", compression=zipfile.ZIP_STORED) as z:
        z.writestr(zipfile.ZipInfo("desc.txt", date_time=(2026, 1, 1, 0, 0, 0)), desc)
        for part, frames in parts.items():
            for i, f in enumerate(frames):
                buf = io.BytesIO()
                f.quantize(colors=256, method=Image.MEDIANCUT, dither=Image.FLOYDSTEINBERG).save(buf, "PNG", optimize=True)
                z.writestr(zipfile.ZipInfo(f"{part}/{i:05d}.png", date_time=(2026, 1, 1, 0, 0, 0)), buf.getvalue())
    if a.preview_dir:
        os.makedirs(a.preview_dir, exist_ok=True)
        picks = [parts["part0"][N_INTRO // 2], parts["part1"][0], parts["part1"][N_LOOP // 2], parts["part2"][N_OUTRO // 2]]
        t = s // 2
        strip = Image.new("RGB", (t * 4, t), "black")
        for i, f in enumerate(picks):
            strip.paste(f.resize((t, t), Image.LANCZOS), (i * t, 0))
        strip.save(os.path.join(a.preview_dir, "bootanimation_liquid_glass.jpg"), quality=90)
    n = sum(len(f) for f in parts.values())
    print(f"bootanimation {s}x{s}@{FPS}: {n} frames, {os.path.getsize(a.out) // 1024} KiB -> {a.out}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""EarthOS boot animation: the EarthOS orbit mark (a blue earth with a tilted orbit ring and a
bright highlight sweeping the ring) with a glassy, liquid feel, on near-black (#0B0B0D).

  make-earthos-bootanimation.py [--out rom/vendor/experience/earthos/bootanimation.zip]
                                [--size 1080] [--preview-dir DIR]

Three parts (Android bootanimation draws frames centred and unscaled, on black):
  part0  the near-black settles and the earth condenses, orbit ring fades in        (once)
  part1  a bright glassy highlight sweeps around the orbit ring; the earth glows     (loops)
  part2  the ring brightens into a full glow and everything fades out                (once)

All original: our own earth/orbit mark, no third-party logo. Needs only Pillow. Frames are
256-colour PNGs in a STORED zip with fixed timestamps, so the output is byte-reproducible.
"""
import argparse
import io
import math
import os
import zipfile

from PIL import Image, ImageChops, ImageDraw, ImageFilter

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_OUT = os.path.join(REPO, "rom", "vendor", "experience", "earthos", "bootanimation.zip")

FPS = 30
N_INTRO, N_LOOP, N_OUTRO = 24, 60, 18
BG = (11, 11, 13)            # #0B0B0D near-black
BLUE = (46, 107, 255)        # HarmonyBlue #2E6BFF
LIGHT = (143, 179, 255)      # #8FB3FF rim/sweep highlight
TILT = -24                   # orbit ring tilt, degrees


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def sphere(size, glow):
    """The earth: a radial-gradient blue disc, light from the upper-left, soft rim glow."""
    img = Image.new("RGB", (size, size), (0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy = size / 2, size / 2
    r = size * 0.16
    # radial gradient disc, cheap: concentric circles light->dark from an offset centre
    lx, ly = cx - r * 0.24, cy - r * 0.32
    steps = 48
    for i in range(steps, 0, -1):
        f = i / steps
        col = (
            int(90 * (1 - f) + 20 * f),
            int(139 * (1 - f) + 58 * f),
            int(255 * (1 - f) + 158 * f),
        )
        rr = r * f
        d.ellipse([lx - rr, ly - rr, lx + rr, ly + rr], fill=col)
    # mask to the true circle so the offset gradient stays inside the sphere
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    out = Image.new("RGB", (size, size), (0, 0, 0))
    out.paste(img, (0, 0), mask)
    # soft blue glow around the sphere (the glassy bloom)
    g = Image.new("RGB", (size, size), (0, 0, 0))
    ImageDraw.Draw(g).ellipse([cx - r * 1.5, cy - r * 1.5, cx + r * 1.5, cy + r * 1.5],
                              fill=tuple(int(c * 0.5 * glow) for c in BLUE))
    g = g.filter(ImageFilter.GaussianBlur(size * 0.03))
    return ImageChops.screen(g, out)


def orbit(size, appear, sweep, sweep_on):
    """The tilted orbit ellipse (faint blue) plus a bright glassy highlight arc that sweeps."""
    s = size
    img = Image.new("RGB", (s, s), (0, 0, 0))
    big = Image.new("RGB", (s, s), (0, 0, 0))
    d = ImageDraw.Draw(big)
    cx, cy = s / 2, s / 2
    rx, ry = s * 0.28, s * 0.108
    box = [cx - rx, cy - ry, cx + rx, cy + ry]
    w = max(2, int(s * 0.004))
    faint = tuple(int(c * 0.85 * appear) for c in BLUE)
    d.ellipse(box, outline=faint, width=w)
    if sweep_on > 0:
        a0 = (sweep * 360) % 360
        d.arc(box, a0, a0 + 70, fill=tuple(int(c * sweep_on) for c in LIGHT), width=w + max(1, int(s * 0.002)))
        # the dot riding the ring
        ang = math.radians(a0 + 70)
        dx, dy = cx + rx * math.cos(ang), cy + ry * math.sin(ang)
        dr = s * 0.012
        d.ellipse([dx - dr, dy - dr, dx + dr, dy + dr], fill=tuple(int(c * sweep_on) for c in LIGHT))
    big = big.rotate(TILT, resample=Image.BICUBIC, center=(cx, cy))
    return ImageChops.screen(img, big)


def frame(size, phase, appear=1.0, out=0.0):
    a = ease(appear)
    fade = 1.0 - ease(out)
    glow = (0.5 + 0.5 * math.sin(phase * 2 * math.pi)) * a
    sweep_on = a if out == 0 else (1.0 - ease(out)) + ease(out) * 1.0  # stays bright through outro
    img = Image.new("RGB", (size, size), BG)
    img = ImageChops.screen(img, orbit(size, a, phase, min(1.0, sweep_on)))
    img = ImageChops.screen(img, sphere(size, glow))
    if fade < 1.0:
        img = Image.blend(Image.new("RGB", (size, size), BG), img, fade)
    return img.convert("P", palette=Image.ADAPTIVE, colors=256)


def build(out, size):
    parts = {
        "part0": [frame(size, (i - N_INTRO) / N_LOOP % 1.0, appear=(i + 1) / N_INTRO) for i in range(N_INTRO)],
        "part1": [frame(size, i / N_LOOP) for i in range(N_LOOP)],
        "part2": [frame(size, i / N_LOOP, out=(i + 1) / N_OUTRO) for i in range(N_OUTRO)],
    }
    desc = f"{size} {size} {FPS}\nc 1 0 part0\nc 0 0 part1\nc 1 0 part2\n"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as z:
        z.writestr(zipfile.ZipInfo("desc.txt", date_time=(2026, 1, 1, 0, 0, 0)), desc)
        for part, frames in parts.items():
            for i, im in enumerate(frames):
                buf = io.BytesIO()
                im.save(buf, format="PNG", optimize=True)
                z.writestr(zipfile.ZipInfo(f"{part}/{i:05d}.png", date_time=(2026, 1, 1, 0, 0, 0)), buf.getvalue())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--size", type=int, default=1080)
    ap.add_argument("--preview-dir")
    a = ap.parse_args()
    build(a.out, a.size)
    if a.preview_dir:
        os.makedirs(a.preview_dir, exist_ok=True)
        frame(a.size, 0.4).convert("RGB").save(os.path.join(a.preview_dir, "earthos-boot.png"))
    print(f"wrote {a.out} ({os.path.getsize(a.out)} bytes)")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""EarthOS "Intelligence" boot animation: an original four-point spark with a smooth
blue->indigo->magenta->teal gradient, a soft glow/bloom, gently rotating and pulsing, centred on a
near-black background (#0B0B0D) with the EarthOS wordmark beneath.

  make-earthos-bootanimation.py [--out rom/vendor/experience/earthos/bootanimation.zip]
                                [--width 1080] [--height 2340] [--preview-dir DIR]

Device resolution: the Huawei Y9 2019 (JKM-LX2) panel is 1080x2340 (FHD+, 19.5:9). Android's
bootanimation player draws each frame centred and unscaled on black and reads the frame geometry
from desc.txt's first line. A frame whose size does not match that header (the old square frames
did not) is rejected and the stock rotating dots / a white screen show instead. So here the frames
ARE the full device resolution and desc.txt's first line is exactly "<width> <height> <fps>",
matching the PNG frames byte for byte.

Three parts (Android plays part0, then loops part1, then plays part2):
  part0  the spark condenses from the dark and fades up                                 (once)
  part1  the spark gently rotates and pulses, glow breathing                            (loops)
  part2  the spark flares a touch and everything fades back to black                    (once)

ALL ORIGINAL. This is an EarthOS homage to the "intelligence spark" visual idiom, NOT a copy of any
third-party logo: no third-party brand name or logo appears in this file or the artifact it writes
(a repo test bans third-party logos/trademarks in build artifacts). Needs only Pillow. Frames are
256-colour PNGs in a STORED (uncompressed) zip with fixed timestamps, so the output is
byte-reproducible. Not boot-tested: the format is verified (desc.txt header == frame size, STORED
zip), the look is not booted on a phone.
"""
import argparse
import io
import math
import os
import zipfile

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_OUT = os.path.join(REPO, "rom", "vendor", "experience", "earthos", "bootanimation.zip")

FPS = 24
# Kept deliberately modest: this feeds the incremental (delta) OTA, so fewer, smaller frames keep
# the delta small. intro + loop + outro = 56 frames.
N_INTRO, N_LOOP, N_OUTRO = 14, 28, 14
BG = (11, 11, 13)             # #0B0B0D near-black
# The spark's vertical gradient stops (top -> bottom): blue, indigo, magenta, teal. Original EarthOS
# palette, not any third party's.
STOPS = [(58, 123, 255), (126, 86, 232), (226, 78, 201), (42, 203, 190)]
WORDMARK = "EarthOS"
ROT_AMP = 9.0                 # degrees of gentle back-and-forth rotation over one loop


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def lerp(a, b, f):
    return tuple(int(round(a[i] + (b[i] - a[i]) * f)) for i in range(3))


def gradient(w, h, y0, y1):
    """A vertical blue->indigo->magenta->teal gradient that runs its full sweep between y0 and y1
    (the spark's own vertical span), so the four-point spark shows every hue rather than a single
    near-constant colour. Built as a 1-pixel column then stretched, so it is fast at full size."""
    seg = len(STOPS) - 1
    col = Image.new("RGB", (1, h))
    cpx = col.load()
    span = max(1.0, y1 - y0)
    for y in range(h):
        f = min(1.0, max(0.0, (y - y0) / span)) * seg
        i = min(seg - 1, int(f))
        cpx[0, y] = lerp(STOPS[i], STOPS[i + 1], f - i)
    return col.resize((w, h))


def star_mask(w, h, cx, cy, r, ss=2):
    """An anti-aliased four-point spark (sparkle/star) silhouette as an 'L' mask.

    Eight vertices: four long tips on the axes (radius r) and four short waist points on the
    diagonals (radius r*waist), giving the concave four-point spark shape."""
    m = Image.new("L", (w * ss, h * ss), 0)
    d = ImageDraw.Draw(m)
    waist = 0.42
    pts = []
    for k in range(8):
        ang = math.pi / 4 * k            # even k: tips on the axes; odd k: waist on the diagonals
        rad = r if k % 2 == 0 else r * waist
        pts.append((round((cx + rad * math.cos(ang)) * ss),
                    round((cy - rad * math.sin(ang)) * ss)))
    d.polygon(pts, fill=255)
    # a small bright core so the centre never reads as a hole after the gradient/glow
    cr = r * 0.16 * ss
    d.ellipse([cx * ss - cr, cy * ss - cr, cx * ss + cr, cy * ss + cr], fill=255)
    return m.resize((w, h), Image.LANCZOS)


def load_font(px):
    for name in ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=px)
    except TypeError:
        return ImageFont.load_default()


def wordmark(w, h, cy, r):
    """The EarthOS wordmark, centred horizontally, beneath the spark, as an 'L' mask."""
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    font = load_font(max(18, int(r * 0.42)))
    try:
        box = d.textbbox((0, 0), WORDMARK, font=font)
        tw, th = box[2] - box[0], box[3] - box[1]
        off = (box[0], box[1])
    except AttributeError:
        tw, th = d.textsize(WORDMARK, font=font)
        off = (0, 0)
    x = (w - tw) / 2 - off[0]
    y = cy + r * 1.35 - off[1]
    d.text((x, y), WORDMARK, fill=235, font=font)
    return m


def tint(mask, color):
    """A solid-colour image showing only where mask is set (black elsewhere)."""
    img = Image.new("RGB", mask.size, (0, 0, 0))
    img.paste(Image.new("RGB", mask.size, color), (0, 0), mask)
    return img


def build_frames(w, h):
    cx, cy = w / 2, h * 0.42
    r = min(w, h) * 0.19
    grad = gradient(w, h, cy - r, cy + r)
    base_mask = star_mask(w, h, cx, cy, r)
    word_mask = wordmark(w, h, cy, r)
    word_color = tint(word_mask, (214, 224, 255))
    bg = Image.new("RGB", (w, h), BG)
    glow_r = max(6, int(r * 0.4))

    def compose(rot, scale, bright, fade, word_a):
        m = base_mask
        if scale != 1.0:
            nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
            sm = base_mask.resize((nw, nh), Image.BILINEAR)
            m = Image.new("L", (w, h), 0)
            m.paste(sm, (int((w - nw) / 2), int(cy - (cy * scale))))
        if rot:
            m = m.rotate(rot, resample=Image.BILINEAR, center=(cx, cy))
        spark = Image.new("RGB", (w, h), (0, 0, 0))
        spark.paste(grad, (0, 0), m)
        if bright != 1.0:
            spark = spark.point(lambda v: min(255, int(v * bright)))
        # glow/bloom: a tight blurred copy plus a wider, softer halo, both screened back on
        glow = spark.filter(ImageFilter.GaussianBlur(glow_r))
        halo = spark.filter(ImageFilter.GaussianBlur(glow_r * 3)).point(lambda v: int(v * 0.8))
        spark = ImageChops.screen(ImageChops.screen(spark, glow), halo)
        img = ImageChops.screen(bg, spark)
        if word_a > 0:
            wc = word_color if word_a >= 1 else word_color.point(lambda v: int(v * word_a))
            img = ImageChops.screen(img, wc)
        if fade < 1.0:
            img = Image.blend(bg, img, fade)
        return img.convert("P", palette=Image.ADAPTIVE, colors=256)

    def loop_vals(t):
        # seamless over the loop: one rotation oscillation and one brightness/glow pulse
        rot = ROT_AMP * math.sin(2 * math.pi * t)
        bright = 0.88 + 0.12 * math.sin(2 * math.pi * t)
        return rot, bright

    intro, loop, outro = [], [], []
    for i in range(N_INTRO):
        t = (i + 1) / N_INTRO
        e = ease(t)
        rot, bright = loop_vals(0.0)
        intro.append(compose(rot * e, 0.6 + 0.4 * e, bright, e, e))
    for i in range(N_LOOP):
        t = i / N_LOOP
        rot, bright = loop_vals(t)
        loop.append(compose(rot, 1.0, bright, 1.0, 1.0))
    for i in range(N_OUTRO):
        t = (i + 1) / N_OUTRO
        e = ease(t)
        rot, bright = loop_vals(0.0)
        outro.append(compose(rot, 1.0 + 0.08 * e, 1.0 + 0.25 * e, 1.0 - e, 1.0 - e))
    return {"part0": intro, "part1": loop, "part2": outro}


def build(out, width, height):
    parts = build_frames(width, height)
    # desc.txt's first line MUST match the PNG frame size exactly (width height fps), or the player
    # rejects the animation and the stock dots / white screen show instead.
    desc = f"{width} {height} {FPS}\nc 1 0 part0\nc 0 0 part1\nc 1 0 part2\n"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as z:
        z.writestr(zipfile.ZipInfo("desc.txt", date_time=(2026, 1, 1, 0, 0, 0)), desc)
        for part, frames in parts.items():
            for i, im in enumerate(frames):
                buf = io.BytesIO()
                im.save(buf, format="PNG", optimize=True)
                z.writestr(zipfile.ZipInfo(f"{part}/{i:05d}.png", date_time=(2026, 1, 1, 0, 0, 0)),
                           buf.getvalue())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=2340)
    ap.add_argument("--preview-dir", help="also write a few full-size preview frames here for review")
    a = ap.parse_args()
    build(a.out, a.width, a.height)
    if a.preview_dir:
        os.makedirs(a.preview_dir, exist_ok=True)
        parts = build_frames(a.width, a.height)
        for name, idx in (("intro", len(parts["part0"]) - 1), ("loop-peak", len(parts["part1"]) // 4),
                          ("loop-trough", 3 * len(parts["part1"]) // 4), ("outro", len(parts["part2"]) // 2)):
            part = "part0" if name == "intro" else "part2" if name == "outro" else "part1"
            parts[part][idx].convert("RGB").save(os.path.join(a.preview_dir, f"earthos-boot-{name}.png"))
    print(f"wrote {a.out} ({os.path.getsize(a.out)} bytes), {a.width}x{a.height} @ {FPS}fps")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""EarthOS "Intelligence" boot animation, second edition: the spark ASSEMBLES.

Three acts (Android plays part0 once, loops part1, then plays part2 once; 24 fps):
  part0 (28 frames, ~1.17 s)
    act a (frames 0-13):  the logo's four elements — the spark's four blades — appear separately,
                          displaced outward along their axes and over-rotated, and fly inward;
    act b (frames 14-27): they combine into the one four-point spark while a PINKISH gradient
                          bloom (magenta -> pink -> violet) sweeps through the merge, replacing
                          the cool assembly palette, glow surging.
  part1 (28 frames, ~1.17 s, loops)
    the settled four-point spark holds in the pink gradient, breathing gently (a soft pulse and a
    slow gradient drift), with the EarthOS wordmark beneath.
  part2 (14 frames, ~0.58 s)
    the spark flares a touch and everything fades back to black.

  make-earthos-bootanimation.py [--out rom/vendor/experience/earthos/bootanimation.zip]
                                [--width 1080] [--height 2340] [--preview-dir DIR]

Device resolution: the Huawei Y9 2019 (JKM-LX2) panel is 1080x2340 (FHD+, 19.5:9). Android's
bootanimation player draws each frame centred and unscaled on black and reads the frame geometry
from desc.txt's first line. A frame whose size does not match that header is rejected and the
stock rotating dots / a white screen show instead. So the frames ARE the full device resolution
and desc.txt's first line is exactly "<width> <height> <fps>", matching the PNG frames byte for
byte — the same format contract as the first edition, which the owner reports booted on the phone
(each new build itself still ships with boot_tested=false).

ALL ORIGINAL. The final mark is a four-point sparkle of our own drawing — an homage to the
"intelligence spark" visual idiom, NOT a copy of any third party's logo artwork: no third-party
brand name or logo appears in this file or the artifact it writes (a repo test bans third-party
logos/trademarks in build artifacts). Needs only Pillow. Frames are 256-colour PNGs in a STORED
(uncompressed) zip with fixed timestamps, so the output is byte-reproducible.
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
# part0 = fly-in act + merge/bloom act; part1 loops; part2 fades. 70 frames in all: still modest,
# so the full zip (and any future delta) stays small.
N_FLY, N_MERGE, N_LOOP, N_OUTRO = 14, 14, 28, 14
BG = (11, 11, 13)             # #0B0B0D near-black
# Assembly palette (act a): the cool first-edition sweep the blades fly in with.
STOPS_COOL = [(58, 123, 255), (126, 86, 232), (226, 78, 201), (42, 203, 190)]
# Bloom palette (act b onward): the pinkish gradient the merge blooms into —
# magenta -> pink -> violet. Original EarthOS colours, not any third party's.
STOPS_PINK = [(226, 78, 201), (255, 128, 186), (150, 92, 235)]
WORDMARK = "EarthOS"
ROT_AMP = 6.0                 # degrees of gentle back-and-forth rotation over one loop
WAIST = 0.42                  # the spark's concave waist, as a fraction of the tip radius


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def lerp(a, b, f):
    return tuple(int(round(a[i] + (b[i] - a[i]) * f)) for i in range(3))


def mix_stops(stops_a, stops_b, f):
    """Blend two stop lists (resampled to the longer one) by f in [0, 1]."""
    n = max(len(stops_a), len(stops_b))

    def at(stops, t):
        seg = len(stops) - 1
        x = min(1.0, max(0.0, t)) * seg
        i = min(seg - 1, int(x))
        return lerp(stops[i], stops[i + 1], x - i)

    return [lerp(at(stops_a, k / (n - 1)), at(stops_b, k / (n - 1)), f) for k in range(n)]


def gradient(w, h, y0, y1, stops):
    """A vertical gradient through [stops] that runs its full sweep between y0 and y1 (the spark's
    own vertical span). Built as a 1-pixel column then stretched, so it is fast at full size."""
    seg = len(stops) - 1
    col = Image.new("RGB", (1, h))
    cpx = col.load()
    span = max(1.0, y1 - y0)
    for y in range(h):
        f = min(1.0, max(0.0, (y - y0) / span)) * seg
        i = min(seg - 1, int(f))
        cpx[0, y] = lerp(stops[i], stops[i + 1], f - i)
    return col.resize((w, h))


def blade_pts(cx, cy, r, k, ang_off=0.0):
    """One blade of the spark: the kite between the centre, the two waist points and tip k
    (k = 0..3, tips on the axes). The union of the four blades is the full four-point spark."""
    tip = math.pi / 2 * k + ang_off
    waist = r * WAIST
    return [
        (cx, cy),
        (cx + waist * math.cos(tip - math.pi / 4), cy - waist * math.sin(tip - math.pi / 4)),
        (cx + r * math.cos(tip), cy - r * math.sin(tip)),
        (cx + waist * math.cos(tip + math.pi / 4), cy - waist * math.sin(tip + math.pi / 4)),
    ]


def blades_mask(w, h, cx, cy, r, blades, ss=2):
    """An anti-aliased mask of the given blades. blades is a list of (k, ang_off, shift) where
    shift displaces blade k outward along its own axis (the fly-in). shift 0 for all four blades
    with ang_off 0 is the assembled four-point spark, with a small bright core added."""
    m = Image.new("L", (w * ss, h * ss), 0)
    d = ImageDraw.Draw(m)
    assembled = all(s == 0 and a == 0 for (_, a, s) in blades) and len(blades) == 4
    for k, ang_off, shift in blades:
        tip = math.pi / 2 * k + ang_off
        bx = cx + shift * math.cos(tip)
        by = cy - shift * math.sin(tip)
        pts = [(round(x * ss), round(y * ss)) for x, y in blade_pts(bx, by, r, k, ang_off)]
        d.polygon(pts, fill=255)
    if assembled:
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
    word_mask = wordmark(w, h, cy, r)
    word_color = tint(word_mask, (255, 214, 240))
    bg = Image.new("RGB", (w, h), BG)
    glow_r = max(6, int(r * 0.4))

    def compose(blades, stops, rot, bright, fade, word_a):
        m = blades_mask(w, h, cx, cy, r, blades)
        if rot:
            m = m.rotate(rot, resample=Image.BILINEAR, center=(cx, cy))
        spark = Image.new("RGB", (w, h), (0, 0, 0))
        spark.paste(gradient(w, h, cy - r, cy + r, stops), (0, 0), m)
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

    ALL4 = [(k, 0.0, 0.0) for k in range(4)]

    def loop_vals(t):
        # seamless over the loop: one rotation oscillation and one brightness/glow pulse
        rot = ROT_AMP * math.sin(2 * math.pi * t)
        bright = 0.9 + 0.1 * math.sin(2 * math.pi * t)
        return rot, bright

    intro, loop, outro = [], [], []
    # act a: the four blades appear separately, displaced outward and over-rotated, and fly in.
    max_shift = r * 2.2
    for i in range(N_FLY):
        t = (i + 1) / N_FLY
        e = ease(t)
        blades = [(k, math.radians(50 * (1 - e)) * (1 if k % 2 == 0 else -1), max_shift * (1 - e))
                  for k in range(4)]
        intro.append(compose(blades, STOPS_COOL, 0.0, 0.75 + 0.15 * e, min(1.0, 0.25 + 0.75 * e), 0.0))
    # act b: the blades combine; the pinkish bloom sweeps through the merge; the wordmark rises.
    for i in range(N_MERGE):
        t = (i + 1) / N_MERGE
        e = ease(t)
        stops = mix_stops(STOPS_COOL, STOPS_PINK, e)
        surge = 1.0 + 0.35 * math.sin(math.pi * e)      # the glow surges through the merge
        outro_rot, _ = loop_vals(0.0)
        intro.append(compose(ALL4, stops, outro_rot, 0.9 * surge, 1.0, e))
    # part1: the settled spark holds in the pink gradient, breathing gently (drifting stops).
    for i in range(N_LOOP):
        t = i / N_LOOP
        rot, bright = loop_vals(t)
        drift = 0.5 + 0.5 * math.sin(2 * math.pi * t)   # seamless gradient drift over the loop
        stops = mix_stops(STOPS_PINK, list(reversed(STOPS_PINK)), 0.25 * drift)
        loop.append(compose(ALL4, stops, rot, bright, 1.0, 1.0))
    # part2: a slight flare, then everything fades back to black.
    for i in range(N_OUTRO):
        t = (i + 1) / N_OUTRO
        e = ease(t)
        rot, _ = loop_vals(0.0)
        outro.append(compose(ALL4, STOPS_PINK, rot, 1.0 + 0.3 * e, 1.0 - e, 1.0 - e))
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
        for name, part, idx in (("fly-in", "part0", N_FLY // 2), ("merge", "part0", N_FLY + N_MERGE // 2),
                                ("loop", "part1", len(parts["part1"]) // 4),
                                ("outro", "part2", len(parts["part2"]) // 2)):
            parts[part][idx].convert("RGB").save(os.path.join(a.preview_dir, f"earthos-boot-{name}.png"))
    print(f"wrote {a.out} ({os.path.getsize(a.out)} bytes), {a.width}x{a.height} @ {FPS}fps")


if __name__ == "__main__":
    main()

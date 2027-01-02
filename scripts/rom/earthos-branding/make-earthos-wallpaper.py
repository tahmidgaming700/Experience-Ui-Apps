#!/usr/bin/env python3
"""EarthOS spark wallpapers for the EarthOS (JKM-LX2) build — needs only Pillow.

EarthOS 1.2 styles them as ALTURA DESIGN "altitude horizons" (our own design language, not
Material 3): an indigo sky falling to an orange horizon glow, with a teal high-altitude band at
the top — the Altura "altitude" palette is exactly the 1.1 accent trio (spark orange #FF6A00 /
indigo / teal, unchanged values). The four-point spark (concave 0.42 waist, glow + halo, same
geometry as scripts/gsi/make-earthos-bootanimation.py) hangs above the horizon on the #0B0B0D
near-black ground, at the phone's real portrait resolution (1080x2340). No wordmark and no
third-party artwork: the spark is our own drawing (a repo test bans third-party logos/trademarks
in build artifacts).

How the DEFAULT wallpaper is delivered: a static RRO can only serve resources packed inside its
own APK, so build-overlays.sh calls this script with --default-out to render the default into
  treble-overlay-earthos-framework/res/drawable-nodpi/default_wallpaper.png
which overlays framework-res's default_wallpaper drawable (/product/media/default_wallpaper is a
device-build convention the GSI framework is not wired to read; the overlayed resource is what
WallpaperManager's built-in default actually resolves). The default is ORANGE-dominant on purpose:
monet (ThemeOverlayController) extracts the system palette from the wallpaper, so the extracted
accent matches the spark-orange fallback palette the same overlay sets.

The VARIANTS go to /system/product/media/earthos-wallpapers/ as plain PNGs the owner can set from
any wallpaper picker:
  earthos-spark-indigo.png  the boot-assembly indigo/blue sweep
  earthos-spark-bloom.png   the boot animation's pinkish magenta->pink->violet bloom
  earthos-spark-teal.png    the teal accent sweep

  make-earthos-wallpaper.py [--default-out PNG] [--variants-dir DIR] [--width 1080 --height 2340]
"""
import argparse
import math
import os

from PIL import Image, ImageChops, ImageDraw, ImageFilter

BG = (11, 11, 13)             # #0B0B0D, the boot animation's near-black
WAIST = 0.42                  # the spark's concave waist (same geometry as the boot animation)

# name -> (vertical "altitude" gradient stops top -> bottom, horizon glow color). Each variant is
# an Altura altitude horizon: a teal high-altitude band up top, a sky falling into a glowing
# horizon line. "default" keeps the horizon (and the spark) ORANGE-dominant on purpose: monet
# extracts the system palette from the wallpaper, so the accent matches the spark-orange fallback
# palette the same overlay sets. The hues are the 1.1 accent trio, values unchanged.
PALETTES = {
    "default": [(42, 203, 190), (58, 123, 255), (126, 86, 232), (255, 106, 0), (255, 136, 51)],
    "indigo": [(42, 203, 190), (58, 123, 255), (126, 86, 232), (82, 30, 220)],
    "bloom": [(150, 92, 235), (226, 78, 201), (255, 128, 186)],
    "teal": [(58, 123, 255), (86, 220, 209), (42, 203, 190)],
}
HORIZON = {
    "default": (255, 106, 0),        # the spark-orange horizon glow
    "indigo": (126, 86, 232),
    "bloom": (255, 128, 186),
    "teal": (42, 203, 190),
}
VARIANTS = ("indigo", "bloom", "teal")


def lerp(a, b, f):
    return tuple(int(round(a[i] + (b[i] - a[i]) * f)) for i in range(3))


def gradient(w, h, y0, y1, stops):
    seg = len(stops) - 1
    col = Image.new("RGB", (1, h))
    cpx = col.load()
    span = max(1.0, y1 - y0)
    for y in range(h):
        f = min(1.0, max(0.0, (y - y0) / span)) * seg
        i = min(seg - 1, int(f))
        cpx[0, y] = lerp(stops[i], stops[i + 1], f - i)
    return col.resize((w, h))


def star_mask(w, h, cx, cy, r, ss=2):
    """The anti-aliased four-point spark (eight vertices, concave waist), with a bright core —
    the boot animation's assembled mark."""
    m = Image.new("L", (w * ss, h * ss), 0)
    d = ImageDraw.Draw(m)
    pts = []
    for k in range(8):
        ang = math.pi / 4 * k
        rad = r if k % 2 == 0 else r * WAIST
        pts.append((round((cx + rad * math.cos(ang)) * ss), round((cy - rad * math.sin(ang)) * ss)))
    d.polygon(pts, fill=255)
    cr = r * 0.16 * ss
    d.ellipse([cx * ss - cr, cy * ss - cr, cx * ss + cr, cy * ss + cr], fill=255)
    return m.resize((w, h), Image.LANCZOS)


def vignette(w, h, cx, cy, r):
    """A soft radial lift behind the spark so the ground is not a flat black."""
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    rr = r * 3.2
    d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=26)
    return m.filter(ImageFilter.GaussianBlur(int(r * 0.9)))


def horizon_glow(w, h, y, color, thickness):
    """The Altura horizon: a soft glowing horizontal band at altitude y."""
    band = Image.new("RGB", (w, h), (0, 0, 0))
    d = ImageDraw.Draw(band)
    d.rectangle([0, int(y - thickness / 2), w, int(y + thickness / 2)], fill=color)
    return band.filter(ImageFilter.GaussianBlur(int(thickness * 1.2))).point(lambda v: int(v * 0.6))


def render(w, h, stops, horizon=None):
    cx, cy = w / 2, h * 0.42
    r = min(w, h) * 0.19
    bg = Image.new("RGB", (w, h), BG)
    # the radial lift takes the gradient's own hue, very dim
    lift = Image.new("RGB", (w, h), (0, 0, 0))
    lift.paste(gradient(w, h, 0, h, stops), (0, 0), vignette(w, h, cx, cy, r))
    img = ImageChops.screen(bg, lift.point(lambda v: int(v * 0.5)))
    # the Altura altitude horizon: a glowing band under the spark (the "horizon" the sky falls to)
    if horizon:
        img = ImageChops.screen(img, horizon_glow(w, h, h * 0.68, horizon, max(4, h * 0.02)))
    # the spark, glow and halo — the boot animation's compose, one still frame
    mask = star_mask(w, h, cx, cy, r)
    spark = Image.new("RGB", (w, h), (0, 0, 0))
    spark.paste(gradient(w, h, cy - r, cy + r, stops), (0, 0), mask)
    glow_r = max(6, int(r * 0.4))
    glow = spark.filter(ImageFilter.GaussianBlur(glow_r))
    halo = spark.filter(ImageFilter.GaussianBlur(glow_r * 3)).point(lambda v: int(v * 0.8))
    img = ImageChops.screen(img, ImageChops.screen(ImageChops.screen(spark, glow), halo))
    return img


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--default-out", help="write the DEFAULT wallpaper PNG here (for the framework "
                    "overlay's res/drawable-nodpi/default_wallpaper.png)")
    ap.add_argument("--variants-dir", help="write the variant PNGs here (earthos-spark-<name>.png, "
                    "for /system/product/media/earthos-wallpapers/)")
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=2340)
    a = ap.parse_args()
    if not a.default_out and not a.variants_dir:
        ap.error("pass --default-out and/or --variants-dir")
    if a.default_out:
        os.makedirs(os.path.dirname(os.path.abspath(a.default_out)), exist_ok=True)
        render(a.width, a.height, PALETTES["default"], HORIZON["default"]).save(
            a.default_out, format="PNG", optimize=True)
        print(f"default: {a.default_out} ({os.path.getsize(a.default_out)} bytes, {a.width}x{a.height})")
    if a.variants_dir:
        os.makedirs(a.variants_dir, exist_ok=True)
        for name in VARIANTS:
            out = os.path.join(a.variants_dir, f"earthos-spark-{name}.png")
            render(a.width, a.height, PALETTES[name], HORIZON[name]).save(out, format="PNG", optimize=True)
            print(f"variant: {out} ({os.path.getsize(out)} bytes)")


if __name__ == "__main__":
    main()

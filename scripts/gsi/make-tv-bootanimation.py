#!/usr/bin/env python3
"""Render the Experience UI boot animation at TV resolution (default 1920x1080).

Reuses the frame renderers of scripts/rom/generate-assets.py (the phone/source build's
1280x720 animation) unchanged; only the canvas size and the font sizes, which the
generator derives from the canvas height, differ. Everything is drawn in fractions of
the canvas, so the result is the same animation, rendered natively at 1080p instead of
upscaled.

Android 11's bootanimation draws frames centred and unscaled. On a TV whose UI runs at
1920x1080 (the usual case, including 4K panels with ro.surface_flinger.max_graphics_*
set to 1080p) this fills the screen. On a device whose UI runs at 1280x720 the outer
blobs of the floating loop are clipped at the screen edges; the wordmark and logo stay
fully visible. Pass --size 1280x720 to render the phone size instead.

  make-tv-bootanimation.py [--size 1920x1080] [--out rom/vendor/experience/tv/bootanimation/bootanimation.zip]
                           [--preview frames.jpg]

Requirements as for generate-assets.py: Python 3 with Pillow and numpy; the Poppins
fonts in scripts/rom/fonts (or the Inter font as fallback).
"""
import argparse
import importlib.util
import io
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
GEN = os.path.join(REPO, "scripts", "rom", "generate-assets.py")
DEFAULT_OUT = os.path.join(REPO, "rom", "vendor", "experience", "tv", "bootanimation", "bootanimation.zip")
FPS = 30


def load_generator():
    spec = importlib.util.spec_from_file_location("experience_generate_assets", GEN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def render(g, W, H):
    """Frames per part, built with the generator's own renderers and timing."""
    from PIL import ImageFont
    fdir = os.path.join(REPO, "scripts", "rom", "fonts")
    fallback = next((f for f in g.FONT_CANDIDATES if os.path.exists(f)), None)

    def font(name, px):
        p = os.path.join(fdir, name)
        if not os.path.exists(p):
            if fallback is None:
                sys.exit(f"font {name} missing and no Inter fallback installed")
            p = fallback
        return ImageFont.truetype(p, px)

    # Same proportions as generate-assets.make_bootanimation.
    fonts = (font("Poppins-Regular.ttf", int(0.030 * H)),
             font("Poppins-Medium.ttf", int(0.065 * H)),
             font("Poppins-SemiBold.ttf", int(0.11 * H)))
    size = (W, H)
    n0 = int(0.5 * FPS)
    n1, n2, n3, n4 = int(1.0 * FPS), int(3.0 * FPS), int(2.1 * FPS), int(0.9 * FPS)
    return {
        "part0": [g._bt_part0(size, fonts, i / (n0 - 1)) for i in range(n0)],
        "part1": [g._bt_part1(size, fonts, i / n1) for i in range(n1)],
        "part2": [g._bt_part2(size, fonts, i / n2) for i in range(n2)],
        "part3": [g._bt_part3(size, fonts, i / n3) for i in range(n3)],
        "part4": [g._bt_part4(size, fonts) for _ in range(n4)],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--size", default="1920x1080")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--preview", help="also write a 4-frame JPEG strip here")
    a = ap.parse_args()
    try:
        W, H = (int(v) for v in a.size.lower().split("x"))
    except ValueError:
        sys.exit("--size must look like 1920x1080")
    if W % 2 or H % 2 or W < 320 or H < 180:
        sys.exit("--size must be even and at least 320x180")

    g = load_generator()
    from PIL import Image
    parts = render(g, W, H)
    hold0 = 60  # frames the wordmark is held (desc.txt pause), as in the phone animation
    desc = (f"{W} {H} {FPS}\n"
            f"c 1 {hold0} part0\n"
            "c 1 0 part1\n"
            "c 0 0 part2\n"
            "c 1 0 part3\n"
            "c 1 0 part4\n")
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    tmp = a.out + ".tmp"
    # Stored (uncompressed) entries with fixed timestamps: bootanimation requires STORED,
    # and fixed metadata keeps the file reproducible.
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as z:
        z.writestr(zipfile.ZipInfo("desc.txt", date_time=(2026, 1, 1, 0, 0, 0)), desc)
        for part, frames in parts.items():
            for i, frame in enumerate(frames):
                buf = io.BytesIO()
                frame.quantize(colors=256, method=Image.MEDIANCUT, dither=Image.NONE).save(buf, "PNG", optimize=True)
                z.writestr(zipfile.ZipInfo(f"{part}/{i:05d}.png", date_time=(2026, 1, 1, 0, 0, 0)), buf.getvalue())
    os.replace(tmp, a.out)
    if a.preview:
        picks = [parts["part0"][-1], parts["part2"][len(parts["part2"]) // 3],
                 parts["part3"][int(len(parts["part3"]) * 0.78)], parts["part4"][0]]
        tw, th = W // 4, H // 4
        strip = Image.new("RGB", (tw * 4, th), "black")
        for i, f in enumerate(picks):
            strip.paste(f.resize((tw, th), Image.LANCZOS), (i * tw, 0))
        strip.save(a.preview, quality=88)
    n = sum(len(f) for f in parts.values())
    print(f"bootanimation {W}x{H}@{FPS}: {n} frames, {os.path.getsize(a.out) // 1024} KiB -> {a.out}")


if __name__ == "__main__":
    main()

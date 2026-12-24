#!/usr/bin/env python3
"""Preview the altura-glass boot splash without booting.

Builds placeholder firmware logos (generic shapes and the word "VENDOR" only, never a real logo),
writes them as BGRT-style BMPs, runs altura-brandglass on them and composes the frames the way
altura-glass.script places them. Writes one contact sheet per case into OUTDIR.

  python3 altura/brandboot/tools/preview.py BINARY OUTDIR [--width 1920 --height 1080]

Needs Pillow (development machines only; the OS itself does not need it).
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bgrtfixtures  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
MARK = os.path.join(REPO, "altura", "branding", "altura-mark-512.png")
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def wordmark_logo(text, colour, bg, size=(520, 150), italic_bar=False):
    im = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(im)
    f = font(FONT_BOLD, int(size[1] * 0.55))
    box = d.textbbox((0, 0), text, font=f)
    x = (size[0] - (box[2] - box[0])) // 2 - box[0]
    y = (size[1] - (box[3] - box[1])) // 2 - box[1]
    d.text((x, y), text, font=f, fill=colour)
    if italic_bar:
        d.rounded_rectangle((x, y + box[3] - box[1] + 10, x + (box[2] - box[0]), y + box[3] - box[1] + 18), 4, fill=colour)
    return im


def user_picture(size=600):
    """A made-up picture a user might choose: a colourful gradient disc on transparency."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i in range(size // 2, 0, -2):
        t = i / (size / 2)
        d.ellipse((size / 2 - i, size / 2 - i, size / 2 + i, size / 2 + i),
                  fill=(int(255 * t), int(120 + 100 * (1 - t)), int(200 * (1 - t) + 40), 255))
    f = font(FONT_BOLD, size // 6)
    box = d.textbbox((0, 0), "MY PC", font=f)
    d.text((size / 2 - (box[2] - box[0]) / 2 - box[0], size / 2 - (box[3] - box[1]) / 2 - box[1]), "MY PC", font=f,
           fill=(255, 255, 255, 255))
    return im


def emblem_logo(colour, bg, size=300):
    ss = 4
    im = Image.new("RGB", (size * ss, size * ss), bg)
    d = ImageDraw.Draw(im)
    r = size * ss // 2
    d.ellipse((r - r * 0.92, r - r * 0.92, r + r * 0.92, r + r * 0.92), fill=colour)
    f = font(FONT_BOLD, int(size * ss * 0.20))
    box = d.textbbox((0, 0), "VENDOR", font=f)
    d.text((r - (box[2] - box[0]) / 2 - box[0], r - (box[3] - box[1]) / 2 - box[1]), "VENDOR", font=f, fill=(255, 255, 255))
    return im.resize((size, size), Image.LANCZOS)


def to_bmp(im, path, bpp=24, top_down=False):
    px = im.convert("RGB").load()
    with open(path, "wb") as f:
        f.write(bgrtfixtures.bmp(im.width, im.height, lambda x, y: px[x, y], bpp=bpp, top_down=top_down))


def run_case(binary, name, logo_img, dmi, width, height, outdir, bpp=24, top_down=False, user_logo=None):
    tmp = tempfile.mkdtemp(prefix="abg-prev-")
    bgrt = os.path.join(tmp, "bgrt")
    dmidir = os.path.join(tmp, "dmi")
    out = os.path.join(tmp, "out")
    os.makedirs(bgrt)
    os.makedirs(dmidir)
    if logo_img is not None:
        to_bmp(logo_img, os.path.join(bgrt, "image"), bpp=bpp, top_down=top_down)
        for k, v in (("status", "1"), ("type", "0"), ("version", "1"),
                     ("xoffset", str((width - logo_img.width) // 2)), ("yoffset", str(int(height * 0.382 - logo_img.height / 2)))):
            with open(os.path.join(bgrt, k), "w") as f:
                f.write(v + "\n")
    for k, v in dmi.items():
        with open(os.path.join(dmidir, k), "w", encoding="utf-8") as f:
            f.write(v + "\n")
    user = "/nonexistent"
    if user_logo is not None:
        user = os.path.join(tmp, "boot-logo.png")
        user_logo.save(user)
    subprocess.run([binary, "--bgrt-dir", bgrt, "--dmi-dir", dmidir, "--out-dir", out, "--fallback", MARK,
                    "--user-logo", user, "--width", str(width), "--height", str(height)], check=True)
    with open(os.path.join(out, "brand.json")) as f:
        brand = json.load(f)
    pdir = os.path.join(out, "plymouth")
    frames = [compose(pdir, brand, i, width, height, password=False) for i in (0, 6, 11, 16)]
    frames.append(compose(pdir, brand, None, width, height, password=True))
    # one fresh frame at full size, and a sheet of five
    frames[2].save(os.path.join(outdir, name + "-frame.png"))
    tw, th = width // 3, height // 3
    sheet = Image.new("RGB", (tw * 3 + 40, th * 2 + 30), (20, 20, 24))
    for i, fr in enumerate(frames):
        sheet.paste(fr.resize((tw, th), Image.LANCZOS), (10 + (i % 3) * (tw + 10), 10 + (i // 3) * (th + 10)))
    sheet.save(os.path.join(outdir, name + "-sheet.png"))
    return brand


def compose(pdir, brand, sheen, W, H, password):
    def load(n):
        p = os.path.join(pdir, n)
        return Image.open(p).convert("RGBA") if os.path.exists(p) else None

    bg = load("background.png").resize((W, H))
    canvas = bg.copy()
    u = min(W / 1920, H / 1080)
    cx, cy = W / 2, H * brand.get("card_center_y", 0.382)
    card = load("card.png")
    canvas.alpha_composite(card, (int(cx - card.width / 2), int(cy - card.height / 2)))
    logo = load("logo.png")
    if logo:
        canvas.alpha_composite(logo, (int(cx - logo.width / 2), int(cy - logo.height / 2)))
    if sheen is not None:
        s = load("sheen-%02d.png" % sheen)
        if s:
            canvas.alpha_composite(s, (int(cx - card.width / 2), int(cy - card.height / 2)))
    body_h = card.height * 372 / 492
    bottom = cy + body_h / 2
    d = ImageDraw.Draw(canvas)
    label = brand["vendor"] + ((" " + brand["product"]) if brand["product"] else "")
    f = font(FONT, int(16 * u))
    if not password:
        if label.strip():
            box = d.textbbox((0, 0), label, font=f)
            d.text((cx - (box[2] - box[0]) / 2, bottom + 40 * u), label, font=f, fill=(244, 246, 255, 200))
        track, fill = load("progress-track.png"), load("progress-fill.png")
        tx = int(cx - track.width / 2)
        canvas.alpha_composite(track, (tx, int(bottom + 92 * u)))
        part = fill.crop((0, 0, int(fill.width * 0.42), fill.height))
        canvas.alpha_composite(part, (tx, int(bottom + 92 * u)))
    else:
        entry, bullet = load("entry.png"), load("bullet.png")
        ey = bottom + 96 * u - entry.height / 2
        canvas.alpha_composite(entry, (int(cx - entry.width / 2), int(ey)))
        prompt = "Enter the passphrase to unlock the disk"
        box = d.textbbox((0, 0), prompt, font=f)
        d.text((cx - (box[2] - box[0]) / 2, ey - (box[3] - box[1]) - 2 * u), prompt, font=f, fill=(244, 246, 255, 230))
        step = bullet.width * 1.8
        n = 9
        start = cx - (n * step - (step - bullet.width)) / 2
        for i in range(n):
            canvas.alpha_composite(bullet, (int(start + i * step), int(ey + (entry.height - bullet.height) / 2)))
    mark = load("mark.png")
    fw = font(FONT_BOLD, int(20 * u))
    box = d.textbbox((0, 0), "Altura OS", font=fw)
    total = (box[2] - box[0]) + (mark.width if mark else 0) + 12 * u
    base = H - 74 * u
    x = cx - total / 2
    if mark:
        canvas.alpha_composite(mark, (int(x), int(base - mark.height / 2)))
        x += mark.width + 12 * u
    d.text((x, base - (box[3] - box[1]) / 2 - box[1]), "Altura OS", font=fw, fill=(244, 246, 255, 235))
    return canvas.convert("RGB")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("binary")
    ap.add_argument("outdir")
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    W, H = a.width, a.height
    cases = [
        ("source-user", None, {"sys_vendor": "Example Maker", "product_name": "Example Laptop 15"}, 24, False,
         user_picture()),
        ("source-name", None, {"sys_vendor": "EXAMPLE MAKER INC.", "product_name": "Example Laptop 15"}, 24, False,
         None),
        ("source-name-long", None, {"sys_vendor": "Very Long Example Maker Name Of Computers International",
                                    "product_name": "Model 9"}, 24, False, None),
        ("source-name-utf8", None, {"sys_vendor": "\u00c9xample M\u00e4ker", "product_name": "Laptop 5"}, 24, False,
         None),
        ("source-mark", None, {"sys_vendor": "To Be Filled By O.E.M."}, 24, False, None),
        ("wordmark-vendor", wordmark_logo("VENDOR", (140, 200, 40), (0, 0, 0)),
         {"sys_vendor": "Vendor A Inc.", "product_name": "Laptop 15 Test"}, 24, False, None),
        ("emblem-vendor", emblem_logo((0, 120, 215), (0, 0, 0)),
         {"sys_vendor": "Vendor B Co., Ltd.", "product_name": "Notebook 840 Test"}, 32, True, None),
        ("dark-on-white", wordmark_logo("VENDOR", (20, 20, 30), (255, 255, 255), italic_bar=True),
         {"sys_vendor": "Vendor C", "product_name": "Desk 7"}, 24, False, None),
        ("no-bgrt", None, {"sys_vendor": "To Be Filled By O.E.M.", "board_vendor": "Board Maker Corp."}, 24, False, None),
    ]
    for name, logo, dmi, bpp, td, user in cases:
        brand = run_case(a.binary, name, logo, dmi, W, H, a.outdir, bpp=bpp, top_down=td, user_logo=user)
        print(name, brand["logo_source"], brand["vendor"], brand["card_style"], brand["dominant_color"], brand["elapsed_ms"])


if __name__ == "__main__":
    main()

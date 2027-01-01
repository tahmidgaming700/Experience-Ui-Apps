#!/usr/bin/env python3
"""Apply the Experience TWRP look (glass-design controls, colours + logos, same as the chagalllte ExperienceTWRP) to a
built TWRP recovery image, changing nothing else.

  reskin_ramdisk.py IN.img OUT.img FONT.otf [--label TEXT]

The ramdisk cpio is rewritten in memory: only the bodies of existing files under twres/ are
replaced (theme XML colour variables and PNG assets regenerated at their exact original
size); every other entry keeps its name, mode, owner, mtime and bytes. No file is added or
removed. The boot header is reused (bootimg_v0.py recomputes only ramdisk_size and the id).
The theme helpers come from skin.py (used for chagalllte); only files that exist in this
theme are touched, so theme variants without some assets are fine.
"""
import gzip
import importlib.util
import io
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


skin = load("skin")
bootimg = load("bootimg_v0")
from PIL import Image, ImageDraw, ImageFont  # noqa: E402  (skin.py already requires Pillow)

COLORS = dict(skin.COLORS, accent_color_semitransparent=skin.ACCENT + "30")
BUTTONS = ["main_button.png", "main_button_half_height.png", "main_button_half_height_full_width.png",
           "main_button_half_width.png", "main_button_half_width_low.png"]


def fit_text(size, text, font_path, fill):
    """Text centred in an image of exactly `size`, shrunk until it fits."""
    ss = skin.SS
    img = Image.new("RGBA", (size[0] * ss, size[1] * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pt = int(size[1] * ss * 0.62)
    while pt > 6:
        f = ImageFont.truetype(font_path, pt)
        bb = d.textbbox((0, 0), text, font=f)
        if bb[2] - bb[0] <= size[0] * ss * 0.94:
            break
        pt -= 2
    d.text(((size[0] * ss - (bb[2] - bb[0])) / 2 - bb[0], (size[1] * ss - (bb[3] - bb[1])) / 2 - bb[1]),
           text, font=f, fill=skin.rgb(fill))
    return img.resize(size, Image.LANCZOS)


def apply_theme(twres, font, label):
    imgs = os.path.join(twres, "images")
    for xml in ("ui.xml", "splash.xml"):
        p = os.path.join(twres, xml)
        if not os.path.exists(p):
            continue
        s = open(p, encoding="utf-8").read()
        for key, val in COLORS.items():
            s = re.sub(r'(<variable name="%s" value=")[^"]*(")' % re.escape(key),
                       lambda m, v=val: m.group(1) + v + m.group(2), s)
        if xml == "splash.xml":
            # The version line is drawn in header_color, which is a dark band colour in this
            # palette (nearly invisible on the background): draw it in the muted text colour.
            s = s.replace('<text color="%header_color%">', '<text color="%s">' % skin.MUTED)
        open(p, "w", encoding="utf-8").write(s)

    def has(n):
        return os.path.exists(os.path.join(imgs, n))

    def size(n):
        return Image.open(os.path.join(imgs, n)).size

    def save(n, im):
        im.save(os.path.join(imgs, n))

    if has("splashlogo.png"):
        save("splashlogo.png", skin.compose_splash(size("splashlogo.png"), font))
    if has("logo.png"):
        save("logo.png", skin.draw_mark(size("logo.png"), min(size("logo.png"))))
    if has("splashteamwin.png"):  # keep the TWRP credit, say it is unofficial
        save("splashteamwin.png", fit_text(size("splashteamwin.png"), label, font, skin.MUTED))
    # Glass-design controls (pre-rendered at the exact original sizes).
    for n in BUTTONS:
        if has(n):
            save(n, skin.glass_button(size(n)))
    for n in ("tab_3.png", "tab_4.png", "slider.png", "progress_empty.png"):
        if has(n):
            save(n, skin.glass_track(size(n)))
    if has("slider_used.png"):
        w, h = size("slider_used.png")
        save("slider_used.png", skin.glass((w, h), h // 2, tint=skin.ACCENT, fill=(0.95, 0.70),
                                           glow=skin.ACCENT_HI, sheen=0.16))
    for n in ("slider_touch.png", "progress_fill.png"):
        if has(n):
            save(n, skin.glass_accent(size(n)))
    for n, on, rnd in (("checkbox_false.png", False, False), ("checkbox_true.png", True, False),
                       ("radio_false.png", False, True), ("radio_true.png", True, True)):
        if has(n):
            save(n, skin.glass_toggle(size(n), on, rnd))


def parse_cpio(data):
    """-> list of [header_fields(13 ints), name(bytes), body(bytes)] in archive order."""
    out, p = [], 0
    while True:
        h = data[p:p + 110]
        if h[:6] != b"070701":
            sys.exit(f"unsupported cpio entry at {p}: {h[:6]!r}")
        f = [int(h[6 + 8 * i:14 + 8 * i], 16) for i in range(13)]
        nsize, fsize = f[11], f[6]
        name = data[p + 110:p + 110 + nsize - 1]
        p = (p + 110 + nsize + 3) & ~3
        body = data[p:p + fsize]
        p = (p + fsize + 3) & ~3
        out.append([f, name, body])
        if name == b"TRAILER!!!":
            return out


def write_cpio(entries):
    b = io.BytesIO()
    for f, name, body in entries:
        f = list(f)
        f[6] = len(body)
        f[11] = len(name) + 1
        hdr = b"070701" + b"".join(b"%08X" % v for v in f)
        b.write(hdr + name + b"\0")
        b.write(b"\0" * ((4 - b.tell() % 4) % 4))
        b.write(body)
        b.write(b"\0" * ((4 - b.tell() % 4) % 4))
    return b.getvalue()


def main(a):
    if len(a) < 3:
        sys.exit(__doc__)
    src, dst, font = a[0], a[1], a[2]
    label = a[a.index("--label") + 1] if "--label" in a else "Harmony Recovery - unofficial TWRP-based build"
    orig = open(src, "rb").read()
    h = bootimg.parse(orig)
    _k, rd, _s, _end = bootimg.layout(orig, h)
    if rd[:2] != b"\x1f\x8b":
        sys.exit("expected a gzip ramdisk")
    entries = parse_cpio(gzip.decompress(rd))
    theme = {e[1].decode(): e for e in entries
             if e[1].startswith(b"twres/") and (e[0][1] & 0o170000) == 0o100000
             and (e[1].endswith(b".xml") or e[1].startswith(b"twres/images/"))}
    if "twres/ui.xml" not in theme:
        sys.exit("no twres/ui.xml in the ramdisk")
    with tempfile.TemporaryDirectory() as tmp:
        for name, e in theme.items():
            p = os.path.join(tmp, name)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "wb").write(e[2])
        apply_theme(os.path.join(tmp, "twres"), font, label)
        changed = []
        for name, e in theme.items():
            new = open(os.path.join(tmp, name), "rb").read()
            if new != e[2]:
                e[2] = new
                changed.append(name)
    if "twres/ui.xml" not in changed:
        sys.exit("theme colours were not applied (ui.xml unchanged)")
    new_rd = gzip.compress(write_cpio(entries), compresslevel=9, mtime=0)
    out = bootimg.build(orig, new_rd)
    open(dst, "wb").write(out)
    print(f"reskinned {len(changed)} theme files: {', '.join(sorted(changed))}")
    print(f"wrote {dst}: {len(out)} bytes (ramdisk {len(rd)} -> {len(new_rd)} bytes)")


if __name__ == "__main__":
    main(sys.argv[1:])

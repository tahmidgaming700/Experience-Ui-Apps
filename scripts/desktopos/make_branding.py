#!/usr/bin/env python3
"""Experience Desktop OS branding: boot menus, boot animation, wallpapers, console banner.

  make_branding.py --out DIR [--inter DIR] [--preview DIR]

Writes (all paths below DIR):
  grub/theme/                theme.txt + images for the ISO's /boot/grub/theme/ (GRUB gfxmenu, 1024x768,
                             the mode android.cfg's load_theme sets). It uses the two fonts the base ISO
                             already ships in /boot/grub/fonts and loads ("DejaVu Sans Regular 14",
                             "Terminus Regular 14"), because grub-mkfont is not used here.
  isolinux/android-x86.png   1024x768, and
  isolinux/android-x86_480p.png  640x480: BIOS boot menu (vesamenu) backgrounds, the same sizes and file
                             names as the base ISO's files, so isolinux.cfg needs no change to show them.
  isolinux/menu-colors.cfg   optional vesamenu "menu color" lines that suit the background.
  media/bootanimation.zip    Android boot animation (STORED zip, desc.txt + part0..part2, 720x480 frames
                             drawn centred on a #05070D screen).
  wallpapers/*.png           desktop wallpapers, light and dark, each at 1920x1080 and 3840x2160.
  banner.txt                 ASCII banner for the initrd console (replaces the base's art; <= 80 columns,
                             never a line "EOF", so it fits the init script's  cat << "EOF"  block).
  info.txt                   one line for the ISO's /.disk/info.
  SHA256SUMS                 checksums of every file above.

--preview DIR also writes PNG previews (not shipped): a GRUB menu mock-up rendered from theme.txt, a BIOS
menu mock-up, a boot animation contact sheet and a wallpaper overview.

Every picture is original artwork drawn here with Pillow from simple shapes: the Experience mark (four
tonal Material 3 Expressive shapes in a 2x2 cluster: circle, squircle, scalloped cookie and soft flower,
the same mark as scripts/twrp/skin.py and the ROM boot animation) and the "Experience" wordmark set in
Inter. No other vendor's logo or artwork is used.

Font: Inter (SIL Open Font License 1.1) SemiBold and Regular from the Debian/Ubuntu package fonts-inter
4.0+ds-1 (/usr/share/fonts/opentype/inter). The files must have the SHA-256 in INTER_SOURCES (the same pin
as scripts/inetrec/ui_assets.py). Text is laid out with Pillow's basic layout engine (no Raqm), so output
does not depend on HarfBuzz.

Determinism: the same inputs give the same bytes on every run (fixed geometry, no randomness, no time
stamps; the zip uses fixed dates and attributes). Across machines, byte equality needs the same Pillow
(13.0.0, as pinned in scripts/inetrec/ui-assets-requirements.txt) and zlib.
"""
import argparse
import colorsys
import hashlib
import io
import math
import os
import sys
import zipfile

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import version as product_version  # noqa: E402

PRODUCT = "Experience Desktop OS"
VERSION = product_version.read()  # desktop-os/VERSION
BASE_CREDIT = "based on BlissOS 16.9.7 FOSS"
ANDROID = "Android 13"

INTER_DIR = "/usr/share/fonts/opentype/inter"
# fonts-inter 4.0+ds-1 (Ubuntu 24.04 / Debian); same pin as scripts/inetrec/ui_assets.py
INTER_SOURCES = {
    "Inter-Regular.otf": "be6d709dcb730ddaf050cbdae6fe89bd56d5d14dc66885639bbf6f06bd03521b",
    "Inter-SemiBold.otf": "bd68706b7bf8b3c580ae57685a2116bb1704b3a9998309ccfec7cd486f8a593e",
}
# Fonts used only for the preview mock-ups (never shipped).
PREVIEW_FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]

# Experience palette (scripts/twrp/skin.py, scripts/rom/generate-assets.py).
BG = "#05070D"
SURFACE = "#141824"
TEXT = "#F4F6FB"
MUTED = "#8E96AD"
ITEM = "#C9CEE0"
ACCENT = "#4F63D6"            # selection pill (white text on it: contrast 5.3:1)
LAVENDER, VIOLET, TEAL, CORAL = "#BAC3FF", "#DDB8FF", "#53DBC9", "#FFB4A5"
# The mark, slot order top-left, top-right, bottom-left, bottom-right (skin.py SHAPES).
MARK = [("circle", LAVENDER), ("squircle", VIOLET), ("cookie", TEAL), ("flower", CORAL)]
MARK_ROT = 0.2

ZIP_DATE = (2026, 1, 1, 0, 0, 0)

# GRUB theme geometry (screen 1024x768); used by theme.txt and by the header drawn on the background.
GRUB_W, GRUB_H = 1024, 768
GRUB_FONT = "DejaVu Sans Regular 14"
GRUB_TERM_FONT = "Terminus Regular 14"

BOOT_W, BOOT_H, BOOT_FPS = 720, 480, 30
N_INTRO, N_LOOP, LOOP_PAUSE, N_OUTRO = 40, 45, 24, 18

BANNER_FONT = {
    "E": [" _____ ", "| ____|", "|  _|  ", "| |___ ", "|_____|"],
    "X": ["__  __", "\\ \\/ /", " \\  / ", " /  \\ ", "/_/\\_\\"],
    "P": [" ____  ", "|  _ \\ ", "| |_) |", "|  __/ ", "|_|    "],
    "R": [" ____  ", "|  _ \\ ", "| |_) |", "|  _ < ", "|_| \\_\\"],
    "I": [" ___ ", "|_ _|", " | | ", " | | ", "|___|"],
    "N": [" _   _ ", "| \\ | |", "|  \\| |", "| |\\  |", "|_| \\_|"],
    "C": ["  ____ ", " / ___|", "| |    ", "| |___ ", " \\____|"],
}


# ---------------------------------------------------------------------------------------------
# Basics
# ---------------------------------------------------------------------------------------------

def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgba(h, a=1.0):
    return rgb(h) + (int(round(255 * a)),)


def lerp(a, b, t):
    return a + (b - a) * t


def lerp_col(c1, c2, t):
    return tuple(int(round(lerp(x, y, t))) for x, y in zip(c1, c2))


def lerp_hue(c1, c2, t):
    """Colour blend through hue (shortest way round), so mid-morph colours stay vivid, not muddy."""
    h1, l1, s1 = colorsys.rgb_to_hls(*(v / 255 for v in c1))
    h2, l2, s2 = colorsys.rgb_to_hls(*(v / 255 for v in c2))
    dh = ((h2 - h1 + 0.5) % 1.0) - 0.5
    r, g, b = colorsys.hls_to_rgb((h1 + dh * t) % 1.0, lerp(l1, l2, t), lerp(s1, s2, t))
    return tuple(int(round(v * 255)) for v in (r, g, b))


def clamp(t):
    return max(0.0, min(1.0, t))


def ease(t):
    t = clamp(t)
    return t * t * t * (t * (6 * t - 15) + 10)       # smootherstep


def spring(t):
    """0 -> 1 with an expressive overshoot; exactly 1 from t >= 1.6."""
    if t <= 0:
        return 0.0
    if t >= 1.6:
        return 1.0
    return 1 - math.exp(-5.2 * t) * math.cos(8.5 * t)


def radius_k(kind, t):
    """Radius multiplier of an expressive shape at polar angle t."""
    if kind == "circle":
        return 1.0
    if kind == "cookie":                               # 9 scallops
        return 1 + 0.08 * math.cos(9 * t)
    if kind == "flower":                               # 8 soft petals
        return 0.84 + 0.16 * math.cos(8 * t)
    if kind == "squircle":                             # |x|^4 + |y|^4 = 1
        c, s = math.cos(t), math.sin(t)
        return 1 / ((abs(c) ** 4 + abs(s) ** 4) ** 0.25)
    raise ValueError(kind)


def shape_pts(kind, cx, cy, r, rot=MARK_ROT, n=360, morph_to=None, f=0.0):
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        k = radius_k(kind, t)
        if morph_to:
            k = lerp(k, radius_k(morph_to, t), f)
        a = t + rot
        pts.append((cx + r * k * math.cos(a), cy + r * k * math.sin(a)))
    return pts


def pill_pts(cx, cy, length, thick, angle, n=90):
    """Stadium (M3 pill) of total `length` and `thick`ness, rotated by `angle`."""
    r = thick / 2
    half = max(0.0, length / 2 - r)
    pts = []
    for side, base in ((1, -math.pi / 2), (-1, math.pi / 2)):
        for i in range(n + 1):
            t = base + math.pi * i / n
            pts.append((side * half + r * math.cos(t), r * math.sin(t)))
    ca, sa = math.cos(angle), math.sin(angle)
    return [(cx + x * ca - y * sa, cy + x * sa + y * ca) for x, y in pts]


def circle_pts(cx, cy, r, n=360):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def fill_polys(img, polys, colour, opacity=1.0):
    """Anti-aliased fill on an RGBA image. polys: [(points, 255 or 0), ...] drawn in order into one mask
    (0 cuts a hole). Rendered supersampled within the bounding box only, so 4K canvases stay cheap."""
    W, H = img.size
    xs = [p[0] for pts, _v in polys for p in pts]
    ys = [p[1] for pts, _v in polys for p in pts]
    x0, y0 = max(0, int(math.floor(min(xs))) - 1), max(0, int(math.floor(min(ys))) - 1)
    x1, y1 = min(W, int(math.ceil(max(xs))) + 1), min(H, int(math.ceil(max(ys))) + 1)
    if x1 <= x0 or y1 <= y0:
        return
    w, h = x1 - x0, y1 - y0
    ss = max(2, min(4, 6000 // max(w, h)))
    m = Image.new("L", (w * ss, h * ss), 0)
    d = ImageDraw.Draw(m)
    for pts, v in polys:
        d.polygon([((x - x0) * ss, (y - y0) * ss) for x, y in pts], fill=v)
    m = m.resize((w, h), Image.BOX)
    a = colour[3] / 255 if len(colour) == 4 else 1.0
    a *= opacity
    if a < 1.0:
        m = m.point(lambda v: int(round(v * a)))
    layer = Image.new("RGBA", (w, h), tuple(colour[:3]) + (0,))
    layer.putalpha(m)
    img.alpha_composite(layer, (x0, y0))


def vgradient(size, stops):
    """Vertical multi-stop gradient. stops: [(pos 0..1, (r,g,b)), ...]."""
    W, H = size
    col = Image.new("RGB", (1, H))
    px = col.load()
    for y in range(H):
        p = y / max(1, H - 1)
        for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
            if p0 <= p <= p1:
                px[0, y] = lerp_col(c0, c1, (p - p0) / max(1e-9, p1 - p0))
                break
    return col.resize((W, H), Image.NEAREST).convert("RGBA")


def aurora(size, blobs, base=(0, 0, 0)):
    """Soft colour blooms (screen-blended, blurred), rendered small and scaled up."""
    W, H = size
    s = 8
    w, h = max(16, W // s), max(16, H // s)
    img = Image.new("RGB", (w, h), base)
    for col, cx, cy, rx, ry, strength in blobs:
        layer = Image.new("RGB", (w, h), (0, 0, 0))
        ImageDraw.Draw(layer).ellipse([(cx - rx) * w, (cy - ry) * h, (cx + rx) * w, (cy + ry) * h],
                                      fill=tuple(int(c * strength) for c in col))
        img = ImageChops.screen(img, layer.filter(ImageFilter.GaussianBlur(min(w, h) * 0.12)))
    return img.resize((W, H), Image.BICUBIC).convert("RGBA")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Fonts:
    def __init__(self, inter_dir, any_font=False):
        self.paths = {}
        for name, digest in INTER_SOURCES.items():
            p = os.path.join(inter_dir, name)
            if not os.path.isfile(p):
                sys.exit(f"make_branding: {p} not found (install the fonts-inter package or pass --inter DIR)")
            got = sha256_file(p)
            if got != digest:
                msg = f"make_branding: {p} has SHA-256 {got}, expected {digest} (fonts-inter 4.0+ds-1)"
                if not any_font:
                    sys.exit(msg + "; pass --any-font to use it anyway (output bytes will differ)")
                print("warning: " + msg, file=sys.stderr)
            self.paths[name] = p
        self._cache = {}

    def get(self, weight, size):
        key = (weight, size)
        if key not in self._cache:
            path = self.paths["Inter-SemiBold.otf" if weight == "semibold" else "Inter-Regular.otf"]
            self._cache[key] = ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.BASIC)
        return self._cache[key]


def text_w(font, text, tracking=0):
    if not text:
        return 0
    if tracking:
        return sum(font.getlength(ch) for ch in text) + tracking * (len(text) - 1)
    return font.getlength(text)


def draw_text(img, xy, text, font, colour, anchor="ls", tracking=0, opacity=1.0):
    """Text onto an RGBA image (optionally letter-spaced); anchor as in Pillow (x: l/m, y: s=baseline)."""
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x, y = xy
    if anchor[0] == "m":
        x -= text_w(font, text, tracking) / 2
    a = int(round((colour[3] if len(colour) == 4 else 255) * opacity))
    fill = tuple(colour[:3]) + (a,)
    if tracking:
        for ch in text:
            d.text((x, y), ch, font=font, fill=fill, anchor="l" + anchor[1])
            x += font.getlength(ch) + tracking
    else:
        d.text((x, y), text, font=font, fill=fill, anchor="l" + anchor[1])
    img.alpha_composite(layer)


def mark_shapes(cx, cy, box, scales=(1, 1, 1, 1), turn=0.0, squeeze=1.0, morph=0.0):
    """The four mark shapes as (points, colour) around (cx, cy), fitted in a square of side `box`.

    turn: cluster rotation in quarter turns (0..1, clockwise); morph: 0..1, each shape becomes the shape
    (and colour) of the slot it moves to, so turn = morph = 1 draws exactly the resting mark again."""
    cell, r = box * 0.26 * squeeze, box * 0.22
    slots = [(-1, -1), (1, -1), (-1, 1), (1, 1)]
    # clockwise neighbour of each slot: TL->TR, TR->BR, BL->TL, BR->BL
    nxt = {0: 1, 1: 3, 2: 0, 3: 2}
    th = turn * math.pi / 2
    out = []
    for i, ((kind, col), (dx, dy)) in enumerate(zip(MARK, slots)):
        s = scales[i]
        if s <= 0.001:
            continue
        x = dx * math.cos(th) - dy * math.sin(th)
        y = dx * math.sin(th) + dy * math.cos(th)
        to_kind, to_col = MARK[nxt[i]]
        colour = rgb(col) if morph <= 0 else rgb(to_col) if morph >= 1 else lerp_hue(rgb(col), rgb(to_col), morph)
        pts = shape_pts(kind, cx + x * cell, cy + y * cell, r * s, MARK_ROT,
                        morph_to=to_kind if morph > 0 else None, f=morph)
        out.append((pts, colour))
    return out


def draw_mark(img, cx, cy, box, opacity=1.0, **kw):
    for pts, col in mark_shapes(cx, cy, box, **kw):
        fill_polys(img, [(pts, 255)], col + (255,), opacity)


def mark_image(px):
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    draw_mark(img, px / 2, px / 2, px * 0.98)
    return img


def save_png(img, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path, format="PNG", optimize=False, compress_level=9)


# ---------------------------------------------------------------------------------------------
# Wallpapers
# ---------------------------------------------------------------------------------------------
# Scene units: x in screen widths, y and sizes in screen heights (so 16:9 at every resolution).
WALLPAPERS = {
    # name: (background, [elements])
    "experience-night": (
        ("v", [(0, "#0B1240"), (1, "#03061A")]),
        [
            ("shape", "cookie", 0.86, 0.18, 0.46, 0.25, "#293CA0", 1),
            ("shape", "squircle", 0.10, 0.88, 0.34, 0.35, "#5A2D90", 1),
            ("shape", "circle", 0.36, 1.02, 0.20, 0.0, "#005048", 1),
            ("shape", "flower", 0.70, 0.86, 0.15, 0.4, "#7444AA", 1),
            ("pill", 0.20, 0.20, 0.34, 0.11, -0.55, "#BAC3FF", 1),
            ("shape", "circle", 0.585, 0.40, 0.045, 0.0, "#DDB8FF", 1),
            ("shape", "cookie", 0.95, 0.70, 0.08, 0.1, "#53DBC9", 1),
        ],
    ),
    "experience-paper": (
        ("v", [(0, "#FBF8FF"), (1, "#F0EFFF")]),
        [
            ("shape", "cookie", 0.12, 0.16, 0.30, 0.1, "#E8DEFF", 1),
            ("shape", "circle", 0.80, 1.08, 0.52, 0.0, "#DEE0FF", 1),
            ("shape", "circle", 0.80, 1.10, 0.34, 0.0, "#BAC3FF", 1),
            ("shape", "squircle", 0.92, 0.18, 0.13, 0.3, "#FFDAD3", 1),
            ("pill", 0.36, 0.78, 0.28, 0.10, -0.45, "#74F8E5", 1),
            ("shape", "flower", 0.55, 0.24, 0.07, 0.2, "#F0DBFF", 1),
        ],
    ),
    "experience-aurora": (
        ("aurora", "#05070D", [
            ((70, 110, 255), 0.30, 0.30, 0.34, 0.44, 0.85),
            ((176, 92, 255), 0.66, 0.36, 0.30, 0.46, 0.80),
            ((40, 214, 200), 0.42, 0.78, 0.30, 0.34, 0.60),
            ((255, 110, 170), 0.80, 0.80, 0.22, 0.30, 0.55),
        ]),
        [
            ("glass", 0.70, 0.30, 0.21),
            ("glass", 0.24, 0.66, 0.14),
            ("glass", 0.50, 0.80, 0.085),
        ],
    ),
    "experience-dawn": (
        ("v", [(0, "#E9E4FF"), (0.55, "#F3DDF6"), (1, "#FFE3D6")]),
        [
            ("shape", "squircle", 0.16, 0.28, 0.22, 0.25, "#DDB8FF", 0.55),
            ("shape", "cookie", 0.84, 0.74, 0.28, 0.0, "#BAC3FF", 0.55),
            ("glass", 0.62, 0.30, 0.16),
            ("glass", 0.34, 0.72, 0.11),
        ],
    ),
    "experience-dusk": (
        ("v", [(0, "#16171D"), (1, "#0C0D12")]),
        [
            ("shape", "squircle", 0.04, 0.10, 0.40, 0.3, "#3B2470", 1),
            ("shape", "cookie", 0.78, 0.60, 0.40, 0.15, "#0A2470", 1),
            ("pill", 0.30, 0.86, 0.46, 0.15, 0.62, "#004D45", 1),
            ("shape", "flower", 0.56, 0.96, 0.13, 0.0, "#8E2F1E", 1),
            ("shape", "circle", 0.47, 0.24, 0.05, 0.0, "#BAC3FF", 1),
        ],
    ),
    "experience-mark": (
        ("v", [(0, "#0A0E1F"), (1, "#05070D")]),
        [
            ("aurora_patch", [
                ((70, 110, 255), 0.70, 0.46, 0.22, 0.38, 0.55),
                ((176, 92, 255), 0.82, 0.60, 0.18, 0.30, 0.45),
                ((40, 214, 200), 0.62, 0.66, 0.16, 0.26, 0.35),
            ]),
            ("mark", 0.72, 0.50, 0.40),
        ],
    ),
}
WALLPAPER_SIZES = [(1920, 1080), (3840, 2160)]


def glass_circle(img, cx, cy, r):
    """A clear glass disc: faint white body, bright thin rim, soft specular arc top-left."""
    W, H = img.size
    fill_polys(img, [(circle_pts(cx, cy, r), 255)], (255, 255, 255, 255), 0.14)
    rim = max(1.5, r * 0.012)
    fill_polys(img, [(circle_pts(cx, cy, r), 255), (circle_pts(cx, cy, r - rim), 0)], (255, 255, 255, 255), 0.55)
    # specular arc: a thin crescent hugging the top-left rim
    off = r * 0.06
    fill_polys(img, [(circle_pts(cx, cy, r - rim * 1.5), 255),
                     (circle_pts(cx + off, cy + off, r - rim * 1.5), 0)], (255, 255, 255, 255), 0.45)


def render_wallpaper(name, size):
    bg, elements = WALLPAPERS[name]
    W, H = size
    if bg[0] == "v":
        img = vgradient(size, [(p, rgb(c)) for p, c in bg[1]])
    else:
        img = aurora(size, bg[2], base=rgb(bg[1]))
    for el in elements:
        kind = el[0]
        if kind == "shape":
            _k, shape, x, y, r, rot, col, op = el
            fill_polys(img, [(shape_pts(shape, x * W, y * H, r * H, rot, n=720), 255)], rgb(col) + (255,), op)
        elif kind == "pill":
            _k, x, y, length, thick, ang, col, op = el
            fill_polys(img, [(pill_pts(x * W, y * H, length * H, thick * H, ang), 255)], rgb(col) + (255,), op)
        elif kind == "glass":
            _k, x, y, r = el
            glass_circle(img, x * W, y * H, r * H)
        elif kind == "aurora_patch":
            img = ImageChops.screen(img, aurora(size, el[1]))
        elif kind == "mark":
            _k, x, y, box = el
            draw_mark(img, x * W, y * H, box * H)
    return img.convert("RGB")


# ---------------------------------------------------------------------------------------------
# GRUB theme
# ---------------------------------------------------------------------------------------------
MENU = dict(left="20%", width="60%", top="22%", height="60%")
# GRUB draws the selection box around an item, its n/s border pieces outside the item: the box is
# item_height + 2 * SELECT_CORNER tall and must fit in the item pitch (item_height + item_spacing), or it
# covers the next entry (seen in GRUB 2.06 under OVMF with 30 + 2 * 10 > 30 + 8).
ITEM_HEIGHT, ITEM_SPACING, SELECT_CORNER = 30, 14, 6
assert 2 * SELECT_CORNER <= ITEM_SPACING
# GRUB 2.06 never draws a progress bar lower than 28 px (its minimal size), whatever theme.txt says, so the
# bar is declared 28 px tall and its images carry a slim stripe in the middle of transparent rows.
PROGRESS_H, PROGRESS_STRIPE = 28, 4
THEME_TXT = f"""# {PRODUCT} {VERSION} GRUB theme (generated by scripts/desktopos/make_branding.py).
# Designed for 1024x768, the mode android.cfg's load_theme sets. Fonts are the two the ISO ships in
# /boot/grub/fonts and load_theme loads (dejavu_14.pf2, terminus-14.pf2).

title-text: ""
desktop-image: "background.png"
desktop-color: "{BG}"
terminal-font: "{GRUB_TERM_FONT}"
terminal-box: "terminal_box_*.png"
terminal-left: "8%"
terminal-top: "12%"
terminal-width: "84%"
terminal-height: "76%"
terminal-border: "0"

+ boot_menu {{
\tleft = {MENU['left']}
\twidth = {MENU['width']}
\ttop = {MENU['top']}
\theight = {MENU['height']}
\tmenu_pixmap_style = "menu_*.png"
\titem_font = "{GRUB_FONT}"
\tselected_item_font = "{GRUB_FONT}"
\titem_color = "{ITEM}"
\tselected_item_color = "#FFFFFF"
\tselected_item_pixmap_style = "select_*.png"
\titem_height = {ITEM_HEIGHT}
\titem_padding = 12
\titem_spacing = {ITEM_SPACING}
\ticon_width = 24
\ticon_height = 24
\titem_icon_space = 14
\tscrollbar = true
\tscrollbar_width = 6
\tscrollbar_frame = "scrollbar_frame_*.png"
\tscrollbar_thumb = "scrollbar_thumb_*.png"
}}

+ progress_bar {{
\tid = "__timeout__"
\tleft = 35%
\twidth = 30%
\ttop = 90%
\theight = {PROGRESS_H}
\tshow_text = false
\tbar_style = "progress_bar_*.png"
\thighlight_style = "progress_highlight_*.png"
}}

+ label {{
\tid = "__timeout__"
\tleft = 0
\twidth = 100%
\ttop = 85%
\theight = 22
\talign = "center"
\tfont = "{GRUB_FONT}"
\tcolor = "{MUTED}"
\ttext = "Starting in %d s"
}}

+ label {{
\tleft = 0
\twidth = 100%
\ttop = 94%
\theight = 22
\talign = "center"
\tfont = "{GRUB_FONT}"
\tcolor = "#6E7690"
\ttext = "Up/Down: choose    Enter: start    e: edit entry    c: command line"
}}
"""


def nine_slice(out_dir, prefix, corner, radius, fill, border=None, pieces="all"):
    """Write prefix_{nw,n,ne,w,c,e,sw,s,se}.png cut from one rounded rectangle. corner = border size."""
    mid = 8
    side = 2 * corner + mid
    img = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    polys = [(rounded_rect_pts(0, 0, side, side, radius), 255)]
    fill_polys(img, polys, fill)
    if border:
        inner = rounded_rect_pts(1, 1, side - 1, side - 1, max(0, radius - 1))
        fill_polys(img, [(polys[0][0], 255), (inner, 0)], border)
    c0, c1 = corner, corner + mid
    boxes = {
        "nw": (0, 0, c0, c0), "n": (c0, 0, c1, c0), "ne": (c1, 0, side, c0),
        "w": (0, c0, c0, c1), "c": (c0, c0, c1, c1), "e": (c1, c0, side, c1),
        "sw": (0, c1, c0, side), "s": (c0, c1, c1, side), "se": (c1, c1, side, side),
    }
    for k, box in boxes.items():
        if pieces != "all" and k not in pieces:
            continue
        crop = img.crop(box)
        if k in ("n", "s"):
            crop = crop.crop((mid // 2, 0, mid // 2 + 1, crop.height))
        elif k in ("w", "e"):
            crop = crop.crop((0, mid // 2, crop.width, mid // 2 + 1))
        elif k == "c":
            crop = crop.crop((mid // 2, mid // 2, mid // 2 + 1, mid // 2 + 1))
        save_png(crop, os.path.join(out_dir, f"{prefix}_{k}.png"))


def bar_pieces(out_dir, prefix, fill, pieces, end=3):
    """prefix_{w,c,e}.png, PROGRESS_H px tall: a PROGRESS_STRIPE px stripe in the middle (w/e: its rounded
    ends, end px wide; c: one stretchable column), transparent above and below."""
    top = (PROGRESS_H - PROGRESS_STRIPE) // 2
    full = Image.new("RGBA", (2 * end + 1, PROGRESS_H), (0, 0, 0, 0))
    r = PROGRESS_STRIPE / 2
    fill_polys(full, [(rounded_rect_pts(0, top, 2 * end + 1, top + PROGRESS_STRIPE, r), 255)], fill)
    boxes = {"w": (0, 0, end, PROGRESS_H), "c": (end, 0, end + 1, PROGRESS_H), "e": (end + 1, 0, 2 * end + 1, PROGRESS_H)}
    for k in pieces:
        img = full.crop(boxes[k])
        if k == "c" and len(pieces) == 1:      # a track without ends: square stripe
            img = Image.new("RGBA", (1, PROGRESS_H), (0, 0, 0, 0))
            img.paste(Image.new("RGBA", (1, PROGRESS_STRIPE), fill), (0, top))
        save_png(img, os.path.join(out_dir, f"{prefix}_{k}.png"))


def rounded_rect_pts(x0, y0, x1, y1, r, n=24):
    r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def header(img, fonts, cx, y_mid, scale=1.0):
    """Mark + 'Experience Desktop OS' wordmark, centred on cx; y_mid is the mark's centre."""
    big = fonts.get("semibold", int(round(32 * scale)))
    mark_px = 54 * scale
    gap = 16 * scale
    w = mark_px + gap + text_w(big, PRODUCT)
    x = cx - w / 2
    draw_mark(img, x + mark_px / 2, y_mid, mark_px)
    # optical centre of the cap height on the mark's centre
    draw_text(img, (x + mark_px + gap, y_mid + 11.5 * scale), PRODUCT, big, rgb(TEXT) + (255,))


def grub_background(fonts):
    W, H = GRUB_W, GRUB_H
    img = vgradient((W, H), [(0, rgb("#0B0F22")), (1, rgb(BG))])
    glow = aurora((W, H), [
        ((70, 110, 255), 0.10, 0.04, 0.28, 0.30, 0.42),
        ((176, 92, 255), 0.92, 0.10, 0.24, 0.28, 0.36),
        ((40, 214, 200), 0.06, 1.00, 0.24, 0.24, 0.28),
        ((255, 110, 170), 0.96, 0.98, 0.20, 0.22, 0.24),
    ])
    img = ImageChops.screen(img, glow)
    header(img, fonts, W / 2, 88)
    sub = fonts.get("regular", 15)
    draw_text(img, (W / 2, 140), f"{VERSION}  \u00b7  {ANDROID} for PCs", sub, rgb(MUTED) + (255,), anchor="ms")
    return img.convert("RGB")


def write_grub_theme(out, fonts):
    d = os.path.join(out, "grub", "theme")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "theme.txt"), "w", encoding="ascii", newline="\n") as f:
        f.write(THEME_TXT)
    save_png(grub_background(fonts), os.path.join(d, "background.png"))
    nine_slice(d, "menu", 22, 22, rgba(SURFACE, 0.86), border=rgba("#FFFFFF", 0.10))
    nine_slice(d, "select", SELECT_CORNER, SELECT_CORNER, rgba(ACCENT))
    nine_slice(d, "terminal_box", 12, 12, rgba("#0B0E18", 0.95), border=rgba("#FFFFFF", 0.10))
    # scrollbar: faint track, lavender thumb (rounded ends: n/s caps, 1px stretchable centre)
    nine_slice(d, "scrollbar_frame", 3, 3, rgba("#FFFFFF", 0.07), pieces=("n", "c", "s"))
    nine_slice(d, "scrollbar_thumb", 3, 3, rgba(LAVENDER, 0.70), pieces=("n", "c", "s"))
    # progress: a slim track and a lavender fill with rounded ends, centred in GRUB's 28 px bar
    bar_pieces(d, "progress_bar", rgba("#FFFFFF", 0.10), ("c",))
    bar_pieces(d, "progress_highlight", rgba(LAVENDER), ("w", "c", "e"))
    # entry icons: GRUB shows icons/<first class with an icon>.png. android.cfg's OS entries use
    # --class android-x86 (the mark); submenus, reboot, power off, firmware setup and other systems
    # (--class os) get line glyphs. No icon for other vendors' classes.
    save_png(mark_image(24), os.path.join(d, "icons", "android-x86.png"))
    for cls in GLYPH_CLASSES:
        save_png(glyph_icon(cls, 24), os.path.join(d, "icons", f"{cls}.png"))


GLYPH_CLASSES = ("forward", "reboot", "shutdown", "setup", "os")


def glyph_icon(cls, px, colour=ITEM):
    """Simple line glyphs (generic symbols): chevron, circular arrow, power symbol, sliders, monitor."""
    ss = 8
    s = px * ss
    img = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(img)
    lw = int(s * 0.10)
    c = s / 2
    if cls == "forward":
        d.line([(s * 0.38, s * 0.22), (s * 0.66, s * 0.5), (s * 0.38, s * 0.78)], fill=255, width=lw, joint="curve")
    elif cls == "reboot":
        r = s * 0.32
        d.arc([c - r, c - r, c + r, c + r], -60, 250, fill=255, width=lw)
        a = math.radians(-60)
        tip = (c + r * math.cos(a), c + r * math.sin(a))
        h = s * 0.17
        d.polygon([(tip[0] - h * 0.9, tip[1] - h * 0.55), (tip[0] + h * 0.35, tip[1] - h * 0.95),
                   (tip[0] + h * 0.25, tip[1] + h * 0.55)], fill=255)
    elif cls == "shutdown":
        r = s * 0.32
        d.arc([c - r, c - r + s * 0.04, c + r, c + r + s * 0.04], -55, 235, fill=255, width=lw)
        d.line([(c, s * 0.12), (c, s * 0.5)], fill=255, width=lw)
    elif cls == "setup":
        for y, kx in ((0.32, 0.62), (0.68, 0.38)):
            d.line([(s * 0.16, s * y), (s * 0.84, s * y)], fill=255, width=int(lw * 0.8))
            k = s * 0.11
            d.ellipse([s * kx - k, s * y - k, s * kx + k, s * y + k], fill=255)
    elif cls == "os":                       # another system on this PC: a plain monitor outline
        w = int(lw * 0.8)
        d.rounded_rectangle([s * 0.14, s * 0.20, s * 0.86, s * 0.68], radius=s * 0.07, outline=255, width=w)
        d.line([(s * 0.5, s * 0.68), (s * 0.5, s * 0.80)], fill=255, width=w)
        d.line([(s * 0.32, s * 0.82), (s * 0.68, s * 0.82)], fill=255, width=w)
    else:
        raise ValueError(cls)
    m = img.resize((px, px), Image.BOX)
    out = Image.new("RGBA", (px, px), rgb(colour) + (0,))
    out.putalpha(m)
    return out


# --- theme.txt parsing (used by the preview and the tests) ---------------------------------

def parse_theme(text):
    """Minimal GRUB gfxmenu theme parser: returns (globals, [(type, props), ...])."""
    glob, comps, cur = {}, [], None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("+"):
            name = line[1:].strip().rstrip("{").strip()
            cur = (name, {})
            comps.append(cur)
            continue
        if line == "}":
            cur = None
            continue
        if cur is not None:
            k, _, v = line.partition("=")
            cur[1][k.strip()] = v.strip().strip('"')
        else:
            k, _, v = line.partition(":")
            glob[k.strip()] = v.strip().strip('"')
    return glob, comps


def theme_files(text):
    """Every image file name/pattern theme.txt references (pixmap styles end in _*.png)."""
    glob, comps = parse_theme(text)
    refs = []
    for k in ("desktop-image", "terminal-box"):
        if glob.get(k):
            refs.append(glob[k])
    for _t, props in comps:
        for k in ("menu_pixmap_style", "selected_item_pixmap_style", "scrollbar_frame", "scrollbar_thumb",
                  "bar_style", "highlight_style", "file"):
            if props.get(k):
                refs.append(props[k])
    return refs


def theme_fonts(text):
    glob, comps = parse_theme(text)
    fonts = {v for k, v in glob.items() if k.endswith("-font")}
    for _t, props in comps:
        fonts |= {v for k, v in props.items() if k.endswith("font")}
    return fonts


def pos(expr, total):
    """GRUB position: '20%', '50%-240', '12'."""
    val, num, sign = 0.0, "", 1
    for ch in expr.replace(" ", "") + "+":
        if ch in "+-":
            if num:
                val += sign * (float(num[:-1]) * total / 100 if num.endswith("%") else float(num))
            num, sign = "", (1 if ch == "+" else -1)
        else:
            num += ch
    return int(round(val))


def draw_box(canvas, theme_dir, pattern, x, y, w, h):
    """Draw a GRUB styled box with its content area at (x, y, w, h); borders sit outside it."""
    def load(k):
        p = os.path.join(theme_dir, pattern.replace("*", k))
        return Image.open(p).convert("RGBA") if os.path.exists(p) else None
    pcs = {k: load(k) for k in ("nw", "n", "ne", "w", "c", "e", "sw", "s", "se")}
    lw = pcs["w"].width if pcs["w"] else 0
    rw = pcs["e"].width if pcs["e"] else 0
    th = pcs["n"].height if pcs["n"] else 0
    bh = pcs["s"].height if pcs["s"] else 0

    def put(im, px, py, pw, ph):
        if im is not None and pw > 0 and ph > 0:
            canvas.alpha_composite(im.resize((pw, ph), Image.NEAREST), (px, py))
    put(pcs["nw"], x - lw, y - th, lw, th)
    put(pcs["n"], x, y - th, w, th)
    put(pcs["ne"], x + w, y - th, rw, th)
    put(pcs["w"], x - lw, y, lw, h)
    put(pcs["c"], x, y, w, h)
    put(pcs["e"], x + w, y, rw, h)
    put(pcs["sw"], x - lw, y + h, lw, bh)
    put(pcs["s"], x, y + h, w, bh)
    put(pcs["se"], x + w, y + h, rw, bh)
    return lw, th, rw, bh


def preview_font(size, mono=False):
    p = PREVIEW_FONTS[1 if mono else 0]
    return ImageFont.truetype(p, size, layout_engine=ImageFont.Layout.BASIC) if os.path.exists(p) \
        else ImageFont.load_default(size)


# (title, class) like desktop-os/boot/android.cfg; preview only.
GRUB_SAMPLE_ENTRIES = [
    (f"{PRODUCT} {VERSION} (Live)", "android-x86"),
    (f"{PRODUCT} {VERSION} (Live) - tablet layout without PC mode", "android-x86"),
    (f"{PRODUCT} {VERSION} (Live) - FFmpeg codecs", "android-x86"),
    (f"{PRODUCT} {VERSION} - Install to hard disk", "android-x86"),
    ("Virtual machine options -> ", "forward"),
    ("Debugging -> ", "forward"),
    ("Advanced options -> ", "forward"),
    ("Experience Desktop OS (installed) at hd0,gpt1 ->", "os"),
]


def render_grub_preview(theme_dir, entries=GRUB_SAMPLE_ENTRIES, selected=0, progress=0.6):
    """Approximate rendering of theme.txt (GRUB draws the same boxes; text uses DejaVu Sans here too)."""
    with open(os.path.join(theme_dir, "theme.txt"), encoding="ascii") as f:
        glob, comps = parse_theme(f.read())
    W, H = GRUB_W, GRUB_H
    canvas = Image.open(os.path.join(theme_dir, glob["desktop-image"])).convert("RGBA").resize((W, H))
    font = preview_font(14)
    for typ, p in comps:
        x, y = pos(p.get("left", "0"), W), pos(p.get("top", "0"), H)
        w, h = pos(p.get("width", "0"), W), pos(p.get("height", "0"), H)
        if typ == "boot_menu":
            # GRUB: the menu box fills the component; items sit inside its border + item_padding.
            probe = Image.new("RGBA", (1, 1))
            lw, th, rw, bh = draw_box(probe, theme_dir, p["menu_pixmap_style"], 0, 0, 0, 0)
            draw_box(canvas, theme_dir, p["menu_pixmap_style"], x + lw, y + th, w - lw - rw, h - th - bh)
            pad, ih, sp = int(p["item_padding"]), int(p["item_height"]), int(p["item_spacing"])
            iw, ispace = int(p["icon_width"]), int(p["item_icon_space"])
            iy = y + th + pad
            for i, (label, cls) in enumerate(entries):
                if iy + ih > y + h - bh - pad:
                    break
                ix, iwid = x + lw + pad, w - lw - rw - 2 * pad - int(p["scrollbar_width"]) - 4
                sel = i == selected
                if sel:
                    draw_box(canvas, theme_dir, p["selected_item_pixmap_style"], ix, iy, iwid, ih)
                icon_path = os.path.join(theme_dir, "icons", cls + ".png")
                if os.path.exists(icon_path):
                    with Image.open(icon_path) as icon:
                        canvas.alpha_composite(icon.convert("RGBA").resize((iw, int(p["icon_height"]))),
                                               (ix, iy + (ih - int(p["icon_height"])) // 2))
                ImageDraw.Draw(canvas).text((ix + iw + ispace, iy + ih / 2), label, font=font, anchor="lm",
                                            fill=rgb(p["selected_item_color"] if sel else p["item_color"]))
                iy += ih + sp
        elif typ == "progress_bar":
            draw_box(canvas, theme_dir, p["bar_style"], x, y, w, h)
            draw_box(canvas, theme_dir, p["highlight_style"], x + 3, y, int(w * progress) - 6, h)
        elif typ == "label":
            text = p.get("text", "").replace("%d", "18")
            f = preview_font(14)
            ax = x + w / 2 if p.get("align") == "center" else x
            ImageDraw.Draw(canvas).text((ax, y + h / 2), text, font=f, anchor="mm" if p.get("align") == "center"
                                        else "lm", fill=rgb(p.get("color", "#FFFFFF")))
    return canvas.convert("RGB")


# ---------------------------------------------------------------------------------------------
# BIOS (isolinux vesamenu) backgrounds
# ---------------------------------------------------------------------------------------------
ISOLINUX_COLORS = f"""# Optional vesamenu colours for the {PRODUCT} background (#AARRGGBB). Generated by make_branding.py.
menu color screen 0 #00000000 #00000000 none
menu color border 0 #00000000 #00000000 none
menu color title 0 #fff4f6fb #00000000 none
menu color unsel 0 #ffc9cee0 #00000000 none
menu color sel 0 #ffffffff #ff4f63d6 none
menu color hotkey 0 #ffbac3ff #00000000 none
menu color hotsel 0 #ffffffff #ff4f63d6 none
menu color disabled 0 #ff6e7690 #00000000 none
menu color scrollbar 0 #ff4f63d6 #00000000 none
menu color tabmsg 0 #ff8e96ad #00000000 none
menu color cmdmark 0 #ffbac3ff #00000000 none
menu color cmdline 0 #fff4f6fb #00000000 none
menu color pwdborder 0 #ff4f63d6 #00000000 none
menu color pwdheader 0 #fff4f6fb #00000000 none
menu color pwdentry 0 #fff4f6fb #00000000 none
menu color timeout_msg 0 #ff8e96ad #00000000 none
menu color timeout 0 #ffbac3ff #00000000 none
menu color help 0 #ffc9cee0 #00000000 none
menu color msg07 0 #ffc9cee0 #00000000 none
"""


def isolinux_background(fonts, size):
    """vesamenu draws its menu in the upper ~2/3 (80x30 text cells at 640x480); keep that area calm and
    put the wordmark in the bottom band."""
    W, H = size
    s = W / 640
    img = vgradient(size, [(0, rgb("#0A0E1F")), (1, rgb(BG))])
    glow = aurora(size, [
        ((70, 110, 255), 0.04, 1.02, 0.26, 0.24, 0.50),
        ((176, 92, 255), 0.96, 1.00, 0.24, 0.22, 0.45),
        ((40, 214, 200), 0.50, 1.12, 0.30, 0.14, 0.30),
    ])
    img = ImageChops.screen(img, glow)
    big = fonts.get("semibold", int(round(20 * s)))
    mark_px = 30 * s
    gap = 10 * s
    w = mark_px + gap + text_w(big, PRODUCT)
    x0 = W / 2 - w / 2
    y_mid = H - 34 * s
    draw_mark(img, x0 + mark_px / 2, y_mid, mark_px)
    draw_text(img, (x0 + mark_px + gap, y_mid + 7.2 * s), PRODUCT, big, rgb(TEXT) + (255,))
    return img.convert("RGB")


def render_isolinux_preview(bg_path):
    """Rough vesamenu look: 8x16 cells, menu box at columns 10..70 (defaults: width 80, margin 10)."""
    img = Image.open(bg_path).convert("RGBA")
    d = ImageDraw.Draw(img)
    f = preview_font(14, mono=True)
    d.text((320, 24), f"{PRODUCT} {VERSION} Live & Installation", font=f, anchor="mm", fill=rgb(TEXT))
    rows = ["Live - Run Experience Desktop OS without installation", "PC-Mode (Intel)", "PC-Mode (Intel) w/ FFMPEG",
            "Installation - Install Experience Desktop OS to harddisk", "", "VM and other options...",
            "Debugging options...", "Advanced options..."]
    for i, r in enumerate(rows):
        y = 56 + i * 16
        if i == 0:
            d.rectangle([88, y - 1, 552, y + 14], fill=rgb(ACCENT))
        d.text((96, y + 7), r, font=f, anchor="lm", fill=rgb("#FFFFFF" if i == 0 else ITEM))
    d.text((320, 232), "Press [Tab] to edit options", font=f, anchor="mm", fill=rgb(MUTED))
    d.text((320, 256), "Automatic boot in 59 seconds...", font=f, anchor="mm", fill=rgb(MUTED))
    return img.convert("RGB")


# ---------------------------------------------------------------------------------------------
# Boot animation
# ---------------------------------------------------------------------------------------------

def boot_frame(fonts, scales=(1, 1, 1, 1), turn=0.0, morph=0.0, squeeze=1.0, text_a=1.0, text_dy=0.0):
    W, H = BOOT_W, BOOT_H
    img = Image.new("RGBA", (W, H), rgb(BG) + (255,))
    draw_mark(img, W / 2, 182, 168, scales=scales, turn=turn, morph=morph, squeeze=squeeze)
    if text_a > 0.001:
        draw_text(img, (W / 2, 344 + text_dy), "Experience", fonts.get("semibold", 50), rgb(TEXT) + (255,),
                  anchor="ms", opacity=text_a)
        draw_text(img, (W / 2, 386 + text_dy), "DESKTOP OS", fonts.get("regular", 18), rgb(MUTED) + (255,),
                  anchor="ms", tracking=5, opacity=text_a)
    return img.convert("RGB")


def boot_frames(fonts):
    parts = {"part0": [], "part1": [], "part2": []}
    # part0: the shapes spring in one after another, then the wordmark rises in.
    for i in range(N_INTRO):
        scales = tuple(spring((i - 4 * k) / 16) for k in range(4))
        a = ease((i - 16) / 18)
        parts["part0"].append(boot_frame(fonts, scales=scales, text_a=a, text_dy=12 * (1 - a)))
    # part1 (loop): the cluster turns a quarter clockwise while each shape morphs into the shape of the
    # slot it moves to, contracting a little mid-move. The last frame is exactly the resting mark, which
    # desc.txt holds for LOOP_PAUSE frames; the loop is seamless.
    for i in range(N_LOOP):
        u = ease((i + 1) / N_LOOP)
        parts["part1"].append(boot_frame(fonts, turn=u, morph=u, squeeze=1 - 0.16 * math.sin(math.pi * u)))
    # part2 (after boot): shapes shrink away, wordmark fades.
    for i in range(N_OUTRO):
        t = (i + 1) / N_OUTRO
        scales = tuple(1 - ease((t - 0.12 * k) / 0.6) for k in range(4))
        parts["part2"].append(boot_frame(fonts, scales=scales, text_a=1 - ease(t / 0.7)))
    return parts


def desc_txt():
    c = BG.lstrip("#").upper()
    return (f"{BOOT_W} {BOOT_H} {BOOT_FPS}\n"
            f"c 1 0 part0 #{c}\n"
            f"c 0 {LOOP_PAUSE} part1 #{c}\n"
            f"c 1 0 part2 #{c}\n")


def frame_png(img):
    q = img.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    buf = io.BytesIO()
    q.save(buf, format="PNG", optimize=False, compress_level=9)
    return buf.getvalue()


def zip_add(z, name, data):
    zi = zipfile.ZipInfo(name, date_time=ZIP_DATE)
    zi.compress_type = zipfile.ZIP_STORED
    zi.create_system = 3
    zi.external_attr = 0o100644 << 16
    z.writestr(zi, data)


def write_bootanimation(path, parts):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        zip_add(z, "desc.txt", desc_txt().encode("ascii"))
        for part in sorted(parts):
            for i, fr in enumerate(parts[part]):
                zip_add(z, f"{part}/{i:05d}.png", frame_png(fr))
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def contact_sheet(parts, cols=8, thumb=(240, 160)):
    picks = []
    for part in sorted(parts):
        frs = parts[part]
        step = max(1, len(frs) // 8)
        picks += [(f"{part}/{i:05d}", frs[i]) for i in range(0, len(frs), step)][:8]
    rows = (len(picks) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * thumb[0], rows * (thumb[1] + 18)), rgb("#000000"))
    d = ImageDraw.Draw(sheet)
    f = preview_font(11)
    for n, (label, fr) in enumerate(picks):
        x, y = (n % cols) * thumb[0], (n // cols) * (thumb[1] + 18)
        sheet.paste(fr.resize(thumb, Image.LANCZOS), (x, y))
        d.text((x + 4, y + thumb[1] + 3), label, font=f, fill=(150, 150, 160))
    return sheet


# ---------------------------------------------------------------------------------------------
# Text outputs
# ---------------------------------------------------------------------------------------------

def banner_txt():
    rows = ["".join(BANNER_FONT[ch][r] for ch in "EXPERIENCE") for r in range(5)]
    width = max(len(r) for r in rows)
    rows = [r.rstrip() for r in rows]
    lines = rows + [
        "",
        f"D E S K T O P   O S   {VERSION}".center(width).rstrip(),
        "=" * width,
        f"{ANDROID} for PCs - {BASE_CREDIT}".center(width).rstrip(),
        "=" * width,
    ]
    return "\n".join(lines) + "\n"


def info_txt():
    return f"{PRODUCT} {VERSION} x86_64 ({ANDROID}, {BASE_CREDIT})\n"


# ---------------------------------------------------------------------------------------------

def build(out, fonts, preview=None):
    os.makedirs(out, exist_ok=True)
    write_grub_theme(out, fonts)
    iso = os.path.join(out, "isolinux")
    save_png(isolinux_background(fonts, (1024, 768)), os.path.join(iso, "android-x86.png"))
    save_png(isolinux_background(fonts, (640, 480)), os.path.join(iso, "android-x86_480p.png"))
    with open(os.path.join(iso, "menu-colors.cfg"), "w", encoding="ascii", newline="\n") as f:
        f.write(ISOLINUX_COLORS)

    parts = boot_frames(fonts)
    write_bootanimation(os.path.join(out, "media", "bootanimation.zip"), parts)

    walls = {}
    for name in WALLPAPERS:
        for size in WALLPAPER_SIZES:
            img = render_wallpaper(name, size)
            save_png(img, os.path.join(out, "wallpapers", f"{name}-{size[0]}x{size[1]}.png"))
            if size == WALLPAPER_SIZES[0]:
                walls[name] = img

    with open(os.path.join(out, "banner.txt"), "w", encoding="ascii", newline="\n") as f:
        f.write(banner_txt())
    with open(os.path.join(out, "info.txt"), "w", encoding="ascii", newline="\n") as f:
        f.write(info_txt())

    files = []
    for root, _dirs, names in os.walk(out):
        for n in names:
            rel = os.path.relpath(os.path.join(root, n), out).replace(os.sep, "/")
            if rel != "SHA256SUMS":
                files.append(rel)
    with open(os.path.join(out, "SHA256SUMS"), "w", encoding="ascii", newline="\n") as f:
        for rel in sorted(files):
            f.write(f"{sha256_file(os.path.join(out, rel))}  {rel}\n")

    if preview:
        os.makedirs(preview, exist_ok=True)
        render_grub_preview(os.path.join(out, "grub", "theme")).save(os.path.join(preview, "grub-menu-mockup.png"))
        render_isolinux_preview(os.path.join(iso, "android-x86_480p.png")).save(
            os.path.join(preview, "isolinux-menu-mockup.png"))
        contact_sheet(parts).save(os.path.join(preview, "bootanimation-contact-sheet.png"))
        names = list(walls)
        tw, th = 480, 270
        cols = 3
        sheet = Image.new("RGB", (cols * tw + (cols + 1) * 12, ((len(names) + cols - 1) // cols) * (th + 30) + 12),
                          rgb("#202020"))
        d = ImageDraw.Draw(sheet)
        for i, n in enumerate(names):
            x, y = 12 + (i % cols) * (tw + 12), 12 + (i // cols) * (th + 30)
            sheet.paste(walls[n].resize((tw, th), Image.LANCZOS), (x, y))
            d.text((x, y + th + 6), n, font=preview_font(13), fill=(220, 220, 220))
        sheet.save(os.path.join(preview, "wallpapers-overview.png"))
        mid = parts["part1"][-1]
        mid.save(os.path.join(preview, "bootanimation-rest-frame.png"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--inter", default=INTER_DIR, help="directory with Inter-Regular.otf and Inter-SemiBold.otf")
    ap.add_argument("--any-font", action="store_true", help="accept Inter files with another SHA-256")
    ap.add_argument("--preview", help="also write preview PNGs (not shipped) here")
    a = ap.parse_args(argv)
    build(os.path.abspath(a.out), Fonts(a.inter, a.any_font), a.preview)
    print(f"make_branding: wrote {a.out}")


if __name__ == "__main__":
    main()

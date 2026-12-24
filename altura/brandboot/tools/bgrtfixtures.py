"""Synthetic firmware-logo fixtures and a strict PNG reader for the altura-brandglass tests.

Nothing here draws or contains any company's logo: fixtures are plain geometric shapes and the
generic placeholder word "VENDOR". Standard library only (Pillow is optional, used only by
preview.py).
"""
import struct
import zlib


def bmp(width, height, pixel, bpp=24, top_down=False, header=40, alpha_mask=False, declared_size=None,
        palette=None, truncate=None, magic=b"BM", raw_height=None):
    """Build a Windows BMP like the ones firmware puts in the ACPI BGRT table.

    pixel(x, y) -> (r, g, b) or (r, g, b, a); for bpp <= 8 it returns a palette index.
    declared_size=(w, h) writes other sizes into the header than the pixel data has (hostile input).
    """
    dw, dh = declared_size if declared_size else (width, height)
    if raw_height is not None:
        dh = raw_height
    stride = ((width * bpp + 31) // 32) * 4
    rows = []
    for row in range(height):
        y = row if top_down else height - 1 - row
        line = bytearray()
        if bpp == 24:
            for x in range(width):
                r, g, b = pixel(x, y)[:3]
                line += bytes((b, g, r))
        elif bpp == 32:
            for x in range(width):
                p = pixel(x, y)
                a = p[3] if len(p) > 3 else 0
                line += bytes((p[2], p[1], p[0], a))
        elif bpp == 8:
            for x in range(width):
                line.append(pixel(x, y))
        elif bpp == 4:
            for x in range(0, width, 2):
                hi = pixel(x, y)
                lo = pixel(x + 1, y) if x + 1 < width else 0
                line.append((hi << 4) | lo)
        elif bpp == 1:
            for x in range(0, width, 8):
                v = 0
                for i in range(8):
                    if x + i < width and pixel(x + i, y):
                        v |= 0x80 >> i
                line.append(v)
        else:
            raise ValueError(bpp)
        line += b"\0" * (stride - len(line))
        rows.append(bytes(line))
    data = b"".join(rows)
    pal = b""
    if bpp <= 8:
        palette = palette or [(0, 0, 0), (255, 255, 255)]
        for r, g, b in palette:
            pal += bytes((b, g, r, 0))
    if header == 12:
        dib = struct.pack("<IHHHH", 12, dw & 0xFFFF, dh & 0xFFFF, 1, bpp)
        pal = b"".join(pal[i:i + 3] for i in range(0, len(pal), 4))
    else:
        compression = 3 if (bpp == 32 and alpha_mask) else 0
        dib = struct.pack("<IiiHHIIiiII", header, dw, -dh if top_down else dh, 1, bpp, compression, len(data),
                          2835, 2835, len(palette) if bpp <= 8 else 0, 0)
        if header >= 56:
            masks = struct.pack("<IIII", 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000 if alpha_mask else 0)
            dib += masks
        dib += b"\0" * (header - len(dib))
    off = 14 + len(dib) + len(pal)
    out = magic + struct.pack("<IHHI", off + len(data), 0, 0, off) + dib + pal + data
    if truncate is not None:
        out = out[:truncate]
    return out


def read_png(path):
    """Decode a PNG written by altura-brandglass. Checks signature, chunk CRCs, IHDR and filters.

    Returns (width, height, channels, list_of_row_bytes)."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("bad signature")
    pos, idat, ihdr, seen_end = 8, b"", None, False
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        ctype = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        (crc,) = struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])
        if zlib.crc32(ctype + body) & 0xFFFFFFFF != crc:
            raise ValueError("bad crc in %r" % ctype)
        if ctype == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif ctype == b"IDAT":
            idat += body
        elif ctype == b"IEND":
            seen_end = True
            break
        pos += 12 + length
    if not ihdr or not seen_end:
        raise ValueError("missing IHDR or IEND")
    w, h, depth, colour, comp, filt, inter = ihdr
    if depth != 8 or colour not in (2, 6) or comp or filt or inter:
        raise ValueError("unexpected IHDR %r" % (ihdr,))
    ch = 4 if colour == 6 else 3
    raw = zlib.decompress(idat)
    stride = w * ch
    if len(raw) != h * (stride + 1):
        raise ValueError("bad image data length")
    rows, prev = [], bytearray(stride)
    for y in range(h):
        ft = raw[y * (stride + 1)]
        cur = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for x in range(stride):
            a = cur[x - ch] if x >= ch else 0
            b = prev[x]
            c = prev[x - ch] if x >= ch else 0
            if ft == 0:
                pass
            elif ft == 1:
                cur[x] = (cur[x] + a) & 255
            elif ft == 2:
                cur[x] = (cur[x] + b) & 255
            elif ft == 3:
                cur[x] = (cur[x] + (a + b) // 2) & 255
            elif ft == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                cur[x] = (cur[x] + pr) & 255
            else:
                raise ValueError("bad filter %d" % ft)
        rows.append(bytes(cur))
        prev = cur
    return w, h, ch, rows


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


# ---- placeholder "firmware logos" (generic shapes only) ---------------------------------------

def disc_logo(size, colour, background=(0, 0, 0)):
    """A filled circle with a ring cut out: a generic round emblem."""
    r = size / 2.0

    def px(x, y):
        dx, dy = x + 0.5 - r, y + 0.5 - r
        d = (dx * dx + dy * dy) ** 0.5
        if d < r * 0.9 and not (r * 0.45 < d < r * 0.58):
            return colour
        return background
    return px


def bar_logo(width, height, colour, background=(0, 0, 0)):
    """Three rounded-ish bars: a generic wordmark stand-in."""
    def px(x, y):
        if height * 0.3 < y < height * 0.7:
            seg = (x * 5) // width
            if seg % 2 == 0 and width * 0.05 < x < width * 0.95:
                return colour
        return background
    return px


def png(width, height, pixel, alpha=True):
    """A plain 8-bit RGBA (or RGB) PNG, for user boot pictures in the tests. pixel(x, y) -> tuple."""
    import struct
    import zlib

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)

    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            p = tuple(pixel(x, y))
            if alpha:
                rows.extend(p if len(p) == 4 else p + (255,))
            else:
                rows.extend(p[:3])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6 if alpha else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b"")

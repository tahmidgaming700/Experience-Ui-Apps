#!/usr/bin/env python3
"""Print the build configuration embedded in a Linux kernel image (CONFIG_IKCONFIG), like the kernel's
scripts/extract-ikconfig, for gzip- or xz-compressed bzImages. Usage: ikconfig.py KERNEL > .config"""
import gzip
import lzma
import sys
import zlib

START, END = b"IKCFG_ST", b"IKCFG_ED"


def find_cfg(blob):
    i = blob.find(START)
    if i < 0:
        return None
    j = blob.find(END, i)
    return gzip.decompress(blob[i + len(START):j]) if j > 0 else None


def payloads(data):
    """Yield decompressed candidates found at gzip/xz magic numbers inside the image."""
    for magic, kind in ((b"\x1f\x8b\x08", "gz"), (b"\xfd7zXZ\x00", "xz")):
        pos = data.find(magic)
        while pos >= 0:
            try:
                if kind == "gz":
                    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
                    yield d.decompress(data[pos:])
                else:
                    yield lzma.LZMADecompressor().decompress(data[pos:])
            except (zlib.error, lzma.LZMAError, EOFError):
                pass
            pos = data.find(magic, pos + 1)


def main():
    data = open(sys.argv[1], "rb").read()
    cfg = find_cfg(data)
    if cfg is None:
        for blob in payloads(data):
            cfg = find_cfg(blob)
            if cfg:
                break
    if not cfg:
        sys.exit("ikconfig: no embedded configuration found")
    sys.stdout.write(cfg.decode("utf-8", "replace"))


if __name__ == "__main__":
    main()

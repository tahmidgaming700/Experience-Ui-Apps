#!/usr/bin/env python3
"""Replace members of a gzip-compressed newc cpio archive (initrd.img, install.img) in place of extracting it.

  cpio_patch.py IN.img OUT.img --replace path=file [--replace path=file ...] [--extract path=dest ...]
                               [--delete PATH ...] [--list]

Every other member (modes, owners, times, links, order) is copied byte for byte; a replaced member keeps
its header fields except size. Every --replace path must already be in the archive. --delete PATH drops
that member and, for a directory, everything below it; it must match at least one member, and a hard
link shared with a member that stays is refused (its data could live in the deleted entry). The output is gzip -9
with a zero timestamp and no file name, so the same inputs give the same bytes.
"""
import argparse
import gzip
import io
import sys

MAGIC = (b"070701", b"070702")
FIELDS = ("ino", "mode", "uid", "gid", "nlink", "mtime", "filesize", "devmajor", "devminor",
          "rdevmajor", "rdevminor", "namesize", "check")


def pad4(n):
    return (4 - n % 4) % 4


def parse(data):
    """Yield (header dict, name, body) for every member, including TRAILER!!! entries."""
    off = 0
    while off < len(data):
        if data[off:off + 6] not in MAGIC:
            # padding (zeros) between/after concatenated archives
            if data[off:off + 1] == b"\0":
                off += 1
                continue
            raise SystemExit(f"cpio_patch: bad cpio magic at offset {off}")
        magic = data[off:off + 6]
        h = {"magic": magic, "lower": data[off + 6:off + 110] != data[off + 6:off + 110].upper()}
        start = off
        for i, k in enumerate(FIELDS):
            h[k] = int(data[off + 6 + 8 * i: off + 14 + 8 * i], 16)
        off += 110
        name = data[off:off + h["namesize"] - 1].decode("utf-8", "surrogateescape")
        off += h["namesize"]
        off += pad4(110 + h["namesize"])
        h["raw"] = data[start:off]
        body = data[off:off + h["filesize"]]
        off += h["filesize"] + pad4(h["filesize"])
        yield h, name, body


def header(h, name, size):
    nb = name.encode("utf-8", "surrogateescape") + b"\0"
    vals = dict(h, filesize=size, namesize=len(nb))
    fmt = b"%08x" if h["lower"] else b"%08X"
    out = h["magic"] + b"".join(fmt % vals[k] for k in FIELDS) + nb
    return out + b"\0" * pad4(len(out))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("dst", nargs="?")
    ap.add_argument("--replace", action="append", default=[])
    ap.add_argument("--extract", action="append", default=[])
    ap.add_argument("--delete", action="append", default=[])
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    raw = open(a.src, "rb").read()
    data = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
    repl = {}
    for r in a.replace:
        path, _, f = r.partition("=")
        repl[path.lstrip("/")] = open(f, "rb").read()
    extract = {}
    for r in a.extract:
        path, _, f = r.partition("=")
        extract[path.lstrip("/")] = f
    dels = [d.strip("/") for d in a.delete]
    if any(not d for d in dels):
        raise SystemExit("cpio_patch: refusing to delete the archive root")

    def deleted(key):
        return next((d for d in dels if key == d or key.startswith(d + "/")), None)
    members = list(parse(data))
    # hard links (newc: same ino, nlink > 1, data in the last entry) must go or stay together
    groups = {}
    for h, name, _b in members:
        if (h["mode"] & 0o170000) != 0o040000 and h["nlink"] > 1 and name != "TRAILER!!!":
            groups.setdefault((h["devmajor"], h["devminor"], h["ino"]), []).append(name.lstrip("/"))
    for g in groups.values():
        if len({deleted(k) is not None for k in g}) > 1:
            raise SystemExit(f"cpio_patch: --delete would split the hard links {', '.join(g)}")
    out, seen, used = io.BytesIO(), set(), set()
    for h, name, body in members:
        key = name.lstrip("/")
        d = deleted(key) if name != "TRAILER!!!" else None
        if d is not None:
            used.add(d)
            if a.list:
                print(f"deleted {name}")
            continue
        if a.list:
            print(f"{h['mode']:07o} {h['uid']}:{h['gid']} {h['filesize']:>9} {name}")
        if key in extract:
            open(extract[key], "wb").write(body)
            seen.add(key)
        if key in repl:
            if (h["mode"] & 0o170000) != 0o100000:
                raise SystemExit(f"cpio_patch: {name} is not a regular file")
            body = repl[key]
            seen.add(key)
        out.write(header(h, name, len(body)) if key in repl else h["raw"])
        out.write(body + b"\0" * pad4(len(body)))
    unused = set(dels) - used
    if unused:
        raise SystemExit(f"cpio_patch: nothing to delete at {', '.join(sorted(unused))} in {a.src}")
    missing = (set(repl) | set(extract)) - seen
    if missing:
        raise SystemExit(f"cpio_patch: not in {a.src}: {', '.join(sorted(missing))}")
    if a.dst:
        blob = out.getvalue()
        # keep the archive a multiple of 512 bytes like GNU cpio does
        blob += b"\0" * ((512 - len(blob) % 512) % 512)
        with open(a.dst, "wb") as f:
            with gzip.GzipFile(filename="", mode="wb", compresslevel=9, fileobj=f, mtime=0) as g:
                g.write(blob)
    return 0


if __name__ == "__main__":
    sys.exit(main())

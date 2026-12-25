#!/usr/bin/env python3
"""Deterministic newc ("070701") cpio writer for the Altura OS Mobile (Y9) initramfs.

Same inputs give the same bytes: entries sorted by path, mtime = SOURCE_DATE_EPOCH, uid/gid 0,
inode numbers 1..N in sorted order, no host metadata. Supports directories, regular files,
symlinks and character/block device nodes (created without root: only the header describes
them).

The exact file list (files.txt) has one entry per line:
    <path> <type> <mode> [<source>]
  type    dir | file | symlink | char | block
  mode    octal permission bits (e.g. 0755)
  source  file:    <root>:<relative path>, resolved with --map <root>=<directory>
          symlink: the link target
          char/block: <major>:<minor>
          dir:     (none)
Blank lines and lines starting with # are ignored.

  mkcpio.py --files files.txt --map repo=DIR --map deb=DIR --map build=DIR -o out.cpio
            [--epoch N] [--allow-top /init,/dev,...] [--manifest out.txt] [--extra LINE ...]
  mkcpio.py --list in.cpio          (print path, type, mode, size, sha256 of each entry)

Also used as a module by make-planb-ramdisk.py and the tests (read_newc, write_newc).
"""
import argparse
import hashlib
import os
import stat
import sys

MAGIC = b"070701"
TYPES = {"dir": stat.S_IFDIR, "file": stat.S_IFREG, "symlink": stat.S_IFLNK,
         "char": stat.S_IFCHR, "block": stat.S_IFBLK}


class Entry:
    __slots__ = ("path", "kind", "mode", "data", "rdev")

    def __init__(self, path, kind, mode, data=b"", rdev=(0, 0)):
        if not path.startswith("/") or path != os.path.normpath(path) or path == "/":
            raise ValueError(f"bad path {path!r}: must be absolute and normalised")
        if kind not in TYPES:
            raise ValueError(f"{path}: unknown type {kind!r}")
        if mode & ~0o7777:
            raise ValueError(f"{path}: mode {oct(mode)} has bits outside 07777")
        self.path, self.kind, self.mode, self.data, self.rdev = path, kind, mode, data, rdev

    def __repr__(self):
        return f"Entry({self.path!r}, {self.kind!r}, {oct(self.mode)}, {len(self.data)} bytes)"


def parse_files(text, maps, base_dir=None):
    """Parse files.txt text into Entry objects, reading file contents through maps."""
    entries = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 3:
            raise ValueError(f"line {lineno}: need <path> <type> <mode> [<source>]")
        path, kind, mode_s = parts[:3]
        src = parts[3] if len(parts) > 3 else ""
        if len(parts) > 4:
            raise ValueError(f"line {lineno}: too many fields")
        mode = int(mode_s, 8)
        if kind == "dir":
            if src:
                raise ValueError(f"line {lineno}: a dir has no source")
            entries.append(Entry(path, kind, mode))
        elif kind == "file":
            root, sep, rel = src.partition(":")
            if not sep or root not in maps:
                raise ValueError(f"line {lineno}: file source {src!r} needs a known <root>:")
            full = os.path.join(maps[root], rel)
            with open(full, "rb") as fh:
                entries.append(Entry(path, kind, mode, fh.read()))
        elif kind == "symlink":
            if not src:
                raise ValueError(f"line {lineno}: symlink needs a target")
            entries.append(Entry(path, kind, mode, src.encode()))
        else:
            major, sep, minor = src.partition(":")
            if not sep:
                raise ValueError(f"line {lineno}: device node needs <major>:<minor>")
            entries.append(Entry(path, kind, mode, b"", (int(major), int(minor))))
    return entries


def check_tree(entries, allow_top=None):
    """Every parent directory must be listed; no duplicates; optional top-level allow-list."""
    seen = {}
    for e in entries:
        if e.path in seen:
            raise ValueError(f"duplicate entry {e.path}")
        seen[e.path] = e
    for e in entries:
        parent = os.path.dirname(e.path)
        if parent != "/" and (parent not in seen or seen[parent].kind != "dir"):
            raise ValueError(f"{e.path}: parent directory {parent} is not listed")
        top = "/" + e.path.split("/")[1]
        if allow_top is not None and top not in allow_top:
            raise ValueError(f"{e.path}: top-level {top} is not allowed")


def _hdr(ino, mode, nlink, mtime, size, rdev, namesize):
    fields = [ino, mode, 0, 0, nlink, mtime, size, 0, 0, rdev[0], rdev[1], namesize, 0]
    return MAGIC + b"".join(b"%08X" % f for f in fields)


def _pad4(n):
    return (4 - n % 4) % 4


def write_newc(entries, epoch):
    """Return the archive bytes (sorted, deterministic, padded to 512 bytes)."""
    check_tree(entries)
    out = bytearray()
    ino = 0
    for e in sorted(entries, key=lambda x: x.path):
        ino += 1
        name = e.path[1:].encode() + b"\0"
        mode = TYPES[e.kind] | e.mode
        nlink = 2 if e.kind == "dir" else 1
        out += _hdr(ino, mode, nlink, epoch, len(e.data), e.rdev, len(name))
        out += name + b"\0" * _pad4(110 + len(name))
        out += e.data + b"\0" * _pad4(len(e.data))
    name = b"TRAILER!!!\0"
    out += _hdr(0, 0, 1, 0, 0, (0, 0), len(name)) + name + b"\0" * _pad4(110 + len(name))
    out += b"\0" * ((512 - len(out) % 512) % 512)
    return bytes(out)


def read_newc(blob):
    """Parse a newc archive (one or more concatenated) into a list of Entry objects."""
    entries = []
    off = 0
    while off + 110 <= len(blob):
        if blob[off:off + 6] != MAGIC:
            if blob[off:].strip(b"\0") == b"":
                break
            raise ValueError(f"bad cpio magic at offset {off}")
        f = [int(blob[off + 6 + 8 * i: off + 14 + 8 * i], 16) for i in range(13)]
        mode, size, rmaj, rmin, namesize = f[1], f[6], f[9], f[10], f[11]
        name = blob[off + 110: off + 110 + namesize - 1].decode()
        off += 110 + namesize
        off += _pad4(off)
        data = blob[off:off + size]
        off += size
        off += _pad4(off)
        if name == "TRAILER!!!":
            continue
        kind = [k for k, v in TYPES.items() if stat.S_IFMT(mode) == v]
        if not kind:
            raise ValueError(f"{name}: unsupported file type {oct(mode)}")
        rel = name[2:] if name.startswith("./") else name
        rel = rel.lstrip("/")
        if rel in ("", "."):
            continue
        entries.append(Entry(os.path.normpath("/" + rel), kind[0], stat.S_IMODE(mode), data,
                             (rmaj, rmin)))
    return entries


def manifest(entries):
    lines = []
    for e in sorted(entries, key=lambda x: x.path):
        if e.kind == "file":
            extra = f"{len(e.data)} {hashlib.sha256(e.data).hexdigest()}"
        elif e.kind == "symlink":
            extra = "-> " + e.data.decode()
        elif e.kind in ("char", "block"):
            extra = f"{e.rdev[0]}:{e.rdev[1]}"
        else:
            extra = "-"
        lines.append(f"{e.path} {e.kind} {e.mode:04o} {extra}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--files")
    ap.add_argument("--map", action="append", default=[], metavar="ROOT=DIR")
    ap.add_argument("--extra", action="append", default=[], metavar="LINE",
                    help="an additional files.txt line")
    ap.add_argument("--epoch", type=int, default=None)
    ap.add_argument("--allow-top", default=None)
    ap.add_argument("--manifest")
    ap.add_argument("-o", "--output")
    ap.add_argument("--list")
    a = ap.parse_args(argv)
    if a.list:
        with open(a.list, "rb") as fh:
            sys.stdout.write(manifest(read_newc(fh.read())))
        return 0
    if not a.files or not a.output:
        ap.error("--files and -o are required")
    maps = {}
    for m in a.map:
        k, sep, v = m.partition("=")
        if not sep:
            ap.error(f"bad --map {m!r}")
        maps[k] = v
    epoch = a.epoch
    if epoch is None:
        epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "0"))
    with open(a.files, encoding="utf-8") as fh:
        text = fh.read()
    text += "\n" + "\n".join(a.extra) + "\n"
    entries = parse_files(text, maps)
    allow = set(a.allow_top.split(",")) if a.allow_top else None
    check_tree(entries, allow)
    blob = write_newc(entries, epoch)
    with open(a.output, "wb") as fh:
        fh.write(blob)
    if a.manifest:
        with open(a.manifest, "w", encoding="utf-8") as fh:
            fh.write(manifest(entries))
    print(f"wrote {a.output}: {len(blob)} bytes, {len(entries)} entries, "
          f"sha256 {hashlib.sha256(blob).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Minimal pure-Python reader/writer for Android "super" images (liblp metadata).

Own implementation for the GSI VM check (no AOSP binaries needed), written from the
on-disk format documented in system/core/fs_mgr/liblp/include/liblp/metadata_format.h.
Supports a raw (non-sparse) super image on a single block device, which is what the
LineageOS virtio VM images use.

  lpunpack.py info    SUPER [--offset BYTES] [--slot N]      metadata as JSON
  lpunpack.py extract SUPER OUTDIR [--offset BYTES] [--slot N] [--only NAME ...]
        write each logical partition to OUTDIR/<name>.img (holes stay sparse)
  lpunpack.py make    OUT --size BYTES --like SUPER [--offset BYTES]
                      --partition NAME=FILE[:ro] ...
        build a NEW raw super image of the same geometry (metadata size, slot count,
        group names) holding exactly the given partitions, each a single linear extent.
        A minimal lpmake equivalent; the input images are copied byte for byte.

--offset lets SUPER be a whole-disk raw image with the super partition at that byte.
"""
import argparse
import hashlib
import json
import os
import struct
import sys

SECTOR = 512
LP_RESERVED = 4096
GEOMETRY_SIZE = 4096
GEOMETRY_MAGIC = 0x616C4467
HEADER_MAGIC = 0x414C5030
GEOMETRY_FMT = "<II32sIII"
HEADER_V10_FMT = "<IHHI32sI32s" + "III" * 4          # 128 bytes
HEADER_V12_SIZE = 256
PARTITION_FMT = "<36sIIII"                           # 52 bytes
EXTENT_FMT = "<QIQI"                                 # 24 bytes
GROUP_FMT = "<36sIQ"                                 # 48 bytes
BLOCK_DEVICE_FMT = "<QIIQ36sI"                       # 64 bytes
ATTR_READONLY = 1
TARGET_LINEAR, TARGET_ZERO = 0, 1


def cstr(raw):
    return raw.split(b"\0", 1)[0].decode("ascii", "replace")


class LpError(Exception):
    pass


def read_geometry(f, base):
    for off in (LP_RESERVED, LP_RESERVED + GEOMETRY_SIZE):
        f.seek(base + off)
        raw = f.read(GEOMETRY_SIZE)
        if len(raw) < struct.calcsize(GEOMETRY_FMT):
            continue
        magic, struct_size, checksum, max_size, slots, block = struct.unpack_from(GEOMETRY_FMT, raw)
        if magic != GEOMETRY_MAGIC:
            continue
        blank = bytearray(raw[:struct_size])
        blank[8:40] = b"\0" * 32
        if hashlib.sha256(bytes(blank)).digest() != checksum:
            continue
        return {"metadata_max_size": max_size, "metadata_slot_count": slots, "logical_block_size": block}
    raise LpError("no valid LP geometry block (not a super image, or it is Android-sparse)")


def read_metadata(path, base=0, slot=0):
    with open(path, "rb") as f:
        geo = read_geometry(f, base)
        if slot >= geo["metadata_slot_count"]:
            raise LpError(f"slot {slot} out of range (slot count {geo['metadata_slot_count']})")
        f.seek(base + LP_RESERVED + 2 * GEOMETRY_SIZE + slot * geo["metadata_max_size"])
        raw = f.read(geo["metadata_max_size"])
    fields = struct.unpack_from(HEADER_V10_FMT, raw)
    magic, major, minor, header_size, header_sum, tables_size, tables_sum = fields[:7]
    if magic != HEADER_MAGIC:
        raise LpError(f"bad LP metadata header magic {magic:#x} in slot {slot}")
    blank = bytearray(raw[:header_size])
    blank[12:44] = b"\0" * 32
    if hashlib.sha256(bytes(blank)).digest() != header_sum:
        raise LpError("LP metadata header checksum mismatch")
    tables = raw[header_size:header_size + tables_size]
    if hashlib.sha256(tables).digest() != tables_sum:
        raise LpError("LP metadata tables checksum mismatch")
    desc = [fields[7 + 3 * i:10 + 3 * i] for i in range(4)]

    def rows(index, fmt):
        off, num, size = desc[index]
        return [struct.unpack_from(fmt, tables, off + i * size) for i in range(num)]

    extents = [{"num_sectors": n, "target_type": t, "target_data": d, "target_source": s}
               for n, t, d, s in rows(1, EXTENT_FMT)]
    groups = [{"name": cstr(n), "flags": fl, "maximum_size": m} for n, fl, m in rows(2, GROUP_FMT)]
    devices = [{"first_logical_sector": fs, "alignment": al, "alignment_offset": ao, "size": sz,
                "partition_name": cstr(n), "flags": fl} for fs, al, ao, sz, n, fl in rows(3, BLOCK_DEVICE_FMT)]
    partitions = []
    for name, attrs, first, count, group in rows(0, PARTITION_FMT):
        ext = extents[first:first + count]
        partitions.append({"name": cstr(name), "attributes": attrs, "readonly": bool(attrs & ATTR_READONLY),
                           "group": groups[group]["name"] if group < len(groups) else group,
                           "size": sum(e["num_sectors"] for e in ext) * SECTOR, "extents": ext})
    flags = struct.unpack_from("<I", raw, 128)[0] if header_size >= 132 else 0
    return {"geometry": geo, "version": f"{major}.{minor}", "header_size": header_size, "header_flags": flags,
            "virtual_ab": bool(flags & 1), "slot": slot, "partitions": partitions, "groups": groups,
            "block_devices": devices,
            "used_bytes": sum(p["size"] for p in partitions),
            "slot_suffixed": any(p["name"].endswith(("_a", "_b")) for p in partitions)}


def extract(path, outdir, base=0, slot=0, only=None):
    meta = read_metadata(path, base, slot)
    os.makedirs(outdir, exist_ok=True)
    written = []
    with open(path, "rb") as f:
        for part in meta["partitions"]:
            if only and part["name"] not in only:
                continue
            if not part["size"]:
                continue
            if "/" in part["name"] or part["name"] in ("", ".", ".."):
                raise LpError(f"refusing unsafe partition name {part['name']!r}")
            dst = os.path.join(outdir, part["name"] + ".img")
            with open(dst, "wb") as out:
                for ext in part["extents"]:
                    length = ext["num_sectors"] * SECTOR
                    if ext["target_type"] == TARGET_ZERO:
                        out.seek(length, 1)
                        continue
                    if ext["target_type"] != TARGET_LINEAR or ext["target_source"] != 0:
                        raise LpError(f"{part['name']}: unsupported extent {ext}")
                    f.seek(base + ext["target_data"] * SECTOR)
                    left = length
                    while left:
                        buf = f.read(min(left, 4 << 20))
                        if not buf:
                            raise LpError(f"{part['name']}: image truncated")
                        if buf.count(0) == len(buf):
                            out.seek(len(buf), 1)       # keep holes sparse
                        else:
                            out.write(buf)
                        left -= len(buf)
                out.truncate(part["size"])
            written.append(dst)
    return meta, written


def make(out, size, like, like_base, parts):
    """parts: list of (name, file, readonly). Writes a raw super image of `size` bytes."""
    ref = read_metadata(like, like_base)
    geo = ref["geometry"]
    max_size, slots, block = geo["metadata_max_size"], geo["metadata_slot_count"], geo["logical_block_size"]
    alignment = ref["block_devices"][0]["alignment"] or 1048576
    first_sector = ref["block_devices"][0]["first_logical_sector"]
    min_first = (LP_RESERVED + 2 * GEOMETRY_SIZE + 2 * max_size * slots + SECTOR - 1) // SECTOR
    if first_sector < min_first:
        first_sector = min_first
    group_names = [g["name"] for g in ref["groups"]]
    data_group = next((i for i, n in enumerate(group_names) if n != "default"), 0)

    partitions, extents, layout = b"", b"", []
    cursor = first_sector * SECTOR
    for name, path, readonly in parts:
        cursor = (cursor + alignment - 1) // alignment * alignment
        length = os.path.getsize(path)
        padded = (length + block - 1) // block * block
        if cursor + padded > size:
            raise LpError(f"{name} ({length} bytes) does not fit: super is {size} bytes, "
                          f"{size - cursor} left after earlier partitions")
        partitions += struct.pack(PARTITION_FMT, name.encode(), ATTR_READONLY if readonly else 0,
                                  len(layout), 1, data_group)
        extents += struct.pack(EXTENT_FMT, padded // SECTOR, TARGET_LINEAR, cursor // SECTOR, 0)
        layout.append((name, path, cursor, length))
        cursor += padded
    groups = b"".join(struct.pack(GROUP_FMT, g["name"].encode(), g["flags"],
                                  0 if g["name"] == "default" else min(g["maximum_size"] or size, size))
                      for g in ref["groups"])
    dev = ref["block_devices"][0]
    devices = struct.pack(BLOCK_DEVICE_FMT, first_sector, dev["alignment"], dev["alignment_offset"], size,
                          dev["partition_name"].encode(), dev["flags"])
    tables = partitions + extents + groups + devices
    header_size = struct.calcsize(HEADER_V10_FMT)
    desc, off = [], 0
    for blob, entry in ((partitions, 52), (extents, 24), (groups, 48), (devices, 64)):
        desc += [off, len(blob) // entry, entry]
        off += len(blob)
    header = bytearray(struct.pack(HEADER_V10_FMT, HEADER_MAGIC, 10, 0, header_size, b"\0" * 32, len(tables),
                                   hashlib.sha256(tables).digest(), *desc))
    header[12:44] = hashlib.sha256(bytes(header)).digest()
    blob = bytes(header) + tables
    if len(blob) > max_size:
        raise LpError("metadata does not fit in metadata_max_size")
    blob += b"\0" * (max_size - len(blob))
    geometry = bytearray(struct.pack(GEOMETRY_FMT, GEOMETRY_MAGIC, struct.calcsize(GEOMETRY_FMT), b"\0" * 32,
                                     max_size, slots, block))
    geometry[8:40] = hashlib.sha256(bytes(geometry)).digest()
    geometry = bytes(geometry) + b"\0" * (GEOMETRY_SIZE - len(geometry))

    with open(out, "wb") as f:
        f.truncate(size)
        f.seek(LP_RESERVED)
        f.write(geometry * 2)
        f.write(blob * slots)        # primary copies
        f.write(blob * slots)        # backup copies
        for name, path, start, length in layout:
            f.seek(start)
            with open(path, "rb") as src:
                while True:
                    buf = src.read(4 << 20)
                    if not buf:
                        break
                    if buf.count(0) == len(buf):
                        f.seek(len(buf), 1)
                    else:
                        f.write(buf)
        f.truncate(size)
    return [{"name": n, "offset": s, "size": l} for n, _p, s, l in layout]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("info", "extract"):
        p = sub.add_parser(name)
        p.add_argument("super")
        if name == "extract":
            p.add_argument("outdir")
            p.add_argument("--only", action="append")
        p.add_argument("--offset", type=int, default=0)
        p.add_argument("--slot", type=int, default=0)
    p = sub.add_parser("make")
    p.add_argument("out")
    p.add_argument("--size", type=int, required=True)
    p.add_argument("--like", required=True)
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--partition", action="append", required=True, metavar="NAME=FILE[:ro]")
    a = ap.parse_args()
    try:
        if a.cmd == "info":
            print(json.dumps(read_metadata(a.super, a.offset, a.slot), indent=2))
        elif a.cmd == "extract":
            meta, written = extract(a.super, a.outdir, a.offset, a.slot, a.only)
            for part in meta["partitions"]:
                print(f"{part['name']:<16} {part['size']:>12}  group={part['group']}  {'ro' if part['readonly'] else 'rw'}")
            print("wrote: " + ", ".join(written))
        else:
            parts = []
            for spec in a.partition:
                name, _, path = spec.partition("=")
                readonly = path.endswith(":ro")
                parts.append((name, path[:-3] if readonly else path, readonly))
            print(json.dumps(make(a.out, a.size, a.like, a.offset, parts), indent=2))
    except LpError as e:
        sys.exit(f"lpunpack: {e}")


if __name__ == "__main__":
    main()

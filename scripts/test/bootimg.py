#!/usr/bin/env python3
"""Minimal reader for Android boot images (boot/recovery v0-v4, vendor_boot v3/v4).

Written for the GSI VM check: it pulls the kernel, ramdisks, DTB, command line and
bootconfig out of the boot and vendor_boot partitions of a virtual machine disk so
QEMU can be started with -kernel/-initrd directly. Only reads; never writes an image.

  bootimg.py info    IMAGE                 print the header as JSON
  bootimg.py extract IMAGE OUTDIR          write kernel / ramdisk / dtb / bootconfig /
                                           vendor ramdisk fragments + header.json
  bootimg.py bootconfig-trailer IN OUT     wrap a bootconfig text file in the kernel's
                                           initrd trailer (size, checksum, #BOOTCONFIG)

Format reference: system/tools/mkbootimg/include/bootimg/bootimg.h (AOSP, Apache-2.0).
"""
import json
import os
import struct
import sys

BOOT_MAGIC = b"ANDROID!"
VENDOR_BOOT_MAGIC = b"VNDRBOOT"
BOOTCONFIG_MAGIC = b"#BOOTCONFIG\n"
RAMDISK_TYPES = {0: "none", 1: "platform", 2: "recovery", 3: "dlkm"}


def cstr(raw):
    return raw.split(b"\0", 1)[0].decode("utf-8", "replace")


def pages(size, page):
    return (size + page - 1) // page * page


def os_version(v):
    if not v:
        return {}
    ver, patch = v >> 11, v & 0x7FF
    return {"os_version": f"{ver >> 14}.{(ver >> 7) & 0x7F}.{ver & 0x7F}",
            "os_patch_level": f"{2000 + (patch >> 4)}-{patch & 0xF:02d}"}


def kernel_version(blob):
    """Find the 'Linux version X' banner in a kernel image (plain or gzip/lz4 payload)."""
    import re
    m = re.search(rb"Linux version \d+\.\d+[ -~]{0,200}", blob)
    if m:
        return m.group(0).decode("ascii", "replace")
    import zlib
    start = blob.find(b"\x1f\x8b\x08")
    while start != -1:
        try:
            out = zlib.decompressobj(31).decompress(blob[start:], 256 << 20)
            m = re.search(rb"Linux version \d+\.\d+[ -~]{0,200}", out)
            if m:
                return m.group(0).decode("ascii", "replace")
        except zlib.error:
            pass
        start = blob.find(b"\x1f\x8b\x08", start + 1)
    return None


def parse_boot(f):
    head = f.read(4096)
    version = struct.unpack_from("<I", head, 40)[0]
    if version >= 3:
        kernel_size, ramdisk_size, osv, header_size = struct.unpack_from("<4I", head, 8)
        info = {"type": "boot", "header_version": version, "page_size": 4096,
                "kernel_size": kernel_size, "ramdisk_size": ramdisk_size,
                "header_size": header_size, "cmdline": cstr(head[44:44 + 1536])}
        info.update(os_version(osv))
        off = 4096
        info["parts"] = {"kernel": [off, kernel_size]}
        off += pages(kernel_size, 4096)
        info["parts"]["ramdisk"] = [off, ramdisk_size]
        return info
    (kernel_size, _ka, ramdisk_size, _ra, second_size, _sa, _ta, page, _ver, osv) = struct.unpack_from("<10I", head, 8)
    info = {"type": "boot", "header_version": version, "page_size": page,
            "kernel_size": kernel_size, "ramdisk_size": ramdisk_size, "second_size": second_size,
            "name": cstr(head[48:64]), "cmdline": cstr(head[64:64 + 512]) + cstr(head[608:608 + 1024])}
    info.update(os_version(osv))
    off = page
    info["parts"] = {"kernel": [off, kernel_size]}
    off += pages(kernel_size, page)
    info["parts"]["ramdisk"] = [off, ramdisk_size]
    off += pages(ramdisk_size, page) + pages(second_size, page)
    if version >= 1:
        recovery_dtbo_size = struct.unpack_from("<I", head, 1632)[0]
        off += pages(recovery_dtbo_size, page)
    if version == 2:
        dtb_size = struct.unpack_from("<I", head, 1648)[0]
        info["parts"]["dtb"] = [off, dtb_size]
    return info


def parse_vendor_boot(f):
    head = f.read(4096)
    version, page, _ka, _ra, vr_size = struct.unpack_from("<5I", head, 8)
    cmdline = cstr(head[28:28 + 2048])
    _tags, = struct.unpack_from("<I", head, 2076)
    name = cstr(head[2080:2096])
    header_size, dtb_size = struct.unpack_from("<2I", head, 2096)
    info = {"type": "vendor_boot", "header_version": version, "page_size": page,
            "vendor_ramdisk_size": vr_size, "cmdline": cmdline, "name": name,
            "header_size": header_size, "dtb_size": dtb_size}
    off = pages(header_size, page)
    ramdisk_off = off
    info["parts"] = {"vendor_ramdisk": [off, vr_size]}
    off += pages(vr_size, page)
    info["parts"]["dtb"] = [off, dtb_size]
    off += pages(dtb_size, page)
    info["fragments"] = []
    if version >= 4:
        table_size, entries, entry_size, bootconfig_size = struct.unpack_from("<4I", head, 2112)
        f.seek(off)
        table = f.read(table_size)
        for i in range(entries):
            e = table[i * entry_size:(i + 1) * entry_size]
            size, roff, rtype = struct.unpack_from("<3I", e, 0)
            info["fragments"].append({"name": cstr(e[12:44]), "type": RAMDISK_TYPES.get(rtype, str(rtype)),
                                      "offset": ramdisk_off + roff, "size": size})
        off += pages(table_size, page)
        info["parts"]["bootconfig"] = [off, bootconfig_size]
        info["bootconfig_size"] = bootconfig_size
    return info


def parse(path):
    with open(path, "rb") as f:
        magic = f.read(8)
        f.seek(0)
        if magic == BOOT_MAGIC:
            return parse_boot(f)
        if magic == VENDOR_BOOT_MAGIC:
            return parse_vendor_boot(f)
    raise ValueError(f"{path}: neither a boot image nor a vendor_boot image (magic {magic!r})")


def copy_range(src, off, size, dst):
    with open(src, "rb") as f, open(dst, "wb") as out:
        f.seek(off)
        left = size
        while left:
            buf = f.read(min(left, 1 << 20))
            if not buf:
                raise ValueError(f"{src}: truncated (wanted {size} bytes at {off})")
            out.write(buf)
            left -= len(buf)


def bootconfig_trailer(data):
    """bootconfig bytes -> bytes ready to append to an initrd (Documentation/admin-guide/bootconfig.rst)."""
    data = data.rstrip(b"\0")
    if not data.endswith(b"\n"):
        data += b"\n"
    data += b"\0"
    data += b"\0" * (-len(data) % 4)
    return data + struct.pack("<II", len(data), sum(data) & 0xFFFFFFFF) + BOOTCONFIG_MAGIC


def extract(path, outdir):
    os.makedirs(outdir, exist_ok=True)
    info = parse(path)
    prefix = "" if info["type"] == "boot" else "vendor_"
    for name, (off, size) in info["parts"].items():
        if size:
            copy_range(path, off, size, os.path.join(outdir, name if name.startswith("vendor_") else prefix + name))
    for frag in info.get("fragments", []):
        if frag["size"]:
            label = frag["name"] or "default"
            frag["file"] = f"vendor_ramdisk.{frag['type']}.{label}"
            copy_range(path, frag["offset"], frag["size"], os.path.join(outdir, frag["file"]))
    if info["type"] == "boot" and info["kernel_size"]:
        with open(os.path.join(outdir, "kernel"), "rb") as f:
            info["kernel_version"] = kernel_version(f.read())
    with open(os.path.join(outdir, prefix + "header.json"), "w") as f:
        json.dump(info, f, indent=2)
    return info


def main(argv):
    if len(argv) == 3 and argv[1] == "info":
        print(json.dumps(parse(argv[2]), indent=2))
    elif len(argv) == 4 and argv[1] == "extract":
        print(json.dumps(extract(argv[2], argv[3]), indent=2))
    elif len(argv) == 4 and argv[1] == "bootconfig-trailer":
        with open(argv[2], "rb") as f, open(argv[3], "wb") as out:
            out.write(bootconfig_trailer(f.read()))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv)

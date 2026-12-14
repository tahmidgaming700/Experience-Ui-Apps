#!/usr/bin/env python3
"""Static checks of a replacement kernel image for the Huawei Y9 2019 (JKM-LX2) 'kernel' partition.

Used by the personal PixelOS 14 build (.github/workflows/jkm-lx2-personal-pixelos14.yml), which
installs Iceows' patched Kirin 710 EMUI 9.1 kernel (Android 14 needs its loop/mount backports).
On this phone the 'kernel' partition holds an Android boot image (header v1) with the kernel
only (no ramdisk); Android AND the recovery boot with it, so a wrong image breaks both and leaves
fastboot as the only way back. Nothing here runs or flashes anything: files are only parsed.

  check-kernel-image.py IMAGE [--stock STOCK_KERNEL.img | --stock-from-firmware OUT.img]
      [--expect-selinux permissive|enforcing] [--report report.json]

Checks on IMAGE: Android boot image magic at offset 0, header v1, page size 2048, no ramdisk and
no second stage, the same load addresses as the stock JKM-LX2 kernel (kernel 0x00080000, ramdisk
0x07c00000, second 0x00f00000, tags 0x07a00000), the stock kernel command line except the
androidboot.selinux value, a gzip-compressed arm64 kernel whose banner is Linux 4.9.148, and an
embedded config (IKCONFIG) with the drivers this build depends on: EROFS with compression (the
system image), F2FS with encryption (/data), ext4 (/cache), loop devices (APEX).

--stock compares with a stock kernel image; --stock-from-firmware first takes the KERNEL item out
of the official JKM-LGRP2-OVS 9.1.0.373 package on Huawei's CDN (scripts/twrp/jkm_stock.py, HTTP
range requests; SHA-256 pinned below). A stock image read from the phone or from UPDATE.APP starts
with Huawei's 4096-byte signature header and ends with an AVB footer; both are recognised.
"""
import argparse
import gzip
import hashlib
import json
import os
import re
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
# The KERNEL item of JKM-LGRP2-OVS 9.1.0.373 (update_full_base.zip -> UPDATE.APP), 25,165,824 bytes.
STOCK_KERNEL_SHA256 = "67af454fe8402a9bed93adde38a8e60cdfda3020170cb2121655e8449f55bac7"
EXPECT = {"header_version": 1, "page_size": 2048, "kernel_addr": 0x00080000, "ramdisk_addr": 0x07C00000,
          "second_addr": 0x00F00000, "tags_addr": 0x07A00000, "ramdisk_size": 0, "second_size": 0}
STOCK_CMDLINE = ("loglevel=4 initcall_debug=n page_tracker=on unmovable_isolate1=2:192M,3:224M,4:256M "
                 "printktimer=0xfff0a000,0x534,0x538 androidboot.selinux=enforcing buildvariant=user")
NEEDED_CONFIG = ["CONFIG_EROFS_FS=y", "CONFIG_EROFS_FS_ZIP=y", "CONFIG_EROFS_FS_XATTR=y", "CONFIG_EROFS_FS_SECURITY=y",
                 "CONFIG_F2FS_FS=y", "CONFIG_F2FS_FS_ENCRYPTION=y", "CONFIG_EXT4_FS=y", "CONFIG_BLK_DEV_LOOP=y",
                 "CONFIG_ANDROID_BINDER_IPC=y", "CONFIG_BPF_SYSCALL=y"]
HDR = struct.Struct("<8s10I16s512s32s1024s")
PARTITION_BYTES = 25165824


def boot_image(blob):
    """(offset of the boot header, parsed header) - offset 0, or 4096 after Huawei's signature header."""
    for off in (0, 4096):
        if blob[off:off + 8] == b"ANDROID!":
            f = HDR.unpack_from(blob, off)
            _m, ks, ka, rs, ra, ss, sa, ta, ps, hv, osv, name, cmd, _id, extra = f
            h = {"kernel_size": ks, "kernel_addr": ka, "ramdisk_size": rs, "ramdisk_addr": ra, "second_size": ss,
                 "second_addr": sa, "tags_addr": ta, "page_size": ps, "header_version": hv,
                 "cmdline": (cmd.rstrip(b"\0") + extra.rstrip(b"\0")).decode("ascii", "replace"),
                 "name": name.rstrip(b"\0").decode("ascii", "replace")}
            if osv:
                v, p = osv >> 11, osv & 0x7FF
                h["os_version"] = f"{v >> 14}.{(v >> 7) & 0x7f}.{v & 0x7f}"
                h["os_patch_level"] = f"{2000 + (p >> 4)}-{p & 0xf:02d}"
            return off, h
    return None, None


def kernel_info(blob, off, h):
    k = blob[off + h["page_size"]:off + h["page_size"] + h["kernel_size"]]
    info = {"kernel_compression": None, "banner": None, "config": None}
    if k[:2] == b"\x1f\x8b":
        d = zlib.decompressobj(31)
        raw = d.decompress(k)
        info["kernel_compression"] = "gzip"
        info["trailing_bytes_after_gzip"] = len(d.unused_data)
    else:
        raw = k
        info["kernel_compression"] = "none"
    info["arm64_image_magic"] = raw[0x38:0x3C] == b"ARM\x64"
    m = re.search(rb"Linux version [^\n\x00]{0,200}", raw)
    info["banner"] = m.group(0).decode("ascii", "replace") if m else None
    i, j = raw.find(b"IKCFG_ST"), raw.find(b"IKCFG_ED")
    if 0 <= i < j:
        info["config"] = gzip.decompress(raw[i + 8:j]).decode("ascii", "replace")
    return info


def stock_from_firmware(out):
    sys.path.insert(0, os.path.join(HERE, "..", "twrp"))
    import jkm_stock as j  # noqa: E402 - the TWRP helper streams pieces of the official package
    src = j.Http(j.URL)
    size = src.size()
    if size != j.ZIP_SIZE:
        sys.exit(f"package size {size} != expected {j.ZIP_SIZE}")
    ents = j.zip_entries(src, size)
    e = ents["UPDATE.APP"]
    rd = j.Inflate(src.stream(j.member_data_offset(src, e), e["csize"]), e["method"])
    data = j.update_app_items(rd, {"KERNEL"})["KERNEL"]
    got = hashlib.sha256(data).hexdigest()
    if got != STOCK_KERNEL_SHA256:
        sys.exit(f"stock KERNEL sha256 {got} != pinned {STOCK_KERNEL_SHA256}")
    with open(out, "wb") as f:
        f.write(data)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--stock", help="a stock JKM kernel image to compare with")
    g.add_argument("--stock-from-firmware", metavar="OUT", help="fetch the stock 9.1.0.373 KERNEL to OUT first")
    ap.add_argument("--expect-selinux", choices=["permissive", "enforcing"])
    ap.add_argument("--partition-bytes", type=int, default=PARTITION_BYTES)
    ap.add_argument("--report")
    a = ap.parse_args()

    blob = open(a.image, "rb").read()
    checks, info = [], {"bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}

    def check(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": str(detail)})

    off, h = boot_image(blob)
    check("Android boot image at offset 0 (a plain image, as fastboot flashes it)", off == 0, off)
    if h is None:
        return finish(a, checks, info)
    info["header"] = h
    check("fits the kernel partition", len(blob) <= a.partition_bytes, f"{len(blob)} <= {a.partition_bytes}")
    for k, v in EXPECT.items():
        check(f"{k} = {v:#x}" if "addr" in k else f"{k} = {v}", h[k] == v, f"{h[k]:#x}" if "addr" in k else h[k])
    sel = re.findall(r"androidboot\.selinux=(\w+)", h["cmdline"])
    check("command line = the stock one except androidboot.selinux",
          re.sub(r"androidboot\.selinux=\w+", "androidboot.selinux=enforcing", h["cmdline"]) == STOCK_CMDLINE, h["cmdline"])
    info["selinux_cmdline"] = sel[0] if sel else None
    if a.expect_selinux:
        check(f"androidboot.selinux={a.expect_selinux}", sel == [a.expect_selinux], sel)
    ki = kernel_info(blob, off, h)
    cfg = ki.pop("config")
    info["kernel"] = ki
    check("gzip-compressed arm64 kernel", ki["kernel_compression"] == "gzip" and ki["arm64_image_magic"], ki)
    check("Linux 4.9.148 (the EMUI 9.1 kernel line)", bool(ki["banner"]) and "Linux version 4.9.148" in ki["banner"],
          ki["banner"])
    check("embedded kernel config (IKCONFIG)", cfg is not None)
    if cfg:
        have = set(cfg.splitlines())
        for c in NEEDED_CONFIG:
            check(c, c in have)
        info["config_selected"] = {k: v for k, v in (l.split("=", 1) for l in cfg.splitlines() if l.startswith("CONFIG_")
                                                    and any(x in l for x in ("EROFS", "F2FS", "LOOP", "SELINUX", "MODULE_SIG")))}
    stock_path = a.stock or (stock_from_firmware(a.stock_from_firmware) if a.stock_from_firmware else None)
    if stock_path:
        sb = open(stock_path, "rb").read()
        soff, sh = boot_image(sb)
        info["stock"] = {"bytes": len(sb), "sha256": hashlib.sha256(sb).hexdigest(), "boot_header_offset": soff,
                         "header": sh, "avb_footer": sb[-64:-60] == b"AVBf"}
        if sh:
            sk = kernel_info(sb, soff, sh)
            sk.pop("config")
            info["stock"]["kernel"] = sk
            for k in EXPECT:
                check(f"{k} same as stock", h[k] == sh[k], f"{h[k]} / {sh[k]}")
            check("command line same as stock except androidboot.selinux",
                  re.sub(r"androidboot\.selinux=\w+", "", h["cmdline"]) == re.sub(r"androidboot\.selinux=\w+", "", sh["cmdline"]))
            info["os_patch_level"] = {"image": h.get("os_patch_level"), "stock": sh.get("os_patch_level")}
    return finish(a, checks, info)


def finish(a, checks, info):
    ok = all(c["ok"] for c in checks)
    for c in checks:
        print(("ok   " if c["ok"] else "FAIL ") + c["check"] + (f" ({c['detail']})" if c["detail"] and not c["ok"] else ""))
    if a.report:
        with open(a.report, "w") as f:
            json.dump({"ok": ok, "checks": checks, "info": info,
                       "note": "Static header/config checks; not a boot test."}, f, indent=2)
    print(f"{sum(c['ok'] for c in checks)}/{len(checks)} kernel checks passed")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

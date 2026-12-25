#!/usr/bin/env python3
"""Plan-B image (design D1, 5.2.3): the Altura initramfs as a header-v0 recovery_ramdisk image.

WORKFLOW ARTIFACT ONLY, NEVER A RELEASE ASSET. It would replace the recovery (TWRP) and is
offered by hand only after a failed report. It takes the release cpio, adds the marker file
/altura/etc/planb (which turns off the init's recovery guard, because this image IS booted as a
recovery), compresses it with gzip -9 -n and packs a header-v0 boot image with kernel_size 0:
base 0x10000000, page 2048, kernel/ramdisk/tags offsets 0x8000/0x01000000/0x100 (the stock JKM
RECOVERY_RAMDISK layout, twrp/device/huawei/jkm/BoardConfig.mk), cmdline "buildvariant=user",
size <= 33,554,432 bytes. The header id is computed like mkbootimg (scripts/twrp/bootimg_v0.py).

  make-planb-ramdisk.py RELEASE.cpio OUT.img
"""
import gzip
import hashlib
import importlib.util
import io
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
BASE = 0x10000000
PAGE = 2048
KERNEL_OFFSET = 0x8000
RAMDISK_OFFSET = 0x01000000
SECOND_OFFSET = 0x00F00000
TAGS_OFFSET = 0x100
CMDLINE = b"buildvariant=user"
MAX_SIZE = 33554432
PLANB_TEXT = (b"plan-B recovery_ramdisk image: the recovery guard is off because this image is "
              b"booted as the recovery.\n")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mkcpio = _load("mkcpio", os.path.join(HERE, "mkcpio.py"))
bootimg_v0 = _load("bootimg_v0", os.path.join(REPO, "scripts", "twrp", "bootimg_v0.py"))


def planb_cpio(release_cpio, epoch):
    entries = mkcpio.read_newc(release_cpio)
    paths = {e.path for e in entries}
    if "/altura/etc/planb" in paths:
        raise SystemExit("the release cpio already contains /altura/etc/planb")
    if "/altura/etc" not in paths:
        entries.append(mkcpio.Entry("/altura/etc", "dir", 0o755))
    entries.append(mkcpio.Entry("/altura/etc/planb", "file", 0o644, PLANB_TEXT))
    return mkcpio.write_newc(entries, epoch)


def gzip_n(data):
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, compresslevel=9, mtime=0) as gz:
        gz.write(data)
    return buf.getvalue()


def pack_v0(ramdisk):
    pad = bootimg_v0.pad
    kernel = b""
    second = b""
    sha = hashlib.sha1()
    for blob in (kernel, ramdisk, second):
        sha.update(blob)
        sha.update(struct.pack("<I", len(blob)))
    hdr = bootimg_v0.HDR.pack(
        b"ANDROID!", 0, BASE + KERNEL_OFFSET, len(ramdisk), BASE + RAMDISK_OFFSET,
        0, BASE + SECOND_OFFSET, BASE + TAGS_OFFSET, PAGE, 0, 0,
        b"", CMDLINE.ljust(512, b"\0"), sha.digest().ljust(32, b"\0"), b"")
    out = hdr + b"\0" * pad(len(hdr), PAGE)
    out += ramdisk + b"\0" * pad(len(ramdisk), PAGE)
    return out


def main(argv):
    if len(argv) != 3:
        raise SystemExit(__doc__)
    with open(argv[1], "rb") as fh:
        release = fh.read()
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "1798070400"))
    img = pack_v0(gzip_n(planb_cpio(release, epoch)))
    if len(img) > MAX_SIZE:
        raise SystemExit(f"plan-B image is {len(img)} bytes (> {MAX_SIZE})")
    h = bootimg_v0.parse(img)
    if h["ksz"] != 0 or h["page"] != PAGE:
        raise SystemExit("plan-B header check failed")
    with open(argv[2], "wb") as fh:
        fh.write(img)
    print(f"wrote {argv[2]}: {len(img)} bytes, sha256 {hashlib.sha256(img).hexdigest()} "
          "(workflow artifact only, never a release asset)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

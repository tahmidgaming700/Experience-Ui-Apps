#!/usr/bin/env python3
"""Stock-firmware pieces and image checks for the Huawei Y9 2019 (JKM-LX1/LX2/LX3) TWRP build.

Nothing here executes firmware code: files are only parsed and hashed.

  jkm_stock.py fetch OUT_DIR [--zip LOCAL_ZIP]
      Read the official JKM-LGRP2-OVS 9.1.0.373 full package straight from Huawei's CDN with
      HTTP range requests (only the zip directory, ptable.img and the first ~100 MB of
      UPDATE.APP are downloaded), check every piece against the sha256 pins below and write:
        ptable.img, RECOVERY_RAMDISK.img, RECOVERY_VENDOR.img (stock, for checks only; never
        published), libc_secshared.so (the one Huawei library the TWRP ramdisk needs for the
        touch daemon) and stock.json (partition sizes from the GPT + stock recovery header).
      --zip reads a local copy of update_full_base.zip instead of the CDN.

  jkm_stock.py check IMAGE STOCK_JSON [--report REPORT.json] [--require-skin]
      Static checks of a built recovery_ramdisk image against the stock firmware facts:
      header layout, size vs. the recovery_ramdisk partition, ramdisk contents (TWRP, theme,
      init, fstab entries that must resolve to JKM partitions). Exits non-zero on failure.

  jkm_stock.py erecovery OUT_DIR [--zip LOCAL_ZIP]
      Extract and verify the stock eRecovery ("internet recovery") images
      (ERECOVERY_RAMDIS.img, ERECOVERY_VENDOR.img, ERECOVERY_VBMETA.img) from the same package,
      for restoring Huawei eRecovery to the erecovery_* partitions (docs/recovery/jkm-lx2.md).

  jkm_stock.py updateapp OUT_DIR [--zip LOCAL_ZIP]
      Extract the full stock UPDATE.APP (for a phone-only dload / SD-card reinstall; it erases the
      phone and reinstalls stock EMUI). Size-checked; prints its sha256. See docs/recovery/jkm-lx2.md.

  jkm_stock.py gpt PTABLE_IMG     print the partition table
"""
import gzip
import hashlib
import json
import os
import struct
import sys
import time
import urllib.request
import zlib

FIRMWARE = "JKM-LGRP2-OVS 9.1.0.373 (Jackman-LGRP2-OVS, Dec 2021 security patch)"
URL = ("https://update.dbankcdn.com/download/data/pub_13/HWHOTA_hota_900_9/c1/v3/"
       "4CjRbiuTQ_upUCRZUF5nlg/full/update_full_base.zip")
ZIP_SIZE = 2603089279
ZIP_MD5 = "cf13284af561f25a26b05fe518093134"          # from the package's filelist.xml
ZIP_SHA256 = "a32c67f5a8d2e5280ac0c49bb625705e89fd31928fc0829a660306a752732e83"
PINS = {
    "ptable.img": "2ba1756175589672da67544a9d50dac9f0cf7c548200592263388323affa664f",
    "RECOVERY_RAMDISK": "0d50aafaab5272b9970fcd6458a5459e03528e479905d8a179cdbec97fd92cc9",
    "RECOVERY_VENDOR": "90026949fc7bef8ef661888ce0513071b891c8fbcf1d91836e457ad55d501733",
    "libc_secshared.so": "e2760ae352fc91041254b20f1e8b9e7ac66bbfb8de43e03149e06a7b46c3e218",
}
# eRecovery ("internet recovery") items of the SAME package, for restoring Huawei's eRecovery to
# the erecovery_* partitions (docs/recovery/jkm-lx2.md). On this firmware the eRecovery ramdisk and
# vendor are byte-identical to the main RECOVERY_* images above; the eRecovery vbmeta differs.
ERECOVERY_PINS = {
    "ERECOVERY_RAMDIS": "0d50aafaab5272b9970fcd6458a5459e03528e479905d8a179cdbec97fd92cc9",
    "ERECOVERY_VENDOR": "90026949fc7bef8ef661888ce0513071b891c8fbcf1d91836e457ad55d501733",
    "ERECOVERY_VBMETA": "a2c8bdfc92032d4275c06a1bff409bfea47d73e1fa87f18ff3a63189b292793b",
}
SECSHARED_PATH = "system/lib64/libc_secshared.so"   # inside the stock recovery ramdisk
UA = "Mozilla/5.0 (X11; Linux x86_64) firmware-fetch"


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def die(msg):
    sys.exit("error: " + msg)


# ---------------------------------------------------------------- sources (http or local)

class Http:
    def __init__(self, url):
        self.url = url

    def _open(self, a, b):
        last = None
        for attempt in range(6):
            try:
                req = urllib.request.Request(self.url, headers={"Range": f"bytes={a}-{b}", "User-Agent": UA})
                r = urllib.request.urlopen(req, timeout=120)
                if r.status != 206:
                    raise IOError(f"expected HTTP 206, got {r.status}")
                return r
            except Exception as e:  # noqa: BLE001 - retry any transient network error
                last = e
                time.sleep(5 * (attempt + 1))
        die(f"range {a}-{b} of {self.url}: {last}")

    def read(self, a, n):
        r = self._open(a, a + n - 1)
        data = r.read()
        if len(data) != n:
            die(f"short read at {a}: {len(data)} of {n}")
        return data

    def stream(self, a, n, chunk=1 << 20):
        """Yield the bytes a..a+n-1 in chunks, reconnecting after a dropped connection."""
        pos, end = a, a + n
        while pos < end:
            r = self._open(pos, end - 1)
            try:
                while pos < end:
                    b = r.read(min(chunk, end - pos))
                    if not b:
                        break
                    pos += len(b)
                    yield b
            except Exception as e:  # noqa: BLE001
                print(f"  stream interrupted at {pos} ({e}); resuming", file=sys.stderr)
            finally:
                r.close()

    def size(self):
        r = self._open(0, 0)
        cr = r.headers.get("Content-Range", "")
        r.close()
        return int(cr.rsplit("/", 1)[1])


class Local:
    def __init__(self, path):
        self.f = open(path, "rb")

    def read(self, a, n):
        self.f.seek(a)
        b = self.f.read(n)
        if len(b) != n:
            die("short read")
        return b

    def stream(self, a, n, chunk=1 << 20):
        self.f.seek(a)
        while n:
            b = self.f.read(min(chunk, n))
            if not b:
                die("truncated")
            n -= len(b)
            yield b

    def size(self):
        return os.fstat(self.f.fileno()).st_size


# ---------------------------------------------------------------- zip directory

def zip_entries(src, size):
    tail_n = min(size, 1 << 16)
    tail = src.read(size - tail_n, tail_n)
    i = tail.rfind(b"PK\x05\x06")
    if i < 0:
        die("zip end-of-central-directory not found")
    _, _, _, _, n, cdsize, cdoff, _ = struct.unpack("<IHHHHIIH", tail[i:i + 22])
    j = tail.rfind(b"PK\x06\x06")
    if j >= 0:
        n, cdsize, cdoff = struct.unpack("<QQQ", tail[j + 32:j + 56])
    cd = src.read(cdoff, cdsize)
    out, p = {}, 0
    while p < len(cd) and cd[p:p + 4] == b"PK\x01\x02":
        f = struct.unpack("<IHHHHHHIIIHHHHHII", cd[p:p + 46])
        meth, crc, cs, us, fnl, exl, cml, lho = f[4], f[7], f[8], f[9], f[10], f[11], f[12], f[16]
        name = cd[p + 46:p + 46 + fnl].decode("utf-8", "replace")
        ex = cd[p + 46 + fnl:p + 46 + fnl + exl]
        q = 0
        while q + 4 <= len(ex):
            hid, hl = struct.unpack("<HH", ex[q:q + 4])
            body, r = ex[q + 4:q + 4 + hl], 0
            if hid == 1:
                if us == 0xFFFFFFFF:
                    us = struct.unpack("<Q", body[r:r + 8])[0]; r += 8
                if cs == 0xFFFFFFFF:
                    cs = struct.unpack("<Q", body[r:r + 8])[0]; r += 8
                if lho == 0xFFFFFFFF:
                    lho = struct.unpack("<Q", body[r:r + 8])[0]; r += 8
            q += 4 + hl
        out[name] = dict(method=meth, crc=crc, csize=cs, usize=us, lho=lho)
        p += 46 + fnl + exl + cml
    return out


def member_data_offset(src, e):
    h = src.read(e["lho"], 30)
    if h[:4] != b"PK\x03\x04":
        die("bad local file header")
    fnl, exl = struct.unpack("<HH", h[26:30])
    return e["lho"] + 30 + fnl + exl


def read_member(src, e):
    raw = src.read(member_data_offset(src, e), e["csize"])
    if e["method"] == 0:
        return raw
    if e["method"] == 8:
        return zlib.decompress(raw, -15)
    die(f"unsupported zip method {e['method']}")


class Inflate:
    """Sequential reader over a (deflated or stored) zip member coming from a chunk iterator."""

    def __init__(self, chunks, method):
        self.chunks = chunks
        self.z = zlib.decompressobj(-15) if method == 8 else None
        self.buf = bytearray()

    def read(self, n):
        while len(self.buf) < n:
            c = next(self.chunks, None)
            if c is None:
                break
            self.buf += self.z.decompress(c) if self.z else c
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out


def update_app_items(rd, wanted):
    """Walk a Huawei UPDATE.APP stream; return {name: bytes} for wanted items, stop when all found.

    Layout: 92 zero bytes, then items: 98-byte header (magic bytes 55 AA 5A A5, header_len,
    version, hw_id, seq, data_len, date, time, type, ...), header_len-98 bytes of CRC table,
    data_len bytes of data, padding to 4 bytes."""
    if rd.read(92) != b"\0" * 92:
        die("unexpected UPDATE.APP start")
    pos, got, seen = 92, {}, []
    while len(got) < len(wanted):
        h = rd.read(98)
        if len(h) < 98:
            die(f"UPDATE.APP ended before {sorted(set(wanted) - set(got))} (saw {seen})")
        magic, hlen, _v, _hw, _seq, dlen, _d, _t, typ, _b, _crc, _bs, _b2 = \
            struct.unpack("<III8sII16s16s16s16sHHH", h)
        if magic != 0xA55AAA55:
            die(f"bad UPDATE.APP item magic at {pos}")
        rd.read(hlen - 98)
        name = typ.rstrip(b"\0").decode("ascii", "replace")
        seen.append(name)
        data = rd.read(dlen)
        if len(data) != dlen:
            die(f"truncated item {name}")
        if name in wanted:
            got[name] = data
        pos += hlen + dlen
        pad = (4 - pos % 4) % 4
        rd.read(pad)
        pos += pad
    return got


# ---------------------------------------------------------------- GPT / boot image / cpio

def parse_gpt(b, sector=512):
    if b[sector:sector + 8] != b"EFI PART":
        die("no GPT header at LBA 1")
    ent_lba, n, esz = struct.unpack("<QII", b[sector + 72:sector + 88])
    parts = []
    for i in range(n):
        e = b[ent_lba * sector + i * esz:ent_lba * sector + (i + 1) * esz]
        if len(e) < 128 or e[:16] == b"\0" * 16:
            continue
        first, last = struct.unpack("<QQ", e[32:48])
        name = e[56:128].decode("utf-16-le").split("\0", 1)[0]
        parts.append(dict(name=name, first_lba=first, last_lba=last, bytes=(last - first + 1) * sector))
    return parts


HDR = struct.Struct("<8s10I16s512s32s1024s")


def boot_header(img):
    if img[:8] != b"ANDROID!":
        die("not an Android boot image")
    f = HDR.unpack_from(img, 0)
    _m, ks, ka, rs, ra, ss, sa, ta, ps, hv, osv, name, cmd, ident, _x = f
    page = ps
    rd_off = page + ((ks + page - 1) // page) * page
    h = dict(kernel_size=ks, kernel_addr=ka, ramdisk_size=rs, ramdisk_addr=ra, second_size=ss,
             second_addr=sa, tags_addr=ta, page_size=ps, header_version=hv,
             cmdline=cmd.rstrip(b"\0").decode("ascii", "replace"), name=name.rstrip(b"\0").decode("ascii", "replace"),
             id=ident.hex(), ramdisk_offset_in_file=rd_off)
    if osv:
        v, p = osv >> 11, osv & 0x7FF
        h["os_version"] = f"{v >> 14}.{(v >> 7) & 0x7f}.{v & 0x7f}"
        h["os_patch_level"] = f"{2000 + (p >> 4)}-{p & 0xf:02d}"
    # derived mkbootimg offsets (base = kernel_addr - 0x8000, as in the stock image)
    base = ka - 0x8000
    h["base"] = f"0x{base:08x}"
    h["kernel_offset"] = f"0x{ka - base:08x}"
    h["ramdisk_offset"] = f"0x{ra - base:08x}"
    h["tags_offset"] = f"0x{ta - base:08x}"
    return h


def boot_id_ok(img, h):
    p = h["page_size"]
    def blob(off, n):
        return img[off:off + n]
    k_off = p
    r_off = k_off + ((h["kernel_size"] + p - 1) // p) * p
    s_off = r_off + ((h["ramdisk_size"] + p - 1) // p) * p
    s = hashlib.sha1()
    for off, n in ((k_off, h["kernel_size"]), (r_off, h["ramdisk_size"]), (s_off, h["second_size"])):
        s.update(blob(off, n)); s.update(struct.pack("<I", n))
    return s.digest().hex() == h["id"][:40]


def ramdisk_bytes(img, h):
    off = h["ramdisk_offset_in_file"]
    return img[off:off + h["ramdisk_size"]]


def cpio_entries(data):
    """Parse newc cpio -> list of dicts (name, mode, uid, gid, size, body). Never writes files."""
    out, p = [], 0
    while True:
        h = data[p:p + 110]
        if h[:6] not in (b"070701", b"070702"):
            die(f"bad cpio header at {p}")
        f = [int(h[6 + 8 * i:14 + 8 * i], 16) for i in range(13)]
        mode, uid, gid, fsize, nsize = f[1], f[2], f[3], f[6], f[11]
        name = data[p + 110:p + 110 + nsize - 1].decode("utf-8", "replace")
        p = (p + 110 + nsize + 3) & ~3
        body = data[p:p + fsize]
        p = (p + fsize + 3) & ~3
        if name == "TRAILER!!!":
            return out
        out.append(dict(name=name.lstrip("./") if name not in (".", "./") else ".", mode=mode, uid=uid,
                        gid=gid, size=fsize, body=body))


def decompress_ramdisk(rd):
    if rd[:2] == b"\x1f\x8b":
        return gzip.decompress(rd), "gzip"
    if rd[:4] == b"\x02\x21\x4c\x18":
        die("lz4-legacy ramdisk: not expected for this device (stock uses gzip)")
    import lzma
    return lzma.decompress(rd), "lzma"


# ---------------------------------------------------------------- fetch

def cmd_fetch(out, local_zip=None):
    os.makedirs(out, exist_ok=True)
    src = Local(local_zip) if local_zip else Http(URL)
    size = src.size()
    if size != ZIP_SIZE:
        die(f"package size {size} != expected {ZIP_SIZE}")
    ents = zip_entries(src, size)
    for need in ("ptable.img", "UPDATE.APP"):
        if need not in ents:
            die(f"{need} missing from the package (members: {sorted(ents)[:20]})")
    pt = read_member(src, ents["ptable.img"])
    if sha256(pt) != PINS["ptable.img"]:
        die("ptable.img sha256 mismatch")
    open(os.path.join(out, "ptable.img"), "wb").write(pt)
    print(f"ptable.img ok ({len(pt)} bytes)")

    e = ents["UPDATE.APP"]
    start = member_data_offset(src, e)
    print(f"UPDATE.APP: {e['csize']} bytes compressed at offset {start}; streaming its head")
    rd = Inflate(src.stream(start, e["csize"]), e["method"])
    items = update_app_items(rd, {"RECOVERY_RAMDISK", "RECOVERY_VENDOR"})
    for name, data in items.items():
        if sha256(data) != PINS[name]:
            die(f"{name} sha256 mismatch: {sha256(data)}")
        open(os.path.join(out, name + ".img"), "wb").write(data)
        print(f"{name} ok ({len(data)} bytes)")

    rr = items["RECOVERY_RAMDISK"]
    h = boot_header(rr)
    cpio, comp = decompress_ramdisk(ramdisk_bytes(rr, h))
    lib = next((x for x in cpio_entries(cpio) if x["name"] == SECSHARED_PATH), None)
    if lib is None:
        die(f"{SECSHARED_PATH} not in the stock recovery ramdisk")
    if sha256(lib["body"]) != PINS["libc_secshared.so"]:
        die(f"libc_secshared.so sha256 mismatch: {sha256(lib['body'])}")
    open(os.path.join(out, "libc_secshared.so"), "wb").write(lib["body"])
    print(f"libc_secshared.so ok ({len(lib['body'])} bytes)")

    parts = parse_gpt(pt)
    info = dict(firmware=FIRMWARE, url=URL, zip_size=ZIP_SIZE, zip_md5=ZIP_MD5, zip_sha256=ZIP_SHA256,
                sha256={k: v for k, v in PINS.items()}, stock_recovery_ramdisk_header=h,
                stock_recovery_ramdisk_compression=comp, partitions=parts)
    json.dump(info, open(os.path.join(out, "stock.json"), "w"), indent=2)
    rp = part_size(parts, "recovery_ramdisk")
    print(f"recovery_ramdisk partition: {rp} bytes; stock header: base {h['base']} page {h['page_size']}")


def cmd_erecovery(out, local_zip=None):
    """Extract and verify the stock eRecovery images (erecovery_ramdisk / erecovery_vendor / vbmeta).

    Nothing is flashed: the items are only streamed out of the official package, checked against the
    pins above and written to OUT_DIR, alongside the matching erecovery_* partition sizes from the GPT.
    """
    os.makedirs(out, exist_ok=True)
    src = Local(local_zip) if local_zip else Http(URL)
    size = src.size()
    if size != ZIP_SIZE:
        die(f"package size {size} != expected {ZIP_SIZE}")
    ents = zip_entries(src, size)
    for need in ("ptable.img", "UPDATE.APP"):
        if need not in ents:
            die(f"{need} missing from the package (members: {sorted(ents)[:20]})")
    pt = read_member(src, ents["ptable.img"])
    if sha256(pt) != PINS["ptable.img"]:
        die("ptable.img sha256 mismatch")
    parts = parse_gpt(pt)

    e = ents["UPDATE.APP"]
    print(f"UPDATE.APP: streaming its head for the eRecovery items")
    rd = Inflate(src.stream(member_data_offset(src, e), e["csize"]), e["method"])
    items = update_app_items(rd, set(ERECOVERY_PINS))
    for name, data in items.items():
        if sha256(data) != ERECOVERY_PINS[name]:
            die(f"{name} sha256 mismatch: {sha256(data)}")
        open(os.path.join(out, name + ".img"), "wb").write(data)
        print(f"{name} ok ({len(data)} bytes)")
    for part, item in (("erecovery_ramdisk", "ERECOVERY_RAMDIS"), ("erecovery_vendor", "ERECOVERY_VENDOR")):
        ps = part_size(parts, part)
        print(f"{part} partition: {ps} bytes  <- fastboot flash {part} {item}.img")
    print("Back up the current partitions first. Do NOT flash ERECOVERY_VBMETA unless you know you "
          "need it: a mismatched vbmeta can stop recovery from booting (docs/recovery/jkm-lx2.md).")


def cmd_updateapp(out, local_zip=None):
    """Extract UPDATE.APP (the full stock firmware image) for a dload / SD-card reinstall.

    Streams it to OUT/UPDATE.APP, checks its size against the zip directory and prints its sha256.
    Needs ~2.5 GB free. Nothing is flashed. For dload: put it at <microSD>/dload/UPDATE.APP on a
    FAT32 card (see docs/recovery/jkm-lx2.md); it reinstalls stock EMUI and erases the phone."""
    os.makedirs(out, exist_ok=True)
    src = Local(local_zip) if local_zip else Http(URL)
    size = src.size()
    if size != ZIP_SIZE:
        die(f"package size {size} != expected {ZIP_SIZE}")
    ents = zip_entries(src, size)
    if "UPDATE.APP" not in ents:
        die("UPDATE.APP missing from the package")
    e = ents["UPDATE.APP"]
    rd = Inflate(src.stream(member_data_offset(src, e), e["csize"]), e["method"])
    digest, written, path = hashlib.sha256(), 0, os.path.join(out, "UPDATE.APP")
    with open(path, "wb") as f:
        while True:
            chunk = rd.read(1 << 20)
            if not chunk:
                break
            f.write(chunk); digest.update(chunk); written += len(chunk)
            if written % (512 << 20) < (1 << 20):
                print(f"  {written >> 20} MiB", file=sys.stderr)
    if written != e["usize"]:
        die(f"UPDATE.APP size {written} != zip directory usize {e['usize']} (bad download)")
    print(f"UPDATE.APP ok ({written} bytes) sha256 {digest.hexdigest()}")
    print("dload: copy it to <microSD>/dload/UPDATE.APP (FAT32, folder named exactly 'dload').")


def part_size(parts, name):
    for p in parts:
        if p["name"] in (name, name + "_a"):
            return p["bytes"]
    return None


def cmd_gpt(path):
    for p in parse_gpt(open(path, "rb").read()):
        print(f"{p['name']:24s} {p['bytes']:>12d}  ({p['bytes'] / 2**20:.1f} MiB)")


# ---------------------------------------------------------------- check

REQUIRED_FILES = [
    "system/bin/recovery",            # TWRP
    "twres/ui.xml",
    "twres/splash.xml",
    "twres/images/splashlogo.png",
    "system/etc/twrp.flags",
    "system/etc/recovery.fstab",
    "init.recovery.kirin710.rc",
    "init.recovery.kirin710.usb.rc",
    "system/bin/fixlinks.sh",
    "vendor/lib64/libc_secshared.so",
    "system/lib64/libhwlog.so",
    "system/lib64/libimonitor.so",
    "prop.default",
    "licenses/NOTICE.txt",            # licence texts shipped with the GPL object code
    "licenses/GPL-3.0.txt",
    "licenses/GPL-2.0.txt",
    "licenses/LGPL-2.1.txt",
    "licenses/Apache-2.0.txt",
]
# Mount points the JKM flags file must provide, with the GPT partition they must point at.
REQUIRED_MOUNTS = {
    "/data": "userdata", "/system": "system", "/vendor": "vendor", "/product": "product",
    "/cache": "cache", "/recovery_ramdisk": "recovery_ramdisk", "/kernel": "kernel",
}
# Partitions that must not offer TWRP "Install Image" (flashimg): IMEI/board data, radio NV,
# the shared kernel, AVB metadata, recovery_vendor (touch daemon) and Huawei's eRecovery.
NO_FLASHIMG = ["/oeminfo", "/nvme", "/modemnvm_cust", "/modemnvm_update", "/vbmeta", "/kernel",
               "/recovery_vbmeta", "/recovery_vendor", "/erecovery_ramdisk", "/erecovery_kernel",
               "/erecovery_vbmeta", "/erecovery_vendor"]
# Message compiled in by patches/0002 (TWRP refuses to delete the FBE keys and keep /data/media).
FBE_GUARD_MSG = b"Data uses file-based encryption, which this build cannot decrypt."
# Huawei TEE / keymaster blobs: deliberately NOT in this build (no FBE decryption).
FORBIDDEN = ["vendor/bin/teecd", "vendor/bin/hw/android.hardware.keymaster@3.0-service",
             "vendor/bin/hw/android.hardware.gatekeeper@1.0-service", "vendor/lib64/libteec_vendor.so"]


def flags_entries(text):
    out = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        out.append(line.split())
    return out


def cmd_check(image, stock_json, report=None, require_skin=False):
    st = json.load(open(stock_json))
    parts = st["partitions"]
    names = {p["name"] for p in parts}
    sh = st["stock_recovery_ramdisk_header"]
    img = open(image, "rb").read()
    errors, notes = [], []
    h = boot_header(img)

    def need(cond, msg):
        (notes if cond else errors).append(("ok: " if cond else "FAIL: ") + msg)

    need(h["header_version"] == 0, f"boot image header v0 (got {h['header_version']})")
    need(h["kernel_size"] == 0, f"no kernel inside (kernel_size {h['kernel_size']}; the stock kernel stays in 'kernel')")
    need(h["second_size"] == 0, "no second stage")
    for k in ("page_size", "kernel_addr", "ramdisk_addr", "tags_addr"):
        need(h[k] == sh[k], f"{k} {h[k]:#x} matches stock {sh[k]:#x}" if k != "page_size"
             else f"page_size {h[k]} matches stock {sh[k]}")
    need(boot_id_ok(img, h), "header id (sha1 over payload, as mkbootimg writes it) is consistent")
    psize = part_size(parts, "recovery_ramdisk")
    need(psize is not None, "recovery_ramdisk partition found in the stock GPT")
    if psize:
        need(len(img) <= psize, f"image {len(img)} bytes fits recovery_ramdisk ({psize} bytes, "
                                f"{psize - len(img)} spare)")
    rd = ramdisk_bytes(img, h)
    cpio, comp = decompress_ramdisk(rd)
    need(comp == st.get("stock_recovery_ramdisk_compression", "gzip"),
         f"ramdisk compression {comp} matches stock")
    ents = cpio_entries(cpio)
    by = {e["name"]: e for e in ents}
    for f in REQUIRED_FILES:
        need(f in by, f"ramdisk contains {f}")
    for f in FORBIDDEN:
        need(f not in by, f"ramdisk does not contain TEE blob {f}")
    rec = by.get("system/bin/recovery", {}).get("body", b"")
    need(b"3.7.0_11" in rec, "recovery binary carries TWRP version 3.7.0_11")
    need(b"Experience" in rec, "recovery binary carries the Experience device-version suffix")
    need(FBE_GUARD_MSG in rec, "recovery binary contains the FBE wipe guard (patches/0002)")
    if "vendor/lib64/libc_secshared.so" in by:
        need(sha256(by["vendor/lib64/libc_secshared.so"]["body"]) == st["sha256"]["libc_secshared.so"],
             "libc_secshared.so is byte-identical to the stock JKM firmware copy")
    bad_owner = [e["name"] for e in ents if e["uid"] != 0 or e["gid"] not in (0, 1000, 2000)]
    need(not bad_owner, f"all ramdisk entries owned by root (exceptions: {bad_owner[:5]})")

    # fstab / flags: every by-name device must exist in the JKM GPT (with or without _a)
    def resolves(dev):
        n = dev.rsplit("/", 1)[1]
        return n in names or n + "_a" in names
    mounts, tflags = {}, {}
    for fname in ("system/etc/twrp.flags", "system/etc/recovery.fstab"):
        text = by.get(fname, {}).get("body", b"").decode("utf-8", "replace")
        for cols in flags_entries(text):
            if fname.endswith("twrp.flags"):
                mp, fs, dev = cols[0], cols[1], cols[2] if len(cols) > 2 else ""
            else:
                dev, mp, fs = cols[0], cols[1], cols[2] if len(cols) > 2 else ""
            if "/by-name/" in dev:
                need(resolves(dev), f"{fname}: {mp} -> {dev.rsplit('/', 1)[1]} exists in the JKM GPT "
                                    "(as named, or with the GPT's _a suffix via fixlinks.sh)")
                if fname.endswith("twrp.flags"):
                    mounts[mp] = (fs, dev.rsplit("/", 1)[1])
            if fname.endswith("twrp.flags"):
                tflags[mp] = " ".join(cols[3:])
    for mp, part in REQUIRED_MOUNTS.items():
        need(mounts.get(mp, ("", ""))[1] == part, f"twrp.flags maps {mp} to {part}")
    need(mounts.get("/data", ("",))[0] == "f2fs", "/data is f2fs (as in the stock fstab)")
    need("backup=0" in tflags.get("/data", ""), "twrp.flags: /data is not offered for backup (no decryption)")
    flashable = [mp for mp in NO_FLASHIMG if "flashimg" in tflags.get(mp, "")]
    need(not flashable, f"twrp.flags: no Install Image for IMEI/NV/kernel/vbmeta/recovery_vendor/eRecovery "
                        f"partitions (offending: {flashable})")
    init = by.get("init.recovery.kirin710.rc", {}).get("body", b"").decode("utf-8", "replace")
    svc, started, block = None, set(), None
    for raw in init.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if not raw[:1].isspace():
            block = line
        w = line.split()
        if w[0] == "service" and len(w) >= 3 and w[2] == "/vendor/bin/aptouch_daemon":
            svc = w[1]
        if block == "on boot" and w[:1] == ["start"] and len(w) == 2:
            started.add(w[1])
    need(svc is not None and svc in started,
         f"init.recovery.kirin710.rc defines service {svc} = /vendor/bin/aptouch_daemon (from the stock "
         f"recovery_vendor) and starts it on boot")
    need("vendor/bin/aptouch_daemon" not in by, "aptouch_daemon itself is not shipped (it comes from recovery_vendor)")
    need("start fixlinks" in init and "service fixlinks /system/bin/fixlinks.sh" in init,
         "init runs fixlinks.sh on fs (bootdevice + _a-less by-name links)")
    if require_skin:
        ui = by.get("twres/ui.xml", {}).get("body", b"")
        need(b'name="accent_color" value="#5B7CFA"' in ui, "Experience theme applied (accent colour)")
        splash = by.get("twres/splash.xml", {}).get("body", b"")
        need(b'<text color="%header_color%">' not in splash,
             "splash version line is not drawn in the (dark) header colour")

    vendor_files = sorted(e["name"] for e in ents if e["name"].startswith("vendor/") and e["mode"] & 0o170000 == 0o100000)
    rep = dict(image=os.path.basename(image), bytes=len(img), sha256=sha256(img), header=h,
               ramdisk_compression=comp, ramdisk_bytes=len(rd), ramdisk_files=len(ents),
               recovery_ramdisk_partition_bytes=psize, vendor_files_in_ramdisk=vendor_files,
               checks_passed=notes, checks_failed=errors, stock_firmware=st["firmware"])
    if report:
        json.dump(rep, open(report, "w"), indent=2)
    for n in notes:
        print(n)
    for e in errors:
        print(e)
    print(f"{len(notes)} checks passed, {len(errors)} failed")
    if errors:
        sys.exit(1)


def main(a):
    if not a:
        sys.exit(__doc__)
    if a[0] == "fetch" and len(a) in (2, 4):
        return cmd_fetch(a[1], a[3] if len(a) == 4 and a[2] == "--zip" else None)
    if a[0] == "erecovery" and len(a) in (2, 4):
        return cmd_erecovery(a[1], a[3] if len(a) == 4 and a[2] == "--zip" else None)
    if a[0] == "updateapp" and len(a) in (2, 4):
        return cmd_updateapp(a[1], a[3] if len(a) == 4 and a[2] == "--zip" else None)
    if a[0] == "gpt" and len(a) == 2:
        return cmd_gpt(a[1])
    if a[0] == "check" and len(a) >= 3:
        rest = a[3:]
        report = rest[rest.index("--report") + 1] if "--report" in rest else None
        return cmd_check(a[1], a[2], report, "--require-skin" in rest)
    sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])

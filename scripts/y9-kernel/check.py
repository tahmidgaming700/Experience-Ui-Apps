#!/usr/bin/env python3
"""Check an Altura Kernel for Huawei Y9 2019 build (profile android or os).

Validates:
  * the boot image header (Android boot image, header v0/v1) against the
    expected values in mobile/y9-kernel/bootimg.json;
  * the kernel payload (gzip, its "Linux version" release ends with -altura);
  * the merged kernel .config (SELinux and binder built in, no forced
    permissive, no root injection);
  * kernel-build.json, if given;
  * optionally, that every header field except the kernel payload matches a
    reference image (the community prebuilt shipped in the source tree).

With --profile os (the Altura OS Mobile kernel, mobile/y9-kernel/bootimg-os.json)
the rules of the design's "os" profile apply instead: release 4.9.148-altura-os,
SELinux disable possible with the read-only LSM hook options off, NV-related
RTC sync off, the fixed CONFIG_CMDLINE, the stock header command line plus three
log arguments, size gates, and (with --embedded-initramfs/--initramfs-cpio)
that the initramfs built into the kernel is exactly the given cpio.
The android profile (the default) behaves exactly as before.

Usage:
  check.py --expected mobile/y9-kernel/bootimg.json --img AlturaKernel-Y9-1.0-JKM.img
           [--config config-4.9.148-altura] [--build-json kernel-build.json]
           [--reference Kirin710_EMUI9.1-....img] [--table compare.md]
           [--profile android|os] [--embedded-initramfs embedded-initramfs.lz4
           --initramfs-cpio initramfs.cpio]
  check.py --print-mkargs bootimg.json   (mkbootimg arguments, one per line)
Exit status 0 when everything passes, 1 otherwise.
"""
import argparse
import gzip
import json
import re
import struct
import sys

BOOT_MAGIC = b"ANDROID!"
HEADER_V0_FMT = "<8s10I16s512s32s1024s"
HEADER_V0_SIZE = struct.calcsize(HEADER_V0_FMT)  # 1632
HEADER_V1_EXTRA_FMT = "<IQI"
HEADER_V1_SIZE = HEADER_V0_SIZE + struct.calcsize(HEADER_V1_EXTRA_FMT)  # 1648

# Header fields that must be equal to the reference image. kernel_size and id
# depend on the kernel payload and are allowed to differ.
COMPARED_FIELDS = [
    "magic", "header_version", "page_size", "kernel_addr", "ramdisk_size",
    "ramdisk_addr", "second_size", "second_addr", "tags_addr", "os_version",
    "os_patch_level", "board", "cmdline", "extra_cmdline",
    "recovery_dtbo_size", "recovery_dtbo_offset", "header_size",
]

REQUIRED_CONFIG = {
    "CONFIG_SECURITY": "y",
    "CONFIG_SECURITY_SELINUX": "y",
    "CONFIG_DEFAULT_SECURITY_SELINUX": "y",
    "CONFIG_ANDROID_BINDER_IPC": "y",
    "CONFIG_LOCALVERSION": '"-altura"',
}
FORBIDDEN_CONFIG = [
    "CONFIG_SECURITY_SELINUX_DISABLE",
    "CONFIG_CMDLINE_FORCE",
    "CONFIG_KSU",
    "CONFIG_LOCALVERSION_AUTO",
]

# ---- profile "permissive" (Altura Kernel, SELinux forced permissive) -------
# Same Android kernel as "android", but built so SELinux stays loaded and
# non-enforcing (patches/0003-selinux-force-permissive.patch). SELinux is NOT
# disabled; it is kept on and permissive, so the "PERMISSIVE forbidden" guard
# that protects the android/os profiles is not applied here.
PERMISSIVE_RELEASE_SUFFIX = "-altura-perm"
PERMISSIVE_REQUIRED_CONFIG = {
    "CONFIG_SECURITY": "y",
    "CONFIG_SECURITY_SELINUX": "y",
    "CONFIG_DEFAULT_SECURITY_SELINUX": "y",
    "CONFIG_SECURITY_SELINUX_DEVELOP": "y",
    "CONFIG_ANDROID_BINDER_IPC": "y",
    "CONFIG_LOCALVERSION": '"-altura-perm"',
}
PERMISSIVE_FORBIDDEN_CONFIG = [
    "CONFIG_SECURITY_SELINUX_DISABLE",
    "CONFIG_CMDLINE_FORCE",
    "CONFIG_KSU",
    "CONFIG_LOCALVERSION_AUTO",
]
# ---- profile "os" (Altura OS Mobile kernel) --------------------------------
OS_RELEASE_SUFFIX = "-altura-os"
OS_REQUIRED_CONFIG = {
    "CONFIG_SECURITY": "y",
    "CONFIG_SECURITY_SELINUX": "y",
    "CONFIG_DEFAULT_SECURITY_SELINUX": "y",
    "CONFIG_SECURITY_SELINUX_DISABLE": "y",
    "CONFIG_ANDROID_BINDER_IPC": "y",
    "CONFIG_LOCALVERSION": '"-altura-os"',
    "CONFIG_NAMESPACES": "y",
    "CONFIG_SYSVIPC": "y",
    "CONFIG_FHANDLE": "y",
    "CONFIG_DEVTMPFS": "y",
    "CONFIG_VT": "y",
    "CONFIG_CGROUP_DEVICE": "y",
    "CONFIG_EMBEDDED_INITRAMFS_OVERRIDES_SKIP": "y",
    "CONFIG_BLK_DEV_INITRD": "y",
    "CONFIG_BLK_DEV_LOOP": "y",
    "CONFIG_F2FS_FS": "y",
    "CONFIG_EXT4_FS": "y",
    "CONFIG_EROFS_FS": "y",
    "CONFIG_EXFAT_FS": "y",
    "CONFIG_VFAT_FS": "y",
    "CONFIG_PSTORE_RAM": "y",
    "CONFIG_IKCONFIG_PROC": "y",
    "CONFIG_CMDLINE_EXTEND": "y",
    "CONFIG_RD_LZ4": "y",
    "CONFIG_RD_GZIP": "y",
}
OS_FORBIDDEN_CONFIG = [
    "CONFIG_CMDLINE_FORCE",
    "CONFIG_KSU",
    "CONFIG_LOCALVERSION_AUTO",
    "CONFIG_CGROUP_PIDS",
    "CONFIG_NETLABEL",
    "CONFIG_NETFILTER_XT_MATCH_OWNER",
    "CONFIG_RTC_SYSTOHC",
]
# selinux_disable() unlinks LSM hooks; these make them read-only after init.
RO_LSM_OPTIONS = [
    "CONFIG_HISI_RO_LSM_HOOKS",
    "CONFIG_HISI_SELINUX_PROT",
    "CONFIG_HISI_SELINUX_EBITMAP_RO",
]
OS_CONFIG_CMDLINE = ("console=tty0 printk.devkmsg=on systemd.unified_cgroup_hierarchy=0 "
                     "SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1")
STOCK_CMDLINE = ("loglevel=4 initcall_debug=n page_tracker=on "
                 "unmovable_isolate1=2:192M,3:224M,4:256M "
                 "printktimer=0xfff0a000,0x534,0x538 androidboot.selinux=enforcing "
                 "buildvariant=user")
OS_LOG_ARGS = "ignore_loglevel log_buf_len=4M printk.devkmsg=on"
OS_HEADER_CMDLINE = STOCK_CMDLINE + " " + OS_LOG_ARGS
OS_MAX_IMAGE = 25165824          # the kernel partition; never resized
OS_WARN_IMAGE = 20971520
OS_MAX_DECOMPRESSED = 104857600  # the kernel must stay below the tags at 0x7a00000
# A fixed, host-independent fallback for CONFIG_INITRAMFS_SOURCE.
INITRAMFS_SOURCE_FALLBACK = "/tmp/altura-y9-initramfs/altura-initramfs.cpio"
HOST_PATH_WORDS = ("/home/", "/root/", "/runner", "/work/", "/github/", "/users/", "scratch")
LZ4_LEGACY_MAGIC = b"\x02\x21\x4c\x18"
GZIP_MAGIC = b"\x1f\x8b"
CPIO_NEWC = b"070701"

PERMISSIVE_CMDLINE = re.compile(
    r"(^|\s)(androidboot\.selinux=permissive|enforcing=0|selinux=0)(\s|$)")


def _cstr(raw):
    return raw.split(b"\0", 1)[0].decode("latin-1")


def decode_os_version(value):
    """Return (os_version, os_patch_level) strings from the packed field."""
    version = value >> 11
    patch = value & 0x7FF
    a, b, c = (version >> 14) & 0x7F, (version >> 7) & 0x7F, version & 0x7F
    year, month = (patch >> 4) + 2000, patch & 0xF
    os_version = "%d.%d.%d" % (a, b, c) if version else ""
    os_patch = "%04d-%02d" % (year, month) if patch else ""
    return os_version, os_patch


def parse_header(data):
    """Parse an Android boot image header v0 or v1 from bytes."""
    if len(data) < HEADER_V0_SIZE or data[:8] != BOOT_MAGIC:
        raise ValueError("not an Android boot image (no ANDROID! magic)")
    f = struct.unpack_from(HEADER_V0_FMT, data, 0)
    hdr = {
        "magic": f[0].decode("latin-1"),
        "kernel_size": f[1], "kernel_addr": f[2],
        "ramdisk_size": f[3], "ramdisk_addr": f[4],
        "second_size": f[5], "second_addr": f[6],
        "tags_addr": f[7], "page_size": f[8],
        "header_version": f[9], "os_version_raw": f[10],
        "board": _cstr(f[11]), "cmdline": _cstr(f[12]),
        "id": f[13].hex(), "extra_cmdline": _cstr(f[14]),
        "recovery_dtbo_size": 0, "recovery_dtbo_offset": 0, "header_size": 0,
    }
    hdr["os_version"], hdr["os_patch_level"] = decode_os_version(f[10])
    if hdr["header_version"] > 2:
        raise ValueError("header version %d is not v0/v1" % hdr["header_version"])
    if hdr["header_version"] >= 1:
        if len(data) < HEADER_V1_SIZE:
            raise ValueError("truncated v1 header")
        e = struct.unpack_from(HEADER_V1_EXTRA_FMT, data, HEADER_V0_SIZE)
        hdr["recovery_dtbo_size"], hdr["recovery_dtbo_offset"], hdr["header_size"] = e
    return hdr


def kernel_payload(data, hdr):
    page = hdr["page_size"]
    return data[page:page + hdr["kernel_size"]]


def kernel_release_from_payload(payload):
    """Return the kernel release from the 'Linux version ...' banner."""
    raw = gzip.decompress(payload) if payload[:2] == b"\x1f\x8b" else payload
    m = re.search(rb"Linux version (\S+) \(", raw)
    return m.group(1).decode("latin-1") if m else None


def check_header(hdr, expected, file_size=None):
    errors = []
    for key in COMPARED_FIELDS:
        if key in expected and hdr.get(key) != expected[key]:
            errors.append("header %s is %r, expected %r" % (key, hdr.get(key), expected[key]))
    if hdr["kernel_size"] <= 0:
        errors.append("kernel_size is 0: no kernel in the image")
    if file_size is not None and hdr["page_size"]:
        page = hdr["page_size"]

        def pages(n):
            return (n + page - 1) // page

        want = page * (1 + pages(hdr["kernel_size"]) + pages(hdr["ramdisk_size"])
                       + pages(hdr["second_size"]) + pages(hdr["recovery_dtbo_size"]))
        if file_size != want:
            errors.append("image size %d does not match header layout (%d)" % (file_size, want))
    cmdline = hdr.get("cmdline", "") + " " + hdr.get("extra_cmdline", "")
    if "androidboot.selinux=enforcing" not in cmdline.split():
        errors.append("command line does not ask for SELinux enforcing")
    if PERMISSIVE_CMDLINE.search(cmdline):
        errors.append("command line forces SELinux permissive/off")
    return errors


def parse_config(text):
    values = {}
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r"^(CONFIG_[A-Za-z0-9_]+)=(.*)$", line)
        if m:
            values[m.group(1)] = m.group(2)
            continue
        m = re.match(r"^# (CONFIG_[A-Za-z0-9_]+) is not set$", line)
        if m:
            values[m.group(1)] = "n"
    return values


def check_config(text, profile="android"):
    cfg = parse_config(text)
    errors = []
    if profile == "os":
        required, forbidden = OS_REQUIRED_CONFIG, list(OS_FORBIDDEN_CONFIG)
    elif profile == "permissive":
        required, forbidden = PERMISSIVE_REQUIRED_CONFIG, list(PERMISSIVE_FORBIDDEN_CONFIG)
    else:
        required, forbidden = REQUIRED_CONFIG, list(FORBIDDEN_CONFIG)
    if cfg.get("CONFIG_SECURITY_SELINUX_DISABLE", "n") not in ("n", ""):
        forbidden += RO_LSM_OPTIONS
    for key, want in required.items():
        if cfg.get(key) != want:
            errors.append("config %s is %r, expected %r" % (key, cfg.get(key), want))
    for key in forbidden:
        if cfg.get(key, "n") not in ("n", ""):
            errors.append("config %s must not be set (is %r)" % (key, cfg[key]))
    if profile == "os":
        errors += check_os_config(cfg)
    # The android/os kernels must stay enforcing: a config that forces SELinux
    # permissive/off is a bug there. The "permissive" profile is the one place
    # permissive is intended, so this guard is skipped for it.
    if profile != "permissive":
        for key, val in cfg.items():
            if "PERMISSIVE" in key and val in ("y", "m"):
                errors.append("config %s=%s forces permissive SELinux" % (key, val))
        if PERMISSIVE_CMDLINE.search(cfg.get("CONFIG_CMDLINE", "").strip('"')):
            errors.append("CONFIG_CMDLINE forces SELinux permissive/off")
    return errors


def check_release(release, base_version=None, suffix="-altura"):
    errors = []
    if not release:
        return ["kernel release not found"]
    if not release.endswith(suffix):
        errors.append("kernel release %r does not end with %s" % (release, suffix))
    if base_version and not release.startswith(base_version):
        errors.append("kernel release %r is not %s" % (release, base_version))
    if base_version and suffix != "-altura" and release != base_version + suffix:
        errors.append("kernel release %r is not %s%s" % (release, base_version, suffix))
    return errors


def check_os_config(cfg):
    """Extra .config rules of the os profile (values that are not plain y/n)."""
    errors = []
    cmdline = cfg.get("CONFIG_CMDLINE", "")
    if cmdline != '"%s"' % OS_CONFIG_CMDLINE:
        errors.append("config CONFIG_CMDLINE is %r, expected %r" % (cmdline, '"%s"' % OS_CONFIG_CMDLINE))
    src = cfg.get("CONFIG_INITRAMFS_SOURCE", '""').strip('"')
    errors += check_initramfs_source(src)
    if "CONFIG_INITRAMFS_COMPRESSION" in "".join(cfg):
        errors.append("config has an INITRAMFS_COMPRESSION option (does not exist in this tree)")
    return errors


def check_initramfs_source(src):
    """CONFIG_INITRAMFS_SOURCE must name one cpio and no host-specific path
    (IKCONFIG embeds the value in the kernel)."""
    errors = []
    if not src:
        return ["config CONFIG_INITRAMFS_SOURCE is empty: no initramfs built in"]
    if " " in src or not src.endswith(".cpio"):
        errors.append("CONFIG_INITRAMFS_SOURCE %r is not a single .cpio file" % src)
    if src.startswith("/") and src != INITRAMFS_SOURCE_FALLBACK:
        errors.append("CONFIG_INITRAMFS_SOURCE %r is an absolute host path" % src)
    low = src.lower()
    for w in HOST_PATH_WORDS:
        if w in low:
            errors.append("CONFIG_INITRAMFS_SOURCE %r holds a home or runner path" % src)
            break
    if ".." in src.split("/"):
        errors.append("CONFIG_INITRAMFS_SOURCE %r leaves the object tree" % src)
    return errors


def check_os_header(hdr, file_size, expected=None):
    """Header command line and size gates of the os profile."""
    errors = []
    if hdr.get("cmdline") != OS_HEADER_CMDLINE:
        errors.append("header cmdline is %r, expected the stock arguments plus %r"
                      % (hdr.get("cmdline"), OS_LOG_ARGS))
    if hdr.get("extra_cmdline"):
        errors.append("header extra_cmdline must be empty")
    limit, warn = OS_MAX_IMAGE, OS_WARN_IMAGE
    if expected:
        for key, want in (("max_image_size", OS_MAX_IMAGE), ("warn_image_size", OS_WARN_IMAGE),
                          ("max_decompressed_image_size", OS_MAX_DECOMPRESSED)):
            if expected.get(key) != want:
                errors.append("%s in the expected header file is %r, must be %d"
                              % (key, expected.get(key), want))
    if file_size > limit:
        errors.append("image is %d bytes, more than the kernel partition (%d)" % (file_size, limit))
    elif file_size > warn:
        print("WARN: image is %d bytes, above %d (limit %d)" % (file_size, warn, limit))
    return errors


def lz4_legacy_decompress(data):
    """Decompress an LZ4 legacy-format stream (what `lz4 -l` writes and the
    kernel's initramfs unpacker reads). Pure Python, no lz4 module needed."""
    if data[:4] != LZ4_LEGACY_MAGIC:
        raise ValueError("not an lz4 legacy stream")
    out = bytearray()
    pos, n = 4, len(data)
    while pos < n:
        if pos + 4 > n:
            if any(data[pos:]):
                raise ValueError("lz4: truncated block size")
            break
        size = struct.unpack_from("<I", data, pos)[0]
        if data[pos:pos + 4] == LZ4_LEGACY_MAGIC:  # concatenated stream
            pos += 4
            continue
        pos += 4
        if size == 0:
            break
        if pos + size > n:
            raise ValueError("lz4: block runs past the end")
        _lz4_block(data, pos, pos + size, out)
        pos += size
    return bytes(out)


def _lz4_block(src, i, end, out):
    while i < end:
        token = src[i]
        i += 1
        lit = token >> 4
        if lit == 15:
            while True:
                b = src[i]
                i += 1
                lit += b
                if b != 255:
                    break
        out += src[i:i + lit]
        i += lit
        if i >= end:
            break
        off = src[i] | (src[i + 1] << 8)
        i += 2
        if off == 0 or off > len(out):
            raise ValueError("lz4: bad match offset")
        mlen = token & 15
        if mlen == 15:
            while True:
                b = src[i]
                i += 1
                mlen += b
                if b != 255:
                    break
        mlen += 4
        start = len(out) - off
        if mlen <= off:
            out += out[start:start + mlen]
        else:
            chunk = bytes(out[start:])
            reps, rest = divmod(mlen, off)
            out += chunk * reps + chunk[:rest]


def decompress_archive(data):
    """Return (format, decompressed bytes) for an lz4-legacy or gzip archive."""
    if data[:4] == LZ4_LEGACY_MAGIC:
        return "lz4", lz4_legacy_decompress(data)
    if data[:2] == GZIP_MAGIC:
        return "gz", gzip.decompress(data)
    raise ValueError("embedded initramfs is neither lz4 legacy nor gzip (magic %s)" % data[:4].hex())


def cpio_names(data):
    """File names of a newc cpio archive."""
    names, pos = [], 0
    while pos + 110 <= len(data):
        if data[pos:pos + 6] not in (b"070701", b"070702"):
            raise ValueError("cpio: bad header magic at offset %d" % pos)
        fields = [int(data[pos + 6 + 8 * k:pos + 14 + 8 * k], 16) for k in range(13)]
        filesize, namesize = fields[6], fields[11]
        name = data[pos + 110:pos + 110 + namesize - 1].decode("utf-8", "replace")
        pos += 110 + namesize
        pos += (4 - pos % 4) % 4
        if name == "TRAILER!!!":
            break
        names.append(name)
        pos += filesize
        pos += (4 - pos % 4) % 4
    return names


def check_embedded_initramfs(embedded, cpio, kernel_image):
    """The archive built into the kernel is the given cpio, and its compressed
    bytes are inside the decompressed kernel Image of the packed boot image."""
    errors = []
    try:
        fmt, raw = decompress_archive(embedded)
    except (ValueError, OSError, EOFError) as e:
        return ["embedded initramfs: %s" % e]
    print("embedded initramfs: %s, %d bytes compressed, %d bytes cpio" % (fmt, len(embedded), len(raw)))
    if raw != cpio:
        errors.append("embedded initramfs does not decompress to the given cpio")
    if not cpio.startswith(CPIO_NEWC):
        errors.append("initramfs cpio does not start with 070701 (newc)")
    else:
        try:
            names = cpio_names(cpio)
        except ValueError as e:
            names = []
            errors.append("initramfs cpio: %s" % e)
        norm = [n.lstrip("./").lstrip("/") for n in names]
        if "init" not in norm:
            errors.append("initramfs cpio has no /init")
        kos = [n for n in norm if n.endswith(".ko")]
        if kos:
            errors.append("initramfs cpio holds kernel modules: %s" % ", ".join(kos[:5]))
        if "altura/etc/planb" in norm:
            errors.append("initramfs cpio holds /altura/etc/planb (plan B only, never in the kernel)")
    if kernel_image is not None and embedded not in kernel_image:
        errors.append("the embedded initramfs bytes are not inside the kernel Image of the boot image")
    return errors


def mkbootimg_args(e):
    """mkbootimg arguments for a bootimg*.json header description."""
    return ["--base", "0x%x" % e["base"], "--cmdline", e["cmdline"],
            "--tags_offset", "0x%08x" % e["tags_offset"],
            "--kernel_offset", "0x%08x" % e["kernel_offset"],
            "--ramdisk_offset", "0x%08x" % e["ramdisk_offset"],
            "--second_offset", "0x%08x" % e["second_offset"],
            "--pagesize", str(e["page_size"]), "--board", e["board"],
            "--header_version", str(e["header_version"]),
            "--os_version", e["os_version_arg"], "--os_patch_level", e["os_patch_level_arg"]]


def compare_headers(ours, ref, allowed=()):
    rows = []
    for key in COMPARED_FIELDS + ["kernel_size", "id"]:
        a, b = ours.get(key), ref.get(key)
        payload_field = key in ("kernel_size", "id") or key in allowed
        rows.append((key, a, b, a == b, payload_field))
    return rows


def _fmt(key, v):
    if isinstance(v, int) and key.endswith(("_addr", "_offset")):
        return "0x%08x" % v
    if key == "id" and isinstance(v, str):
        return v[:16] + "..."
    return str(v)


def comparison_table(rows):
    out = ["| Field | Altura image | Community prebuilt | Same? |",
           "|---|---|---|---|"]
    for key, a, b, same, payload in rows:
        if same:
            verdict = "yes"
        elif key in ("kernel_size", "id"):
            verdict = "differs (kernel payload)"
        else:
            verdict = "differs (expected for this profile)" if payload else "NO"
        out.append("| %s | `%s` | `%s` | %s |" % (key, _fmt(key, a), _fmt(key, b), verdict))
    return "\n".join(out) + "\n"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--print-mkargs"]:
        with open(argv[1]) as f:
            print("\n".join(mkbootimg_args(json.load(f))))
        return 0
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--expected", required=True)
    ap.add_argument("--img", required=True)
    ap.add_argument("--config")
    ap.add_argument("--build-json")
    ap.add_argument("--reference")
    ap.add_argument("--table")
    ap.add_argument("--base-version")
    ap.add_argument("--profile", choices=("android", "os", "permissive"), default="android")
    ap.add_argument("--embedded-initramfs")
    ap.add_argument("--initramfs-cpio")
    args = ap.parse_args(argv)
    is_os = args.profile == "os"

    errors = []
    with open(args.expected) as f:
        expected = json.load(f)
    with open(args.img, "rb") as f:
        data = f.read()
    hdr = parse_header(data)
    errors += check_header(hdr, expected, file_size=len(data))
    payload = kernel_payload(data, hdr)
    if expected.get("kernel_payload") == "Image.gz" and payload[:2] != b"\x1f\x8b":
        errors.append("kernel payload is not gzip (Image.gz expected)")
    release = kernel_release_from_payload(payload)
    suffix = OS_RELEASE_SUFFIX if is_os else (PERMISSIVE_RELEASE_SUFFIX if args.profile == "permissive" else "-altura")
    errors += check_release(release, args.base_version, suffix)
    print("image: %s (%d bytes), kernel release %s" % (args.img, len(data), release))
    if is_os:
        errors += check_os_header(hdr, len(data), expected)
        image = gzip.decompress(payload) if payload[:2] == GZIP_MAGIC else payload
        print("decompressed kernel Image: %d bytes" % len(image))
        if len(image) > OS_MAX_DECOMPRESSED:
            errors.append("decompressed kernel Image is %d bytes, more than %d"
                          % (len(image), OS_MAX_DECOMPRESSED))
        if args.embedded_initramfs or args.initramfs_cpio:
            if not (args.embedded_initramfs and args.initramfs_cpio):
                errors.append("--embedded-initramfs and --initramfs-cpio go together")
            else:
                with open(args.embedded_initramfs, "rb") as f:
                    emb = f.read()
                with open(args.initramfs_cpio, "rb") as f:
                    cpio = f.read()
                errors += check_embedded_initramfs(emb, cpio, image)
        del image
    elif args.embedded_initramfs or args.initramfs_cpio:
        errors.append("--embedded-initramfs/--initramfs-cpio need --profile os")

    if args.config:
        with open(args.config) as f:
            errors += check_config(f.read(), args.profile)
    if args.build_json:
        with open(args.build_json) as f:
            build = json.load(f)
        if build.get("kernel_release") != release:
            errors.append("kernel-build.json kernel_release %r != image %r"
                          % (build.get("kernel_release"), release))
        if build.get("boot_tested") is not False:
            errors.append("kernel-build.json must say boot_tested: false")
        for key in ("source", "toolchain", "config_sha256", "image"):
            if key not in build:
                errors.append("kernel-build.json is missing %s" % key)
        if is_os:
            if build.get("profile") != "os":
                errors.append("kernel-build.json profile is %r, expected 'os'" % build.get("profile"))
            ini = build.get("initramfs") or {}
            if not re.match(r"^[0-9a-f]{64}$", str(ini.get("sha256", ""))) or not ini.get("size"):
                errors.append("kernel-build.json has no initramfs sha256/size")
            if build.get("initramfs_compression") not in ("lz4", "gz"):
                errors.append("kernel-build.json initramfs_compression is %r"
                              % build.get("initramfs_compression"))
            errors += check_initramfs_source(str(build.get("initramfs_source", "")))
            if args.initramfs_cpio and ini.get("sha256"):
                import hashlib
                with open(args.initramfs_cpio, "rb") as f:
                    if hashlib.sha256(f.read()).hexdigest() != ini["sha256"]:
                        errors.append("kernel-build.json initramfs sha256 is not the given cpio")
    if args.reference:
        with open(args.reference, "rb") as f:
            ref = parse_header(f.read())
        # os: the command line differs from the reference on purpose (log args)
        rows = compare_headers(hdr, ref, ("cmdline",) if is_os else ())
        for key, a, b, same, payload_field in rows:
            if not same and not payload_field:
                errors.append("header %s differs from reference: %r vs %r" % (key, a, b))
        table = comparison_table(rows)
        print(table)
        if args.table:
            with open(args.table, "w") as f:
                f.write(table)

    for e in errors:
        print("FAIL: " + e)
    print("check: %s" % ("FAILED" if errors else "OK"))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

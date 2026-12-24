#!/usr/bin/env python3
"""Check an Altura Kernel for Huawei Y9 2019 build.

Validates:
  * the boot image header (Android boot image, header v0/v1) against the
    expected values in mobile/y9-kernel/bootimg.json;
  * the kernel payload (gzip, its "Linux version" release ends with -altura);
  * the merged kernel .config (SELinux and binder built in, no forced
    permissive, no root injection);
  * kernel-build.json, if given;
  * optionally, that every header field except the kernel payload matches a
    reference image (the community prebuilt shipped in the source tree).

Usage:
  check.py --expected mobile/y9-kernel/bootimg.json --img AlturaKernel-Y9-1.0-JKM.img
           [--config config-4.9.148-altura] [--build-json kernel-build.json]
           [--reference Kirin710_EMUI9.1-....img] [--table compare.md]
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


def check_config(text):
    cfg = parse_config(text)
    errors = []
    for key, want in REQUIRED_CONFIG.items():
        if cfg.get(key) != want:
            errors.append("config %s is %r, expected %r" % (key, cfg.get(key), want))
    for key in FORBIDDEN_CONFIG:
        if cfg.get(key, "n") not in ("n", ""):
            errors.append("config %s must not be set (is %r)" % (key, cfg[key]))
    for key, val in cfg.items():
        if "PERMISSIVE" in key and val in ("y", "m"):
            errors.append("config %s=%s forces permissive SELinux" % (key, val))
    if PERMISSIVE_CMDLINE.search(cfg.get("CONFIG_CMDLINE", "").strip('"')):
        errors.append("CONFIG_CMDLINE forces SELinux permissive/off")
    return errors


def check_release(release, base_version=None):
    errors = []
    if not release:
        return ["kernel release not found"]
    if not release.endswith("-altura"):
        errors.append("kernel release %r does not end with -altura" % release)
    if base_version and not release.startswith(base_version):
        errors.append("kernel release %r is not %s" % (release, base_version))
    return errors


def compare_headers(ours, ref):
    rows = []
    for key in COMPARED_FIELDS + ["kernel_size", "id"]:
        a, b = ours.get(key), ref.get(key)
        payload_field = key in ("kernel_size", "id")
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
        verdict = "yes" if same else ("differs (kernel payload)" if payload else "NO")
        out.append("| %s | `%s` | `%s` | %s |" % (key, _fmt(key, a), _fmt(key, b), verdict))
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--expected", required=True)
    ap.add_argument("--img", required=True)
    ap.add_argument("--config")
    ap.add_argument("--build-json")
    ap.add_argument("--reference")
    ap.add_argument("--table")
    ap.add_argument("--base-version")
    args = ap.parse_args(argv)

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
    errors += check_release(release, args.base_version)
    print("image: %s (%d bytes), kernel release %s" % (args.img, len(data), release))

    if args.config:
        with open(args.config) as f:
            errors += check_config(f.read())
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
    if args.reference:
        with open(args.reference, "rb") as f:
            ref = parse_header(f.read())
        rows = compare_headers(hdr, ref)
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

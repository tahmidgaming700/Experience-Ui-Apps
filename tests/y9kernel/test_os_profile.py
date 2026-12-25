"""Static tests for the "os" profile of the Y9 kernel build (Altura OS Mobile).

Run: python3 -m unittest discover -s tests/y9kernel -v
"""
import gzip
import hashlib
import importlib.util
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CONF = os.path.join(ROOT, "mobile", "y9-kernel")
SCRIPTS = os.path.join(ROOT, "scripts", "y9-kernel")
PROFILES = os.path.join(CONF, "profiles")
OS_FRAGMENT = os.path.join(CONF, "config", "os.fragment")
ALTURA_FRAGMENT = os.path.join(CONF, "config", "altura.fragment")
OS_SERIES = os.path.join(CONF, "patches", "os.series")
BOOTIMG = os.path.join(CONF, "bootimg.json")
BOOTIMG_OS = os.path.join(CONF, "bootimg-os.json")
ALLOW = os.path.join(CONF, "halium-check-allow.txt")
CHECKER = os.path.join(SCRIPTS, "check-kernel-config")
BUILD = os.path.join(SCRIPTS, "build.sh")
sys.dont_write_bytecode = True

PROFILE_KEYS = ("FRAGMENTS", "SERIES", "BOOTIMG_JSON", "OUTPUT_IMAGE", "EXPECT_RELEASE_SUFFIX",
                "CHECK_PROFILE", "NEEDS_INITRAMFS", "CHANGES_NAME", "VERSION")
OS_CMDLINE = ("console=tty0 printk.devkmsg=on systemd.unified_cgroup_hierarchy=0 "
              "SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1")
NVE_URL = ("https://raw.githubusercontent.com/if-kurt/kara-kutu/dd07fb416bd41fad5562e24c78d547ebd64843a0"
           "/kernel-4.9/patches/0003-mtd-hisi_nve-refuse-all-NV-writes-read-only-NV-for-K.patch")
NVE_SHA256 = "eb4c8f31d16e437ecb82a35c94f53638849551067f51db0c2c931b91ef1edf91"


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def load_kv(path):
    """Read KEY=VALUE lines exactly as build.sh does (no shell evaluation)."""
    out = {}
    for line in read(path).splitlines():
        m = re.match(r"^([A-Z0-9_]+)=(.*)$", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fragment_lines(text):
    """(key, line) for every option line of a fragment, in order."""
    out = []
    for line in text.splitlines():
        m = re.match(r"^(CONFIG_[A-Za-z0-9_]+)=", line) or \
            re.match(r"^# (CONFIG_[A-Za-z0-9_]+) is not set$", line)
        if m:
            out.append((m.group(1), line))
    return out


def effective(*texts):
    """The last fragment wins for a key (build.sh's rule)."""
    eff = {}
    for t in texts:
        for key, line in fragment_lines(t):
            eff[key] = line
    return eff


def series(path):
    return [l.split("#")[0].strip() for l in read(path).splitlines() if l.split("#")[0].strip()]


def newc(entries):
    """A small newc cpio: entries are (name, mode, data, rdevmajor, rdevminor)."""
    out = b""
    for ino, (name, mode, data, rmaj, rmin) in enumerate(entries + [("TRAILER!!!", 0, b"", 0, 0)], 1):
        nb = name.encode() + b"\0"
        hdr = "070701" + "".join("%08X" % v for v in (
            ino, mode, 0, 0, 1, 0, len(data), 0, 0, rmaj, rmin, len(nb), 0))
        rec = hdr.encode() + nb
        rec += b"\0" * ((4 - len(rec) % 4) % 4) + data
        rec += b"\0" * ((4 - len(rec) % 4) % 4)
        out += rec
    return out


GOOD_CPIO_ENTRIES = [("dev", 0o40755, b"", 0, 0), ("dev/console", 0o20600, b"", 5, 1),
                     ("root", 0o40700, b"", 0, 0), ("init", 0o100755, b"#!/bin/sh\n", 0, 0)]


def lz4_legacy_literals(raw):
    """An lz4 legacy stream with literal-only blocks (valid lz4, no compression)."""
    out = b"\x02\x21\x4c\x18"
    for i in range(0, len(raw), 1 << 20):
        chunk = raw[i:i + (1 << 20)]
        n = len(chunk)
        tok = bytearray()
        if n >= 15:
            tok.append(0xF0)
            rest = n - 15
            while rest >= 255:
                tok.append(255)
                rest -= 255
            tok.append(rest)
        else:
            tok.append(n << 4)
        block = bytes(tok) + chunk
        out += struct.pack("<I", len(block)) + block
    return out


def os_version_field(version, patch):
    a, b, c = (int(x) for x in version.split("."))
    y, m = (int(x) for x in patch.split("-")[:2])
    return (((a << 14) | (b << 7) | c) << 11) | (((y - 2000) << 4) | m)


def make_image(expected, kernel, cmdline=None):
    page = expected["page_size"]
    hdr = struct.pack(
        "<8s10I16s512s32s1024s", b"ANDROID!", len(kernel), expected["kernel_addr"], 0,
        expected["ramdisk_addr"], 0, expected["second_addr"], expected["tags_addr"], page,
        expected["header_version"], os_version_field(expected["os_version"], expected["os_patch_level"]),
        expected["board"].encode(), (cmdline or expected["cmdline"]).encode(), b"\1" * 32, b"")
    hdr += struct.pack("<IQI", 0, 0, expected["header_size"])

    def pad(b):
        return b + b"\0" * ((page - len(b) % page) % page)
    return pad(hdr) + pad(kernel)


def good_os_config():
    lines = []
    check = load_module("y9check_cfg", "check.py")
    for key, val in check.OS_REQUIRED_CONFIG.items():
        lines.append("%s=%s" % (key, val))
    for key in check.OS_FORBIDDEN_CONFIG + check.RO_LSM_OPTIONS:
        lines.append("# %s is not set" % key)
    lines.append('CONFIG_CMDLINE="%s"' % OS_CMDLINE)
    lines.append('CONFIG_INITRAMFS_SOURCE="altura-initramfs.cpio"')
    return "\n".join(lines) + "\n"


class ProfileTest(unittest.TestCase):
    def test_both_profiles_have_every_key(self):
        for name in ("android", "os"):
            p = load_kv(os.path.join(PROFILES, name + ".conf"))
            for key in PROFILE_KEYS:
                self.assertTrue(p.get(key), "%s.conf: %s" % (name, key))
            self.assertIn(p["NEEDS_INITRAMFS"], ("0", "1"))
            for f in p["FRAGMENTS"].split():
                self.assertTrue(os.path.isfile(os.path.join(CONF, f)), f)
            for key in ("SERIES", "BOOTIMG_JSON"):
                self.assertTrue(os.path.isfile(os.path.join(CONF, p[key])), p[key])
            self.assertEqual(p["CHECK_PROFILE"], name)

    def test_no_shell_syntax_in_profiles(self):
        for name in ("android", "os"):
            for line in read(os.path.join(PROFILES, name + ".conf")).splitlines():
                if line and not line.startswith("#"):
                    self.assertRegex(line, r"^[A-Z0-9_]+=[^$`;|&<>()]*$", line)

    def test_android_profile_is_1_0(self):
        p = load_kv(os.path.join(PROFILES, "android.conf"))
        lock = load_kv(os.path.join(CONF, "kernel.lock"))
        self.assertEqual(p["FRAGMENTS"], "config/altura.fragment")
        self.assertEqual(p["SERIES"], "patches/series")
        self.assertEqual(p["BOOTIMG_JSON"], "bootimg.json")
        self.assertEqual(p["OUTPUT_IMAGE"], "AlturaKernel-Y9-1.0-JKM.img")
        self.assertEqual(p["OUTPUT_IMAGE"], lock["OUTPUT_IMAGE"])
        self.assertEqual(p["EXPECT_RELEASE_SUFFIX"], "-altura")
        self.assertEqual(p["NEEDS_INITRAMFS"], "0")
        self.assertEqual(p["CHANGES_NAME"], "altura-y9-kernel-1.0-changes.tar.gz")
        self.assertEqual(p["VERSION"], lock["ALTURA_KERNEL_VERSION"])
        self.assertEqual(series(os.path.join(CONF, "patches", "series")), [])

    def test_android_profile_yields_1_0_mkbootimg_arguments(self):
        check = load_module("y9check_args", "check.py")
        args = check.mkbootimg_args(json.loads(read(BOOTIMG)))
        e = json.loads(read(BOOTIMG))
        self.assertEqual(args, [
            "--base", "0x0", "--cmdline", e["cmdline"],
            "--tags_offset", "0x07a00000", "--kernel_offset", "0x00080000",
            "--ramdisk_offset", "0x07c00000", "--second_offset", "0x00f00000",
            "--pagesize", "2048", "--board", "", "--header_version", "1",
            "--os_version", "9", "--os_patch_level", "2019-05-05"])
        r = subprocess.run(["python3", "-I", os.path.join(SCRIPTS, "check.py"), "--print-mkargs", BOOTIMG],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), args)

    def test_os_profile(self):
        p = load_kv(os.path.join(PROFILES, "os.conf"))
        self.assertEqual(p["FRAGMENTS"].split(), ["config/altura.fragment", "config/os.fragment"])
        self.assertEqual(p["SERIES"], "patches/os.series")
        self.assertEqual(p["BOOTIMG_JSON"], "bootimg-os.json")
        self.assertEqual(p["OUTPUT_IMAGE"], "AlturaOS-Mobile-Y9-1.0-kernel.img")
        self.assertEqual(p["EXPECT_RELEASE_SUFFIX"], "-altura-os")
        self.assertEqual(p["NEEDS_INITRAMFS"], "1")
        self.assertEqual(p["CHANGES_NAME"], "altura-y9-os-1.0-changes.tar.gz")
        self.assertEqual(p["VERSION"], "1.0")

    def test_build_sh_reads_profiles(self):
        t = read(BUILD)
        self.assertIn("Y9_PROFILE:-android", t)
        self.assertIn("INITRAMFS_CPIO", t)
        self.assertIn("profiles/$PROFILE.conf", t)
        self.assertIn('"${FRAGMENTS[@]}"', t)
        self.assertIn("initramfs_data.cpio.*", t)
        self.assertIn("02214c18", t)
        self.assertIn("embedded-initramfs.$INITRAMFS_COMPRESSION", t)
        self.assertIn("System.map", t)
        self.assertIn("command -v lz4", t)
        self.assertIn("EXPECT_COMPRESSION", t)
        self.assertIn('--profile "${P[CHECK_PROFILE]}"', t)
        self.assertNotIn("eval", re.sub(r"(?m)#.*$", "", t))


class FragmentTest(unittest.TestCase):
    def setUp(self):
        self.os = read(OS_FRAGMENT)
        self.altura = read(ALTURA_FRAGMENT)

    def test_precedence_last_wins(self):
        eff = effective(self.altura, self.os)
        self.assertEqual(eff["CONFIG_LOCALVERSION"], 'CONFIG_LOCALVERSION="-altura-os"')
        self.assertEqual(eff["CONFIG_SECURITY_SELINUX_DISABLE"], "CONFIG_SECURITY_SELINUX_DISABLE=y")
        # altura.fragment alone still gives the 1.0 values
        eff1 = effective(self.altura)
        self.assertEqual(eff1["CONFIG_LOCALVERSION"], 'CONFIG_LOCALVERSION="-altura"')
        self.assertEqual(eff1["CONFIG_SECURITY_SELINUX_DISABLE"], "# CONFIG_SECURITY_SELINUX_DISABLE is not set")

    def test_precedence_helper(self):
        a = "CONFIG_A=y\n# CONFIG_B is not set\n"
        b = "# CONFIG_A is not set\nCONFIG_B=m\n"
        self.assertEqual(effective(a, b), {"CONFIG_A": "# CONFIG_A is not set", "CONFIG_B": "CONFIG_B=m"})
        self.assertEqual(effective(b, a), {"CONFIG_A": "CONFIG_A=y", "CONFIG_B": "# CONFIG_B is not set"})

    def test_d3_additions(self):
        lines = set(self.os.splitlines())
        for want in ('CONFIG_LOCALVERSION="-altura-os"',
                     "CONFIG_SECURITY_SELINUX_DISABLE=y",
                     "# CONFIG_HISI_SELINUX_PROT is not set",
                     "# CONFIG_HISI_RO_LSM_HOOKS is not set",
                     "# CONFIG_HISI_SELINUX_EBITMAP_RO is not set",
                     "# CONFIG_RTC_SYSTOHC is not set",
                     "CONFIG_EMBEDDED_INITRAMFS_OVERRIDES_SKIP=y",
                     "CONFIG_LOG_BUF_SHIFT=20",
                     'CONFIG_CMDLINE="%s"' % OS_CMDLINE,
                     "CONFIG_CMDLINE_EXTEND=y",
                     "# CONFIG_CMDLINE_FROM_BOOTLOADER is not set",
                     "# CONFIG_CMDLINE_FORCE is not set",
                     "CONFIG_RD_GZIP=y", "CONFIG_RD_LZ4=y"):
            self.assertIn(want, lines, want)

    def test_halium_part(self):
        eff = effective(self.os)
        for key in ("CONFIG_NAMESPACES", "CONFIG_SYSVIPC", "CONFIG_DEVTMPFS", "CONFIG_FHANDLE",
                    "CONFIG_VT", "CONFIG_CGROUP_DEVICE", "CONFIG_PSTORE_RAM", "CONFIG_IKCONFIG_PROC"):
            self.assertEqual(eff[key], key + "=y", key)
        for key in ("CONFIG_CGROUP_PIDS", "CONFIG_NETLABEL", "CONFIG_NETFILTER_XT_MATCH_OWNER",
                    "CONFIG_ANDROID_PARANOID_NETWORK", "CONFIG_FW_LOADER_USER_HELPER"):
            self.assertEqual(eff[key], "# %s is not set" % key, key)
        self.assertGreaterEqual(len(fragment_lines(self.os)), 138 + 14)

    def test_no_initramfs_compression_anywhere(self):
        paths = [OS_FRAGMENT, ALTURA_FRAGMENT, BUILD, os.path.join(SCRIPTS, "check.py")]
        for p in paths:
            for line in read(p).splitlines():
                self.assertFalse(re.match(r"^\s*(# )?CONFIG_INITRAMFS_COMPRESSION", line), p + ": " + line)
            self.assertNotRegex(read(p), r"(?m)^[^#\n]*CONFIG_INITRAMFS_COMPRESSION\w*=", p)

    def test_no_initramfs_source_in_fragments(self):
        # generated by build.sh from INITRAMFS_CPIO, never a fixed host path
        for p in (OS_FRAGMENT, ALTURA_FRAGMENT):
            self.assertNotRegex(read(p), r"(?m)^CONFIG_INITRAMFS_SOURCE=")
        self.assertIn('CONFIG_INITRAMFS_SOURCE=\\"$INITRAMFS_SOURCE\\"', read(BUILD))
        self.assertIn("INITRAMFS_SOURCE=altura-initramfs.cpio", read(BUILD))

    def test_no_permissive_or_ksu(self):
        self.assertNotRegex(self.os, r"(?m)^CONFIG_\w*PERMISSIVE\w*=y")
        self.assertNotRegex(self.os, r"(?m)^CONFIG_KSU")
        self.assertNotRegex(self.os, r"selinux=0|enforcing=0|security=")


class PatchTest(unittest.TestCase):
    def test_os_series_order(self):
        self.assertEqual(series(OS_SERIES), [
            "0001-init-run-built-in-initramfs-despite-skip_initramfs.patch",
            "0002-mtd-hisi_nve-refuse-all-NV-writes.patch"])
        for name in series(OS_SERIES):
            path = os.path.join(CONF, "patches", name)
            self.assertTrue(os.path.isfile(path), name)
            self.assertIn("why", read(path)[:3000].lower(), name)

    def test_0001_adds_option_default_n(self):
        t = read(os.path.join(CONF, "patches", series(OS_SERIES)[0]))
        self.assertIn("+config EMBEDDED_INITRAMFS_OVERRIDES_SKIP", t)
        self.assertIn("+\tdefault n", t)
        self.assertIn("+#ifdef CONFIG_EMBEDDED_INITRAMFS_OVERRIDES_SKIP", t)
        self.assertIn("--- a/init/initramfs.c", t)

    def test_0002_vendored_unchanged_with_source(self):
        path = os.path.join(CONF, "patches", series(OS_SERIES)[1])
        t = read(path)
        head = t.split("\nFrom ", 1)[0]
        self.assertIn(NVE_URL, head)
        self.assertIn(NVE_SHA256, head)
        self.assertIn("GPL-2.0", head)
        with open(path, "rb") as f:
            raw = f.read()
        body = raw[raw.index(b"\nFrom ") + 1:]
        self.assertTrue(body.startswith(b"From d8bc7451d0825589cd69461bffe5164fa4e3cd54 "))
        self.assertIn(b"\nFrom: Kara Kutu <kk@localhost>\n", body)
        self.assertEqual(hashlib.sha256(body).hexdigest(), NVE_SHA256)

    def test_optional_patch_not_in_any_series(self):
        opt = os.path.join(CONF, "patches", "optional", "0001-sched-tune-stubs-without-schedtune.patch")
        self.assertTrue(os.path.isfile(opt))
        self.assertIn("why", read(opt)[:2000].lower())
        for s in ("series", "os.series"):
            self.assertNotIn("sched-tune", read(os.path.join(CONF, "patches", s)))


class BootimgOsTest(unittest.TestCase):
    def test_header_values(self):
        a = json.loads(read(BOOTIMG))
        o = json.loads(read(BOOTIMG_OS))
        for key in a:
            if key in ("_comment", "output", "cmdline"):
                continue
            self.assertEqual(o[key], a[key], key)
        self.assertEqual(o["output"], "AlturaOS-Mobile-Y9-1.0-kernel.img")
        self.assertEqual(o["cmdline"], a["cmdline"] + " ignore_loglevel log_buf_len=4M printk.devkmsg=on")
        self.assertIn("androidboot.selinux=enforcing", o["cmdline"].split())
        self.assertEqual(o["max_image_size"], 25165824)
        self.assertEqual(o["warn_image_size"], 20971520)
        self.assertEqual(o["max_decompressed_image_size"], 104857600)
        self.assertEqual((o["os_version"], o["os_patch_level"]), ("9.0.0", "2019-05"))
        self.assertLess(len(o["cmdline"]), 512)


class CheckOsTest(unittest.TestCase):
    def setUp(self):
        self.check = load_module("y9check_os", "check.py")
        self.expected = json.loads(read(BOOTIMG_OS))

    def test_good_config(self):
        self.assertEqual(self.check.check_config(good_os_config(), "os"), [])

    def test_bad_configs(self):
        good = good_os_config()
        bad_cases = [
            good.replace("# CONFIG_HISI_RO_LSM_HOOKS is not set", "CONFIG_HISI_RO_LSM_HOOKS=y"),
            good.replace("# CONFIG_HISI_SELINUX_PROT is not set", "CONFIG_HISI_SELINUX_PROT=y"),
            good.replace("# CONFIG_HISI_SELINUX_EBITMAP_RO is not set", "CONFIG_HISI_SELINUX_EBITMAP_RO=y"),
            good.replace("# CONFIG_RTC_SYSTOHC is not set", "CONFIG_RTC_SYSTOHC=y"),
            good.replace("# CONFIG_CMDLINE_FORCE is not set", "CONFIG_CMDLINE_FORCE=y"),
            good.replace("# CONFIG_CGROUP_PIDS is not set", "CONFIG_CGROUP_PIDS=y"),
            good.replace("CONFIG_SECURITY_SELINUX_DISABLE=y", "# CONFIG_SECURITY_SELINUX_DISABLE is not set"),
            good.replace("CONFIG_EMBEDDED_INITRAMFS_OVERRIDES_SKIP=y", ""),
            good.replace("CONFIG_RD_LZ4=y", "# CONFIG_RD_LZ4 is not set"),
            good.replace('CONFIG_LOCALVERSION="-altura-os"', 'CONFIG_LOCALVERSION="-altura"'),
            good.replace(OS_CMDLINE, "console=tty0"),
            good.replace('"altura-initramfs.cpio"', '"/home/runner/work/x/initramfs.cpio"'),
            good.replace('"altura-initramfs.cpio"', '""'),
            good + "CONFIG_SECURITY_SELINUX_ALWAYS_PERMISSIVE=y\n",
            good + "CONFIG_KSU=y\n",
        ]
        for i, text in enumerate(bad_cases):
            self.assertTrue(self.check.check_config(text, "os"), "case %d should fail" % i)

    def test_fallback_initramfs_source_allowed(self):
        text = good_os_config().replace('"altura-initramfs.cpio"',
                                        '"/tmp/altura-y9-initramfs/altura-initramfs.cpio"')
        self.assertEqual(self.check.check_config(text, "os"), [])

    def test_ro_lsm_forbidden_in_android_profile_when_disable_on(self):
        text = "\n".join(["CONFIG_SECURITY=y", "CONFIG_SECURITY_SELINUX=y",
                          "CONFIG_DEFAULT_SECURITY_SELINUX=y", "CONFIG_ANDROID_BINDER_IPC=y",
                          'CONFIG_LOCALVERSION="-altura"', "CONFIG_SECURITY_SELINUX_DISABLE=y",
                          "CONFIG_HISI_RO_LSM_HOOKS=y"])
        errs = self.check.check_config(text, "android")
        self.assertTrue(any("HISI_RO_LSM_HOOKS" in e for e in errs), errs)

    def test_android_profile_unchanged(self):
        # the 1.0 rules: SELinux disable forbidden, LOCALVERSION -altura
        good = "\n".join(["CONFIG_SECURITY=y", "CONFIG_SECURITY_SELINUX=y",
                          "CONFIG_DEFAULT_SECURITY_SELINUX=y", "CONFIG_ANDROID_BINDER_IPC=y",
                          'CONFIG_LOCALVERSION="-altura"', "# CONFIG_SECURITY_SELINUX_DISABLE is not set",
                          "CONFIG_HISI_RO_LSM_HOOKS=y", 'CONFIG_CMDLINE=""'])
        self.assertEqual(self.check.check_config(good), [])
        self.assertTrue(self.check.check_config(good.replace(
            "# CONFIG_SECURITY_SELINUX_DISABLE is not set", "CONFIG_SECURITY_SELINUX_DISABLE=y")))
        self.assertTrue(self.check.check_config(good_os_config(), "android"))

    def test_release(self):
        self.assertEqual(self.check.check_release("4.9.148-altura-os", "4.9.148", "-altura-os"), [])
        self.assertTrue(self.check.check_release("4.9.148-altura", "4.9.148", "-altura-os"))
        self.assertTrue(self.check.check_release("4.9.148-x-altura-os", "4.9.148", "-altura-os"))
        self.assertTrue(self.check.check_release("4.9.148-altura-os", "4.9.148"))
        self.assertEqual(self.check.check_release("4.9.148-altura", "4.9.148"), [])

    def test_os_header(self):
        data = make_image(self.expected, gzip.compress(b"x"))
        hdr = self.check.parse_header(data)
        self.assertEqual(self.check.check_header(hdr, self.expected, len(data)), [])
        self.assertEqual(self.check.check_os_header(hdr, len(data), self.expected), [])
        bad = make_image(self.expected, gzip.compress(b"x"),
                         cmdline=json.loads(read(BOOTIMG))["cmdline"])
        self.assertTrue(self.check.check_os_header(self.check.parse_header(bad), len(bad)))
        self.assertTrue(self.check.check_os_header(hdr, 25165824 + 2048))
        self.assertEqual(self.check.check_os_header(hdr, 25165824), [])

    def test_lz4_decoder(self):
        raw = os.urandom(3000) + b"A" * 70000 + bytes(range(256)) * 50
        self.assertEqual(self.check.lz4_legacy_decompress(lz4_legacy_literals(raw)), raw)
        # a block with an overlapping match: literal "ab", then copy 10 bytes at offset 2
        block = bytes([0x26]) + b"ab" + struct.pack("<H", 2)
        # last sequence must be literals only: add token with 1 literal
        block += bytes([0x10]) + b"Z"
        stream = b"\x02\x21\x4c\x18" + struct.pack("<I", len(block)) + block
        self.assertEqual(self.check.lz4_legacy_decompress(stream), b"ab" + b"abababababab"[:10] + b"Z")

    def test_lz4_tool_roundtrip_if_installed(self):
        import shutil
        if not shutil.which("lz4"):
            self.skipTest("lz4 tool not installed")
        raw = newc(GOOD_CPIO_ENTRIES) + os.urandom(20000) + b"\0" * 300000
        r = subprocess.run(["lz4", "-l", "-9", "-c"], input=raw, capture_output=True)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.check.lz4_legacy_decompress(r.stdout), raw)

    def test_embedded_initramfs_rules(self):
        cpio = newc(GOOD_CPIO_ENTRIES)
        emb = gzip.compress(cpio)
        image = b"\0" * 100 + emb + b"\0" * 100
        self.assertEqual(self.check.check_embedded_initramfs(emb, cpio, image), [])
        emb4 = lz4_legacy_literals(cpio)
        self.assertEqual(self.check.check_embedded_initramfs(emb4, cpio, b"x" + emb4), [])
        # not in the kernel Image
        self.assertTrue(self.check.check_embedded_initramfs(emb, cpio, b"\0" * 300))
        # decompresses to something else
        self.assertTrue(self.check.check_embedded_initramfs(emb, cpio + b"\0" * 4, image))
        # unknown format
        self.assertTrue(self.check.check_embedded_initramfs(b"BZh9" + cpio, cpio, None))
        # modules and the plan B marker are refused
        for extra in (("lib/modules/x.ko", 0o100644, b"\0", 0, 0),
                      ("altura/etc/planb", 0o100644, b"", 0, 0)):
            bad = newc(GOOD_CPIO_ENTRIES + [extra])
            self.assertTrue(self.check.check_embedded_initramfs(gzip.compress(bad), bad, None), extra[0])
        # no /init
        noinit = newc(GOOD_CPIO_ENTRIES[:3])
        self.assertTrue(self.check.check_embedded_initramfs(gzip.compress(noinit), noinit, None))

    def test_cli_os_profile(self):
        check_py = os.path.join(SCRIPTS, "check.py")
        cpio = newc(GOOD_CPIO_ENTRIES)
        emb = gzip.compress(cpio, mtime=0)
        kernel = gzip.compress(b"\0" * 64 + b"Linux version 4.9.148-altura-os (altura@altura-build) #1\0"
                               + emb + b"\0" * 64)
        with tempfile.TemporaryDirectory() as d:
            paths = {n: os.path.join(d, n) for n in ("a.img", "e.gz", "i.cpio", "config", "kb.json")}
            with open(paths["a.img"], "wb") as f:
                f.write(make_image(self.expected, kernel))
            with open(paths["e.gz"], "wb") as f:
                f.write(emb)
            with open(paths["i.cpio"], "wb") as f:
                f.write(cpio)
            with open(paths["config"], "w") as f:
                f.write(good_os_config())
            with open(paths["kb.json"], "w") as f:
                json.dump({"kernel_release": "4.9.148-altura-os", "boot_tested": False, "profile": "os",
                           "source": {}, "toolchain": {}, "config_sha256": "0", "image": {},
                           "initramfs": {"sha256": hashlib.sha256(cpio).hexdigest(), "size": len(cpio)},
                           "initramfs_compression": "gz",
                           "initramfs_source": "altura-initramfs.cpio"}, f)
            base = ["python3", "-I", check_py, "--expected", BOOTIMG_OS, "--img", paths["a.img"],
                    "--profile", "os", "--base-version", "4.9.148", "--config", paths["config"],
                    "--build-json", paths["kb.json"], "--reference", paths["a.img"]]
            r = subprocess.run(base + ["--embedded-initramfs", paths["e.gz"],
                                       "--initramfs-cpio", paths["i.cpio"]], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            # the android profile refuses this image (release suffix, config)
            r = subprocess.run(["python3", "-I", check_py, "--expected", BOOTIMG_OS, "--img", paths["a.img"],
                                "--config", paths["config"]], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            # a different cpio fails
            with open(paths["i.cpio"], "ab") as f:
                f.write(b"\0" * 4)
            r = subprocess.run(base + ["--embedded-initramfs", paths["e.gz"],
                                       "--initramfs-cpio", paths["i.cpio"]], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)


class HaliumCheckTest(unittest.TestCase):
    def setUp(self):
        self.hc = load_module("y9halium", "halium_check.py")

    def test_allow_list_format(self):
        allow = self.hc.parse_allow(read(ALLOW))
        self.assertGreaterEqual(len(allow), 40)
        for opt, reason in allow.items():
            self.assertRegex(opt, r"^CONFIG_[A-Z0-9_]+$")
            self.assertGreater(len(reason), 10, opt)
        for line in read(ALLOW).splitlines():
            if line and not line.startswith("#"):
                self.assertRegex(line, r"^CONFIG_[A-Z0-9_]+ {2,}\S")
        # the os config turns SELinux disable on: it is not an expected finding
        self.assertNotIn("CONFIG_SECURITY_SELINUX_DISABLE", allow)

    def test_allow_list_parser_rejects_bad_lines(self):
        for bad in ("CONFIG_X reason with one space", "CONFIG_X", "X  reason", "CONFIG_X  a\nCONFIG_X  b"):
            with self.assertRaises(ValueError):
                self.hc.parse_allow(bad)

    def test_vendored_checker_is_pinned(self):
        got = hashlib.sha256(self.hc.upstream_bytes(CHECKER)).hexdigest()
        self.assertEqual(got, self.hc.UPSTREAM_SHA256)
        head = read(CHECKER)[:2000]
        self.assertIn("8656205f5fe4cd5a34cc12b9c1bf0d02945586e4", head)
        self.assertIn("Apache License 2.0", head)

    def test_findings_and_compare(self):
        out = ("\x1b[32m CONFIG_A is already set\n"
               "\x1b[31m CONFIG_B is not set, set it\n"
               "\x1b[31m CONFIG_C is set, unset it\n"
               "\x1b[31m \n\nConfig file checked, found 2 errors that I did not fix.\n")
        findings = self.hc.parse_findings(out)
        self.assertEqual([o for o, _ in findings], ["CONFIG_B", "CONFIG_C"])
        new, stale = self.hc.compare(findings, {"CONFIG_B": "r", "CONFIG_D": "r"})
        self.assertEqual([o for o, _ in new], ["CONFIG_C"])
        self.assertEqual(stale, ["CONFIG_D"])

    def test_run_on_synthetic_config(self):
        # every Halium option missing: the run must fail with new findings
        with tempfile.TemporaryDirectory() as d:
            cfg = os.path.join(d, "config")
            with open(cfg, "w") as f:
                f.write("CONFIG_IKCONFIG=y\n")
            r = subprocess.run(["python3", "-I", os.path.join(SCRIPTS, "halium_check.py"),
                                "--config", cfg, "--out", os.path.join(d, "out.txt")],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("NEW", read(os.path.join(d, "out.txt")))


class LintTest(unittest.TestCase):
    def test_new_python_compiles(self):
        for f in ("check.py", "halium_check.py"):
            r = subprocess.run(["python3", "-m", "py_compile", os.path.join(SCRIPTS, f)],
                               capture_output=True, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                                                                        PYTHONPYCACHEPREFIX=tempfile.gettempdir()))
            self.assertEqual(r.returncode, 0, f + r.stderr)

    def test_bash_syntax(self):
        for f in ("build.sh", "check-kernel-config"):
            r = subprocess.run(["bash", "-n", os.path.join(SCRIPTS, f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f + r.stderr)

    def test_no_scratch_paths_or_ai_names(self):
        paths = [os.path.join(PROFILES, "android.conf"), os.path.join(PROFILES, "os.conf"), OS_FRAGMENT,
                 OS_SERIES, BOOTIMG_OS, ALLOW, CHECKER, BUILD, os.path.join(SCRIPTS, "check.py"),
                 os.path.join(SCRIPTS, "halium_check.py")]
        for name in series(OS_SERIES):
            paths.append(os.path.join(CONF, "patches", name))
        # the words are built from parts so that this file does not hold them
        banned = ["/tmp/" + "cla" + "ude", "scratch" + "pad", "anth" + "ropic"]
        for p in paths:
            text = read(p).lower()
            for word in banned:
                self.assertNotIn(word, text, p)


if __name__ == "__main__":
    unittest.main()

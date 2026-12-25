"""Tests of the Altura OS Mobile (Y9) initramfs (design 5.2 acceptance, D4, D10 L2/L3).

Static rules on /init, lib/*.sh and the exitrd, the cpio list and pins, the deterministic cpio
writer, the plan-B image packer, and unit tests of the sh functions run under dash (and busybox
sh when present) against fake /sys, /proc and /dev trees.

Run: python3 -m unittest discover -s tests/y9os -p 'test_initramfs.py' -v
Optional: Y9OS_INITRAMFS_CPIO=<built cpio> also checks a built archive.
"""
import gzip
import hashlib
import importlib.util
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
IDIR = os.path.join(ROOT, "mobile", "y9-os", "initramfs")
LIB = os.path.join(IDIR, "lib")
SCRIPTS = os.path.join(ROOT, "scripts", "y9-os")
SH_FILES = ["init", "shutdown"] + ["lib/" + f for f in ("common.sh", "blockdev.sh", "store.sh",
                                                          "android.sh", "usbnet.sh", "rescue.sh",
                                                          "charger.sh")]
SHA256 = re.compile(r"^[0-9a-f]{64}$")
sys.dont_write_bytecode = True


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mkcpio = _load("mkcpio", os.path.join(SCRIPTS, "mkcpio.py"))


def read(rel):
    with open(os.path.join(IDIR, rel), encoding="utf-8") as fh:
        return fh.read()


def code_lines(rel):
    """(lineno, line) of shell code with comments removed (a # after whitespace or at start)."""
    out = []
    for i, line in enumerate(read(rel).splitlines(), 1):
        stripped = re.sub(r"(^|\s)#.*$", "", line)
        if stripped.strip():
            out.append((i, stripped))
    return out


def all_code():
    for rel in SH_FILES:
        for i, line in code_lines(rel):
            yield rel, i, line


class StaticRules(unittest.TestCase):
    def test_files_exist(self):
        for rel in SH_FILES + ["files.txt", "pins.txt", "test-modules.txt",
                               "src/altura-reboot.c"]:
            self.assertTrue(os.path.isfile(os.path.join(IDIR, rel)), rel)
        self.assertTrue(read("init").startswith("#!/altura/bin/sh\n"))
        self.assertTrue(read("shutdown").startswith("#!/bin/sh\n"))

    def test_no_console_reference(self):
        for rel in SH_FILES:
            self.assertNotIn("/dev/console", read(rel), rel)

    def test_forbidden_tools(self):
        bad = re.compile(r"\b(mkfs[\w.]*|mke2fs|resize2fs|fsck\.f2fs|blkid|mountpoint|"
                         r"disable_roll_forward|norecovery|blkdiscard|sgdisk|parted|fdisk)\b")
        for rel, i, line in all_code():
            self.assertIsNone(bad.search(line), f"{rel}:{i}: {line.strip()}")

    def test_no_fastboot_command(self):
        cmd = re.compile(r"(^|[;&|(]|\bthen|\bdo|\belse)\s*fastboot\s+[a-z-]")
        for rel, i, line in all_code():
            self.assertIsNone(cmd.search(line), f"{rel}:{i}: {line.strip()}")

    def test_e2fsck_only_on_images(self):
        runs = [(r, i, ln) for r, i, ln in all_code() if "$E2FSCK_RUN" in ln and "=" not in ln]
        self.assertEqual(len(runs), 1, runs)
        calls = [(r, i, ln) for r, i, ln in all_code()
                 if re.search(r"(^|\s)e2fsck_img\s", ln) and "()" not in ln]
        self.assertGreaterEqual(len(calls), 2)
        for r, i, ln in calls:
            self.assertRegex(ln.strip(), r'e2fsck_img "\$ADIR/(rootfs|home)\.img"$', f"{r}:{i}")
        init = read("init")
        self.assertIn("*/rootfs.img | */home.img) ;;", init)
        self.assertNotRegex(init, r"e2fsck[^\n]*/dev/")

    def test_mounts_name_the_type(self):
        for rel, i, line in all_code():
            for m in re.finditer(r"(^|[;&|]|\bthen|\bdo|\bif|!)\s*mount\s+([^;&|]*)", line):
                args = m.group(2)
                if re.match(r"--(bind|move|make-rprivate)", args) or "remount" in args:
                    continue
                self.assertRegex(args, r"(^|\s)-t\s", f"{rel}:{i}: {line.strip()}")

    def test_dd_never_writes(self):
        for rel, i, line in all_code():
            if re.search(r"(^|[;&|(]|\s)dd\s", line):
                self.assertNotIn("of=", line, f"{rel}:{i}")
                self.assertIn("if=", line, f"{rel}:{i}")

    def test_setrw_only_in_userdata_probe(self):
        for rel in SH_FILES:
            text = read(rel)
            for m in re.finditer(r"blockdev --setrw", text):
                self.assertEqual(rel, "lib/store.sh", "setrw outside store.sh")
                start = text.rfind("\nprobe_userdata() {", 0, m.start())
                end = text.find("\n}\n", start + 1)
                self.assertTrue(start != -1 and m.start() < end, "setrw outside probe_userdata")
        self.assertEqual(read("lib/store.sh").count("blockdev --setrw"), 2)

    def test_reboot_never_recovery(self):
        for rel, i, line in all_code():
            if "altura-reboot" in line:
                self.assertNotIn("recovery", line, f"{rel}:{i}")
        self.assertIn("altura-reboot restart bootloader", read("lib/rescue.sh"))
        self.assertIn("altura-reboot restart bootloader", read("init"))

    def test_no_eng_and_planb_only_read(self):
        for rel in SH_FILES:
            self.assertNotRegex(read(rel), r"(^|\s)/eng\b")
        init = read("init")
        self.assertIn("[ ! -e /altura/etc/planb ]", init)
        for rel, i, line in all_code():
            if "planb" in line:
                self.assertNotRegex(line, r">\s*\S*planb", f"{rel}:{i}")

    def test_switch_root_ignores_init_arg(self):
        init = read("init")
        self.assertIn('exec switch_root "$NEWROOT" /sbin/init', init)
        self.assertNotRegex(init, r"cmdarg init\b")

    def test_marker_keys(self):
        text = "".join(read(r) for r in SH_FILES)
        for key in ("start", "cmdline_skip", "cmdline_len", "recovery_guard", "charger",
                    "selinux", "userdata", "vendor", "odm", "sdcard", "ro_parts", "misc_bcb",
                    "userdata_probe", "store", "logs", "mode", "rootfs_fsck", "rootfs", "home",
                    "android", "switch_root", "rescue", "rescue_timeout", "panic"):
            self.assertRegex(text, r"mark %s\b" % key, key)

    def test_boot_env_keys(self):
        init = read("init")
        for key in ("ALTURA_INITRAMFS_VERSION", "ALTURA_BOOT_SEQ", "ALTURA_BOOT_COUNT",
                    "ALTURA_BOOT_MODE", "ALTURA_MODE_REASON", "ALTURA_STORE",
                    "ALTURA_STORE_KIND", "ALTURA_STORE_DEV", "ALTURA_STORE_FSTYPE",
                    "ALTURA_USERDATA", "ALTURA_LOGDIR", "ALTURA_HOME", "ALTURA_VENDOR_DEV",
                    "ALTURA_VENDOR_FSTYPE", "ALTURA_ODM_DEV", "ALTURA_SELINUX",
                    "ALTURA_RO_PARTS", "ALTURA_MISC_BCB", "ALTURA_SKIP_INITRAMFS",
                    "ALTURA_ANDROIDBOOT_MODE", "ALTURA_CMDLINE_LEN", "ALTURA_BOOTTEST"):
            self.assertIn(f'echo "{key}=', init, key)

    def test_usbnet_no_initramfs_only_paths(self):
        u = read("lib/usbnet.sh")
        self.assertIn("ALTURA_BUSYBOX", u)
        for i, line in code_lines("lib/usbnet.sh"):
            if "/altura/" in line:
                self.assertRegex(line, r"ALTURA_BUSYBOX=/altura/bin/busybox|-x /altura/bin/busybox",
                                 f"usbnet.sh:{i} uses an initramfs-only path")
        self.assertIn("172.16.42.1", u)
        self.assertIn("0x1d6b", u)
        self.assertIn("0x0104", u)

    def test_shell_syntax(self):
        shells = [s for s in ("dash", "sh") if shutil.which(s)]
        self.assertTrue(shells)
        for sh in shells:
            for rel in SH_FILES:
                p = subprocess.run([sh, "-n", os.path.join(IDIR, rel)], capture_output=True)
                self.assertEqual(p.returncode, 0, f"{sh} -n {rel}: {p.stderr}")

    @unittest.skipUnless(shutil.which("shellcheck"), "shellcheck not installed")
    def test_shellcheck(self):
        files = [os.path.join(IDIR, r) for r in SH_FILES]
        p = subprocess.run(["shellcheck", "-s", "sh"] + files, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout)
        sh = [os.path.join(SCRIPTS, f) for f in ("build-initramfs.sh", "build-test-modules.sh")]
        p = subprocess.run(["shellcheck"] + sh, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_reboot_helper_source(self):
        c = read("src/altura-reboot.c")
        self.assertNotIn("#include", c)
        self.assertIn('"svc #0"', c)
        self.assertIn("0xfee1dead", c)
        self.assertIn("672274793", c)
        self.assertIn("0xA1B2C3D4", c)
        self.assertIn("0x4321FEDC", c)
        b = open(os.path.join(SCRIPTS, "build-initramfs.sh")).read()
        self.assertIn("-nostdlib -static -Os", b)


class ListsAndPins(unittest.TestCase):
    def entries(self):
        out = []
        for line in read("files.txt").splitlines():
            if line.strip() and not line.startswith("#"):
                out.append(line.split())
        return out

    def test_files_txt_rules(self):
        ents = self.entries()
        paths = [e[0] for e in ents]
        self.assertEqual(len(paths), len(set(paths)))
        tops = {"/" + p.split("/")[1] for p in paths}
        self.assertEqual(tops, {"/init", "/dev", "/proc", "/sys", "/run", "/root", "/altura"})
        d = {e[0]: e for e in ents}
        self.assertEqual(d["/dev/console"][1:], ["char", "0600", "5:1"])
        self.assertEqual(d["/root"][1:], ["dir", "0700"])
        self.assertEqual(d["/init"][1:3], ["file", "0755"])
        for p in paths:
            self.assertFalse(p.endswith(".ko"), p)
            self.assertFalse(p.startswith("/eng"), p)
            self.assertNotEqual(p, "/altura/etc/planb")
        # partition tools are not linked
        for tool in ("mke2fs", "mkdosfs", "mkswap", "fdisk", "blkdiscard", "shred", "fstrim",
                     "partprobe", "nbd-client", "hdparm"):
            self.assertNotIn("/altura/bin/" + tool, d)
        for applet in ("sh", "mount", "umount", "losetup", "switch_root", "telnetd", "udhcpd",
                       "ifconfig", "od", "dd", "sha256sum", "zcat", "sleep", "cat", "grep", "sed",
                       "tr", "cut", "head", "tail", "ls", "mkdir", "rm", "cp", "mv", "ln", "df",
                       "sync", "kill", "ps", "date", "wc", "printf", "test", "blockdev"):
            self.assertEqual(d["/altura/bin/" + applet][1:], ["symlink", "0777", "busybox"],
                             applet)
        self.assertIn("/altura/sbin/e2fsck", d)
        self.assertIn("/altura/lib/ld-linux-aarch64.so.1", d)

    def test_pins(self):
        text = read("pins.txt")
        snap = re.search(r"^SNAPSHOT=(\S+)$", text, re.M).group(1)
        ts = open(os.path.join(ROOT, "altura", "rootfs", "snapshot.txt")).read()
        ts = re.search(r"^timestamp=(\S+)$", ts, re.M).group(1)
        self.assertEqual(snap, f"https://snapshot.debian.org/archive/debian/{ts}")
        pins = {}
        for line in text.splitlines():
            if not line.strip() or line.startswith("#") or line.startswith("SNAPSHOT="):
                continue
            use, pkg, ver, path, sha, size = line.split()
            self.assertIn(use, ("release", "test-only"))
            self.assertRegex(sha, SHA256)
            self.assertTrue(path.startswith("pool/main/") and path.endswith("_arm64.deb"))
            self.assertGreater(int(size), 0)
            pins[pkg] = (use, ver)
        self.assertEqual(pins["busybox-static"], ("release", "1:1.37.0-6+b9"))
        self.assertEqual(pins["e2fsprogs"], ("release", "1.47.2-3+b12"))
        self.assertEqual(pins["libc6"], ("release", "2.41-12+deb13u5"))
        self.assertEqual(pins["linux-image-6.12.117+deb13-arm64"][0], "test-only")
        # every deb: source in files.txt is pinned as release
        for e in self.entries():
            if len(e) > 3 and e[3].startswith("deb:"):
                self.assertEqual(pins[e[3][4:].split("/")[0]][0], "release", e)


class CpioWriter(unittest.TestCase):
    def build(self, tmp):
        os.makedirs(os.path.join(tmp, "src"), exist_ok=True)
        with open(os.path.join(tmp, "src", "init"), "w") as fh:
            fh.write("#!/bin/sh\necho hi\n")
        files = os.path.join(tmp, "files.txt")
        with open(files, "w") as fh:
            fh.write("/init file 0755 s:init\n/dev dir 0755\n/dev/console char 0600 5:1\n"
                     "/root dir 0700\n/altura dir 0755\n/altura/sh symlink 0777 busybox\n"
                     "/altura/blk block 0600 7:0\n")
        out = os.path.join(tmp, "a.cpio")
        mkcpio.main(["--files", files, "--map", f"s={tmp}/src", "--epoch", "1798070400",
                     "--allow-top", "/init,/dev,/root,/altura", "-o", out])
        return out

    def test_deterministic_and_parsable(self):
        with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
            a = open(self.build(t1), "rb").read()
            os.utime(os.path.join(t2), (0, 0))
            b = open(self.build(t2), "rb").read()
            self.assertEqual(hashlib.sha256(a).hexdigest(), hashlib.sha256(b).hexdigest())
            self.assertEqual(len(a) % 512, 0)
            ents = {e.path: e for e in mkcpio.read_newc(a)}
            self.assertEqual(ents["/dev/console"].kind, "char")
            self.assertEqual(ents["/dev/console"].rdev, (5, 1))
            self.assertEqual(ents["/dev/console"].mode, 0o600)
            self.assertEqual(ents["/altura/sh"].data, b"busybox")
            self.assertEqual(ents["/altura/blk"].kind, "block")
            self.assertEqual(ents["/root"].mode, 0o700)
            # sorted, inode numbers 1..N, uid/gid 0, fixed mtime
            names, inos = [], []
            off = 0
            while a[off:off + 6] == b"070701":
                f = [int(a[off + 6 + 8 * i:off + 14 + 8 * i], 16) for i in range(13)]
                name = a[off + 110:off + 110 + f[11] - 1].decode()
                if name == "TRAILER!!!":
                    break
                names.append(name)
                inos.append(f[0])
                self.assertEqual((f[2], f[3]), (0, 0))
                self.assertEqual(f[5], 1798070400)
                off += 110 + f[11]
                off += (4 - off % 4) % 4
                off += f[6]
                off += (4 - off % 4) % 4
            self.assertEqual(names, sorted(names))
            self.assertEqual(inos, list(range(1, len(names) + 1)))
            if shutil.which("cpio"):
                p = subprocess.run(["cpio", "-it"], input=a, capture_output=True)
                self.assertEqual(p.returncode, 0)
                self.assertIn(b"dev/console", p.stdout)

    def test_rejects_bad_trees(self):
        with self.assertRaises(ValueError):
            mkcpio.check_tree([mkcpio.Entry("/a/b", "dir", 0o755)])
        with self.assertRaises(ValueError):
            mkcpio.check_tree([mkcpio.Entry("/eng", "dir", 0o755)], {"/init"})
        with self.assertRaises(ValueError):
            mkcpio.Entry("relative", "dir", 0o755)

    def test_planb_image(self):
        planb = _load("planb", os.path.join(SCRIPTS, "make-planb-ramdisk.py"))
        with tempfile.TemporaryDirectory() as t:
            cpio = self.build(t)
            out = os.path.join(t, "planb.img")
            self.assertEqual(planb.main(["x", cpio, out]), 0)
            img = open(out, "rb").read()
            self.assertLessEqual(len(img), 33554432)
            self.assertEqual(img[:8], b"ANDROID!")
            h = planb.bootimg_v0.parse(img)
            self.assertEqual(h["ksz"], 0)
            self.assertEqual(h["page"], 2048)
            f = h["fields"]
            self.assertEqual(f[2], 0x10008000)
            self.assertEqual(f[4], 0x11000000)
            self.assertEqual(f[7], 0x10000100)
            self.assertEqual(f[12].rstrip(b"\0"), b"buildvariant=user")
            _, rd, _, _ = planb.bootimg_v0.layout(img, h)
            ents = {e.path for e in mkcpio.read_newc(gzip.decompress(rd))}
            self.assertIn("/altura/etc/planb", ents)
            self.assertNotIn("/altura/etc/planb", {e.path for e in
                                                   mkcpio.read_newc(open(cpio, "rb").read())})

    @unittest.skipUnless(os.environ.get("Y9OS_INITRAMFS_CPIO"), "no built cpio given")
    def test_built_cpio(self):
        blob = open(os.environ["Y9OS_INITRAMFS_CPIO"], "rb").read()
        self.assertLessEqual(len(blob), 8 * 1024 * 1024)
        ents = {e.path: e for e in mkcpio.read_newc(blob)}
        self.assertEqual({"/" + p.split("/")[1] for p in ents},
                         {"/init", "/dev", "/proc", "/sys", "/run", "/root", "/altura"})
        self.assertNotIn("/altura/etc/planb", ents)
        self.assertFalse([p for p in ents if p.endswith(".ko") or p.startswith("/eng")])
        self.assertEqual((ents["/dev/console"].kind, ents["/dev/console"].rdev), ("char", (5, 1)))


# ---- unit tests of the sh functions -----------------------------------------------------------

FAKE_BIN = {
    "blockdev": r'''#!/bin/sh
echo "blockdev $*" >>"$ALTURA_PREFIX/calls"
n=${2##*/}
case $1 in
--setro) [ -e "$ALTURA_PREFIX/fail-setro-$n" ] || echo 1 >"$ALTURA_PREFIX/sys/class/block/$n/ro" ;;
--setrw) echo 0 >"$ALTURA_PREFIX/sys/class/block/$n/ro" ;;
esac
''',
    "mount": r'''#!/bin/sh
echo "mount $*" >>"$ALTURA_PREFIX/calls"
fs=""; opts=rw
while [ $# -gt 2 ]; do
	case $1 in -t) fs=$2; shift ;; -o) opts=$2; shift ;; esac
	shift
done
if [ -e "$ALTURA_PREFIX/mount-error" ]; then
	cat "$ALTURA_PREFIX/mount-error" >&2
	exit 255
fi
echo "$1 $2 $fs $opts 0 0" >>"$ALTURA_PREFIX/proc/mounts"
''',
    "umount": r'''#!/bin/sh
echo "umount $*" >>"$ALTURA_PREFIX/calls"
grep -v " $1 " "$ALTURA_PREFIX/proc/mounts" >"$ALTURA_PREFIX/m.tmp"
mv "$ALTURA_PREFIX/m.tmp" "$ALTURA_PREFIX/proc/mounts"
''',
    "df": r'''#!/bin/sh
echo "Filesystem 1024-blocks Used Available Capacity Mounted on"
echo "/dev/x 9999999 1 $(cat "$ALTURA_PREFIX/df-avail") 1% $3"
''',
}


class Sh(unittest.TestCase):
    shells = [s for s in ("dash", "busybox") if shutil.which(s)]

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.p = os.path.join(self.tmp, "root")
        for d in ("sys/class/block", "sys/devices", "proc", "dev", "run", "bin", "mnt"):
            os.makedirs(os.path.join(self.p, d))
        open(os.path.join(self.p, "proc", "mounts"), "w").close()
        open(os.path.join(self.p, "proc", "cmdline"), "w").write("quiet\n")
        for name, body in FAKE_BIN.items():
            path = os.path.join(self.p, "bin", name)
            with open(path, "w") as fh:
                fh.write(body)
            os.chmod(path, 0o755)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    # fake sysfs helpers
    def disk(self, name, removable=0):
        d = os.path.join(self.p, "sys", "devices", name)
        os.makedirs(d)
        open(os.path.join(d, "uevent"), "w").write(f"DEVNAME={name}\nDEVTYPE=disk\n")
        open(os.path.join(d, "ro"), "w").write("0\n")
        open(os.path.join(d, "removable"), "w").write(f"{removable}\n")
        os.symlink(f"../../devices/{name}", os.path.join(self.p, "sys", "class", "block", name))
        open(os.path.join(self.p, "dev", name), "wb").close()

    def part(self, disk_name, name, partname, content=b""):
        d = os.path.join(self.p, "sys", "devices", disk_name, name)
        os.makedirs(d)
        ue = f"DEVNAME={name}\nDEVTYPE=partition\n" + (f"PARTNAME={partname}\n" if partname else "")
        open(os.path.join(d, "uevent"), "w").write(ue)
        open(os.path.join(d, "ro"), "w").write("0\n")
        open(os.path.join(d, "partition"), "w").write("1\n")
        os.symlink(f"../../devices/{disk_name}/{name}",
                   os.path.join(self.p, "sys", "class", "block", name))
        with open(os.path.join(self.p, "dev", name), "wb") as fh:
            fh.write(content)

    def run_sh(self, script, shell="dash", cmdline="quiet"):
        open(os.path.join(self.p, "proc", "cmdline"), "w").write(cmdline + "\n")
        env = dict(os.environ, ALTURA_PREFIX=self.p, ALTURA_RUN=os.path.join(self.p, "run"),
                   ALTURA_MNT=os.path.join(self.p, "mnt"), ALTURA_KMSG="/dev/null",
                   PATH=os.path.join(self.p, "bin") + ":" + os.environ["PATH"])
        libs = "; ".join(f". {LIB}/{f}" for f in ("common.sh", "blockdev.sh", "store.sh",
                                                   "rescue.sh", "charger.sh", "android.sh"))
        cmd = [shell, "sh", "-c"] if shell == "busybox" else [shell, "-c"]
        p = subprocess.run(cmd + [f"{libs}; load_cmdline; {script}"], env=env,
                           capture_output=True, text=True, timeout=60)
        self.last_stderr = p.stderr
        return p.stdout, p.returncode

    def each_shell(self, script, **kw):
        outs = []
        for sh in self.shells:
            out, rc = self.run_sh(script, shell=sh, **kw)
            outs.append((out, rc))
        self.assertTrue(all(o == outs[0] for o in outs), f"shells disagree: {outs}")
        return outs[0]

    def calls(self):
        path = os.path.join(self.p, "calls")
        return open(path).read() if os.path.exists(path) else ""

    # ---- magic detection
    def test_magic_detection(self):
        def img(off_bytes, size=4096):
            b = bytearray(size)
            for off, val in off_bytes:
                b[off:off + len(val)] = val
            return bytes(b)
        self.disk("vda")
        cases = {
            "f2fs": img([(1024, b"\x10\x20\xf5\xf2")]),
            "ext4": img([(1080, b"\x53\xef")]),
            "erofs": img([(1024, b"\xe2\xe1\xf5\xe0")]),
            "exfat": img([(3, b"EXFAT   "), (510, b"\x55\xaa")]),
            "vfat": img([(54, b"FAT16   "), (510, b"\x55\xaa")]),
            "vfat32": img([(82, b"FAT32   "), (510, b"\x55\xaa")]),
            "unknown": img([]),
            "short": b"abc",
        }
        for i, (name, data) in enumerate(cases.items(), 1):
            self.part("vda", f"vda{i}", name, data)
        script = "; ".join(f'echo "{n} $(fs_magic $ALTURA_PREFIX/dev/vda{i})"'
                           for i, n in enumerate(cases, 1))
        out, rc = self.each_shell(script)
        got = dict(line.split() for line in out.splitlines())
        self.assertEqual(got, {"f2fs": "f2fs", "ext4": "ext4", "erofs": "erofs",
                               "exfat": "exfat", "vfat": "vfat", "vfat32": "vfat",
                               "unknown": "unknown", "short": "unknown"})

    def test_magic_on_real_images(self):
        tools = {"ext4": ["mkfs.ext4", "-q", "-F"], "f2fs": ["mkfs.f2fs", "-q", "-f"],
                 "vfat": ["mkfs.vfat"], "exfat": ["mkfs.exfat"]}
        self.disk("vda")
        n = 0
        for fs, cmd in tools.items():
            if not shutil.which(cmd[0]):
                continue
            n += 1
            path = os.path.join(self.p, "dev", f"vda{n}")
            self.part("vda", f"vda{n}", fs)
            with open(path, "wb") as fh:
                fh.truncate(64 * 1024 * 1024)
            subprocess.run(cmd + [path], check=True, capture_output=True)
            out, _ = self.each_shell(f"fs_magic $ALTURA_PREFIX/dev/vda{n}")
            self.assertEqual(out.strip(), fs)

    # ---- protect list and protect step
    def jkm(self):
        self.disk("mmcblk0")
        for i, n in enumerate(["xloader", "misc", "bootfail_info", "rrecord", "dfx_a",
                               "kernel", "nvme", "userdata"], 1):
            self.part("mmcblk0", f"mmcblk0p{i}", n)
        self.disk("mmcblk0boot0")
        self.disk("mmcblk0rpmb")
        self.disk("mmcblk1", removable=1)
        self.part("mmcblk1", "mmcblk1p1", "")
        self.disk("loop0")

    def test_protect_list(self):
        self.jkm()
        out, rc = self.each_shell("protect_list \"$(internal_disks mmcblk0p8 '')\"")
        got = out.split()
        self.assertEqual(sorted(got), sorted(["mmcblk0", "mmcblk0boot0", "mmcblk0rpmb",
                                              "mmcblk0p1", "mmcblk0p2", "mmcblk0p6",
                                              "mmcblk0p7", "mmcblk0p8"]))
        out, _ = self.each_shell("internal_disks mmcblk0p8 ''")
        self.assertEqual(out.split(), ["mmcblk0"])
        out, _ = self.each_shell("sd_candidates mmcblk0")
        self.assertEqual(out.split(), ["mmcblk1p1"])

    def test_ufs_luns_are_internal(self):
        self.disk("sda")
        self.part("sda", "sda1", "xloader")
        self.disk("sdb")
        self.part("sdb", "sdb1", "userdata")
        self.disk("sdc", removable=1)
        self.part("sdc", "sdc1", "")
        out, _ = self.each_shell("internal_disks sdb1 ''")
        self.assertEqual(sorted(out.split()), ["sda", "sdb"])

    def test_protect_ok_and_partial(self):
        self.jkm()
        out, rc = self.run_sh('protect mmcblk0 "$ALTURA_RUN/ro.txt"; echo "rc=$? n=$RO_COUNT f=$RO_FAILED"')
        self.assertIn("rc=0 n=8 f=", out)
        ro = open(os.path.join(self.p, "run", "ro.txt")).read()
        self.assertIn("mmcblk0p3 partname=bootfail_info", ro)
        self.assertIn("left-as-stock", ro)
        self.assertNotIn("--setro " + os.path.join(self.p, "dev", "mmcblk0p3"), self.calls())
        self.assertNotIn("--setrw", self.calls())
        open(os.path.join(self.p, "fail-setro-mmcblk0p8"), "w").close()
        open(os.path.join(self.p, "sys", "devices", "mmcblk0", "mmcblk0p8", "ro"), "w").write("0\n")
        out, rc = self.run_sh('protect mmcblk0 "$ALTURA_RUN/ro.txt"; echo "rc=$? f=$RO_FAILED"')
        self.assertIn("rc=1 f=mmcblk0p8", out)

    # ---- misc BCB classification
    def test_bcb_classes(self):
        cases = {
            "none": bytes(2048),
            "wipe-pending": b"boot-recovery\0".ljust(64, b"\0") + b"recovery\n--wipe_data\n",
            "boot-recovery": b"boot-recovery\0".ljust(64, b"\0") + b"recovery\n--show_text\n",
            "other": b"bootonce-bootloader\0",
            "unreadable": b"",
        }
        for want, data in cases.items():
            path = os.path.join(self.p, "run", "misc.bin")
            with open(path, "wb") as fh:
                fh.write(data.ljust(2048, b"\0") if data else b"")
            out, _ = self.each_shell('misc_classify "$ALTURA_RUN/misc.bin"')
            self.assertEqual(out.strip(), want)
        out, _ = self.each_shell('misc_printable "$ALTURA_RUN/misc.bin"')

    # ---- store order and probe decisions
    def test_probe_classify_table(self):
        rows = [
            ("0 '' 1 0 f2fs", "rw"),
            ("0 '' 0 0 f2fs", "probe-no-altura"),
            ("0 '' 1 1 ext4", "rw"),
            ("255 'mount: mounting x failed: Read-only file system' 0 0 f2fs", "unclean"),
            ("255 'mount: mounting x failed: Read-only file system' 0 1 f2fs", "rollforward"),
            ("255 'mount: mounting x failed: Read-only file system' 0 1 ext4", "error"),
            ("255 'Invalid argument' 0 1 f2fs", "error"),
        ]
        for args, want in rows:
            out, _ = self.each_shell(f"probe_classify {args}")
            self.assertEqual(out.strip(), want, args)

    def test_store_order(self):
        stub = ('try_sd() { echo try_sd; return ${SD_RC:-1}; }; '
                'probe_userdata() { echo probe_userdata; return 0; }; ')
        out, _ = self.each_shell(stub + "select_store vda vda19")
        self.assertEqual(out.split(), ["try_sd", "probe_userdata"])
        out, _ = self.each_shell(stub + "SD_RC=0; select_store vda vda19")
        self.assertEqual(out.split(), ["try_sd"])
        out, _ = self.each_shell(stub + "select_store vda vda19", cmdline="altura.store=userdata")
        self.assertEqual(out.split(), ["probe_userdata"])
        out, _ = self.each_shell(stub + "select_store vda ''; echo $RESCUE_REASON")
        self.assertEqual(out.split(), ["try_sd", "no-userdata"])

    def userdata_disk(self):
        self.disk("vda")
        self.part("vda", "vda1", "misc")
        f2fs = bytearray(4096)
        f2fs[1024:1028] = b"\x10\x20\xf5\xf2"
        self.part("vda", "vda2", "userdata", bytes(f2fs))
        for n in ("vda", "vda1", "vda2"):
            sub = "vda" if n == "vda" else f"vda/{n}"
            open(os.path.join(self.p, "sys", "devices", sub, "ro"), "w").write("1\n")

    def test_probe_userdata_with_altura(self):
        self.userdata_disk()
        os.makedirs(os.path.join(self.p, "mnt", "userdata", "altura"))
        out, rc = self.run_sh('probe_userdata vda2; echo "rc=$? $USERDATA_STATE $STORE_KIND"')
        self.assertIn("rc=0 rw userdata", out)
        calls = self.calls().splitlines()
        self.assertRegex(calls[0], r"^mount -t f2fs -o ro,noatime ")
        self.assertIn("blockdev --setrw " + os.path.join(self.p, "dev", "vda2"), calls)
        self.assertTrue(any(c.startswith("mount -t f2fs -o rw,noatime,nosuid,nodev") for c in calls))
        self.assertLess(calls.index("blockdev --setrw " + os.path.join(self.p, "dev", "vda2")),
                        [i for i, c in enumerate(calls) if "rw,noatime" in c][0])

    def test_probe_userdata_without_altura(self):
        self.userdata_disk()
        out, rc = self.run_sh('probe_userdata vda2; echo "rc=$? $USERDATA_STATE $RESCUE_REASON"')
        self.assertIn("rc=1 probe-no-altura not-installed", out)
        self.assertNotIn("--setrw", self.calls())
        self.assertNotIn("rw,noatime", self.calls())

    def test_probe_userdata_unclean(self):
        self.userdata_disk()
        with open(os.path.join(self.p, "mount-error"), "w") as fh:
            fh.write("mount: mounting x on y failed: Read-only file system\n")
        out, _ = self.run_sh('probe_userdata vda2; echo "$USERDATA_STATE $RESCUE_REASON"')
        self.assertIn("unclean userdata-unclean", out)
        self.assertNotIn("--setrw", self.calls())
        out, _ = self.run_sh('PREV_ALTURA=1; probe_userdata vda2; echo "$USERDATA_STATE"')
        self.assertIn("--setrw", self.calls())  # roll-forward attempted with the rw mount

    def test_pstore_prev_altura_only_after_a_userdata_boot(self):
        # safety review 1: "ALTURA-INIT start" alone (charger, rescue, SD store boots) must not
        # allow the read-write roll-forward mount of Android's userdata.
        ps = os.path.join(self.p, "pstore")
        os.makedirs(ps)
        con = os.path.join(ps, "console-ramoops-0")
        cases = [
            (b"altura-init: ALTURA-INIT start 1.0\naltura-init: ALTURA-INIT userdata_probe not-probed\n", "0"),
            (b"altura-init: ALTURA-INIT start 1.0\naltura-init: ALTURA-INIT userdata_probe probe-no-altura\n", "0"),
            (b"altura-init: ALTURA-INIT start 1.0\naltura-init: ALTURA-INIT charger on\n", "0"),
            (b"altura-init: ALTURA-INIT userdata_probe unclean\n", "0"),
            (b"altura-init: ALTURA-INIT start 1.0\naltura-init: ALTURA-INIT userdata_probe rw\n", "1"),
            (b"altura-init: ALTURA-INIT userdata_probe rw-after-rollforward\n", "1"),
        ]
        for content, want in cases:
            with open(con, "wb") as fh:
                fh.write(content)
            out, _ = self.each_shell(f'pstore_scan {ps}; echo "prev=$PREV_ALTURA"')
            self.assertIn(f"prev={want}", out, content)
        os.remove(con)
        # the pmsg copy counts as well (survives a low console loglevel); other files never do
        with open(os.path.join(ps, "dmesg-ramoops-0"), "wb") as fh:
            fh.write(b"ALTURA-INIT userdata_probe rw\n")
        out, _ = self.each_shell(f'pstore_scan {ps}; echo "prev=$PREV_ALTURA"')
        self.assertIn("prev=0", out)
        with open(os.path.join(ps, "pmsg-ramoops-0"), "wb") as fh:
            fh.write(b"ALTURA-INIT userdata_probe rw\n")
        out, _ = self.each_shell(f'pstore_scan {ps}; echo "prev=$PREV_ALTURA $PSTORE_FILES"')
        self.assertIn("prev=1", out)
        self.assertIn("dmesg-ramoops-0", out)

    def test_pmsg_mark_only_to_a_char_device(self):
        # a regular file at the pmsg path (unit-test tree) is never created or written
        pm = os.path.join(self.p, "dev", "pmsg0")
        out, rc = self.run_sh('pmsg_mark userdata_probe rw; echo "rc=$?"')
        self.assertIn("rc=0", out)
        self.assertFalse(os.path.exists(pm))
        open(pm, "w").close()
        self.run_sh('pmsg_mark userdata_probe rw')
        self.assertEqual(open(pm).read(), "")
        init = read("init")
        self.assertRegex(init, r'rw\*\) pmsg_mark userdata_probe "\$USERDATA_STATE"')

    def test_rollforward_needs_prev_userdata_boot_end_to_end(self):
        # without the pstore marker an unclean f2fs is never switched to read-write
        self.userdata_disk()
        with open(os.path.join(self.p, "mount-error"), "w") as fh:
            fh.write("mount: mounting x on y failed: Read-only file system\n")
        ps = os.path.join(self.p, "pstore")
        os.makedirs(ps)
        with open(os.path.join(ps, "console-ramoops-0"), "w") as fh:
            fh.write("altura-init: ALTURA-INIT start 1.0\naltura-init: ALTURA-INIT store sdcard:/dev/mmcblk1p1\n")
        out, _ = self.run_sh(f'pstore_scan {ps}; probe_userdata vda2; echo "$USERDATA_STATE"')
        self.assertIn("unclean", out)
        self.assertNotIn("--setrw", self.calls())
        self.assertNotIn("rw,", self.calls())

    def test_probe_userdata_unknown_and_not_ro(self):
        self.disk("vda")
        self.part("vda", "vda2", "userdata", bytes(4096))
        out, _ = self.run_sh('probe_userdata vda2; echo "$USERDATA_STATE $RESCUE_REASON"')
        self.assertIn("not-probed userdata-unknown-fs", out)
        self.assertEqual(self.calls(), "")
        f2fs = bytearray(4096)
        f2fs[1024:1028] = b"\x10\x20\xf5\xf2"
        with open(os.path.join(self.p, "dev", "vda2"), "wb") as fh:
            fh.write(bytes(f2fs))
        open(os.path.join(self.p, "fail-setro-vda2"), "w").close()
        out, _ = self.run_sh('probe_userdata vda2; echo "$USERDATA_STATE $RESCUE_REASON"')
        self.assertIn("not-probed userdata-not-ro", out)
        self.assertNotIn("mount", self.calls())

    # ---- state, mode, logs
    def test_state_and_mode(self):
        a = os.path.join(self.p, "store", "altura")
        os.makedirs(a)
        out, _ = self.run_sh(f'store_state {a}; decide_mode {a}; echo "$BOOT_SEQ $BOOT_COUNT $BOOT_MODE:$MODE_REASON"')
        self.assertEqual(out.strip(), "1 1 normal:default")
        self.assertFalse(os.path.exists(os.path.join(a, "config")))
        open(os.path.join(a, "state", "boot-count"), "w").write("0008\n")
        out, _ = self.run_sh(f'store_state {a}; decide_mode {a}; echo "$BOOT_COUNT $BOOT_MODE:$MODE_REASON"')
        self.assertEqual(out.strip(), "9 rescue:bootcount")
        open(os.path.join(a, "state", "boot-count"), "w").write("1\n")
        out, _ = self.run_sh(f'store_state {a}; decide_mode {a}; echo "$BOOT_MODE:$MODE_REASON"')
        self.assertEqual(out.strip(), "safe:bootcount")
        out, _ = self.run_sh(f'BOOT_COUNT=5; decide_mode {a}; echo "$BOOT_MODE:$MODE_REASON"',
                             cmdline="altura.mode=normal")
        self.assertEqual(out.strip(), "normal:cmdline")
        os.makedirs(os.path.join(a, "config"))
        open(os.path.join(a, "config", "mode"), "w").write("safe\n")
        out, _ = self.run_sh(f'decide_mode {a}; echo "$BOOT_MODE:$MODE_REASON"',
                             cmdline="altura.mode=rescue")
        self.assertEqual(out.strip(), "safe:config")

    def test_log_pruning_count_and_size(self):
        logs = os.path.join(self.p, "store", "altura", "logs")
        for i in (1, 2, 3, 5, 8, 9, 10, 11, 12, 13, 14, 100):
            os.makedirs(os.path.join(logs, f"boot-{i:04d}"))
        os.makedirs(os.path.join(logs, "notes"))
        self.run_sh(f"prune_logs {logs} boot-0100 10 999999")
        left = sorted(os.listdir(logs))
        self.assertEqual(left, ["boot-0003", "boot-0005", "boot-0008", "boot-0009", "boot-0010",
                                "boot-0011", "boot-0012", "boot-0013", "boot-0014", "boot-0100",
                                "notes"])
        for d in ("boot-0003", "boot-0005", "boot-0008"):
            with open(os.path.join(logs, d, "big"), "wb") as fh:
                fh.write(os.urandom(300 * 1024))
        self.run_sh(f"prune_logs {logs} boot-0100 10 400")
        left = sorted(os.listdir(logs))
        self.assertNotIn("boot-0003", left)
        self.assertNotIn("boot-0005", left)
        self.assertIn("boot-0008", left)
        self.assertIn("boot-0100", left)
        # never deletes the current dir even when it alone is too big
        with open(os.path.join(logs, "boot-0100", "big"), "wb") as fh:
            fh.write(os.urandom(600 * 1024))
        self.run_sh(f"prune_logs {logs} boot-0100 10 400")
        self.assertIn("boot-0100", os.listdir(logs))

    def test_free_space_gate(self):
        a = os.path.join(self.p, "store", "altura")
        os.makedirs(os.path.join(a, "logs"))
        open(os.path.join(self.p, "df-avail"), "w").write("2097151")
        out, _ = self.run_sh(f'BOOT_SEQ=7; setup_logs {a}; echo "rc=$? $LOGS [$LOGDIR]"')
        self.assertIn("rc=1 off-lowspace []", out)
        self.assertEqual(os.listdir(os.path.join(a, "logs")), [])
        open(os.path.join(self.p, "df-avail"), "w").write("2097152")
        out, _ = self.run_sh(f'BOOT_SEQ=7; setup_logs {a}; echo "rc=$? $LOGS $LOGDIR"')
        self.assertIn(f"rc=0 on {a}/logs/boot-0007", out)
        # the test-only threshold is honoured only with altura.boottest=1
        open(os.path.join(self.p, "df-avail"), "w").write("5000")
        out, _ = self.run_sh(f'BOOT_SEQ=8; setup_logs {a}; echo "$LOGS"',
                             cmdline="altura.test_logs_min_free_kib=1024")
        self.assertIn("off-lowspace", out)
        out, _ = self.run_sh(f'BOOT_SEQ=8; setup_logs {a}; echo "$LOGS"',
                             cmdline="altura.boottest=1 altura.test_logs_min_free_kib=1024")
        self.assertIn("on", out.split())

    # ---- command line
    def test_cmdline_overlay(self):
        out, _ = self.each_shell('cmdline_overlay "a b"')
        self.assertEqual(out.strip(), "a b systemd.unified_cgroup_hierarchy=0 "
                                      "SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1")
        out, _ = self.each_shell('cmdline_overlay "systemd.unified_cgroup_hierarchy=0 x"')
        self.assertEqual(out.strip(), "systemd.unified_cgroup_hierarchy=0 x "
                                      "SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1")
        full = ("console=tty0 systemd.unified_cgroup_hierarchy=0 "
                "SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1 root=x")
        out, _ = self.each_shell(f'cmdline_overlay "{full}"')
        self.assertEqual(out.strip(), full)

    def test_redaction(self):
        line = ("console=ttyS0 androidboot.serialno=ABC123 imei=1234 androidboot.wifi_mac=aa:bb "
                "bt_addr=11:22 sn=Q1 androidboot.uid=77 boardid=0x1 psid=9 nvme_x=5 "
                "root=PARTUUID=abcd skip_initramfs mac=00:11 androidboot.mode=normal "
                "Serial=ZZ")
        out, _ = self.each_shell(f'redact_cmdline "{line}"')
        got = out.strip()
        for secret in ("ABC123", "=1234", "aa:bb", "11:22", "=Q1", "=77", "0x1", "=9 ", "=5",
                       "00:11", "ZZ"):
            self.assertNotIn(secret, got + " ")
        for keep in ("console=ttyS0", "root=PARTUUID=abcd", "skip_initramfs",
                     "androidboot.mode=normal", "androidboot.serialno=<redacted>"):
            self.assertIn(keep, got)

    def test_cmdline_parsing(self):
        out, _ = self.each_shell('cmdarg altura.mode; echo; cmdflag skip_initramfs && echo skip; '
                                 'cmdflag enter_recovery && echo rec; testarg altura.sdcard; echo "[$?]"',
                                 cmdline="altura.mode=safe skip_initramfs enter_recovery=1 "
                                         "altura.sdcard=vdb altura.mode=rescue")
        self.assertEqual(out.split(), ["rescue", "skip", "rec", "[1]"])
        out, _ = self.each_shell("testarg altura.sdcard",
                                 cmdline="altura.boottest=1 altura.sdcard=vdb")
        self.assertEqual(out.strip(), "vdb")

    def test_rescue_timeout_and_usb(self):
        out, _ = self.each_shell("rescue_timeout ''", cmdline="x")
        self.assertEqual(out.strip(), "900")
        out, _ = self.each_shell("rescue_timeout ''", cmdline="altura.rescue_timeout=5")
        self.assertEqual(out.strip(), "60")
        out, _ = self.each_shell("rescue_timeout ''",
                                 cmdline="altura.boottest=1 altura.rescue_timeout=5")
        self.assertEqual(out.strip(), "10")
        out, _ = self.each_shell("rescue_timeout ''", cmdline="altura.rescue_timeout=999999")
        self.assertEqual(out.strip(), "86400")
        out, _ = self.each_shell("usb_function ''", cmdline="altura.usb=rndis")
        self.assertEqual(out.strip(), "rndis")
        out, _ = self.each_shell("usb_function ''", cmdline="altura.usb=bogus")
        self.assertEqual(out.strip(), "ncm")

    def test_power_key_event(self):
        ev = "00" * 16 + "0100" + "7400" + "01000000"
        out, _ = self.each_shell(f"is_power_press {ev} && echo yes")
        self.assertEqual(out.strip(), "yes")
        out, _ = self.each_shell(f"is_power_press {'00' * 16 + '0100' + '7400' + '00000000'} "
                                 "|| echo no")
        self.assertEqual(out.strip(), "no")

    def test_read_int(self):
        open(os.path.join(self.p, "run", "n"), "w").write("0009\n")
        out, _ = self.each_shell('read_int "$ALTURA_RUN/n"; read_int "$ALTURA_RUN/missing"; pad4 7')
        self.assertEqual(out.split(), ["9", "0", "0007"])

    def test_mounts_helpers(self):
        open(os.path.join(self.p, "proc", "mounts"), "w").write(
            "/dev/vda2 /mnt/u f2fs rw,noatime 0 0\n/dev/vda3 /mnt/r ext4 ro,noload 0 0\n")
        out, _ = self.each_shell("is_mounted /mnt/u && echo m; is_mounted /mnt/x || echo n; "
                                 "mount_is_rw /mnt/u && echo rw; mount_is_rw /mnt/r || echo ro; "
                                 "mount_source /mnt/r")
        self.assertEqual(out.split(), ["m", "n", "rw", "ro", "/dev/vda3"])


if __name__ == "__main__":
    unittest.main()

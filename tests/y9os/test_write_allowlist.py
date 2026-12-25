"""L10 write allow-list (design D10, 5.7) over every script Altura OS Mobile ships or runs.

Phone-side scripts (the startup code, the rootfs overlay helpers and generators, the TWRP
installer, the PC script, bootctl, clear-bcb, the QEMU reporter installed in the rootfs):

- `dd ... of=`, `fastboot flash`, `> /dev/...` and `blockdev --setrw` may only target the kernel
  partition (installer, PC script, bootctl), files under the store, /data/altura, the microSD
  backup dir or temporary files, `misc` inside clear-bcb only, and `userdata` inside the startup
  code's probe only;
- no `fastboot erase|format|oem|flashing`, no BLKROSET outside those files, no mkfs, resize,
  wipe, sgdisk, parted, blkdiscard (e2fsck only on rootfs.img / home.img);
- never-touch partition names (D10 rule 3) never reach a write position;
- `altura-reboot` / `reboot` never with `recovery`.

Build-host scripts (scripts/y9-os/*.sh, rootfs hooks) may make filesystems in image files, but
never write a block device or a phone partition and never call fastboot.

The disable-encryption tool (mobile/y9-dfe, scripts/y9-dfe, tests/y9dfe, docs/y9-dfe) is outside
this allow-list and has its own static test.

    python3 -m unittest discover -s tests/y9os -p 'test_write_allowlist.py' -v
"""
import glob
import os
import re
import sys
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.dont_write_bytecode = True

Y9 = "mobile/y9-os"
LIBEXEC = f"{Y9}/rootfs/overlay/usr/libexec/altura-y9"
EXCLUDED_TREES = ("mobile/y9-dfe", "scripts/y9-dfe", "tests/y9dfe", "docs/y9-dfe")
# static checkers contain the forbidden words as patterns; they write nothing
EXCLUDED_FILES = {f"{Y9}/installer/check-installer.sh"}
REQUIRED = [f"{Y9}/initramfs/init", f"{Y9}/initramfs/shutdown", f"{Y9}/installer/update-binary",
            f"{Y9}/pc/altura-y9-pc.sh", f"{LIBEXEC}/bootctl", f"{LIBEXEC}/clear-bcb"]
PHONE_GLOBS = [f"{Y9}/initramfs/init", f"{Y9}/initramfs/shutdown", f"{Y9}/initramfs/lib/*",
               f"{LIBEXEC}/*", f"{Y9}/rootfs/overlay/usr/lib/systemd/system-generators/*",
               f"{Y9}/rootfs/overlay/usr/share/altura-y9/*", f"{Y9}/installer/update-binary",
               f"{Y9}/pc/*", f"{Y9}/qemu/boottest"]
UNIT_GLOBS = [f"{Y9}/rootfs/overlay/**/*.service", f"{Y9}/rootfs/overlay/**/*.conf",
              f"{Y9}/rootfs/overlay/**/*.target", f"{Y9}/rootfs/overlay/**/*.timer"]
BUILD_GLOBS = ["scripts/y9-os/*.sh", f"{Y9}/rootfs/hooks/*"]

KERNEL_WRITERS = {"update-binary", "altura-y9-pc.sh", "bootctl"}
SETRW_FILES = {"update-binary", "altura-y9-pc.sh", "bootctl", "clear-bcb"}  # + the startup code
MISC_WRITERS = {"clear-bcb"}

# D10 rule 3. "distinctive" names are tainting on any assignment line; the common words only when
# the line looks up a partition
DISTINCTIVE = ["xloader", "oeminfo", "nvme", "modemnvm", "modem", "secure_storage", "vbmeta",
               "recovery_ramdisk", "recovery_vendor", "erecovery", "dts", "dto"]
COMMON = ["fastboot", "system", "vendor", "odm", "product", "cust", "cache", "userdata"]
DISTINCTIVE_RE = re.compile(r"\b(" + "|".join(DISTINCTIVE) + r")\w*", re.IGNORECASE)
COMMON_LOOKUP_RE = re.compile(r"(by-name|bootdevice|PARTNAME|partname|find_part\w*|part_dev\w*|"
                              r"/dev/block)[^\n]*\b(" + "|".join(COMMON) + r")(_a)?\b")

MSG_CMDS = {"echo", "printf", "ui_print", "log", "warn", "die", "abort", "msg", "say", "info",
            "note", "error", "mark", "fail", "refuse", "print", "kmsg", "motd", "logger", "out",
            "status", "step", "hint", "tell", "show", "banner", "report_line", "gate_fail", "err"}
CMD_POS = r"(?:^|[;&|({`]|\$\(|\b(?:then|do|else|exec|sudo|xargs|nohup|busybox|command|env|run)\s)\s*"
FORBIDDEN_CMDS = ["mkfs[\\w.]*", "mke2fs", "make_ext4fs", "make_f2fs", "mkdosfs", "mkexfatfs",
                  "resize2fs", "resize\\.f2fs", "fsck\\.f2fs", "fsck", "sgdisk", "sfdisk", "gdisk",
                  "parted", "fdisk", "blkdiscard", "wipefs", "flash_image", "erase_image",
                  "twrp\\s+(?:wipe|format)", "mkswap"]
PATH_PREFIX = r"(?:[^\s;&|()'\"]*/)?"
FORBIDDEN_RE = re.compile(CMD_POS + PATH_PREFIX + r"(" + "|".join(FORBIDDEN_CMDS) + r")\b")
BUILD_FORBIDDEN_RE = re.compile(CMD_POS + PATH_PREFIX + r"(sgdisk|parted|blkdiscard|wipefs|flash_image|erase_image|"
                                r"twrp\s+(?:wipe|format))\b")
MKFS_RE = re.compile(CMD_POS + PATH_PREFIX + r"(mkfs[\w.]*|mke2fs|make_f2fs|mkdosfs)\b")
E2FSCK_RE = re.compile(CMD_POS + r"(?:\S*/)?e2fsck\b")
FASTBOOT_DANGER_RE = re.compile(r"\bfastboot\b[^\n|;]*\s(erase|format|oem|flashing)\b")
FASTBOOT_FLASH_RE = re.compile(r"\bfastboot\b[^\n|;]*\sflash\s+(\S+)")
DD_RE = re.compile(CMD_POS + r"(?:\S*/)?dd\s[^\n]*")
OF_RE = re.compile(r"\bof=(\"[^\"]*\"|'[^']*'|\S+)")
REDIR_DEV_RE = re.compile(r"(?<![<0-9&])>{1,2}\s*\"?(/dev/[^\s\"';|&)]*)")
REDIR_VAR_RE = re.compile(r"(?<![<0-9&])>{1,2}\s*\"?\$\{?(\w+)\}?\"?(?=[\s;|&)]|$)")
SETRW_RE = re.compile(r"\bblockdev\b[^\n]*--setrw\s+(\S+)")
REBOOT_RE = re.compile(r"\b(altura-reboot|reboot|adb\s+reboot|fastboot\s+reboot|systemctl\s+reboot|"
                       r"svc\s+power\s+reboot)\b[^\n]*\brecovery\b")
ALLOWED_DEV_REDIRECTS = re.compile(r"^/dev/(null|kmsg|tty\w*|stderr|stdout|fd/\d+|hw_bfm)$")
FILE_TARGET_HINT = re.compile(r"/data/altura|\$\{?STORE|\.incoming|INCOMING|ExperienceUpdates|"
                              r"\.img\b|\.tmp\b|/tmp/|\$\{?TMP|\$\{?BK_DIR|\$\{?SD_|LOGDIR|/altura/store|"
                              r"/run/|\.sha256|\.txt|\.json|\.zip|\$\{?WORK|\$\{?OUT")


def repo_glob(patterns):
    out = set()
    for p in patterns:
        for f in glob.glob(os.path.join(REPO, p), recursive=True):
            if os.path.isfile(f):
                rel = os.path.relpath(f, REPO)
                if (rel.startswith(EXCLUDED_TREES) or rel in EXCLUDED_FILES or "__pycache__" in rel
                        or "/fixtures/" in rel):
                    continue
                out.add(rel)
    return sorted(out)


def read(rel):
    with open(os.path.join(REPO, rel), "rb") as f:
        data = f.read()
    if b"\0" in data[:8192]:
        return None
    return data.decode("utf-8", "replace")


def strip_trailing_comment(line):
    """Remove a shell comment that starts with ' #' outside quotes (approximate)."""
    q = None
    for i, c in enumerate(line):
        if q:
            if c == q:
                q = None
        elif c in "'\"":
            q = c
        elif c == "#" and (i == 0 or line[i - 1] in " \t;"):
            return line[:i]
    return line


def code_lines(text, python=False):
    """(line number, code) for lines that are code: no comments, no heredoc bodies, no plain
    message lines (echo/printf/ui_print/log...)."""
    out = []
    heredoc = None
    for i, raw in enumerate(text.splitlines(), 1):
        if heredoc:
            if raw.strip() == heredoc:
                heredoc = None
            continue
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if not python:
            m = re.search(r"<<-?\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?", line)
            if m and "<<<" not in line:
                heredoc = m.group(1)
            line = strip_trailing_comment(line).strip()
        first = re.split(r"[\s(]", line, maxsplit=1)[0]
        if first in MSG_CMDS:
            continue
        out.append((i, line))
    return out


def tainted_vars(text):
    """Variables assigned on a line that names a never-touch partition, with the names."""
    out = {}
    for _, line in code_lines(text):
        m = re.match(r"(?:local\s+|readonly\s+|export\s+)?([A-Za-z_]\w*)=(.*)", line)
        if not m:
            continue
        rhs = m.group(2)
        names = {n.lower() for n in DISTINCTIVE_RE.findall(rhs)}
        names |= {n[1].lower() for n in COMMON_LOOKUP_RE.findall(rhs)}
        if names:
            out.setdefault(m.group(1), set()).update(names)
    return out


def assignments(text, var):
    return [m.group(1) for m in re.finditer(rf"(?m)^\s*(?:local\s+|readonly\s+|export\s+)?{var}=(.*)$", text)]


def classify_target(target, text, base, taint, allow_userdata=False):
    """None if the write target is allowed for this file, else a reason."""
    t = target.strip("\"'")
    if t in ("/dev/null", "-"):
        return None
    var = re.match(r"^\$\{?([A-Za-z_]\w*|\d)\}?(.*)$", t)
    if var:
        name, rest = var.group(1), var.group(2)
        if name in taint:
            names = taint[name]
            if allow_userdata and names <= {"userdata"}:
                return None
            return f"variable ${name} names a never-touch partition ({', '.join(sorted(names))})"
        if rest.startswith("/") or rest.startswith("."):
            return None  # a file inside a directory variable
        vals = " ".join(assignments(text, name))
        if re.search(r"(?i)kern", name + " " + vals):
            return None if base in KERNEL_WRITERS else f"kernel partition write outside {sorted(KERNEL_WRITERS)}"
        if re.search(r"(?i)misc", name + " " + vals):
            return None if base in MISC_WRITERS else "misc written outside clear-bcb"
        if FILE_TARGET_HINT.search(vals) or re.search(r"(?i)(file|img|image|tmp|out|dst|dest|piece|backup|log)$", name):
            if re.search(r"/dev/|by-name|bootdevice|mmcblk|/sys/class/block", vals):
                return f"variable ${name} looks like a block device ({vals.strip()[:80]})"
            return None
        return f"unclassified write target ${name} (assigned: {vals.strip()[:80] or 'nowhere in this file'})"
    if re.search(r"/dev/|by-name|bootdevice|mmcblk", t):
        if re.search(r"/(kernel|kernel_a)$", t):
            return None if base in KERNEL_WRITERS else "kernel partition write outside the allowed writers"
        if re.search(r"/misc$", t):
            return None if base in MISC_WRITERS else "misc written outside clear-bcb"
        return f"block device write: {t}"
    if DISTINCTIVE_RE.search(t):
        return f"never-touch name in write target: {t}"
    return None  # a plain file path


def check_phone_script(rel, text):
    base = os.path.basename(rel)
    initramfs = "/initramfs/" in rel
    python = text.startswith("#!") and "python" in text.splitlines()[0]
    taint = tainted_vars(text) if not python else {}
    bad = []
    for i, line in code_lines(text, python):
        where = f"{rel}:{i}: {line[:110]}"
        if python:
            if "BLKROSET" in line and base not in SETRW_FILES:
                bad.append(f"{where}  [BLKROSET outside the allowed files]")
            if FASTBOOT_DANGER_RE.search(line) or re.search(r"['\"](mkfs[\w.]*|sgdisk|parted|blkdiscard|wipefs)['\"]", line):
                bad.append(f"{where}  [forbidden tool]")
            continue
        m = FORBIDDEN_RE.search(line)
        if m:
            bad.append(f"{where}  [forbidden command {m.group(1)}]")
        if E2FSCK_RE.search(line) and not re.search(r"(?i)rootfs|home|img", line):
            bad.append(f"{where}  [e2fsck not on rootfs.img/home.img]")
        if FASTBOOT_DANGER_RE.search(line):
            bad.append(f"{where}  [fastboot erase/format/oem/flashing]")
        for fm in FASTBOOT_FLASH_RE.finditer(line):
            if fm.group(1).strip("\"'") != "kernel":
                bad.append(f"{where}  [fastboot flash of something other than kernel]")
        if DD_RE.search(line):
            for om in OF_RE.finditer(line):
                why = classify_target(om.group(1), text, base, taint)
                if why:
                    bad.append(f"{where}  [dd: {why}]")
        for dm in REDIR_DEV_RE.finditer(line):
            if not ALLOWED_DEV_REDIRECTS.match(dm.group(1)):
                bad.append(f"{where}  [redirect into {dm.group(1)}]")
        for vm in REDIR_VAR_RE.finditer(line):
            if vm.group(1) in taint:
                bad.append(f"{where}  [redirect into ${vm.group(1)} ({', '.join(sorted(taint[vm.group(1)]))})]")
        for sm in SETRW_RE.finditer(line):
            if initramfs:
                # the startup code switches only userdata back to rw, in the probe (lib/store.sh)
                t = sm.group(1).strip("\"'")
                vm2 = re.match(r"^\$\{?(\w+)\}?$", t)
                if base != "store.sh":
                    bad.append(f"{where}  [blockdev --setrw in the startup code outside the userdata probe]")
                elif vm2 and taint.get(vm2.group(1), set()) - {"userdata"}:
                    bad.append(f"{where}  [blockdev --setrw on {sorted(taint[vm2.group(1)])}]")
                elif not vm2 and re.search(r"/dev/|by-name", t) and "userdata" not in t:
                    bad.append(f"{where}  [blockdev --setrw on {t}]")
                continue
            if base not in SETRW_FILES:
                bad.append(f"{where}  [blockdev --setrw outside the allowed files]")
                continue
            why = classify_target(sm.group(1), text, base, taint)
            if why:
                bad.append(f"{where}  [blockdev --setrw: {why}]")
        if "BLKROSET" in line and not (initramfs or base in SETRW_FILES):
            bad.append(f"{where}  [BLKROSET outside the allowed files]")
        if REBOOT_RE.search(line):
            bad.append(f"{where}  [reboot into recovery]")
    return bad


def check_unit(rel, text):
    bad = []
    for i, raw in enumerate(text.splitlines(), 1):
        m = re.match(r"\s*Exec\w*\s*=\s*[-+!@:]*(.*)", raw)
        if not m:
            continue
        cmd = m.group(1)
        if FORBIDDEN_RE.search(cmd) or FASTBOOT_DANGER_RE.search(cmd) or REBOOT_RE.search(cmd):
            bad.append(f"{rel}:{i}: {raw.strip()}")
        if DD_RE.search(cmd) and OF_RE.search(cmd):
            bad.append(f"{rel}:{i}: dd in a unit: {raw.strip()}")
    return bad


def continued(text, lineno):
    """The command that starts on line lineno, with its backslash-continued lines joined."""
    lines = text.splitlines()
    parts = []
    i = lineno - 1
    while i < len(lines):
        part = lines[i].rstrip()
        parts.append(part.rstrip("\\").strip())
        if not part.endswith("\\"):
            break
        i += 1
    return " ".join(parts)


def check_build_script(rel, text):
    bad = []
    for i, line in code_lines(text):
        where = f"{rel}:{i}: {line[:110]}"
        if re.search(r"\bfastboot\b", line):
            bad.append(f"{where}  [fastboot in a build script]")
        m = BUILD_FORBIDDEN_RE.search(line)
        if m:
            bad.append(f"{where}  [forbidden command {m.group(1)}]")
        if MKFS_RE.search(line) and not re.search(r"(?i)img|image|loop|\$\{?\w*(OUT|WORK|TMP|IMG)\w*",
                                                  continued(text, i)):
            bad.append(f"{where}  [mkfs not on an image file]")
        for om in OF_RE.finditer(line) if DD_RE.search(line) else ():
            t = om.group(1).strip("\"'")
            if re.search(r"^/dev/(?!null)|by-name|bootdevice|mmcblk|/dev/sd[a-z]", t):
                bad.append(f"{where}  [dd to a block device]")
        for dm in REDIR_DEV_RE.finditer(line):
            if not ALLOWED_DEV_REDIRECTS.match(dm.group(1)):
                bad.append(f"{where}  [redirect into {dm.group(1)}]")
        if REBOOT_RE.search(line):
            bad.append(f"{where}  [reboot into recovery]")
    return bad


class Scope(unittest.TestCase):
    def test_required_scripts_exist(self):
        missing = [r for r in REQUIRED if not os.path.isfile(os.path.join(REPO, r))]
        self.assertEqual(missing, [])

    def test_scope_excludes_dfe(self):
        for rel in repo_glob(PHONE_GLOBS + UNIT_GLOBS + BUILD_GLOBS):
            self.assertFalse(rel.startswith(EXCLUDED_TREES), rel)
        for tree in EXCLUDED_TREES:
            self.assertFalse(any(tree in g for g in PHONE_GLOBS + UNIT_GLOBS + BUILD_GLOBS))


class Allowlist(unittest.TestCase):
    def test_phone_scripts(self):
        bad = []
        for rel in repo_glob(PHONE_GLOBS):
            text = read(rel)
            if text is not None:
                bad += check_phone_script(rel, text)
        self.assertEqual(bad, [], "\n" + "\n".join(bad))

    def test_units(self):
        bad = []
        for rel in repo_glob(UNIT_GLOBS):
            text = read(rel)
            if text is not None:
                bad += check_unit(rel, text)
        self.assertEqual(bad, [], "\n" + "\n".join(bad))

    def test_build_scripts(self):
        bad = []
        for rel in repo_glob(BUILD_GLOBS):
            text = read(rel)
            if text is not None:
                bad += check_build_script(rel, text)
        self.assertEqual(bad, [], "\n" + "\n".join(bad))


class CheckerSelfTest(unittest.TestCase):
    """The checker must catch the dangerous patterns and accept the allowed ones."""

    def bad(self, script, name=f"{Y9}/installer/update-binary"):
        return check_phone_script(name, "#!/sbin/sh\n" + script)

    def test_catches(self):
        cases = [
            'dd if=x.img of=/dev/block/bootdevice/by-name/vbmeta',
            'dd if=x.img of=/dev/block/by-name/system bs=1M',
            'ER="$(find_part erecovery_ramdisk)"\ndd if=x of="$ER"',
            'V=/dev/block/by-name/vendor_a\ncat x.img > "$V"',
            'mkfs.ext4 /dev/block/by-name/userdata',
            'make_f2fs "$DATA"',
            'fastboot erase userdata',
            'fastboot flash recovery_ramdisk x.img',
            'fastboot oem unlock',
            'sgdisk -Z /dev/block/mmcblk0',
            'blkdiscard /dev/block/mmcblk0p10',
            'cat x > /dev/block/mmcblk0p5',
            'altura-reboot restart recovery',
            'adb reboot recovery',
            'twrp wipe data',
            'NV=/dev/block/by-name/nvme\nblockdev --setrw "$NV"',
            'resize2fs "$IMG"',
            'e2fsck -fy /dev/block/by-name/userdata',
            'dd if=x of="$SOMETHING"',
        ]
        for c in cases:
            self.assertTrue(self.bad(c), c)

    def test_misc_only_in_clear_bcb(self):
        s = 'MISC="$(find_part misc)"\ndd if=/dev/zero of="$MISC" bs=832 count=1 conv=notrunc,fsync'
        self.assertTrue(self.bad(s))
        self.assertFalse(self.bad(s, f"{LIBEXEC}/clear-bcb"))
        self.assertTrue(self.bad('blockdev --setrw "$KERN"', f"{LIBEXEC}/report"))

    def test_kernel_only_in_writers(self):
        s = 'KERN="$(find_kernel)"\ndd if=new.img of="$KERN" conv=fsync'
        self.assertFalse(self.bad(s))
        self.assertFalse(self.bad(s, f"{LIBEXEC}/bootctl"))
        self.assertTrue(self.bad(s, f"{LIBEXEC}/logs"))

    def test_accepts(self):
        ok = [
            'dd if="$KERN" of="$STORE/backup/$base.img" bs=1048576',
            'dd if="$INCOMING/piece" of="$INCOMING/rootfs.img" bs=1048576 seek=4 conv=notrunc',
            'dd if="$BACKUP" of="$BK_DIR/$sdbase.img" bs=1048576',
            'ER="$(find_part erecovery_ramdisk)"\ndd if="$ER" bs=4096 count=10 | sha256sum',
            'echo 3 > /proc/sys/vm/drop_caches',
            'echo "never flash vbmeta" > /dev/kmsg',
            'ui_print "fastboot flash erecovery_ramdisk InternetRecovery-jkm-lx2.img"',
            '# fastboot erase is never used',
            'altura-reboot restart bootloader',
            'e2fsck -p "$STORE/altura/rootfs.img"',
            'cat <<EOF\nfastboot erase userdata\nEOF\necho done',
            'fastboot flash kernel "$IMG"',
        ]
        for c in ok:
            self.assertEqual(self.bad(c, f"{Y9}/pc/altura-y9-pc.sh"), [], c)

    def test_initramfs_userdata_probe(self):
        s = '_pu_dev="$DEVDIR/$(find_partname userdata)"\nblockdev --setrw "$_pu_dev"'
        self.assertFalse(check_phone_script(f"{Y9}/initramfs/lib/store.sh", s))
        self.assertTrue(check_phone_script(f"{Y9}/initramfs/init", s))
        self.assertTrue(check_phone_script(f"{LIBEXEC}/logs", s))
        s2 = 'V="$(find_partname vbmeta_a)"\nblockdev --setrw "$V"'
        self.assertTrue(check_phone_script(f"{Y9}/initramfs/lib/store.sh", s2))

    def test_build_script_rules(self):
        self.assertFalse(check_build_script("scripts/y9-os/x.sh", 'mkfs.ext4 -F -d "$TREE" "$OUT/rootfs.img"'))
        self.assertTrue(check_build_script("scripts/y9-os/x.sh", "mkfs.ext4 /dev/sdb1"))
        self.assertTrue(check_build_script("scripts/y9-os/x.sh", "fastboot flash kernel x.img"))
        self.assertTrue(check_build_script("scripts/y9-os/x.sh", "dd if=x.img of=/dev/mmcblk0"))

    def test_units_rules(self):
        self.assertTrue(check_unit("x.service", "ExecStart=/sbin/mkfs.f2fs /dev/block/by-name/userdata"))
        self.assertFalse(check_unit("x.service", "ExecStart=/usr/libexec/altura-y9/logs"))


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Altura OS Mobile (Y9) 1.0 QEMU tests: full aarch64 boot test, 4.9 kernel proofs, cpio helpers.

TEST ONLY. Everything runs in QEMU on image FILES; nothing here touches a phone or a real disk.

    boottest.py run --kernel vmlinuz-6.12 --initrd altura.cpio --modules tests-modules.cpio \\
        --rootfs rootfs.img --home home.img --kernel49 Image-4.9-qemu --out DIR \\
        [--initramfs-test-json initramfs-test.json] [--kernel49-json kernel49-test.json] \\
        [--boots 1,2,3] [--tcg-scale 6] [--stop-after initramfs] [--userdata-mib 10240]
    boottest.py qemu49 --image Image-4.9-qemu --image-noinit Image-4.9-qemu-noinit --busybox BB \\
        --out DIR [--lxc-conf lxc-android-blockdev.conf] [--tcg-scale 6]
    boottest.py strip-init IN.cpio OUT.cpio        # same cpio without /init (keeps /root, /dev/console)
    boottest.py mini-cpio --busybox BB --out X     # minimal /init that prints "ALTURA-INIT start"
    boottest.py extract-busybox CPIO OUT           # /altura/bin/busybox out of the initramfs cpio

run (design 5.6, job boottest on the arm64 runner; run it as root: it uses losetup and mount on
  the test disk FILE through per-partition loop devices, and modprobe f2fs):
  disk: make-test-disk.py layout (5.2.4 names), userdata f2fs holding altura/rootfs.img and
  home.img (cp --sparse=always), config/initial-password (test value) and fake "Android" files
  outside altura/; vendor_a is an EROFS image of mobile/y9-os/qemu/fake-vendor (labelled fake).
  QEMU: -M virt, cortex-a53 under TCG (host CPU with KVM), 4 CPUs, 3 GiB, virtio-gpu 1080x2340,
  virtio keyboard and tablet, QMP screendump, serial ttyAMA0.
  cmdline: the D3 built-in arguments first (as CONFIG_CMDLINE_EXTEND puts them on the phone), then
  the S7 Huawei-like line, then "altura.boottest=1 console=ttyAMA0".
  Boot 1: altura session (initramfs markers to switch_root, then ALTURA-BT markers up to
          shell_ready layout=phone and shell_alive, a 1080x2340 screenshot that passes the
          png_stats non-blank checks, a clean poweroff through the exitrd);
  Boot 2: config/session=phosh, screenshot;
  Boot 3: P3, the same disk on the 4.9 QEMU kernel (built-in initramfs), systemd must reach a target.
  After each boot on the host: files outside /altura unchanged, fsck.f2fs dry run clean,
  boot-count 0 (boots 1 and 2), every never-touch partition's sha256 unchanged.
  Writes qemu-results.json (design 4.8), qemu-details.json, serial logs and screenshots.

qemu49 (job qemu49): P1 (skip_initramfs + built-in /init runs and reaches the test rootfs), P2
  (no /init in the built-in cpio: the kernel mounts root=), P4 (scripts/y9-os/cgroup-devices-test.sh
  with the container's device deny lines) -> kernel49-test.json.

Exit status 0 only if everything required passed.
"""
import argparse
import datetime
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_ab = _load("altura_boottest_helpers", os.path.join(REPO, "scripts", "altura", "boottest.py"))
disk = _load("y9_make_test_disk", os.path.join(HERE, "make-test-disk.py"))

MARK_RE = _ab.MARK_RE                 # ALTURA-BT <key> <value> (Linux reporter, same protocol)
QMP = _ab.QMP
png_stats = _ab.png_stats
kvm_usable = _ab.kvm_usable
first_existing = _ab.first_existing
sha256 = _ab.sha256
DESKTOP_MIN_COLOURS = _ab.DESKTOP_MIN_COLOURS
MAX_DARK = _ab.MAX_DARK

INIT_RE = re.compile(r"ALTURA-INIT (\S+)(?: (.*))?$")        # initramfs kmsg markers (4.6)
TEST_RE = re.compile(r"ALTURA-INIT-TEST (\S+)(?: (.*))?$")   # test rootfs markers
P4_RE = re.compile(r"ALTURA-P4 (\S+)(?: (.*))?$")            # cgroup-devices-test.sh

D3_ARGS = ("console=tty0 printk.devkmsg=on systemd.unified_cgroup_hierarchy=0 "
           "SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1")
CGROUP_ARGS = ("systemd.unified_cgroup_hierarchy=0", "SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1")
# stock JKM kernel header cmdline (mobile/y9-kernel/bootimg.json) + what the os header adds (D3)
STOCK_CMDLINE = ("loglevel=4 initcall_debug=n page_tracker=on unmovable_isolate1=2:192M,3:224M,4:256M "
                 "printktimer=0xfff0a000,0x534,0x538 androidboot.selinux=enforcing buildvariant=user")
OS_HEADER_EXTRA = "ignore_loglevel log_buf_len=4M printk.devkmsg=on"
SERIAL = "ABC123"

SCREEN = (1080, 2340)
# deadlines in seconds after QEMU start with KVM; multiplied by --tcg-scale under TCG
DEADLINES = {"init_start": 30, "switch_root": 120, "systemd_ready": 300, "shell_ready": 420,
             "shell_alive": 450, "session_alive": 450, "done": 600, "poweroff": 700,
             "qemu49": 60, "p3_target": 400}
INIT_FAIL_KEYS = ("rescue", "panic", "recovery_guard", "charger")
SYSTEMD_OK = ("running", "degraded")


def log(msg):
    print(f"[y9-boottest {datetime.datetime.now(datetime.timezone.utc):%H:%M:%S}] {msg}", flush=True)


# ---- newc cpio ---------------------------------------------------------------------------------
def read_cpio(data):
    """Entries of one or more concatenated newc archives (later entries win on the same name)."""
    out = []
    pos = 0
    while pos + 110 <= len(data):
        if data[pos:pos + 6] != b"070701":
            if data[pos:pos + 1] == b"\0":      # padding between concatenated archives
                pos += 1
                continue
            raise ValueError(f"not a newc cpio at offset {pos}")
        f = [int(data[pos + 6 + 8 * i: pos + 14 + 8 * i], 16) for i in range(13)]
        namesize, filesize = f[11], f[6]
        name = data[pos + 110: pos + 110 + namesize - 1].decode("utf-8", "replace")
        pos = (pos + 110 + namesize + 3) & ~3
        body = data[pos: pos + filesize]
        pos = (pos + filesize + 3) & ~3
        if name == "TRAILER!!!":
            continue
        out.append({"name": name.lstrip("./") or ".", "ino": f[0], "mode": f[1], "uid": f[2],
                    "gid": f[3], "nlink": f[4], "mtime": f[5], "data": body,
                    "rdevmajor": f[9], "rdevminor": f[10]})
    return out


def write_cpio(entries, mtime=None):
    """Deterministic newc archive (entries in the given order, inode numbers 1..n)."""
    if mtime is None:
        mtime = int(os.environ.get("SOURCE_DATE_EPOCH", "0") or 0)
    buf = bytearray()

    def add(name, mode, data=b"", ino=0, rmaj=0, rmin=0, nlink=1):
        nb = name.encode() + b"\0"
        hdr = "070701" + "".join(f"{v:08X}" for v in (
            ino, mode, 0, 0, nlink, mtime, len(data), 0, 0, rmaj, rmin, len(nb), 0))
        buf.extend(hdr.encode() + nb)
        buf.extend(b"\0" * ((-len(buf)) % 4))
        buf.extend(data)
        buf.extend(b"\0" * ((-len(buf)) % 4))

    for i, e in enumerate(entries, 1):
        add(e["name"], e["mode"], e.get("data", b""), i, e.get("rdevmajor", 0), e.get("rdevminor", 0),
            2 if (e["mode"] & 0o170000) == 0o040000 else 1)
    add("TRAILER!!!", 0)
    buf.extend(b"\0" * ((-len(buf)) % 512))
    return bytes(buf)


def d(name, mode=0o755):
    return {"name": name, "mode": 0o040000 | mode}


def f(name, data, mode=0o644):
    return {"name": name, "mode": 0o100000 | mode, "data": data if isinstance(data, bytes) else data.encode()}


def ln(name, target):
    return {"name": name, "mode": 0o120777, "data": target.encode()}


def chardev(name, major, minor, mode=0o600):
    return {"name": name, "mode": 0o020000 | mode, "rdevmajor": major, "rdevminor": minor}


def ensure_fallback_entries(entries):
    """/root (dir 0700) and /dev/console (char 5:1) are what the kernel's no-/init path needs."""
    names = {e["name"] for e in entries}
    extra = []
    if "dev" not in names:
        extra.append(d("dev"))
    if "dev/console" not in names:
        extra.append(chardev("dev/console", 5, 1))
    if "root" not in names:
        extra.append(d("root", 0o700))
    return extra + entries


def strip_init(src, dst):
    with open(src, "rb") as fh:
        entries = [e for e in read_cpio(fh.read()) if e["name"] != "init"]
    entries = ensure_fallback_entries(entries)
    with open(dst, "wb") as fh:
        fh.write(write_cpio(entries))


def extract_busybox(cpio_path, out):
    with open(cpio_path, "rb") as fh:
        for e in read_cpio(fh.read()):
            if e["name"] in ("altura/bin/busybox", "bin/busybox") and (e["mode"] & 0o170000) == 0o100000:
                with open(out, "wb") as o:
                    o.write(e["data"])
                os.chmod(out, 0o755)
                return out
    raise SystemExit(f"no busybox binary in {cpio_path}")


BB_APPLETS = ("sh", "mount", "umount", "mkdir", "cat", "echo", "grep", "sed", "sleep", "switch_root",
              "poweroff", "sync", "ls", "tr", "cut", "head", "tail", "awk", "dd", "printf", "test", "[",
              "mknod", "basename", "wc", "id", "cp", "rm", "ln", "chmod", "uname", "stat", "od", "rmdir")


def busybox_entries(busybox):
    with open(busybox, "rb") as fh:
        bb = fh.read()
    es = [d("bin"), d("sbin"), f("bin/busybox", bb, 0o755)]
    es += [ln(f"bin/{a}", "busybox") for a in BB_APPLETS]
    return es


MINI_INIT = r"""#!/bin/sh
# Minimal test /init (QEMU only): prints the initramfs start marker, mounts root= and switches to it.
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev 2>/dev/null
echo "altura-init: ALTURA-INIT start qemu-mini" > /dev/kmsg
root=$(tr ' ' '\n' < /proc/cmdline | sed -n 's/^root=//p' | tail -n 1)
i=0
while [ ! -b "$root" ] && [ $i -lt 30 ]; do sleep 1; i=$((i + 1)); done
mkdir -p /newroot
if mount -t ext4 -o ro "$root" /newroot; then
	echo "altura-init: ALTURA-INIT switch_root /sbin/init" > /dev/kmsg
	umount /proc /sys
	exec switch_root /newroot /sbin/init
fi
echo "altura-init: ALTURA-INIT panic cannot mount $root" > /dev/kmsg
poweroff -f
"""

TEST_ROOTFS_INIT = r"""#!/bin/sh
# Test rootfs init (QEMU only): reports where it runs from and powers off. Every line goes to
# stdout and to the kernel log (the initramfs may have left stdout elsewhere).
# (no "2>/dev/null" before /dev is mounted: on a read-only root without device nodes the
# redirection itself fails and the command would not run)
[ -r /proc/cmdline ] || mount -t proc proc /proc
[ -d /sys/class ] || mount -t sysfs sysfs /sys
[ -c /dev/kmsg ] || mount -t devtmpfs devtmpfs /dev
say() {
	echo "ALTURA-INIT-TEST $*"
	if [ -c /dev/kmsg ]; then echo "ALTURA-INIT-TEST $*" > /dev/kmsg; fi
}
say reached
say root "$(awk '$2=="/" {print $1" "$3}' /proc/mounts | tail -n 1)"
say cmdline "$(cat /proc/cmdline)"
for p in /sys/class/block/*; do
	[ -f "$p/ro" ] && say ro "$(basename "$p")=$(cat "$p/ro")"
done
sync
say done
poweroff -f
"""

P4_INIT = r"""#!/bin/sh
# P4 test guest /init (QEMU only, 4.9 test kernel): the container's device rules on cgroup v1.
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev 2>/dev/null
mount -t tmpfs tmpfs /tmp
i=0
while [ ! -b /dev/vda ] && [ $i -lt 30 ]; do sleep 1; i=$((i + 1)); done
sh /cgroup-devices-test.sh /lxc-android-blockdev.conf vda
echo "ALTURA-P4 exit $?"
sync
poweroff -f
"""


def mini_cpio(busybox, out, init=MINI_INIT, extra=()):
    es = [d("dev"), chardev("dev/console", 5, 1), d("proc"), d("sys"), d("root", 0o700), d("tmp"),
          d("newroot")] + busybox_entries(busybox) + list(extra)
    if init is not None:
        es.append(f("init", init, 0o755))
    with open(out, "wb") as fh:
        fh.write(write_cpio(es))
    return out


def test_rootfs_image(busybox, out, size_mib=24):
    """Tiny ext4 test rootfs whose /sbin/init prints ALTURA-INIT-TEST markers and powers off."""
    with tempfile.TemporaryDirectory(prefix="y9-testroot-") as t:
        for sub in ("bin", "sbin", "proc", "sys", "dev", "run", "tmp", "etc", "altura/store"):
            os.makedirs(os.path.join(t, sub), exist_ok=True)
        shutil.copy(busybox, os.path.join(t, "bin", "busybox"))
        os.chmod(os.path.join(t, "bin", "busybox"), 0o755)
        for a in BB_APPLETS:
            os.symlink("busybox", os.path.join(t, "bin", a))
        with open(os.path.join(t, "sbin", "init"), "w") as fh:
            fh.write(TEST_ROOTFS_INIT)
        os.chmod(os.path.join(t, "sbin", "init"), 0o755)
        # the bootloader's "init=/init" names Android's /init on the system partition (P2 path)
        os.symlink("sbin/init", os.path.join(t, "init"))
        with open(os.path.join(t, "etc", "os-release"), "w") as fh:
            fh.write('NAME="Altura OS Mobile QEMU test rootfs"\nID=altura-test\n')
        disk.ext4_image(t, out, size_mib, "altura-root")
    return out


# ---- serial log parsing ------------------------------------------------------------------------
def parse_serial(text):
    """Markers of a serial log: {"init": [(key, value), ...], "init_first": {}, "bt": {}, "test": {},
    "p4": {}}. The first value of a key wins (a later repeat does not hide an earlier result)."""
    res = {"init": [], "init_first": {}, "bt": {}, "test": {}, "test_all": [], "p4": {}}
    for raw in text.splitlines():
        line = raw.strip("\r\x00 ")
        i = line.find("ALTURA-INIT-TEST ")
        if i >= 0:
            m = TEST_RE.match(line[i:])
            if m:
                k, v = m.group(1), (m.group(2) or "").strip()
                res["test_all"].append((k, v))
                res["test"].setdefault(k, v)
            continue
        i = line.find("ALTURA-INIT ")
        if i >= 0:
            m = INIT_RE.match(line[i:])
            if m:
                k, v = m.group(1), (m.group(2) or "").strip()
                res["init"].append((k, v))
                res["init_first"].setdefault(k, v)
            continue
        i = line.find("ALTURA-BT ")
        if i >= 0:
            m = MARK_RE.match(line[i:])
            if m:
                res["bt"].setdefault(m.group(1), (m.group(2) or "").strip())
            continue
        i = line.find("ALTURA-P4 ")
        if i >= 0:
            m = P4_RE.match(line[i:])
            if m:
                res["p4"].setdefault(m.group(1), (m.group(2) or "").strip())
    return res


def parse_ro_parts(value):
    """'fastboot_a=1 nvme=1 userdata=0' -> {name: '1'}."""
    out = {}
    for tok in (value or "").replace(",", " ").split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def ro_parts_ok(value, store_on_userdata=True):
    """Every protected partition reported ro=1 in the guest, except the BFM/log ones (and userdata
    when the store is on it). Returns (ok, list of bad names)."""
    ro = parse_ro_parts(value)
    allowed = set(disk.RW_ALLOWED) if store_on_userdata else set(disk.RW_ALLOWED) - {"userdata"}
    bad = [n for n in disk.PROTECTED if n not in allowed and ro.get(n) != "1"]
    return (bool(ro) and not bad), bad


def deadline(key, kvm, scale):
    return DEADLINES[key] * (1 if kvm else scale)


def s7_cmdline(partuuid):
    return (f"{STOCK_CMDLINE} {OS_HEADER_EXTRA} skip_initramfs root=PARTUUID={partuuid} init=/init "
            f"console=ttyS0 androidboot.serialno={SERIAL}")


def guest_cmdline(partuuid, kernel49=False, extra=()):
    """On the phone CONFIG_CMDLINE (D3) comes first and the bootloader's line follows. The 4.9 test
    kernel has the same CONFIG_CMDLINE_EXTEND, so it gets only the bootloader part."""
    parts = [] if kernel49 else [D3_ARGS]
    parts += [s7_cmdline(partuuid), "altura.boottest=1", "console=ttyAMA0"] + list(extra)
    return " ".join(parts)


def png_size(path):
    with open(path, "rb") as fh:
        head = fh.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


def screenshot_ok(path):
    """(ok, reason): 1080x2340 and not blank by png_stats (as scripts/altura/boottest.py checks the
    desktop: at least DESKTOP_MIN_COLOURS coarse colours, less than MAX_DARK near-black)."""
    if not path or not os.path.exists(path):
        return False, "no screenshot"
    size = png_size(path)
    if size != SCREEN:
        return False, f"size {size}, want {SCREEN}"
    st = png_stats(path)
    if st is None:
        return False, "png_stats unavailable (python3-pil missing?)"
    mean, colours, dark = st
    if colours < DESKTOP_MIN_COLOURS or dark >= MAX_DARK:
        return False, f"blank-looking (colours {colours}, dark {dark:.2f})"
    return True, f"colours {colours}, dark {dark:.2f}, mean {mean:.0f}"


# ---- QEMU guest --------------------------------------------------------------------------------
class Guest:
    def __init__(self, a, name, kernel, cmdline, drive, initrd=None, gpu=False, memory=None, smp=None):
        self.a, self.name, self.kernel, self.cmdline = a, name, kernel, cmdline
        self.drive, self.initrd, self.gpu = drive, initrd, gpu
        self.memory = memory or a.memory
        self.smp = smp or a.smp
        self.serial_path = os.path.join(a.out, f"serial-{name}.log")
        self.tmp = tempfile.mkdtemp(prefix=f"y9bt-{name}-")
        self.proc = self.qmp = self.t0 = None
        self.m = parse_serial("")
        self.notes = []

    def cmd(self):
        a = self.a
        c = [a.qemu, "-name", f"altura-y9-{self.name}", "-M", "virt",
             "-accel", "kvm" if a.kvm else "tcg", "-cpu", "host" if a.kvm else "cortex-a53",
             "-smp", str(self.smp), "-m", str(self.memory), "-kernel", self.kernel,
             "-append", self.cmdline, "-no-reboot", "-display", "none",
             "-chardev", f"file,id=ser0,path={self.serial_path}", "-serial", "chardev:ser0",
             "-monitor", "none", "-qmp", f"unix:{self.tmp}/qmp.sock,server=on,wait=off",
             "-drive", f"if=none,id=d0,format=raw,file={self.drive}", "-device", "virtio-blk-pci,drive=d0",
             "-netdev", "user,id=n0,restrict=on", "-device", "virtio-net-pci,netdev=n0"]
        if self.initrd:
            c += ["-initrd", self.initrd]
        if self.gpu:
            c += ["-device", f"virtio-gpu-pci,xres={SCREEN[0]},yres={SCREEN[1]}",
                  "-device", "virtio-keyboard-pci", "-device", "virtio-tablet-pci"]
        return c

    def start(self):
        open(self.serial_path, "w").close()
        c = self.cmd()
        log(f"{self.name}: {' '.join(c)}")
        self.qlog = open(os.path.join(self.tmp, "qemu.log"), "w")
        self.proc = subprocess.Popen(c, stdout=self.qlog, stderr=subprocess.STDOUT)
        self.t0 = time.time()
        try:
            self.qmp = QMP(os.path.join(self.tmp, "qmp.sock"))
        except OSError as e:
            self.notes.append(f"QMP not available: {e}")

    def elapsed(self):
        return time.time() - self.t0

    def poll(self):
        try:
            with open(self.serial_path, "rb") as fh:
                text = fh.read().decode("utf-8", "replace")
        except OSError:
            return self.m
        old = dict(self.m["bt"])
        old_init = len(self.m["init"])
        self.m = parse_serial(text)
        for k, v in self.m["init"][old_init:]:
            log(f"{self.name}: +{self.elapsed():.0f}s init {k} = {v}")
        for k, v in self.m["bt"].items():
            if k not in old:
                log(f"{self.name}: +{self.elapsed():.0f}s BT {k} = {v}")
        return self.m

    def exited(self):
        return self.proc.poll() is not None

    def wait(self, pred, limit, what):
        """Poll until pred(markers) is true, QEMU exits or limit seconds pass. True if pred held."""
        while True:
            self.poll()
            if pred(self.m):
                return True
            if self.exited():
                self.poll()
                if pred(self.m):
                    return True
                self.notes.append(f"QEMU exited (status {self.proc.returncode}) while waiting for {what}")
                return False
            if self.elapsed() > limit:
                self.notes.append(f"timeout after {limit:.0f}s waiting for {what}")
                return False
            time.sleep(1)

    def wait_exit(self, limit):
        while not self.exited() and self.elapsed() < limit:
            time.sleep(1)
        self.poll()
        return self.exited()

    def screenshot(self, path):
        if not self.qmp:
            return None
        r = self.qmp.cmd("screendump", filename=path, format="png")
        if "error" in r:
            self.notes.append(f"screendump failed: {r['error'].get('desc')}")
            return None
        return path

    def stop(self):
        if self.qmp:
            try:
                self.qmp.cmd("quit")
            except (OSError, ConnectionError, ValueError):
                pass
            self.qmp.close()
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.qlog.close()
        with open(os.path.join(self.tmp, "qemu.log"), errors="replace") as fh:
            q = fh.read().strip()
        if q:
            self.notes.append("QEMU said: " + q[-400:])
        shutil.rmtree(self.tmp, ignore_errors=True)


# ---- qemu49: P1, P2, P4 ------------------------------------------------------------------------
def lxc_deny_lines(conf_path):
    """The X of every 'lxc.cgroup.devices.deny = X' line (what cgroup-devices-test.sh applies)."""
    out = []
    with open(conf_path) as fh:
        for line in fh:
            m = re.match(r"\s*lxc\.cgroup\.devices\.deny\s*=\s*(.+?)\s*$", line)
            if m:
                out.append(m.group(1))
    return out


# the D10 L6 lines, used only until the rootfs agent's file exists (reported in the JSON)
D10_L6_CONF = ("# D10 L6 fallback (the rootfs file was missing)\n"
               "lxc.cgroup.devices.deny = b *:* w\n"
               "lxc.include = /run/altura/lxc-blockdev-wholedisk.conf\n")
LXC_CONF = os.path.join(REPO, "mobile", "y9-os", "rootfs", "overlay", "etc", "altura-y9",
                        "lxc-android-blockdev.conf")


def build_p_disk(a, busybox, work):
    """Small 5.2.4 disk: system_a holds the test rootfs (P2's root=), userdata holds
    altura/rootfs.img (the same test rootfs, for the real initramfs in P1)."""
    path = os.path.join(work, "p-disk.img")
    rootfs = test_rootfs_image(busybox, os.path.join(work, "test-rootfs.img"), 16)
    tab = disk.create_disk(path, userdata_mib=96)
    disk.write_partition(path, tab["system_a"], rootfs)
    src = os.path.join(work, "udsrc")
    for sub in ("altura/config", "altura/state", "altura/logs", "media/0/DCIM"):
        os.makedirs(os.path.join(src, sub), exist_ok=True)
    shutil.copy(rootfs, os.path.join(src, "altura", "rootfs.img"))
    with open(os.path.join(src, "altura", "VERSION"), "w") as fh:
        fh.write("1.0\n")
    with open(os.path.join(src, "media/0/DCIM/photo.jpg"), "wb") as fh:
        fh.write(os.urandom(100000))
    ud = os.path.join(work, "userdata.f2fs")
    disk.userdata_image_unprivileged(src, ud, 80)
    disk.write_partition(path, tab["userdata"], ud)
    os.unlink(ud)
    return path, tab


def kernel_initramfs_line(serial_path):
    """The init patch's own kernel message ("initramfs: skip_initramfs ...") as evidence."""
    with open(serial_path, errors="replace") as fh:
        for line in fh:
            if "initramfs: skip_initramfs" in line:
                return line.strip()
    return ""


def cmd_qemu49(a):
    os.makedirs(a.out, exist_ok=True)
    a.kvm = a.accel == "kvm" or (a.accel == "auto" and kvm_usable())
    work = tempfile.mkdtemp(prefix="y9-qemu49-", dir=a.work)
    res = {"format": 1, "kernel": os.path.basename(a.image), "accel": "kvm" if a.kvm else "tcg",
           "checks": {}, "notes": []}
    try:
        path, tab = build_p_disk(a, a.busybox, work)
        before = disk.hash_partitions(path)
        sysidx = tab["system_a"]["index"]
        # panic=-1 only makes a failing run end at once (QEMU runs with -no-reboot)
        base = f"skip_initramfs root=/dev/vda{sysidx} init=/init console=ttyAMA0 ignore_loglevel panic=-1"
        lim = deadline("qemu49", a.kvm, a.tcg_scale)

        # P1: built-in initramfs with /init, skip_initramfs on the command line
        g = Guest(a, "p1", a.image, base + " altura.boottest=1", path, memory=1024, smp=2)
        g.start()
        g.wait(lambda m: "done" in m["test"] or any(k in m["init_first"] for k in ("panic",)), lim, "P1 test rootfs")
        g.wait_exit(lim)
        g.stop()
        m = g.m
        p1 = {"init_start": m["init_first"].get("start"), "switch_root": m["init_first"].get("switch_root"),
              "test_rootfs": "reached" in m["test"], "root": m["test"].get("root", ""),
              "cmdline": m["test"].get("cmdline", ""), "serial_log": os.path.basename(g.serial_path),
              "notes": g.notes}
        p1["kernel_initramfs_line"] = kernel_initramfs_line(g.serial_path)
        # evidence only: what the test rootfs saw in /sys/class/block/*/ro after the initramfs
        p1["guest_ro"] = " ".join(v for k, v in m["test_all"] if k == "ro")
        p1["pass"] = bool(p1["init_start"]) and p1["test_rootfs"] and "skip_initramfs" in p1["cmdline"]
        res["checks"]["P1"] = p1

        # P2: built-in cpio without /init: the kernel itself mounts root= (system_a test rootfs)
        g = Guest(a, "p2", a.image_noinit, base, path, memory=1024, smp=2)
        g.start()
        g.wait(lambda m: "done" in m["test"], lim, "P2 test rootfs")
        g.wait_exit(lim)
        g.stop()
        m = g.m
        p2 = {"init_start": m["init_first"].get("start"), "test_rootfs": "reached" in m["test"],
              "root": m["test"].get("root", ""), "serial_log": os.path.basename(g.serial_path),
              "notes": g.notes}
        p2["kernel_initramfs_line"] = kernel_initramfs_line(g.serial_path)
        root_dev = p2["root"].split(" ")[0]
        p2["pass"] = (p2["test_rootfs"] and p2["init_start"] is None
                      and root_dev in (f"/dev/vda{sysidx}", "/dev/root"))
        res["checks"]["P2"] = p2

        # P4: cgroup v1 device rules (no skip_initramfs: the external test initrd's /init replaces
        # the built-in one, the path a recovery ramdisk takes)
        conf = a.lxc_conf or (LXC_CONF if os.path.exists(LXC_CONF) else None)
        conf_text = D10_L6_CONF if conf is None else open(conf).read()
        res["p4_rules_source"] = "D10 L6 fallback lines" if conf is None else os.path.relpath(conf, REPO)
        with open(os.path.join(REPO, "scripts", "y9-os", "cgroup-devices-test.sh")) as fh:
            script = fh.read()
        p4cpio = mini_cpio(a.busybox, os.path.join(work, "p4.cpio"), P4_INIT,
                           [f("cgroup-devices-test.sh", script, 0o755), f("lxc-android-blockdev.conf", conf_text)])
        g = Guest(a, "p4", a.image, "console=ttyAMA0 ignore_loglevel panic=-1", path, initrd=p4cpio,
                  memory=1024, smp=2)
        g.start()
        g.wait(lambda m: "result" in m["p4"], lim, "P4 result")
        g.wait_exit(lim)
        g.stop()
        p4 = dict(g.m["p4"])
        p4.update({"serial_log": os.path.basename(g.serial_path), "notes": g.notes,
                   "rules": lxc_deny_lines_text(conf_text)})
        p4["pass"] = p4.get("result") == "pass"
        res["checks"]["P4"] = p4

        after = disk.hash_partitions(path)
        changed = disk.compare_hashes(before, after)
        res["protected_partitions_unchanged"] = not changed
        if changed:
            res["notes"].append("changed partitions: " + ", ".join(changed))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    res["kernel49_skip_initramfs"] = "pass" if res["checks"].get("P1", {}).get("pass") and \
        res["checks"].get("P2", {}).get("pass") else "fail"
    res["kernel49_cgroup_devices"] = "pass" if res["checks"].get("P4", {}).get("pass") else "fail"
    res["result"] = "pass" if (res["kernel49_skip_initramfs"] == "pass" and res["kernel49_cgroup_devices"] == "pass"
                               and res.get("protected_partitions_unchanged")) else "fail"
    with open(os.path.join(a.out, "kernel49-test.json"), "w") as fh:
        json.dump(res, fh, indent=1)
    log(f"kernel49-test.json: P1 {res['checks'].get('P1', {}).get('pass')} P2 "
        f"{res['checks'].get('P2', {}).get('pass')} P4 {res['checks'].get('P4', {}).get('pass')} -> {res['result']}")
    return 0 if res["result"] == "pass" else 1


def lxc_deny_lines_text(text):
    return [m.group(1) for m in (re.match(r"\s*lxc\.cgroup\.devices\.deny\s*=\s*(.+?)\s*$", ln_)
                                 for ln_ in text.splitlines()) if m]


# ---- run: the full boot test ----------------------------------------------------------------------
def normalise_scenarios(doc):
    """initramfs-test.json -> {"S1": "pass"|"fail", ...}. Accepts {"scenarios": {...}} or a flat
    map, with values "pass"/"fail", true/false or {"result": ...}/{"pass": ...}."""
    if not isinstance(doc, dict):
        return {}
    src = doc.get("scenarios", doc)
    out = {}
    if isinstance(src, list):
        src = {s.get("id"): s for s in src if isinstance(s, dict)}
    for k, v in src.items():
        if not (isinstance(k, str) and re.fullmatch(r"S\d+[ab]?", k)):
            continue
        if isinstance(v, dict):
            v = v.get("result", v.get("pass", v.get("passed")))
        ok = v is True or (isinstance(v, str) and v.lower() in ("pass", "passed", "ok"))
        out[k] = "pass" if ok else "fail"
    return out


def required_scenarios():
    ids = [f"S{i}" for i in range(1, 15) if i != 13] + ["S13a", "S13b"]
    return sorted(ids, key=lambda s: (int(re.sub(r"\D", "", s)), s))


def scenarios_all_pass(sc):
    """S1-S14 all passed (S13 may be given as S13 or as S13a + S13b)."""
    for i in range(1, 15):
        k = f"S{i}"
        if i == 13 and k not in sc:
            if sc.get("S13a") != "pass" or sc.get("S13b") != "pass":
                return False
            continue
        if sc.get(k) != "pass":
            return False
    return True


class BootTest:
    def __init__(self, a):
        self.a = a
        self.details = {"boots": {}, "host_checks": {}, "notes": []}
        self.failures = []

    def fail(self, msg):
        log("FAIL: " + msg)
        self.failures.append(msg)

    # disk ------------------------------------------------------------------------------------------
    def build_disk(self):
        a = self.a
        self.disk = os.path.join(a.work_dir, "boottest-disk.img")
        disk.df(self.disk, "before the disk")
        self.tab = disk.create_disk(self.disk, userdata_mib=a.userdata_mib)
        disk.df(self.disk, "after the GPT layout")
        files = {}
        if a.rootfs:
            files["rootfs.img"] = a.rootfs
        if a.home:
            files["home.img"] = a.home
        disk.populate_userdata(self.disk, files, password="altura-qemu-test-1")
        disk.df(self.disk, "after populating userdata")
        self.hashes = disk.hash_partitions(self.disk)
        self.can_mount = disk.host_can_mount_f2fs()
        if self.can_mount:
            self.snapshot = disk.userdata_snapshot(self.disk)
        else:
            self.snapshot = None
            self.details["notes"].append("UNVERIFIED: this host cannot mount f2fs, so files outside /altura, "
                                         "boot-count and config/session cannot be read or written here")
        self.partuuid = self.tab["userdata"]["uuid"] or "00000000-0000-0000-0000-000000000000"

    def initrd(self):
        a = self.a
        if not a.modules:
            return a.initrd
        out = os.path.join(a.work_dir, "initrd-with-test-modules.cpio")
        with open(out, "wb") as o:
            for p in (a.initrd, a.modules):
                with open(p, "rb") as i:
                    shutil.copyfileobj(i, o)
        return out

    def host_checks(self, label, boot_count=True):
        hc = {}
        try:
            after = disk.hash_partitions(self.disk)
            changed = disk.compare_hashes(self.hashes, after)
            hc["protected_partitions_unchanged"] = not changed
            if changed:
                self.fail(f"{label}: protected partitions changed: {changed}")
            clean, out = disk.fsck_userdata(self.disk)
            hc["f2fs_fsck_clean"] = clean
            if not clean:
                self.fail(f"{label}: fsck.f2fs dry run not clean")
                hc["fsck_tail"] = out[-1500:]
            if not self.can_mount:
                self.fail(f"{label}: host cannot mount f2fs (userdata files not compared)")
                self.details["host_checks"][label] = hc
                return hc
            snap = disk.userdata_snapshot(self.disk)
            diff = sorted(k for k in set(self.snapshot) | set(snap) if self.snapshot.get(k) != snap.get(k))
            hc["userdata_outside_altura_unchanged"] = not diff
            if diff:
                self.fail(f"{label}: files outside /altura changed: {diff[:10]}")
            if boot_count:
                bc = (disk.read_store_file(self.disk, "state/boot-count") or "").strip()
                hc["boot_count"] = bc
                if bc != "0":
                    self.fail(f"{label}: state/boot-count is {bc!r}, want 0 after boot-ok")
        except (subprocess.CalledProcessError, OSError) as e:
            self.fail(f"{label}: host check error {e}")
            hc["error"] = str(e)
        self.details["host_checks"][label] = hc
        return hc

    # boots -----------------------------------------------------------------------------------------
    def common_wait_init(self, g, rec):
        a = self.a
        ok = g.wait(lambda m: "start" in m["init_first"], deadline("init_start", a.kvm, a.tcg_scale),
                    "initramfs start marker")
        rec["initramfs_markers"] = g.m["init"]
        if not ok:
            self.fail(f"{g.name}: no 'ALTURA-INIT start' marker")
            return False
        if a.stop_after == "initramfs":
            g.wait(lambda m: "switch_root" in m["init_first"] or any(k in m["init_first"] for k in INIT_FAIL_KEYS),
                   deadline("switch_root", a.kvm, a.tcg_scale), "switch_root")
            rec["initramfs_markers"] = g.m["init"]
            return False
        ok = g.wait(lambda m: "switch_root" in m["init_first"] or any(k in m["init_first"] for k in INIT_FAIL_KEYS),
                    deadline("switch_root", a.kvm, a.tcg_scale), "switch_root")
        rec["initramfs_markers"] = g.m["init"]
        bad = [k for k in INIT_FAIL_KEYS if k in g.m["init_first"]]
        if not ok or bad or "switch_root" not in g.m["init_first"]:
            self.fail(f"{g.name}: initramfs did not switch_root ({bad or 'timeout'})")
            return False
        return True

    def record_bt(self, g, rec):
        bt = g.m["bt"]
        rec["bt"] = dict(bt)
        rec["systemd_state"] = bt.get("systemd_ready", "")
        fu = bt.get("failed_units", "")
        rec["failed_units"] = [] if fu in ("", "none", "-") else [u for u in fu.split(",") if u]
        rec["cmdline_overlay"] = bt.get("cmdline_overlay", "")
        rec["ro_parts"] = bt.get("ro_parts", "")
        ok, bad = ro_parts_ok(rec["ro_parts"])
        rec["ro_parts_ok"] = ok
        if not ok:
            self.fail(f"{g.name}: partitions not read-only in the guest: {bad or 'no ro_parts marker'}")
        if not rec["cmdline_overlay"].startswith("ok"):
            self.fail(f"{g.name}: cmdline_overlay {rec['cmdline_overlay']!r}")
        for k in ("container_guard", "lxc_android", "compositor", "session", "selinux", "boot_env",
                  "root_source", "kernel", "os_release", "target", "boot_ok"):
            rec[k] = bt.get(k, "")

    def boot1(self):
        a = self.a
        rec = {"name": "altura-session"}
        g = Guest(a, "boot1-altura", a.kernel, guest_cmdline(self.partuuid, extra=[f"altura.bt_hold={a.hold}"]),
                  self.disk, initrd=self.initrd(), gpu=True)
        g.start()
        try:
            if not self.common_wait_init(g, rec):
                return rec
            sc = lambda key: deadline(key, a.kvm, a.tcg_scale)  # noqa: E731
            for key in ("systemd_ready", "shell_ready", "shell_alive"):
                if not g.wait(lambda m, k=key: k in m["bt"], sc(key), key):
                    self.record_bt(g, rec)
                    self.fail(f"boot1: no {key} marker")
                    return rec
            time.sleep(15 if a.kvm else 45)
            shot = os.path.join(a.out, "qemu-altura-phone.png")
            ok, why = screenshot_ok(g.screenshot(shot))
            rec["screenshot"] = {"file": os.path.basename(shot), "ok": ok, "why": why}
            if not ok:
                self.fail(f"boot1: screenshot {why}")
            g.wait(lambda m: "done" in m["bt"], sc("done"), "done")
            rec["clean_poweroff"] = g.wait_exit(sc("poweroff")) and g.proc.returncode == 0
            if not rec["clean_poweroff"]:
                self.fail("boot1: no clean poweroff (QEMU did not exit by itself)")
            self.record_bt(g, rec)
            if rec["systemd_state"] not in SYSTEMD_OK:
                self.fail(f"boot1: systemd state {rec['systemd_state']!r}")
            sr = g.m["bt"].get("shell_ready", "")
            rec["altura_shell_layout"] = "phone" if "layout=phone" in sr.split() else sr
            if rec["altura_shell_layout"] != "phone":
                self.fail(f"boot1: shell_ready {sr!r}")
            rec["shell_alive"] = g.m["bt"].get("shell_alive") == "yes"
            if not rec["shell_alive"]:
                self.fail("boot1: altura-shell not alive")
        finally:
            g.stop()
            rec["serial_log"] = os.path.basename(g.serial_path)
            rec["notes"] = g.notes
        return rec

    def boot2(self):
        a = self.a
        rec = {"name": "phosh-session", "phosh_session": "fail"}
        if not self.can_mount:
            self.fail("boot2: this host cannot mount f2fs to write config/session")
            return rec
        disk.set_store_file(self.disk, "config/session", "phosh\n")
        g = Guest(a, "boot2-phosh", a.kernel, guest_cmdline(self.partuuid, extra=[f"altura.bt_hold={a.hold}"]),
                  self.disk, initrd=self.initrd(), gpu=True)
        g.start()
        try:
            if not self.common_wait_init(g, rec):
                return rec
            sc = lambda key: deadline(key, a.kvm, a.tcg_scale)  # noqa: E731
            if not g.wait(lambda m: "session_alive" in m["bt"], sc("session_alive"), "session_alive"):
                self.record_bt(g, rec)
                rec["phosh_session"] = "fail"
                self.fail("boot2: no session_alive marker")
                return rec
            time.sleep(15 if a.kvm else 45)
            shot = os.path.join(a.out, "qemu-phosh.png")
            ok, why = screenshot_ok(g.screenshot(shot))
            rec["screenshot"] = {"file": os.path.basename(shot), "ok": ok, "why": why}
            g.wait(lambda m: "done" in m["bt"], sc("done"), "done")
            rec["clean_poweroff"] = g.wait_exit(sc("poweroff")) and g.proc.returncode == 0
            self.record_bt(g, rec)
            rec["phosh_session"] = "pass" if (g.m["bt"].get("session") == "phosh"
                                              and g.m["bt"].get("session_alive") == "yes" and ok
                                              and rec["clean_poweroff"]) else "fail"
            if rec["phosh_session"] != "pass":
                self.fail(f"boot2: phosh session failed (session={g.m['bt'].get('session')!r}, "
                          f"alive={g.m['bt'].get('session_alive')!r}, screenshot {why})")
        finally:
            g.stop()
            rec["serial_log"] = os.path.basename(g.serial_path)
            rec["notes"] = g.notes
            disk.set_store_file(self.disk, "config/session", None)
        return rec

    def boot3(self):
        """P3: the real rootfs on the 4.9 QEMU kernel (built-in initramfs, no external initrd)."""
        a = self.a
        rec = {"name": "p3-kernel49", "blocking": True}
        g = Guest(a, "boot3-kernel49", a.kernel49,
                  guest_cmdline(self.partuuid, kernel49=True, extra=["altura.bt_quick=1", f"altura.bt_hold={a.hold}"]),
                  self.disk, initrd=None, gpu=True)
        g.start()
        try:
            if not self.common_wait_init(g, rec):
                return rec
            rec["clean_poweroff"] = False
            if g.wait(lambda m: "target" in m["bt"], deadline("p3_target", a.kvm, a.tcg_scale), "P3 target"):
                if g.wait(lambda m: "done" in m["bt"], deadline("done", a.kvm, a.tcg_scale), "done"):
                    rec["clean_poweroff"] = (g.wait_exit(deadline("poweroff", a.kvm, a.tcg_scale))
                                             and g.proc.returncode == 0)
            bt = g.m["bt"]
            rec["bt"] = dict(bt)
            rec["systemd_state"] = bt.get("systemd_ready", "failed") or "failed"
            if rec["systemd_state"] not in SYSTEMD_OK:
                rec["systemd_state"] = "failed" if rec["systemd_state"] not in ("starting",) else rec["systemd_state"]
            rec["target"] = bt.get("target", "none")
            rec["failed_units"] = [u for u in bt.get("failed_units", "").split(",") if u and u != "none"]
            if rec["systemd_state"] not in SYSTEMD_OK or rec["target"] not in ("multi-user", "altura-safe"):
                self.fail(f"boot3 (P3): systemd {rec['systemd_state']!r}, target {rec['target']!r}")
            if not rec["clean_poweroff"]:
                self.fail("boot3 (P3): no clean poweroff")
        finally:
            g.stop()
            rec["serial_log"] = os.path.basename(g.serial_path)
            rec["notes"] = g.notes
        return rec

    # results --------------------------------------------------------------------------------------
    def results(self, b1, b2, b3):
        a = self.a
        sc = {}
        if a.initramfs_test_json and os.path.exists(a.initramfs_test_json):
            with open(a.initramfs_test_json) as fh:
                itj = json.load(fh)
            sc = normalise_scenarios(itj)
            itj_protected = itj.get("protected_partitions_unchanged", None) if isinstance(itj, dict) else None
        else:
            itj_protected = None
            self.details["notes"].append("no initramfs-test.json given: initramfs_scenarios empty")
        k49 = {}
        if a.kernel49_json and os.path.exists(a.kernel49_json):
            with open(a.kernel49_json) as fh:
                k49 = json.load(fh)
        hc = self.details["host_checks"]
        all_hc = list(hc.values())
        boot_protected = bool(all_hc) and all(h.get("protected_partitions_unchanged") for h in all_hc)
        compositor = b1.get("compositor", "")
        comp = compositor
        mm = re.search(r"backend=(\S+).*renderer=(\S+)", compositor)
        if mm:
            comp = f"{mm.group(1)}/{mm.group(2)}"
        kernel_rel = b1.get("kernel", "") or "?"
        lxc = b1.get("lxc_android", "")
        guard = b1.get("container_guard", "")
        res = {
            "format": 1,
            "initramfs_scenarios": sc,
            "protected_partitions_unchanged": boot_protected and itj_protected is not False,
            "kernel49_skip_initramfs": k49.get("kernel49_skip_initramfs", "fail"),
            "kernel49_cgroup_devices": k49.get("kernel49_cgroup_devices", "fail"),
            "boot": {
                "kernel": f"{kernel_rel} (Debian, QEMU only)",
                "systemd_state": b1.get("systemd_state", ""),
                "failed_units": b1.get("failed_units", []),
                "lxc_android": f"{lxc} (no real vendor){'; guard: ' + guard if guard else ''}",
                "compositor": comp,
                "altura_shell_layout": b1.get("altura_shell_layout", ""),
                "shell_alive": bool(b1.get("shell_alive")),
                "phosh_session": b2.get("phosh_session", "fail"),
                "screenshots": [r["screenshot"]["file"] for r in (b1, b2)
                                if r.get("screenshot", {}).get("ok")],
                "userdata_outside_altura_unchanged": bool(all_hc) and all(
                    h.get("userdata_outside_altura_unchanged") for h in all_hc),
                "f2fs_fsck_clean_after_shutdown": bool(all_hc) and all(h.get("f2fs_fsck_clean") for h in all_hc),
                "protected_partitions_unchanged": boot_protected,
                "protected_partitions_ro_in_guest": bool(b1.get("ro_parts_ok")) and bool(b2.get("ro_parts_ok")),
            },
            "boot49": {"systemd_state": b3.get("systemd_state", "failed"), "target": b3.get("target", "none"),
                       "blocking": True},
        }
        return res

    def execute(self):
        a = self.a
        self.build_disk()
        boots = set(a.boots.split(","))
        b1 = b2 = b3 = {}
        if "1" in boots:
            b1 = self.boot1()
            self.details["boots"]["1"] = b1
            if a.stop_after != "initramfs":
                self.host_checks("after boot 1")
        if "2" in boots and a.stop_after != "initramfs":
            b2 = self.boot2()
            self.details["boots"]["2"] = b2
            self.host_checks("after boot 2")
        if "3" in boots and a.stop_after != "initramfs":
            if not a.kernel49:
                self.fail("boot 3 (P3) needs --kernel49")
            else:
                b3 = self.boot3()
                self.details["boots"]["3"] = b3
                self.host_checks("after boot 3", boot_count=False)
        res = self.results(b1, b2, b3)
        if a.stop_after == "initramfs":
            seen = [k for k, _ in b1.get("initramfs_markers", [])]
            self.details["stop_after"] = "initramfs"
            self.details["initramfs_markers_seen"] = seen
            if "start" not in seen:
                self.fail("initramfs start marker not seen")
        else:
            problems = results_problems(res)
            for p in problems:
                if p not in self.failures:
                    self.failures.append(p)
        self.details["failures"] = self.failures
        self.details["result"] = "fail" if self.failures else "pass"
        self.details["accel"] = "kvm" if a.kvm else "tcg"
        if a.stop_after != "initramfs":   # a partial run writes no qemu-results.json
            with open(os.path.join(a.out, "qemu-results.json"), "w") as fh:
                json.dump(res, fh, indent=1)
        with open(os.path.join(a.out, "qemu-details.json"), "w") as fh:
            json.dump(self.details, fh, indent=1, default=str)
        log(f"result: {self.details['result']} ({len(self.failures)} failures)")
        for x in self.failures:
            log("  - " + x)
        return 0 if not self.failures else 1


def results_problems(res):
    """Everything in a qemu-results.json (4.8) that is not a pass. Empty list = all passed.
    release_assets.py uses the same function."""
    p = []
    if res.get("format") != 1:
        p.append("qemu-results format is not 1")
    if not scenarios_all_pass(res.get("initramfs_scenarios") or {}):
        p.append("initramfs scenarios S1-S14 did not all pass")
    if res.get("protected_partitions_unchanged") is not True:
        p.append("protected partitions changed (or not checked)")
    for k in ("kernel49_skip_initramfs", "kernel49_cgroup_devices"):
        if res.get(k) != "pass":
            p.append(f"{k} is {res.get(k)!r}")
    b = res.get("boot") or {}
    if b.get("systemd_state") not in SYSTEMD_OK:
        p.append(f"boot: systemd state {b.get('systemd_state')!r}")
    if b.get("altura_shell_layout") != "phone":
        p.append("boot: altura shell not in phone layout")
    if b.get("shell_alive") is not True:
        p.append("boot: altura shell not alive")
    if b.get("phosh_session") != "pass":
        p.append("boot: phosh session did not pass")
    for k in ("userdata_outside_altura_unchanged", "f2fs_fsck_clean_after_shutdown",
              "protected_partitions_unchanged", "protected_partitions_ro_in_guest"):
        if b.get(k) is not True:
            p.append(f"boot: {k} is not true")
    if sorted(b.get("screenshots") or []) != ["qemu-altura-phone.png", "qemu-phosh.png"]:
        p.append("boot: screenshots missing")
    b49 = res.get("boot49") or {}
    if b49.get("systemd_state") not in SYSTEMD_OK or b49.get("target") not in ("multi-user", "altura-safe"):
        p.append(f"boot49 (P3): systemd {b49.get('systemd_state')!r} target {b49.get('target')!r}")
    return p


def cmd_run(a):
    os.makedirs(a.out, exist_ok=True)
    a.out = os.path.abspath(a.out)
    a.kvm = a.accel == "kvm" or (a.accel == "auto" and kvm_usable())
    a.work_dir = tempfile.mkdtemp(prefix="y9-boottest-", dir=a.work)
    if a.hold is None:
        # the screenshot is taken at shell_alive, long before "done" (the reporter waits for boot-ok)
        a.hold = 15
    log(f"accel {'kvm' if a.kvm else 'tcg'}, tcg-scale {a.tcg_scale}, work {a.work_dir}")
    try:
        return BootTest(a).execute()
    finally:
        if not a.keep:
            shutil.rmtree(a.work_dir, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--out", required=True)
        p.add_argument("--qemu", default="qemu-system-aarch64")
        p.add_argument("--accel", choices=("auto", "kvm", "tcg"), default="auto")
        p.add_argument("--tcg-scale", type=float, default=4.0)
        p.add_argument("--memory", default="3G")
        p.add_argument("--smp", type=int, default=4)
        p.add_argument("--work", default=None, help="directory for the temporary disk (sparse)")

    r = sub.add_parser("run")
    common(r)
    r.add_argument("--kernel", required=True, help="Debian 6.12 arm64 vmlinuz (test only)")
    r.add_argument("--initrd", required=True, help="AlturaOS-Mobile-Y9-1.0-initramfs.cpio")
    r.add_argument("--modules", default=None, help="tests-modules.cpio (test only)")
    r.add_argument("--rootfs", default=None)
    r.add_argument("--home", default=None)
    r.add_argument("--kernel49", default=None, help="Image-4.9-qemu (P3)")
    r.add_argument("--initramfs-test-json", default=None)
    r.add_argument("--kernel49-json", default=None)
    r.add_argument("--boots", default="1,2,3")
    r.add_argument("--stop-after", choices=("initramfs", "all"), default="all")
    r.add_argument("--userdata-mib", type=int, default=10240)
    r.add_argument("--hold", type=int, default=None, help="seconds the guest waits after 'done'")
    r.add_argument("--keep", action="store_true")

    q = sub.add_parser("qemu49")
    common(q)
    q.add_argument("--image", required=True)
    q.add_argument("--image-noinit", required=True)
    q.add_argument("--busybox", required=True, help="static arm64 busybox (e.g. from the initramfs cpio)")
    q.add_argument("--lxc-conf", default=None)

    s = sub.add_parser("strip-init")
    s.add_argument("src")
    s.add_argument("dst")
    mc = sub.add_parser("mini-cpio")
    mc.add_argument("--busybox", required=True)
    mc.add_argument("--out", required=True)
    eb = sub.add_parser("extract-busybox")
    eb.add_argument("cpio")
    eb.add_argument("out")

    a = ap.parse_args(argv)
    if a.cmd == "run":
        return cmd_run(a)
    if a.cmd == "qemu49":
        return cmd_qemu49(a)
    if a.cmd == "strip-init":
        strip_init(a.src, a.dst)
        return 0
    if a.cmd == "mini-cpio":
        mini_cpio(a.busybox, a.out)
        return 0
    if a.cmd == "extract-busybox":
        extract_busybox(a.cpio, a.out)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())

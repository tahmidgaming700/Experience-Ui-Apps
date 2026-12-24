#!/usr/bin/env python3
"""Altura OS automated install test: install the real ISO onto a blank virtual disk in QEMU, then
boot the installed disk alone and check the boot menu and the installed system.

    installtest.py --iso AlturaOS-1.1-x86_64.iso --out <dir> [--runs uefi,bios] [--accel auto]
    installtest.py --boot-disk disk.img --firmware bios --out <dir>   (only the second half)

For each run (uefi = OVMF, bios = SeaBIOS):
 1. install: QEMU boots the ISO's /live/vmlinuz + /live/initrd.img directly (-kernel/-initrd)
    with the "Live" boot entry's arguments plus "altura.autoinstall=1 console=ttyS0,115200
    systemd.unit=multi-user.target". The ISO stays attached as a CD (live-boot finds its system
    image there) and a blank qcow2 disk (40 GB) is the only big disk. altura-autoinstall.service
    in the image erases that disk with a fixed test plan (user "tester", password "altura-test",
    host name "altura-test", automatic login), writes "ALTURA-INSTALL <step> <fraction>" lines to
    the serial port, the facts of the installed /boot/grub/grub.cfg ("ALTURA-INSTALL grub ...")
    and "ALTURA-INSTALL done ok" (or "ALTURA-INSTALL error <message>"), then powers off.
    --payload DIR injects an installer package tree (altura/installer of the repo) through a
    small extra disk, for ISOs built before the automated install existed (Altura OS 1.0).
 2. boot: QEMU boots the installed disk alone (UEFI: same NVRAM file as the install, so the boot
    entry the installer wrote is used). No keys are sent. A screenshot is taken every 0.5 s
    from the start until the kernel prints to the serial port; the boot menu must be visible for
    several seconds (frames that are neither black nor changing, with a countdown) and must show
    the Altura GRUB theme (the screen's edges match the theme's background picture, so the boot
    splash cannot pass for the menu) - it is saved as <run>-grub-menu.png. In test mode the
    installer adds altura.boottest=1 to the installed system's kernel command line, so
    altura-boottest.service reports "ALTURA-BT ..." lines; the run waits for "systemd_ready",
    checks the system booted from the disk (no boot=live) and that the desktop shell started
    (automatic login) and reports the ISO's version.
 3. UEFI only, not for -dual runs (skip with --no-fallback-boot): the installed disk is booted
    once more with a fresh copy of OVMF's variables, so there is no boot entry and the firmware
    must start EFI/BOOT/BOOTX64.EFI (as on firmware that drops or ignores boot entries); systemd
    must start.

Writes <out>/install-test.json, <out>/install-test.md, screenshots and serial logs. Exit status 0
only if every run passed. KVM when /dev/kvm is usable, else TCG (slow: allow 30-60 minutes).
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from boottest import (OVMF_CODE, OVMF_VARS, QMP, TCG_CPU, border_diff,  # noqa: E402
                      first_existing, kvm_usable, png_small, png_stats)

# Graphics card. BIOS runs use QEMU's standard VGA: GRUB for BIOS (grub-pc 2.12) froze right after
# the boot menu's countdown with virtio-vga (no disk reads, no key input; seen 2026-12-24 under
# TCG), while the same installed disk booted at once with "-vga std" - a virtual-hardware
# combination real PCs do not have. UEFI runs keep virtio-vga (OVMF's GOP driver).
VGA = {"uefi": ["-vga", "none", "-device", "virtio-vga"], "bios": ["-vga", "std"]}
INSTALL_RE = re.compile(r"ALTURA-INSTALL (\S+)(?: (.*))?$")
BT_RE = re.compile(r"ALTURA-BT (\S+)(?: (.*))?$")
TEST_ARGS = "altura.autoinstall=1 console=ttyS0,115200 console=tty0 systemd.unit=multi-user.target"
PAYLOAD_LABEL = "ALTPAYLOAD"
PAYLOAD_MOUNT = "/run/altura-payload"
# a frame is "black" if its mean brightness is below this and nearly all pixels are near-black
BLACK_MEAN = 8
MENU_MIN_SECONDS = 2.0     # the menu must be on screen (stable, not black) at least this long
MENU_MIN_DISTINCT = 3      # countdown "5 s", "4 s", "3 s" ... => several different images
STABLE_DIFF = 6.0          # mean abs. difference (0-255) between frames of the same screen
# The boot menu must show the Altura GRUB theme: the outer border of a 64x36 thumbnail of the
# screen (border_diff) is compared with the theme's background picture, which GRUB stretches to
# the screen. Measured on real QEMU screenshots of 1.1 (2026-12-24): GRUB menu 1.1 (1280x800),
# 1.4 (1024x768) and 5.7 (800x600); GRUB's "Booting ..." screen 8.0; the glass boot splash
# 21-23; the desktop 22-23. Without this check the splash (lit, the same thumbnail every shot,
# a different picture every shot because of its progress bar) passed for a boot menu.
THEME_BORDER_DIFF = 12.0
THEME_BACKGROUND = "/boot/grub/themes/altura/background.png"   # on the ISO (make_grub_theme.py)
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def log(msg):
    print(f"[installtest {datetime.datetime.now(datetime.timezone.utc):%H:%M:%S}] {msg}", flush=True)


# ---- pure helpers (unit-tested in tests/altura/test_installer_backend.py) ----------------------
def live_entry_args(grub_cfg: str) -> str:
    """Kernel arguments of the ISO's default "Live" entry (the first 'linux /live/vmlinuz ...'
    line of a menuentry whose title contains '(Live)'), without the kernel path."""
    blocks = re.split(r"^\s*menuentry\s+", grub_cfg, flags=re.M)
    for b in blocks[1:]:
        title = b.split("\n", 1)[0]
        if "(Live)" in title:
            m = re.search(r"^\s*linux\s+/live/vmlinuz\s+(.*)$", b, re.M)
            if m:
                return m.group(1).strip()
    m = re.search(r"^\s*linux\s+/live/vmlinuz\s+(.*)$", grub_cfg, re.M)
    if not m:
        raise ValueError("no 'linux /live/vmlinuz' line in the ISO's grub.cfg")
    return m.group(1).strip()


def parse_install_lines(text: str) -> dict:
    """Serial log -> {"steps": [(step, fraction)], "done": bool, "error": str|None,
    "grub": {...}, "grub_entries": [...], "grubcfg": [...], "firmware", "disk", "finished"}."""
    res = {"steps": [], "done": False, "error": None, "grub": {}, "grub_entries": [],
           "grubcfg": [], "firmware": None, "disk": None, "finished": None, "started": False}
    for raw in text.splitlines():
        line = raw.strip("\r\x00 ")
        i = line.find("ALTURA-INSTALL ")
        if i < 0:
            continue
        m = INSTALL_RE.match(line[i:])
        if not m:
            continue
        key, val = m.group(1), (m.group(2) or "").strip()
        if key == "start":
            res["started"] = True
        elif key == "done":
            res["done"] = val == "ok"
        elif key == "error":
            res["error"] = res["error"] or val or "unknown error"
        elif key == "grub":
            res["grub"] = dict(kv.split("=", 1) for kv in val.split() if "=" in kv)
        elif key == "grub_entry":
            res["grub_entries"].append(val)
        elif key == "grubcfg":
            res["grubcfg"].append(val)
        elif key == "disk":
            parts = val.split()
            res["disk"] = parts[0] if parts else None
            if len(parts) >= 3 and parts[1] == "mode":
                res["mode"] = parts[2]
        elif key in ("firmware", "finished"):
            res[key] = val
        elif key in ("partition", "format", "copy", "configure", "bootloader", "cleanup"):
            try:
                res["steps"].append((key, float(val)))
            except ValueError:
                pass
    return res


def parse_bt_lines(text: str) -> dict:
    out = {}
    for raw in text.splitlines():
        line = raw.strip("\r\x00 ")
        i = line.find("ALTURA-BT ")
        if i < 0:
            continue
        m = BT_RE.match(line[i:])
        if m and m.group(1) not in out:
            out[m.group(1)] = (m.group(2) or "").strip()
    return out


def frame_diff(a: bytes, b: bytes) -> float:
    return sum(abs(x - y) for x, y in zip(a, b)) / max(1, len(a))


def menu_window(frames: list[dict], reference: bytes | None = None) -> dict:
    """frames: [{"t": seconds, "mean": brightness, "small": 64x36 RGB bytes|None}, ...] taken
    every ~0.5 s before the kernel started ("digest": hash of the full image, optional).
    reference: 64x36 RGB bytes of the GRUB theme's background (png_small), or None.

    Splits the frames into runs of consecutive non-black frames that look alike (same screen) and
    picks the boot menu: the run with the most different images (its countdown text changes every
    second), the longest one on a tie. A plain "Loading Linux ..." screen is long but does not
    change. With a reference, only runs whose screens show the theme's background around the
    edges (median border_diff <= THEME_BORDER_DIFF) can be the menu, so the boot splash (lit,
    changing picture) never counts. Returns {"seconds", "start", "end", "best": index of a frame
    ~2 s into the run or None, "distinct": number of different images in the run, "runs":
    [[start, end, seconds, distinct, theme_diff|None], ...]}; with a reference also
    "theme_checked": True and "theme_diff" of the chosen run (None if no run showed the theme)."""
    runs = []
    run_start = None
    for i, f in enumerate(frames):
        lit = f["mean"] >= BLACK_MEAN
        same = (run_start is not None and lit and f.get("small") is not None
                and frames[i - 1].get("small") is not None
                and frame_diff(f["small"], frames[i - 1]["small"]) <= STABLE_DIFF)
        if run_start is not None and not same:
            runs.append((run_start, i - 1))
            run_start = None
        if lit and run_start is None:
            run_start = i
    if run_start is not None:
        runs.append((run_start, len(frames) - 1))
    best = {"seconds": 0.0, "start": None, "end": None, "best": None, "distinct": 0, "runs": []}
    if reference is not None:
        best.update({"theme_checked": True, "theme_diff": None})
    key_best = None
    for a, b in runs:
        secs = round(frames[b]["t"] - frames[a]["t"], 1)
        distinct = len({fr.get("digest") for fr in frames[a:b + 1]} - {None})
        theme = None
        if reference is not None:
            diffs = sorted(border_diff(fr["small"], reference) for fr in frames[a:b + 1]
                           if fr.get("small") is not None and len(fr["small"]) == len(reference))
            theme = round(diffs[len(diffs) // 2], 1) if diffs else None
        best["runs"].append([a, b, secs, distinct, theme])
        if reference is not None and (theme is None or theme > THEME_BORDER_DIFF):
            continue
        key = (distinct, secs)
        if key_best is None or key > key_best:
            key_best = key
            best.update({"seconds": secs, "start": a, "end": b, "best": a + min(b - a, 4),
                         "distinct": distinct})
            if reference is not None:
                best["theme_diff"] = theme
    return best


def theme_reference(iso: str | None, tmp: str) -> bytes | None:
    """64x36 thumbnail of the Altura GRUB theme's background: from the ISO when given (the
    installed system's theme comes from the same generator, make_grub_theme.py), else generated
    from this repository. None if neither works (no Pillow, no xorriso)."""
    path = os.path.join(tmp, "theme-background.png")
    if iso:
        try:
            subprocess.run(["osirrox", "-indev", iso, "-extract", THEME_BACKGROUND, path], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.CalledProcessError):
            pass
    if not os.path.exists(path):
        try:
            import make_grub_theme  # noqa: WPS433 (same directory; needs Pillow)
            make_grub_theme.background(REPO).save(path)
        except Exception as e:  # noqa: BLE001 - any failure means "no reference"
            log(f"no GRUB theme reference: {e}")
            return None
    return png_small(path)


def version_from_iso(iso: str | None) -> str | None:
    """'1.1' from '.../AlturaOS-1.1-x86_64.iso'; None if the name does not say."""
    m = re.search(r"AlturaOS-(\d+(?:\.\d+)+)-", os.path.basename(iso or ""))
    return m.group(1) if m else None


def verdict(install: dict, menu: dict, bt: dict, firmware: str, version: str | None = None,
            fallback: dict | None = None) -> list[dict]:
    """List of checks {"name", "ok", "detail", "required"}. menu: menu_window() (+ run_boot's
    keys); when it has "theme_checked" the menu screen must show the Altura theme. version: the
    shell must report it ("shell_ready <version>"). fallback: parse_bt_lines() of the UEFI boot
    with fresh firmware variables (EFI/BOOT/BOOTX64.EFI), when that boot ran."""
    checks = []

    def add(name, ok, detail, required=True):
        checks.append({"name": name, "ok": bool(ok), "detail": detail, "required": required})

    add("install finished", install.get("done") and not install.get("error"),
        install.get("error") or ("done ok" if install.get("done") else "no 'done ok' line"))
    g = install.get("grub", {})
    add("grub.cfg timeout=5", g.get("timeout") == "5", f"timeout={g.get('timeout')}")
    add("grub.cfg timeout_style=menu", g.get("style") == "menu", f"style={g.get('style')}")
    add("grub.cfg uses the Altura theme", g.get("theme") == "yes", f"theme={g.get('theme')}")
    if "theme_checked" in menu:
        td = menu.get("theme_diff")
        add("boot menu screen shows the Altura theme (screenshots)",
            menu.get("theme_checked") and td is not None and td <= THEME_BORDER_DIFF,
            f"edge difference to the theme background {td} (limit {THEME_BORDER_DIFF})"
            if menu.get("theme_checked") else "no theme reference picture (Pillow/xorriso missing?)")
    add("boot menu visible >= 2 s (screenshots)", menu.get("seconds", 0) >= MENU_MIN_SECONDS,
        f"{menu.get('seconds', 0)} s of a stable, non-black screen before the kernel started")
    add("boot menu countdown runs (screenshots)", menu.get("distinct", 0) >= MENU_MIN_DISTINCT,
        f"{menu.get('distinct', 0)} different images of the menu screen")
    cmd = bt.get("cmdline", "")
    add("installed system booted (systemd)", bt.get("systemd_ready") in ("running", "degraded"),
        f"systemd_ready={bt.get('systemd_ready')}")
    add("booted from disk, not live", bool(cmd) and "boot=live" not in cmd, f"cmdline={cmd[:120]}")
    add("no failed units", bt.get("failed_units") in ("", "-", "0", "none", None),
        f"failed_units={bt.get('failed_units')}", required=False)
    shell = bt.get("shell_ready")
    add("desktop shell started (automatic login)",
        bool(shell) and shell != "timeout" and (version is None or shell == version),
        f"shell_ready={shell}" + (f" (expected {version})" if version else ""))
    if fallback is not None:
        fcmd = fallback.get("cmdline", "")
        add("UEFI fallback path EFI/BOOT/BOOTX64.EFI boots (fresh firmware variables)",
            fallback.get("systemd_ready") in ("running", "degraded") and bool(fcmd)
            and "boot=live" not in fcmd,
            f"systemd_ready={fallback.get('systemd_ready')} cmdline={fcmd[:80]}")
    return checks


# ---- QEMU runs ------------------------------------------------------------------------------------
def extract_from_iso(iso, tmp):
    for f in ("/live/vmlinuz", "/live/initrd.img", "/boot/grub/grub.cfg"):
        dst = os.path.join(tmp, os.path.basename(f))
        subprocess.run(["osirrox", "-indev", iso, "-extract", f, dst], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.chmod(dst, 0o644)
    with open(os.path.join(tmp, "grub.cfg"), encoding="utf-8") as f:
        return (os.path.join(tmp, "vmlinuz"), os.path.join(tmp, "initrd.img"),
                live_entry_args(f.read()))


PAYLOAD_SCRIPT = f"""#!/bin/sh
# injected by installtest.py --payload: run the automated install from this disk (only on ISOs
# that do not ship altura-autoinstall.service themselves)
if [ -e /usr/lib/systemd/system/altura-autoinstall.service ]; then exit 0; fi
exec python3 -I {PAYLOAD_MOUNT}/autoinstall.py
"""
PAYLOAD_PY = f"""import sys
sys.path.insert(0, "{PAYLOAD_MOUNT}/src")
from altura_installer.cli import autoinstall_main
sys.exit(autoinstall_main(["--from-cmdline", "--serial", "/dev/ttyS0"]))
"""


def make_payload(src_dir, tmp):
    """Small ext4 image (label ALTPAYLOAD) holding the installer package; no root needed."""
    root = os.path.join(tmp, "payload")
    shutil.copytree(os.path.join(src_dir, "src"), os.path.join(root, "src"),
                    ignore=shutil.ignore_patterns("__pycache__", "ui"))
    with open(os.path.join(root, "run-autoinstall"), "w", encoding="utf-8") as f:
        f.write(PAYLOAD_SCRIPT)
    os.chmod(os.path.join(root, "run-autoinstall"), 0o755)
    with open(os.path.join(root, "autoinstall.py"), "w", encoding="utf-8") as f:
        f.write(PAYLOAD_PY)
    img = os.path.join(tmp, "payload.img")
    subprocess.run(["truncate", "-s", "64M", img], check=True)
    subprocess.run(["mkfs.ext4", "-q", "-F", "-L", PAYLOAD_LABEL, "-d", root, img], check=True)
    return img


# "-dual" runs: the blank disk first gets a layout like a PC that came with Windows (EFI system
# partition with a boot file at the removable-media path, reserved partition, a big data
# partition, a recovery partition) and 34 GiB left free; the test install uses mode free_space.
DUAL_SIZE = "64G"
DUAL_LAYOUT = """label: gpt
start=1MiB, size=100MiB, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="EFI system partition"
size=16MiB, type=E3C9E316-0B5C-4DB8-817D-F92DF00215AE, name="reserved"
size=28GiB, type=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7, name="Basic data partition"
size=600MiB, type=DE94BBA4-06D1-4D40-A16A-BFD50179D6AC, name="Recovery"
"""
DUAL_MARKER = b"existing boot file of the other system - must not be replaced\n"


def make_dual_disk(tmp, qcow):
    """Raw image with the layout above (ESP formatted FAT32 with EFI/BOOT/BOOTX64.EFI = marker),
    converted to qcow2. No root needed (sfdisk on a file, mkfs.vfat --offset, mtools)."""
    raw = os.path.join(tmp, "dual.raw")
    subprocess.run(["truncate", "-s", DUAL_SIZE, raw], check=True)
    subprocess.run(["sfdisk", "-q", raw], input=DUAL_LAYOUT, text=True, check=True)
    off = 1024 * 1024
    # one sector per cluster, as on such PCs: with fewer than 65525 clusters the firmware's FAT
    # driver (OVMF) does not read a FAT32 file system at all (Linux and mtools still do)
    subprocess.run(["mkfs.vfat", "-F", "32", "-s", "1", "-n", "SYSTEM", "--offset", str(off // 512), raw,
                    str(100 * 1024)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    marker = os.path.join(tmp, "BOOTX64.EFI")
    with open(marker, "wb") as f:
        f.write(DUAL_MARKER)
    img = f"{raw}@@{off}"
    subprocess.run(["mmd", "-i", img, "::/EFI", "::/EFI/BOOT"], check=True)
    subprocess.run(["mcopy", "-i", img, marker, "::/EFI/BOOT/BOOTX64.EFI"], check=True)
    table = json.loads(subprocess.run(["sfdisk", "--json", raw], stdout=subprocess.PIPE,
                                      text=True, check=True).stdout)["partitiontable"]["partitions"]
    subprocess.run(["qemu-img", "convert", "-O", "qcow2", raw, qcow], check=True)
    os.unlink(raw)
    return [(p["start"], p["size"], p["type"]) for p in table]


def check_dual_disk(tmp, qcow, before):
    """After the install: the four original partitions are unchanged, the original
    BOOTX64.EFI is still there, and new partitions were added. Returns (ok, detail)."""
    raw = os.path.join(tmp, "after.raw")
    try:
        # only the start of the disk (partition table, the old ESP) is needed: copy 256 MiB and
        # extend the file sparsely to the disk size (the backup GPT at the end is not read)
        subprocess.run(["qemu-img", "dd", "-f", "qcow2", "-O", "raw", "bs=1M", "count=256",
                        f"if={qcow}", f"of={raw}"], check=True)
        subprocess.run(["truncate", "-s", DUAL_SIZE, raw], check=True)
        parts = json.loads(subprocess.run(["sfdisk", "--json", raw], stdout=subprocess.PIPE,
                                          stderr=subprocess.DEVNULL, text=True,
                                          check=True).stdout)["partitiontable"]["partitions"]
        now = [(p["start"], p["size"], p["type"]) for p in parts]
        boot = subprocess.run(["mtype", "-i", f"{raw}@@{1024 * 1024}", "::/EFI/BOOT/BOOTX64.EFI"],
                              stdout=subprocess.PIPE, check=False).stdout
        altura = subprocess.run(["mdir", "-b", "-i", f"{raw}@@{1024 * 1024}", "::/EFI/altura"],
                                stdout=subprocess.PIPE, text=True, check=False).stdout
    finally:
        if os.path.exists(raw):
            os.unlink(raw)
    same = now[:len(before)] == before
    added = len(now) - len(before)
    ok = same and added >= 1 and boot == DUAL_MARKER
    return ok, (f"original partitions unchanged: {same}; new partitions: {added}; "
                f"original BOOTX64.EFI kept: {boot == DUAL_MARKER}; EFI/altura: "
                f"{'grubx64.efi' in altura.lower()}")


class VM:
    def __init__(self, a, name, firmware, tmp, vars_file=None):
        self.a, self.name, self.firmware, self.tmp = a, name, firmware, tmp
        self.serial = os.path.join(a.out, f"{name}-serial.log")
        self.vars_file = vars_file
        self.proc = self.qmp = None
        self.t0 = 0.0
        # unix socket paths are limited to ~107 bytes: keep the QMP socket in a short directory
        self.sockdir = tempfile.mkdtemp(prefix="ait-")
        self.qmp_path = os.path.join(self.sockdir, "qmp.sock")

    def base_cmd(self):
        a = self.a
        accel = "kvm" if a.kvm else "tcg"
        cmd = [a.qemu, "-name", f"altura-installtest-{self.name}",
               "-machine", f"q35,accel={accel}", "-cpu", "host" if a.kvm else TCG_CPU,
               "-smp", str(a.smp), "-m", str(a.memory),
               "-smbios", "type=1,manufacturer=Example Maker,product=Example Laptop 15",
               *VGA[self.firmware], "-display", "none",
               "-chardev", f"file,id=ser0,path={self.serial}", "-serial", "chardev:ser0",
               "-qmp", f"unix:{self.qmp_path},server=on,wait=off",
               "-netdev", "user,id=n0,restrict=on", "-device", "virtio-net-pci,netdev=n0",
               "-rtc", "base=utc", "-no-reboot"]
        if self.firmware == "uefi":
            cmd += ["-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={a.ovmf_code}",
                    "-drive", f"if=pflash,format=raw,unit=1,file={self.vars_file}"]
        return cmd

    def start(self, extra):
        open(self.serial, "w").close()
        cmd = self.base_cmd() + extra
        log(f"{self.name}: {' '.join(cmd)}")
        self.qlog = open(os.path.join(self.tmp, f"{self.name}-qemu.log"), "w")
        self.proc = subprocess.Popen(cmd, stdout=self.qlog, stderr=subprocess.STDOUT)
        self.t0 = time.time()
        try:
            self.qmp = QMP(self.qmp_path)
        except OSError:
            self.stop()
            raise

    def elapsed(self):
        return time.time() - self.t0

    def serial_text(self):
        try:
            with open(self.serial, "rb") as f:
                return f.read().decode("utf-8", "replace")
        except OSError:
            return ""

    def screenshot(self, path):
        try:
            r = self.qmp.cmd("screendump", filename=path, format="png")
        except (OSError, ConnectionError, ValueError):
            return False
        return "error" not in r

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def qemu_log_tail(self, n=400):
        try:
            with open(os.path.join(self.tmp, f"{self.name}-qemu.log"), encoding="utf-8", errors="replace") as f:
                return " ".join(f.read().split())[-n:]
        except OSError:
            return ""

    def stop(self):
        if self.qmp:
            try:
                self.qmp.cmd("quit")
            except (OSError, ConnectionError, ValueError):
                pass
            self.qmp.close()
            self.qmp = None
        if self.proc:
            try:
                self.proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        if getattr(self, "qlog", None):
            self.qlog.close()
            if os.path.getsize(self.qlog.name):
                shutil.copy(self.qlog.name, os.path.join(self.a.out, f"{self.name}-qemu.log"))
        shutil.rmtree(self.sockdir, ignore_errors=True)


def run_install(a, name, firmware, disk, vars_file, tmp, notes, extra_args=""):
    kernel, initrd, live_args = extract_from_iso(a.iso, tmp)
    append = f"{live_args} {TEST_ARGS}{' ' + extra_args if extra_args else ''}"
    extra = ["-kernel", kernel, "-initrd", initrd,
             "-drive", f"if=none,id=cd,format=raw,readonly=on,media=cdrom,file={a.iso}",
             "-device", "ide-cd,drive=cd",
             "-drive", f"if=virtio,format=qcow2,file={disk}"]
    if a.payload:
        img = make_payload(a.payload, tmp)
        extra += ["-drive", f"if=virtio,format=raw,file={img}"]
        # systemd-run-generator turns systemd.run= into kernel-command-line.service; the image's
        # default target does not pull it in, so systemd.wants= adds it to the boot transaction
        append += (f" systemd.mount-extra=LABEL={PAYLOAD_LABEL}:{PAYLOAD_MOUNT}:ext4:ro"
                   f" systemd.run={PAYLOAD_MOUNT}/run-autoinstall"
                   " systemd.wants=kernel-command-line.service")
    extra += ["-append", append]
    vm = VM(a, f"{name}-install", firmware, tmp, vars_file)
    vm.start(extra)
    deadline = a.install_timeout * (1 if a.kvm else a.tcg_scale)
    last_step = None
    exited = None
    try:
        while vm.alive() and vm.elapsed() < deadline:
            time.sleep(5)
            res = parse_install_lines(vm.serial_text())
            if res["steps"] and res["steps"][-1] != last_step:
                last_step = res["steps"][-1]
                log(f"{name}: +{vm.elapsed():.0f}s install {last_step[0]} {last_step[1]:.2f}")
            if res["finished"] and vm.elapsed() > 0:
                # the guest powers off by itself; give it a moment
                for _ in range(60):
                    if not vm.alive():
                        break
                    time.sleep(1)
                break
        if vm.alive() and vm.elapsed() >= deadline:
            notes.append(f"install: timed out after {deadline} s")
            vm.screenshot(os.path.join(a.out, f"{name}-install-timeout.png"))
        exited = None if vm.alive() else vm.proc.returncode
    finally:
        vm.stop()
    res = parse_install_lines(vm.serial_text())
    if exited is not None and not res["finished"]:
        notes.append(f"install: QEMU exited during the install (status {exited}) "
                     f"after {round(vm.elapsed())} s: {vm.qemu_log_tail() or 'no QEMU messages'}")
    res["seconds"] = round(vm.elapsed())
    return res


def run_fallback_boot(a, name, disk, tmp, notes, disk_format="qcow2"):
    """UEFI only: boot the installed disk with a fresh copy of OVMF's variables (no boot entry
    for Altura OS), as on firmware that dropped or ignores the entry grub-install wrote, so the
    firmware has to start EFI/BOOT/BOOTX64.EFI. Waits for systemd_ready (the check), then for the
    desktop before <run>-fallback-boot.png is taken. Returns the ALTURA-BT markers."""
    fresh = os.path.join(tmp, "OVMF_VARS-fresh.fd")
    shutil.copy(a.ovmf_vars, fresh)
    vm = VM(a, f"{name}-fallback", "uefi", tmp, fresh)
    vm.start(["-drive", f"if=virtio,format={disk_format},file={disk},snapshot=on"])
    bt = {}
    try:
        deadline = a.boot_timeout * (1 if a.kvm else a.tcg_scale)
        while vm.alive() and vm.elapsed() < deadline:
            bt = parse_bt_lines(vm.serial_text())
            if "systemd_ready" in bt:
                break
            time.sleep(5)
        if "systemd_ready" in bt:
            # only for the screenshot (evidence, not a check): wait for the desktop to draw
            shell_deadline = vm.elapsed() + a.shell_timeout * (1 if a.kvm else a.tcg_scale)
            while vm.alive() and vm.elapsed() < shell_deadline and "shell_ready" not in bt:
                time.sleep(5)
                bt = parse_bt_lines(vm.serial_text())
            time.sleep(10 if a.kvm else 40)
        vm.screenshot(os.path.join(a.out, f"{name}-fallback-boot.png"))
        if "systemd_ready" not in bt:
            notes.append(f"fallback boot: no systemd_ready marker after {round(vm.elapsed())} s")
    finally:
        vm.stop()
    bt["boot_seconds"] = str(round(vm.elapsed()))
    return bt


def run_boot(a, name, firmware, disk, vars_file, tmp, notes, disk_format="qcow2", reference=None):
    vm = VM(a, f"{name}-boot", firmware, tmp, vars_file)
    vm.start(["-drive", f"if=virtio,format={disk_format},file={disk},snapshot=on"])
    frames = []
    fdir = os.path.join(tmp, f"{name}-frames")
    os.makedirs(fdir, exist_ok=True)
    window = a.menu_window * (1 if a.kvm else a.tcg_scale_menu)
    kernel_seen = None
    bt = {}
    try:
        # 1. the boot menu: a frame every 0.5 s until the kernel talks on the serial port
        while vm.alive() and vm.elapsed() < window:
            t = vm.elapsed()
            p = os.path.join(fdir, f"{len(frames):04d}.png")
            if vm.screenshot(p):
                st = png_stats(p)
                with open(p, "rb") as fh:
                    digest = hashlib.sha1(fh.read()).hexdigest()
                frames.append({"t": round(t, 2), "path": p, "mean": st[0] if st else 0,
                               "small": png_small(p), "digest": digest})
            text = vm.serial_text()
            if kernel_seen is None and re.search(r"Linux version|ALTURA-BT |systemd\[1\]|Booting Linux", text):
                kernel_seen = round(vm.elapsed(), 1)
                # a few more frames, then stop looking
                window = min(window, vm.elapsed() + 2)
            time.sleep(max(0.0, 0.5 - (vm.elapsed() - t)))
        menu = menu_window(frames, reference)
        if reference is None:
            menu["theme_checked"] = False
        if menu["best"] is not None:
            shutil.copy(frames[menu["best"]]["path"], os.path.join(a.out, f"{name}-grub-menu.png"))
            first = frames[menu["start"]]["path"]
            shutil.copy(first, os.path.join(a.out, f"{name}-grub-menu-first.png"))
        lit = [f for f in frames if f["mean"] >= BLACK_MEAN]
        if lit:
            shutil.copy(lit[-1]["path"], os.path.join(a.out, f"{name}-last-before-kernel.png"))
        menu["frames"] = len(frames)
        menu["kernel_seen_at"] = kernel_seen
        # 2. the installed system
        deadline = a.boot_timeout * (1 if a.kvm else a.tcg_scale)
        while vm.alive() and vm.elapsed() < deadline:
            bt = parse_bt_lines(vm.serial_text())
            if "systemd_ready" in bt:
                break
            time.sleep(5)
        if "systemd_ready" in bt:
            # automatic login (test plan): wait for the desktop shell, then let it draw
            shell_deadline = vm.elapsed() + a.shell_timeout * (1 if a.kvm else a.tcg_scale)
            while vm.alive() and vm.elapsed() < shell_deadline and "shell_ready" not in bt:
                time.sleep(5)
                bt = parse_bt_lines(vm.serial_text())
            time.sleep(15 if a.kvm else 60)
            bt = parse_bt_lines(vm.serial_text())
        vm.screenshot(os.path.join(a.out, f"{name}-installed-desktop.png"))
        if "systemd_ready" not in bt:
            notes.append(f"boot: no systemd_ready marker after {round(vm.elapsed())} s")
    finally:
        vm.stop()
        shutil.rmtree(fdir, ignore_errors=True)
    for f in frames:
        f.pop("small", None)
        f.pop("path", None)
        f.pop("digest", None)
    menu["boot_seconds"] = round(vm.elapsed())
    return menu, bt


def write_report(out, report):
    with open(os.path.join(out, "install-test.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    lines = ["# Altura OS install test", "",
             f"ISO: `{report.get('iso')}`  ", f"Accelerator: {report['accel']}  ",
             f"Result: **{'PASS' if report['passed'] else 'FAIL'}**", ""]
    for r in report["runs"]:
        lines += [f"## {r['name']} ({r['firmware']})", "",
                  f"Install: {r.get('install', {}).get('seconds', '-')} s; "
                  f"boot menu on screen {r.get('menu', {}).get('seconds', '-')} s", "",
                  "| Check | Result | Detail |", "|---|---|---|"]
        for c in r["checks"]:
            res = "pass" if c["ok"] else ("FAIL" if c["required"] else "warn")
            lines.append(f"| {c['name']} | {res} | {c['detail']} |")
        for n in r.get("notes", []):
            lines.append(f"\nNote: {n}")
        lines.append("")
    with open(os.path.join(out, "install-test.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--iso")
    ap.add_argument("--out", required=True)
    ap.add_argument("--runs", default="uefi,bios",
                    help="uefi, bios, uefi-dual, bios-dual (dual: install next to an existing system)")
    ap.add_argument("--accel", choices=("auto", "kvm", "tcg"), default="auto")
    ap.add_argument("--disk-size", default="40G")
    ap.add_argument("--memory", type=int, default=4096)
    ap.add_argument("--smp", type=int, default=4)
    ap.add_argument("--payload", help="inject this installer tree (repo altura/installer)")
    ap.add_argument("--boot-disk", help="skip the install; boot this existing disk image")
    ap.add_argument("--boot-disk-format", default="raw")
    ap.add_argument("--vars", help="OVMF variables file for --boot-disk (UEFI)")
    ap.add_argument("--install-timeout", type=int, default=900)
    ap.add_argument("--boot-timeout", type=int, default=600)
    ap.add_argument("--shell-timeout", type=int, default=180)
    ap.add_argument("--menu-window", type=int, default=40,
                    help="seconds to watch for the boot menu (KVM; TCG uses x --tcg-scale-menu)")
    ap.add_argument("--tcg-scale", type=float, default=4.0)
    ap.add_argument("--tcg-scale-menu", type=float, default=3.0)
    ap.add_argument("--keep-disks", action="store_true")
    ap.add_argument("--version", help="version the desktop shell must report (default: from the ISO name)")
    ap.add_argument("--no-fallback-boot", action="store_true",
                    help="UEFI: skip the extra boot with fresh firmware variables (EFI/BOOT/BOOTX64.EFI)")
    ap.add_argument("--qemu", default="qemu-system-x86_64")
    a = ap.parse_args(argv)
    if not a.iso and not a.boot_disk:
        ap.error("--iso or --boot-disk is required")
    os.makedirs(a.out, exist_ok=True)
    a.out = os.path.abspath(a.out)
    a.kvm = a.accel == "kvm" or (a.accel == "auto" and kvm_usable())
    a.ovmf_code = first_existing(OVMF_CODE)
    a.ovmf_vars = first_existing(OVMF_VARS)
    a.version = a.version or version_from_iso(a.iso)
    report = {"iso": a.iso and os.path.basename(a.iso), "accel": "kvm" if a.kvm else "tcg",
              "started": datetime.datetime.now(datetime.timezone.utc).isoformat(), "runs": []}
    runs = [r.strip() for r in a.runs.split(",") if r.strip()]
    for name in runs:
        firmware = "uefi" if name.startswith("uefi") else "bios"
        tmp = tempfile.mkdtemp(prefix=f"altura-it-{name}-", dir=a.out)
        notes = []
        entry = {"name": name, "firmware": firmware, "notes": notes}
        vars_file = None
        if firmware == "uefi":
            if not (a.ovmf_code and a.ovmf_vars):
                entry["checks"] = [{"name": "OVMF firmware present", "ok": False,
                                    "detail": "install the ovmf package", "required": True}]
                report["runs"].append(entry)
                continue
            vars_file = os.path.join(tmp, "OVMF_VARS.fd")
            shutil.copy(a.vars or a.ovmf_vars, vars_file)
        try:
            if a.boot_disk:
                install = {"done": True, "grub": {}, "skipped": True}
                disk, fmt = a.boot_disk, a.boot_disk_format
            else:
                disk, fmt = os.path.join(tmp, f"{name}-disk.qcow2"), "qcow2"
                dual = name.endswith("-dual")
                if dual:
                    before = make_dual_disk(tmp, disk)
                else:
                    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", disk, a.disk_size],
                                   check=True)
                install = run_install(a, name, firmware, disk, vars_file, tmp, notes,
                                      "altura.autoinstall.mode=free_space" if dual else "")
                log(f"{name}: install done={install['done']} error={install['error']} grub={install['grub']}")
                if dual and install.get("done"):
                    install["dual_ok"], install["dual_detail"] = check_dual_disk(tmp, disk, before)
                    log(f"{name}: {install['dual_detail']}")
            entry["install"] = install
            fallback = None
            if install.get("done"):
                reference = theme_reference(a.iso, tmp)
                menu, bt = run_boot(a, name, firmware, disk, vars_file, tmp, notes, fmt, reference)
                # not for -dual runs: there EFI/BOOT/BOOTX64.EFI belongs to the "other system" (a
                # marker file the installer must leave alone), so it cannot start Altura OS
                if firmware == "uefi" and not a.no_fallback_boot and not name.endswith("-dual"):
                    fallback = run_fallback_boot(a, name, disk, tmp, notes, fmt)
                    entry["fallback_boottest"] = fallback
            else:
                menu, bt = {"seconds": 0, "theme_checked": False}, {}
            entry["menu"], entry["boottest"] = menu, bt
            checks = verdict(install, menu, bt, firmware, a.version, fallback)
            if "dual_ok" in install:
                checks.insert(1, {"name": "other system's partitions and boot file kept",
                                  "ok": bool(install["dual_ok"]), "detail": install["dual_detail"],
                                  "required": True})
            if a.boot_disk:
                checks = [c for c in checks
                          if c["name"] != "install finished" and not c["name"].startswith("grub.cfg")]
            entry["checks"] = checks
        finally:
            if not a.keep_disks:
                shutil.rmtree(tmp, ignore_errors=True)
        entry["passed"] = all(c["ok"] for c in entry["checks"] if c["required"])
        log(f"{name}: {'PASS' if entry['passed'] else 'FAIL'}")
        report["runs"].append(entry)
    report["passed"] = bool(report["runs"]) and all(r.get("passed") for r in report["runs"])
    write_report(a.out, report)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())

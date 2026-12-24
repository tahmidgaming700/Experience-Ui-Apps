#!/usr/bin/env python3
"""Altura OS boot test: boot the real ISO in QEMU and check what the OS reports.

    boottest.py --iso AlturaOS-1.1-x86_64.iso --out <dir> [--runs uefi,bios] [--accel auto]

Run "uefi" (full): OVMF firmware (it provides an ACPI BGRT logo, like a PC maker's firmware), the
ISO attached as a USB stick, SMBIOS maker/model set to a made-up test PC ("Example Maker" /
"Example Laptop 14" by default). Expected: the brand splash took the firmware logo
(brand_logo=bgrt, brand_firmware=uefi) and the maker name from DMI, the Plymouth daemon was running, at least one
screenshot shows the boot splash (neither black nor GRUB), the desktop shell started and is still
running, the desktop screenshot is not blank, Wine ran cmd.exe, binderfs works, Flathub is
configured, Waydroid is installed, systemd reports "running" (no failed units).
Run "bios" (short): SeaBIOS, ISO as a CD, same made-up SMBIOS maker/model. There is no BGRT
without UEFI, so the splash must draw the maker's name as text instead (brand_logo=name,
brand_firmware=bios, brand_vendor = the made-up maker). Stops once the desktop shell is ready.

The test boots the hidden "boot test" GRUB entry, whose kernel command line is the default
"Live" entry's plus the test arguments (tests/altura/test_pipeline.py checks this); the image
reports /proc/cmdline and the check requires the Live entry's arguments.

GRUB is not bypassed: QEMU gets the SMBIOS OEM string "altura.boottest=1", which makes the ISO's
grub.cfg add and select its hidden "boot test" entry (kernel argument altura.boottest=1).
altura-boottest.service in the image then writes "ALTURA-BT <key> <value>" lines to the
serial port. Screenshots (QMP screendump) are taken of the GRUB menu, the boot splash, the
desktop and the Start menu (Super key sent with QMP); the full run also takes quick settings
(Super+A) and Altura OS Settings (Super+I, then its search for "network") as evidence (not checked).

Writes <out>/boot-test.json, <out>/boot-test.md, <out>/<run>-*.png and <out>/<run>-serial.log.
Exit status 0 only if every run passed. Uses KVM when /dev/kvm is usable, else TCG (slow:
timeouts are multiplied by --tcg-scale).
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

MARK_RE = re.compile(r"ALTURA-BT (\S+)(?: (.*))?$")

OVMF_CODE = ["/usr/share/OVMF/OVMF_CODE_4M.fd", "/usr/share/OVMF/OVMF_CODE.fd",
             "/usr/share/ovmf/OVMF.fd", "/usr/share/qemu/OVMF.fd"]
OVMF_VARS = ["/usr/share/OVMF/OVMF_VARS_4M.fd", "/usr/share/OVMF/OVMF_VARS.fd"]

# CPU model for TCG (software emulation, no KVM). Two QEMU 8.2 TCG problems seen on
# 2026-12-23, neither of which happens with KVM on a real CPU:
#  - Mesa's llvmpipe (software OpenGL, used by labwc/GTK when the VM has no 3D) segfaults when
#    LLVM emits AVX2/FMA code, so the compositor dies -> AVX, AVX2, FMA, F16C are hidden;
#  - Wine's user-mode iretq faults as a supervisor access when SMAP is on -> SMAP and PKU hidden.
TCG_CPU = "max,avx=off,avx2=off,fma=off,f16c=off,smap=off,pku=off"

GRUB_TIMEOUT = 8  # "set timeout=8" in the boot test block of make_grub_cfg.py

# A boot frame whose outer border differs from the GRUB menu screenshot's by less than this (mean
# absolute difference per colour channel, 0-255, on a 64x36 copy) still shows GRUB's background
# (GRUB loading the kernel). Measured 2026-12-23: GRUB loading 7, boot splash 21-23.
GRUB_BORDER_DIFF = 12
# The desktop screenshot must not be blank: at least this many distinct coarse colours and less
# than this fraction of near-black pixels (measured: desktop 137 colours, 0 % black).
DESKTOP_MIN_COLOURS = 16
MAX_DARK = 0.85
# Kernel arguments of the default "Live" entry that the boot test entry must also have.
LIVE_ARGS = ("boot=live", "quiet", "splash")

# deadlines in seconds after QEMU start, with KVM; multiplied by --tcg-scale under TCG
DEADLINES = {"grub": 120, "kernel": 300, "systemd_ready": 600, "shell_ready": 900, "done": 1500}


def log(msg):
    print(f"[boottest {datetime.datetime.now(datetime.timezone.utc):%H:%M:%S}] {msg}", flush=True)


def _pillow():
    try:
        import PIL  # noqa: F401
        return True
    except ImportError:
        return False


def first_existing(paths):
    for p in paths:
        if os.path.exists(p):
            return p
    return None


def kvm_usable():
    try:
        fd = os.open("/dev/kvm", os.O_RDWR)
        os.close(fd)
        return True
    except OSError:
        return False


class QMP:
    """Minimal QMP client (one command at a time)."""

    def __init__(self, path, timeout=30):
        deadline = time.time() + timeout
        while True:
            try:
                self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.sock.connect(path)
                break
            except OSError:
                self.sock.close()
                if time.time() > deadline:
                    raise
                time.sleep(0.2)
        self.sock.settimeout(120)
        self.buf = b""
        self._read()  # greeting
        self.cmd("qmp_capabilities")

    def _read(self):
        while b"\n" not in self.buf:
            data = self.sock.recv(65536)
            if not data:
                raise ConnectionError("QMP closed")
            self.buf += data
        line, self.buf = self.buf.split(b"\n", 1)
        return json.loads(line)

    def cmd(self, name, **args):
        msg = {"execute": name}
        if args:
            msg["arguments"] = args
        self.sock.sendall(json.dumps(msg).encode() + b"\n")
        while True:
            r = self._read()
            if "return" in r or "error" in r:
                return r

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def png_small(path):
    """RGB bytes of a 64x36 copy of a PNG; None if Pillow is missing or the file is unreadable."""
    try:
        from PIL import Image  # noqa: WPS433 (optional dependency)
    except ImportError:
        return None
    try:
        with Image.open(path) as im:
            return im.convert("RGB").resize((64, 36)).tobytes()
    except OSError:
        return None


def border_diff(a, b):
    """Mean absolute difference of the outer border (6 px left/right, 4 px top/bottom) of two
    64x36 RGB byte strings from png_small()."""
    total = n = 0
    for y in range(36):
        for x in range(64):
            if x < 6 or x >= 58 or y < 4 or y >= 32:
                i = (y * 64 + x) * 3
                total += abs(a[i] - b[i]) + abs(a[i + 1] - b[i + 1]) + abs(a[i + 2] - b[i + 2])
                n += 3
    return total / n


def png_stats(path):
    """(mean brightness 0-255, distinct colours in a coarse sample, fraction of near-black
    pixels) of a PNG; None if Pillow is missing or the file cannot be read."""
    try:
        from PIL import Image  # noqa: WPS433 (optional dependency)
    except ImportError:
        return None
    try:
        with Image.open(path) as im:
            raw = im.convert("RGB").resize((64, 36)).tobytes()
            px = [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]
    except OSError:
        return None
    mean = sum(sum(p) for p in px) / (3 * len(px))
    colours = len({(p[0] // 16, p[1] // 16, p[2] // 16) for p in px})
    dark = sum(1 for p in px if max(p) < 12) / len(px)
    return mean, colours, dark


class Run:
    def __init__(self, args, name, firmware, media, full):
        self.a = args
        self.name = name
        self.firmware = firmware
        self.media = media
        self.full = full
        self.out = args.out
        self.markers = {}
        self.marker_time = {}
        self.shots = []
        self.notes = []
        self.serial_path = os.path.join(self.out, f"{name}-serial.log")
        self.tmp = tempfile.mkdtemp(prefix=f"altura-bt-{name}-")
        self.qmp = None
        self.proc = None
        self.t0 = None
        self.splash_kept = None     # boot splash frames kept (None: not measured)
        self.desktop_stats = None   # png_stats() of the desktop screenshot

    # ---- QEMU --------------------------------------------------------------------------------
    def qemu_cmd(self):
        a = self.a
        accel = "kvm" if a.kvm else "tcg"
        cmd = [a.qemu, "-name", f"altura-boottest-{self.name}",
               "-machine", f"q35,accel={accel}", "-cpu", "host" if a.kvm else TCG_CPU,
               "-smp", str(a.smp), "-m", str(a.memory),
               "-smbios", f"type=1,manufacturer={a.vendor},product={a.product}",
               "-smbios", "type=11,value=altura.boottest=1",
               "-vga", "none", "-device", "virtio-vga", "-display", "none",
               "-chardev", f"file,id=ser0,path={self.serial_path}", "-serial", "chardev:ser0",
               "-qmp", f"unix:{self.tmp}/qmp.sock,server=on,wait=off",
               "-netdev", "user,id=n0,restrict=on", "-device", "virtio-net-pci,netdev=n0",
               "-rtc", "base=utc", "-no-reboot"]
        if self.firmware == "uefi":
            vars_copy = os.path.join(self.tmp, "OVMF_VARS.fd")
            shutil.copy(a.ovmf_vars, vars_copy)
            cmd += ["-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={a.ovmf_code}",
                    "-drive", f"if=pflash,format=raw,unit=1,file={vars_copy}"]
        if self.media == "usb":
            cmd += ["-device", "qemu-xhci,id=xhci",
                    "-drive", f"if=none,id=stick,format=raw,readonly=on,file={a.iso}",
                    "-device", "usb-storage,bus=xhci.0,drive=stick,bootindex=0"]
        else:
            cmd += ["-drive", f"if=none,id=cd,format=raw,readonly=on,media=cdrom,file={a.iso}",
                    "-device", "ide-cd,drive=cd,bootindex=0"]
        return cmd

    def start(self):
        open(self.serial_path, "w").close()
        cmd = self.qemu_cmd()
        log(f"{self.name}: {' '.join(cmd)}")
        self.qemu_log = open(os.path.join(self.tmp, "qemu.log"), "w")
        self.proc = subprocess.Popen(cmd, stdout=self.qemu_log, stderr=subprocess.STDOUT)
        self.t0 = time.time()
        self.qmp = QMP(os.path.join(self.tmp, "qmp.sock"))

    def stop(self):
        if self.qmp:
            try:
                self.qmp.cmd("quit")
            except (OSError, ConnectionError, ValueError):
                pass
            self.qmp.close()
        if self.proc:
            try:
                self.proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.qemu_log.close()
        qlog = open(os.path.join(self.tmp, "qemu.log")).read().strip()
        if qlog:
            self.notes.append("QEMU said: " + qlog[-500:])
        shutil.rmtree(self.tmp, ignore_errors=True)

    def elapsed(self):
        return time.time() - self.t0

    def screenshot(self, label, keep=True):
        path = os.path.join(self.out, f"{self.name}-{label}.png")
        r = self.qmp.cmd("screendump", filename=path, format="png")
        if "error" in r:
            self.notes.append(f"screendump {label} failed: {r['error'].get('desc')}")
            return None
        if keep:
            self.shots.append({"file": os.path.basename(path), "label": label,
                               "t": round(self.elapsed(), 1)})
        return path

    def key(self, *qcodes):
        keys = [{"type": "qcode", "data": k} for k in qcodes]
        self.qmp.cmd("send-key", keys=keys)

    # ---- markers -------------------------------------------------------------------------------
    def poll_serial(self):
        try:
            with open(self.serial_path, "rb") as f:
                text = f.read().decode("utf-8", "replace")
        except OSError:
            return
        for raw in text.splitlines():
            line = raw.strip("\r\x00 ")
            idx = line.find("ALTURA-BT ")
            if idx < 0:
                continue
            m = MARK_RE.match(line[idx:])
            if not m:
                continue
            k, v = m.group(1), (m.group(2) or "").strip()
            if k not in self.markers:
                self.markers[k] = v
                self.marker_time[k] = round(self.elapsed(), 1)
                log(f"{self.name}: +{self.marker_time[k]:.0f}s {k} = {v}")

    def deadline(self, key):
        return DEADLINES[key] * (1 if self.a.kvm else self.a.tcg_scale)

    # ---- the run -------------------------------------------------------------------------------
    def execute(self):
        self.start()
        settle = 10 if self.a.kvm else 45
        splash_frames = []
        next_splash = None
        state = "grub"
        desktop_at = None
        start_menu_at = next_at = None
        try:
            while True:
                time.sleep(1)
                self.poll_serial()
                t = self.elapsed()
                if self.proc.poll() is not None:
                    self.notes.append(f"QEMU exited early (status {self.proc.returncode})")
                    break
                if state == "grub":
                    if "grub" in self.markers:
                        time.sleep(3)
                        self.screenshot("grub-menu")
                        state = "splash"
                        next_splash = self.elapsed() + (6 if self.a.kvm else 8)
                    elif t > self.deadline("grub"):
                        self.screenshot("timeout-grub")
                        self.notes.append("no GRUB marker (boot test entry not reached)")
                        break
                elif state == "splash":
                    if t >= next_splash:
                        p = self.screenshot(f"boot-{int(t):04d}", keep=False)
                        if p:
                            splash_frames.append((t, p))
                        next_splash = t + (1 if self.a.kvm else 4)
                    if "shell_ready" in self.markers:
                        state = "desktop"
                        desktop_at = t + settle
                    elif "kernel" not in self.markers and t > self.deadline("kernel"):
                        self.notes.append("the Linux system did not start (no kernel marker)")
                        self.screenshot("timeout-kernel")
                        break
                    elif t > self.deadline("shell_ready"):
                        self.notes.append("the desktop shell did not become ready in time")
                        self.screenshot("timeout-shell")
                        break
                elif state == "desktop" and t >= desktop_at:
                    p = self.screenshot("desktop")
                    self.desktop_stats = png_stats(p) if p else None
                    if not self.full:
                        break
                    self.key("meta_l")
                    start_menu_at = t + (6 if self.a.kvm else 25)
                    state = "startmenu"
                elif state == "startmenu" and t >= start_menu_at:
                    self.screenshot("start-menu")
                    self.key("esc")
                    # evidence only (not checked): quick settings (Super+A), then Altura OS Settings
                    # (Super+I) and its search for "network" (Enter opens the first match)
                    time.sleep(2)
                    # (each is a new process: Python + GTK start slowly under TCG, more so while
                    # the Wine check runs, so the waits are long)
                    self.key("meta_l", "a")
                    next_at = t + (8 if self.a.kvm else 60)
                    state = "quick"
                elif state == "quick" and t >= next_at:
                    self.screenshot("quick-settings")
                    self.key("esc")
                    time.sleep(2)
                    self.key("meta_l", "i")
                    next_at = t + (15 if self.a.kvm else 150)
                    state = "settings"
                elif state == "settings" and t >= next_at:
                    self.screenshot("settings")
                    for ch in "network":
                        self.key(ch)
                    self.key("ret")
                    next_at = t + (6 if self.a.kvm else 40)
                    state = "settings-network"
                elif state == "settings-network" and t >= next_at:
                    self.screenshot("settings-network")
                    self.key("alt", "f4")
                    state = "wait-done"
                elif state == "wait-done":
                    if "done" in self.markers:
                        time.sleep(2)
                        self.screenshot("final")
                        break
                    if t > self.deadline("done"):
                        self.notes.append("no 'done' marker in time (Wine check still running?)")
                        self.screenshot("timeout-done")
                        break
        finally:
            self.poll_serial()
            self.stop()
        self.pick_splash(splash_frames)
        return self.verdict()

    def pick_splash(self, frames):
        """Keep up to 6 boot frames between GRUB and the desktop, skipping blank (black) ones and
        ones that still show GRUB (same background as the GRUB menu screenshot)."""
        keep = []
        first = self.marker_time.get("grub", 0) + GRUB_TIMEOUT
        grub = png_small(os.path.join(self.out, f"{self.name}-grub-menu.png"))
        for t, p in frames:
            if t < first:
                continue  # still GRUB (its menu waits GRUB_TIMEOUT s in boot test mode)
            st = png_stats(p)
            if st is not None and st[2] > MAX_DARK:
                continue  # (almost) black screen: mode switch, compositor start
            small = png_small(p) if grub is not None else None
            if small is not None and border_diff(grub, small) < GRUB_BORDER_DIFF:
                continue  # GRUB loading the kernel
            if "shell_ready" in self.marker_time and t > self.marker_time["shell_ready"] + 1:
                continue
            keep.append((t, p))
        if len(keep) > 6:
            step = (len(keep) - 1) / 5
            keep = [keep[round(i * step)] for i in range(6)]
        kept = {p for _, p in keep}
        self.splash_kept = len(keep) if _pillow() else None  # without Pillow nothing is filtered
        n = 0
        for t, p in frames:
            if p in kept:
                n += 1
                dst = os.path.join(self.out, f"{self.name}-splash-{n:02d}.png")
                os.replace(p, dst)
                self.shots.append({"file": os.path.basename(dst), "label": f"boot splash {n}",
                                   "t": round(t, 1)})
            else:
                os.unlink(p)
        self.shots.sort(key=lambda s: s["t"])

    def verdict(self):
        a = self.a
        m = self.markers
        checks = []

        def check(key, ok, expected, required=True):
            checks.append({"key": key, "expected": expected, "actual": m.get(key),
                           "time_s": self.marker_time.get(key), "ok": bool(ok),
                           "required": required})

        def evidence(key, actual, ok, expected, required=True):
            checks.append({"key": key, "expected": expected, "actual": actual, "time_s": None,
                           "ok": bool(ok), "required": required})

        check("grub", "grub" in m, "GRUB boot test entry reached")
        check("kernel", m.get("kernel", "").endswith("-altura"), "*-altura")
        args = m.get("cmdline", "").split()
        check("cmdline", all(x in args for x in LIVE_ARGS) and "altura.boottest=1" in args,
              "the Live entry's arguments (" + " ".join(LIVE_ARGS) + ") + altura.boottest=1")
        check("os_release", "Altura OS" in m.get("os_release", ""), "Altura OS ...")
        # UEFI: OVMF's BGRT logo; BIOS: no BGRT, so the maker's name (SMBIOS, made up) as text
        logo = "bgrt" if self.firmware == "uefi" else "name"
        check("brand_logo", m.get("brand_logo") == logo, logo)
        if "brand_logo_source" in m or "brand_firmware" in m:   # reported since Altura OS 1.1
            check("brand_logo_source", m.get("brand_logo_source") == logo, logo)
            check("brand_firmware", m.get("brand_firmware") == self.firmware, self.firmware)
        check("brand_vendor", m.get("brand_vendor") == a.vendor, a.vendor)
        check("brand_product", a.product.split()[0] in m.get("brand_product", ""),
              f"contains '{a.product.split()[0]}'", required=False)
        check("plymouth_theme", m.get("plymouth_theme") == "altura-glass", "altura-glass")
        check("plymouth_running", m.get("plymouth_running") == "yes", "yes (plymouthd answered --ping)")
        check("plymouth_unit", m.get("plymouth_unit", "").startswith("active/"),
              "active/... (plymouth-start.service)")
        failed = [u for u in m.get("failed_units", "").split(",") if u and u != "none"]
        allowed = set(getattr(a, "allow_failed_unit", None) or ())
        state_ok = m.get("systemd_ready") == "running" or (
            m.get("systemd_ready") == "degraded" and failed and all(u in allowed for u in failed))
        check("systemd_ready", state_ok,
              "running" + (f" (degraded only with: {', '.join(sorted(allowed))})" if allowed else ""))
        check("shell_ready", m.get("shell_ready") == a.version, a.version)
        check("shell_alive", m.get("shell_alive") == "yes", "yes (shell process running after ready)")
        ds = self.desktop_stats
        if ds is None:
            evidence("desktop_screenshot", "not measured", False,
                     "a desktop screenshot (Pillow needed to check it)")
        else:
            evidence("desktop_screenshot", f"{ds[1]} colours, {ds[2]:.0%} black",
                     ds[1] >= DESKTOP_MIN_COLOURS and ds[2] < MAX_DARK,
                     f"not blank: >= {DESKTOP_MIN_COLOURS} colours, < {MAX_DARK:.0%} black")
        evidence("splash_frames", self.splash_kept,
                 self.splash_kept is not None and self.splash_kept >= 1,
                 ">= 1 boot splash screenshot (not black, not GRUB)",
                 required=self.firmware == "uefi")
        if self.full:
            check("binderfs", m.get("binderfs") == "ok", "ok")
            check("flatpak", m.get("flatpak") == "flathub", "flathub")
            check("waydroid_installed", m.get("waydroid_installed", "no") not in ("no", ""),
                  "a version")
            check("wine", m.get("wine") == "ok", "ok")
            check("wine32", m.get("wine32") == "ok", "ok", required=False)
            check("shell_alive_end", m.get("shell_alive_end") == "yes", "yes (shell still running at the end)")
            check("done", "done" in m, "present")
        for c in checks:
            if c["ok"] and c["time_s"] is not None:
                lim = None
                for k, v in DEADLINES.items():
                    if k == c["key"]:
                        lim = v * (1 if a.kvm else a.tcg_scale)
                if lim is not None and c["time_s"] > lim:
                    c["ok"] = False
                    c["expected"] += f" within {lim} s"
        if m.get("systemd_ready") == "degraded":
            self.notes.append(f"systemd reported 'degraded'; failed units: {m.get('failed_units')}")
        if self.firmware == "uefi":
            self.notes.append("The logo in the UEFI boot splash screenshots is the QEMU virtual machine "
                              "firmware's own logo (OVMF), read from its BGRT table at boot, as on a real "
                              "PC; it is not part of Altura OS.")
        passed = all(c["ok"] for c in checks if c["required"])
        return {
            "name": self.name, "firmware": self.firmware, "media": self.media,
            "mode": "full" if self.full else "short", "accel": "kvm" if a.kvm else "tcg",
            "smp": a.smp, "memory_mib": a.memory,
            "smbios": {"manufacturer": a.vendor, "product": a.product},
            "result": "pass" if passed else "fail", "checks": checks, "markers": m,
            "marker_times_s": self.marker_time, "screenshots": self.shots, "notes": self.notes,
            "serial_log": os.path.basename(self.serial_path),
        }


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_report(out, report):
    with open(os.path.join(out, "boot-test.json"), "w") as f:
        json.dump(report, f, indent=2)
    lines = [f"# Altura OS {report['version']} boot test", "",
             f"Result: **{report['result'].upper()}**", "",
             report["sentence"], "",
             f"ISO: `{report['iso']}` (sha256 `{report['iso_sha256']}`)", "",
             "Everything below ran in QEMU virtual machines, not on real PCs."]
    for r in report["runs"]:
        lines += ["", f"## Run `{r['name']}`: {r['result'].upper()}", "",
                  f"Firmware {r['firmware'].upper()}, ISO as {r['media']}, {r['accel'].upper()}, "
                  f"{r['smp']} vCPUs, {r['memory_mib']} MiB, SMBIOS maker/model "
                  f"\"{r['smbios']['manufacturer']}\" / \"{r['smbios']['product']}\".", "",
                  "| check | expected | reported | time (s) | ok |", "|---|---|---|---|---|"]
        for c in r["checks"]:
            ok = "yes" if c["ok"] else ("**NO**" if c["required"] else "no (not required)")
            lines.append(f"| {c['key']} | {c['expected']} | {c['actual'] if c['actual'] is not None else '-'}"
                         f" | {c['time_s'] if c['time_s'] is not None else '-'} | {ok} |")
        extra = {k: v for k, v in r["markers"].items() if k not in {c["key"] for c in r["checks"]}}
        if extra:
            lines += ["", "Other reported values: " + ", ".join(f"{k}={v}" for k, v in sorted(extra.items()))]
        if r["notes"]:
            lines += ["", "Notes:"] + [f"- {n}" for n in r["notes"]]
        if r["screenshots"]:
            lines += ["", "Screenshots:"] + [f"- `{s['file']}` ({s['label']}, {s['t']} s)" for s in r["screenshots"]]
    with open(os.path.join(out, "boot-test.md"), "w") as f:
        f.write("\n".join(lines) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Boot the Altura OS ISO in QEMU and check it.")
    ap.add_argument("--iso", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--runs", default="uefi,bios", help="comma list of: uefi, bios")
    ap.add_argument("--accel", choices=["auto", "kvm", "tcg"], default="auto")
    ap.add_argument("--memory", type=int, default=4096)
    ap.add_argument("--smp", type=int, default=4)
    ap.add_argument("--tcg-scale", type=float, default=4.0, help="deadline multiplier without KVM")
    # made-up maker and model (no real company's name in published test results)
    ap.add_argument("--vendor", default="Example Maker")
    ap.add_argument("--product", default="Example Laptop 14")
    ap.add_argument("--allow-failed-unit", action="append", default=[], metavar="UNIT",
                    help="a systemd unit that may fail without failing the test (repeatable)")
    ap.add_argument("--version", default=None, help="expected shell version (default: altura/VERSION)")
    ap.add_argument("--qemu", default="qemu-system-x86_64")
    ap.add_argument("--ovmf-code", default=first_existing(OVMF_CODE))
    ap.add_argument("--ovmf-vars", default=first_existing(OVMF_VARS))
    a = ap.parse_args(argv)
    # stop QEMU cleanly (finally blocks) when the job is cancelled
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))

    a.iso = os.path.abspath(a.iso)
    a.out = os.path.abspath(a.out)
    os.makedirs(a.out, exist_ok=True)
    if a.version is None:
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "..", "..", "altura", "VERSION")) as f:
            a.version = f.read().strip()
    a.kvm = {"kvm": True, "tcg": False, "auto": kvm_usable()}[a.accel]
    runs = [r.strip() for r in a.runs.split(",") if r.strip()]
    if "uefi" in runs and not (a.ovmf_code and a.ovmf_vars):
        ap.error("OVMF firmware not found (install ovmf or pass --ovmf-code/--ovmf-vars)")
    log(f"ISO {a.iso}; accelerator {'KVM' if a.kvm else 'TCG (no KVM: slow)'}")

    results = []
    for r in runs:
        if r == "uefi":
            run = Run(a, "uefi", "uefi", "usb", full=True)
        elif r == "bios":
            run = Run(a, "bios", "bios", "cdrom", full=False)
        else:
            ap.error(f"unknown run {r}")
        results.append(run.execute())
        log(f"{r}: {results[-1]['result']}")

    passed = all(r["result"] == "pass" for r in results)
    accel = "KVM" if a.kvm else "TCG software emulation"
    if passed:
        names = {r["name"] for r in results}
        parts = []
        if "uefi" in names:
            parts.append(f"UEFI with a made-up \"{a.vendor}\" PC: firmware logo taken from BGRT and "
                         f"shown by the glass splash, Wine ran cmd.exe, binderfs and Flathub OK")
        if "bios" in names:
            parts.append("BIOS: no firmware logo, so the splash drew the maker's name as text")
        extra = f" ({'; '.join(parts)})" if parts else ""
        sentence = (f"Boot test passed in QEMU ({accel}): the ISO booted through GRUB to the Altura OS "
                    f"desktop under {' and '.join(r['firmware'].upper() for r in results)}{extra}; "
                    f"it has not been tested on real hardware.")
    else:
        failed = [f"{r['name']}: " + ", ".join(c["key"] for c in r["checks"] if c["required"] and not c["ok"])
                  for r in results if r["result"] != "pass"]
        sentence = f"Boot test FAILED in QEMU ({accel}): " + "; ".join(failed) + "."
    report = {
        "version": a.version, "iso": os.path.basename(a.iso), "iso_sha256": sha256(a.iso),
        "date_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "result": "pass" if passed else "fail", "sentence": sentence, "runs": results,
        "tested_on_real_hardware": False,
    }
    write_report(a.out, report)
    log(sentence)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())

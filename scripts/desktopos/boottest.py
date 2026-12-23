#!/usr/bin/env python3
"""QEMU boot test driver for Experience Desktop OS (called by boottest.sh).

Boots the ISO headless (kernel + initrd taken from the ISO, extra command line so no menu is needed),
reads the serial console, and once Android's root console shell (androidboot.enable_console=1, a
userdebug feature of the base) answers, asks Android itself what is running. Screens are taken through
QMP. Every wait is bounded by --deadline. The JSON result grades each milestone separately and only
claims what was observed:

  kernel_booted         the kernel printed its banner on ttyS0
  initrd_found_system   the initrd found and mounted system.sfs ("Found at /dev/...") and printed our banner
  android_init          Android init started the console shell on ttyS0 and it answered a command
  boot_completed        getprop sys.boot_completed == 1
  shell_resumed         the resumed activity (dumpsys activity) belongs to com.experience.desktopos
  shell_focused         the window with input focus (dumpsys window mCurrentFocus) is the shell's

The test passes when boot_completed, shell_resumed and shell_focused are all reached and the checks hold:
  adb_auth_required   ro.adb.secure is 1 and adbd on the guest's TCP port 5555 (forwarded by QEMU to
                      --adb-port on the host) answers an adb host's CONNECT with an AUTH request instead
                      of a connection, or nothing listens there. The base answered with a connection: a
                      shell for anyone on the network.
  updater_system_app  Experience Updater (com.experience.updater) is installed (pm list packages) and is
                      a system app (pm list packages -s), as desktop-os/apps.txt preinstalls it.

After grading, Settings is started once and the screen is captured as "window_open" (informational: it
shows how an app window looks on the desktop; it does not change the result).

  boottest.py --menu-shot bios|uefi --qmp SOCK --out DIR [--menu-wait S]
captures the boot menu of a QEMU started from the ISO (boottest.sh --menu-shots): an arrow key is sent
every second so the menu's countdown stops, and the screen is saved as DIR/screens/menu-<name>.png with
DIR/menu-<name>.json. Informational only.
"""
import argparse
import base64
import json
import os
import re
import socket
import struct
import subprocess
import sys
import time
import zlib

SHELL_PKG = "com.experience.desktopos"
UPDATER_PKG = "com.experience.updater"
RESERVED_SHOTS = 12      # of --max-shots, kept for milestone, final and window screens
PROMPT = re.compile(rb"(console|localhost|android)[^\r\n]{0,40}[#$] $|:/ [#$] $")


def now():
    return time.monotonic()


def ppm_to_png(ppm, png):
    data = open(ppm, "rb").read()
    m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+(\d+)\s", data)
    if not m:
        raise ValueError("not a binary PPM")
    w, h, mx = (int(x) for x in m.groups())
    px = data[m.end():]
    if mx != 255 or len(px) < w * h * 3:
        raise ValueError("unsupported PPM")
    raw = b"".join(b"\0" + px[y * w * 3:(y + 1) * w * 3] for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    with open(png, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def png_stats(png_or_ppm):
    """Rough non-black ratio of a PPM (used to say whether the screen shows anything)."""
    try:
        data = open(png_or_ppm, "rb").read()
        m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+(\d+)\s", data)
        if not m:
            return None
        px = data[m.end():]
        step = max(3, (len(px) // 3 // 20000) * 3)
        sample = [px[i:i + 3] for i in range(0, len(px) - 2, step)]
        lit = sum(1 for p in sample if max(p) > 24)
        colors = len(set(sample))
        return {"lit_ratio": round(lit / max(1, len(sample)), 3), "distinct_colors_sampled": colors}
    except OSError:
        return None


class QMP:
    def __init__(self, path, timeout):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.settimeout(timeout)
        self.s.connect(path)
        self.buf = b""
        self._read()                       # greeting
        self.cmd("qmp_capabilities")

    def _read(self):
        while b"\n" not in self.buf:
            d = self.s.recv(65536)
            if not d:
                raise ConnectionError("QMP closed")
            self.buf += d
        line, self.buf = self.buf.split(b"\n", 1)
        return json.loads(line)

    def cmd(self, name, **args):
        self.s.sendall(json.dumps({"execute": name, "arguments": args} if args else {"execute": name}).encode() + b"\n")
        while True:
            r = self._read()
            if "return" in r or "error" in r:
                return r


class Run:
    def __init__(self, a):
        self.a = a
        self.t0 = now()
        self.deadline = self.t0 + a.deadline
        self.out = a.out
        os.makedirs(os.path.join(self.out, "screens"), exist_ok=True)
        self.serial_log = open(os.path.join(self.out, "serial.log"), "ab")
        self.buf = b""
        self.events = []
        self.res = {"milestones": {k: False for k in ("kernel_booted", "initrd_found_system", "android_init",
                                                       "boot_completed", "shell_resumed", "shell_focused")},
                    "milestone_seconds": {}, "accel": a.accel, "cmdline": a.cmdline, "screens": [],
                    "android": {}, "notes": [], "checks": {"adb_auth_required": False, "updater_system_app": False}, "menus": {}}
        self.shots = 0
        self.last_shot = 0
        self.qmp = None
        self.ser = None

    def elapsed(self):
        return round(now() - self.t0, 1)

    def note(self, msg):
        line = f"[{self.elapsed():7.1f}s] {msg}"
        print(line, flush=True)
        self.events.append(line)

    def mark(self, key):
        if not self.res["milestones"][key]:
            self.res["milestones"][key] = True
            self.res["milestone_seconds"][key] = self.elapsed()
            self.note(f"milestone: {key}")
            self.screen(key)

    def connect(self):
        end = now() + 30
        while now() < end:
            try:
                self.ser = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.ser.connect(self.a.serial)
                self.ser.settimeout(0.5)
                self.qmp = QMP(self.a.qmp, 20)
                return
            except OSError:
                time.sleep(0.5)
        raise SystemExit("boottest: could not connect to QEMU sockets")

    def pump(self, seconds):
        """Read serial output for up to `seconds` (bounded by the deadline)."""
        end = min(now() + seconds, self.deadline)
        got = b""
        while now() < end:
            try:
                d = self.ser.recv(65536)
                if not d:
                    raise ConnectionError("serial closed (QEMU exited?)")
                got += d
                self.serial_log.write(d)
                self.serial_log.flush()
                self.buf = (self.buf + d)[-200000:]
                self.scan(d)
            except socket.timeout:
                pass
            if self.a.shot_every and now() - self.last_shot > self.a.shot_every:
                self.screen("periodic")
        return got

    def scan(self, d):
        b = self.buf
        if not self.res["milestones"]["kernel_booted"] and re.search(rb"Linux version \d+\.\d+", b):
            self.mark("kernel_booted")
        if not self.res["milestones"]["initrd_found_system"] and re.search(rb" Found at /dev/\S+", b):
            self.mark("initrd_found_system")
            m = re.search(rb" Found at (/dev/\S+)", b)
            self.res["system_found_at"] = m.group(1).decode(errors="replace")
        if b"Use only in emergencies" in b and "initrd_failed" not in self.res:
            self.res["initrd_failed"] = True
            self.note("initrd fell back to its emergency shell")
        if re.search(rb"Kernel panic", b) and "kernel_panic" not in self.res:
            self.res["kernel_panic"] = True
            self.note("kernel panic")

    def screen(self, tag):
        # periodic screens stop early so milestones and the final screens always have room
        limit = self.a.max_shots - (RESERVED_SHOTS if tag == "periodic" else 0)
        if not self.qmp or self.shots >= limit:
            return
        self.last_shot = now()
        self.shots += 1
        base = os.path.join(self.out, "screens", f"{self.shots:03d}-{int(self.elapsed()):05d}s-{tag}")
        try:
            r = self.qmp.cmd("screendump", filename=base + ".ppm")
            if "error" in r:
                self.note(f"screendump failed: {r['error']}")
                return
            st = png_stats(base + ".ppm")
            ppm_to_png(base + ".ppm", base + ".png")
            os.unlink(base + ".ppm")
            self.res["screens"].append({"file": os.path.relpath(base + ".png", self.out), "t": self.elapsed(),
                                        "tag": tag, "stats": st})
        except (OSError, ValueError, ConnectionError) as e:
            self.note(f"screendump error: {e}")

    # --- Android console shell -------------------------------------------------------------
    def sh(self, cmd, timeout=60):
        """Run a command in the console shell; return its output (str) or None on timeout."""
        n = int(now() * 1000) % 10000000
        b, e = f"@@B{n}@@", f"@@E{n}@@"
        self.ser.sendall(f"echo {b}; {cmd} 2>&1; echo {e}\n".encode())
        acc = b""
        end = min(now() + timeout, self.deadline)
        while now() < end:
            acc += self.pump(1)
            text = acc.decode("utf-8", "replace").replace("\r", "")
            m = re.search(rf"(?m)^{b}\n(.*?)^{e}$", text, re.S)
            if m:
                return m.group(1)
        return None

    def wait_shell(self, budget):
        """Poke the serial line until Android's console shell answers."""
        end = min(now() + budget, self.deadline)
        while now() < end:
            self.ser.sendall(b"\n")
            self.pump(5)
            if self.res.get("kernel_panic") or self.res.get("initrd_failed"):
                return False
            if self.res["milestones"]["initrd_found_system"]:
                r = self.sh("getprop ro.boot.console; getprop ro.build.version.release", timeout=8)
                if r is not None and re.search(r"\b13\b", r):
                    self.sh("stty -echo", timeout=5)
                    return True
        return False

    def android(self):
        A = self.res["android"]
        A["props"] = {}
        for p in ("ro.build.version.release", "ro.build.fingerprint", "ro.experience.desktop.version",
                  "ro.experience.desktop.base", "ro.hardware.egl", "ro.hardware.gralloc", "ro.hardware.hwcomposer",
                  "init.svc.surfaceflinger", "init.svc.zygote", "sys.boot_completed", "ro.boot.console",
                  "persist.sys.root_access", "ro.debuggable"):
            A["props"][p] = (self.sh(f"getprop {p}", 15) or "").strip()
        A["selinux"] = (self.sh("getenforce", 15) or "").strip()
        # wait for boot completion, screens along the way
        end = min(now() + self.a.boot_budget, self.deadline)
        A["progress"] = []
        last_probe = 0
        while now() < end:
            v = (self.sh("getprop sys.boot_completed", 20) or "").strip()
            if v == "1":
                self.mark("boot_completed")
                break
            if not A.get("boot_log") and (self.sh("getprop init.svc.logd", 20) or "").strip() == "running":
                # keep the whole boot's log in RAM (/dev is tmpfs) so early errors survive the ring buffers
                self.sh("(logcat -b main,system,crash,events -v threadtime -f /dev/edos-boot.log -r 4096 -n 8 "
                        "</dev/null >/dev/null 2>&1 &)", 20)
                A["boot_log"] = "/dev/edos-boot.log"
            if now() - last_probe > 120:
                # where the boot is: services, system_server restarts, the newest crash lines
                last_probe = now()
                probe = (self.sh("echo zygote=$(getprop init.svc.zygote) sf=$(getprop init.svc.surfaceflinger) "
                                 "ss_pid=$(pidof system_server) bootanim=$(getprop init.svc.bootanim) "
                                 "starts=$(getprop sys.system_server.start_count); "
                                 "logcat -d -b crash -t 3 | tail -n 3", 60) or "").strip()
                A["progress"].append({"t": self.elapsed(), "probe": probe[-1500:]})
                self.note("probe: " + probe.splitlines()[0][:200] if probe else "probe: (no answer)")
            self.pump(self.a.poll)
        if not self.res["milestones"]["boot_completed"]:
            self.note("sys.boot_completed never became 1")
        # give the home activity time to settle: it must be the resumed activity, and its window should
        # have the input focus (not, say, an "isn't responding" dialog or a chooser)
        settle_end = min(now() + self.a.settle, self.deadline)
        resumed, focus = "", ""
        while True:
            act = self.sh("dumpsys activity activities | grep -E 'ResumedActivity|mFocusedApp|topResumedActivity' | head -8", 60) or ""
            win = self.sh("dumpsys window | grep -E 'mCurrentFocus|mFocusedApp' | head -4", 60) or ""
            A["activities"], A["window"] = act.strip(), win.strip()
            m = re.search(r"(?:ResumedActivity|topResumedActivity)[^\n]*?\{[^}]*?\s([\w.]+)/([\w.$]+)", act)
            resumed = f"{m.group(1)}/{m.group(2)}" if m else ""
            f = re.search(r"mCurrentFocus=Window\{\S+ u\d+ ([^}\s]+)", win)
            focus = f.group(1) if f else ""
            if resumed.startswith(SHELL_PKG + "/"):
                self.mark("shell_resumed")
            if focus.startswith(SHELL_PKG):
                self.mark("shell_focused")
            if (resumed.startswith(SHELL_PKG + "/") and focus.startswith(SHELL_PKG)) or now() >= settle_end:
                break
            self.pump(self.a.poll)
        A["resumed_activity"], A["focused_window"] = resumed, focus
        if "ResolverActivity" in resumed or "ResolverActivity" in focus:
            self.note("a home-app chooser is showing instead of the shell")
        if "isn't responding" in win or "Not Responding" in win:
            self.note("an 'isn't responding' dialog has the focus")
        A["home_candidates"] = (self.sh("cmd package query-activities --brief -a android.intent.action.MAIN -c android.intent.category.HOME", 60) or "").strip()
        A["home_role"] = (self.sh("dumpsys role | grep -A2 'name=android.app.role.HOME'", 30) or "").strip()
        A["system_server_starts"] = (self.sh("getprop sys.system_server.start_count", 15) or "").strip()
        A["provisioned"] = (self.sh("settings get global device_provisioned; settings get secure user_setup_complete", 30) or "").strip()
        A["shell_package"] = (self.sh(f"dumpsys package {SHELL_PKG} | grep -E 'versionName|codePath|flags=|pkgFlags' | head -6", 60) or "").strip()
        A["experience_packages"] = (self.sh("pm list packages | grep -E 'experience' | sort", 60) or "").strip()
        A["removed_packages_present"] = (self.sh("pm list packages | grep -E 'com.google.android.gms|com.android.vending|com.google.android.gsf|com.aurora.store|farmerbb|smartdock|org.lineageos.updater' ", 60) or "").strip()
        # Experience Updater: preinstalled as a system app (desktop-os/apps.txt)
        upd = {"installed": self.sh(f"pm list packages {UPDATER_PKG}", 60),
               "system": self.sh(f"pm list packages -s {UPDATER_PKG}", 60),
               "package": (self.sh(f"dumpsys package {UPDATER_PKG} | grep -E 'versionName|codePath|pkgFlags' | head -4", 60) or "").strip()}
        A["updater"] = upd
        self.res["checks"]["updater_system_app"] = updater_is_system_app(upd["installed"], upd["system"])
        self.note(f"updater: system app {'yes' if self.res['checks']['updater_system_app'] else 'no'}")
        A["crashes"] = (self.sh("logcat -d -b crash -t 200", 60) or "").strip()[-20000:]
        # adb must ask for authorization (the base gave a shell to anyone who connected to TCP 5555)
        adb = {"ro.adb.secure": (self.sh("getprop ro.adb.secure", 15) or "").strip(),
               "persist.sys.usb.config": (self.sh("getprop persist.sys.usb.config", 15) or "").strip(),
               "init.svc.adbd": (self.sh("getprop init.svc.adbd", 15) or "").strip()}
        lis = self.sh("cat /proc/net/tcp /proc/net/tcp6 2>/dev/null | awk '$2 ~ /:15B3$/ && $4 == \"0A\"' | wc -l", 30)
        adb["tcp_5555_listeners"] = (lis or "").strip()
        adb["probe"] = adb_probe(self.a.adb_port) if self.a.adb_port else {"result": "not-run"}
        A["adb"] = adb
        self.res["checks"]["adb_auth_required"] = bool(
            adb["ro.adb.secure"] == "1" and adb["probe"]["result"] in ("AUTH", "closed", "no-connection"))
        self.note(f"adb: {adb}")
        self.screen("final")
        if self.a.window_shot and self.res["milestones"]["boot_completed"]:
            # informational: an app window on the desktop (after grading, so it cannot change the result)
            self.sh("am start -a android.settings.SETTINGS", 60)
            self.pump(min(60, max(15, self.a.poll * 3)))
            A["window_open"] = (self.sh("dumpsys activity activities | grep -E 'Task\\{' | head -6", 60) or "").strip()
            self.screen("window_open")
        # logs (bounded)
        for name, cmd, lim in (("logcat.txt", "logcat -d -b main -b system -b events -t 6000", 300),
                               ("boot-errors.txt", "cat $(ls -r /dev/edos-boot.log*) 2>/dev/null | "
                                "grep -E ' [EF] |WTF|wtf|FATAL|ANR in' | tail -n 6000", 300),
                               ("anr-and-crashes.txt", "cat $(ls -r /dev/edos-boot.log*) 2>/dev/null | "
                                "grep -A4 -E 'ANR in |FATAL EXCEPTION|Process: ' | head -n 1500", 120),
                               ("dmesg.txt", "dmesg | tail -n 3000", 120),
                               ("getprop.txt", "getprop", 60)):
            txt = self.sh(cmd, lim)
            with open(os.path.join(self.out, name), "w") as f:
                f.write(txt if txt is not None else "(timed out)\n")

    def main(self):
        self.connect()
        self.note(f"QEMU up ({self.a.accel}), deadline {self.a.deadline}s")
        self.screen("start")
        self.last_shot = now()
        ok = self.wait_shell(self.a.shell_budget)
        if ok:
            self.mark("android_init")
            self.android()
        else:
            self.note("Android console shell did not answer")
            self.pump(10)
            self.screen("final")
        self.finish()

    def finish(self):
        ms = self.res["milestones"]
        self.res["elapsed_seconds"] = self.elapsed()
        self.res["events"] = self.events
        self.res["passed"] = bool(ms["boot_completed"] and ms["shell_resumed"] and ms["shell_focused"]
                                  and self.res["checks"]["adb_auth_required"]
                                  and self.res["checks"].get("updater_system_app"))
        self.res["summary"] = ", ".join(f"{k}={'yes' if v else 'no'}" for k, v in
                                        list(ms.items()) + list(self.res["checks"].items()))
        for name in ("bios", "uefi"):
            p = os.path.join(self.out, f"menu-{name}.json")
            if os.path.exists(p):
                self.res["menus"][name] = json.load(open(p))
        try:
            if self.qmp:
                self.qmp.cmd("quit")
        except (OSError, ConnectionError):
            pass
        with open(os.path.join(self.out, "boot-test.json"), "w") as f:
            json.dump(self.res, f, indent=2)
        self.note(f"result: {'PASS' if self.res['passed'] else 'FAIL'} ({self.res['summary']})")


def updater_is_system_app(installed, system):
    """pm list packages [-s] UPDATER_PKG output (None: no answer): listed exactly, in both lists."""
    def listed(out):
        return any(ln.strip() == "package:" + UPDATER_PKG for ln in (out or "").splitlines())
    return listed(installed) and listed(system)


def adb_message(cmd, arg0, arg1, payload):
    c = struct.unpack("<I", cmd)[0]
    return struct.pack("<6I", c, arg0, arg1, len(payload), sum(payload) & 0xffffffff, c ^ 0xffffffff) + payload


def adb_probe(port, timeout=30):
    """Connect to adbd like an adb host (CNXN) and report the command it answers with: AUTH (it wants an
    approved key), CNXN (it accepted an unknown computer), or closed / no-connection (nothing listens)."""
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    except OSError as e:
        return {"result": "no-connection", "detail": str(e)}
    hdr = b""
    try:
        with s:
            s.settimeout(timeout)
            s.sendall(adb_message(b"CNXN", 0x01000001, 256 * 1024, b"host::\0"))
            while len(hdr) < 24:
                d = s.recv(24 - len(hdr))
                if not d:
                    break
                hdr += d
    except socket.timeout as e:
        return {"result": "no-reply", "detail": str(e)}
    except OSError as e:          # reset: nothing accepted the connection behind QEMU's forwarder
        return {"result": "closed", "detail": str(e)}
    if len(hdr) < 24:
        return {"result": "closed"}
    return {"result": hdr[:4].decode("ascii", "replace")}


def menu_shot(a):
    """Capture a boot menu: arrow keys stop its countdown; informational, never fails the test."""
    os.makedirs(os.path.join(a.out, "screens"), exist_ok=True)
    res = {"name": a.menu_shot, "file": None, "stats": None}
    t0 = now()
    try:
        q = None
        while q is None and now() - t0 < 30:
            try:
                q = QMP(a.qmp, 20)
            except OSError:
                time.sleep(0.5)
        if q is None:
            raise ConnectionError("no QMP")
        while now() - t0 < a.menu_wait:
            q.cmd("send-key", keys=[{"type": "qcode", "data": "up"}])
            time.sleep(1)
        base = os.path.join(a.out, "screens", f"menu-{a.menu_shot}")
        r = q.cmd("screendump", filename=base + ".ppm")
        if "error" not in r:
            res["stats"] = png_stats(base + ".ppm")
            ppm_to_png(base + ".ppm", base + ".png")
            os.unlink(base + ".ppm")
            res["file"] = os.path.relpath(base + ".png", a.out)
        res["seconds"] = round(now() - t0, 1)
        q.cmd("quit")
    except (OSError, ValueError, ConnectionError) as e:
        res["error"] = str(e)
    json.dump(res, open(os.path.join(a.out, f"menu-{a.menu_shot}.json"), "w"), indent=2)
    print(f"menu {a.menu_shot}: {res}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--serial")
    ap.add_argument("--menu-shot", choices=("bios", "uefi"))
    ap.add_argument("--menu-wait", type=int, default=20)
    ap.add_argument("--no-window-shot", dest="window_shot", action="store_false")
    ap.add_argument("--adb-port", type=int, default=0, help="host port QEMU forwards to the guest's TCP 5555")
    ap.add_argument("--qmp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--accel", default="kvm")
    ap.add_argument("--cmdline", default="")
    ap.add_argument("--deadline", type=int, default=1500)
    ap.add_argument("--shell-budget", type=int, default=900)
    ap.add_argument("--boot-budget", type=int, default=600)
    ap.add_argument("--settle", type=int, default=120)
    ap.add_argument("--poll", type=int, default=10)
    ap.add_argument("--shot-every", type=int, default=60)
    ap.add_argument("--max-shots", type=int, default=60)
    a = ap.parse_args()
    if a.menu_shot:
        return menu_shot(a)
    if not a.serial:
        ap.error("--serial is required")
    r = Run(a)
    try:
        r.main()
    except (ConnectionError, OSError) as e:
        r.note(f"aborted: {e}")
        r.finish()
    return 0


if __name__ == "__main__":
    sys.exit(main())

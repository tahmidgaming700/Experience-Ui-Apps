#!/usr/bin/env python3
"""Boot a kernel + initramfs in QEMU with OVMF (UEFI), take screenshots of the Plymouth splash and read
/run/altura/brand.json back over the serial console. Development tool, not part of the OS.

OVMF draws its own boot logo and publishes it in the ACPI BGRT table, and "-smbios type=1,..." sets the
DMI strings, so this exercises the real path: firmware -> kernel -> initramfs init-top -> altura-brandglass
-> plymouthd -> altura-glass theme.

  python3 qemu-splash-check.py --kernel vmlinuz --initrd initrd.img --out OUTDIR \
      [--ovmf-code OVMF_CODE_4M.fd --ovmf-vars OVMF_VARS_4M.fd] [--vendor V --product P] [--append "kernel args"]

Plymouth shows no graphical splash when a serial console is the console, so the command line carries
plymouth.ignore-serial-consoles (console=ttyS0 is needed for the shell).

No root filesystem is given (root=/dev/disk/by-label/ALTURA_NONE), so the initramfs waits for it (about 30 s)
with the splash on screen, then gives up and opens its shell on ttyS0; the script then prints brand.json, starts
plymouthd again and asks for a password to capture the prompt, then shows the shutdown splash.
Screenshots are PPM files converted to PNG when Pillow is available.
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time


def qmp_connect(path, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        try:
            s = socket.socket(socket.AF_UNIX)
            s.connect(path)
            f = s.makefile("rw")
            f.readline()
            f.write(json.dumps({"execute": "qmp_capabilities"}) + "\n")
            f.flush()
            f.readline()
            return s, f
        except OSError:
            time.sleep(0.2)
    raise RuntimeError("no QMP")


def qmp(f, cmd, **args):
    f.write(json.dumps({"execute": cmd, "arguments": args}) + "\n")
    f.flush()
    while True:
        line = f.readline()
        if not line:
            raise RuntimeError("QMP closed")
        msg = json.loads(line)
        if "return" in msg or "error" in msg:
            return msg


def to_png(ppm):
    try:
        from PIL import Image
    except ImportError:
        return ppm
    png = ppm[:-4] + ".png"
    Image.open(ppm).save(png)
    os.unlink(ppm)
    return png


class Serial:
    def __init__(self, path, log):
        end = time.time() + 30
        while True:
            try:
                self.s = socket.socket(socket.AF_UNIX)
                self.s.connect(path)
                break
            except OSError:
                if time.time() > end:
                    raise
                time.sleep(0.2)
        self.s.setblocking(False)
        self.buf = b""
        self.log = open(log, "wb")

    def pump(self):
        try:
            while True:
                d = self.s.recv(65536)
                if not d:
                    break
                self.buf += d
                self.log.write(d)
                self.log.flush()
        except BlockingIOError:
            pass

    def wait_for(self, token, timeout):
        end = time.time() + timeout
        start = len(self.buf)
        while time.time() < end:
            self.pump()
            if token.encode() in self.buf[start:] or token.encode() in self.buf[-4096:]:
                return True
            time.sleep(0.2)
        return False

    def send(self, line):
        self.s.setblocking(True)
        self.s.sendall(line.encode() + b"\n")
        self.s.setblocking(False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kernel", required=True)
    ap.add_argument("--initrd", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ovmf-code", default="/usr/share/OVMF/OVMF_CODE_4M.fd")
    ap.add_argument("--ovmf-vars", default="/usr/share/OVMF/OVMF_VARS_4M.fd")
    ap.add_argument("--vendor", default="Example Maker", help='"" keeps QEMU\'s own DMI strings')
    ap.add_argument("--product", default="Example Laptop 14")
    ap.add_argument("--seconds", type=int, default=300, help="give up when there is no initramfs shell by then")
    ap.add_argument("--shots", type=float, default=2.0, help="seconds between screenshots")
    ap.add_argument("--resolution", default="1280x800")
    ap.add_argument("--no-bgrt", action="store_true", help="legacy BIOS boot (SeaBIOS): no BGRT")
    ap.add_argument("--append", default="", help="extra kernel command line")
    ap.add_argument("--settle", type=float, default=3.0,
                    help="seconds to let Plymouth draw before the password/shutdown screenshots (TCG is slow)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="abg-qemu-")
    vars_copy = os.path.join(tmp, "vars.fd")
    shutil.copy(a.ovmf_vars, vars_copy)
    qmp_path, ser_path = os.path.join(tmp, "qmp"), os.path.join(tmp, "serial")
    w, h = a.resolution.split("x")
    cmd = ["qemu-system-x86_64", "-machine", "q35", "-m", "1536", "-smp", "2",
           "-display", "none", "-vga", "none", "-device", "bochs-display,xres=%s,yres=%s" % (w, h),
           "-smbios", "type=1,manufacturer=%s,product=%s" % (a.vendor, a.product),
           "-kernel", a.kernel, "-initrd", a.initrd,
           # no rootdelay=: /init sleeps for it before plymouthd starts; without it the initramfs waits
           # about 30 s for the missing root device with the splash on screen
           "-append", "quiet splash root=/dev/disk/by-label/ALTURA_NONE plymouth.ignore-serial-consoles console=tty1 "
                      "console=ttyS0,115200 %s" % a.append,
           "-qmp", "unix:%s,server=on,wait=off" % qmp_path,
           "-serial", "unix:%s,server=on,wait=off" % ser_path, "-no-reboot"]
    if a.no_bgrt:
        i = cmd.index("-vga")
        cmd[i:i + 4] = ["-vga", "std"]
    if not a.vendor:
        i = cmd.index("-smbios")
        del cmd[i:i + 2]
    if not a.no_bgrt:
        cmd[1:1] = ["-drive", "if=pflash,format=raw,readonly=on,file=" + a.ovmf_code,
                    "-drive", "if=pflash,format=raw,file=" + vars_copy]
    if os.path.exists("/dev/kvm"):
        cmd[1:1] = ["-enable-kvm", "-cpu", "host"]
    print(" ".join(cmd))
    q = subprocess.Popen(cmd)
    try:
        s, f = qmp_connect(qmp_path)
        ser = Serial(ser_path, os.path.join(a.out, "serial.log"))
        t0 = time.time()
        n = 0
        shots = []
        # screenshots until the initramfs shell appears
        while True:
            ser.pump()
            if b"(initramfs)" in ser.buf:
                break
            if q.poll() is not None:
                raise RuntimeError("QEMU exited")
            if b"System halted" in ser.buf or b"Halting automatically" in ser.buf:
                raise RuntimeError("the guest halted")
            if time.time() - t0 > a.seconds:
                raise RuntimeError("timeout")
            p = os.path.join(a.out, "boot-%03d.ppm" % n)
            qmp(f, "screendump", filename=p)
            shots.append(p)
            n += 1
            time.sleep(a.shots)
        print("initramfs shell after %.0f s, %d screenshots" % (time.time() - t0, n))
        ser.send("")
        ser.wait_for("(initramfs)", 10)
        ser.send("echo BRANDJSON-BEGIN; cat /run/altura/brand.json; echo BRANDJSON-END; ls -l /run/altura/plymouth; "
                 "ls /sys/firmware/acpi/bgrt; cat /proc/cmdline; ls /dev/dri /dev/fb* ; "
                 "[ -f /run/plymouth-debug.log ] && grep -v -E 'event-loop|ply-boot-client|on_boot_output|details/plugin|update_status|ply-terminal|ply-key-file' "
                 "/run/plymouth-debug.log | grep -v -E '^.{0,14}$' | head -n 400; echo DEBUG-END")
        ser.wait_for("BRANDJSON-END", 20)
        ser.wait_for("DEBUG-END", 60)
        time.sleep(1)
        ser.pump()
        text = ser.buf.decode("utf-8", "replace")
        js = text[text.rfind("BRANDJSON-BEGIN"):]
        js = js[js.find("{"):js.find("BRANDJSON-END")]
        js = js[:js.rfind("}") + 1]
        try:
            brand = json.loads(js)
            with open(os.path.join(a.out, "brand.json"), "w") as fo:
                json.dump(brand, fo, indent=2)
            print(json.dumps(brand, indent=2))
        except ValueError:
            print("could not parse brand.json from the serial log")
        # password prompt and shutdown splash, from the initramfs shell
        ser.send("plymouthd --mode=boot --attach-to-session --pid-file=/run/plymouth/pid; plymouth --show-splash; "
                 "/usr/libexec/altura/altura-splash-label; sleep 4; "
                 "(plymouth ask-for-password --prompt='Please unlock disk nvme0n1p3_crypt' >/dev/null 2>&1 &); "
                 "sleep 2; echo PROMPT-UP")
        ser.wait_for("PROMPT-UP", 60)
        time.sleep(a.settle)
        for i in range(3):
            p = os.path.join(a.out, "password-%d.ppm" % i)
            qmp(f, "screendump", filename=p)
            shots.append(p)
            time.sleep(1)
        # type a few characters into the prompt? The prompt reads from the VT, not from ttyS0: send keys
        for key in ("a", "b", "c", "d", "e"):
            qmp(f, "send-key", keys=[{"type": "qcode", "data": key}])
            time.sleep(0.3)
        time.sleep(max(1.0, a.settle / 3))
        p = os.path.join(a.out, "password-typed.ppm")
        qmp(f, "screendump", filename=p)
        shots.append(p)
        ser.send("plymouth --quit; sleep 1; plymouthd --mode=shutdown --pid-file=/run/plymouth/pid; "
                 "plymouth --show-splash; echo SHUTDOWN-UP")
        ser.wait_for("SHUTDOWN-UP", 60)
        time.sleep(a.settle)
        for i in range(2):
            p = os.path.join(a.out, "shutdown-%d.ppm" % i)
            qmp(f, "screendump", filename=p)
            shots.append(p)
            time.sleep(1.5)
        ser.send("plymouth --quit")
        time.sleep(1)
        qmp(f, "quit")
    finally:
        try:
            q.wait(timeout=20)
        except subprocess.TimeoutExpired:
            q.kill()
    for p in shots:
        if os.path.exists(p):
            to_png(p)
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()

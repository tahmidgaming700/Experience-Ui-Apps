#!/usr/bin/env bash
#
# Boot an Experience Desktop OS ISO in QEMU (headless) and grade how far it gets.
#
#   boottest.sh --iso ExperienceDesktopOS-<version>-x86_64.iso --out DIR [--accel auto|kvm|tcg]
#               [--mem MiB] [--smp N] [--vga std|virtio] [--extra "KEY=VALUE ..."] [--deadline SECONDS]
#               [--menu-shots]
#
# The kernel and initrd are taken from the ISO and booted with the live entry's command line plus a
# serial console, so no boot menu interaction is needed; the ISO itself is the CD-ROM the initrd
# searches for system.sfs. The boot menus (isolinux, GRUB, shim) are therefore NOT part of the graded
# boot. With --menu-shots, the ISO is first started from the CD-ROM twice, with SeaBIOS (isolinux menu)
# and with OVMF (UEFI: shim, GRUB menu) when OVMF is installed, only to take a screenshot of each menu
# (DIR/screens/menu-bios.png, menu-uefi.png; informational, they never change the result). Android's console shell (androidboot.enable_console=1, available because the
# base is a userdebug build) is used to query Android. No adb, nothing is installed into the guest.
#
# Writes DIR/boot-test.json, DIR/boot-test.md, DIR/serial.log, DIR/qemu.log, DIR/logcat.txt,
# DIR/dmesg.txt, DIR/boot-errors.txt, DIR/anr-and-crashes.txt, DIR/getprop.txt and DIR/screens/*.png.
# Exit status: 0 when, after sys.boot_completed=1, the shell is the resumed activity, its window has the
# input focus and adb over the network asks for authorization (the guest's TCP 5555 is forwarded to a free
# host port for that check); 1 otherwise (the files are written either way).
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ISO="" OUT="" ACCEL=auto MEM=4096 SMP=4 VGA=std EXTRA="" DEADLINE="" MENUS=0
while [[ $# -gt 0 ]]; do
  case $1 in
    --iso) ISO=$2; shift 2 ;;
    --out) OUT=$2; shift 2 ;;
    --accel) ACCEL=$2; shift 2 ;;
    --mem) MEM=$2; shift 2 ;;
    --smp) SMP=$2; shift 2 ;;
    --vga) VGA=$2; shift 2 ;;
    --extra) EXTRA=$2; shift 2 ;;
    --deadline) DEADLINE=$2; shift 2 ;;
    --menu-shots) MENUS=1; shift ;;
    -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
    *) echo "boottest: unknown argument $1" >&2; exit 2 ;;
  esac
done
[[ -f $ISO && -n $OUT ]] || { echo "usage: boottest.sh --iso ISO --out DIR" >&2; exit 2; }
command -v qemu-system-x86_64 >/dev/null || { echo "boottest: qemu-system-x86_64 missing" >&2; exit 2; }
command -v xorriso >/dev/null || { echo "boottest: xorriso missing" >&2; exit 2; }
ISO=$(realpath "$ISO"); mkdir -p "$OUT"; OUT=$(realpath "$OUT")
RUN=$(mktemp -d "${TMPDIR:-/tmp}/edos-boot.XXXXXX")
QPID=""
cleanup() {
  if [[ -n $QPID ]] && kill -0 "$QPID" 2>/dev/null; then kill "$QPID" 2>/dev/null || true; sleep 2; kill -9 "$QPID" 2>/dev/null || true; fi
  rm -rf "$RUN"
}
trap cleanup EXIT

if [[ $ACCEL == auto ]]; then
  if [[ -r /dev/kvm && -w /dev/kvm ]]; then ACCEL=kvm; else ACCEL=tcg; fi
fi
if [[ $ACCEL == kvm ]]; then
  CPU=(-cpu host -accel kvm); DEADLINE=${DEADLINE:-1500}; SHELL_BUDGET=600; BOOT_BUDGET=600; SETTLE=180
else
  # software emulation is 10-50x slower: everything gets longer budgets
  CPU=(-cpu max -accel "tcg,thread=multi"); DEADLINE=${DEADLINE:-5400}; SHELL_BUDGET=3000; BOOT_BUDGET=2400; SETTLE=600
fi

# --- boot menu screenshots (informational) ----------------------------------------------------------
menu_shot() {   # name, firmware args...
  local name=$1; shift
  local wait=25; [[ $ACCEL == tcg ]] && wait=90
  rm -f "$RUN/menu.sock"
  qemu-system-x86_64 -machine q35 "${CPU[@]}" -m 2048 -smp 2 "$@" \
    -drive file="$ISO",media=cdrom,readonly=on,if=none,id=mcd -device ide-cd,drive=mcd,bus=ide.0,bootindex=0 \
    -vga std -display none -net none -qmp "unix:$RUN/menu.sock,server=on,wait=off" -monitor none -no-reboot \
    >>"$OUT/menus.log" 2>&1 &
  local mpid=$!
  for _ in $(seq 1 60); do [[ -S $RUN/menu.sock ]] && break; sleep 0.5; done
  timeout $((wait + 120)) python3 "$HERE/boottest.py" --menu-shot "$name" --menu-wait "$wait" --qmp "$RUN/menu.sock" \
    --out "$OUT" >>"$OUT/menus.log" 2>&1 || echo "menu $name: driver failed" >>"$OUT/menus.log"
  sleep 1; kill "$mpid" 2>/dev/null || true; wait "$mpid" 2>/dev/null || true
}
if [[ $MENUS == 1 ]]; then
  : > "$OUT/menus.log"
  menu_shot bios
  code=""; vars=""
  for c in /usr/share/OVMF/OVMF_CODE_4M.fd /usr/share/OVMF/OVMF_CODE.fd /usr/share/ovmf/OVMF.fd; do
    [[ -f $c ]] && { code=$c; break; }
  done
  for v in /usr/share/OVMF/OVMF_VARS_4M.fd /usr/share/OVMF/OVMF_VARS.fd; do [[ -f $v ]] && { vars=$v; break; }; done
  if [[ -n $code && -n $vars && $code != */OVMF.fd ]]; then
    cp "$vars" "$RUN/vars.fd"
    menu_shot uefi -drive if=pflash,format=raw,readonly=on,file="$code" -drive if=pflash,format=raw,file="$RUN/vars.fd"
  elif [[ -n $code ]]; then
    menu_shot uefi -bios "$code"
  else
    echo "menu uefi: no OVMF firmware installed, skipped" >>"$OUT/menus.log"
  fi
fi

timeout 300 xorriso -osirrox on -indev "$ISO" -extract /kernel "$RUN/kernel" -extract /initrd.img "$RUN/initrd.img" \
  >/dev/null 2>&1 || { echo "boottest: cannot extract kernel/initrd from the ISO" >&2; exit 2; }

# The ISO's default entry is "Experience Desktop OS <version> (Live)": root=/dev/ram0 quiet SRC= DATA= PC_MODE=1.
# For QEMU's emulated VGA (no GPU acceleration) HWACCEL=0 is added, like the ISO's VM menu entry, and
# "quiet" is dropped so the kernel banner reaches the serial log. Serial console: ttyS0.
CMDLINE="root=/dev/ram0 SRC= DATA= PC_MODE=1 HWACCEL=0 console=tty0 console=ttyS0,115200 androidboot.console=ttyS0 androidboot.enable_console=1 $EXTRA"
CMDLINE=${CMDLINE% }
case $VGA in
  std) VGADEV=(-vga std) ;;
  virtio) VGADEV=(-vga none -device virtio-vga) ;;
  *) echo "boottest: --vga std|virtio" >&2; exit 2 ;;
esac

ADBPORT=$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
qemu-system-x86_64 -version > "$OUT/qemu-version.txt"
echo "$CMDLINE" > "$OUT/cmdline.txt"
qemu-system-x86_64 -machine q35 "${CPU[@]}" -m "$MEM" -smp "$SMP" \
  -kernel "$RUN/kernel" -initrd "$RUN/initrd.img" -append "$CMDLINE" \
  -drive file="$ISO",media=cdrom,readonly=on,if=none,id=cd0 -device ide-cd,drive=cd0,bus=ide.0 \
  "${VGADEV[@]}" -display none -nic "user,model=e1000,hostfwd=tcp:127.0.0.1:$ADBPORT-:5555" \
  -device qemu-xhci -device usb-tablet -device usb-kbd \
  -serial "unix:$RUN/serial.sock,server=on,wait=off" -qmp "unix:$RUN/qmp.sock,server=on,wait=off" \
  -monitor none -no-reboot >"$OUT/qemu.log" 2>&1 &
QPID=$!
for _ in $(seq 1 60); do [[ -S $RUN/serial.sock && -S $RUN/qmp.sock ]] && break; sleep 0.5; done

set +e
timeout $((DEADLINE + 300)) python3 "$HERE/boottest.py" --serial "$RUN/serial.sock" --qmp "$RUN/qmp.sock" --out "$OUT" \
  --accel "$ACCEL" --cmdline "$CMDLINE" --deadline "$DEADLINE" --shell-budget "$SHELL_BUDGET" \
  --boot-budget "$BOOT_BUDGET" --settle "$SETTLE" --adb-port "$ADBPORT"
rc=$?
set -e
[[ $rc == 0 ]] || echo "boottest: driver exited with $rc" >&2

python3 - "$OUT" "$(basename "$ISO")" <<'EOF'
import json, os, re, sys
out, iso = sys.argv[1], sys.argv[2]
p = os.path.join(out, "boot-test.json")
if not os.path.exists(p):
    json.dump({"passed": False, "summary": "driver produced no result", "milestones": {}}, open(p, "w"))
r = json.load(open(p))
ms = r.get("milestones", {})
names = {"kernel_booted": "Kernel booted (banner on the serial console)",
         "initrd_found_system": "initrd found and mounted system.sfs",
         "android_init": "Android init started (root console shell answered)",
         "boot_completed": "sys.boot_completed=1",
         "shell_resumed": "Resumed activity is Experience Desktop (com.experience.desktopos)",
         "shell_focused": "Experience Desktop's window has the input focus"}
A = r.get("android", {})
adb = A.get("adb", {})
ver = (A.get("props") or {}).get("ro.experience.desktop.version") or ""
if not ver:
    m = re.search(r"ExperienceDesktopOS-([0-9.]+)-x86_64", iso)
    ver = m.group(1) if m else ""
lines = [f"# Experience Desktop OS {ver} - QEMU boot test".replace("  ", " "), "",
         f"Result: **{'PASS' if r.get('passed') else 'FAIL'}** after {r.get('elapsed_seconds', '?')} s "
         f"(QEMU, {r.get('accel', '?')}; emulated VGA without GPU acceleration).", "",
         "| Milestone | Reached | At (s) |", "|---|---|---|"]
for k, label in names.items():
    lines.append(f"| {label} | {'yes' if ms.get(k) else 'no'} | {r.get('milestone_seconds', {}).get(k, '')} |")
lines.append(f"| adb over the network asks for authorization (ro.adb.secure=1; TCP 5555 answers AUTH or is closed) | "
             f"{'yes' if r.get('checks', {}).get('adb_auth_required') else 'no'} | |")
lines.append(f"| Experience Updater is installed as a system app (pm list packages -s) | "
             f"{'yes' if r.get('checks', {}).get('updater_system_app') else 'no'} | |")
shots = r.get("screens", [])
last = next((s for s in reversed(shots) if s.get("tag") == "final"), shots[-1] if shots else {})
lines += ["", f"Kernel command line: `{r.get('cmdline', '')}`", "",
          f"Final screenshot: `{last.get('file', '')}` (lit pixels {(last.get('stats') or {}).get('lit_ratio', '?')})",
          f"Resumed activity: `{A.get('resumed_activity', '')}`", f"SELinux: `{A.get('selinux', '')}`",
          f"system_server starts during this boot: `{A.get('system_server_starts', '')}`"
          + (" (it restarted; see boot-errors.txt and the crash log in boot-test.json)"
             if A.get('system_server_starts', '1') not in ('', '1') else ""),
          f"Focused window at the end: `{A.get('window', '').splitlines()[0] if A.get('window') else ''}`",
          f"adb: `{adb}`", ""]
menus = r.get("menus") or {}
if menus:
    lines.append("Boot menus (informational; the graded boot above starts the kernel directly, not through them): "
                 + ", ".join(f"{k} `{m.get('file') or m.get('error') or 'no screenshot'}`" for k, m in sorted(menus.items())))
    lines.append("")
if any(s.get("tag") == "window_open" for s in shots):
    lines += ["After grading, Settings was opened once to show an app window: `"
              + next(s["file"] for s in shots if s.get("tag") == "window_open") + "` (informational).", ""]
lines += ["This is a virtual machine run on a CI runner. Nothing here was tested on a real PC."]
open(os.path.join(out, "boot-test.md"), "w").write("\n".join(lines) + "\n")
print("\n".join(lines))
sys.exit(0 if r.get("passed") else 1)
EOF

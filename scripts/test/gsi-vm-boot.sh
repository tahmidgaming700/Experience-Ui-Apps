#!/usr/bin/env bash
# shellcheck disable=SC2054  # QEMU option values contain commas inside array elements
# Boot attempt of the Experience UI GSI in a virtual machine, graded by milestones.
#
#   gsi-vm-boot.sh utm-control --utm DIR --out DIR [--timeout-min N]
#   gsi-vm-boot.sh utm-gsi     --utm DIR --gsi SYSTEM.img --out DIR [--timeout-min N]
#   gsi-vm-boot.sh a11-gsi     --a11 DIR --gsi SYSTEM.img --out DIR [--timeout-min N]
#
# utm-control  The LineageOS UTM VM exactly as shipped (its kernel, ramdisks, bootconfig,
#              super, userdata disk), started the way its GRUB menu does, but with
#              qemu-system-aarch64 -kernel/-initrd instead of UEFI + GRUB. This shows how
#              far the unmodified VM gets under this harness; a GSI run on the same VM
#              can only be read against it. It says nothing about scenario a11-gsi, which
#              uses a different kernel, machine type and device tree.
# utm-gsi      Same VM, same kernel/ramdisks/vendor, with the GSI attached read-only as
#              a third virtio disk and androidboot.fstab_suffix=virtio.gsi.vdc, which is
#              the VM's own "Boot GSI from /dev/block/vdc" GRUB entry: its first-stage
#              init mounts /dev/block/vdc as /system instead of the 'system' partition
#              in super.
# a11-gsi      Google's Android 11 arm64 emulator kernel (kernel-ranchu), ramdisk and
#              vendor image (--a11 = the unzipped arm64-v8a directory) with the GSI as
#              the system disk. The fstab is handed over in the device tree.
#
# a11-gsi takes --vendor-fixup with a comma separated list (default: none, vendor untouched).
# The fixups edit a working copy of the reference VENDOR image; the GSI is never modified.
#   drop-32bit-selftest  The emulator vendor is arm64-only but its init script starts
#                        /vendor/bin/boringssl_self_test32 whenever the system declares 32-bit
#                        ABIs (the GSI does); Android 11 init reboots when that binary is
#                        missing. Deletes /vendor/etc/init/boringssl_self_test.rc.
#   no-logical-fstab     /vendor/etc/fstab.ranchu lists system/vendor/product/system_ext as
#                        logical partitions of a super partition. This harness has no super
#                        (plain virtio disks), so vold aborts on those lines. Removes them.
#
# --utm DIR is the output directory of utm-extract.sh. The GSI image must be the raw
# ext4 system image; it is attached read-only and its SHA-256 is taken before and after
# the run, so the bytes under test are the released bytes.
#
# The result is never "boots / does not boot". grade-boot-log.py reports the highest
# milestone (M1 kernel banner ... M8 sys.boot_completed=1) with the log line that proves
# it and the lines that explain why the run stopped. Everything runs under QEMU TCG
# (software emulation of arm64; GitHub runners have no arm64 KVM), which is slow: a
# timeout before M8 is a time limit, not a failure of the image.
#
# Every scenario boots with androidboot.selinux=permissive: SELinux denials are logged,
# not enforced. A milestone reached this way does not show that the policy works when
# enforcing (which is how a user build runs); the grader counts the 'avc: denied' lines.
#
# Exit status: 0 when the run was carried out and graded (whatever the milestone),
# 3 when QEMU exited without writing anything to the serial log (the guest never
# started; the run is still graded, as M0), other non-zero values when the harness
# itself could not run.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
die() { echo "gsi-vm-boot: $*" >&2; exit 2; }

[[ $# -ge 1 ]] || die "usage: gsi-vm-boot.sh utm-control|utm-gsi|a11-gsi [--utm DIR] [--a11 DIR] [--gsi IMG] --out DIR [--timeout-min N] [--vendor-fixup none|drop-32bit-selftest,no-logical-fstab]"
SCENARIO="$1"; shift
UTM="" A11="" GSI="" OUT="" TIMEOUT_MIN=25 SMP=4 MEM=4096 CPU="" VENDOR_FIXUP=none
while [[ $# -gt 0 ]]; do
  case "$1" in
    --utm) UTM="$2"; shift 2 ;;
    --a11) A11="$2"; shift 2 ;;
    --gsi) GSI="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --timeout-min) TIMEOUT_MIN="$2"; shift 2 ;;
    --smp) SMP="$2"; shift 2 ;;
    --mem) MEM="$2"; shift 2 ;;
    --cpu) CPU="$2"; shift 2 ;;
    --vendor-fixup) VENDOR_FIXUP="$2"; shift 2 ;;
    *) die "unknown option $1" ;;
  esac
done
[[ -n "$OUT" ]] || die "--out is required"
[[ "$TIMEOUT_MIN" =~ ^[0-9]+$ ]] || die "--timeout-min must be a number"
for tool in qemu-system-aarch64 qemu-img python3; do
  command -v "$tool" >/dev/null || die "$tool not found"
done
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
# Scratch space for disk images (overlays, userdata, the vendor working copy). It lives
# inside --out only for lack of a better place and is removed on EVERY exit, including a
# failure or a cancelled step, so that no disk image is left where results get uploaded.
WORK="$OUT/work"
QPID=""
cleanup() {
  if [[ -n "$QPID" ]] && kill -0 "$QPID" 2>/dev/null; then
    kill "$QPID" 2>/dev/null || true
    wait "$QPID" 2>/dev/null || true
  fi
  rm -rf "$WORK"
}
trap cleanup EXIT
trap 'exit 143' TERM INT HUP
rm -rf "$WORK"
mkdir -p "$WORK"
LOG="$OUT/serial.log"
: > "$LOG"

GSI_UUID="" GSI_SHA_BEFORE="" GSI_BUILD=""
if [[ "$SCENARIO" != utm-control ]]; then
  [[ -f "$GSI" ]] || die "--gsi SYSTEM.img is required for $SCENARIO"
  GSI="$(realpath "$GSI")"
  command -v dumpe2fs >/dev/null || die "dumpe2fs (e2fsprogs) not found"
  GSI_UUID="$(dumpe2fs -h "$GSI" 2>/dev/null | sed -n 's/^Filesystem UUID: *//p')"
  [[ -n "$GSI_UUID" ]] || die "$GSI is not a raw ext4 image"
  GSI_SHA_BEFORE="$(sha256sum "$GSI" | cut -d' ' -f1)"
  GSI_BUILD="$(debugfs -R "cat /system/build.prop" "$GSI" 2>/dev/null | sed -n 's/^ro\.experience\.build\.number=//p' | head -1)"
  echo "GSI under test: $GSI (build ${GSI_BUILD:-unknown}, ext4 UUID $GSI_UUID, sha256 $GSI_SHA_BEFORE)"
fi

QEMU_VERSION="$(qemu-system-aarch64 --version | head -1)"
ACCEL="tcg,thread=multi"
QEMU=(qemu-system-aarch64 -accel "$ACCEL" -smp "$SMP" -m "$MEM" -display none -monitor none -no-reboot
      -serial "file:$LOG")
SYSTEM_DEV="" TITLE="" MACHINE="virt" NOTES=()

case "$SCENARIO" in
  utm-control|utm-gsi)
    [[ -f "$UTM/kernel" && -f "$UTM/initrd.img" && -f "$UTM/cmdline.txt" ]] || die "--utm must be the output of utm-extract.sh"
    UTM="$(realpath "$UTM")"
    for d in vda vdb; do
      [[ -f "$UTM/disks/$d.qcow2" ]] || die "$UTM/disks/$d.qcow2 missing"
      # Copy-on-write overlay: the VM's own disks are never written to.
      rm -f "$WORK/$d.overlay.qcow2"
      qemu-img create -q -f qcow2 -b "$UTM/disks/$d.qcow2" -F qcow2 "$WORK/$d.overlay.qcow2"
    done
    CPU="${CPU:-max}"
    MACHINE="virt"
    # What GRUB builds: boot cmdline + vendor_boot cmdline + dynamic part. console=ttyAMA0 is
    # GRUB's "Serial console function: dmesg" choice, androidboot.selinux=permissive its
    # "SELinux permissive" switch.
    CMDLINE="$(cat "$UTM/cmdline.txt") androidboot.theme=0 console=ttyAMA0 androidboot.selinux=permissive"
    INITRD="$UTM/initrd.img"
    QEMU+=(-M "$MACHINE" -cpu "$CPU" -kernel "$UTM/kernel"
           -drive "if=none,id=vda,file=$WORK/vda.overlay.qcow2,format=qcow2" -device virtio-blk-pci,drive=vda
           -drive "if=none,id=vdb,file=$WORK/vdb.overlay.qcow2,format=qcow2" -device virtio-blk-pci,drive=vdb)
    if [[ "$SCENARIO" == utm-gsi ]]; then
      TITLE="A: LineageOS UTM VM (its kernel, ramdisks and vendor) with the GSI as /system"
      # Android 11 init does not read bootconfig (added in Android 12), so the VM's
      # bootconfig entries are repeated on the kernel command line for the GSI's init.
      MIRROR="$(grep -v '^[[:space:]]*$' "$UTM/bootconfig.txt" | tr '\n' ' ')"
      # ignore_loglevel: see the a11-gsi scenario (the GSI lowers the console log level itself).
      CMDLINE="$CMDLINE androidboot.fstab_suffix=virtio.gsi.vdc ignore_loglevel $MIRROR"
      QEMU+=(-drive "if=none,id=vdc,file=$GSI,format=raw,readonly=on" -device virtio-blk-pci,drive=vdc)
      SYSTEM_DEV="vdc"
      NOTES+=("GSI attached read-only as the third virtio disk (/dev/block/vdc); selected with androidboot.fstab_suffix=virtio.gsi.vdc, the VM's own 'Boot GSI from /dev/block/vdc' entry"
              "the VM's bootconfig entries are also passed on the kernel command line, because Android 11 init cannot read bootconfig")
    else
      TITLE="Control: unmodified LineageOS UTM VM"
      # The VM's own system is a logical partition (a dm-N device whose number is not known
      # in advance): the grader takes it from init's "__mount(source=...,target=/system" line.
      SYSTEM_DEV="auto"
      NOTES+=("no GSI involved: the VM's own system from its super partition")
    fi
    # romfile= (empty): no PXE option ROM. The harness never network-boots, and the default
    # efi-virtio.rom comes from the separate ipxe-qemu package, without which QEMU will not start.
    QEMU+=(-device virtio-rng-pci -device virtio-gpu-pci -netdev user,id=n0 -device virtio-net-pci,netdev=n0,romfile=
           -device qemu-xhci -device usb-kbd -device usb-tablet)
    NOTES+=("direct kernel boot (-kernel/-initrd) with the kernel, ramdisks, command line and bootconfig taken from the VM's boot and vendor_boot partitions; UEFI and GRUB are bypassed"
            "UTM would use Apple's Hypervisor and virtio-gpu-gl; here: TCG, virtio-gpu without GL, no display")
    ;;
  a11-gsi)
    [[ -f "$A11/kernel-ranchu" && -f "$A11/ramdisk.img" && -f "$A11/vendor.img" ]] || die "--a11 must be the unzipped arm64-v8a emulator image directory"
    command -v dtc >/dev/null || die "dtc (device-tree-compiler) not found"
    command -v mke2fs >/dev/null || die "mke2fs not found"
    A11="$(realpath "$A11")"
    TITLE="B: Android 11 emulator kernel + ramdisk + vendor with the GSI as /system"
    CPU="${CPU:-cortex-a72}"
    MACHINE="virt,gic-version=2"
    # Disk order = /dev/block/vd[a-d]: system (the GSI), vendor,
    # userdata (vendor/etc/fstab.ranchu mounts /dev/block/vdc on /data), metadata.
    rm -f "$WORK/userdata.img" "$WORK/metadata.img" "$WORK/vendor.overlay.qcow2"
    truncate -s 2G "$WORK/userdata.img"
    mke2fs -q -F -t ext4 -O encrypt,quota,verity "$WORK/userdata.img" 2>/dev/null || mke2fs -q -F -t ext4 "$WORK/userdata.img"
    truncate -s 16M "$WORK/metadata.img"
    mke2fs -q -F -t ext4 "$WORK/metadata.img"
    # The emulator's vendor.img is a GPT disk image holding one 'vendor' partition. Android 11
    # first-stage init looks block devices up by GPT partition name, not by "vdb1", so the
    # ext4 partition is copied out byte for byte and attached as a whole disk (/dev/block/vdb).
    head -c 1048576 "$A11/vendor.img" > "$WORK/vendor-head.bin"
    read -r VOFF VLEN < <(python3 -I "$HERE/utm-info.py" gpt "$WORK/vendor-head.bin" "$(stat -c %s "$A11/vendor.img")" | python3 -I -c '
import json, sys
parts = [p for p in json.load(sys.stdin)["partitions"] if p["name"] == "vendor"]
print(parts[0]["offset"], parts[0]["size"]) if parts else print(0, 0)')
    if [[ "$VLEN" -gt 0 ]]; then
      dd if="$A11/vendor.img" of="$WORK/vendor.raw" bs=1M iflag=skip_bytes,count_bytes skip="$VOFF" count="$VLEN" status=none
    else
      cp "$A11/vendor.img" "$WORK/vendor.raw"   # already a bare filesystem image
    fi
    # Fixups edit the working COPY of the reference vendor (never the GSI): see the header.
    for fix in ${VENDOR_FIXUP//,/ }; do
      case "$fix" in
        none) ;;
        drop-32bit-selftest)
          command -v debugfs >/dev/null || die "debugfs not found"
          debugfs -w -R "rm /etc/init/boringssl_self_test.rc" "$WORK/vendor.raw" >/dev/null 2>&1
          if debugfs -R "stat /etc/init/boringssl_self_test.rc" "$WORK/vendor.raw" 2>/dev/null | grep -q '^Inode:'; then
            die "could not remove /etc/init/boringssl_self_test.rc from the vendor copy"
          fi
          NOTES+=("vendor fixture edited: /vendor/etc/init/boringssl_self_test.rc removed from the working copy of the emulator vendor image, because that arm64-only vendor has no /vendor/bin/boringssl_self_test32 while the GSI declares 32-bit ABIs, which makes Android 11 init reboot with 'boringssl-self-check-failed' (see the run with the unmodified vendor)")
          ;;
        no-logical-fstab)
          command -v debugfs >/dev/null || die "debugfs not found"
          debugfs -R "cat /etc/fstab.ranchu" "$WORK/vendor.raw" 2>/dev/null > "$WORK/fstab.ranchu.orig"
          [[ -s "$WORK/fstab.ranchu.orig" ]] || die "vendor copy has no /etc/fstab.ranchu"
          grep -Ev '^[[:space:]]*[^#[:space:]]+[[:space:]]+/(system|vendor|product|system_ext)[[:space:]].*logical' \
            "$WORK/fstab.ranchu.orig" > "$WORK/fstab.ranchu"
          cp "$WORK/fstab.ranchu.orig" "$OUT/fstab.ranchu.original"
          cp "$WORK/fstab.ranchu" "$OUT/fstab.ranchu.used"
          debugfs -w "$WORK/vendor.raw" >/dev/null 2>&1 <<EOF
rm /etc/fstab.ranchu
write $WORK/fstab.ranchu /etc/fstab.ranchu
sif /etc/fstab.ranchu mode 0100644
ea_set /etc/fstab.ranchu security.selinux u:object_r:vendor_configs_file:s0
EOF
          debugfs -R "cat /etc/fstab.ranchu" "$WORK/vendor.raw" 2>/dev/null | cmp -s - "$WORK/fstab.ranchu" \
            || die "could not replace /etc/fstab.ranchu in the vendor copy"
          NOTES+=("vendor fixture edited: the four dynamic-partition ('logical') lines for system, vendor, product and system_ext were removed from the working copy's /vendor/etc/fstab.ranchu, because this harness attaches system and vendor as plain virtio disks and has no super partition; with those lines the GSI's vold aborts with 'could not find logical partition system'")
          ;;
        *) die "unknown --vendor-fixup '$fix' (none | drop-32bit-selftest | no-logical-fstab, comma separated)" ;;
      esac
    done
    [[ "$VENDOR_FIXUP" == none ]] || TITLE="$TITLE (vendor fixture edited: $VENDOR_FIXUP)"
    qemu-img create -q -f qcow2 -b "$WORK/vendor.raw" -F raw "$WORK/vendor.overlay.qcow2"
    DISKS=(-drive "if=none,id=vda,file=$GSI,format=raw,readonly=on" -device virtio-blk-pci,drive=vda
           -drive "if=none,id=vdb,file=$WORK/vendor.overlay.qcow2,format=qcow2" -device virtio-blk-pci,drive=vdb
           -drive "if=none,id=vdc,file=$WORK/userdata.img,format=raw" -device virtio-blk-pci,drive=vdc
           -drive "if=none,id=vdd,file=$WORK/metadata.img,format=raw" -device virtio-blk-pci,drive=vdd)
    # romfile= (empty): see the UTM scenarios.
    EXTRA=(-device virtio-rng-pci -device virtio-gpu-pci -netdev user,id=n0 -device virtio-net-pci,netdev=n0,romfile=)
    # The emulator ramdisk has no fstab; first-stage init reads it from the device tree.
    qemu-system-aarch64 -M "$MACHINE,dumpdtb=$WORK/virt.dtb" -cpu "$CPU" -smp "$SMP" -m "$MEM" -display none \
      "${DISKS[@]}" "${EXTRA[@]}" > "$OUT/qemu-dumpdtb.log" 2>&1 || true
    [[ -s "$WORK/virt.dtb" ]] || { head -20 "$OUT/qemu-dumpdtb.log" >&2; die "could not dump the QEMU virt device tree (see qemu-dumpdtb.log)"; }
    dtc -q -I dtb -O dts -o "$WORK/virt.dts" "$WORK/virt.dtb"
    cat >> "$WORK/virt.dts" <<'EOF'

/ {
	firmware {
		android {
			compatible = "android,firmware";
			fstab {
				compatible = "android,fstab";
				system {
					compatible = "android,system";
					dev = "/dev/block/vda";
					type = "ext4";
					mnt_flags = "ro";
					fsmgr_flags = "wait";
					status = "ok";
				};
				vendor {
					compatible = "android,vendor";
					dev = "/dev/block/vdb";
					type = "ext4";
					mnt_flags = "ro";
					fsmgr_flags = "wait";
					status = "ok";
				};
				metadata {
					compatible = "android,metadata";
					dev = "/dev/block/vdd";
					type = "ext4";
					mnt_flags = "noatime,nosuid,nodev";
					fsmgr_flags = "wait";
					status = "ok";
				};
			};
		};
	};
};
EOF
    dtc -q -I dts -O dtb -o "$WORK/android.dtb" "$WORK/virt.dts"
    cp "$WORK/virt.dts" "$OUT/device-tree.dts"
    # ignore_loglevel: the GSI's own rw-system.sh runs "dmesg -n 1" during post-fs, which would
    # silence the serial console from then on; this kernel switch keeps the log visible.
    CMDLINE="console=ttyAMA0 androidboot.console=ttyAMA0 androidboot.hardware=ranchu androidboot.selinux=permissive printk.devkmsg=on loglevel=7 ignore_loglevel"
    INITRD="$A11/ramdisk.img"
    QEMU+=(-M "$MACHINE" -cpu "$CPU" -kernel "$A11/kernel-ranchu" -dtb "$WORK/android.dtb" "${DISKS[@]}" "${EXTRA[@]}")
    SYSTEM_DEV="vda"
    NOTES+=("kernel-ranchu, ramdisk.img and vendor.img from Google's Android 11 (API 30) arm64 emulator image; the emulator's own system.img is not used"
            "plain qemu-system-aarch64 -M virt instead of the Android Emulator: it has none of the emulator's goldfish devices or host GPU, which this vendor's HALs (hwcomposer, sensors, radio) are written for; the kernel log does not carry their abort messages (those go to logcat, which is not captured)"
            "fstab for system (/dev/block/vda = the GSI), vendor (/dev/block/vdb = the ext4 partition copied out of the emulator's GPT-wrapped vendor.img) and metadata passed in the device tree; fresh empty 2 GiB userdata on /dev/block/vdc")
    ;;
  *) die "unknown scenario '$SCENARIO'" ;;
esac

[[ " $CMDLINE " == *" androidboot.selinux=permissive "* ]] || die "internal error: the command line is expected to carry androidboot.selinux=permissive"
NOTES+=("SELinux is permissive (androidboot.selinux=permissive on the kernel command line): denials are logged, not enforced; the milestones do not show that the policy works when enforcing")
QEMU+=(-initrd "$INITRD" -append "$CMDLINE")
printf '%s\n' "$CMDLINE" > "$OUT/cmdline.txt"
printf '%q ' "${QEMU[@]}" > "$OUT/qemu-command.txt"; echo >> "$OUT/qemu-command.txt"
echo "== $TITLE"
echo "   $QEMU_VERSION, -cpu $CPU, -smp $SMP, -m $MEM, accel $ACCEL, timeout ${TIMEOUT_MIN} min"

# A log line starts with one or more [bracketed] fields (timestamp, task id), optionally
# after a shell prompt. The stop conditions match init's own lines only, the same way
# grade-boot-log.py does, so that a quoted string elsewhere in the log cannot end the run.
LINE_PREFIX='^(console:[^ ]* [#$] )?(\[[^]]*\][[:space:]]*)+'
BOOT_COMPLETED_RE="${LINE_PREFIX}init: processing action \\(([^)]*&& )?sys\\.boot_completed=1( &&[^)]*)?\\)"
ZYGOTE_START_RE="${LINE_PREFIX}init: starting service 'zygote'"

"${QEMU[@]}" > "$OUT/qemu-stderr.log" 2>&1 &
QPID=$!
START=$(date +%s)
DEADLINE=$((START + TIMEOUT_MIN * 60))
STOP="" NO_GUEST=0
while :; do
  sleep 5
  NOW=$(date +%s)
  if ! kill -0 "$QPID" 2>/dev/null; then
    wait "$QPID" && RC=0 || RC=$?
    WHY="$(grep -aE "Kernel panic - |reboot: (Restarting system|Power down)" "$LOG" | tail -n 1 | sed 's/^\[[^]]*\]\(\[[^]]*\]\)* *//' | tr -d '\r' | cut -c1-160 || true)"
    if [[ -n "$WHY" ]]; then
      STOP="the guest stopped by itself after $((NOW - START)) s: $WHY (QEMU runs with -no-reboot, so a guest reboot or panic ends the run)"
    elif [[ ! -s "$LOG" ]]; then
      STOP="QEMU exited after $((NOW - START)) s with status $RC without any serial output (it did not start the guest; see qemu-stderr.log). This is a harness failure, not a result about any image"
      NO_GUEST=1
    else
      STOP="QEMU exited by itself after $((NOW - START)) s (exit status $RC) without a panic or reboot line in the log"
    fi
    break
  fi
  if grep -aEq "$BOOT_COMPLETED_RE" "$LOG"; then
    sleep 5
    STOP="stopped by the harness $((NOW - START)) s after start: init logged 'processing action (sys.boot_completed=1)'"
    break
  fi
  ZYGOTE_STARTS="$(grep -aEc "$ZYGOTE_START_RE" "$LOG" || true)"
  if (( ZYGOTE_STARTS >= 6 )); then
    STOP="stopped by the harness $((NOW - START)) s after start: zygote had been started $ZYGOTE_STARTS times without sys.boot_completed=1 (restart loop; see the services that exit in the log)"
    break
  fi
  if (( NOW >= DEADLINE )); then
    STOP="stopped by the harness: time limit of ${TIMEOUT_MIN} min reached (the guest was still running)"
    break
  fi
  if (( (NOW - START) % 60 < 5 )); then
    echo "   $((NOW - START)) s: $(wc -l < "$LOG") log lines; last: $(tail -c 300 "$LOG" | tr -d '\r' | tail -n 1 | cut -c1-140)"
  fi
done
if kill -0 "$QPID" 2>/dev/null; then
  kill "$QPID" 2>/dev/null || true
  wait "$QPID" 2>/dev/null || true
fi
QPID=""
[[ -s "$OUT/qemu-stderr.log" ]] && { echo "QEMU messages:"; head -20 "$OUT/qemu-stderr.log"; }

if [[ -n "$GSI_SHA_BEFORE" ]]; then
  GSI_SHA_AFTER="$(sha256sum "$GSI" | cut -d' ' -f1)"
  if [[ "$GSI_SHA_AFTER" == "$GSI_SHA_BEFORE" ]]; then
    NOTES+=("GSI image (build ${GSI_BUILD:-unknown}) sha256 identical before and after the run ($GSI_SHA_AFTER): attached read-only, not modified")
  else
    NOTES+=("WARNING: GSI image sha256 changed during the run ($GSI_SHA_BEFORE -> $GSI_SHA_AFTER)")
  fi
fi

EMU="$QEMU_VERSION, software emulation (TCG, no KVM), -M $MACHINE -cpu $CPU -smp $SMP -m $MEM. $(printf '%s. ' "${NOTES[@]}")"
GRADE=(python3 -I "$HERE/grade-boot-log.py" "$LOG" --scenario "$TITLE" --stop-reason "$STOP" --emulation "$EMU"
       --selinux-mode permissive
       --json "$OUT/milestones.json" --md "$OUT/milestones.md")
[[ -n "$SYSTEM_DEV" ]] && GRADE+=(--system-dev "$SYSTEM_DEV")
[[ -n "$GSI_UUID" ]] && GRADE+=(--system-uuid "$GSI_UUID")
[[ -n "$GSI_BUILD" ]] && GRADE+=(--experience-build "$GSI_BUILD")
"${GRADE[@]}"
if [[ "$NO_GUEST" == 1 ]]; then
  echo "gsi-vm-boot: QEMU did not start the guest (no serial output); see $OUT/qemu-stderr.log" >&2
  exit 3
fi

#!/usr/bin/env bash
#
# Static checks of the JKM-LX2 personal Pixel Experience 13 zip's installer (the filled-in
# update-binary-pe13 inside the zip) and payload. Used by
# .github/workflows/jkm-lx2-personal-pe13.yml and by tests/rom/test_pe13.py.
#
#   check-installer-pe13.sh <zip> <system.img> <system partition bytes>
#
# Fails unless: the installer parses (sh -n) and has no unfilled placeholder; it has exactly one
# dd write, to the system partition, and names no other partition to write (no recovery,
# eRecovery, vbmeta, kernel/boot, userdata, cache, no microSD); it mounts vendor and the old
# system read-only only; it formats, wipes or deletes nothing, writes no OpenRecoveryScript and
# never reboots or changes a property; it flushes the buffers and reads the system back; it
# checks the device (jkm, or only kirin710 with a warning and then exactly the JKM-LX2 system
# partition size) and the VNDK 28 vendor and says that data is kept; and the size and SHA-256
# in it match the image, which matches the zip's entry. The zip holds only the installer, its
# README, the build record and system.img (no recovery.img).
set -euo pipefail
zip=$1 sys_img=$2 part_bytes=$3
fail() { echo "::error::installer check: $*"; exit 1; }
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
ub="$work/update-binary"
unzip -p "$zip" META-INF/com/google/android/update-binary > "$ub" || fail "cannot read the installer from $zip"
sh -n "$ub" || fail "update-binary does not parse"
if grep -n '@IMAGE_\|@RECOVERY_\|@TITLE@' "$ub"; then fail "unfilled placeholder"; fi

# Code lines only (comments may describe what is not done).
code="$work/code"
grep -v '^[[:space:]]*#' "$ub" > "$code"

# Exactly one write: system.
n="$(grep -cE '(^|[^[:alnum:]_])dd ' "$code" || true)"
[[ "$n" == 1 ]] || fail "expected exactly 1 dd command, found $n"
grep -q '| dd of="$SYS" bs=' "$code" || fail "no dd to \$SYS"
grep -q '^unzip -p "$ZIP" system.img | dd of="$SYS" bs=4194304 conv=notrunc 2>/dev/null$' "$code" \
  || fail "the system write is not 'unzip -p \"\$ZIP\" system.img | dd of=\"\$SYS\" bs=4194304 conv=notrunc'"
grep -q 'SYS="$(part system)"' "$code" || fail "\$SYS is not the system partition"
names="$(grep -o 'part [a-z_]*' "$code" | sort -u | tr '\n' ' ')"
[[ "$names" == "part system part vendor " ]] || fail "unexpected partitions: $names"
# (Messages may name what is NOT touched: ui_print lines are left out of this one.)
if grep -v '^[[:space:]]*ui_print ' "$code" | grep -niE 'recovery_ramdisk|erecovery|vbmeta|userdata|by-name/(boot|kernel|cache)|mmcblk|external_sd|/sdcard|/cache|/data'; then
  fail "names a partition or storage it must not touch"
fi
if grep -nE '\b(mkfs|mkfs\.f2fs|make_f2fs|make_ext4fs|mke2fs|blkdiscard|sgdisk|parted|wipe_data|twrp)\b|rm -rf?[[:space:]]|openrecoveryscript|\bwipe\b|format data' "$code"; then
  fail "formats, wipes, deletes or schedules something"
fi
if grep -nE '(^|[;&|({][[:space:]]*)(setprop|reboot)([[:space:]]|$)|sys\.powerctl' "$code"; then
  fail "reboots or sets a property (the owner taps Reboot system now)"
fi
# Every mount is read-only.
if grep -oE '(^|[^[:alnum:]_])mount [^|;&]*' "$code" | grep -vE '^.?mount -o ro '; then
  fail "a mount that is not read-only"
fi
grep -q 'mount -o ro -t ext4 "$VDEV" "$VMNT"' "$code" || fail "vendor is not mounted read-only"
grep -q 'mount -o ro -t ext4 "$SYS" "$SMNT"' "$code" || fail "old system is not mounted read-only"
grep -q 'BYNAME_DIRS="${EXP_TEST_BYNAME_DIRS:-/dev/block/by-name /dev/block/bootdevice/by-name}"' "$code" \
  || fail "by-name defaults"

# Order: the dry-run checksum before the write; the write, flush and read-back verify after it.
dry_line="$(grep -n 'GOT="$(unzip -p "$ZIP" system.img | sha256sum' "$code" | head -1 | cut -d: -f1)"
dd_line="$(grep -n '| dd of="$SYS" bs=' "$code" | cut -d: -f1)"
umount_line="$(grep -n '^for m in /system_root /system /mnt/system "$SMNT"; do umount' "$code" | cut -d: -f1)"
flush_line="$(grep -n '^blockdev --flushbufs "$SYS"' "$code" | cut -d: -f1)"
read_line="$(grep -n 'GOT="$(head -c "$IMG_BYTES" "$SYS" | sha256sum' "$code" | cut -d: -f1)"
[[ -n "$dry_line" && -n "$dd_line" && -n "$umount_line" && -n "$flush_line" && -n "$read_line" ]] || fail "dry run / write / flush / read-back missing"
(( dry_line < umount_line && umount_line < dd_line && dd_line < flush_line && flush_line < read_line )) \
  || fail "order: dry run < umount < write < flush < read-back"
[[ "$(tail -n 1 "$code")" == "exit 0" ]] || fail "does not end with exit 0"

# Device and vendor checks, and the texts.
grep -q '\*jkm\*|\*JKM\*|\*Jackman\*|\*jackman\*|\*JACKMAN\*) ui_print "Device: $DEV" ;;' "$code" || fail "device check"
grep -q '\*) abort "this zip is only for the Huawei Y9 2019' "$code" || fail "device refusal"
# A recovery that reports only the chip (kirin710, as in TARGET_OTA_ASSERT_DEVICE) is accepted
# with a warning, and then only with exactly the JKM-LX2's system partition size, checked before
# the dry run and the write.
grep -qx 'JKM_SYSTEM_BYTES=2508193792' "$code" || fail "JKM-LX2 system partition size constant"
grep -qx '    \*kirin710\*|\*Kirin710\*|\*KIRIN710\*)' "$code" || fail "kirin710 device branch"
grep -qx '        SOC_ONLY=1' "$code" || fail "kirin710 branch does not set SOC_ONLY"
grep -q 'The recovery reports only the Kirin 710 chip' "$code" || fail "kirin710 warning"
soc_line="$(grep -nx 'if \[ "$SOC_ONLY" = 1 \] && \[ "$SYS_BYTES" != "$JKM_SYSTEM_BYTES" \]; then' "$code" | cut -d: -f1)"
[[ -n "$soc_line" ]] || fail "kirin710: no exact system partition size check"
sed -n "$((soc_line + 1))p" "$code" | grep -q '^    abort "the recovery reports only' || fail "kirin710 size check does not abort"
sz_line="$(grep -n 'SYS_BYTES="$(size_of "$SYS")"' "$code" | cut -d: -f1)"
(( sz_line < soc_line && soc_line < dry_line )) || fail "order: system size read < kirin710 size check < dry run"
# With only kirin710: another Huawei/Honor model code in the recovery's or the vendor's
# properties stops it, before the dry run and the write.
grep -qx 'other_model() {' "$code" || fail "kirin710: no other_model()"
grep -qF '[A-Z][A-Z][A-Z]-[A-Z]*[0-9]*|HW[A-Z][A-Z][A-Z]|HW[A-Z][A-Z][A-Z]-[A-Z]*) set +f; echo "$w"; return 0 ;;' "$code" || fail "kirin710: other_model() patterns"
grep -qxF '    OTHER="$(other_model "$DEV")"' "$code" || fail "kirin710: recovery properties not checked for another model"
grep -qxF '    [ -n "$OTHER" ] || OTHER="$(other_model "$VIDENT")"' "$code" || fail "kirin710: vendor properties not checked for another model"
other_line="$(grep -nxF 'if [ "$SOC_ONLY" = 1 ] && [ -n "$OTHER" ]; then' "$code" | cut -d: -f1)"
[[ -n "$other_line" ]] || fail "kirin710: no other-model refusal"
sed -n "$((other_line + 1))p" "$code" | grep -q '^    abort "the recovery reports only' || fail "kirin710 other-model check does not abort"
(( other_line < dry_line )) || fail "order: kirin710 other-model check < dry run"
grep -q '\[ "$VNDK" != "28" \]' "$code" || fail "VNDK 28 check"
grep -q 'if \[ -z "$VNDK" \] && \[ "$VSDK" = "28" \]; then' "$code" || fail "VNDK fallback"
grep -q 'Your data is kept' "$code" || fail "data-kept notice"
grep -q 'Back up first' "$code" || fail "back-up notice"
grep -q 'Not boot-tested' "$code" || fail "not boot-tested notice"
grep -q 'Tap Reboot system now' "$code" || fail "reboot instruction"
grep -q 'choose Factory data reset (ERASES the phone)' "$code" || fail "bootloop instructions"

# Size and checksum, and the zip's contents.
sys_sha="$(sha256sum "$sys_img" | cut -d' ' -f1)"
[[ "$(stat -c %s "$sys_img")" == "$part_bytes" ]] || fail "system.img is not $part_bytes bytes"
grep -q "^IMG_BYTES=$part_bytes\$" "$code" || fail "IMG_BYTES"
grep -q "^IMG_SHA256=$sys_sha\$" "$code" || fail "IMG_SHA256"
entries="$(unzip -Z1 "$zip" | grep -v '^META-INF/\(MANIFEST.MF\|[A-Z0-9_-]*\.\(SF\|RSA\)\)$' | sort | tr '\n' ' ')"
[[ "$entries" == "META-INF/com/google/android/update-binary META-INF/com/google/android/updater-script experience-README.txt experience-build-info.json system.img " ]] \
  || fail "unexpected zip entries: $entries"
[[ "$(unzip -p "$zip" system.img | sha256sum | cut -d' ' -f1)" == "$sys_sha" ]] || fail "system.img in the zip"
echo "installer OK: system $part_bytes bytes sha256 $sys_sha; writes system only, keeps data, no reboot"

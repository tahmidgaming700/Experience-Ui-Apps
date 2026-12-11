#!/usr/bin/env bash
#
# Static checks of the JKM-LX2 personal pure Pixel Experience zip's installer (the filled-in
# update-binary-pe-pure inside the zip) and payload. Used by
# .github/workflows/jkm-lx2-personal-pe-pure.yml and by tests/rom/test_pe_pure.py.
#
#   check-installer-pe-pure.sh <zip> <system.img> <recovery.img> <system partition bytes>
#
# Fails unless: the installer parses (sh -n) and has no unfilled placeholder; it has exactly two
# dd writes, one to the system partition and one to recovery_ramdisk, and names no other
# partition to write (no eRecovery, vbmeta, kernel/boot, userdata, no microSD); it formats
# nothing itself; it schedules exactly "format data / <erase check> / wipe cache / reboot system"
# for TWRP, with the erase-failed script the check falls back to, and reboots to recovery after
# that; it prints the erase warning; and the sizes and SHA-256 in it match the images, which
# match the zip's entries.
set -euo pipefail
zip=$1 sys_img=$2 rec_img=$3 part_bytes=$4
fail() { echo "::error::installer check: $*"; exit 1; }
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
ub="$work/update-binary"
unzip -p "$zip" META-INF/com/google/android/update-binary > "$ub"
sh -n "$ub" || fail "update-binary does not parse"
if grep -n '@IMAGE_\|@RECOVERY_\|@TITLE@' "$ub"; then fail "unfilled placeholder"; fi

# Code lines only (comments may describe what is not done).
code="$work/code"
grep -v '^[[:space:]]*#' "$ub" > "$code"

# Exactly two writes: system, then recovery_ramdisk.
n="$(grep -cE '(^|[^[:alnum:]_])dd ' "$code" || true)"
[[ "$n" == 2 ]] || fail "expected exactly 2 dd commands, found $n"
grep -q '| dd of="$SYS" bs=' "$code" || fail "no dd to \$SYS"
grep -q '| dd of="$REC" bs=' "$code" || fail "no dd to \$REC"
grep -q 'SYS="$(part system)"' "$code" || fail "\$SYS is not the system partition"
grep -q 'REC="$(part recovery_ramdisk)"' "$code" || fail "\$REC is not recovery_ramdisk"
sys_line="$(grep -n '| dd of="$SYS" bs=' "$code" | cut -d: -f1)"
rec_line="$(grep -n '| dd of="$REC" bs=' "$code" | cut -d: -f1)"
(( sys_line < rec_line )) || fail "recovery is written before system"
# Partitions named in the code: system, recovery_ramdisk, vendor (mounted read-only) and cache.
names="$(grep -o 'part [a-z_]*' "$code" | sort -u | tr '\n' ' ')"
[[ "$names" == "part cache part recovery_ramdisk part system part vendor " ]] || fail "unexpected partitions: $names"
if grep -niE 'erecovery|vbmeta|userdata|by-name/(boot|kernel)|mmcblk|external_sd|/sdcard' "$code"; then
  fail "names a partition or storage it must not touch"
fi
if grep -nE '\b(mkfs|mkfs\.f2fs|make_f2fs|make_ext4fs|mke2fs|blkdiscard|sgdisk|parted|wipe_data|twrp (wipe|format))\b|rm -rf?[[:space:]]' "$code"; then
  fail "formats, wipes or deletes something itself"
fi
grep -q 'mount -o ro -t ext4 "$VDEV" "$VMNT"' "$code" || fail "vendor is not mounted read-only"

# The erase is scheduled for TWRP (ORS), and the reboot to recovery comes after it.
grep -qF "printf 'format data\\n%s\\nwipe cache\\nreboot system\\n' \"\$ORS_CHECK\" > \"\$ORS.tmp\"" "$code" || fail "ORS commands"
grep -q 'ORS="$CACHE_DIR/recovery/openrecoveryscript"' "$code" || fail "ORS path"
# The erase check (TWRP ignores Format_Data()'s result): Android-only paths still in /data ->
# the erase-failed script becomes the next ORS and the phone restarts into recovery.
check_want="ORS_CHECK='cmd mount /data 2>/dev/null; if [ -e /data/system ] || [ -e /data/data ] || [ -e /data/app ]; then mv -f /cache/recovery/experience-erase-failed /cache/recovery/openrecoveryscript; sync; setprop sys.powerctl reboot,recovery; sleep 60; fi'"
[[ "$(grep -c '^ORS_CHECK=' "$code")" == 1 ]] && grep -qxF "$check_want" "$code" || fail "erase check line"
grep -q 'ORS_FAILED="$CACHE_DIR/recovery/experience-erase-failed"' "$code" || fail "erase-failed script path"
grep -qF "'format stop-erase-failed' > \"\$ORS_FAILED\"" "$code" || fail "erase-failed script must stop with an error"
grep -q 'CACHE_DIR="${EXP_TEST_CACHE_DIR:-/cache}"' "$code" || fail "cache dir default"
grep -q 'BYNAME_DIRS="${EXP_TEST_BYNAME_DIRS:-/dev/block/by-name /dev/block/bootdevice/by-name}"' "$code" \
  || fail "by-name defaults"
[[ "$(grep -c '^setprop sys.powerctl reboot,recovery$' "$code")" == 1 ]] || fail "reboot to recovery"
ors_line="$(grep -n "printf 'format data.*> \"\$ORS.tmp\"" "$code" | cut -d: -f1)"
rb_line="$(grep -n '^setprop sys.powerctl reboot,recovery$' "$code" | cut -d: -f1)"
(( rec_line < ors_line && ors_line < rb_line )) || fail "order: recovery write < ORS < reboot"
if grep -v "printf 'format data\|^ORS_CHECK='" "$code" | grep -nE 'sys\.powerctl.*(reboot,?$|reboot,system|shutdown)|reboot (system|bootloader)'; then
  fail "reboots somewhere other than recovery"
fi

# Device and vendor checks, and the warning.
grep -q '\*jkm\*|\*JKM\*) ui_print "Device: $DEV" ;;' "$code" || fail "device check"
grep -q '\[ "$VNDK" != "28" \]' "$code" || fail "VNDK 28 check"
grep -q 'if \[ -z "$VNDK" \] && \[ "$VSDK" = "28" \]; then' "$code" || fail "VNDK fallback"
grep -q 'THIS ERASES THE WHOLE PHONE' "$code" || fail "erase warning"
grep -q 'internal storage, apps and accounts' "$code" || fail "erase warning (what)"
grep -q 'The microSD card is not erased' "$code" || fail "erase warning (microSD)"
grep -q 'Not boot-tested' "$code" || fail "not boot-tested notice"

# Sizes and checksums.
sys_sha="$(sha256sum "$sys_img" | cut -d' ' -f1)"
rec_sha="$(sha256sum "$rec_img" | cut -d' ' -f1)"
rec_bytes="$(stat -c %s "$rec_img")"
[[ "$(stat -c %s "$sys_img")" == "$part_bytes" ]] || fail "system.img is not $part_bytes bytes"
(( rec_bytes <= 33554432 )) || fail "recovery image larger than the 32 MiB recovery_ramdisk"
[[ "$(head -c 8 "$rec_img")" == "ANDROID!" ]] || fail "recovery image is not an Android boot image"
grep -q "^IMG_BYTES=$part_bytes\$" "$code" || fail "IMG_BYTES"
grep -q "^IMG_SHA256=$sys_sha\$" "$code" || fail "IMG_SHA256"
grep -q "^REC_BYTES=$rec_bytes\$" "$code" || fail "REC_BYTES"
grep -q "^REC_SHA256=$rec_sha\$" "$code" || fail "REC_SHA256"
[[ "$(unzip -p "$zip" recovery.img | sha256sum | cut -d' ' -f1)" == "$rec_sha" ]] || fail "recovery.img in the zip"
[[ "$(unzip -p "$zip" system.img | sha256sum | cut -d' ' -f1)" == "$sys_sha" ]] || fail "system.img in the zip"
echo "installer OK: system $part_bytes bytes sha256 $sys_sha; recovery $rec_bytes bytes sha256 $rec_sha"

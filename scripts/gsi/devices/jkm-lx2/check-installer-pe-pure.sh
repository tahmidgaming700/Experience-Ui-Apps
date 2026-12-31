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
# that; it checks the device (jkm, or only kirin710 with a warning and then no other Huawei/Honor
# model named and exactly the stock JKM-LX2 system partition size, else it stops); it
# prints the erase warning and that it is for the stock JKM-LX2 (no repartition, EROFS image);
# and the sizes and SHA-256 in it match the images, which match the zip's
# entries (the system image as its pieces system.img.000 ..., read in order by image_stream()).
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
grep -q '^image_stream | dd of="$SYS" bs=4194304 2>/dev/null$' "$code" || fail "the system write is not 'image_stream | dd of=\"\$SYS\"'"
grep -qxF 'image_stream() {' "$code" || fail "no image_stream()"
grep -qxF '        unzip -p "$ZIP" "system.img.$(printf '"'"'%03d'"'"' "$i")" || return 1' "$code" || fail "image_stream() does not read the pieces"
grep -qxF '    while [ "$i" -lt "$IMG_PARTS" ]; do' "$code" || fail "image_stream() does not read IMG_PARTS pieces"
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
grep -q '\*jkm\*|\*JKM\*|\*Jackman\*|\*jackman\*|\*JACKMAN\*) ui_print "Device: $DEV" ;;' "$code" || fail "device check"
grep -q '\*) abort "this zip is only for the Huawei Y9 2019' "$code" || fail "device refusal"
grep -q '\[ "$VNDK" != "28" \]' "$code" || fail "VNDK 28 check"
grep -q 'if \[ -z "$VNDK" \] && \[ "$VSDK" = "28" \]; then' "$code" || fail "VNDK fallback"
grep -q 'THIS ERASES THE WHOLE PHONE' "$code" || fail "erase warning"
grep -q 'internal storage, apps and accounts' "$code" || fail "erase warning (what)"
grep -q 'The microSD card is not erased' "$code" || fail "erase warning (microSD)"
grep -q 'Not boot-tested' "$code" || fail "not boot-tested notice"
grep -q 'For the STOCK JKM-LX2 (no repartition)' "$code" || fail "stock-partition notice"
# The system image is never written to a smaller partition (a 64-bit-safe comparison), and the
# pieces are checked against the zip, both before the dry run.
ge_line="$(grep -n '^bytes_ge "$SYS_BYTES" "$IMG_BYTES" || abort ' "$code" | cut -d: -f1)"
pieces_line="$(grep -n '^pieces_ok || abort ' "$code" | cut -d: -f1)"
dry_line="$(grep -n 'GOT="$(image_stream | sha256sum' "$code" | head -1 | cut -d: -f1)"
[[ -n "$ge_line" && -n "$pieces_line" && -n "$dry_line" ]] || fail "no size, pieces or dry-run check of the system image"
(( ge_line < dry_line && pieces_line < dry_line && dry_line < sys_line )) || fail "order: size and pieces checks < dry run < system write"
# A recovery that reports only the chip (kirin710, as in TARGET_OTA_ASSERT_DEVICE) is accepted
# with a warning, and then only with exactly the stock JKM-LX2's system partition size
# and no other Huawei/Honor model named, all checked before the dry run and any write.
grep -qx 'JKM_SYSTEM_BYTES=2508193792' "$code" || fail "JKM-LX2 (stock) system partition size constant"
grep -qx '    \*kirin710\*|\*Kirin710\*|\*KIRIN710\*)' "$code" || fail "kirin710 device branch"
grep -qx '        SOC_ONLY=1' "$code" || fail "kirin710 branch does not set SOC_ONLY"
grep -q 'The recovery reports only the Kirin 710 chip' "$code" || fail "kirin710 warning"
soc_line="$(grep -nxF 'if [ "$SOC_ONLY" = 1 ] && [ "$SYS_BYTES" != "$JKM_SYSTEM_BYTES" ]; then' "$code" | cut -d: -f1)"
[[ -n "$soc_line" ]] || fail "kirin710: no exact system partition size check"
grep -q '^    abort "the recovery reports only' <<< "$(sed -n "$((soc_line + 1))p" "$code")" || fail "kirin710 size check does not abort"
sz_line="$(grep -n 'SYS_BYTES="$(size_of "$SYS")"' "$code" | cut -d: -f1)"
(( sz_line < soc_line && soc_line < dry_line )) || fail "order: system size read < kirin710 size check < dry run"
grep -qx 'other_model() {' "$code" || fail "kirin710: no other_model()"
grep -qF '[A-Z][A-Z][A-Z]-[A-Z]*[0-9]*|HW[A-Z][A-Z][A-Z]|HW[A-Z][A-Z][A-Z]-[A-Z]*) set +f; echo "$w"; return 0 ;;' "$code" || fail "kirin710: other_model() patterns"
grep -qxF '    OTHER="$(other_model "$DEV")"' "$code" || fail "kirin710: recovery properties not checked for another model"
grep -qxF '    [ -n "$OTHER" ] || OTHER="$(other_model "$VIDENT")"' "$code" || fail "kirin710: vendor properties not checked for another model"
other_line="$(grep -nxF 'if [ "$SOC_ONLY" = 1 ] && [ -n "$OTHER" ]; then' "$code" | cut -d: -f1)"
[[ -n "$other_line" ]] || fail "kirin710: no other-model refusal"
grep -q '^    abort "the recovery reports only' <<< "$(sed -n "$((other_line + 1))p" "$code")" || fail "kirin710 other-model check does not abort"
(( other_line < dry_line )) || fail "order: kirin710 other-model check < dry run"
# The read-back counts IMG_BYTES (more than 2^31) with head -c: a recovery whose head cannot take
# that count stops before the dry run and any write, not after the write.
head_line="$(grep -n '^head -c "$IMG_BYTES" /dev/null 2>/dev/null || abort ' "$code" | cut -d: -f1)"
[[ -n "$head_line" ]] || fail "no check that head can count IMG_BYTES"
(( head_line < dry_line )) || fail "order: head count check < dry run"

# Sizes and checksums.
sys_sha="$(sha256sum "$sys_img" | cut -d' ' -f1)"
rec_sha="$(sha256sum "$rec_img" | cut -d' ' -f1)"
rec_bytes="$(stat -c %s "$rec_img")"
sys_bytes="$(stat -c %s "$sys_img")"
# EROFS is compressed, so the image is SMALLER than the partition (unlike ext4 which filled it):
# verify it FITS the stock partition, not that it equals the size.
(( sys_bytes <= part_bytes )) || fail "system.img ($sys_bytes) is larger than the partition ($part_bytes)"
(( rec_bytes <= 33554432 )) || fail "recovery image larger than the 32 MiB recovery_ramdisk"
[[ "$(head -c 8 "$rec_img")" == "ANDROID!" ]] || fail "recovery image is not an Android boot image"
grep -q "^IMG_BYTES=$sys_bytes\$" "$code" || fail "IMG_BYTES"
grep -q "^IMG_SHA256=$sys_sha\$" "$code" || fail "IMG_SHA256"
grep -q "^REC_BYTES=$rec_bytes\$" "$code" || fail "REC_BYTES"
grep -q "^REC_SHA256=$rec_sha\$" "$code" || fail "REC_SHA256"
[[ "$(unzip -p "$zip" recovery.img | sha256sum | cut -d' ' -f1)" == "$rec_sha" ]] || fail "recovery.img in the zip"
# The image is in the zip as pieces system.img.000, system.img.001, ... (the recovery's unzip
# holds a whole entry in memory to pipe it): contiguous names, IMG_PARTS of them, each
# IMG_PART_BYTES except the last, and their concatenation is the image.
pieces="$(unzip -Z1 "$zip" | grep -x 'system\.img\.[0-9][0-9][0-9]' | sort || true)"
n_pieces="$(grep -c . <<< "$pieces" || true)"
(( n_pieces >= 1 )) || fail "no system.img.NNN pieces in the zip"
[[ "$pieces" == "$(seq -f 'system.img.%03g' 0 $((n_pieces - 1)))" ]] || fail "system.img pieces are not system.img.000 .. contiguous"
grep -q "^IMG_PARTS=$n_pieces\$" "$code" || fail "IMG_PARTS is not the $n_pieces pieces in the zip"
piece_bytes="$(sed -n 's/^IMG_PART_BYTES=\([0-9][0-9]*\)$/\1/p' "$code")"
[[ -n "$piece_bytes" ]] && (( piece_bytes > 0 && piece_bytes <= 268435456 )) || fail "IMG_PART_BYTES"
unzip -l "$zip" | awk -v n="$n_pieces" -v pb="$piece_bytes" -v total="$sys_bytes" '
    $NF ~ /^system\.img\.[0-9][0-9][0-9]$/ { i = substr($NF, 12) + 0; sz[i] = $1 + 0 }
    END { for (i = 0; i < n; i++) { if (i < n - 1 && sz[i] != pb) exit 1; sum += sz[i] }; exit !(sum == total) }' \
  || fail "system.img piece sizes (each $piece_bytes except the last, $sys_bytes in all)"
# shellcheck disable=SC2086
[[ "$(for p in $pieces; do unzip -p "$zip" "$p"; done | sha256sum | cut -d' ' -f1)" == "$sys_sha" ]] || fail "system.img pieces in the zip"
echo "installer OK: system $sys_bytes bytes ($n_pieces pieces, partition $part_bytes) sha256 $sys_sha; recovery $rec_bytes bytes sha256 $rec_sha"

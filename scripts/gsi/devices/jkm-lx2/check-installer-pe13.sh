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
# checks the device (jkm, or only kirin710 with a warning and then exactly the stock
# JKM-LX2's system partition size, 2508193792 bytes) and the VNDK 28 vendor and says that data
# is kept; and the size and SHA-256 in it match the image, which matches the zip's pieces
# system.img.000 ... (read in order by image_stream()). The zip holds only the installer, its
# README, the build record and those pieces (no recovery.img).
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
grep -q '^image_stream | dd of="$SYS" bs=4194304 conv=notrunc 2>/dev/null$' "$code" \
  || fail "the system write is not 'image_stream | dd of=\"\$SYS\" bs=4194304 conv=notrunc'"
grep -qxF 'image_stream() {' "$code" || fail "no image_stream()"
grep -qxF '        unzip -p "$ZIP" "system.img.$(printf '"'"'%03d'"'"' "$i")" || return 1' "$code" || fail "image_stream() does not read the pieces"
grep -qxF '    while [ "$i" -lt "$IMG_PARTS" ]; do' "$code" || fail "image_stream() does not read IMG_PARTS pieces"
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
dry_line="$(grep -n 'GOT="$(image_stream | sha256sum' "$code" | head -1 | cut -d: -f1)"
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
# with a warning, and then only with exactly the stock JKM-LX2's system partition size,
# checked before the dry run and the write.
grep -qx 'JKM_SYSTEM_BYTES=2508193792' "$code" || fail "JKM-LX2 (stock) system partition size constant"
# The image is never written to a smaller partition (a 64-bit-safe comparison), and the pieces
# are checked against the zip, both before the dry run.
ge_line="$(grep -n '^bytes_ge "$SYS_BYTES" "$IMG_BYTES" || abort ' "$code" | cut -d: -f1)"
pieces_line="$(grep -n '^pieces_ok || abort ' "$code" | cut -d: -f1)"
grep -qx '    \*kirin710\*|\*Kirin710\*|\*KIRIN710\*)' "$code" || fail "kirin710 device branch"
grep -qx '        SOC_ONLY=1' "$code" || fail "kirin710 branch does not set SOC_ONLY"
grep -q 'The recovery reports only the Kirin 710 chip' "$code" || fail "kirin710 warning"
soc_line="$(grep -nx 'if \[ "$SOC_ONLY" = 1 \] && \[ "$SYS_BYTES" != "$JKM_SYSTEM_BYTES" \]; then' "$code" | cut -d: -f1)"
[[ -n "$soc_line" ]] || fail "kirin710: no exact system partition size check"
grep -q '^    abort "the recovery reports only' <<< "$(sed -n "$((soc_line + 1))p" "$code")" || fail "kirin710 size check does not abort"
sz_line="$(grep -n 'SYS_BYTES="$(size_of "$SYS")"' "$code" | cut -d: -f1)"
(( sz_line < soc_line && soc_line < dry_line )) || fail "order: system size read < kirin710 size check < dry run"
[[ -n "$ge_line" && -n "$pieces_line" ]] || fail "no partition size or zip pieces check"
(( sz_line < ge_line && ge_line < dry_line && pieces_line < dry_line )) || fail "order: size and pieces checks < dry run"
grep -q 'For the STOCK JKM-LX2 (no repartition)' "$code" || fail "stock-partition notice"
# With only kirin710: another Huawei/Honor model code in the recovery's or the vendor's
# properties stops it, before the dry run and the write.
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
grep -q '\[ "$VNDK" != "28" \]' "$code" || fail "VNDK 28 check"
grep -q 'if \[ -z "$VNDK" \] && \[ "$VSDK" = "28" \]; then' "$code" || fail "VNDK fallback"
grep -q 'Your data is kept' "$code" || fail "data-kept notice"
grep -q 'Back up first' "$code" || fail "back-up notice"
grep -q 'Not boot-tested' "$code" || fail "not boot-tested notice"
grep -q 'Tap Reboot system now' "$code" || fail "reboot instruction"
grep -q 'choose Factory data reset (ERASES the phone)' "$code" || fail "bootloop instructions"

# Size and checksum, and the zip's contents.
sys_sha="$(sha256sum "$sys_img" | cut -d' ' -f1)"
sys_bytes="$(stat -c %s "$sys_img")"
# EROFS is compressed, so the image is SMALLER than the partition (unlike ext4 which filled it):
# verify it FITS the stock partition, not that it equals the size.
(( sys_bytes <= part_bytes )) || fail "system.img ($sys_bytes) is larger than the partition ($part_bytes)"
grep -q "^IMG_BYTES=$sys_bytes\$" "$code" || fail "IMG_BYTES"
grep -q "^IMG_SHA256=$sys_sha\$" "$code" || fail "IMG_SHA256"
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
entries="$(unzip -Z1 "$zip" | grep -v '^META-INF/\(MANIFEST.MF\|[A-Z0-9_-]*\.\(SF\|RSA\)\)$' | sort | tr '\n' ' ')"
[[ "$entries" == "META-INF/com/google/android/update-binary META-INF/com/google/android/updater-script experience-README.txt experience-build-info.json $(tr '\n' ' ' <<< "$pieces")" ]] \
  || fail "unexpected zip entries: $entries"
echo "installer OK: system $sys_bytes bytes ($n_pieces pieces, partition $part_bytes) sha256 $sys_sha; writes system only, keeps data, no reboot"

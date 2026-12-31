#!/usr/bin/env bash
# shellcheck disable=SC2016  # single-quoted patterns are literal installer code, never expanded
#
# Static checks of the JKM-LX2 personal PixelOS 14 zip's installer (the filled-in
# update-binary-pixelos14 inside the zip) and payload. Used by
# .github/workflows/jkm-lx2-personal-pixelos14.yml and by tests/rom/test_pixelos14.py.
#
#   check-installer-pixelos14.sh <zip> <system.img> <kernel.img> <system partition bytes>
#
# Fails unless: the installer parses (sh -n) and has no unfilled placeholder; its only dd
# commands are the kernel backup to the microSD card, the system write, the kernel write and the
# write-back of the backup, and it names no other partition (no recovery, eRecovery, vbmeta,
# boot, userdata, cache); it mounts vendor and the old system read-only only; it formats, wipes
# or deletes nothing, writes no OpenRecoveryScript and never reboots or changes a property; the
# order is checks (including a boot image in the kernel partition now) and dry run < backup
# (named after the kernel it holds, never over an existing file) + sync + page-cache drop + its
# verification < system write + read-back < kernel write + read-back; it checks the device (jkm, or
# only kirin710 with a warning and then exactly the JKM-LX2 system partition size and a stock
# JKM-LX2 or Iceows kernel, else it stops) and the VNDK 28 vendor and prints the fastboot restore
# steps; and the sizes and SHA-256 in it match the images, which match the zip's entries. The
# zip holds only the installer, its README, the build record, kernel.img and the system.img
# pieces system.img.000 ... (read in order by image_stream(); never one system.img entry).
set -euo pipefail
zip=$1 sys_img=$2 kern_img=$3 part_bytes=$4
fail() { echo "::error::installer check: $*"; exit 1; }
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
ub="$work/update-binary"
unzip -p "$zip" META-INF/com/google/android/update-binary > "$ub" || fail "cannot read the installer from $zip"
sh -n "$ub" || fail "update-binary does not parse"
if grep -n '@IMAGE_\|@KERNEL_\|@RECOVERY_\|@TITLE@' "$ub"; then fail "unfilled placeholder"; fi

# Code lines only (comments may describe what is not done).
code="$work/code"
grep -v '^[[:space:]]*#' "$ub" > "$code"

# The four writes, and nothing else.
mapfile -t dds < <(grep -oE '(^|[^[:alnum:]_])dd [^|;&]*' "$code" | sed -E 's/^[^d]*dd /dd /; s/[[:space:]]+$//')
want=('dd if="$KERN" of="$BK" bs=1048576 2>/dev/null'
      'dd of="$SYS" bs=4194304 conv=notrunc 2>/dev/null'
      'dd of="$KERN" bs=1048576 conv=notrunc 2>/dev/null'
      'dd if="$BK" of="$KERN" bs=1048576 conv=notrunc 2>/dev/null')
[[ "${#dds[@]}" == 4 ]] || fail "expected 4 dd commands, found ${#dds[@]}: ${dds[*]}"
for i in 0 1 2 3; do [[ "${dds[$i]}" == "${want[$i]}" ]] || fail "dd $((i + 1)) is '${dds[$i]}', expected '${want[$i]}'"; done
grep -qx 'image_stream | dd of="$SYS" bs=4194304 conv=notrunc 2>/dev/null' "$code" || fail "system is not written from the system.img pieces"
grep -qxF 'image_stream() {' "$code" || fail "no image_stream()"
grep -qxF '        unzip -p "$ZIP" "system.img.$(printf '"'"'%03d'"'"' "$i")" || return 1' "$code" || fail "image_stream() does not read the pieces"
grep -qxF '    while [ "$i" -lt "$IMG_PARTS" ]; do' "$code" || fail "image_stream() does not read IMG_PARTS pieces"
if grep -n 'unzip -p "$ZIP" system.img' "$code"; then fail "reads one system.img entry (the recovery's unzip holds a whole entry in memory)"; fi
grep -q 'unzip -p "$ZIP" kernel.img | dd of="$KERN" bs=' "$code" || fail "kernel is not written from kernel.img"
grep -q 'SYS="$(part system)"' "$code" || fail "\$SYS is not the system partition"
grep -q 'KERN="$(part kernel)"' "$code" || fail "\$KERN is not the kernel partition"
grep -q 'BK_DIR="$SD_DIR/Download/ExperienceUpdates"' "$code" || fail "backup folder"
grep -q 'SD_DIR="${EXP_TEST_SD_DIR:-/external_sd}"' "$code" || fail "microSD default"
grep -q 'BK="$BK_DIR/$BK_NAME"' "$code" || fail "backup path"
grep -q 'BK_BASE="backup-kernel-$KKIND-$STAMP"' "$code" || fail "backup name (kind and date)"
grep -q 'DROP_CACHES="${EXP_TEST_DROP_CACHES:-/proc/sys/vm/drop_caches}"' "$code" || fail "drop_caches default"
grep -q 'STOCK_KERNEL_SHA256="${EXP_TEST_STOCK_KERNEL_SHA256:-67af454fe8402a9bed93adde38a8e60cdfda3020170cb2121655e8449f55bac7}"' "$code" \
  || fail "stock kernel SHA-256 default (JKM-LGRP2-OVS 9.1.0.373)"
names="$(grep -o 'part [a-z_]*' "$code" | sort -u | tr '\n' ' ')"
[[ "$names" == "part kernel part system part vendor " ]] || fail "unexpected partitions: $names"
if grep -v '^[[:space:]]*ui_print ' "$code" | grep -niE 'recovery_ramdisk|erecovery|vbmeta|userdata|by-name/(boot|cache)|mmcblk|/sdcard|/cache|/data'; then
  fail "names a partition or storage it must not touch"
fi
if grep -nE '\b(mkfs|mkfs\.f2fs|make_f2fs|make_ext4fs|mke2fs|blkdiscard|sgdisk|parted|wipe_data|twrp)\b|rm -rf?[[:space:]]|\brm |openrecoveryscript|\bwipe\b|format data' "$code"; then
  fail "formats, wipes, deletes or schedules something"
fi
if grep -nE '(^|[;&|({][[:space:]]*)(setprop|reboot)([[:space:]]|$)|sys\.powerctl' "$code"; then
  fail "reboots or sets a property (the owner taps Reboot system now)"
fi
if grep -oE '(^|[^[:alnum:]_])mount [^|;&]*' "$code" | grep -vE '^.?mount -o ro '; then
  fail "a mount that is not read-only"
fi
grep -q 'mount -o ro -t ext4 "$VDEV" "$VMNT"' "$code" || fail "vendor is not mounted read-only"
grep -q 'mount -o ro -t ext4 "$SYS" "$SMNT"' "$code" || fail "old system is not mounted read-only"
grep -q 'BYNAME_DIRS="${EXP_TEST_BYNAME_DIRS:-/dev/block/by-name /dev/block/bootdevice/by-name}"' "$code" \
  || fail "by-name defaults"

# Order.
line() { grep -nF "$1" "$code" | head -1 | cut -d: -f1; }
l_ksha="$(line 'GOT="$(unzip -p "$ZIP" kernel.img | sha256sum')"
l_ssha="$(line 'GOT="$(image_stream | sha256sum')"
l_pieces="$(line 'pieces_ok || abort ')"
l_magic="$(line 'abort "$KERN does not hold an Android boot image (no ANDROID! at offset 0 or 4096)')"
l_kind="$(line 'if [ "$OLD_KSHA" = "$STOCK_KERNEL_SHA256" ]; then')"
l_exist="$(line '[ -e "$f" ] && abort "$f already exists on the microSD card; it is not written over')"
l_bk="$(line 'dd if="$KERN" of="$BK"')"
l_sync="$(line 'sync || abort "sync failed after the kernel backup')"
l_drop="$(line '{ echo 3 > "$DROP_CACHES"; } 2>/dev/null')"
l_bksha="$(line 'BK_SHA="$(sha_of "$BK" "$KERN_BYTES")"')"
l_bkv="$(line 'if [ "$BK_SHA" != "$OLD_KSHA" ]')"
l_umount="$(line 'for m in /system_root /system /mnt/system "$SMNT"; do umount')"
l_sdd="$(line '| dd of="$SYS" bs=')"
l_sflush="$(line 'blockdev --flushbufs "$SYS"')"
l_sread="$(line 'GOT="$(sha_of "$SYS" "$IMG_BYTES")"')"
l_kdd="$(line '| dd of="$KERN" bs=')"
l_kflush="$(line 'blockdev --flushbufs "$KERN"')"
l_kread="$(line 'if [ "$(sha_of "$KERN" "$KERNEL_BYTES")" = "$KERNEL_SHA256" ]; then')"
for v in l_pieces l_magic l_kind l_exist l_sync l_drop l_bksha l_ksha l_ssha l_bk l_bkv l_umount l_sdd l_sflush l_sread l_kdd l_kflush l_kread; do
  [[ -n "${!v}" ]] || fail "missing step $v"
done
(( l_magic < l_bk && l_kind < l_exist && l_exist < l_bk && l_bk < l_sync && l_sync < l_drop && l_drop < l_bksha \
   && l_bksha < l_bkv && l_ksha < l_bk && l_ssha < l_bk && l_bk < l_bkv && l_bkv < l_umount && l_umount < l_sdd && l_sdd < l_sflush \
   && l_sflush < l_sread && l_sread < l_kdd && l_kdd < l_kflush && l_kflush < l_kread )) \
  || fail "order: boot-image check, kernel identified, no overwrite, dry run < backup < sync < drop caches < backup verified < system write < flush < read-back < kernel write < flush < read-back"
(( l_pieces < l_ssha )) || fail "order: pieces check < dry run"
# The read-back counts IMG_BYTES (more than 2^31) with head -c: a recovery whose head cannot take
# that count stops before the dry run and any write, not after the write.
head_line="$(grep -n '^head -c "$IMG_BYTES" /dev/null 2>/dev/null || abort ' "$code" | cut -d: -f1)"
[[ -n "$head_line" ]] || fail "no check that head can count IMG_BYTES"
(( head_line < l_ssha && head_line < l_bk )) || fail "order: head count check < dry run < any write"
[[ "$(tail -n 1 "$code")" == "exit 0" ]] || fail "does not end with exit 0"

# Device and vendor checks, and the texts.
grep -q '\*jkm\*|\*JKM\*|\*Jackman\*|\*jackman\*|\*JACKMAN\*) ui_print "Device: $DEV" ;;' "$code" || fail "device check"
grep -q '\*) abort "this zip is only for the Huawei Y9 2019' "$code" || fail "device refusal"
# A recovery that reports only the chip (kirin710, as in TARGET_OTA_ASSERT_DEVICE) is accepted
# with a warning, and then only with exactly the JKM-LX2's system partition size AND a kernel
# identified as the stock JKM-LX2 one or this Iceows one; both checked before anything is written.
grep -qx 'JKM_SYSTEM_BYTES=22573744128' "$code" || fail "JKM-LX2 (repartitioned) system partition size constant"
grep -qx '    \*kirin710\*|\*Kirin710\*|\*KIRIN710\*)' "$code" || fail "kirin710 device branch"
grep -qx '        SOC_ONLY=1' "$code" || fail "kirin710 branch does not set SOC_ONLY"
grep -q 'The recovery reports only the Kirin 710 chip' "$code" || fail "kirin710 warning"
l_socsize="$(grep -nxF 'if [ "$SOC_ONLY" = 1 ] && [ "$SYS_BYTES" != "$JKM_SYSTEM_BYTES" ]; then' "$code" | cut -d: -f1)"
l_sockern="$(grep -nxF 'if [ "$SOC_ONLY" = 1 ] && [ "$KKIND" = unknown ]; then' "$code" | cut -d: -f1)"
[[ -n "$l_socsize" && -n "$l_sockern" ]] || fail "kirin710: no exact system size check or no unknown-kernel refusal"
for l in "$l_socsize" "$l_sockern"; do
  grep -q '^    abort "the recovery reports only' <<< "$(sed -n "$((l + 1))p" "$code")" || fail "kirin710 check at line $l does not abort"
done
l_sysbytes="$(line 'SYS_BYTES="$(size_of "$SYS")"')"
(( l_sysbytes < l_socsize && l_socsize < l_exist && l_kind < l_sockern && l_sockern < l_exist && l_sockern < l_ksha && l_sockern < l_bk )) \
  || fail "order: kirin710 checks after the size read / kernel identification and before the dry run, the backup and any write"
# With only kirin710: another Huawei/Honor model code in the recovery's or the vendor's
# properties stops it, before the dry run, the backup and any write.
grep -qx 'other_model() {' "$code" || fail "kirin710: no other_model()"
grep -qF '[A-Z][A-Z][A-Z]-[A-Z]*[0-9]*|HW[A-Z][A-Z][A-Z]|HW[A-Z][A-Z][A-Z]-[A-Z]*) set +f; echo "$w"; return 0 ;;' "$code" || fail "kirin710: other_model() patterns"
grep -qxF '    OTHER="$(other_model "$DEV")"' "$code" || fail "kirin710: recovery properties not checked for another model"
grep -qxF '    [ -n "$OTHER" ] || OTHER="$(other_model "$VIDENT")"' "$code" || fail "kirin710: vendor properties not checked for another model"
l_other="$(grep -nxF 'if [ "$SOC_ONLY" = 1 ] && [ -n "$OTHER" ]; then' "$code" | cut -d: -f1)"
[[ -n "$l_other" ]] || fail "kirin710: no other-model refusal"
grep -q '^    abort "the recovery reports only' <<< "$(sed -n "$((l_other + 1))p" "$code")" || fail "kirin710 other-model check does not abort"
(( l_other < l_exist && l_other < l_ksha && l_other < l_bk )) || fail "order: kirin710 other-model check before the dry run, the backup and any write"
grep -q '\[ "$VNDK" != "28" \]' "$code" || fail "VNDK 28 check"
grep -q 'if \[ -z "$VNDK" \] && \[ "$VSDK" = "28" \]; then' "$code" || fail "VNDK fallback"
grep -q 'grep -q " $SD_DIR " "$MOUNTS"' "$code" || fail "microSD mounted check"
grep -q 'fastboot flash kernel $RESTORE_NAME' "$code" || fail "fastboot restore instructions"
grep -q 'Not boot-tested' "$code" || fail "not boot-tested notice"
grep -q 'permissive' "$code" || fail "SELinux permissive notice"
grep -q 'Tap Reboot system now' "$code" || fail "reboot instruction"
grep -q 'choose Factory data reset (ERASES the' "$code" || fail "bootloop instructions"

# Sizes, checksums and the zip's contents.
sys_sha="$(sha256sum "$sys_img" | cut -d' ' -f1)"
kern_sha="$(sha256sum "$kern_img" | cut -d' ' -f1)"
sys_bytes="$(stat -c %s "$sys_img")"
(( sys_bytes <= part_bytes )) || fail "system.img ($sys_bytes) is larger than the partition ($part_bytes)"
[[ "$(head -c 8 "$kern_img")" == "ANDROID!" ]] || fail "kernel.img is not an Android boot image"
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
grep -q "^KERNEL_BYTES=$(stat -c %s "$kern_img")\$" "$code" || fail "KERNEL_BYTES"
grep -q "^KERNEL_SHA256=$kern_sha\$" "$code" || fail "KERNEL_SHA256"
entries="$(unzip -Z1 "$zip" | grep -v '^META-INF/\(MANIFEST.MF\|[A-Z0-9_-]*\.\(SF\|RSA\)\)$' | sort | tr '\n' ' ')"
[[ "$entries" == "META-INF/com/google/android/update-binary META-INF/com/google/android/updater-script experience-README.txt experience-build-info.json kernel.img $(tr '\n' ' ' <<< "$pieces")" ]] \
  || fail "unexpected zip entries: $entries"
[[ "$(unzip -p "$zip" kernel.img | sha256sum | cut -d' ' -f1)" == "$kern_sha" ]] || fail "kernel.img in the zip"
# shellcheck disable=SC2086
[[ "$(for p in $pieces; do unzip -p "$zip" "$p"; done | sha256sum | cut -d' ' -f1)" == "$sys_sha" ]] || fail "system.img pieces in the zip"
echo "installer OK: system $sys_bytes bytes ($n_pieces pieces) sha256 $sys_sha; kernel sha256 $kern_sha; backs up the kernel to the microSD card first; no wipe, no reboot"

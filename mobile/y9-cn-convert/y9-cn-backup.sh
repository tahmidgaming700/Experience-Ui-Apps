#!/usr/bin/env bash
# y9-cn-backup.sh: READ-ONLY check and backup before converting a Huawei Y9 2019 (JKM) to the
# Chinese JKM-AL20 firmware.
#
# Run on a PC with adb, the phone in TWRP and connected by USB:
#     bash y9-cn-backup.sh <folder for the backup>
#
# It never writes, erases or formats anything on the phone: every phone command only reads
# (getprop, cat, ls, strings, sha256sum, dd if=...). The firmware partitions the conversion
# overwrites are copied to the PC with their sha256, so you can put back TWRP, the Altura kernel, Internet Recovery and the modem
# NV later. The large Android images (system, vendor, odm, product, cust, cache, userdata) are NOT
# copied, so this is not a full image of the phone. It also reads oeminfo and says whether it now
# names the JKM-AL20 and region all/cn, and nothing else.
#
# Exit codes: 0 backup complete and oeminfo ready for the conversion; 3 backup complete but oeminfo
# is NOT ready (do not convert); 1 error.
set -euo pipefail
# Git Bash: do not turn the phone paths in adb arguments into Windows paths.
export MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'

die() { printf 'y9-cn-backup: %s\n' "$*" >&2; exit 1; }
say() { printf '%s\n' "$*"; }

[ $# -eq 1 ] || die "usage: bash y9-cn-backup.sh <folder for the backup>"
OUT=$1
command -v adb >/dev/null 2>&1 || die "adb not found (install Android platform-tools)"
command -v sha256sum >/dev/null 2>&1 || die "sha256sum not found"

ash() { adb shell "$@" | tr -d '\r'; }

state=$(adb get-state 2>/dev/null | tr -d '\r' || true)
[ "$state" = recovery ] || die "the phone is not in recovery (adb get-state: '${state:-none}'); boot TWRP first"
[ "$(ash id -u)" = 0 ] || die "adb is not root; this needs TWRP's root adb"

# by-name folder
BYNAME=""
for d in /dev/block/by-name /dev/block/bootdevice/by-name; do
    if [ "$(ash "[ -e $d/oeminfo ] && echo yes" || true)" = yes ]; then BYNAME=$d; break; fi
done
[ -n "$BYNAME" ] || die "no by-name folder with an oeminfo partition: is this a Huawei Kirin phone?"

# Shown for the record only; readiness is decided by oeminfo below.
board=$(ash "getprop ro.product.board; getprop ro.board.platform; getprop ro.product.device" | tr '\n' ' ') \
    || die "cannot read the phone's properties"
say "phone: $board"
present=$(ash "ls -1 $BYNAME") || die "cannot list $BYNAME"
printf '%s\n' "$present" | grep -qx 'xloader' || die "no xloader partition in $BYNAME: not the expected Kirin layout"

mkdir -p "$OUT"
[ -z "$(ls -A "$OUT")" ] || die "$OUT is not empty; use a new folder"
OUT=$(cd -- "$OUT" >/dev/null && pwd)

# --- 1. oeminfo: does it now say JKM-AL20 and all/cn? (read only) ------------------------------
ash "strings $BYNAME/oeminfo 2>/dev/null || cat $BYNAME/oeminfo" | LC_ALL=C grep -aoE 'JKM-[A-Z]{2}[0-9]{1,2}[A-Za-z]?|[a-z]+/[a-z]+' \
    | sort | uniq -c > "$OUT/oeminfo-strings.txt" || true
say "oeminfo strings (model and vendor/country):"
sed 's/^/    /' "$OUT/oeminfo-strings.txt"
ready=1
grep -q 'JKM-AL20' "$OUT/oeminfo-strings.txt" || { say "!! oeminfo does not name JKM-AL20"; ready=0; }
grep -qE ' all/cn$' "$OUT/oeminfo-strings.txt" || { say "!! oeminfo does not have vendor/country all/cn"; ready=0; }
# Anything left of the old identity means a partial edit: not ready.
if grep -E ' JKM-' "$OUT/oeminfo-strings.txt" | grep -qvE ' JKM-AL20$'; then
    say "!! oeminfo also names another JKM model (for example the JKM-LX2)"; ready=0
fi
if grep -qE ' hw/[a-z]+$' "$OUT/oeminfo-strings.txt"; then
    say "!! oeminfo still has an hw/... vendor/country as well"; ready=0
fi

# --- 2. battery -----------------------------------------------------------------------------------
bat=$(ash "cat /sys/class/power_supply/Battery/capacity 2>/dev/null || cat /sys/class/power_supply/battery/capacity 2>/dev/null" || true)
say "battery: ${bat:-unknown}%"
case "$bat" in ''|*[!0-9]*) say "!! battery level unknown"; ready=0 ;; *) [ "$bat" -ge 50 ] || { say "!! battery below 50%"; ready=0; } ;; esac

# --- 3. layout facts --------------------------------------------------------------------------------
ash "ls -l $BYNAME" > "$OUT/by-name.txt" || die "cannot list $BYNAME"
ash "cat /proc/partitions" > "$OUT/partitions.txt" || die "cannot read /proc/partitions"
ash "getprop" > "$OUT/getprop.txt" || true

# --- 4. read-only copies of the firmware partitions the conversion overwrites, the NV and oeminfo ---
PARTS="oeminfo nvme modemnvm_factory modemnvm_backup modemnvm_img modemnvm_system modemnvm_update
modemnvm_cust xloader fastboot dts dto vbmeta kernel recovery_ramdisk recovery_vendor recovery_vbmeta
erecovery_kernel erecovery_ramdisk erecovery_vendor erecovery_vbmeta teeos trustfirmware hhee fw_lpm3
vector sensorhub fw_hifi isp_firmware eng_vendor eng_system modem_fw hisee_img hisee_fs patch"
# Without these the backup is useless for getting back: a missing one is an error.
REQUIRED="oeminfo nvme xloader fastboot kernel recovery_ramdisk erecovery_ramdisk"
for p in $REQUIRED; do
    printf '%s\n' "$present" | grep -qx "$p" || die "no $p partition in $BYNAME; not the expected layout"
done
skipped=""
: > "$OUT/SHA256SUMS"
for p in $PARTS; do
    printf '%s\n' "$present" | grep -qx "$p" || { say "   (no $p partition, skipped)"; skipped="$skipped $p"; continue; }
    printf '   copying %-20s' "$p"
    adb exec-out "dd if=$BYNAME/$p bs=1048576 2>/dev/null" > "$OUT/$p.img"
    phone=$(ash "sha256sum $BYNAME/$p" | awk '{print $1}') || phone=""
    pc=$(sha256sum "$OUT/$p.img" | awk '{print $1}')
    if [ -z "$phone" ] || [ "$phone" != "$pc" ]; then
        die "copy of $p does not match the phone (phone ${phone:-?}, PC $pc)"
    fi
    printf '%s  %s.img\n' "$pc" "$p" >> "$OUT/SHA256SUMS"
    printf ' %s bytes, sha256 ok\n' "$(wc -c < "$OUT/$p.img" | tr -d ' ')"
done

# --- 5. the start of each internal disk (partition tables), read only -------------------------------
disks=$(ash "ls -1 /sys/block" | grep -E '^(sd[a-z]|mmcblk0)$' || true)
for d in $disks; do
    if [ "$d" = mmcblk0 ]; then
        # on phones with UFS storage mmcblk0 is the microSD card, not an internal disk
        [ "$(ash "cat /sys/block/mmcblk0/device/type" || true)" = MMC ] || continue
    fi
    printf '   copying first 1 MiB of %s\n' "$d"
    adb exec-out "dd if=/dev/block/$d bs=4096 count=256 2>/dev/null" > "$OUT/disk-$d-first1MiB.bin"
    (cd "$OUT" && sha256sum "disk-$d-first1MiB.bin") >> "$OUT/SHA256SUMS"
done

{
    echo "Huawei Y9 2019 backup before the Chinese conversion"
    echo "Made by y9-cn-backup.sh on $(date -u '+%Y-%m-%d %H:%M UTC'). Read-only; nothing was written to the phone."
    echo "phone: $board"
    echo "partitions not present (skipped):${skipped:- none}"
    echo "Not copied: system, vendor, odm, product, cust, cache, userdata (this is not a full image)."
    echo "oeminfo ready for JKM-AL20 all/cn: $([ $ready = 1 ] && echo yes || echo NO)"
    echo
    echo "Keep this folder. It is the only copy of your NV (nvme, modemnvm_*) and oeminfo as they were"
    echo "before the conversion, and of TWRP (recovery_ramdisk), the kernel and Internet Recovery"
    echo "(erecovery_*). Do not flash any of it without reading docs/y9-cn-convert/README.md."
} > "$OUT/BACKUP-INFO.txt"

say ""
say "backup complete: $OUT"
if [ $ready = 1 ]; then
    say "oeminfo names JKM-AL20 with all/cn: ready for the conversion (read the guide first)."
    exit 0
fi
say "NOT READY: fix the items marked !! before converting. The backup itself is complete."
exit 3

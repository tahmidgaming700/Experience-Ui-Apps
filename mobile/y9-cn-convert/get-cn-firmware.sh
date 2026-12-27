#!/usr/bin/env bash
# get-cn-firmware.sh: download the official Chinese firmware for the JKM-AL20 (all/cn),
# JKM-LGRP1-CHN 9.1.0.231, from Huawei's own update server and check every file.
#
#     bash get-cn-firmware.sh <download folder>
#
# Needs curl and md5sum (or md5). About 3.7 GB. Downloads resume if interrupted: run it again.
# It only downloads; it never talks to the phone. The files are Huawei's, unchanged.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
LOCK=$HERE/firmware.lock
die() { printf 'get-cn-firmware: %s\n' "$*" >&2; exit 1; }

[ $# -eq 1 ] || die "usage: bash get-cn-firmware.sh <download folder>"
[ -f "$LOCK" ] || die "firmware.lock not found next to this script"
command -v curl >/dev/null 2>&1 || die "curl not found"
if command -v md5sum >/dev/null 2>&1; then md5() { md5sum < "$1" | awk '{print toupper($1)}'; }
elif command -v md5 >/dev/null 2>&1; then md5() { command md5 -q "$1" | tr '[:lower:]' '[:upper:]'; }
else die "md5sum (or md5) not found"; fi

OUT=$1
mkdir -p "$OUT"
OUT=$(cd -- "$OUT" >/dev/null && pwd)

# HuRUpdater's names for the three packages (see docs/y9-cn-convert/README.md)
target_name() {
    case "$1" in
        base) echo update.zip ;;
        cust) echo update_all_hw.zip ;;
        preload) echo update_data_public.zip ;;
        *) die "unknown role $1" ;;
    esac
}

# Read firmware.lock once; tolerate CRLF and a missing final newline.
rows=()
while IFS= read -r line || [ -n "$line" ]; do
    line=${line%$'\r'}
    case "$line" in ''|'#'*) continue ;; esac
    rows+=("$line")
done < "$LOCK"
[ "${#rows[@]}" -eq 3 ] || die "firmware.lock must list 3 packages, found ${#rows[@]}"

# Space still needed: skip finished files and count what a .part already holds.
need=0
for row in "${rows[@]}"; do
    IFS='|' read -r role list file sum size <<< "$row"
    dest=$OUT/$(target_name "$role")
    if [ -f "$dest" ] && [ "$(wc -c < "$dest" | tr -d ' ')" = "$size" ]; then continue; fi
    have=0
    if [ -f "$dest.part" ]; then have=$(wc -c < "$dest.part" | tr -d ' '); fi
    if [ "$have" -lt "$size" ]; then need=$((need + size - have)); fi
done
avail_kib=$(df -Pk "$OUT" 2>/dev/null | awk 'NR==2 {print $4}') || avail_kib=""
if [ -n "$avail_kib" ] && [ $((avail_kib * 1024)) -lt $((need + 104857600)) ]; then
    die "not enough free space in $OUT: need $((need / 1048576)) MiB plus 100 MiB"
fi

for row in "${rows[@]}"; do
    IFS='|' read -r role list file sum size <<< "$row"
    base=${list%/filelist.xml}
    dest=$OUT/$(target_name "$role")
    echo "== $role: $file ($size bytes)"

    # The server's own file list must still name the same file, md5 and size.
    xml=$(curl -fsSL --retry 5 "$list") || die "cannot read $list"
    printf '%s' "$xml" | tr -d '\r\n' | grep -q "<spath>$file</spath><dpath>$file</dpath><operation>c</operation><md5>$sum</md5><size>$size</size>" \
        || die "Huawei's file list for $role no longer matches firmware.lock; not downloading"

    if [ -f "$dest" ] && [ "$(wc -c < "$dest" | tr -d ' ')" = "$size" ] && [ "$(md5 "$dest")" = "$sum" ]; then
        echo "   already downloaded and checked"
        continue
    fi
    part=$dest.part
    # Each try resumes from what is already in the .part file; a stalled transfer is retried.
    ok=0
    for _try in 1 2 3 4 5 6 7 8 9 10; do
        if curl -fL --speed-limit 10240 --speed-time 60 -C - -o "$part" "$base/$file"; then ok=1; break; fi
        sleep 5
    done
    [ "$ok" = 1 ] || die "download of $file failed; run again to resume (or delete $part to start over)"
    got=$(wc -c < "$part" | tr -d ' ')
    [ "$got" = "$size" ] || die "$file: got $got bytes, expected $size; delete $part and run again"
    [ "$(md5 "$part")" = "$sum" ] || die "$file: md5 does not match Huawei's file list; delete $part and run again"
    mv "$part" "$dest"
    echo "   ok: md5 $sum"
done

{
    echo "JKM-AL20 all/cn, JKM-LGRP1-CHN 9.1.0.231, official Huawei packages (unchanged)"
    for row in "${rows[@]}"; do
        IFS='|' read -r role list file sum size <<< "$row"
        echo "$(target_name "$role")  <-  $file  md5 $sum  $size bytes"
    done
} > "$OUT/FILES.txt"
echo
echo "All three packages downloaded and checked in $OUT:"
cat "$OUT/FILES.txt"

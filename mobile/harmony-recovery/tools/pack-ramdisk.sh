#!/usr/bin/env bash
# Pack a complete Harmony Recovery ramdisk (gzip'd cpio) for the given binary.
#
#   pack-ramdisk.sh <binary> <fstab> <out.cpio.gz> [init]
#
# Layout: /init (the static rinit, PID 1) execs /sbin/recovery, which is a
# symlink to the chosen binary; /init.rc and /etc/recovery.fstab are carried too.
# With [init] this is a complete recovery rootfs: scripts/twrp/bootimg_v0.py
# repack swaps it into the stock JKM-LX2 recovery boot image (reusing the stock
# kernel + header) to make the flashable recovery_ramdisk / erecovery_ramdisk .img.
# Compile-only; never booted on a device (boot_tested=false).
set -euo pipefail
BIN=${1:?binary}; FSTAB=${2:?fstab}; OUT=${3:?out}; INIT=${4:-}
STAGE=$(mktemp -d); trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE"/{sbin,etc,tmp,sideload,proc,sys,dev,system/bin}
base=$(basename "$BIN")
install -m 0755 "$BIN" "$STAGE/sbin/$base"
ln -sf "$base" "$STAGE/sbin/recovery"
install -m 0644 mobile/harmony-recovery/init.rc "$STAGE/init.rc"
install -m 0644 "$FSTAB" "$STAGE/etc/recovery.fstab"
[ -n "$INIT" ] && install -m 0755 "$INIT" "$STAGE/init"
( cd "$STAGE" && find . | LC_ALL=C sort | cpio -o -H newc --quiet ) | gzip -9 > "$OUT"
echo "wrote $OUT ($(stat -c%s "$OUT") bytes)"

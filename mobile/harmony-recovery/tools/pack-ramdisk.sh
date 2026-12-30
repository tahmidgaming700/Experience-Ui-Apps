#!/usr/bin/env bash
# Pack a complete Harmony Recovery ramdisk (gzip'd cpio) for the given binary.
#
#   pack-ramdisk.sh <binary> <fstab> <out.cpio.gz> [init] [toolsdir]
#
# Layout: /init (the static rinit, PID 1) execs /sbin/recovery (a symlink to the
# chosen binary); /init.rc and /etc/recovery.fstab are carried too.
#
# With [toolsdir] (the output of tools/build-userspace.sh) the ramdisk also gets a
# real userspace so the recovery's system()/exec calls actually work on-device:
#   /sbin/busybox          static busybox
#   /bin/sh, /sbin/sh      -> busybox (C system() execs /bin/sh, so this is required)
#   /sbin/<applet>         -> busybox for dd, gzip, gunzip, zcat, unzip, mount, umount,
#                            mkfs.vfat, mkdosfs, blkid, sync, reboot, poweroff, and the
#                            coreutils update-binary needs
#   /sbin/mke2fs, mkfs.ext4, mkfs.f2fs   the ext4/f2fs makers (+ /lib closure)
# Without [toolsdir] the ramdisk is the minimal rinit+binary rootfs only (backup,
# install-zip, format, sideload would have nothing to call).
#
# scripts/twrp/bootimg_v0.py repack swaps the cpio into the stock JKM-LX2 recovery
# boot image (reusing the stock kernel + v0 header) to make the flashable .img.
# Compile-only; never booted on a device (boot_tested=false).
set -euo pipefail
BIN=${1:?binary}; FSTAB=${2:?fstab}; OUT=${3:?out}; INIT=${4:-}; TOOLS=${5:-}
STAGE=$(mktemp -d); trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE"/{sbin,bin,lib,etc,tmp,sideload,proc,sys,dev,system/bin}
base=$(basename "$BIN")
install -m 0755 "$BIN" "$STAGE/sbin/$base"
ln -sf "$base" "$STAGE/sbin/recovery"
install -m 0644 mobile/harmony-recovery/init.rc "$STAGE/init.rc"
install -m 0644 "$FSTAB" "$STAGE/etc/recovery.fstab"
[ -n "$INIT" ] && install -m 0755 "$INIT" "$STAGE/init"

if [ -n "$TOOLS" ]; then
  [ -f "$TOOLS/busybox" ] || { echo "pack-ramdisk: $TOOLS/busybox missing" >&2; exit 1; }
  install -m 0755 "$TOOLS/busybox" "$STAGE/sbin/busybox"
  # C system() execs the literal /bin/sh, so this symlink is what makes every
  # dd/gzip/unzip/mkfs call in the recovery resolve. /sbin/sh too (PATH=/sbin:...).
  ln -sf ../sbin/busybox "$STAGE/bin/sh"
  ln -sf busybox "$STAGE/sbin/sh"
  # busybox applet symlinks (can't run `busybox --install` from an x86 packer, so
  # create them by hand for exactly what the recovery and update-binary scripts use).
  for a in dd gzip gunzip zcat unzip tar mount umount mkfs.vfat mkdosfs blkid \
           sync reboot poweroff ls cat cp mv rm mkdir rmdir ln chmod chown \
           grep sed find dmesg mknod sleep echo printf test true false; do
    ln -sf busybox "$STAGE/sbin/$a"
  done
  # ext4/f2fs makers (musl-dynamic) + their lib closure + the musl loader.
  [ -d "$TOOLS/sbin" ] && cp -a "$TOOLS/sbin/." "$STAGE/sbin/"
  [ -d "$TOOLS/lib" ]  && cp -a "$TOOLS/lib/."  "$STAGE/lib/"
  [ -f "$TOOLS/tools.json" ] && install -m 0644 "$TOOLS/tools.json" "$STAGE/etc/userspace-tools.json"
fi

( cd "$STAGE" && find . | LC_ALL=C sort | cpio -o -H newc --quiet ) | gzip -9 > "$OUT"
echo "wrote $OUT ($(stat -c%s "$OUT") bytes)"

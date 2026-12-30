#!/bin/sh
#
# Build the aarch64 userspace Harmony Recovery bundles into its ramdisk so the
# features actually RUN on a device instead of failing "command not found":
# backup (dd | gzip), restore (gzip -dc | dd), install-zip (unzip + the shell that
# runs META-INF/.../update-binary), mount, and format (mkfs.*). Without these, the
# recovery C code's system()/exec calls have nothing to call.
#
# Runs INSIDE an Alpine Linux 3.20 arm64 container (CI: the ubuntu-24.04-arm runner;
# locally: docker run --platform linux/arm64):
#
#   docker run --rm -v "$PWD:/repo:ro" -v "$OUT:/out" alpine:3.20 \
#       sh /repo/mobile/harmony-recovery/tools/build-userspace.sh /out
#
# Output (<out>/):
#   busybox          Alpine busybox-static, fully static: sh, dd, gzip, gunzip, zcat,
#                    unzip, mount, umount, ls, cat, cp, mv, rm, mkdir, ln, chmod, sync,
#                    reboot, poweroff, mkfs.vfat/mkdosfs, blkid, find, grep, sed, dmesg
#   sbin/mke2fs      e2fsprogs (makes ext2/3/4); mkfs.ext4 is a symlink to it
#   sbin/mkfs.f2fs   f2fs-tools (makes f2fs, the /data filesystem)
#   lib/             ld-musl-aarch64.so.1 + the shared-lib closure the two makers need
#   tools.json       Alpine package versions + sha256 of every output (provenance)
#
# NOT built here: adbd. There is no clean static aarch64 adbd to pin, so ADB sideload
# stays documented as "needs adbd, not yet bundled" rather than faked. busybox and the
# fs makers come from Alpine's cryptographically-signed apk repository (apk verifies the
# index + packages), so no hand-pinned source hashes are invented here.
#
# Compile-only. Nothing here has been booted on a device (boot_tested=false).
set -eu
OUT=${1:?usage: build-userspace.sh <out-dir>}
mkdir -p "$OUT" "$OUT/sbin" "$OUT/lib"
OUT=$(cd "$OUT" && pwd)
[ "$(uname -m)" = aarch64 ] || { echo "[userspace] must run on aarch64 (got $(uname -m))"; exit 1; }
[ -f /etc/alpine-release ] || { echo "[userspace] must run in an Alpine container"; exit 1; }

echo "[userspace] apk packages"
apk add --no-cache -q busybox-static e2fsprogs f2fs-tools

# 1. busybox: fully static, no loader/libs needed.
install -m 0755 /bin/busybox.static "$OUT/busybox"

# 2. the ext4 and f2fs makers Alpine ships (musl-dynamic).
mke2fs_path=$(command -v mke2fs || echo /sbin/mke2fs)
f2fs_path=$(command -v mkfs.f2fs || echo /sbin/mkfs.f2fs)
[ -x "$mke2fs_path" ] || { echo "[userspace] mke2fs missing"; exit 1; }
[ -x "$f2fs_path" ]   || { echo "[userspace] mkfs.f2fs missing"; exit 1; }
install -m 0755 "$mke2fs_path" "$OUT/sbin/mke2fs"
install -m 0755 "$f2fs_path"   "$OUT/sbin/mkfs.f2fs"
ln -sf mke2fs "$OUT/sbin/mkfs.ext4"   # mke2fs -t ext4; volume_format calls mkfs.ext4

# 3. copy the full shared-lib closure (+ the musl loader) the two makers need.
LD=$(ls /lib/ld-musl-*.so.1 2>/dev/null | head -n1)
[ -n "$LD" ] || { echo "[userspace] musl loader missing"; exit 1; }
install -m 0755 "$LD" "$OUT/lib/$(basename "$LD")"
for b in "$OUT/sbin/mke2fs" "$OUT/sbin/mkfs.f2fs"; do
  "$LD" --list "$b" 2>/dev/null | awk '/=> \//{print $3}' | while read -r lib; do
    [ -f "$lib" ] && install -m 0644 "$lib" "$OUT/lib/$(basename "$lib")"
  done
done

# 4. provenance: package versions + sha256 of every shipped file.
pkgver() { apk list -I "$1" 2>/dev/null | awk 'NR==1{print $1}'; }
{
  printf '{\n'
  printf '  "alpine": "%s",\n' "$(cat /etc/alpine-release)"
  printf '  "packages": {"busybox-static": "%s", "e2fsprogs": "%s", "f2fs-tools": "%s"},\n' \
    "$(pkgver busybox-static)" "$(pkgver e2fsprogs)" "$(pkgver f2fs-tools)"
  printf '  "adbd": "not bundled (ADB sideload needs it)",\n'
  printf '  "sha256": {\n'
  first=1
  for f in "$OUT/busybox" "$OUT"/sbin/* "$OUT"/lib/*; do
    [ -f "$f" ] || continue
    h=$(sha256sum "$f" | cut -d' ' -f1)
    rel=${f#"$OUT"/}
    [ "$first" -eq 1 ] || printf ',\n'
    first=0
    printf '    "%s": "%s"' "$rel" "$h"
  done
  printf '\n  }\n}\n'
} > "$OUT/tools.json"

echo "[userspace] done ($(du -sh "$OUT" | cut -f1)):"
ls -R "$OUT" >&2

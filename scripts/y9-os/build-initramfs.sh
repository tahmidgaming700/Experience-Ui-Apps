#!/usr/bin/env bash
# Build the Altura OS Mobile (Y9) 1.0 initramfs cpio (design D4, 5.2).
#
#   scripts/y9-os/build-initramfs.sh [--ci] [--out DIR] [--no-planb]
#
# Steps:
#   1. download the release .deb files of mobile/y9-os/initramfs/pins.txt from the Debian
#      snapshot (cached in $Y9OS_DEB_CACHE), check size and sha256, unpack them;
#   2. build altura-reboot (-nostdlib -static -Os, raw syscalls) with $CROSS_CC and check that
#      no C library or interpreter is linked;
#   3. write the cpio with scripts/y9-os/mkcpio.py from files.txt (deterministic newc);
#   4. check the content rules (<= 8 MiB, top level, no /eng, no *.ko, no plan-B marker);
#   5. --ci: build everything a second time in a fresh directory and require the same sha256;
#   6. the plan-B recovery_ramdisk image (workflow artifact only, never a release asset).
#
# Outputs in DIR (default out/y9-os/initramfs):
#   AlturaOS-Mobile-Y9-1.0-initramfs.cpio, initramfs-manifest.txt,
#   AlturaOS-Mobile-Y9-1.0-planb-recovery_ramdisk.img
#
# Environment: SOURCE_DATE_EPOCH (default 1798070400 = 2026-12-24 00:00 UTC), CROSS_CC
# (default aarch64-linux-gnu-gcc), Y9OS_DEB_CACHE (default DIR/debs).
set -euo pipefail

REPO=$(cd "$(dirname "$0")/../.." && pwd)
IDIR="$REPO/mobile/y9-os/initramfs"
OUT="$REPO/out/y9-os/initramfs"
CI_MODE=0
PLANB=1
while [ $# -gt 0 ]; do
	case $1 in
	--ci) CI_MODE=1 ;;
	--out)
		OUT=$2
		shift
		;;
	--no-planb) PLANB=0 ;;
	-h | --help)
		sed -n '2,24p' "$0"
		exit 0
		;;
	*)
		echo "unknown argument: $1" >&2
		exit 2
		;;
	esac
	shift
done
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-1798070400}"
CROSS_CC="${CROSS_CC:-aarch64-linux-gnu-gcc}"
CACHE="${Y9OS_DEB_CACHE:-$OUT/debs}"
CPIO_NAME=AlturaOS-Mobile-Y9-1.0-initramfs.cpio
PLANB_NAME=AlturaOS-Mobile-Y9-1.0-planb-recovery_ramdisk.img
MAX_CPIO=8388608
ALLOW_TOP=/init,/dev,/proc,/sys,/run,/root,/altura

die() {
	echo "build-initramfs: ERROR: $*" >&2
	exit 1
}

SNAPSHOT=$(sed -n 's/^SNAPSHOT=//p' "$IDIR/pins.txt")
[ -n "$SNAPSHOT" ] || die "no SNAPSHOT= line in pins.txt"

# fetch_pins USE DESTDIR: download, verify and unpack every pin line of USE into DESTDIR/<pkg>.
fetch_pins() {
	local use=$1 dest=$2 u pkg ver path sha size file got gotsize
	mkdir -p "$CACHE" "$dest"
	while read -r u pkg ver path sha size; do
		[ "$u" = "$use" ] || continue
		file="$CACHE/${path##*/}"
		if [ ! -f "$file" ] || [ "$(sha256sum "$file" | cut -d ' ' -f 1)" != "$sha" ]; then
			echo "fetch $pkg $ver"
			curl -fsSL --retry 5 --retry-delay 5 -o "$file.part" "$SNAPSHOT/$path"
			mv "$file.part" "$file"
		fi
		got=$(sha256sum "$file" | cut -d ' ' -f 1)
		gotsize=$(stat -c %s "$file")
		[ "$got" = "$sha" ] || die "$pkg: sha256 $got, pinned $sha"
		[ "$gotsize" = "$size" ] || die "$pkg: size $gotsize, pinned $size"
		rm -rf "${dest:?}/$pkg"
		mkdir -p "$dest/$pkg"
		dpkg-deb -x "$file" "$dest/$pkg"
		echo "pin ok: $pkg $ver $sha" >>"$dest/pins-verified.txt"
	done < <(grep -v '^#' "$IDIR/pins.txt" | grep -v '^SNAPSHOT=' | grep -v '^[[:space:]]*$')
}

# build_reboot OUTFILE
build_reboot() {
	"$CROSS_CC" -nostdlib -static -Os -ffreestanding -fno-stack-protector \
		-fno-asynchronous-unwind-tables -fno-pie -no-pie -Wall -Wextra -Werror \
		-Wl,--build-id=none -s -o "$1" "$IDIR/src/altura-reboot.c"
	local readelf=${CROSS_CC%gcc}readelf
	command -v "$readelf" >/dev/null 2>&1 || readelf=readelf
	if grep -qi interp <<<"$("$readelf" -l "$1")"; then
		die "altura-reboot has an interpreter"
	fi
	if grep -q NEEDED <<<"$("$readelf" -d "$1" 2>&1)"; then
		die "altura-reboot links a shared library"
	fi
	if ! grep -q AArch64 <<<"$("$readelf" -h "$1")"; then
		die "altura-reboot is not an AArch64 binary"
	fi
}

# build_once WORKDIR: full build into WORKDIR; prints nothing on stdout but the cpio path.
build_once() {
	local work=$1
	rm -rf "$work"
	mkdir -p "$work/deb" "$work/build"
	fetch_pins release "$work/deb" >&2
	build_reboot "$work/build/altura-reboot"
	python3 "$REPO/scripts/y9-os/mkcpio.py" --files "$IDIR/files.txt" \
		--map "repo=$REPO" --map "deb=$work/deb" --map "build=$work/build" \
		--allow-top "$ALLOW_TOP" --epoch "$SOURCE_DATE_EPOCH" \
		--manifest "$work/cpio-manifest.txt" -o "$work/$CPIO_NAME" >&2
	echo "$work/$CPIO_NAME"
}

# check_cpio FILE: content rules of 5.2 acceptance.
check_cpio() {
	local size list
	size=$(stat -c %s "$1")
	[ "$size" -le "$MAX_CPIO" ] || die "cpio is $size bytes (> $MAX_CPIO)"
	list=$(python3 "$REPO/scripts/y9-os/mkcpio.py" --list "$1")
	if grep -q '^/eng[ /]' <<<"$list"; then die "cpio contains /eng"; fi
	if grep -q '\.ko ' <<<"$list"; then die "cpio contains a kernel module"; fi
	if grep -q '^/altura/etc/planb ' <<<"$list"; then die "cpio contains the plan-B marker"; fi
	grep -q '^/dev/console char 0600 5:1$' <<<"$list" || die "/dev/console is not char 5:1 0600"
	grep -q '^/root dir 0700 ' <<<"$list" || die "/root is not a 0700 directory"
	grep -q '^/init file 0755 ' <<<"$list" || die "/init missing"
	if cut -d ' ' -f 1 <<<"$list" | cut -d / -f 2 | sort -u |
		grep -vxE 'init|dev|proc|sys|run|root|altura' >/dev/null; then
		die "unexpected top-level entries"
	fi
}

CPIO1=$(build_once "$OUT/work1")
check_cpio "$CPIO1"
SHA1=$(sha256sum "$CPIO1" | cut -d ' ' -f 1)
if [ "$CI_MODE" = 1 ]; then
	CPIO2=$(build_once "$OUT/work2")
	SHA2=$(sha256sum "$CPIO2" | cut -d ' ' -f 1)
	[ "$SHA1" = "$SHA2" ] || die "two builds differ: $SHA1 vs $SHA2"
	echo "reproducible: both builds give sha256 $SHA1"
	rm -rf "$OUT/work2"
fi
cp "$CPIO1" "$OUT/$CPIO_NAME"
SIZE=$(stat -c %s "$OUT/$CPIO_NAME")

{
	echo "# Altura OS Mobile (Y9) 1.0 initramfs manifest"
	echo "file=$CPIO_NAME"
	echo "size=$SIZE"
	echo "sha256=$SHA1"
	echo "source_date_epoch=$SOURCE_DATE_EPOCH"
	if [ "$CI_MODE" = 1 ]; then
		echo "reproducible_check=two-builds-identical"
	else
		echo "reproducible_check=not-run"
	fi
	echo "altura_reboot_sha256=$(sha256sum "$OUT/work1/build/altura-reboot" | cut -d ' ' -f 1)"
	echo "cross_compiler=$("$CROSS_CC" --version | head -n 1)"
	echo "snapshot=$SNAPSHOT"
	sed 's/^/pin: /' "$OUT/work1/deb/pins-verified.txt"
	echo "# entries: path type mode size sha256 | -> target | major:minor"
	cat "$OUT/work1/cpio-manifest.txt"
} >"$OUT/initramfs-manifest.txt"

if [ "$PLANB" = 1 ]; then
	python3 "$REPO/scripts/y9-os/make-planb-ramdisk.py" "$OUT/$CPIO_NAME" "$OUT/$PLANB_NAME"
fi
echo "initramfs: $OUT/$CPIO_NAME ($SIZE bytes, sha256 $SHA1)"

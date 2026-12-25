#!/usr/bin/env bash
# Build tests-modules.cpio for the QEMU tests (design D4). TEST ONLY: never embedded in the
# kernel, never a release asset.
#
#   scripts/y9-os/build-test-modules.sh [--out DIR]
#
# Takes the test-only kernel pin of mobile/y9-os/initramfs/pins.txt (Debian
# linux-image-6.12.117+deb13-arm64), checks size and sha256, runs depmod on the unpacked tree,
# resolves the modules of mobile/y9-os/initramfs/test-modules.txt with their dependencies,
# decompresses them to .ko and writes a cpio with:
#   /altura/test/modules.list                      load order (paths relative to the tree)
#   /altura/test/lib/modules/<kver>/...            the .ko files and a depmod'ed tree
# The init loads them only with altura.boottest=1. The kernel image is copied to
# DIR/vmlinuz-<kver> for scripts/y9-os/qemu-initramfs-test.py.
#
# Outputs in DIR (default out/y9-os/initramfs): tests-modules.cpio, vmlinuz-<kver>, test-kver.txt
set -euo pipefail

REPO=$(cd "$(dirname "$0")/../.." && pwd)
IDIR="$REPO/mobile/y9-os/initramfs"
OUT="$REPO/out/y9-os/initramfs"
while [ $# -gt 0 ]; do
	case $1 in
	--out)
		OUT=$2
		shift
		;;
	-h | --help)
		sed -n '2,16p' "$0"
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
CACHE="${Y9OS_DEB_CACHE:-$OUT/debs}"
WORK="$OUT/work-modules"

die() {
	echo "build-test-modules: ERROR: $*" >&2
	exit 1
}

SNAPSHOT=$(sed -n 's/^SNAPSHOT=//p' "$IDIR/pins.txt")
read -r _u PKG VER POOL SHA SIZE < <(grep '^test-only linux-image-' "$IDIR/pins.txt" | head -n 1)
[ -n "${SHA:-}" ] || die "no test-only linux-image pin"
mkdir -p "$CACHE"
DEB="$CACHE/${POOL##*/}"
if [ ! -f "$DEB" ] || [ "$(sha256sum "$DEB" | cut -d ' ' -f 1)" != "$SHA" ]; then
	echo "fetch $PKG $VER"
	curl -fsSL --retry 5 --retry-delay 5 -o "$DEB.part" "$SNAPSHOT/$POOL"
	mv "$DEB.part" "$DEB"
fi
[ "$(sha256sum "$DEB" | cut -d ' ' -f 1)" = "$SHA" ] || die "$PKG: sha256 mismatch"
[ "$(stat -c %s "$DEB")" = "$SIZE" ] || die "$PKG: size mismatch"

rm -rf "$WORK"
mkdir -p "$WORK/k" "$WORK/tree"
dpkg-deb -x "$DEB" "$WORK/k"
KVER=$(basename "$(ls -d "$WORK"/k/usr/lib/modules/*)")
MODS="$WORK/k/usr/lib/modules/$KVER"
depmod -b "$WORK/k/usr" "$KVER"
cp "$WORK/k/boot/vmlinuz-$KVER" "$OUT/vmlinuz-$KVER"
echo "$KVER" >"$OUT/test-kver.txt"

# resolve the list with dependencies (dependencies first), print relative .ko.xz paths
python3 - "$MODS/modules.dep" "$IDIR/test-modules.txt" >"$WORK/order.txt" <<'EOF'
import os, sys
dep = {}
for line in open(sys.argv[1]):
    mod, _, rest = line.partition(":")
    dep[mod.strip()] = rest.split()
byname = {}
for path in dep:
    name = os.path.basename(path).split(".ko")[0]
    byname[name] = path
order = []
def visit(path, stack=()):
    if path in order:
        return
    if path in stack:
        raise SystemExit("dependency loop at " + path)
    for d in dep[path]:
        visit(d, stack + (path,))
    order.append(path)
for raw in open(sys.argv[2]):
    name = raw.split("#")[0].strip()
    if not name:
        continue
    if name not in byname:
        raise SystemExit("module %s is not in the test kernel (built in or missing)" % name)
    visit(byname[name])
print("\n".join(order))
EOF

T="$WORK/tree/altura/test"
mkdir -p "$T/lib/modules/$KVER"
: >"$T/modules.list"
while read -r rel; do
	ko=${rel%.xz}
	ko=${ko%.zst}
	mkdir -p "$T/lib/modules/$KVER/$(dirname "$ko")"
	case $rel in
	*.xz) xz -dc "$MODS/$rel" >"$T/lib/modules/$KVER/$ko" ;;
	*.zst) zstd -qdc "$MODS/$rel" >"$T/lib/modules/$KVER/$ko" ;;
	*) cp "$MODS/$rel" "$T/lib/modules/$KVER/$ko" ;;
	esac
	echo "$ko" >>"$T/modules.list"
done <"$WORK/order.txt"
cp "$MODS/modules.builtin" "$MODS/modules.builtin.modinfo" "$MODS/modules.order" \
	"$T/lib/modules/$KVER/"
depmod -b "$WORK/tree/altura/test" "$KVER"
rm -f "$T/lib/modules/$KVER"/*.bin 2>/dev/null || true

# file list for mkcpio (dirs first, sorted; every path below /altura/test)
(
	cd "$WORK/tree"
	echo "/altura/test dir 0755"
	find altura/test -mindepth 1 -type d | LC_ALL=C sort | sed 's|^|/|; s|$| dir 0755|'
	find altura/test -type f | LC_ALL=C sort | sed 's|^\(.*\)$|/\1 file 0644 tree:\1|'
) >"$WORK/files.txt"
python3 "$REPO/scripts/y9-os/mkcpio.py" --files "$WORK/files.txt" --map "tree=$WORK/tree" \
	--extra "/altura dir 0755" --allow-top /altura --epoch "$SOURCE_DATE_EPOCH" \
	-o "$OUT/tests-modules.cpio"
cp "$T/modules.list" "$OUT/tests-modules.list"
rm -rf "$WORK"
echo "tests-modules.cpio: $(stat -c %s "$OUT/tests-modules.cpio") bytes, kernel $KVER (TEST ONLY)"

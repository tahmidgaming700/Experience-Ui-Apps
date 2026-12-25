#!/usr/bin/env bash
# Build the empty flash-bootimage placeholder package (design D7) deterministically.
#
#   scripts/y9-os/make-stub-debs.sh <outdir>
#
# Input:  mobile/y9-os/rootfs/stub/flash-bootimage/ (DEBIAN/control + one README)
# Output: <outdir>/flash-bootimage_99.0+altura1_all.deb  (epoch ":" is not used in file names)
#         <outdir>/Packages                                (flat repo index, used only if the
#                                                          installed mmdebstrap cannot take a
#                                                          local .deb in --include)
# Same inputs give the same bytes: fixed modes, mtimes from SOURCE_DATE_EPOCH, root owner,
# xz compression.
set -euo pipefail

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
SRC=$REPO/mobile/y9-os/rootfs/stub/flash-bootimage
OUT=${1:?usage: make-stub-debs.sh <outdir>}
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-1798070400}

command -v dpkg-deb >/dev/null || { echo "make-stub-debs: dpkg-deb not found" >&2; exit 1; }
[ -f "$SRC/DEBIAN/control" ] || { echo "make-stub-debs: missing $SRC/DEBIAN/control" >&2; exit 1; }

mkdir -p "$OUT"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
cp -a "$SRC" "$TMP/pkg"
# The tree must contain only the control file and the README (no scripts, no hooks).
extra=$(cd "$TMP/pkg" && find . -type f ! -path ./DEBIAN/control ! -path ./usr/share/doc/flash-bootimage/README.altura | sort)
if [ -n "$extra" ]; then
	echo "make-stub-debs: unexpected files in the placeholder: $extra" >&2
	exit 1
fi
find "$TMP/pkg" -type d -exec chmod 0755 {} +
find "$TMP/pkg" -type f -exec chmod 0644 {} +
find "$TMP/pkg" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +

deb=$OUT/flash-bootimage_99.0+altura1_all.deb
dpkg-deb --root-owner-group -Zxz --build "$TMP/pkg" "$deb" >/dev/null
touch -d "@$SOURCE_DATE_EPOCH" "$deb"

# Flat repository index for the file:// fallback.
size=$(stat -c %s "$deb")
sha=$(sha256sum "$deb" | cut -d' ' -f1)
{
	cat "$TMP/pkg/DEBIAN/control"
	printf 'Filename: ./%s\nSize: %s\nSHA256: %s\n' "$(basename "$deb")" "$size" "$sha"
} > "$OUT/Packages"
printf '%s  %s\n' "$sha" "$(basename "$deb")" > "$OUT/SHA256SUMS"
echo "make-stub-debs: $deb ($size bytes, sha256 $sha)"

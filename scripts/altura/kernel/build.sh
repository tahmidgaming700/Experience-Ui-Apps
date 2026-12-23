#!/usr/bin/env bash
# Build the Altura OS kernel from pristine kernel.org source.
#
#   scripts/altura/kernel/build.sh <outdir>
#
# Steps: download the tarball pinned in altura/kernel/kernel.lock (cached),
# verify its sha256 (and, with ALTURA_KERNEL_PGP=1, the kernel.org PGP
# signature), extract, apply altura/kernel/patches/*.patch, start from Debian's
# 6.18 amd64 config for Debian 13, merge altura/kernel/config/*.fragment, run
# olddefconfig, FAIL if any fragment line did not stick or if an option that
# Debian's config enables got lost without being in the reviewed allow-list
# (altura/kernel/config/base-dropped.allow), then "make bindeb-pkg".
#
# Output in <outdir>:
#   linux-image-<ver>-altura_<ver>-altura1_amd64.deb
#   linux-headers-<ver>-altura_<ver>-altura1_amd64.deb
#   config-<ver>-altura          final kernel config
#   kernel-build.json            what was built, with which inputs and tools
#   kernel-source.txt            where the GPL corresponding source is
#
# Environment (all optional):
#   ALTURA_KERNEL_CACHE    download cache dir (default ~/.cache/altura-kernel)
#   ALTURA_KERNEL_WORKDIR  build tree parent dir (default: new dir under TMPDIR);
#                          needs about 6 GB free
#   ALTURA_KERNEL_KEEP_WORK=1  keep the build tree afterwards
#   ALTURA_KERNEL_JOBS     parallel jobs (default: nproc)
#   ALTURA_KERNEL_CCACHE   auto (default: use ccache if installed), 0 or 1
#   ALTURA_KERNEL_PGP=1    also check the kernel.org PGP signatures (needs gpg)
#   ALTURA_KERNEL_CONFIG_ONLY=1  stop after the config checks; writes only
#                          <outdir>/config-<ver>-altura (a few minutes, no build)
#   CCACHE_DIR, SOURCE_DATE_EPOCH  honoured as usual
#
# Build machine packages (Debian/Ubuntu): build-essential bc bison flex
# libelf-dev libdw-dev libssl-dev dpkg-dev debhelper rsync kmod cpio python3
# xz-utils zstd curl ca-certificates (gpg for ALTURA_KERNEL_PGP=1, ccache
# optional).
set -euo pipefail

die() { echo "build.sh: error: $*" >&2; exit 1; }
log() { echo "==> $*" >&2; }

[ $# -eq 1 ] || die "usage: $0 <outdir>"

SELF_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO=$(cd "$SELF_DIR/../../.." && pwd)
LOCK="$REPO/altura/kernel/kernel.lock"
FRAG_DIR="$REPO/altura/kernel/config"
PATCH_DIR="$REPO/altura/kernel/patches"
[ -f "$LOCK" ] || die "missing $LOCK"

mkdir -p "$1"
OUT=$(cd "$1" && pwd)

lock_get() {
	local value
	value=$(awk -v k="$1" 'index($0, k "=") == 1 { print substr($0, length(k) + 2); found = 1 } END { exit !found }' "$LOCK") ||
		die "kernel.lock has no key '$1'"
	printf '%s' "$value"
}

VERSION=$(lock_get version)
URL=$(lock_get url)
SHA256=$(lock_get sha256)
SUMS_URL=$(lock_get sha256sums_url)
SUMS_SIGNER=$(lock_get sha256sums_signer)
TAR_SIGN_URL=$(lock_get tar_sign_url)
TAR_SIGNER=$(lock_get tar_signer)
RELEASED=$(lock_get released)
LOCALVERSION=$(lock_get localversion)
PKGVERSION=$(lock_get pkgversion)
DEB_CONFIG_SOURCE=$(lock_get debian_config_source)
DEB_CONFIG_URL=$(lock_get debian_config_url)
DEB_CONFIG_DEB_SHA256=$(lock_get debian_config_deb_sha256)
DEB_CONFIG_MEMBER=$(lock_get debian_config_member)
DEB_CONFIG_FILE=$(lock_get debian_config_file)
DEB_CONFIG_SHA256=$(lock_get debian_config_sha256)
ALLOWLIST="$REPO/$(lock_get base_dropped_allowlist)"
[ -f "$ALLOWLIST" ] || die "missing $ALLOWLIST"

KREL="${VERSION}${LOCALVERSION}"
TARBALL=$(basename "$URL")
[[ "$TARBALL" == "linux-$VERSION.tar.xz" ]] || die "url does not point at linux-$VERSION.tar.xz"

CACHE=${ALTURA_KERNEL_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/altura-kernel}
JOBS=${ALTURA_KERNEL_JOBS:-$(nproc)}
mkdir -p "$CACHE"

for tool in curl sha256sum tar xz make gcc bc bison flex python3 dpkg-deb dpkg-buildpackage rsync depmod cpio; do
	command -v "$tool" >/dev/null 2>&1 || die "required tool '$tool' not found"
done

# bindeb-pkg runs dpkg-checkbuilddeps late (after configure); fail early instead.
for pkg in bc bison flex libelf-dev libdw-dev libssl-dev kmod rsync python3 debhelper; do
	[ "$(dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null || true)" = "install ok installed" ] ||
		die "build dependency '$pkg' is not installed (apt-get install $pkg)"
done

sha256_of() { sha256sum "$1" | awk '{print $1}'; }

# download <url> <dest> <sha256 or ->: fetch with retries into the cache,
# re-download once if a cached copy does not match.
download() {
	local url=$1 dest=$2 want=$3 attempt
	if [ -f "$dest" ] && { [ "$want" = - ] || [ "$(sha256_of "$dest")" = "$want" ]; }; then
		log "cached: $dest"
		return 0
	fi
	rm -f "$dest"
	for attempt in 1 2 3; do
		log "download ($attempt/3): $url"
		if curl --fail --location --silent --show-error --retry 5 --retry-delay 5 \
			--retry-all-errors --connect-timeout 30 -o "$dest.part" "$url"; then
			mv "$dest.part" "$dest"
			if [ "$want" = - ] || [ "$(sha256_of "$dest")" = "$want" ]; then
				return 0
			fi
			echo "sha256 mismatch for $url" >&2
			rm -f "$dest"
		fi
		sleep $((attempt * 10))
	done
	die "could not download a good copy of $url"
}

# --- 1. Pristine source -------------------------------------------------------
download "$URL" "$CACHE/$TARBALL" "$SHA256"
log "sha256 OK: $TARBALL $SHA256"

PGP_STATUS="not checked (set ALTURA_KERNEL_PGP=1)"
if [ "${ALTURA_KERNEL_PGP:-0}" = 1 ]; then
	command -v gpg >/dev/null || die "ALTURA_KERNEL_PGP=1 needs gpg"
	GNUPGHOME=$(mktemp -d)
	export GNUPGHOME
	for fpr in "$SUMS_SIGNER" "$TAR_SIGNER"; do
		download "https://git.kernel.org/pub/scm/docs/kernel/pgpkeys.git/plain/keys/${fpr: -16}.asc" "$GNUPGHOME/$fpr.asc" -
		gpg --batch --quiet --import "$GNUPGHOME/$fpr.asc"
		grep -q "^fpr:::::::::$fpr:$" <<<"$(gpg --batch --with-colons --fingerprint "$fpr")" || die "key $fpr not imported"
	done
	download "$SUMS_URL" "$GNUPGHOME/sha256sums.asc" -
	STATUS=$(gpg --batch --status-fd 1 --verify "$GNUPGHOME/sha256sums.asc" 2>/dev/null || true)
	grep -q "^\[GNUPG:\] VALIDSIG $SUMS_SIGNER " <<<"$STATUS" || die "bad PGP signature on $SUMS_URL"
	grep -qx "$SHA256  $TARBALL" "$GNUPGHOME/sha256sums.asc" || die "signed sha256sums do not list $SHA256 for $TARBALL"
	download "$TAR_SIGN_URL" "$GNUPGHOME/linux.tar.sign" -
	STATUS=$(xz -dc "$CACHE/$TARBALL" | gpg --batch --status-fd 1 --verify "$GNUPGHOME/linux.tar.sign" - 2>/dev/null || true)
	grep -q "^\[GNUPG:\] VALIDSIG $TAR_SIGNER " <<<"$STATUS" || die "bad PGP signature on the uncompressed tarball"
	rm -rf "$GNUPGHOME"
	unset GNUPGHOME
	PGP_STATUS="verified: sha256sums.asc by $SUMS_SIGNER, tarball by $TAR_SIGNER"
	log "PGP $PGP_STATUS"
fi

# --- 2. Debian's config as the starting point ---------------------------------
BASE_CONFIG="$REPO/$DEB_CONFIG_FILE"
if [ ! -f "$BASE_CONFIG" ] || [ "$(sha256_of "$BASE_CONFIG")" != "$DEB_CONFIG_SHA256" ]; then
	log "base config not in the repo (or changed): extracting it from $DEB_CONFIG_SOURCE"
	DEB_NAME=$(basename "${DEB_CONFIG_URL//%2B/+}")
	download "$DEB_CONFIG_URL" "$CACHE/$DEB_NAME" "$DEB_CONFIG_DEB_SHA256"
	BASE_CONFIG="$CACHE/$(basename "$DEB_CONFIG_FILE")"
	dpkg-deb --fsys-tarfile "$CACHE/$DEB_NAME" | tar -xO "$DEB_CONFIG_MEMBER" >"$BASE_CONFIG.part"
	mv "$BASE_CONFIG.part" "$BASE_CONFIG"
	[ "$(sha256_of "$BASE_CONFIG")" = "$DEB_CONFIG_SHA256" ] || die "Debian config sha256 mismatch"
fi

# --- 3. Extract and patch ------------------------------------------------------
if [ -n "${ALTURA_KERNEL_WORKDIR:-}" ]; then
	mkdir -p "$ALTURA_KERNEL_WORKDIR"
	WORK=$(mktemp -d "$ALTURA_KERNEL_WORKDIR/altura-kernel.XXXXXX")
else
	WORK=$(mktemp -d "${TMPDIR:-/tmp}/altura-kernel.XXXXXX")
fi
cleanup() {
	if [ "${ALTURA_KERNEL_KEEP_WORK:-0}" = 1 ]; then
		log "build tree kept: $WORK"
	else
		rm -rf "$WORK"
	fi
}
trap cleanup EXIT

SRC="$WORK/linux-$VERSION"
log "extract $TARBALL into $WORK"
tar -C "$WORK" -xf "$CACHE/$TARBALL"
[ -f "$SRC/Makefile" ] || die "tarball did not contain linux-$VERSION/"

PATCHES=()
shopt -s nullglob
for p in "$PATCH_DIR"/*.patch; do PATCHES+=("$p"); done
shopt -u nullglob
for p in "${PATCHES[@]}"; do
	log "patch $(basename "$p")"
	patch -d "$SRC" -p1 --forward --batch --no-backup-if-mismatch <"$p"
done

# --- 4. Configure ------------------------------------------------------------
FRAGMENTS=()
shopt -s nullglob
for f in "$FRAG_DIR"/*.fragment; do FRAGMENTS+=("$f"); done
shopt -u nullglob
[ ${#FRAGMENTS[@]} -gt 0 ] || die "no fragments in $FRAG_DIR"

: "${SOURCE_DATE_EPOCH:=$(date -u -d "$RELEASED" +%s)}"
export SOURCE_DATE_EPOCH
# uname -v shows this instead of the wall-clock time of the build
KBUILD_BUILD_TIMESTAMP=$(date -u -d "@$SOURCE_DATE_EPOCH" '+%a %b %e %H:%M:%S UTC %Y')
export KBUILD_BUILD_TIMESTAMP
export KBUILD_BUILD_USER=altura KBUILD_BUILD_HOST=altura-build
export KDEB_PKGVERSION="$PKGVERSION" KDEB_SOURCENAME=linux-altura KDEB_CHANGELOG_DIST=trixie
export DEBFULLNAME="Altura OS build" DEBEMAIL="build@altura-os.invalid"
export KDEB_COMPRESS=xz

MAKE_ARGS=(-C "$SRC" "LOCALVERSION=")
USE_CCACHE=0
case "${ALTURA_KERNEL_CCACHE:-auto}" in
	1) command -v ccache >/dev/null || die "ALTURA_KERNEL_CCACHE=1 but ccache is not installed"; USE_CCACHE=1 ;;
	auto) command -v ccache >/dev/null && USE_CCACHE=1 ;;
	0) ;;
	*) die "ALTURA_KERNEL_CCACHE must be auto, 0 or 1" ;;
esac
if [ "$USE_CCACHE" = 1 ]; then
	export CCACHE_BASEDIR="$WORK" CCACHE_NOHASHDIR=1 CCACHE_SLOPPINESS="${CCACHE_SLOPPINESS:-time_macros,include_file_mtime,include_file_ctime}"
	MAKE_ARGS+=("CC=ccache gcc")
	ccache --zero-stats >/dev/null 2>&1 || true
	log "using ccache (CCACHE_DIR=${CCACHE_DIR:-default})"
fi

log "configure: $(basename "$BASE_CONFIG") + ${FRAGMENTS[*]##*/}"
cp "$BASE_CONFIG" "$SRC/.config"
(cd "$SRC" && scripts/kconfig/merge_config.sh -m .config "${FRAGMENTS[@]}") >"$WORK/merge_config.log" 2>&1 ||
	{ cat "$WORK/merge_config.log" >&2; die "merge_config.sh failed"; }
make "${MAKE_ARGS[@]}" olddefconfig >"$WORK/olddefconfig.log" 2>&1 ||
	{ cat "$WORK/olddefconfig.log" >&2; die "make olddefconfig failed"; }
python3 -I "$SELF_DIR/check-config.py" "$SRC/.config" "${FRAGMENTS[@]}" ||
	die "the final .config does not match the fragments (see above)"
python3 -I "$SELF_DIR/check-config.py" --base-coverage "$SRC/.config" "$BASE_CONFIG" "$ALLOWLIST" "${FRAGMENTS[@]}" ||
	die "options enabled in Debian's config were lost (see above)"
GOT_KREL=$(make -s "${MAKE_ARGS[@]}" kernelrelease)
[ "$GOT_KREL" = "$KREL" ] || die "kernelrelease is '$GOT_KREL', expected '$KREL'"
if [ "${ALTURA_KERNEL_CONFIG_ONLY:-0}" = 1 ]; then
	cp "$SRC/.config" "$OUT/config-$KREL"
	log "config only: $OUT/config-$KREL"
	exit 0
fi

# --- 5. Build -----------------------------------------------------------------
GCC_VERSION=$(gcc --version | head -n1)
START=$(date -u +%s)
log "make -j$JOBS bindeb-pkg ($KREL, $PKGVERSION, $GCC_VERSION)"
make "${MAKE_ARGS[@]}" -j"$JOBS" bindeb-pkg
END=$(date -u +%s)
BUILD_SECONDS=$((END - START))
log "build took $((BUILD_SECONDS / 60)) min $((BUILD_SECONDS % 60)) s"

IMAGE_DEB="linux-image-${KREL}_${PKGVERSION}_amd64.deb"
HEADERS_DEB="linux-headers-${KREL}_${PKGVERSION}_amd64.deb"
[ -f "$WORK/$IMAGE_DEB" ] || die "bindeb-pkg did not produce $IMAGE_DEB"

# --- 6. Check the package -----------------------------------------------------
LISTING="$WORK/image-contents.txt"
dpkg-deb -c "$WORK/$IMAGE_DEB" | awk '{print $NF}' >"$LISTING"
for want in "./boot/vmlinuz-$KREL" "./boot/config-$KREL" "./boot/System.map-$KREL"; do
	grep -qx -- "$want" "$LISTING" || die "$IMAGE_DEB lacks $want"
done
for mod in i915 xe amdgpu nouveau virtio-gpu iwlwifi iwlmvm iwlmld e1000e nvme ahci xhci-pci xhci-hcd \
	hv_storvsc hv_netvsc hyperv_drm intel-thc; do
	grep -Eq "^\./(usr/)?lib/modules/$KREL/kernel/.*/${mod}\.ko(\.xz|\.zst|\.gz)?$" "$LISTING" ||
		die "$IMAGE_DEB lacks module $mod"
done
dpkg-deb --fsys-tarfile "$WORK/$IMAGE_DEB" | tar -xO "./boot/config-$KREL" >"$WORK/config-from-deb"
python3 -I "$SELF_DIR/check-config.py" "$WORK/config-from-deb" "${FRAGMENTS[@]}" >/dev/null ||
	die "config inside $IMAGE_DEB does not match the fragments"
if grep -Eq '(^|/)signing_key\.(pem|x509)$' "$LISTING"; then
	die "module signing key leaked into $IMAGE_DEB"
fi
if [ -f "$WORK/$HEADERS_DEB" ] && grep -Eq 'signing_key\.pem$' <<<"$(dpkg-deb -c "$WORK/$HEADERS_DEB")"; then
	die "module signing private key leaked into $HEADERS_DEB"
fi
MODULE_COUNT=$(grep -Ec '\.ko(\.xz|\.zst|\.gz)?$' "$LISTING")
log "package OK: $MODULE_COUNT modules"

# --- 7. Results ---------------------------------------------------------------
cp "$WORK/$IMAGE_DEB" "$OUT/"
DEBS=("$IMAGE_DEB")
if [ -f "$WORK/$HEADERS_DEB" ]; then
	cp "$WORK/$HEADERS_DEB" "$OUT/"
	DEBS+=("$HEADERS_DEB")
fi
cp "$SRC/.config" "$OUT/config-$KREL"

CCACHE_STATS=""
if [ "$USE_CCACHE" = 1 ]; then
	CCACHE_STATS=$(ccache --print-stats 2>/dev/null | grep -E '^(direct_cache_hit|preprocessed_cache_hit|cache_miss)\s' | tr '\t' '=' | paste -sd' ' || true)
fi

FRAG_LIST=""
for f in "${FRAGMENTS[@]}"; do FRAG_LIST+="${f#"$REPO/"}=$(sha256_of "$f");"; done
PATCH_LIST=""
for p in "${PATCHES[@]}"; do PATCH_LIST+="${p#"$REPO/"}=$(sha256_of "$p");"; done
DEB_LIST=""
for d in "${DEBS[@]}"; do DEB_LIST+="$d=$(sha256_of "$OUT/$d")=$(stat -c %s "$OUT/$d");"; done

env -i PATH="$PATH" \
	J_VERSION="$VERSION" J_KREL="$KREL" J_PKGVERSION="$PKGVERSION" J_URL="$URL" J_SHA256="$SHA256" \
	J_PGP="$PGP_STATUS" J_DEBCFG="$DEB_CONFIG_SOURCE" J_DEBCFG_URL="$DEB_CONFIG_URL" \
	J_BASE_SHA="$(sha256_of "$BASE_CONFIG")" J_CONFIG_SHA="$(sha256_of "$OUT/config-$KREL")" \
	J_FRAGS="$FRAG_LIST" J_PATCHES="$PATCH_LIST" J_DEBS="$DEB_LIST" J_GCC="$GCC_VERSION" \
	J_JOBS="$JOBS" J_CCACHE="$USE_CCACHE" J_CCSTATS="$CCACHE_STATS" J_START="$START" J_END="$END" \
	J_SECONDS="$BUILD_SECONDS" J_SDE="$SOURCE_DATE_EPOCH" J_MODS="$MODULE_COUNT" J_NPROC="$(nproc)" \
	J_HOST="$(sed -n 's/^PRETTY_NAME=//p' /etc/os-release | tr -d '"') $(uname -m)" \
	python3 -I - "$OUT/kernel-build.json" <<'PY'
import datetime, json, os, sys
e = os.environ

def pairs(text):
    out = []
    for item in filter(None, text.split(";")):
        path, digest = item.rsplit("=", 1)
        out.append({"path": path, "sha256": digest})
    return out

def iso(ts):
    return datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

debs = []
for item in filter(None, e["J_DEBS"].split(";")):
    name, digest, size = item.rsplit("=", 2)
    debs.append({"file": name, "sha256": digest, "size": int(size)})
data = {
    "version": e["J_VERSION"],
    "kernelrelease": e["J_KREL"],
    "pkgversion": e["J_PKGVERSION"],
    "source": {"url": e["J_URL"], "sha256": e["J_SHA256"], "pgp": e["J_PGP"]},
    "debian_config_source": e["J_DEBCFG"],
    "debian_config_url": e["J_DEBCFG_URL"],
    "base_config_sha256": e["J_BASE_SHA"],
    "config_sha256": e["J_CONFIG_SHA"],
    "fragments": pairs(e["J_FRAGS"]),
    "patches": pairs(e["J_PATCHES"]),
    "gcc_version": e["J_GCC"],
    "build_host": e["J_HOST"],
    "jobs": int(e["J_JOBS"]),
    "nproc": int(e["J_NPROC"]),
    "ccache": {"used": e["J_CCACHE"] == "1", "stats": e["J_CCSTATS"]},
    "source_date_epoch": int(e["J_SDE"]),
    "build_started": iso(e["J_START"]),
    "build_finished": iso(e["J_END"]),
    "build_seconds": int(e["J_SECONDS"]),
    "modules": int(e["J_MODS"]),
    "module_signing": "ephemeral key generated during the build, not kept",
    "secure_boot": "kernel image is not signed for UEFI Secure Boot",
    "debs": debs,
}
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    json.dump(data, handle, indent=2)
    handle.write("\n")
PY

{
	echo "Altura OS kernel $KREL ($PKGVERSION): corresponding source"
	echo
	echo "The binary packages next to this file were built from the unmodified"
	echo "kernel.org release tarball below, configured with the files listed after"
	echo "it. Together they are the complete corresponding source (GPL-2.0)."
	echo
	echo "Kernel source tarball (pristine, from kernel.org):"
	echo "  $URL"
	echo "  sha256 $SHA256"
	echo "  kernel.org signs it: $TAR_SIGN_URL (key $TAR_SIGNER),"
	echo "  and $SUMS_URL (key $SUMS_SIGNER)"
	echo "  check done by this build: $PGP_STATUS"
	echo
	echo "Configuration: Debian config $(basename "$DEB_CONFIG_FILE")"
	echo "  from $DEB_CONFIG_SOURCE"
	echo "  $DEB_CONFIG_URL"
	echo "  config sha256 $DEB_CONFIG_SHA256"
	echo "merged with these fragments (scripts/kconfig/merge_config.sh, then make olddefconfig):"
	for f in "${FRAGMENTS[@]}"; do echo "  ${f#"$REPO/"} sha256 $(sha256_of "$f")"; done
	echo "Options of the Debian config that may be dropped: ${ALLOWLIST#"$REPO/"} sha256 $(sha256_of "$ALLOWLIST")"
	echo "Resulting config: config-$KREL sha256 $(sha256_of "$OUT/config-$KREL") (also /boot/config-$KREL in the package)"
	echo
	if [ ${#PATCHES[@]} -eq 0 ]; then
		echo "Patches: none. The source is exactly the kernel.org tarball."
	else
		echo "Patches applied in this order (patch -p1):"
		for p in "${PATCHES[@]}"; do echo "  ${p#"$REPO/"} sha256 $(sha256_of "$p")"; done
	fi
	echo
	echo "Build script: scripts/altura/kernel/build.sh in the Altura OS repository"
	echo "(make LOCALVERSION= KDEB_PKGVERSION=$PKGVERSION bindeb-pkg, gcc: $GCC_VERSION)."
	echo "The release that ships these packages attaches the tarball itself."
} >"$OUT/kernel-source.txt"

log "done:"
for d in "${DEBS[@]}"; do echo "$OUT/$d"; done
echo "$OUT/config-$KREL"
echo "$OUT/kernel-build.json"
echo "$OUT/kernel-source.txt"

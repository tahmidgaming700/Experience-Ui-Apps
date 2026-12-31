#!/usr/bin/env bash
# Build the Altura OS Mobile (Y9) 1.0 arm64 root filesystem tree (design D7, 5.3).
#
#   sudo scripts/y9-os/build-rootfs.sh <rootdir> <outdir>
#
# 1. checks the pinned keyring (sha256 + fingerprint) and the snapshot's InRelease (sha256 pin +
#    gpgv) from mobile/y9-os/rootfs/droidian.lock;
# 2. builds the empty flash-bootimage placeholder (make-stub-debs.sh);
# 3. mmdebstrap --variant=minbase arm64 from Droidian snapshot 101.20261023 with packages.txt,
#    every lock pin as pkg=version and the placeholder .deb (--skip=essential/unlink keeps the
#    essential .debs for the hash check); a setup hook writes the apt
#    preference that keeps the real flash-bootimage and linux-bootimage-* out;
# 4. customize hook (this script with --customize): verify every pin (installed version and
#    .deb sha256), install the overlay, the keyring, usbnet.sh and the QEMU boottest reporter,
#    altura-shell (make install), run hooks/*.sh in order inside the chroot, write
#    rootfs-packages.txt, rootfs-debs.sha256 and resolution.json;
# 5. runs check-rootfs.py on the tree (writes <outdir>/rootfs-check.json).
#
# Environment:
#   ALTURA_Y9_ALLOW_MISSING=1  skip usbnet.sh / boottest with a message when they do not exist
#                              yet (local development only; CI never sets it)
#   SOURCE_DATE_EPOCH          default 1798070400 (2026-12-24 00:00 UTC)
# Needs: root, mmdebstrap, dpkg-deb, gpg, gpgv, curl, make, python3; on a non-arm64 host also
# qemu-user-static with binfmt_misc registered.
# dpkg-query format strings are single-quoted on purpose
# shellcheck disable=SC2016
set -euo pipefail

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
SELF=$REPO/scripts/y9-os/build-rootfs.sh
CONF=$REPO/mobile/y9-os/rootfs
LOCK=$CONF/droidian.lock
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-1798070400}

log() { printf 'build-rootfs: %s\n' "$*" >&2; }
die() { log "ERROR: $*"; exit 1; }

lock_get() {
	local v
	v=$(grep -E "^$1=" "$LOCK" | head -n1 | cut -d= -f2-)
	[ -n "$v" ] || die "droidian.lock has no $1"
	printf '%s\n' "$v"
}
# pinned packages: "<pkg> <version> <sha256>" per line
lock_pins() {
	grep -E '^[a-z0-9][a-z0-9.+-]*=[^ ]+ [0-9a-f]{64}$' "$LOCK" | sed -E 's/^([^=]+)=([^ ]+) ([0-9a-f]{64})$/\1 \2 \3/'
}

# installed version of a package in the tree, or "absent"
installed_version() {
	local st
	st=$(chroot "$1" dpkg-query -W -f '${db:Status-Status} ${Version}' "$2" 2>/dev/null || true)
	case $st in
		"installed "*) printf '%s\n' "${st#installed }" ;;
		*) echo absent ;;
	esac
}
# installed packages that depend on (or recommend) an installed package; empty when it is absent
installed_rdepends() {
	[ "$(installed_version "$1" "$2")" != absent ] || return 0
	chroot "$1" apt-cache rdepends --installed "$2" 2>/dev/null | tail -n +3 | tr -d ' "' | tr '\n' ' '
}

customize() {
	local root=$1 out=${ALTURA_Y9_OUTDIR:?} pkg ver sha f got n=0 bad=0
	[ -d "$root/usr" ] || die "customize: $root is not a root tree"

	log "customize: verifying pinned versions and .deb hashes"
	while read -r pkg ver sha; do
		got=$(chroot "$root" dpkg-query -W -f '${Version}' "$pkg" 2>/dev/null || true)
		if [ "$got" != "$ver" ]; then
			log "PIN MISMATCH: $pkg installed '${got:-none}', lock says '$ver'"
			bad=$((bad + 1))
			continue
		fi
		f=$(find "$root/var/cache/apt/archives" -maxdepth 1 -name "${pkg}_${ver//:/%3a}_*.deb" | head -n1)
		if [ -n "$f" ]; then
			got=$(sha256sum "$f" | cut -d' ' -f1)
		else
			# no .deb kept: compare the SHA256 of the signed index apt checked the download against
			got=$(chroot "$root" apt-cache show "$pkg=$ver" 2>/dev/null | sed -n 's/^SHA256: //p' | head -n1)
			log "PIN: no downloaded .deb for $pkg $ver; using the signed index hash"
		fi
		if [ "$got" != "$sha" ]; then
			log "PIN SHA MISMATCH: $pkg $ver: $got != $sha"
			bad=$((bad + 1))
			continue
		fi
		n=$((n + 1))
	done < <(lock_pins)
	got=$(chroot "$root" dpkg-query -W -f '${Version}' flash-bootimage 2>/dev/null || true)
	[ "$got" = "99:0+altura1" ] || { log "flash-bootimage is '${got:-absent}', not the placeholder"; bad=$((bad + 1)); }
	[ "$bad" -eq 0 ] || die "customize: $bad pin check(s) failed"
	log "customize: $n pins verified, placeholder flash-bootimage 99:0+altura1 installed"
	(cd "$root/var/cache/apt/archives" && find . -maxdepth 1 -name '*.deb' -printf '%f\n' | LC_ALL=C sort | xargs -r sha256sum) > "$out/rootfs-debs.sha256"

	# udisks2 / parted: record whether they are installed and what pulls them in
	{
		printf '{"udisks2": "%s", "parted": "%s", "udisks2_rdepends": "%s", "parted_rdepends": "%s"}\n' \
			"$(installed_version "$root" udisks2)" "$(installed_version "$root" parted)" \
			"$(installed_rdepends "$root" udisks2)" "$(installed_rdepends "$root" parted)"
	} > "$out/resolution.json"

	log "customize: installing the overlay"
	tar -C "$CONF/overlay" --owner=0 --group=0 --numeric-owner -cf - . | tar -C "$root" -xpf -
	install -D -m 0644 "$CONF/keys/altura-droidian-snapshots.gpg" "$root/usr/share/keyrings/altura-droidian-snapshots.gpg"
	local usbnet=$REPO/mobile/y9-os/initramfs/lib/usbnet.sh boottest=$REPO/mobile/y9-os/qemu/boottest
	for pair in "$usbnet:/usr/libexec/altura-y9/usbnet.sh" "$boottest:/usr/libexec/altura-y9/boottest"; do
		local src=${pair%%:*} dst=${pair#*:}
		if [ -f "$src" ]; then
			install -D -m 0755 "$src" "$root$dst"
		elif [ "${ALTURA_Y9_ALLOW_MISSING:-0}" = 1 ]; then
			log "WARNING: $src does not exist yet: $dst NOT installed (ALTURA_Y9_ALLOW_MISSING=1)"
		else
			die "$src missing (set ALTURA_Y9_ALLOW_MISSING=1 only for local development)"
		fi
	done

	log "customize: installing altura-shell"
	make -C "$REPO/altura/shell" install DESTDIR="$root" >/dev/null

	log "customize: running hooks"
	rm -rf "$root/tmp/altura-y9-hooks"
	mkdir -p "$root/tmp/altura-y9-hooks"
	cp "$CONF"/hooks/*.sh "$root/tmp/altura-y9-hooks/"
	for h in "$root"/tmp/altura-y9-hooks/*.sh; do
		log "hook ${h##*/}"
		chroot "$root" env ALTURA_EDITION="${ALTURA_EDITION:-phosh}" /bin/sh -eu "/tmp/altura-y9-hooks/${h##*/}"
	done
	rm -rf "$root/tmp/altura-y9-hooks"

	chroot "$root" dpkg-query -W -f '${Package}\t${Version}\t${Architecture}\t${source:Package}\t${source:Version}\n' \
		| LC_ALL=C sort > "$out/rootfs-packages.txt"
	log "customize: $(wc -l < "$out/rootfs-packages.txt") packages installed"
}

# Edition selector (phosh default keeps the historical image byte-for-byte:
# packages-base ∪ packages-phosh == packages.txt). Exported so the --customize
# re-invocation and the in-chroot hooks (50-shell.sh) see it.
EDITION="${ALTURA_EDITION:-phosh}"
case "$EDITION" in
	phosh|plasma) ;;
	*) die "unknown ALTURA_EDITION '$EDITION' (want phosh or plasma)" ;;
esac
export ALTURA_EDITION="$EDITION"

if [ "${1:-}" = --customize ]; then
	customize "${2:?}"
	exit 0
fi

ROOT=${1:?usage: build-rootfs.sh <rootdir> <outdir>}
OUT=${2:?usage: build-rootfs.sh <rootdir> <outdir>}
[ "$(id -u)" -eq 0 ] || die "must run as root"
for t in mmdebstrap dpkg-deb gpg gpgv curl make python3 sha256sum; do
	command -v "$t" >/dev/null || die "$t not found"
done
if [ "$(dpkg --print-architecture)" != arm64 ] && [ ! -e /proc/sys/fs/binfmt_misc/qemu-aarch64 ]; then
	die "not an arm64 host and no qemu-aarch64 binfmt_misc entry"
fi
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
if [ -e "$ROOT" ] && [ -n "$(ls -A "$ROOT" 2>/dev/null)" ]; then
	die "$ROOT exists and is not empty"
fi
mkdir -p "$(dirname "$ROOT")"
ROOT=$(cd "$(dirname "$ROOT")" && pwd)/$(basename "$ROOT")

URL=$(lock_get SNAPSHOT_URL)
SUITE=$(lock_get SUITE)
COMPONENTS=$(lock_get COMPONENTS)
FPR=$(lock_get KEY_FINGERPRINT)
KEYRING=$CONF/$(lock_get KEYRING)
KEYSHA=$(lock_get KEYRING_SHA256)
IRSHA=$(lock_get INRELEASE_SHA256)

log "checking the keyring"
[ "$(sha256sum "$KEYRING" | cut -d' ' -f1)" = "$KEYSHA" ] || die "keyring sha256 differs from the lock"
GNUPGHOME=$(mktemp -d)
export GNUPGHOME
trap 'rm -rf "$GNUPGHOME"' EXIT
fprs=$(gpg --batch --with-colons --show-keys "$KEYRING" 2>/dev/null | awk -F: '$1=="fpr" {print $10}' | head -n1)
[ "$fprs" = "$FPR" ] || die "keyring primary key is '$fprs', expected $FPR"
[ "$(gpg --batch --with-colons --show-keys "$KEYRING" 2>/dev/null | grep -c '^pub:')" = 1 ] || die "keyring must hold exactly one key"

log "checking the snapshot's InRelease"
curl -fsS --retry 5 --retry-delay 5 -o "$OUT/InRelease" "$URL/dists/$SUITE/InRelease"
[ "$(sha256sum "$OUT/InRelease" | cut -d' ' -f1)" = "$IRSHA" ] || die "InRelease sha256 differs from the lock (snapshot changed?)"
gpgv --keyring "$KEYRING" "$OUT/InRelease" 2>&1 | sed 's/^/build-rootfs: gpgv: /' >&2
gpgv --keyring "$KEYRING" "$OUT/InRelease" >/dev/null 2>&1 || die "InRelease signature check failed"

log "building the flash-bootimage placeholder"
"$REPO/scripts/y9-os/make-stub-debs.sh" "$OUT/stub" >&2
STUBDEB=$OUT/stub/flash-bootimage_99.0+altura1_all.deb
chmod a+r "$STUBDEB"

PREFS=$OUT/altura-y9-no-bootimage
cp "$CONF/overlay/etc/apt/preferences.d/altura-y9-no-bootimage" "$PREFS"

if [ -f "$CONF/packages-base.txt" ] && [ -f "$CONF/packages-$EDITION.txt" ]; then
	log "package set: base + $EDITION"
	INCLUDE=$(grep -hv '^[[:space:]]*#' "$CONF/packages-base.txt" "$CONF/packages-$EDITION.txt" | awk 'NF {print $1}' | sort -u)
else
	INCLUDE=$(grep -v '^[[:space:]]*#' "$CONF/packages.txt" | awk 'NF {print $1}' | sort -u)
fi
PINS=$(lock_pins | awk '{print $1 "=" $2}')
PINNED_NAMES=$(lock_pins | awk '{print $1}')
LIST=""
for p in $INCLUDE; do
	if ! grep -qx -- "$p" <<<"$PINNED_NAMES"; then
		LIST="$LIST,$p"
	fi
done
for p in $PINS; do
	LIST="$LIST,$p"
done
LIST=${LIST#,}

log "df before mmdebstrap:"
df -h "$OUT" "$(dirname "$ROOT")" >&2 || true
export ALTURA_Y9_OUTDIR=$OUT
mmdebstrap \
	--mode=root \
	--arch=arm64 \
	--variant=minbase \
	--components="${COMPONENTS// /,}" \
	--keyring="$KEYRING" \
	--aptopt='APT::Install-Recommends "false"' \
	--aptopt='Acquire::Retries "5"' \
	--skip=essential/unlink \
	--hook-dir=/usr/share/mmdebstrap/hooks/file-mirror-automount \
	--setup-hook="mkdir -p \"\$1/etc/apt/preferences.d\" && cp '$PREFS' \"\$1/etc/apt/preferences.d/altura-y9-no-bootimage\"" \
	--include="$LIST" \
	--include="$STUBDEB" \
	--customize-hook="'$SELF' --customize \"\$1\"" \
	"$SUITE" "$ROOT" \
	"deb [signed-by=$KEYRING] $URL $SUITE $COMPONENTS"
log "df after mmdebstrap:"
df -h "$OUT" "$(dirname "$ROOT")" >&2 || true

log "checking the tree"
# exclude.txt is NOT passed to mmdebstrap --exclude: the package set is selected positively from
# packages-base.txt + packages-$EDITION.txt and the exclusions are enforced after the build by
# check-rootfs.py (edition-aware). So the Plasma edition never force-removes udisks2/parted — the
# KDE hard deps plasma-workspace pulls in — which would otherwise make the build unsatisfiable;
# check-rootfs.py --edition tolerates them for Plasma and keeps failing on them for Phosh.
python3 "$REPO/scripts/y9-os/check-rootfs.py" --root "$ROOT" --edition "$EDITION" \
	--resolution "$OUT/resolution.json" --out "$OUT/rootfs-check.json"
log "done: $ROOT ($(du -sh "$ROOT" | cut -f1)), outputs in $OUT"

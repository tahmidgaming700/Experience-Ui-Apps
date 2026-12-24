#!/bin/bash
# Altura OS: build the live root file system (Debian 13 "trixie" userland + the Altura OS kernel
# and components).
#
#   sudo ALTURA_KERNEL_DEBS=<dir with linux-image-*-altura_*.deb> \
#        scripts/altura/build_rootfs.sh <rootdir> [<outdir>]
#
# Stage 1 (needs network): mmdebstrap installs every package of altura/rootfs/packages.txt,
#   altura/shell/deps.txt, altura/brandboot/deps.txt and altura/installer/deps.txt from the
#   snapshot.debian.org timestamp pinned in altura/rootfs/snapshot.txt (plus waydroid from
#   repo.waydro.id), without Recommends; then the build-only compiler and the pinned Broadcom
#   "wl" driver source of altura/rootfs/drivers.txt (from trixie-backports, non-free).
# Stage 2 (offline): scripts/altura/customize_rootfs.sh installs our kernel, builds wl.ko and
#   removes the compiler again, installs the shell, the brand boot splash, the installer and the
#   overlay, runs altura/rootfs/hooks/*.sh and writes the package manifest into <outdir>
#   (default: the parent of <rootdir>).
#
# Environment:
#   ALTURA_KERNEL_DEBS  directory holding the Altura OS kernel .deb (required for stage 2)
#   ALTURA_MIRROR       "snapshot" (default) or "deb.debian.org"
#   ALTURA_APT_CACHE    directory used as a .deb cache between runs (optional)
#   ALTURA_STAGE        "all" (default), "base" (stage 1 only) or "customize" (stage 2 only,
#                       on an existing <rootdir> made by stage 1)
set -euo pipefail

usage() { sed -n '2,25p' "$0"; exit 2; }
[ $# -ge 1 ] || usage
case "$1" in -h|--help) usage ;; esac

ROOT=$(realpath -m "$1")
OUT=$(realpath -m "${2:-$(dirname "$ROOT")}")
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
RFS="$REPO/altura/rootfs"
STAGE=${ALTURA_STAGE:-all}
MIRROR=${ALTURA_MIRROR:-snapshot}

log() { printf '[build_rootfs %s] %s\n' "$(date -u +%H:%M:%S)" "$*" >&2; }
die() { log "ERROR: $*"; exit 1; }

[ "$(id -u)" = 0 ] || die "must run as root (mmdebstrap root mode, chroot)"

# key=value readers for altura/rootfs/snapshot.txt and altura/rootfs/drivers.txt
conf() { sed -n "s/^$1=//p" "$RFS/snapshot.txt" | head -n1; }
dconf() { sed -n "s/^$1=//p" "$RFS/drivers.txt" | head -n1; }

# component package lists merged into the image's package list (a component that does not exist
# yet in this tree, e.g. altura/installer before its first version, is skipped)
component_deps() {
	local c
	for c in shell brandboot installer; do
		if [ -f "$REPO/altura/$c/deps.txt" ]; then echo "$REPO/altura/$c/deps.txt"; fi
	done
}

package_list() {
	# packages.txt + component deps, comments and blank lines removed, de-duplicated (order kept);
	# the Waydroid packages pinned in snapshot.txt replace their bare names (name=version)
	local pins
	pins=$(conf waydroid_packages | tr -s ' ' '\n' | sed '/^$/d')
	local -a files
	mapfile -t files < <(component_deps)
	cat "$RFS/packages.txt" "${files[@]}" |
		sed 's/#.*//' | tr -s ' \t' '\n' | sed '/^$/d' | awk '!seen[$0]++' |
		grep -vxF -f <(cut -d= -f1 <<<"$pins")
	printf '%s\n' "$pins"
}

stage_base() {
	command -v mmdebstrap >/dev/null || die "mmdebstrap is not installed"
	[ ! -e "$ROOT" ] || [ -z "$(ls -A "$ROOT" 2>/dev/null)" ] || die "$ROOT exists and is not empty"
	local work suite comps deb sec keyring_url f
	work=$(mktemp -d "${TMPDIR:-/tmp}/altura-rootfs.XXXXXX")
	# shellcheck disable=SC2064
	trap "rm -rf '$work'" EXIT
	# apt verifies signatures as its unprivileged _apt user, which must be able to read the
	# keyrings below: mktemp -d makes the directory 0700 (root only)
	chmod 0755 "$work"
	suite=$(conf suite)
	comps=$(conf components)
	if [ "$MIRROR" = snapshot ]; then
		deb=$(conf snapshot_debian); sec=$(conf snapshot_security)
	else
		deb=$(conf mirror_debian); sec=$(conf mirror_security)
	fi

	# Debian archive keyring (pinned by sha256; the host's keyring may be too old for trixie)
	keyring_url="$deb/$(conf keyring_deb)"
	log "fetching $keyring_url"
	curl -fsSL --retry 5 --retry-delay 5 -o "$work/keyring.deb" "$keyring_url"
	echo "$(conf keyring_sha256)  $work/keyring.deb" | sha256sum -c --quiet - ||
		die "debian-archive-keyring sha256 mismatch"
	dpkg-deb -x "$work/keyring.deb" "$work/keyring"
	mkdir -p "$work/trusted"
	cp "$work/keyring/usr/share/keyrings/debian-archive-trixie-stable.gpg" \
		"$work/keyring/usr/share/keyrings/debian-archive-trixie-automatic.gpg" \
		"$work/keyring/usr/share/keyrings/debian-archive-trixie-security-automatic.gpg" "$work/trusted/"
	chmod 0755 "$work/trusted"

	# Waydroid repository key, pinned by sha256 and fingerprint
	local wkey
	wkey="$RFS/$(conf waydroid_key)"
	echo "$(conf waydroid_key_sha256)  $wkey" | sha256sum -c --quiet - || die "waydroid key sha256 mismatch"
	grep -q "^fpr:::::::::$(conf waydroid_key_fingerprint):" <<<"$(gpg --show-keys --with-colons "$wkey" 2>/dev/null)" ||
		die "waydroid key fingerprint mismatch"
	cp "$wkey" "$work/trusted/altura-waydroid.gpg"
	chmod 0644 "$work"/trusted/*.gpg

	package_list > "$work/packages"
	log "$(wc -l < "$work/packages") packages requested"
	for f in shell brandboot; do
		[ -f "$REPO/altura/$f/deps.txt" ] || die "altura/$f/deps.txt is missing"
	done

	# Build-only packages (compiler for the out-of-tree Wi-Fi driver) and the pinned driver
	# source. The list of packages this hook adds is kept in /var/lib/altura-build/build-only.list;
	# customize_rootfs.sh removes exactly those after building, so the image has no compiler.
	cat > "$work/hook-build-tools.sh" <<HOOK
#!/bin/sh
set -eu
R=\$1
B="\$R/var/lib/altura-build"
mkdir -p "\$B"
chroot "\$R" dpkg-query -W -f '\${binary:Package}\n' | sort > "\$B/before.list"
APT_CONFIG="\$MMDEBSTRAP_APT_CONFIG" apt-get install -y --no-install-recommends $(dconf build_only_packages)
chroot "\$R" dpkg-query -W -f '\${binary:Package}\n' | sort > "\$B/after.list"
comm -13 "\$B/before.list" "\$B/after.list" > "\$B/build-only.list"
rm -f "\$B/before.list" "\$B/after.list"
cd "\$B"
APT_CONFIG="\$MMDEBSTRAP_APT_CONFIG" apt-get download "$(dconf broadcom_sta_package)=$(dconf broadcom_sta_version)"
set -- "\$B"/$(dconf broadcom_sta_package)_*_amd64.deb
if [ "\$#" -ne 1 ] || [ ! -f "\$1" ]; then echo "hook-build-tools: $(dconf broadcom_sta_package) was not downloaded" >&2; exit 1; fi
echo "$(dconf broadcom_sta_sha256)  \$1" | sha256sum -c --quiet - || { echo "hook-build-tools: sha256 mismatch for \$1" >&2; exit 1; }
HOOK
	chmod 0755 "$work/hook-build-tools.sh"

	local cache_args=()
	if [ -n "${ALTURA_APT_CACHE:-}" ]; then
		mkdir -p "$ALTURA_APT_CACHE"
		cache_args=(
			--skip=essential/unlink
			--setup-hook="mkdir -p \"\$1/var/cache/apt/archives/\""
			--setup-hook="sync-in '$ALTURA_APT_CACHE' /var/cache/apt/archives/"
			--customize-hook="sync-out /var/cache/apt/archives '$ALTURA_APT_CACHE'"
		)
	fi

	# shellcheck disable=SC2054 # commas inside mmdebstrap option values are intended
	local -a mm=(
		mmdebstrap
		--mode=root
		--variant=apt
		--architectures=amd64,i386
		--components="$comps"
		--keyring="$work/trusted"
		--aptopt='APT::Install-Recommends "false"'
		--aptopt='APT::Install-Suggests "false"'
		# needed for snapshot.debian.org's old Release files during the build only: mmdebstrap
		# writes these options to /etc/apt/apt.conf.d/99mmdebstrap, which hooks/90-cleanup.sh
		# deletes, so the finished system checks Release file expiry again
		--aptopt='Acquire::Check-Valid-Until "false"'
		--aptopt='Acquire::Retries "5"'
		--dpkgopt='path-exclude=/usr/share/man/*'
		--dpkgopt='path-exclude=/usr/share/info/*'
		--dpkgopt='path-exclude=/usr/share/doc/*'
		--dpkgopt='path-include=/usr/share/doc/*/copyright'
		--include="$(paste -sd, "$work/packages")"
		--customize-hook="sh '$work/hook-build-tools.sh' \"\$1\""
		"${cache_args[@]}"
		# grub-pc / grub-efi-amd64 conflict with each other: the installer installs the one that
		# fits the PC (BIOS or UEFI) into the target system from these copies.
		--customize-hook="mkdir -p \"\$1/usr/share/altura/installer/debs\" && cd \"\$1/usr/share/altura/installer/debs\" && APT_CONFIG=\"\$MMDEBSTRAP_APT_CONFIG\" apt-get download grub-pc grub-efi-amd64"
		# the index entries (version, SHA-256) of the pinned Waydroid packages, checked in stage 2
		--customize-hook="mkdir -p \"\$1/usr/share/altura\" && APT_CONFIG=\"\$MMDEBSTRAP_APT_CONFIG\" apt-cache show --no-all-versions $(conf waydroid_packages) | grep -E '^(Package|Version|SHA256):' > \"\$1/usr/share/altura/waydroid-packages.txt\""
		# record the exact sources used (for the manifest), before stage 2 rewrites them
		--customize-hook="mkdir -p \"\$1/usr/share/altura\" && cat \"\$1\"/etc/apt/sources.list \"\$1\"/etc/apt/sources.list.d/*.list 2>/dev/null > \"\$1/usr/share/altura/build-sources.list\" || true"
		"$suite" "$ROOT"
		"deb [arch=amd64,i386] $deb $suite $comps"
		"deb [arch=amd64,i386] $deb $suite-updates $comps"
		"deb [arch=amd64,i386] $sec $suite-security $comps"
		"deb [arch=amd64] $(conf waydroid_repo) $(conf waydroid_suite) main"
		# only for the pinned Broadcom "wl" driver source (drivers.txt); backports are never
		# chosen automatically (NotAutomatic), and the finished image does not list this source
		"deb [arch=amd64] $deb $(dconf broadcom_sta_suite) $(dconf broadcom_sta_component)"
	)
	log "mmdebstrap -> $ROOT (mirror: $MIRROR)"
	local t0
	t0=$(date +%s)
	"${mm[@]}"
	log "mmdebstrap took $(($(date +%s) - t0)) s (downloads from $MIRROR included)"
	rm -rf "$work"
	trap - EXIT
}

stage_customize() {
	[ -n "${ALTURA_KERNEL_DEBS:-}" ] || die "ALTURA_KERNEL_DEBS is not set"
	[ -x "$ROOT/usr/bin/dpkg" ] || die "$ROOT is not a stage-1 root file system"
	"$HERE/customize_rootfs.sh" "$ROOT" "$OUT"
}

case "$STAGE" in
	all) stage_base; stage_customize ;;
	base) stage_base ;;
	customize) stage_customize ;;
	*) die "unknown ALTURA_STAGE=$STAGE" ;;
esac
log "done: $ROOT"

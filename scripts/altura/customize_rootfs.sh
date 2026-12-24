#!/bin/bash
# Altura OS: stage 2 of the root file system build (offline). Called by build_rootfs.sh.
#
#   sudo ALTURA_KERNEL_DEBS=<dir> scripts/altura/customize_rootfs.sh <rootdir> <outdir>
#
# 1. installs the Altura OS kernel .deb (and makes sure no Debian kernel is installed)
# 1c. builds the Broadcom "wl" Wi-Fi module (altura/rootfs/drivers.txt) against the kernel
#     headers .deb, then removes the headers and the build-only compiler packages again
# 2. "make install DESTDIR=<rootdir>" for altura/shell and altura/brandboot
# 3. copies altura/rootfs/overlay/ into the root, then "make install" for altura/installer
# 4. runs altura/rootfs/hooks/*.sh inside the chroot, in name order
# 5. builds the GRUB theme for installed systems, rebuilds the initramfs
# 6. writes <outdir>/AlturaOS-<ver>-x86_64.packages.txt and <outdir>/AlturaOS-<ver>-x86_64.sources.txt
# shellcheck disable=SC2016 # dpkg-query format strings are literal
set -euo pipefail

[ $# -eq 2 ] || { sed -n '2,14p' "$0"; exit 2; }
ROOT=$(realpath "$1")
OUT=$(realpath -m "$2")
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
RFS="$REPO/altura/rootfs"
VERSION=$(tr -d ' \n' < "$REPO/altura/VERSION")
NAME="AlturaOS-${VERSION}-x86_64"

log() { printf '[customize_rootfs %s] %s\n' "$(date -u +%H:%M:%S)" "$*" >&2; }
dconf() { sed -n "s/^$1=//p" "$RFS/drivers.txt" | head -n1; }
die() { log "ERROR: $*"; exit 1; }

[ "$(id -u)" = 0 ] || die "must run as root"
[ -d "${ALTURA_KERNEL_DEBS:-}" ] || die "ALTURA_KERNEL_DEBS must name a directory"
mkdir -p "$OUT"

# ---- chroot mounts ------------------------------------------------------------------------------
MOUNTED=()
mnt() { # mnt <type|--bind> <src> <dir>
	local dir="$ROOT$3"
	mkdir -p "$dir"
	if mountpoint -q "$dir"; then return 0; fi
	if [ "$1" = --bind ]; then mount --bind "$2" "$dir"; else mount -t "$1" "$2" "$dir"; fi
	MOUNTED+=("$dir")
}
cleanup() {
	local i
	for ((i = ${#MOUNTED[@]} - 1; i >= 0; i--)); do umount -l "${MOUNTED[$i]}" 2>/dev/null || true; done
	rm -f "$ROOT/usr/sbin/policy-rc.d"
	if [ -e "$ROOT/sbin/start-stop-daemon.REAL" ]; then
		mv -f "$ROOT/sbin/start-stop-daemon.REAL" "$ROOT/sbin/start-stop-daemon"
	fi
}
trap cleanup EXIT
mnt proc proc /proc
mnt sysfs sysfs /sys
mnt --bind /dev /dev
mnt devpts devpts /dev/pts
mnt tmpfs tmpfs /run
mnt tmpfs tmpfs /tmp

# no daemons may start inside the build chroot
printf '#!/bin/sh\nexit 101\n' > "$ROOT/usr/sbin/policy-rc.d"
chmod 0755 "$ROOT/usr/sbin/policy-rc.d"

in_root() { chroot "$ROOT" /usr/bin/env -i HOME=/root PATH=/usr/sbin:/usr/bin:/sbin:/bin \
	LANG=C.UTF-8 DEBIAN_FRONTEND=noninteractive ALTURA_VERSION="$VERSION" "$@"; }

# ---- 1. kernel -------------------------------------------------------------------------------------
mapfile -t KDEBS < <(find "$ALTURA_KERNEL_DEBS" -maxdepth 1 -name 'linux-image-*-altura_*_amd64.deb' | sort)
[ "${#KDEBS[@]}" -eq 1 ] || die "expected exactly one linux-image-*-altura_*_amd64.deb in $ALTURA_KERNEL_DEBS, found ${#KDEBS[@]}"
log "installing kernel $(basename "${KDEBS[0]}")"
mkdir -p "$ROOT/tmp/altura-kernel"
cp "${KDEBS[0]}" "$ROOT/tmp/altura-kernel/"
in_root dpkg -i "/tmp/altura-kernel/$(basename "${KDEBS[0]}")"
rm -rf "$ROOT/tmp/altura-kernel"
# Debian kernels must not be present (the image boots only the Altura OS kernel)
mapfile -t OTHER < <(in_root dpkg-query -W -f '${Package} ${Status}\n' 'linux-image-*' 2>/dev/null |
	awk '$NF=="installed" && $1 !~ /-altura$/ {print $1}')
if [ "${#OTHER[@]}" -gt 0 ]; then
	log "removing Debian kernel packages: ${OTHER[*]}"
	in_root apt-get -y purge "${OTHER[@]}"
fi
KVER=$(in_root dpkg-query -W -f '${Package}\n' 'linux-image-*-altura' | sed 's/^linux-image-//' | head -n1)
if [ -z "$KVER" ] || [ ! -f "$ROOT/boot/vmlinuz-$KVER" ]; then die "kernel not installed correctly"; fi
log "kernel: $KVER"

# ---- 1c. Broadcom "wl" Wi-Fi driver (altura/rootfs/drivers.txt) ----------------------------------
# Built here, once, against the headers of exactly this kernel; kernel updates come only with
# Altura OS releases, which rebuild it. No DKMS and no compiler stay in the image.
BUILD="$ROOT/var/lib/altura-build"
[ -f "$BUILD/build-only.list" ] || die "$BUILD/build-only.list is missing (made by build_rootfs.sh stage 1)"
mapfile -t HDEBS < <(find "$ALTURA_KERNEL_DEBS" -maxdepth 1 -name "linux-headers-${KVER}_*_amd64.deb" | sort)
[ "${#HDEBS[@]}" -eq 1 ] || die "expected exactly one linux-headers-${KVER}_*_amd64.deb in $ALTURA_KERNEL_DEBS, found ${#HDEBS[@]}"
mapfile -t WLDEBS < <(find "$BUILD" -maxdepth 1 -name "$(dconf broadcom_sta_package)_*_amd64.deb")
[ "${#WLDEBS[@]}" -eq 1 ] || die "the $(dconf broadcom_sta_package) .deb is missing in $BUILD"
echo "$(dconf broadcom_sta_sha256)  ${WLDEBS[0]}" | sha256sum -c --quiet - || die "$(basename "${WLDEBS[0]}"): sha256 mismatch"
log "building wl.ko ($(dconf broadcom_sta_version)) for $KVER"
mkdir -p "$ROOT/tmp/altura-wl"
cp "${HDEBS[0]}" "$ROOT/tmp/altura-wl/"
in_root dpkg -i "/tmp/altura-wl/$(basename "${HDEBS[0]}")"
dpkg-deb -x "${WLDEBS[0]}" "$ROOT/tmp/altura-wl/pkg"
WLSRC=$(find "$ROOT/tmp/altura-wl/pkg/usr/src" -mindepth 1 -maxdepth 1 -type d -name 'broadcom-sta-*' | head -n1)
[ -n "$WLSRC" ] || die "no broadcom-sta source in $(basename "${WLDEBS[0]}")"
mv "$WLSRC" "$ROOT/tmp/altura-wl/src"
in_root make -s -C "/lib/modules/$KVER/build" M=/tmp/altura-wl/src -j"$(nproc)" modules ||
	die "wl.ko does not build against $KVER"
in_root strip --strip-debug /tmp/altura-wl/src/wl.ko
install -D -m 0644 "$ROOT/tmp/altura-wl/src/wl.ko" "$ROOT/lib/modules/$KVER/updates/dkms/wl.ko"
in_root depmod "$KVER"
WLMAGIC=$(in_root modinfo -k "$KVER" -F vermagic wl)
case "$WLMAGIC" in "$KVER "*) ;; *) die "wl.ko was not built for $KVER (vermagic: $WLMAGIC)" ;; esac
# licence (it must accompany every copy), the device list and a record of what was built
install -D -m 0644 "$ROOT/tmp/altura-wl/pkg/usr/share/doc/$(dconf broadcom_sta_package)/copyright" \
	"$ROOT/usr/share/doc/altura-broadcom-wl/copyright"
mkdir -p "$ROOT/usr/share/altura/drivers"
{
	echo "# PCI devices (vendor:device) for which the Broadcom wl driver is loaded as a fallback when no"
	echo "# in-kernel driver has given them a Wi-Fi interface (/usr/libexec/altura/altura-broadcom-wl)."
	echo "# From /usr/share/broadcom-sta/broadcom-sta.ids of $(dconf broadcom_sta_package) $(dconf broadcom_sta_version)."
	grep -oE '14e4[0-9a-f]{4}' "$ROOT/tmp/altura-wl/pkg/usr/share/broadcom-sta/broadcom-sta.ids" |
		sed 's/^\(....\)/\1:/' | sort -u
} > "$ROOT/usr/share/altura/drivers/broadcom-wl.ids"
grep -qx '14e4:4365' "$ROOT/usr/share/altura/drivers/broadcom-wl.ids" || die "broadcom-wl.ids lacks 14e4:4365 (BCM43142)"
cat > "$ROOT/usr/share/altura/drivers/broadcom-wl.txt" <<WLREC
module=/lib/modules/$KVER/updates/dkms/wl.ko
kernel=$KVER
package=$(dconf broadcom_sta_package)
version=$(dconf broadcom_sta_version)
suite=$(dconf broadcom_sta_suite)
sha256=$(dconf broadcom_sta_sha256)
source=$(dconf broadcom_sta_source)
licence=/usr/share/doc/altura-broadcom-wl/copyright
WLREC
rm -rf "$ROOT/tmp/altura-wl"
# remove the headers and exactly the packages stage 1 added for building (apt's simulation must
# remove nothing else)
in_root dpkg --purge "linux-headers-$KVER"
mapfile -t BUILDONLY < <(sed '/^$/d' "$BUILD/build-only.list")
if [ "${#BUILDONLY[@]}" -gt 0 ]; then
	WOULD=$(in_root apt-get -s -q -o Dir::Etc::SourceList=/dev/null -o Dir::Etc::SourceParts=/dev/null \
		purge "${BUILDONLY[@]}" | awk '$1=="Purg"{sub(/:amd64$/, "", $2); print $2}' | sort)
	WANT=$(printf '%s\n' "${BUILDONLY[@]}" | sed 's/:amd64$//' | sort)
	if [ "$WOULD" != "$WANT" ]; then
		die "removing the build-only packages would remove other packages too: $(comm -23 <(echo "$WOULD") <(echo "$WANT") | tr '\n' ' ')"
	fi
	log "removing build-only packages: ${BUILDONLY[*]}"
	in_root apt-get -y -q -o Dir::Etc::SourceList=/dev/null -o Dir::Etc::SourceParts=/dev/null purge "${BUILDONLY[@]}"
fi
rm -rf "$BUILD"
if in_root sh -c 'command -v gcc || command -v cc || command -v make' >/dev/null; then
	die "a compiler or make is still installed after removing the build-only packages"
fi

# ---- 1b. Waydroid packages: exact versions and bytes pinned in snapshot.txt -----------------------
log "checking the pinned Waydroid packages"
read -r -a WPINS <<<"$(sed -n 's/^waydroid_packages=//p' "$RFS/snapshot.txt")"
[ "${#WPINS[@]}" -gt 0 ] || die "snapshot.txt has no waydroid_packages"
WREC="$ROOT/usr/share/altura/waydroid-packages.txt"
[ -s "$WREC" ] || die "$WREC is missing (made by build_rootfs.sh stage 1)"
for pin in "${WPINS[@]}"; do
	pkg=${pin%%=*} ver=${pin#*=}
	want=$(sed -n "s/^waydroid_sha256_${pkg}=//p" "$RFS/snapshot.txt")
	have=$(in_root dpkg-query -W -f '${Version}' "$pkg" 2>/dev/null || true)
	[ "$have" = "$ver" ] || die "$pkg: installed version '$have', pinned $ver"
	sum=$(awk -v p="$pkg" -v v="$ver" '$1=="Package:"{n=$2} $1=="Version:"{w=$2} $1=="SHA256:" && n==p && w==v {print $2}' "$WREC" | sort -u)
	if [ -z "$want" ] || [ "$sum" != "$want" ]; then
		die "$pkg $ver: the repository lists sha256 '$sum', pinned '$want' (see snapshot.txt)"
	fi
done

# ---- 2. our components ---------------------------------------------------------------------------
log "make install: altura/shell"
make -s -C "$REPO/altura/shell" install DESTDIR="$ROOT"
# altura-brandglass is linked dynamically: it then uses the image's own Debian C library (listed
# in the package manifest, source on the release), not a static copy of the build host's. The
# initramfs hook copies it with copy_exec, which also copies the libraries it needs. The build
# host's C library must not be newer than the image's (Ubuntu 24.04: 2.39; Debian 13: 2.41); the
# test run below inside the image catches that.
log "make install: altura/brandboot"
make -s -C "$REPO/altura/brandboot" clean
make -s -C "$REPO/altura/brandboot" install DESTDIR="$ROOT" STATIC=0
make -s -C "$REPO/altura/brandboot" clean
mkdir -p "$ROOT/tmp/altura-bg-test"
in_root /usr/libexec/altura/altura-brandglass --quiet --no-bgrt --bgrt-dir /nonexistent \
	--dmi-dir /nonexistent --drm-dir /nonexistent --fb-dir /nonexistent \
	--fallback /usr/share/altura/brandboot/altura-mark.png --width 320 --height 200 --frames 1 \
	--out-dir /tmp/altura-bg-test ||
	die "altura-brandglass does not run inside the image (C library of the build host too new?)"
rm -rf "$ROOT/tmp/altura-bg-test"

# ---- 3. overlay + installer -----------------------------------------------------------------------
log "copying overlay"
cp -RT --no-preserve=ownership "$RFS/overlay" "$ROOT"
install -D -m 0644 "$RFS/flatpak/flathub.flatpakrepo" "$ROOT/usr/share/altura/flatpak/flathub.flatpakrepo"
install -D -m 0644 "$RFS/keys/waydroid.gpg" "$ROOT/usr/share/keyrings/altura-waydroid.gpg"
install -D -m 0644 "$REPO/altura/VERSION" "$ROOT/usr/share/altura/VERSION"
# Altura OS's own installer (altura/installer; its packages come from altura/installer/deps.txt,
# merged by build_rootfs.sh). Installed after the overlay, so its files win.
if [ -f "$REPO/altura/installer/Makefile" ]; then
	log "make install: altura/installer"
	make -s -C "$REPO/altura/installer" install DESTDIR="$ROOT"
elif [ -d "$REPO/altura/installer/root/usr" ]; then
	# transition: an installer tree without a Makefile yet (only its helper scripts are copied)
	log "altura/installer has no Makefile yet: copying altura/installer/root/usr"
	cp -RT --no-preserve=ownership "$REPO/altura/installer/root/usr" "$ROOT/usr"
else
	die "altura/installer has neither a Makefile nor root/usr"
fi

# GRUB theme (same as on the ISO), used by installed systems through /etc/default/grub.d/altura.cfg
log "building the GRUB theme"
GT=$(mktemp -d)
python3 "$HERE/make_grub_theme.py" --repo "$REPO" --out "$GT/altura" --version "$VERSION"
mkdir -p "$ROOT/usr/share/grub/themes"
rm -rf "$ROOT/usr/share/grub/themes/altura"
cp -R "$GT/altura" "$ROOT/usr/share/grub/themes/altura"
rm -rf "$GT"
"$HERE/make_grub_fonts.sh" "$ROOT" "$ROOT/usr/share/grub/themes/altura"
ls "$ROOT"/usr/share/grub/themes/altura/altura-*.pf2 >/dev/null || die "grub-mkfont made no fonts"

# ---- 4. hooks ------------------------------------------------------------------------------------
mkdir -p "$ROOT/tmp/altura-hooks"
cp "$RFS"/hooks/*.sh "$ROOT/tmp/altura-hooks/"
for h in "$ROOT"/tmp/altura-hooks/*.sh; do
	log "hook $(basename "$h")"
	in_root /bin/sh -eu "/tmp/altura-hooks/$(basename "$h")"
done
rm -rf "$ROOT/tmp/altura-hooks"

# ---- 4b. installer: the GRUB packages it installs offline must find all their dependencies --------
# (installer-target-setup runs "dpkg -i" on them in the installed system, which has the same
# packages as this image; apt's simulation, with no package sources, fails on a missing one)
mapfile -t IDEBS < <(find "$ROOT/usr/share/altura/installer/debs" -maxdepth 1 -name '*.deb' -printf '%f\n' | sort)
[ "${#IDEBS[@]}" -eq 2 ] || die "expected grub-efi-amd64 and grub-pc in /usr/share/altura/installer/debs, found: ${IDEBS[*]}"
for d in "${IDEBS[@]}"; do
	log "installer dependency check: $d"
	in_root apt-get -s -q -o Dir::Etc::SourceList=/dev/null -o Dir::Etc::SourceParts=/dev/null \
		-o Dir::Cache::pkgcache= -o Dir::Cache::srcpkgcache= install "/usr/share/altura/installer/debs/$d" ||
		die "$d cannot be installed offline from this image (missing dependency, see above)"
done

# ---- 5. initramfs --------------------------------------------------------------------------------
log "update-initramfs"
in_root update-initramfs -u -k all
[ -f "$ROOT/boot/initrd.img-$KVER" ] || die "no initrd for $KVER"

# ---- 6. manifest ---------------------------------------------------------------------------------
log "writing manifest"
{
	echo "# ${NAME} package manifest: package<TAB>version<TAB>architecture<TAB>source package<TAB>source version"
	echo "# Debian packages come from $(sed -n 's/^snapshot_debian=//p' "$RFS/snapshot.txt") (and debian-security at the same"
	echo "# timestamp); their source packages can be downloaded from the same snapshot (apt-get source"
	echo "# with that snapshot in sources.list, or https://snapshot.debian.org/package/<source>/<version>/)."
	echo "# waydroid/libgbinder/python3-gbinder/libglibutil come from https://repo.waydro.id/ (trixie)."
	echo "# linux-image-${KVER} is the Altura OS kernel (source: kernel.org tarball, see kernel-source.txt)."
	in_root dpkg-query -W -f '${Package}\t${Version}\t${Architecture}\t${source:Package}\t${source:Version}\n' | sort
} > "$OUT/${NAME}.packages.txt"
{
	echo "${NAME} sources"
	echo
	echo "Altura OS's own code (desktop shell, brand boot splash, build scripts, installer"
	echo "configuration) is in the 'altura-os-sources' tarball attached to the release and in the"
	echo "project's git repository (altura/, scripts/altura/, tests/altura/)."
	echo
	echo "Linux kernel ${KVER}: pristine kernel.org tarball, pinned in altura/kernel/kernel.lock;"
	echo "configuration attached as config-${KVER}; no patches."
	echo
	echo "Debian packages (GPL and other licences): exact versions are listed in ${NAME}.packages.txt."
	echo "The source packages of exactly those versions are attached to the release as"
	echo "${NAME}.debian-sources.partNN.tar (see debian-sources.txt in the release). They come from the"
	echo "pinned snapshot, where they can also be downloaded:"
	sed -n 's/^\(snapshot_debian\|snapshot_security\)=/  /p' "$RFS/snapshot.txt"
	echo "  e.g. https://snapshot.debian.org/package/<source>/<version>/"
	echo
	echo "Apt sources used to build the image:"
	sed 's/^/  /' "$ROOT/usr/share/altura/build-sources.list" 2>/dev/null || true
	echo
	echo "Broadcom \"wl\" Wi-Fi driver (proprietary, redistributable unmodified; licence in"
	echo "/usr/share/doc/altura-broadcom-wl/copyright): built at image build time from Debian's"
	echo "$(dconf broadcom_sta_package) $(dconf broadcom_sta_version) ($(dconf broadcom_sta_suite), non-free) for ${KVER};"
	echo "the package is removed again after the build, so it is not in ${NAME}.packages.txt."
	echo "  source: $(dconf broadcom_sta_source)"
	echo
	echo "Waydroid (GPL-3.0) and its helper libraries, from https://repo.waydro.id/;"
	echo "the upstream source of each installed version (also attached to the release):"
	for pin in "${WPINS[@]}"; do
		echo "  ${pin%%=*} ${pin#*=}: $(sed -n "s/^waydroid_source_${pin%%=*}=//p" "$RFS/snapshot.txt")"
	done
} > "$OUT/${NAME}.sources.txt"
in_root dpkg-query -W -f '${Installed-Size}\n' | awk '{s+=$1} END {printf "installed size: %.0f MiB\n", s/1024}' >&2
log "done"

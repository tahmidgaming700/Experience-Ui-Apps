#!/bin/bash
# Altura OS: download the Debian source packages of every package in the image (GPL/LGPL
# corresponding source), from the snapshot.debian.org timestamp the image was built from, and
# pack them into tar files below GitHub's 2 GiB asset limit. Run by the publish job.
#
#   scripts/altura/debian_sources.sh <AlturaOS-<v>-x86_64.packages.txt> <outdir>
#
# Output in <outdir>:
#   AlturaOS-<v>-x86_64.debian-sources.partNN.tar   the .dsc, .orig/.debian tarballs (unchanged)
#   AlturaOS-<v>-x86_64.debian-sources.txt          source package, version, file, sha256
# Left out (their source is attached to the release separately): the Altura OS kernel
# (kernel.org tarball) and the packages from the Waydroid repository (snapshot.txt
# waydroid_source_* tarballs).
#
# apt checks every file against the snapshot's signed Sources index (Debian archive keyring
# pinned by sha256 in altura/rootfs/snapshot.txt). Needs: apt-get, curl, dpkg-deb, GNU tar.
# Environment: ALTURA_SOURCES_PART_BYTES  tar size limit (default 1992294400 = 1900 MiB)
set -euo pipefail

[ $# -eq 2 ] || { sed -n '2,17p' "$0"; exit 2; }
MANIFEST=$(realpath "$1")
OUT=$(realpath -m "$2")
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
RFS="$REPO/altura/rootfs"
NAME=$(basename "$MANIFEST" .packages.txt)
PART=${ALTURA_SOURCES_PART_BYTES:-1992294400}

log() { printf '[debian_sources %s] %s\n' "$(date -u +%H:%M:%S)" "$*" >&2; }
die() { log "ERROR: $*"; exit 1; }
conf() { sed -n "s/^$1=//p" "$RFS/snapshot.txt" | head -n1; }

mkdir -p "$OUT"
A=$(mktemp -d "${TMPDIR:-/tmp}/altura-src.XXXXXX")
trap 'rm -rf "$A"' EXIT
# readable by apt's unprivileged _apt user (mktemp -d makes it 0700)
chmod 0755 "$A"
mkdir -p "$A/etc/apt/apt.conf.d" "$A/etc/apt/preferences.d" "$A/etc/apt/trusted.gpg.d" \
	"$A/etc/apt/sources.list.d" "$A/var/lib/apt/lists/partial" "$A/var/cache/apt/archives/partial" \
	"$A/var/lib/dpkg" "$A/dl"
touch "$A/var/lib/dpkg/status"

# Debian archive keyring, pinned by sha256 (as in build_rootfs.sh)
deb=$(conf snapshot_debian)
curl -fsSL --retry 5 --retry-delay 5 -o "$A/keyring.deb" "$deb/$(conf keyring_deb)"
echo "$(conf keyring_sha256)  $A/keyring.deb" | sha256sum -c --quiet - || die "debian-archive-keyring sha256 mismatch"
dpkg-deb -x "$A/keyring.deb" "$A/keyring"
cp "$A"/keyring/usr/share/keyrings/debian-archive-trixie-*.gpg "$A/etc/apt/trusted.gpg.d/"
chmod 0644 "$A"/etc/apt/trusted.gpg.d/*.gpg

suite=$(conf suite) comps=$(conf components)
cat > "$A/etc/apt/sources.list" <<EOF
deb-src $deb $suite $comps
deb-src $deb $suite-updates $comps
deb-src $(conf snapshot_security) $suite-security $comps
EOF
# Check-Valid-Until: the snapshot's Release files are old on purpose (this host only, not the image)
cat > "$A/apt.conf" <<EOF
Dir "$A/";
Dir::State::status "$A/var/lib/dpkg/status";
Acquire::Check-Valid-Until "false";
Acquire::Retries "5";
APT::Get::Only-Source "true";
EOF
# as root, apt would download as the _apt user, which cannot write to this directory
if [ "$(id -u)" = 0 ]; then echo 'APT::Sandbox::User "root";' >> "$A/apt.conf"; fi
export APT_CONFIG="$A/apt.conf"
log "apt-get update (Sources indexes of the snapshot)"
apt-get -q update

# source package + version of everything in the image, except the kernel and the Waydroid packages
skip=$(sed -n 's/^waydroid_packages=//p' "$RFS/snapshot.txt" | tr ' ' '\n' | cut -d= -f1)
awk -F'\t' -v skip="$skip" '
	BEGIN { n = split(skip, s, "\n"); for (i = 1; i <= n; i++) if (s[i] != "") drop[s[i]] = 1 }
	/^#/ || NF < 5 { next }
	$1 in drop { next }
	$1 ~ /^linux-(image|headers)-.*-altura$/ { next }
	{ print $4 "\t" $5 }' "$MANIFEST" | sort -u > "$A/wanted"
[ -s "$A/wanted" ] || die "no source packages found in $MANIFEST"
log "$(wc -l < "$A/wanted") source packages"

failed=()
t0=$(date +%s)
while IFS=$'\t' read -r src ver; do
	if ! (cd "$A/dl" && apt-get -q -q source --download-only "$src=$ver" >/dev/null); then
		failed+=("$src=$ver")
	fi
done < "$A/wanted"
log "downloads took $(($(date +%s) - t0)) s, $(du -sh "$A/dl" | cut -f1)"
[ "${#failed[@]}" -eq 0 ] || die "could not download: ${failed[*]}"

# list: for each source package its .dsc and the files the .dsc names
{
	echo "# Debian source packages of ${NAME} (from $(conf snapshot_debian) and debian-security)."
	echo "# source<TAB>version<TAB>file<TAB>sha256. The files are in ${NAME}.debian-sources.partNN.tar."
	while IFS=$'\t' read -r src ver; do
		dsc="$A/dl/${src}_${ver#*:}.dsc"
		[ -f "$dsc" ] || die "missing $(basename "$dsc")"
		for f in "$(basename "$dsc")" $(awk '/^Files:/{f=1;next} /^[^ ]/{f=0} f{print $3}' "$dsc"); do
			[ -f "$A/dl/$f" ] || die "missing $f (named by $(basename "$dsc"))"
			printf '%s\t%s\t%s\t%s\n' "$src" "$ver" "$f" "$(sha256sum "$A/dl/$f" | cut -d' ' -f1)"
		done
	done < "$A/wanted"
} > "$OUT/${NAME}.debian-sources.txt"

# pack into tar files of at most $PART bytes (files in name order; none is that large)
rm -f "$OUT/${NAME}".debian-sources.part*.tar
n=0 size=0
: > "$A/batch"
flush() {
	[ -s "$A/batch" ] || return 0
	tar -C "$A/dl" --owner=0 --group=0 --numeric-owner --sort=name --remove-files \
		-cf "$OUT/$(printf '%s.debian-sources.part%02d.tar' "$NAME" "$n")" -T "$A/batch"
	n=$((n + 1)) size=0
	: > "$A/batch"
}
while read -r f; do
	s=$(stat -c %s "$A/dl/$f")
	[ "$s" -lt "$PART" ] || die "$f is larger than the part size"
	if [ $((size + s + 1048576)) -gt "$PART" ]; then flush; fi
	echo "$f" >> "$A/batch"
	size=$((size + s + 1024))
done < <(find "$A/dl" -maxdepth 1 -type f -printf '%f\n' | sort)
flush
log "$n tar file(s) in $OUT"
ls -l "$OUT/${NAME}".debian-sources.* >&2

#!/usr/bin/env bash
# Make the Altura OS Mobile (Y9) 1.0 images from a built root tree (design 4.1, 5.3).
#
#   sudo scripts/y9-os/make-rootfs-image.sh <rootdir> <outdir>
#
# Output (all sparse on disk):
#   rootfs.img  ext4, 6,442,450,944 bytes, label altura-root, made with mkfs.ext4 -d <rootdir>
#   home.img    ext4, 2,147,483,648 bytes, label altura-home, holds /altura (32011:32011) made
#               from the tree's /home/altura (= /etc/skel + XDG dirs)
#   rootfs.img.zst, home.img.zst   zstd -T0 -10 (zstd -d writes holes again)
#   rootfs-image.json              sizes, sha256, allocated bytes, df measurements
# Only ext4 features Linux 4.9 can mount are used. Fixed UUIDs and hash seeds, SOURCE_DATE_EPOCH.
# e2fsck -fn checks both images. Fails early if the output filesystem has less free space than
# ALTURA_Y9_MIN_FREE_KB (default 8 GiB; measured need: see rootfs-image.json "df").
set -euo pipefail

ROOT=${1:?usage: make-rootfs-image.sh <rootdir> <outdir>}
OUT=${2:?usage: make-rootfs-image.sh <rootdir> <outdir>}
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-1798070400}
export E2FSPROGS_FAKE_TIME=$SOURCE_DATE_EPOCH
MIN_FREE_KB=${ALTURA_Y9_MIN_FREE_KB:-8388608}
ROOT_UUID=8a1f3c52-7d1e-4b0a-9a51-2a7c0e0b1001
HOME_UUID=8a1f3c52-7d1e-4b0a-9a51-2a7c0e0b1002
ROOT_SEED=3b6f6c1e-58a4-4f8e-a1b3-6c2d7e9f0001
HOME_SEED=3b6f6c1e-58a4-4f8e-a1b3-6c2d7e9f0002
# ^ features off for Linux 4.9 (and e2fsprogs defaults that newer kernels added)
FEATURES='^metadata_csum,^64bit,^orphan_file,^metadata_csum_seed,^ea_inode,^large_dir,^casefold,^verity,^stable_inodes,^fast_commit'
ROOTFS_SIZE=6442450944
HOME_SIZE=2147483648

log() { printf 'make-rootfs-image: %s\n' "$*" >&2; }
die() { log "ERROR: $*"; exit 1; }
free_kb() { df -Pk "$1" | awk 'NR==2 {print $4}'; }
dfnote() {
	log "df ($1):"
	df -h "$OUT" >&2 || true
	DF_LOG="$DF_LOG\"$1\": $(free_kb "$OUT"), "
}

[ "$(id -u)" -eq 0 ] || die "must run as root (the tree has root-owned files)"
[ -x "$ROOT/sbin/init" ] || [ -L "$ROOT/sbin/init" ] || die "$ROOT has no /sbin/init"
for t in mkfs.ext4 e2fsck zstd sha256sum; do command -v "$t" >/dev/null || die "$t not found"; done
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
DF_LOG=""
dfnote start
have=$(free_kb "$OUT")
[ "$have" -ge "$MIN_FREE_KB" ] || die "only $have KiB free in $OUT, need $MIN_FREE_KB KiB"
content_kb=$(du -sk --exclude=./proc --exclude=./sys --exclude=./dev "$ROOT" | cut -f1)
log "tree content: $content_kb KiB"

# rootfs.img
rm -f "$OUT/rootfs.img" "$OUT/home.img"
truncate -s "$ROOTFS_SIZE" "$OUT/rootfs.img"
mkfs.ext4 -q -F -t ext4 -b 4096 -m 2 -L altura-root -U "$ROOT_UUID" \
	-E "hash_seed=$ROOT_SEED,root_owner=0:0,nodiscard" -O "$FEATURES" \
	-d "$ROOT" "$OUT/rootfs.img"
dfnote after-rootfs-img

# home.img: /altura from the tree's /home/altura
HOMESRC=$(mktemp -d "$OUT/homesrc.XXXXXX")
trap 'rm -rf "$HOMESRC"' EXIT
if [ -d "$ROOT/home/altura" ]; then
	cp -a "$ROOT/home/altura" "$HOMESRC/altura"
else
	cp -a "$ROOT/etc/skel" "$HOMESRC/altura"
fi
chown -R 32011:32011 "$HOMESRC/altura"
chmod 0750 "$HOMESRC/altura"
# the image's root becomes /home: 0755 root, fixed time (reproducible)
chown 0:0 "$HOMESRC"
chmod 0755 "$HOMESRC"
touch -d "@$SOURCE_DATE_EPOCH" "$HOMESRC"
truncate -s "$HOME_SIZE" "$OUT/home.img"
mkfs.ext4 -q -F -t ext4 -b 4096 -m 1 -L altura-home -U "$HOME_UUID" \
	-E "hash_seed=$HOME_SEED,root_owner=0:0,nodiscard" -O "$FEATURES" \
	-d "$HOMESRC" "$OUT/home.img"
rm -rf "$HOMESRC"
dfnote after-home-img

for img in rootfs.img home.img; do
	log "e2fsck -fn $img"
	e2fsck -fn "$OUT/$img" >&2 || die "e2fsck reports problems in $img"
done
[ "$(stat -c %s "$OUT/rootfs.img")" = "$ROOTFS_SIZE" ] || die "rootfs.img has the wrong size"
[ "$(stat -c %s "$OUT/home.img")" = "$HOME_SIZE" ] || die "home.img has the wrong size"

for img in rootfs.img home.img; do
	log "zstd $img"
	zstd -q -f -T0 -10 "$OUT/$img" -o "$OUT/$img.zst"
done
dfnote after-zstd

j() { printf '{"size": %s, "allocated": %s, "sha256": "%s"}' "$(stat -c %s "$1")" "$(( $(stat -c %b "$1") * $(stat -c %B "$1") ))" "$(sha256sum "$1" | cut -d' ' -f1)"; }
{
	printf '{"format": 1, "content_kib": %s,\n' "$content_kb"
	printf ' "rootfs.img": %s,\n' "$(j "$OUT/rootfs.img")"
	printf ' "home.img": %s,\n' "$(j "$OUT/home.img")"
	printf ' "rootfs.img.zst": %s,\n' "$(j "$OUT/rootfs.img.zst")"
	printf ' "home.img.zst": %s,\n' "$(j "$OUT/home.img.zst")"
	printf ' "df_free_kib": {%s"min_free_kib": %s}}\n' "$DF_LOG" "$MIN_FREE_KB"
} > "$OUT/rootfs-image.json"
cat "$OUT/rootfs-image.json" >&2
log "done"

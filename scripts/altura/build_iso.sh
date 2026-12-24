#!/bin/bash
# Altura OS: make the live ISO from a finished root file system (build_rootfs.sh output).
#
#   sudo scripts/altura/build_iso.sh <rootdir> <outdir>
#
# Output: <outdir>/AlturaOS-<ver>-x86_64.iso (volume id ALTURA_OS_<ver with _>), BIOS + UEFI,
# hybrid (CD/DVD and USB stick: MBR + GPT with an EFI system partition), and
# <outdir>/AlturaOS-<ver>-x86_64.iso.json (size, squashfs compression, kernel).
#
# Boot loader: GRUB 2 from the image itself (grub-pc-bin, grub-efi-amd64-bin), Altura OS glass
# theme. No shim and no Secure Boot signatures: the Altura OS kernel is not signed for Secure
# Boot, so Secure Boot must be disabled in the firmware.
#
# Environment:
#   ALTURA_SQUASHFS_COMP  zstd (default) or xz. Measured 2026-12-23 on the same root file system:
#                         xz 1 MiB/BCJ: 1.24 GB squashfs, systemd ready after 122 s (QEMU TCG);
#                         zstd -3: 1.58 GB squashfs, 75-81 s; zstd -19 (the default level):
#                         1.36 GB squashfs, 1.53 GB ISO, about 4 min to compress on 4 cores.
#                         zstd decompresses much faster at any level, and the ISO stays under
#                         2 GiB, so zstd is the default.
#   ALTURA_ZSTD_LEVEL     zstd level (default 19; low levels are for quick test builds)
#   ALTURA_ISO_MAX_BYTES  size limit checked at the end (default 2147483648 = 2 GiB); the
#                         workflow splits a larger ISO into parts instead of failing.
#   SOURCE_DATE_EPOCH     fixed time stamps (default: the kernel release date in kernel.lock)
set -euo pipefail

[ $# -eq 2 ] || { sed -n '2,22p' "$0"; exit 2; }
ROOT=$(realpath "$1")
OUT=$(realpath -m "$2")
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
VERSION=$(tr -d ' \n' < "$REPO/altura/VERSION")
NAME="AlturaOS-${VERSION}-x86_64"
VOLID="ALTURA_OS_${VERSION//./_}"
COMP=${ALTURA_SQUASHFS_COMP:-zstd}
MAX=${ALTURA_ISO_MAX_BYTES:-2147483648}
LABEL="Altura OS ${VERSION}"

log() { printf '[build_iso %s] %s\n' "$(date -u +%H:%M:%S)" "$*" >&2; }
die() { log "ERROR: $*"; exit 1; }
[ "$(id -u)" = 0 ] || die "must run as root"
for t in mksquashfs xorriso mkfs.vfat mmd mcopy python3; do
	command -v "$t" >/dev/null || die "$t is not installed (squashfs-tools xorriso dosfstools mtools python3)"
done
[ -x "$ROOT/usr/bin/grub-mkimage" ] || die "$ROOT has no grub-mkimage (grub-common)"
mountpoint -q "$ROOT/proc" && die "$ROOT/proc is still mounted"

if [ -z "${SOURCE_DATE_EPOCH:-}" ]; then
	SOURCE_DATE_EPOCH=$(date -u -d "$(sed -n 's/^released=//p' "$REPO/altura/kernel/kernel.lock" | head -n1) 00:00:00" +%s 2>/dev/null || date +%s)
fi
export SOURCE_DATE_EPOCH

KVER=$(find "$ROOT/boot" -maxdepth 1 -name 'vmlinuz-*-altura' -printf '%f\n' | sed 's/^vmlinuz-//' | sort -V | tail -n1)
[ -n "$KVER" ] || die "no Altura OS kernel in $ROOT/boot"
[ -f "$ROOT/boot/initrd.img-$KVER" ] || die "no initrd for $KVER"

mkdir -p "$OUT"
WORK=$(mktemp -d "${TMPDIR:-/tmp}/altura-iso.XXXXXX")
trap 'rm -rf "$WORK"' EXIT
ISO="$WORK/iso"
mkdir -p "$ISO/live" "$ISO/boot/grub" "$ISO/EFI/BOOT" "$ISO/.disk"

# ---- live system ---------------------------------------------------------------------------------
log "kernel $KVER"
cp "$ROOT/boot/vmlinuz-$KVER" "$ISO/live/vmlinuz"
cp "$ROOT/boot/initrd.img-$KVER" "$ISO/live/initrd.img"

log "squashfs ($COMP)"
case "$COMP" in
	xz) comp_args=(-comp xz -b 1M -Xdict-size 100% -Xbcj x86) ;;
	zstd) comp_args=(-comp zstd -b 1M -Xcompression-level "${ALTURA_ZSTD_LEVEL:-19}") ;;
	*) die "ALTURA_SQUASHFS_COMP must be xz or zstd" ;;
esac
# The live initrd inside the squashfs would only be a second copy: the installer makes a new
# one for the installed system. Mount points are kept empty.
t0=$(date +%s)
mksquashfs "$ROOT" "$ISO/live/filesystem.squashfs" -noappend -no-progress -quiet \
	"${comp_args[@]}" -processors "$(nproc)" \
	-wildcards -e 'proc/*' 'sys/*' 'dev/*' 'run/*' 'tmp/*' 'boot/initrd.img-*' 'var/cache/apt/archives/*.deb'
t1=$(date +%s)
du -sx --block-size=1 "$ROOT" | cut -f1 > "$ISO/live/filesystem.size"
log "squashfs: $(du -h "$ISO/live/filesystem.squashfs" | cut -f1) in $((t1 - t0)) s"

# ---- GRUB: theme, fonts, config -------------------------------------------------------------------
log "GRUB theme and configuration"
python3 "$HERE/make_grub_theme.py" --repo "$REPO" --out "$ISO/boot/grub/themes/altura" --version "$VERSION"
"$HERE/make_grub_fonts.sh" "$ROOT" "$ISO/boot/grub/themes/altura"
python3 "$HERE/make_grub_cfg.py" --version "$VERSION" > "$ISO/boot/grub/grub.cfg"
touch "$ISO/.altura-os-$VERSION"
printf '%s (%s) - %s\n' "$LABEL" "x86_64" "$(date -u -d "@$SOURCE_DATE_EPOCH" +%Y-%m-%d)" > "$ISO/.disk/info"
cat > "$ISO/README.txt" <<EOF
$LABEL live and installation medium (x86_64 PCs, UEFI or legacy BIOS).

Write the ISO file to a USB stick (for example with "dd" or any USB image writer) and start
the PC from it. Secure Boot must be disabled in the PC's firmware settings: the Altura OS
kernel is built from kernel.org source and is not signed for Secure Boot.

Live session user: altura (password: altura). "Install Altura OS ${VERSION}" in the boot menu or
the "Install Altura OS" icon on the live desktop starts the installer.
EOF

# GRUB modules and images come from the image's own GRUB packages (GPL; source in the
# package manifest).
cp -R "$ROOT/usr/lib/grub/x86_64-efi" "$ROOT/usr/lib/grub/i386-pc" "$ISO/boot/grub/"
rm -f "$ISO"/boot/grub/*/*.image "$ISO"/boot/grub/*/*.module "$ISO"/boot/grub/*/*.exec 2>/dev/null || true

cat > "$WORK/early.cfg" <<EOF
search --no-floppy --set=root --file /.altura-os-$VERSION
set prefix=(\$root)/boot/grub
EOF
mkdir -p "$ROOT/tmp/altura-iso"
cp "$WORK/early.cfg" "$ROOT/tmp/altura-iso/early.cfg"
common_mods="normal configfile search search_fs_file search_label part_gpt part_msdos fat iso9660 \
ext2 linux echo test true ls cat gfxterm gfxmenu png font smbios serial terminal \
regexp halt reboot loadenv minicmd"
# shellcheck disable=SC2086
chroot "$ROOT" grub-mkimage -O x86_64-efi -p /boot/grub -c /tmp/altura-iso/early.cfg \
	-o /tmp/altura-iso/bootx64.efi $common_mods efi_gop efi_uga
# shellcheck disable=SC2086
chroot "$ROOT" grub-mkimage -O i386-pc-eltorito -p /boot/grub -c /tmp/altura-iso/early.cfg \
	-o /tmp/altura-iso/eltorito.img $common_mods biosdisk vbe
cp "$ROOT/tmp/altura-iso/bootx64.efi" "$ISO/EFI/BOOT/BOOTX64.EFI"
cp "$ROOT/tmp/altura-iso/eltorito.img" "$ISO/boot/grub/i386-pc/eltorito.img"
cp "$ROOT/usr/lib/grub/i386-pc/boot_hybrid.img" "$WORK/boot_hybrid.img"
rm -rf "$ROOT/tmp/altura-iso"

# EFI system partition image (FAT) with the UEFI boot loader
EFIIMG="$WORK/efi.img"
mkfs.vfat -C -n ALTURA_EFI "$EFIIMG" 4096 >/dev/null
mmd -i "$EFIIMG" ::/EFI ::/EFI/BOOT
mcopy -i "$EFIIMG" "$ISO/EFI/BOOT/BOOTX64.EFI" ::/EFI/BOOT/BOOTX64.EFI
cp "$EFIIMG" "$ISO/boot/grub/efi.img"

( cd "$ISO" && find . -type f ! -path './boot/grub/*' -print0 | sort -z | xargs -0 md5sum > "$WORK/md5sum.txt" )
mv "$WORK/md5sum.txt" "$ISO/md5sum.txt"

# ---- ISO --------------------------------------------------------------------------------------------
log "xorriso -> $NAME.iso"
rm -f "$OUT/$NAME.iso"
xorriso -as mkisofs -iso-level 3 -r -J -joliet-long -V "$VOLID" -A "$LABEL" -p "Altura OS build" \
	-o "$OUT/$NAME.iso" \
	--grub2-mbr "$WORK/boot_hybrid.img" -partition_offset 16 --mbr-force-bootable \
	-append_partition 2 28732ac11ff8d211ba4b00a0c93ec93b "$EFIIMG" -appended_part_as_gpt \
	-iso_mbr_part_type a2a0d0ebe5b9334487c068b6b72699c7 \
	-c /boot.catalog \
	-b /boot/grub/i386-pc/eltorito.img -no-emul-boot -boot-load-size 4 -boot-info-table --grub2-boot-info \
	-eltorito-alt-boot -e '--interval:appended_partition_2:::' -no-emul-boot \
	"$ISO" 2>&1 | grep -v -E '^(xorriso : UPDATE|Drive current|Media current|Media status|Media summary|Added to ISO image)' >&2 || true
[ -s "$OUT/$NAME.iso" ] || die "xorriso produced no ISO"

size=$(stat -c %s "$OUT/$NAME.iso")
sq=$(stat -c %s "$ISO/live/filesystem.squashfs")
python3 - "$OUT/$NAME.iso.json" <<EOF
import json, sys
json.dump({
    "iso": "$NAME.iso", "volume_id": "$VOLID", "size_bytes": $size,
    "squashfs_bytes": $sq, "squashfs_compression": "$COMP", "squashfs_seconds": $((t1 - t0)),
    "kernel": "$KVER", "max_bytes": $MAX, "fits": $size <= $MAX and True or False,
    "source_date_epoch": $SOURCE_DATE_EPOCH,
}, open(sys.argv[1], "w"), indent=2)
EOF
log "ISO: $OUT/$NAME.iso ($size bytes, $(numfmt --to=iec "$size"))"
if [ "$size" -gt "$MAX" ]; then
	log "WARNING: the ISO is larger than $MAX bytes; the release workflow splits it into parts"
fi

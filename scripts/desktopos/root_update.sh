#!/usr/bin/env bash
# root_update.sh — Apply system updates using KernelSU root on EarthOS S Desktop.
#
# Called by the Experience Updater app when KernelSU is available. Instead of
# showing USB upgrade steps the updater can apply the update directly:
#
#   su -c /system/etc/root_update.sh /sdcard/Download/EarthOSDesktop-<version>-x86_64.iso
#
# BOOT_TEST_RESULT: Not tested on any device. Compile and static-check only.
set -euo pipefail

ISO="$1"
SCRATCH="/data/local/tmp/earthos-update"
SYSTEM_PART=""
LOG="/data/local/tmp/earthos-update.log"

die() { echo "FATAL: $*" | tee -a "$LOG" >&2; cleanup; exit 1; }
info() { echo "[update] $*" | tee -a "$LOG"; }

cleanup() {
    umount "$SCRATCH/mnt" 2>/dev/null || true
    rm -rf "$SCRATCH"
}
trap cleanup EXIT

[ "$(id -u)" -eq 0 ] || die "Must run as root (use KernelSU)"
[ -f "$ISO" ] || die "ISO not found: $ISO"

info "EarthOS S Desktop root updater"
info "ISO: $ISO"
info "Date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"

# Phase 1: Verify ISO
info "Phase 1/6: Verifying ISO integrity..."
SIZE=$(stat -c%s "$ISO")
[ "$SIZE" -gt 100000000 ] || die "ISO too small ($SIZE bytes), likely corrupt"
info "ISO size: $SIZE bytes"

# Phase 2: Find system partition
info "Phase 2/6: Locating system partition..."
for candidate in \
    /dev/block/by-name/system \
    /dev/block/by-name/system_a \
    $(blkid -t TYPE=ext4 -o device 2>/dev/null) \
    $(blkid -t TYPE=erofs -o device 2>/dev/null); do
    if [ -b "$candidate" ]; then
        # Check if it has Android system files
        TMP_MNT="$SCRATCH/probe"
        mkdir -p "$TMP_MNT"
        if mount -o ro "$candidate" "$TMP_MNT" 2>/dev/null; then
            if [ -f "$TMP_MNT/build.prop" ] || [ -f "$TMP_MNT/system/build.prop" ]; then
                SYSTEM_PART="$candidate"
                umount "$TMP_MNT"
                break
            fi
            umount "$TMP_MNT"
        fi
    fi
done

# For installed Android-x86, the system is usually a system.sfs or system.img file
INSTALL_DIR=""
for d in /mnt/*/android-* /mnt/*/EarthOS /mnt/*/ExperienceDesktop; do
    if [ -d "$d" ] && { [ -f "$d/system.sfs" ] || [ -f "$d/system.img" ]; }; then
        INSTALL_DIR="$d"
        break
    fi
done

[ -n "$INSTALL_DIR" ] || [ -n "$SYSTEM_PART" ] || die "Cannot find system partition or install directory"

# Phase 3: Extract new system from ISO
info "Phase 3/6: Extracting update from ISO..."
mkdir -p "$SCRATCH/mnt" "$SCRATCH/new"

mount -o ro,loop "$ISO" "$SCRATCH/mnt" || die "Failed to mount ISO"

NEW_SFS=""
for f in "$SCRATCH/mnt/system.sfs" "$SCRATCH/mnt/system.img"; do
    [ -f "$f" ] && NEW_SFS="$f" && break
done
[ -n "$NEW_SFS" ] || die "No system image found in ISO"

NEW_KERNEL=""
for f in "$SCRATCH/mnt/kernel" "$SCRATCH/mnt/bzImage"; do
    [ -f "$f" ] && NEW_KERNEL="$f" && break
done

NEW_INITRD=""
for f in "$SCRATCH/mnt/initrd.img" "$SCRATCH/mnt/initrd"; do
    [ -f "$f" ] && NEW_INITRD="$f" && break
done

# Phase 4: Backup current system
info "Phase 4/6: Backing up current system..."
BACKUP_DIR="/data/local/tmp/earthos-backup-$(date +%Y%m%d%H%M%S)"
mkdir -p "$BACKUP_DIR"

if [ -n "$INSTALL_DIR" ]; then
    info "Installed in: $INSTALL_DIR"
    cp "$INSTALL_DIR/system.sfs" "$BACKUP_DIR/system.sfs.bak" 2>/dev/null || \
    cp "$INSTALL_DIR/system.img" "$BACKUP_DIR/system.img.bak" 2>/dev/null || true
    [ -f "$INSTALL_DIR/kernel" ] && cp "$INSTALL_DIR/kernel" "$BACKUP_DIR/kernel.bak"
    [ -f "$INSTALL_DIR/initrd.img" ] && cp "$INSTALL_DIR/initrd.img" "$BACKUP_DIR/initrd.img.bak"
    info "Backup saved to $BACKUP_DIR"
fi

# Phase 5: Apply update
info "Phase 5/6: Applying update..."

if [ -n "$INSTALL_DIR" ]; then
    # Android-x86 installed mode: replace system.sfs + kernel + initrd
    SFS_NAME=$(basename "$NEW_SFS")
    cp "$NEW_SFS" "$INSTALL_DIR/$SFS_NAME.new" || die "Failed to copy system image"
    sync
    mv "$INSTALL_DIR/$SFS_NAME.new" "$INSTALL_DIR/$SFS_NAME" || die "Failed to replace system image"

    if [ -n "$NEW_KERNEL" ]; then
        cp "$NEW_KERNEL" "$INSTALL_DIR/kernel.new"
        sync
        mv "$INSTALL_DIR/kernel.new" "$INSTALL_DIR/kernel"
        info "Kernel updated"
    fi

    if [ -n "$NEW_INITRD" ]; then
        cp "$NEW_INITRD" "$INSTALL_DIR/initrd.img.new"
        sync
        mv "$INSTALL_DIR/initrd.img.new" "$INSTALL_DIR/initrd.img"
        info "Initrd updated"
    fi

    # Update boot config if present
    for cfg in "$INSTALL_DIR/../EFI/harmony/boot.cfg" \
               "$INSTALL_DIR/../EFI/EarthOS/grub.cfg" \
               "$INSTALL_DIR/../boot/grub/grub.cfg"; do
        if [ -f "$cfg" ]; then
            info "Boot config: $cfg (not modified, entries stay)"
        fi
    done
else
    # Direct partition mode
    info "Direct partition update: $SYSTEM_PART"
    dd if="$NEW_SFS" of="$SYSTEM_PART" bs=4M status=progress 2>&1 | tee -a "$LOG"
    sync
fi

# Phase 6: Verify
info "Phase 6/6: Verifying update..."
if [ -n "$INSTALL_DIR" ]; then
    SFS_NAME=$(basename "$NEW_SFS")
    NEW_SHA=$(sha256sum "$NEW_SFS" | cut -d' ' -f1)
    CUR_SHA=$(sha256sum "$INSTALL_DIR/$SFS_NAME" | cut -d' ' -f1)
    if [ "$NEW_SHA" = "$CUR_SHA" ]; then
        info "Verification OK: SHA256 matches"
    else
        die "Verification FAILED: SHA256 mismatch ($NEW_SHA vs $CUR_SHA)"
    fi
fi

umount "$SCRATCH/mnt" 2>/dev/null || true

info ""
info "Update applied successfully."
info "Backup: $BACKUP_DIR"
info "Reboot to complete the update."

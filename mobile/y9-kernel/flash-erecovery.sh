#!/bin/bash
# flash-erecovery.sh — Flash an image to erecovery_ramdisk via dd
#
# Requires root (Magisk su). Push to phone and run:
#   adb push flash-erecovery.sh /sdcard/
#   adb shell su -c "sh /sdcard/flash-erecovery.sh /sdcard/erecovery.img"

set -euo pipefail

PARTITION_NAME="erecovery_ramdisk"
BLOCK_DEV="/dev/block/by-name/${PARTITION_NAME}"
BACKUP_DIR="/sdcard/erecovery-backup"

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "Must run as root. Use: su -c \"sh $0 $*\""
[ $# -ge 1 ] || die "Usage: $0 <image-file> [--no-backup] [--force]"

IMAGE="$1"
NO_BACKUP=false
FORCE=false
shift
for arg in "$@"; do
    case "$arg" in
        --no-backup) NO_BACKUP=true ;;
        --force)     FORCE=true ;;
        *)           die "Unknown option: $arg" ;;
    esac
done

[ -f "$IMAGE" ] || die "Image file not found: $IMAGE"

IMAGE_SIZE=$(stat -c %s "$IMAGE" 2>/dev/null) || IMAGE_SIZE=$(wc -c < "$IMAGE")
[ "$IMAGE_SIZE" -gt 0 ] || die "Image file is empty"

[ -e "$BLOCK_DEV" ] || die "Partition not found: $BLOCK_DEV"

PART_SIZE=$(blockdev --getsize64 "$BLOCK_DEV" 2>/dev/null) || die "Cannot read partition size"

echo "=== eRecovery Ramdisk Flasher ==="
echo "Image:     $IMAGE ($IMAGE_SIZE bytes)"
echo "Partition: $BLOCK_DEV ($PART_SIZE bytes)"

if [ "$IMAGE_SIZE" -gt "$PART_SIZE" ]; then
    die "Image ($IMAGE_SIZE) is LARGER than partition ($PART_SIZE). Refusing."
fi

if [ "$IMAGE_SIZE" -lt 1048576 ] && ! $FORCE; then
    die "Image < 1 MB — suspiciously small. Use --force to override."
fi

BATT=$(cat /sys/class/power_supply/battery/capacity 2>/dev/null || echo "unknown")
if [ "$BATT" != "unknown" ] && [ "$BATT" -lt 30 ]; then
    die "Battery at ${BATT}%% — charge to at least 30%%"
fi
echo "Battery:   ${BATT}%"

if ! $NO_BACKUP; then
    mkdir -p "$BACKUP_DIR"
    STAMP=$(date +%Y%m%d_%H%M%S)
    BACKUP_FILE="${BACKUP_DIR}/erecovery_ramdisk_${STAMP}.img"
    echo ""
    echo "Backing up current ${PARTITION_NAME}..."
    dd if="$BLOCK_DEV" of="$BACKUP_FILE" bs=4096 2>/dev/null
    BACKUP_SHA=$(sha256sum "$BACKUP_FILE" | cut -d' ' -f1)
    echo "Backup:  $BACKUP_FILE"
    echo "SHA-256: $BACKUP_SHA"
fi

IMAGE_SHA=$(sha256sum "$IMAGE" | cut -d' ' -f1)
echo ""
echo "Input SHA-256: $IMAGE_SHA"
echo ""
echo "Flashing ${PARTITION_NAME}..."
dd if="$IMAGE" of="$BLOCK_DEV" bs=4096 2>/dev/null
sync

echo "Verifying..."
BLOCKS=$(( (IMAGE_SIZE + 4095) / 4096 ))
VERIFY_SHA=$(dd if="$BLOCK_DEV" bs=4096 count="$BLOCKS" 2>/dev/null \
    | head -c "$IMAGE_SIZE" | sha256sum | cut -d' ' -f1)

if [ "$VERIFY_SHA" = "$IMAGE_SHA" ]; then
    echo ""
    echo "OK — ${PARTITION_NAME} flashed and verified."
    echo "  Written: $IMAGE_SIZE bytes"
    echo "  SHA-256: $IMAGE_SHA"
    if ! $NO_BACKUP; then
        echo "  Backup:  $BACKUP_FILE"
    fi
    echo ""
    echo "To test eRecovery: power off, hold Volume Up + plug USB cable."
else
    echo ""
    echo "VERIFY FAILED!"
    echo "  Expected: $IMAGE_SHA"
    echo "  Got:      $VERIFY_SHA"
    if ! $NO_BACKUP; then
        echo "Restoring backup..."
        dd if="$BACKUP_FILE" of="$BLOCK_DEV" bs=4096 2>/dev/null
        sync
        echo "Backup restored."
    fi
    die "Verification failed — partition may be write-protected."
fi

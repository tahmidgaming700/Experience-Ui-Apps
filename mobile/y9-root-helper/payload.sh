#!/system/bin/sh
# payload.sh — Run after gaining root to flash erecovery_ramdisk
# Usage: su -c "sh /data/local/tmp/root-helper/payload.sh /sdcard/erecovery.img"
# Or called automatically by the exploit binaries

PART="/dev/block/by-name/erecovery_ramdisk"
BACKUP_DIR="/sdcard/erecovery-backup"

die() { echo "PAYLOAD ERROR: $*"; exit 1; }

echo "=== Root Payload ==="
echo "uid=$(id -u) gid=$(id -g)"
[ "$(id -u)" -eq 0 ] || die "Not root!"

IMAGE="${1:-}"
[ -n "$IMAGE" ] || die "Usage: $0 <image-file>"
[ -f "$IMAGE" ] || die "Image not found: $IMAGE"

[ -e "$PART" ] || die "Partition not found: $PART"

IMAGE_SIZE=$(stat -c %s "$IMAGE" 2>/dev/null || wc -c < "$IMAGE")
PART_SIZE=$(blockdev --getsize64 "$PART" 2>/dev/null) || die "Cannot read partition size"

echo "Image:     $IMAGE ($IMAGE_SIZE bytes)"
echo "Partition: $PART ($PART_SIZE bytes)"

[ "$IMAGE_SIZE" -le "$PART_SIZE" ] || die "Image larger than partition!"

# Backup
mkdir -p "$BACKUP_DIR"
BACKUP="${BACKUP_DIR}/erecovery_ramdisk_$(date +%s).img"
echo "Backing up to $BACKUP..."
dd if="$PART" of="$BACKUP" bs=4096 2>/dev/null || die "Backup failed"
echo "Backup SHA-256: $(sha256sum "$BACKUP" | cut -d' ' -f1)"

# Flash
echo "Flashing..."
dd if="$IMAGE" of="$PART" bs=4096 2>/dev/null || die "Flash failed"
sync

# Verify
IMAGE_SHA=$(sha256sum "$IMAGE" | cut -d' ' -f1)
BLOCKS=$(( (IMAGE_SIZE + 4095) / 4096 ))
VERIFY_SHA=$(dd if="$PART" bs=4096 count="$BLOCKS" 2>/dev/null | head -c "$IMAGE_SIZE" | sha256sum | cut -d' ' -f1)

if [ "$VERIFY_SHA" = "$IMAGE_SHA" ]; then
    echo ""
    echo "SUCCESS — erecovery_ramdisk flashed and verified"
    echo "SHA-256: $IMAGE_SHA"
    echo "Backup:  $BACKUP"
    echo ""
    echo "Test eRecovery: power off, hold Volume Up + plug USB cable."
else
    echo "VERIFY FAILED! Restoring backup..."
    dd if="$BACKUP" of="$PART" bs=4096 2>/dev/null
    sync
    die "Verification failed — backup restored"
fi

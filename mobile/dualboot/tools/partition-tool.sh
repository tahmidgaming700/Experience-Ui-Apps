#!/sbin/sh
# EarthOS S Partition Tool
# Standalone partition management for the dual-boot installer.
#
# Usage:
#   partition-tool.sh detect           — scan and report layout
#   partition-tool.sh calculate        — compute split sizes
#   partition-tool.sh resize           — shrink userdata
#   partition-tool.sh create           — create EarthOS partitions
#   partition-tool.sh install          — write system image
#   partition-tool.sh shared-storage   — set up shared media
#   partition-tool.sh remove           — restore original layout
#   partition-tool.sh status           — show current dual-boot state
#
# BOOT_TEST_RESULT: Not tested on any phone.  QEMU / compile only.

set -e

TMPDIR="${TMPDIR:-/tmp/dualboot}"
LOGFILE="${LOGFILE:-/tmp/dualboot-install.log}"
PLAN="$TMPDIR/split-plan.conf"
STATE="$TMPDIR/partition-state.conf"

log() {
    echo "[partition-tool] $1" >> "$LOGFILE" 2>/dev/null || true
}

# ── block device lookup ──────────────────────────────────────────
find_block_device() {
    local name="$1"
    local path=""
    for dir in /dev/block/by-name /dev/block/platform/*/by-name \
               /dev/block/platform/*/*/by-name; do
        if [ -L "$dir/$name" ]; then
            path="$(readlink -f "$dir/$name")"
            break
        fi
    done
    if [ -z "$path" ] && [ -L "/dev/block/mapper/$name" ]; then
        path="$(readlink -f "/dev/block/mapper/$name")"
    fi
    echo "$path"
}

is_dynamic_partition() {
    [ -e "/dev/block/by-name/super" ] || \
    [ -e "/dev/block/mapper/system" ]
}

# ── detect ───────────────────────────────────────────────────────
detect_layout() {
    log "detect_layout: start"
    local super userdata system vendor boot
    super="$(find_block_device super)"
    userdata="$(find_block_device userdata)"
    system="$(find_block_device system)"
    vendor="$(find_block_device vendor)"
    boot="$(find_block_device boot)"

    echo "PARTITION_TYPE=$(is_dynamic_partition && echo dynamic || echo classic)"

    if [ -n "$super" ]; then
        local super_sz
        super_sz="$(blockdev --getsize64 "$super" 2>/dev/null || echo 0)"
        echo "SUPER_DEVICE=$super"
        echo "SUPER_SIZE_BYTES=$super_sz"
    fi

    if [ -n "$userdata" ]; then
        local ud_sz
        ud_sz="$(blockdev --getsize64 "$userdata" 2>/dev/null || echo 0)"
        echo "USERDATA_DEVICE=$userdata"
        echo "USERDATA_SIZE_BYTES=$ud_sz"
        echo "USERDATA_SIZE_MB=$(( ud_sz / 1048576 ))"
    else
        echo "ERROR=userdata partition not found"
        return 1
    fi

    [ -n "$system" ] && echo "SYSTEM_DEVICE=$system"
    [ -n "$vendor" ] && echo "VENDOR_DEVICE=$vendor"
    [ -n "$boot" ]   && echo "BOOT_DEVICE=$boot"

    # check for existing EarthOS partitions
    local es ed
    es="$(find_block_device earthos_system)"
    ed="$(find_block_device earthos_data)"
    if [ -n "$es" ]; then
        echo "EARTHOS_SYSTEM_DEVICE=$es"
        echo "EARTHOS_DATA_DEVICE=$ed"
        echo "DUALBOOT_INSTALLED=true"
    else
        echo "DUALBOOT_INSTALLED=false"
    fi

    # dump to state file
    detect_layout > "$STATE" 2>/dev/null || true
    log "detect_layout: done"
}

# ── calculate ────────────────────────────────────────────────────
calculate_split() {
    log "calculate_split: start"
    local userdata_blk ud_bytes
    userdata_blk="$(find_block_device userdata)"
    ud_bytes="$(blockdev --getsize64 "$userdata_blk" 2>/dev/null || echo 0)"

    if [ "$ud_bytes" -eq 0 ]; then
        echo "ERROR: cannot read userdata size"
        return 1
    fi

    # EarthOS needs: 4 GB system + 4 GB data = 8 GB
    # but cap at 40% of userdata
    local reserve=$(( 8 * 1073741824 ))           # 8 GB
    local forty_pct=$(( ud_bytes * 40 / 100 ))
    [ "$forty_pct" -lt "$reserve" ] && reserve=$forty_pct

    # Android needs at least 4 GB
    local android_min=$(( 4 * 1073741824 ))
    local remaining=$(( ud_bytes - reserve ))
    if [ "$remaining" -lt "$android_min" ]; then
        echo "ERROR: not enough space (need $android_min for Android, have $remaining)"
        return 1
    fi

    local new_ud_mb=$(( remaining / 1048576 ))
    local es_mb=$(( reserve / 2 / 1048576 ))
    local ed_mb=$(( reserve / 2 / 1048576 ))

    cat > "$PLAN" <<EOF
NEW_USERDATA_MB=$new_ud_mb
EARTHOS_SYS_MB=$es_mb
EARTHOS_DATA_MB=$ed_mb
ORIGINAL_USERDATA_BYTES=$ud_bytes
EOF

    echo "Plan written to $PLAN"
    echo "  Android userdata: ${new_ud_mb} MB"
    echo "  EarthOS system:   ${es_mb} MB"
    echo "  EarthOS data:     ${ed_mb} MB"
    log "calculate_split: done"
}

# ── resize ───────────────────────────────────────────────────────
resize_userdata() {
    log "resize_userdata: start"
    [ -f "$PLAN" ] || { echo "ERROR: run calculate first"; return 1; }
    . "$PLAN"

    local userdata_blk
    userdata_blk="$(find_block_device userdata)"

    # unmount
    umount /data 2>/dev/null || true
    umount /data 2>/dev/null || true
    sync

    if is_dynamic_partition; then
        # dynamic: use lptools
        local lp=""
        [ -x "$TMPDIR/tools/lptools" ] && lp="$TMPDIR/tools/lptools"
        command -v lptools >/dev/null 2>&1 && lp="lptools"
        [ -z "$lp" ] && { echo "ERROR: lptools required"; return 1; }

        $lp resize userdata $(( NEW_USERDATA_MB * 1048576 )) >> "$LOGFILE" 2>&1
        echo "userdata resized via lptools"
    else
        # classic GPT
        e2fsck -fy "$userdata_blk" >> "$LOGFILE" 2>&1 || true
        resize2fs "$userdata_blk" "${NEW_USERDATA_MB}M" >> "$LOGFILE" 2>&1

        local disk partnum
        disk="$(echo "$userdata_blk" | sed 's/[0-9]*$//')"
        partnum="$(echo "$userdata_blk" | grep -o '[0-9]*$')"

        sgdisk --delete="$partnum" "$disk" >> "$LOGFILE" 2>&1
        sgdisk --new="${partnum}::+${NEW_USERDATA_MB}M" \
               --change-name="${partnum}:userdata" \
               "$disk" >> "$LOGFILE" 2>&1
        blockdev --rereadpt "$disk" 2>/dev/null
        echo "userdata resized via sgdisk"
    fi

    log "resize_userdata: done"
}

# ── create ───────────────────────────────────────────────────────
create_earthos_partitions() {
    log "create_earthos: start"
    [ -f "$PLAN" ] || { echo "ERROR: run calculate first"; return 1; }
    . "$PLAN"

    if is_dynamic_partition; then
        local lp=""
        [ -x "$TMPDIR/tools/lptools" ] && lp="$TMPDIR/tools/lptools"
        command -v lptools >/dev/null 2>&1 && lp="lptools"
        [ -z "$lp" ] && { echo "ERROR: lptools required"; return 1; }

        $lp create earthos_system $(( EARTHOS_SYS_MB * 1048576 )) >> "$LOGFILE" 2>&1
        $lp create earthos_data   $(( EARTHOS_DATA_MB * 1048576 )) >> "$LOGFILE" 2>&1
    else
        local userdata_blk disk partnum
        userdata_blk="$(find_block_device userdata)"
        disk="$(echo "$userdata_blk" | sed 's/[0-9]*$//')"
        partnum="$(echo "$userdata_blk" | grep -o '[0-9]*$')"

        local sysnum=$(( partnum + 1 ))
        local datnum=$(( partnum + 2 ))

        sgdisk --new="${sysnum}::+${EARTHOS_SYS_MB}M" \
               --change-name="${sysnum}:earthos_system" \
               "$disk" >> "$LOGFILE" 2>&1

        sgdisk --new="${datnum}::+${EARTHOS_DATA_MB}M" \
               --change-name="${datnum}:earthos_data" \
               "$disk" >> "$LOGFILE" 2>&1

        blockdev --rereadpt "$disk" 2>/dev/null
    fi

    # format
    local es ed
    es="$(find_block_device earthos_system)"
    ed="$(find_block_device earthos_data)"
    [ -n "$es" ] && mke2fs -t ext4 -L earthos_system "$es" >> "$LOGFILE" 2>&1
    [ -n "$ed" ] && mke2fs -t ext4 -L earthos_data   "$ed" >> "$LOGFILE" 2>&1

    echo "EarthOS partitions created and formatted"
    log "create_earthos: done"
}

# ── install ──────────────────────────────────────────────────────
install_system() {
    log "install_system: start"
    local es
    es="$(find_block_device earthos_system)"
    [ -z "$es" ] && { echo "ERROR: earthos_system not found"; return 1; }

    mkdir -p /tmp/es_mnt
    mount -t ext4 "$es" /tmp/es_mnt || { echo "ERROR: mount failed"; return 1; }

    if [ -f "$TMPDIR/system.img" ]; then
        umount /tmp/es_mnt 2>/dev/null
        dd if="$TMPDIR/system.img" of="$es" bs=4M status=none >> "$LOGFILE" 2>&1
    elif [ -f "$TMPDIR/system.tar.gz" ]; then
        tar xzf "$TMPDIR/system.tar.gz" -C /tmp/es_mnt >> "$LOGFILE" 2>&1
    fi

    sync
    umount /tmp/es_mnt 2>/dev/null
    echo "System installed to $es"
    log "install_system: done"
}

# ── shared-storage ───────────────────────────────────────────────
setup_shared_storage() {
    log "shared_storage: start"
    local userdata_blk
    userdata_blk="$(find_block_device userdata)"
    mkdir -p /tmp/ud_mnt
    mount -t ext4 "$userdata_blk" /tmp/ud_mnt 2>/dev/null || true

    local es ed
    es="$(find_block_device earthos_system)"
    ed="$(find_block_device earthos_data)"

    mkdir -p /tmp/ud_mnt/earthos
    cat > /tmp/ud_mnt/earthos/dualboot.conf <<CONF
EARTHOS_SYSTEM_PART=$es
EARTHOS_DATA_PART=$ed
DEFAULT_OS=android
TIMEOUT_SECS=5
SHARED_MEDIA=/data/media/0
CONF

    sync
    umount /tmp/ud_mnt 2>/dev/null
    echo "Shared storage configured"
    log "shared_storage: done"
}

# ── remove ───────────────────────────────────────────────────────
remove_dualboot() {
    log "remove_dualboot: start"
    echo "Removing EarthOS dual-boot..."

    if is_dynamic_partition; then
        local lp=""
        [ -x "$TMPDIR/tools/lptools" ] && lp="$TMPDIR/tools/lptools"
        command -v lptools >/dev/null 2>&1 && lp="lptools"
        if [ -n "$lp" ]; then
            $lp remove earthos_system >> "$LOGFILE" 2>&1 || true
            $lp remove earthos_data   >> "$LOGFILE" 2>&1 || true
            # grow userdata back
            local super_sz
            super_sz="$(blockdev --getsize64 "$(find_block_device super)" 2>/dev/null)"
            # let lptools auto-expand
            echo "Dynamic partitions removed"
        fi
    else
        local userdata_blk disk partnum
        userdata_blk="$(find_block_device userdata)"
        disk="$(echo "$userdata_blk" | sed 's/[0-9]*$//')"
        partnum="$(echo "$userdata_blk" | grep -o '[0-9]*$')"

        # delete earthos partitions
        local sysnum=$(( partnum + 1 ))
        local datnum=$(( partnum + 2 ))
        sgdisk --delete="$datnum" "$disk" >> "$LOGFILE" 2>&1 || true
        sgdisk --delete="$sysnum" "$disk" >> "$LOGFILE" 2>&1 || true

        # expand userdata to fill freed space
        sgdisk --delete="$partnum" "$disk" >> "$LOGFILE" 2>&1
        sgdisk --largest-new="$partnum" \
               --change-name="${partnum}:userdata" \
               "$disk" >> "$LOGFILE" 2>&1

        blockdev --rereadpt "$disk" 2>/dev/null

        # expand filesystem
        e2fsck -fy "$userdata_blk" >> "$LOGFILE" 2>&1 || true
        resize2fs "$userdata_blk" >> "$LOGFILE" 2>&1
        echo "Classic partitions removed and userdata expanded"
    fi

    # clean config
    mount -t ext4 "$(find_block_device userdata)" /tmp/ud_mnt 2>/dev/null || true
    rm -rf /tmp/ud_mnt/earthos
    umount /tmp/ud_mnt 2>/dev/null

    echo "Dual-boot removed."
    log "remove_dualboot: done"
}

# ── status ───────────────────────────────────────────────────────
show_status() {
    local es ed
    es="$(find_block_device earthos_system)"
    ed="$(find_block_device earthos_data)"

    if [ -n "$es" ]; then
        local es_sz ed_sz
        es_sz="$(blockdev --getsize64 "$es" 2>/dev/null || echo 0)"
        ed_sz="$(blockdev --getsize64 "$ed" 2>/dev/null || echo 0)"
        echo "DUALBOOT=installed"
        echo "EARTHOS_SYSTEM=$es ($(( es_sz / 1048576 )) MB)"
        echo "EARTHOS_DATA=$ed ($(( ed_sz / 1048576 )) MB)"
    else
        echo "DUALBOOT=not_installed"
    fi
}

# ── main ─────────────────────────────────────────────────────────
case "${1:-detect}" in
    detect)         detect_layout ;;
    calculate)      calculate_split ;;
    resize)         resize_userdata ;;
    create)         create_earthos_partitions ;;
    install)        install_system ;;
    shared-storage) setup_shared_storage ;;
    remove)         remove_dualboot ;;
    status)         show_status ;;
    *)
        echo "Usage: $0 {detect|calculate|resize|create|install|shared-storage|remove|status}"
        exit 1
        ;;
esac

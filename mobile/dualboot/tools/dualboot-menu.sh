#!/system/bin/sh
# EarthOS S Dual-Boot Menu
# Runs from init early boot to let the user choose between Android
# and EarthOS S using the hardware volume keys.
#
# Usage:
#   init.dualboot.sh boot-select   — interactive OS selection at boot
#   init.dualboot.sh install       — patch ramdisk (called by installer)
#   init.dualboot.sh remove        — remove dual-boot patches
#
# BOOT_TEST_RESULT: Not tested on any phone.  QEMU / compile only.

set -e

CONF_PATH="/data/earthos/dualboot.conf"
TIMEOUT=5
DEFAULT_OS="android"
EARTHOS_SYSTEM_PART=""
EARTHOS_DATA_PART=""

# ── framebuffer text output ──────────────────────────────────────
# minimal text renderer via /dev/graphics/fb0 or /dev/fb0
FB=""
for f in /dev/graphics/fb0 /dev/fb0; do
    [ -c "$f" ] && FB="$f" && break
done

fb_print() {
    # write text to kernel log (visible on serial / last_kmsg)
    echo "$1" > /dev/kmsg 2>/dev/null || true
}

# ── key input ────────────────────────────────────────────────────
# read volume key events from /dev/input/event*
# keycode 115 = VOLUME_UP, 114 = VOLUME_DOWN, 116 = POWER
read_key_event() {
    local timeout="$1"
    local key=""
    # find input devices
    local evdev=""
    for d in /dev/input/event*; do
        [ -c "$d" ] || continue
        # check if device has volume keys
        if cat "/sys/class/input/$(basename "$d")/device/capabilities/key" \
               2>/dev/null | grep -q .; then
            evdev="$d"
            break
        fi
    done
    [ -z "$evdev" ] && return 1

    # use getevent with timeout
    if command -v getevent >/dev/null 2>&1; then
        local line
        line="$(timeout "$timeout" getevent -l -c 1 "$evdev" 2>/dev/null)" || true
        case "$line" in
            *KEY_VOLUMEUP*)   key="up"   ;;
            *KEY_VOLUMEDOWN*) key="down" ;;
            *KEY_POWER*)      key="power" ;;
        esac
    else
        # fallback: read raw input_event structs (16 bytes each on 32-bit,
        # 24 bytes on 64-bit)
        local raw
        raw="$(timeout "$timeout" dd if="$evdev" bs=24 count=1 2>/dev/null \
               | od -A n -t x1 | tr -d ' \n')" || true
        # key codes at offset 10-11 in little-endian
        case "$raw" in
            *7300*) key="up"   ;;  # 0x73 = 115
            *7200*) key="down" ;;  # 0x72 = 114
            *7400*) key="power" ;; # 0x74 = 116
        esac
    fi
    [ -n "$key" ] && echo "$key" && return 0
    return 1
}

# ── load config ──────────────────────────────────────────────────
load_config() {
    if [ -f "$CONF_PATH" ]; then
        . "$CONF_PATH"
        TIMEOUT="${TIMEOUT_SECS:-5}"
        DEFAULT_OS="${DEFAULT_OS:-android}"
    fi
}

# ── boot selection ───────────────────────────────────────────────
boot_select() {
    load_config

    fb_print ""
    fb_print "========================================"
    fb_print "  EarthOS S Dual-Boot Menu"
    fb_print "========================================"
    fb_print ""
    fb_print "  Volume UP   = Android"
    fb_print "  Volume DOWN = EarthOS S"
    fb_print ""
    fb_print "  Default: $DEFAULT_OS (${TIMEOUT}s timeout)"
    fb_print "========================================"
    fb_print ""

    local selected="$DEFAULT_OS"
    local countdown=$TIMEOUT

    while [ "$countdown" -gt 0 ]; do
        fb_print "  Booting $selected in ${countdown}s..."
        local key
        key="$(read_key_event 1)" || true
        case "$key" in
            up)
                selected="android"
                fb_print "  >> Selected: Android"
                break
                ;;
            down)
                selected="earthos"
                fb_print "  >> Selected: EarthOS S"
                break
                ;;
            power)
                fb_print "  >> Confirmed: $selected"
                break
                ;;
        esac
        countdown=$(( countdown - 1 ))
    done

    fb_print ""
    fb_print "  Booting: $selected"
    fb_print ""

    if [ "$selected" = "earthos" ]; then
        boot_earthos
    else
        boot_android
    fi
}

boot_android() {
    fb_print "Booting Android (default)..."
    # nothing to do — normal Android init continues
    setprop ro.earthos.dualboot.active android 2>/dev/null || true
    exit 0
}

boot_earthos() {
    fb_print "Switching to EarthOS S..."

    if [ -z "$EARTHOS_SYSTEM_PART" ]; then
        fb_print "ERROR: EarthOS system partition not configured"
        fb_print "Falling back to Android"
        boot_android
        return
    fi

    # remount system to EarthOS partition
    umount /system 2>/dev/null || true

    # mount EarthOS system as /system
    mount -t ext4 -o ro "$EARTHOS_SYSTEM_PART" /system 2>/dev/null
    if [ $? -ne 0 ]; then
        fb_print "ERROR: Cannot mount EarthOS system"
        fb_print "Falling back to Android"
        # re-mount original system
        mount -t ext4 -o ro /dev/block/by-name/system /system 2>/dev/null
        boot_android
        return
    fi

    # switch data partition
    umount /data 2>/dev/null || true
    mount -t ext4 -o noatime,nosuid,nodev "$EARTHOS_DATA_PART" /data 2>/dev/null
    if [ $? -ne 0 ]; then
        fb_print "ERROR: Cannot mount EarthOS data"
        umount /system 2>/dev/null
        mount -t ext4 -o ro /dev/block/by-name/system /system 2>/dev/null
        mount -t ext4 /dev/block/by-name/userdata /data 2>/dev/null
        boot_android
        return
    fi

    # apply EarthOS fstab if present
    if [ -f /system/etc/fstab.earthos ]; then
        cp /system/etc/fstab.earthos /fstab.earthos 2>/dev/null
    fi

    # set properties for EarthOS
    setprop ro.earthos.dualboot.active earthos 2>/dev/null || true
    setprop ro.product.manufacturer Harmony 2>/dev/null || true
    setprop ro.product.brand Harmony 2>/dev/null || true

    fb_print "EarthOS S system mounted."
    exit 0
}

# ── install / remove ─────────────────────────────────────────────
do_install() {
    fb_print "Installing dual-boot menu into ramdisk..."
    # copy this script into the ramdisk
    local target="${1:-/}"
    cp "$0" "${target}/init.dualboot.sh"
    chmod 0755 "${target}/init.dualboot.sh"

    # patch init.rc if present
    if [ -f "${target}/init.rc" ]; then
        if ! grep -q "init.dualboot.sh" "${target}/init.rc"; then
            sed -i '/^on early-init/a\    exec -- /init.dualboot.sh boot-select' \
                "${target}/init.rc"
            fb_print "  init.rc patched"
        else
            fb_print "  init.rc already patched"
        fi
    fi
    fb_print "Done."
}

do_remove() {
    fb_print "Removing dual-boot menu..."
    local target="${1:-/}"
    rm -f "${target}/init.dualboot.sh"
    if [ -f "${target}/init.rc" ]; then
        sed -i '/init.dualboot.sh/d' "${target}/init.rc"
        fb_print "  init.rc cleaned"
    fi
    fb_print "Done."
}

# ── main ─────────────────────────────────────────────────────────
case "${1:-boot-select}" in
    boot-select) boot_select ;;
    install)     do_install "$2" ;;
    remove)      do_remove "$2" ;;
    *)
        echo "Usage: $0 {boot-select|install [root]|remove [root]}"
        exit 1
        ;;
esac

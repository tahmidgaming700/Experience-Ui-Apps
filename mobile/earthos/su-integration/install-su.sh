#!/system/bin/sh
#
# install-su.sh - install the EarthOS su (root) into a supported ROM.
#
# SU integrates into every EarthOS-supported ROM. Targets:
#   pixelos12 | pixelos13 | pixelexperience12 | pixelexperience13
#   | earthos_mobile | altura_mobile
#
# Optional device hint (second arg or --device): jkm-lx2 (Y9 2019) | wine.
# The hint only annotates the install and selects device-specific notes;
# it does not change which su binary is installed.
#
# Usage:
#   install-su.sh [target] [device-hint]   # target auto-detected if omitted
#   install-su.sh --device <hint> [target]
#   install-su.sh --list                    # list supported targets
#
# Run from a recovery (Harmony Recovery or any shell with the partitions
# mounted) or from a rooted adb shell. This is a straightforward root
# helper: it installs the su binary + SELinux rule and wires up the init
# daemon. It does NOT alter the fingerprint, security patch string, or any
# Play Integrity / SafetyNet state.
#
# Compile-only; NOT tested on a device.

set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
SU_BINARY_SRC="$HERE/su"
SEPOLICY_SRC="$HERE/superuser-policy.te"

SUPPORTED="pixelos12 pixelos13 pixelexperience12 pixelexperience13 earthos_mobile altura_mobile"
DEVICE_HINTS="jkm-lx2 wine"

log()  { echo "[su-install] $*"; }
die()  { echo "[su-install] ERROR: $*" >&2; exit 1; }

list_targets() {
    echo "Supported targets:"
    for t in $SUPPORTED; do echo "  - $t"; done
    echo "Device hints (optional):"
    for d in $DEVICE_HINTS; do echo "  - $d"; done
}

# Device-specific notes. Devices are named by codename only; the Y9 2019
# board is jkm-lx2 and the other supported board is wine.
device_note() {
    case "$1" in
        jkm-lx2) log "device hint: jkm-lx2 (Y9 2019) - Kirin 710, A/B-less layout" ;;
        wine)    log "device hint: wine - treated as a generic arm64 board" ;;
        "")      : ;;
        *)       log "unknown device hint '$1' (ignored)" ;;
    esac
}

# --- getprop helper (works in recovery too) ------------------------------
prop() {
    if command -v getprop >/dev/null 2>&1; then
        getprop "$1"
    else
        # Fall back to scanning a mounted system build.prop.
        grep -m1 "^$1=" /system/build.prop 2>/dev/null | cut -d= -f2- || true
    fi
}

# --- auto-detect the running ROM -----------------------------------------
# Reads ro.build.version.release and the ROM marker properties.
detect_version() {
    rel="$(prop ro.build.version.release)"
    is_pe="$(prop ro.pixelexperience.version)$(prop ro.pe.version)"
    is_pos="$(prop ro.pixelos.version)$(prop ro.pa.version)"

    family="pixelos"
    if [ -n "$is_pe" ]; then
        family="pixelexperience"
    elif [ -n "$is_pos" ]; then
        family="pixelos"
    fi

    case "$rel" in
        12*) echo "${family}12" ;;
        13*) echo "${family}13" ;;
        *)   echo "unknown" ;;
    esac
}

# --- read a key from a target .conf --------------------------------------
conf_get() {
    # conf_get <conf-file> <key>
    grep -m1 "^$2=" "$1" 2>/dev/null | cut -d= -f2- || true
}

# --- remount system read-write (supports overlay + dm) -------------------
remount_rw() {
    log "remounting /system read-write"
    mount -o rw,remount /system 2>/dev/null \
        || mount -o rw,remount / 2>/dev/null \
        || die "could not remount /system read-write"
}

remount_ro() {
    mount -o ro,remount /system 2>/dev/null || true
}

# --- install steps -------------------------------------------------------
install_su_binary() {
    dest="$1"            # e.g. /system/xbin/su
    mode="$2"            # e.g. 06755
    [ -f "$SU_BINARY_SRC" ] || die "su binary not found next to this script"
    log "installing su -> $dest (mode $mode)"
    mkdir -p "$(dirname "$dest")"
    cp "$SU_BINARY_SRC" "$dest"
    chown 0:0 "$dest" 2>/dev/null || true
    chmod "$mode" "$dest"
}

install_sepolicy() {
    dest="$1"            # e.g. /system/etc/selinux/su.cil
    [ -f "$SEPOLICY_SRC" ] || die "superuser-policy.te not found"
    log "installing SELinux rule -> $dest"
    mkdir -p "$(dirname "$dest")"
    cp "$SEPOLICY_SRC" "$dest"
    chmod 0644 "$dest"
}

install_daemon_rc() {
    dest="$1"            # e.g. /system/etc/init/earthos_su.rc
    log "installing init service -> $dest"
    mkdir -p "$(dirname "$dest")"
    cat > "$dest" <<'RC'
# EarthOS su daemon - started once at boot, runs as root, authenticates
# callers over a credential-passing socket.
service earthos_su /system/xbin/su --daemon
    class late_start
    user root
    group root
    seclabel u:r:su_daemon:s0
    oneshot
RC
    chmod 0644 "$dest"
}

patch_build_prop() {
    # Adds an informational version marker only. Does not touch the
    # fingerprint or security patch level.
    version="$1"
    bp=/system/build.prop
    [ -f "$bp" ] || { log "no build.prop, skipping marker"; return 0; }
    if grep -q '^ro.earthos.su.version=' "$bp"; then
        return 0
    fi
    log "adding ro.earthos.su.version=$version to build.prop"
    echo "ro.earthos.su.version=$version" >> "$bp"
}

setup_data_dir() {
    log "creating /data/adb/su"
    mkdir -p /data/adb/su
    chmod 0700 /data/adb/su
    : > /data/adb/su/su.log 2>/dev/null || true
}

# --- kernelsu wiring (pixelos13 / pixelexperience13) ---------------------
install_kernelsu_hint() {
    # EarthOS 13 targets ship a KernelSU kernel; su talks to the in-kernel
    # manager. We only drop a manager hint file here; patching the boot
    # ramdisk is done by the ROM build, not this script.
    log "kernelsu target: writing manager hint"
    mkdir -p /data/adb/ksu
    echo "earthos-su $(conf_get "$CONF" prop_ro_su_version)" > /data/adb/ksu/earthos_su.hint
}

# --- main ----------------------------------------------------------------
main() {
    if [ "${1:-}" = "--list" ]; then
        list_targets
        exit 0
    fi

    device=""
    if [ "${1:-}" = "--device" ]; then
        device="${2:-}"
        shift 2 || true
    fi

    target="${1:-}"
    if [ -z "$target" ]; then
        target="$(detect_version)"
        log "auto-detected target: $target"
    fi

    # An optional second positional arg is a device hint.
    if [ -z "$device" ] && [ -n "${2:-}" ]; then
        device="$2"
    fi

    case " $SUPPORTED " in
        *" $target "*) : ;;
        *) list_targets; die "unsupported or undetected target: '$target'" ;;
    esac

    # If the target's conf carries a device_hint and none was given, use it.
    if [ -z "$device" ]; then
        device="$(conf_get "$HERE/${target}.conf" device_hint)"
    fi
    [ -n "$device" ] && device_note "$device"

    CONF="$HERE/${target}.conf"
    [ -f "$CONF" ] || die "config not found: $CONF"

    su_dest="$(conf_get "$CONF" su_binary)"
    su_mode="$(conf_get "$CONF" su_mode)"
    sepolicy_dest="$(conf_get "$CONF" sepolicy)"
    rc_dest="$(conf_get "$CONF" daemon_init)"
    method="$(conf_get "$CONF" method)"
    version="$(conf_get "$CONF" prop_ro_su_version)"

    log "target=$target method=$method android=$(conf_get "$CONF" android_version)"

    remount_rw
    install_su_binary "$su_dest" "${su_mode:-06755}"
    install_sepolicy "$sepolicy_dest"
    install_daemon_rc "$rc_dest"
    patch_build_prop "$version"
    setup_data_dir

    if [ "$method" = "kernelsu" ]; then
        install_kernelsu_hint
    fi

    remount_ro
    log "done. Reboot to start the su daemon."
    log "NOTE: compile-only build, not tested on a device."
}

main "$@"

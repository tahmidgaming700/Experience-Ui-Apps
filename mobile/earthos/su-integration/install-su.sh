#!/sbin/sh
# EarthOS S — SU Integration Installer
# Integrates root (su) into PixelOS 12 or 13 system images.
#
# Usage:
#   install-su.sh --system /path/to/system-mount [--version 12|13]
#   install-su.sh --detect   (auto-detect Android version)
#
# This script is designed to run in recovery or from the dual-boot
# installer.  It modifies the mounted /system partition in place.
#
# BOOT_TEST_RESULT: Not tested on any phone.  Compile / QEMU only.

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SYSTEM_MNT=""
ANDROID_VER=""
CONF=""
LOGFILE="/tmp/install-su.log"
DRY_RUN=0

# ── helpers ──────────────────────────────────────────────────────
log() { echo "[su-install] $1" | tee -a "$LOGFILE"; }
die() { log "ERROR: $1"; exit 1; }

usage() {
    cat <<EOF
EarthOS S — SU Integration Installer

Usage:
  $0 --system <mount-point> [--version 12|13] [--dry-run]
  $0 --detect

Options:
  --system PATH    Mounted system partition (e.g. /system)
  --version N      Force Android version (12 or 13)
  --detect         Auto-detect version from /system/build.prop
  --dry-run        Print actions without modifying anything
  -h, --help       This help
EOF
    exit 0
}

# ── argument parsing ─────────────────────────────────────────────
while [ $# -gt 0 ]; do
    case "$1" in
        --system)  SYSTEM_MNT="$2"; shift 2 ;;
        --version) ANDROID_VER="$2"; shift 2 ;;
        --detect)  SYSTEM_MNT="/system"; shift ;;
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) usage ;;
        *) die "Unknown option: $1" ;;
    esac
done

[ -z "$SYSTEM_MNT" ] && die "No --system path given"
[ -d "$SYSTEM_MNT" ] || die "$SYSTEM_MNT is not a directory"

: > "$LOGFILE"
log "Starting SU integration"
log "System mount: $SYSTEM_MNT"

# ── detect Android version ───────────────────────────────────────
detect_version() {
    local bp="$SYSTEM_MNT/build.prop"
    [ -f "$bp" ] || bp="$SYSTEM_MNT/system/build.prop"
    [ -f "$bp" ] || die "Cannot find build.prop"

    local ver
    ver="$(grep -m1 '^ro.build.version.release=' "$bp" | cut -d= -f2 | tr -d '[:space:]')"
    case "$ver" in
        12*) ANDROID_VER=12 ;;
        13*) ANDROID_VER=13 ;;
        *)   die "Unsupported Android version: $ver" ;;
    esac
    log "Detected Android $ANDROID_VER"
}

if [ -z "$ANDROID_VER" ]; then
    detect_version
fi

case "$ANDROID_VER" in
    12) CONF="$SCRIPT_DIR/pixelos12.conf" ;;
    13) CONF="$SCRIPT_DIR/pixelos13.conf" ;;
    *)  die "Unsupported version: $ANDROID_VER" ;;
esac

[ -f "$CONF" ] || die "Config not found: $CONF"
log "Using config: $CONF"

# ── read config values ───────────────────────────────────────────
conf_get() {
    local key="$1"
    grep -m1 "^${key}=" "$CONF" 2>/dev/null | cut -d= -f2- | tr -d '[:space:]'
}

SU_BINARY_PATH="$(conf_get su_binary)"
SU_LINK_PATH="$(conf_get su_link)"
SU_DAEMON_RC="$(conf_get su_daemon_rc)"
SU_DATA="$(conf_get su_data)"
PREFER_KSU="$(conf_get prefer_kernelsu)"
KSU_CHECK="$(conf_get kconfig_check)"

# ── remount system read-write ────────────────────────────────────
remount_rw() {
    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] Would remount $SYSTEM_MNT rw"
        return
    fi
    mount -o remount,rw "$SYSTEM_MNT" 2>/dev/null || {
        log "WARN: remount rw failed — may already be rw"
    }
}

# ── check for KernelSU ───────────────────────────────────────────
check_kernelsu() {
    if [ "$PREFER_KSU" = "true" ] && [ -n "$KSU_CHECK" ]; then
        # check /proc/config.gz or /proc/version
        if [ -f /proc/config.gz ]; then
            if zcat /proc/config.gz 2>/dev/null | grep -q "^${KSU_CHECK}=y"; then
                log "KernelSU detected in running kernel"
                return 0
            fi
        fi
        # check the kernel image if mounted
        local kconfig="$SYSTEM_MNT/kernel_config"
        if [ -f "$kconfig" ] && grep -q "^${KSU_CHECK}=y" "$kconfig"; then
            log "KernelSU detected in kernel config"
            return 0
        fi
    fi
    return 1
}

# ── install su binary ────────────────────────────────────────────
install_su_binary() {
    local su_src="$SCRIPT_DIR/su"
    local su_dst="$SYSTEM_MNT$SU_BINARY_PATH"
    local su_lnk="$SYSTEM_MNT$SU_LINK_PATH"

    if [ ! -f "$su_src" ]; then
        # try to compile it
        if [ -f "$SCRIPT_DIR/su.c" ] && command -v aarch64-linux-gnu-gcc >/dev/null 2>&1; then
            log "Compiling su binary..."
            aarch64-linux-gnu-gcc -static -O2 -o "$su_src" \
                "$SCRIPT_DIR/su.c" >> "$LOGFILE" 2>&1 \
                || die "Failed to compile su"
        else
            die "su binary not found and cannot compile"
        fi
    fi

    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] Would install $su_src -> $su_dst"
        return
    fi

    mkdir -p "$(dirname "$su_dst")"
    cp "$su_src" "$su_dst"
    chmod 6755 "$su_dst"
    chown 0:0 "$su_dst"
    log "Installed su binary: $su_dst"

    # create symlink
    mkdir -p "$(dirname "$su_lnk")"
    ln -sf "$SU_BINARY_PATH" "$su_lnk"
    log "Created symlink: $su_lnk -> $SU_BINARY_PATH"
}

# ── install KernelSU manager (Android 13) ────────────────────────
install_kernelsu_manager() {
    if [ "$ANDROID_VER" != "13" ] || [ "$PREFER_KSU" != "true" ]; then
        return
    fi

    local ksu_apk="$SCRIPT_DIR/$(conf_get ksu_manager_apk)"
    local ksu_dst="$SYSTEM_MNT$(conf_get ksu_manager_path)"

    if [ ! -f "$ksu_apk" ]; then
        log "WARN: KernelSU Manager APK not found, skipping"
        return
    fi

    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] Would install KernelSU Manager"
        return
    fi

    mkdir -p "$ksu_dst"
    cp "$ksu_apk" "$ksu_dst/KernelSUManager.apk"
    chmod 0644 "$ksu_dst/KernelSUManager.apk"
    log "Installed KernelSU Manager"
}

# ── install SELinux policy ───────────────────────────────────────
install_sepolicy() {
    local policy_src="$SCRIPT_DIR/superuser-policy.te"
    local policy_dir="$SYSTEM_MNT$(conf_get policy_dir)"

    if [ ! -f "$policy_src" ]; then
        log "WARN: superuser-policy.te not found, skipping"
        return
    fi

    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] Would install SELinux policy"
        return
    fi

    mkdir -p "$policy_dir"
    cp "$policy_src" "$policy_dir/superuser-policy.te"
    chmod 0644 "$policy_dir/superuser-policy.te"
    log "Installed SELinux policy module"

    # patch file_contexts
    local fc="$SYSTEM_MNT$(conf_get file_contexts)"
    if [ -f "$fc" ]; then
        if ! grep -q "su_exec" "$fc"; then
            echo "/system/xbin/su    u:object_r:su_exec:s0" >> "$fc"
            echo "/system/bin/su     u:object_r:su_exec:s0" >> "$fc"
            log "Patched file_contexts for su"
        fi
    fi
}

# ── patch build.prop ─────────────────────────────────────────────
patch_build_prop() {
    local bp="$SYSTEM_MNT/build.prop"
    [ -f "$bp" ] || bp="$SYSTEM_MNT/system/build.prop"
    [ -f "$bp" ] || { log "WARN: build.prop not found"; return; }

    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] Would patch build.prop"
        return
    fi

    local props="ro.debuggable ro.secure ro.adb.secure persist.sys.root_access"
    for prop in $props; do
        local val
        val="$(conf_get "$prop")"
        [ -z "$val" ] && continue

        if grep -q "^${prop}=" "$bp"; then
            sed -i "s|^${prop}=.*|${prop}=${val}|" "$bp"
        else
            echo "${prop}=${val}" >> "$bp"
        fi
        log "Set $prop=$val"
    done

    # add EarthOS manufacturer
    if ! grep -q "ro.product.manufacturer=Harmony" "$bp"; then
        echo "ro.product.manufacturer=Harmony" >> "$bp"
        echo "ro.product.brand=Harmony" >> "$bp"
        echo "ro.earthos.su=true" >> "$bp"
    fi
}

# ── install su daemon init script ────────────────────────────────
install_su_daemon() {
    local rc_dst="$SYSTEM_MNT$SU_DAEMON_RC"

    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] Would install su daemon rc"
        return
    fi

    mkdir -p "$(dirname "$rc_dst")"
    cat > "$rc_dst" <<'RC'
# EarthOS S — su daemon service
service su_daemon /system/xbin/su --daemon
    class late_start
    user root
    group root
    seclabel u:r:su:s0
    oneshot
    disabled

on property:persist.sys.root_access=3
    start su_daemon

on property:persist.sys.root_access=1
    start su_daemon
RC
    chmod 0644 "$rc_dst"
    log "Installed su daemon init script"
}

# ── set up /data/su ──────────────────────────────────────────────
setup_su_data() {
    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] Would create $SU_DATA"
        return
    fi

    mkdir -p "$SU_DATA"
    chmod 0700 "$SU_DATA"
    chown 0:0 "$SU_DATA"

    # default config: allow shell
    cat > "$SU_DATA/su.conf" <<CONF
# EarthOS S su access control
# Format: allow <uid>  or  allow *
allow 0
allow 1000
allow 2000
CONF
    chmod 0600 "$SU_DATA/su.conf"
    log "Created $SU_DATA with default config"
}

# ── main ─────────────────────────────────────────────────────────
log "=== EarthOS S SU Integration ==="
log "Android version: $ANDROID_VER"
log "Config: $CONF"
log ""

remount_rw

# decide: KernelSU or setuid su
USE_KSU=0
if [ "$ANDROID_VER" = "13" ] && [ "$PREFER_KSU" = "true" ]; then
    if check_kernelsu; then
        USE_KSU=1
        log "Using KernelSU (kernel has $KSU_CHECK=y)"
    else
        log "KernelSU not in kernel, falling back to setuid su"
    fi
fi

# install su binary (always, even with KernelSU as fallback)
install_su_binary

# install KernelSU manager if applicable
if [ "$USE_KSU" -eq 1 ]; then
    install_kernelsu_manager
fi

# SELinux policy
install_sepolicy

# build.prop patches
patch_build_prop

# su daemon init script
install_su_daemon

# /data/su setup
setup_su_data

# remount ro
if [ "$DRY_RUN" -eq 0 ]; then
    mount -o remount,ro "$SYSTEM_MNT" 2>/dev/null || true
fi

log ""
log "=== SU Integration Complete ==="
log "Root access is now available via /system/xbin/su"
if [ "$USE_KSU" -eq 1 ]; then
    log "KernelSU is the primary root provider."
fi
log ""

#!/system/bin/sh
# probe.sh — Non-destructive root path scanner for Huawei Y9 2019
# Runs as shell user. Checks every known path to root access.
# Usage: adb push probe.sh /data/local/tmp/ && adb shell sh /data/local/tmp/probe.sh

P="[+]"
F="[-]"
W="[?]"
FOUND_PATHS=""

pr() {
    if [ "$2" = "1" ]; then
        echo "$P $1"
    else
        echo "$F $1"
    fi
}

add_path() {
    FOUND_PATHS="${FOUND_PATHS}  - $1
"
}

echo "============================================"
echo "  Root Path Probe — Huawei Y9 2019"
echo "============================================"
echo ""
echo "Date:      $(date 2>/dev/null || echo unknown)"
echo "Kernel:    $(uname -r 2>/dev/null || cat /proc/version 2>/dev/null | cut -d' ' -f3)"
echo "Arch:      $(uname -m 2>/dev/null || echo unknown)"
echo "UID:       $(id 2>/dev/null || echo unknown)"
echo "Android:   $(getprop ro.build.version.release 2>/dev/null)"
echo "SDK:       $(getprop ro.build.version.sdk 2>/dev/null)"
echo "Patch:     $(getprop ro.build.version.security_patch 2>/dev/null)"
echo "Build:     $(getprop ro.build.display.id 2>/dev/null)"
echo ""

# ── 1. su binary ──────────────────────────────────────────
echo "=== 1. SU BINARY ==="
SU_FOUND=0
for p in \
    /system/bin/su /system/xbin/su /sbin/su \
    /data/local/tmp/su /data/adb/su /su/bin/su \
    /magisk/.core/bin/su /debug_ramdisk/su \
    /apex/com.android.runtime/bin/su; do
    if [ -f "$p" ] 2>/dev/null; then
        echo "$P su binary: $p ($(ls -la "$p" 2>/dev/null))"
        SU_FOUND=1
        add_path "su binary at $p"
    fi
done
# Check PATH
SU_PATH="$(command -v su 2>/dev/null)"
if [ -n "$SU_PATH" ]; then
    echo "$P su in PATH: $SU_PATH"
    SU_FOUND=1
    add_path "su in PATH: $SU_PATH"
fi
# Try actually running su
if [ "$SU_FOUND" = "1" ]; then
    SU_OUT="$(su -c id 2>&1)"
    if echo "$SU_OUT" | grep -q "uid=0"; then
        echo "$P su works! Already have root!"
        add_path "WORKING su — already root"
    else
        echo "$W su exists but: $SU_OUT"
    fi
fi
[ "$SU_FOUND" = "0" ] && echo "$F No su binary found"
echo ""

# ── 2. Magisk ─────────────────────────────────────────────
echo "=== 2. MAGISK ==="
MAGISK=0
for p in /data/adb/magisk /sbin/.magisk /data/adb/modules /cache/.magisk; do
    if [ -e "$p" ] 2>/dev/null; then
        echo "$P Magisk path: $p"
        MAGISK=1
        add_path "Magisk at $p"
    fi
done
# Magisk app
if pm list packages 2>/dev/null | grep -q "com.topjohnwu.magisk"; then
    echo "$P Magisk Manager app installed"
    MAGISK=1
    add_path "Magisk Manager app"
fi
MAGISK_PROP="$(getprop magisk.version 2>/dev/null)"
if [ -n "$MAGISK_PROP" ]; then
    echo "$P Magisk version prop: $MAGISK_PROP"
    MAGISK=1
fi
[ "$MAGISK" = "0" ] && echo "$F No Magisk found"
echo ""

# ── 3. SuperSU ────────────────────────────────────────────
echo "=== 3. SUPERSU ==="
SUPERSU=0
for p in /system/app/Superuser.apk /system/app/SuperSU \
         /system/xbin/daemonsu /system/etc/.installed_su_daemon; do
    if [ -e "$p" ] 2>/dev/null; then
        echo "$P SuperSU path: $p"
        SUPERSU=1
        add_path "SuperSU at $p"
    fi
done
[ "$SUPERSU" = "0" ] && echo "$F No SuperSU found"
echo ""

# ── 4. Build properties ──────────────────────────────────
echo "=== 4. BUILD PROPERTIES ==="
DEBUGGABLE="$(getprop ro.debuggable 2>/dev/null)"
SECURE="$(getprop ro.secure 2>/dev/null)"
BUILD_TYPE="$(getprop ro.build.type 2>/dev/null)"
ADB_SECURE="$(getprop ro.adb.secure 2>/dev/null)"

echo "    ro.debuggable  = $DEBUGGABLE"
echo "    ro.secure      = $SECURE"
echo "    ro.build.type  = $BUILD_TYPE"
echo "    ro.adb.secure  = $ADB_SECURE"

if [ "$DEBUGGABLE" = "1" ]; then
    echo "$P ro.debuggable=1 — adbd may allow root"
    add_path "ro.debuggable=1"
fi
if [ "$SECURE" = "0" ]; then
    echo "$P ro.secure=0 — adb runs as root"
    add_path "ro.secure=0"
fi
if [ "$BUILD_TYPE" = "userdebug" ] || [ "$BUILD_TYPE" = "eng" ]; then
    echo "$P Build type: $BUILD_TYPE — debug build"
    add_path "Debug build: $BUILD_TYPE"
fi
echo ""

# ── 5. Current UID ────────────────────────────────────────
echo "=== 5. CURRENT IDENTITY ==="
CUR_UID="$(id -u 2>/dev/null)"
echo "    uid=$(id -u) gid=$(id -g) groups=$(id -G 2>/dev/null || groups 2>/dev/null)"
if [ "$CUR_UID" = "0" ]; then
    echo "$P Already running as root!"
    add_path "ALREADY ROOT"
fi
echo ""

# ── 6. Block device access ───────────────────────────────
echo "=== 6. BLOCK DEVICE ACCESS ==="
EREC="/dev/block/by-name/erecovery_ramdisk"
if [ -e "$EREC" ]; then
    echo "$P erecovery_ramdisk exists: $EREC"
    # Try read
    if dd if="$EREC" of=/dev/null bs=1 count=1 2>/dev/null; then
        echo "$P erecovery_ramdisk READABLE"
        add_path "erecovery_ramdisk readable"
    else
        echo "$F erecovery_ramdisk not readable"
    fi
    # Try write (open for append, write zero bytes — harmless)
    if (exec 3>>"$EREC") 2>/dev/null; then
        echo "$P erecovery_ramdisk WRITABLE — can dd directly!"
        add_path "erecovery_ramdisk WRITABLE (direct dd possible!)"
    else
        echo "$F erecovery_ramdisk not writable"
    fi
else
    echo "$F erecovery_ramdisk not found at $EREC"
    # List what we can see
    echo "    Visible block devices:"
    ls /dev/block/by-name/ 2>/dev/null | head -20
fi
# Check other block devices
READABLE_BLOCKS=0
for dev in kernel recovery_ramdisk erecovery_kernel system vendor; do
    DEV="/dev/block/by-name/$dev"
    if [ -e "$DEV" ] && dd if="$DEV" of=/dev/null bs=1 count=1 2>/dev/null; then
        echo "$P $dev readable"
        READABLE_BLOCKS=$((READABLE_BLOCKS + 1))
    fi
done
[ "$READABLE_BLOCKS" -gt 0 ] && echo "    $READABLE_BLOCKS block devices readable"
echo ""

# ── 7. /dev/kmem and /dev/mem ─────────────────────────────
echo "=== 7. KERNEL MEMORY DEVICES ==="
for dev in /dev/kmem /dev/mem /dev/port; do
    if [ -e "$dev" ]; then
        PERM="$(ls -la "$dev" 2>/dev/null)"
        echo "$W $dev exists: $PERM"
        if dd if="$dev" of=/dev/null bs=1 count=1 2>/dev/null; then
            echo "$P $dev READABLE"
            add_path "$dev readable"
        else
            echo "$F $dev not readable"
        fi
    else
        echo "$F $dev does not exist"
    fi
done
echo ""

# ── 8. debugfs ────────────────────────────────────────────
echo "=== 8. DEBUGFS ==="
if mount 2>/dev/null | grep -q debugfs; then
    echo "$P debugfs is mounted"
    DEBUGFS_DIR="$(mount 2>/dev/null | grep debugfs | head -1 | awk '{print $3}')"
    if [ -r "$DEBUGFS_DIR" ] 2>/dev/null; then
        echo "$P debugfs readable at $DEBUGFS_DIR"
        add_path "debugfs readable at $DEBUGFS_DIR"
        ls "$DEBUGFS_DIR" 2>/dev/null | head -10
    fi
elif [ -d /sys/kernel/debug ]; then
    if ls /sys/kernel/debug/ >/dev/null 2>&1; then
        echo "$P /sys/kernel/debug accessible"
        add_path "/sys/kernel/debug accessible"
    else
        echo "$F /sys/kernel/debug exists but not accessible"
    fi
else
    echo "$F debugfs not mounted"
fi
echo ""

# ── 9. uevent_helper ─────────────────────────────────────
echo "=== 9. UEVENT HELPER ==="
UEH="/sys/kernel/uevent_helper"
if [ -e "$UEH" ]; then
    CUR="$(cat "$UEH" 2>/dev/null)"
    echo "$W uevent_helper exists, current value: '$CUR'"
    if [ -w "$UEH" ] 2>/dev/null; then
        echo "$P uevent_helper WRITABLE — root via uevent!"
        add_path "uevent_helper writable"
    else
        echo "$F uevent_helper not writable"
    fi
else
    echo "$F uevent_helper not found"
fi
echo ""

# ── 10. /proc/kallsyms ───────────────────────────────────
echo "=== 10. KERNEL SYMBOLS ==="
KPTR="$(cat /proc/sys/kernel/kptr_restrict 2>/dev/null)"
echo "    kptr_restrict = $KPTR"
if [ -r /proc/kallsyms ]; then
    FIRST="$(head -1 /proc/kallsyms 2>/dev/null)"
    if echo "$FIRST" | grep -q "^0000000000000000"; then
        echo "$F kallsyms readable but addresses zeroed"
    else
        echo "$P kallsyms readable WITH addresses!"
        add_path "kallsyms with addresses (kernel symbol leak)"
    fi
else
    echo "$F kallsyms not readable"
fi
echo ""

# ── 11. Setuid/setgid binaries ───────────────────────────
echo "=== 11. SETUID/SETGID BINARIES ==="
SUID_LIST="$(find /system /vendor /sbin /apex 2>/dev/null \( -perm -4000 -o -perm -2000 \) -type f 2>/dev/null)"
if [ -n "$SUID_LIST" ]; then
    echo "$P Found setuid/setgid binaries:"
    echo "$SUID_LIST" | while read -r f; do
        echo "    $(ls -la "$f" 2>/dev/null)"
    done
    SUID_COUNT="$(echo "$SUID_LIST" | wc -l)"
    add_path "$SUID_COUNT setuid/setgid binaries found"
else
    echo "$F No setuid/setgid binaries found"
fi
echo ""

# ── 12. Filesystem writability ────────────────────────────
echo "=== 12. FILESYSTEM WRITABILITY ==="
for mnt in /system /vendor /product /odm; do
    if touch "${mnt}/.probe_test" 2>/dev/null; then
        rm -f "${mnt}/.probe_test" 2>/dev/null
        echo "$P $mnt WRITABLE"
        add_path "$mnt writable"
    else
        echo "$F $mnt not writable"
    fi
done
# /data/local/tmp
if [ -w /data/local/tmp ]; then
    echo "$P /data/local/tmp writable"
    # Check if executable
    echo '#!/system/bin/sh' > /data/local/tmp/.exec_test 2>/dev/null
    echo 'echo ok' >> /data/local/tmp/.exec_test 2>/dev/null
    chmod 755 /data/local/tmp/.exec_test 2>/dev/null
    if /data/local/tmp/.exec_test >/dev/null 2>&1; then
        echo "$P /data/local/tmp executable"
        add_path "/data/local/tmp writable+executable"
    else
        echo "$W /data/local/tmp writable but not executable (noexec mount)"
    fi
    rm -f /data/local/tmp/.exec_test 2>/dev/null
else
    echo "$F /data/local/tmp not writable"
fi
echo ""

# ── 13. run-as ────────────────────────────────────────────
echo "=== 13. RUN-AS ==="
if command -v run-as >/dev/null 2>&1; then
    # Try a few known packages
    for pkg in com.android.shell com.android.systemui com.android.settings; do
        RUNAS_OUT="$(run-as "$pkg" id 2>&1)"
        if echo "$RUNAS_OUT" | grep -q "uid="; then
            echo "$P run-as $pkg works: $RUNAS_OUT"
            add_path "run-as works for $pkg"
        fi
    done
    echo "    run-as binary: $(ls -la "$(command -v run-as)" 2>/dev/null)"
else
    echo "$F run-as not found"
fi
echo ""

# ── 14. SELinux ───────────────────────────────────────────
echo "=== 14. SELINUX ==="
ENFORCE="$(getenforce 2>/dev/null || cat /sys/fs/selinux/enforce 2>/dev/null)"
echo "    Mode: $ENFORCE"
if [ "$ENFORCE" = "Permissive" ] || [ "$ENFORCE" = "0" ]; then
    echo "$P SELinux is PERMISSIVE — many paths open"
    add_path "SELinux permissive"
fi
if [ "$ENFORCE" = "Disabled" ]; then
    echo "$P SELinux is DISABLED"
    add_path "SELinux disabled"
fi
# Can we write to enforce?
ENFORCE_FILE="/sys/fs/selinux/enforce"
if [ -w "$ENFORCE_FILE" ] 2>/dev/null; then
    echo "$P selinux/enforce WRITABLE — can set permissive!"
    add_path "selinux/enforce writable"
fi
# SELinux context
echo "    Context: $(id -Z 2>/dev/null || cat /proc/self/attr/current 2>/dev/null)"
echo ""

# ── 15. /proc/config.gz ──────────────────────────────────
echo "=== 15. KERNEL CONFIG ==="
if [ -r /proc/config.gz ]; then
    echo "$P /proc/config.gz readable"
    # Try to decompress and check key configs
    if command -v zcat >/dev/null 2>&1; then
        KCONF="$(zcat /proc/config.gz 2>/dev/null)"
    elif command -v gzip >/dev/null 2>&1; then
        KCONF="$(gzip -dc /proc/config.gz 2>/dev/null)"
    else
        KCONF=""
        echo "$W Cannot decompress (no zcat/gzip)"
    fi
    if [ -n "$KCONF" ]; then
        for opt in CONFIG_USER_NS CONFIG_BPF CONFIG_BPF_SYSCALL CONFIG_USERFAULTFD \
                   CONFIG_SECURITY_SELINUX_DEVELOP CONFIG_DEVKMEM CONFIG_DEVMEM \
                   CONFIG_MODULES CONFIG_KPROBES CONFIG_PERF_EVENTS \
                   CONFIG_IO_URING CONFIG_DEBUG_FS CONFIG_ANDROID_BINDER_IPC; do
            VAL="$(echo "$KCONF" | grep "^${opt}=" | head -1)"
            NOT="$(echo "$KCONF" | grep "^# ${opt} is not set" | head -1)"
            if [ -n "$VAL" ]; then
                echo "    $VAL"
            elif [ -n "$NOT" ]; then
                echo "    $opt is not set"
            fi
        done
    fi
    add_path "/proc/config.gz readable"
else
    echo "$F /proc/config.gz not readable"
fi
echo ""

# ── 16. Kernel modules ───────────────────────────────────
echo "=== 16. KERNEL MODULES ==="
if [ -r /proc/modules ]; then
    MOD_COUNT="$(wc -l < /proc/modules 2>/dev/null)"
    echo "$P /proc/modules readable ($MOD_COUNT modules loaded)"
    add_path "/proc/modules readable"
fi
if [ -d /sys/module ]; then
    echo "    /sys/module accessible"
fi
# Can we insert modules?
if [ -w /dev ] 2>/dev/null; then
    echo "$W /dev writable — module loading might work"
fi
echo ""

# ── 17. Binder devices ───────────────────────────────────
echo "=== 17. BINDER DEVICES ==="
for dev in /dev/binder /dev/hwbinder /dev/vndbinder; do
    if [ -e "$dev" ]; then
        PERM="$(ls -la "$dev" 2>/dev/null | awk '{print $1, $3, $4}')"
        echo "$P $dev exists ($PERM)"
        # Can we open it?
        if (exec 3<"$dev") 2>/dev/null; then
            echo "    -> READABLE (CVE-2019-2215/CVE-2020-0041 reachable)"
            add_path "$dev accessible (binder exploits reachable)"
        else
            echo "    -> not readable"
        fi
    else
        echo "$F $dev not found"
    fi
done
echo ""

# ── 18. GPU devices ──────────────────────────────────────
echo "=== 18. GPU DEVICES ==="
for dev in /dev/mali0 /dev/mali /dev/kgsl-3d0 /dev/pvrsrvkm \
           /dev/dri/card0 /dev/dri/renderD128; do
    if [ -e "$dev" ]; then
        PERM="$(ls -la "$dev" 2>/dev/null | awk '{print $1, $3, $4}')"
        echo "$P $dev exists ($PERM)"
        add_path "GPU device $dev"
    fi
done
echo ""

# ── 19. HiSilicon specific ───────────────────────────────
echo "=== 19. HISILICON SPECIFIC ==="
HISI_DEVS=""
for dev in /dev/hi_* /dev/hisi_* /dev/jpu /dev/vpu /dev/venc /dev/vdec; do
    if [ -e "$dev" ] 2>/dev/null; then
        HISI_DEVS="${HISI_DEVS} $dev"
    fi
done
# Use ls to handle glob
for dev in $(ls /dev/hi_* /dev/hisi_* 2>/dev/null); do
    echo "$P HiSi device: $dev ($(ls -la "$dev" 2>/dev/null | awk '{print $1}'))"
    add_path "HiSi device $dev"
done
if [ -d /sys/devices/platform ]; then
    HISI_PLAT="$(ls /sys/devices/platform/ 2>/dev/null | grep -i hisi | head -10)"
    if [ -n "$HISI_PLAT" ]; then
        echo "    HiSi platform devices:"
        echo "$HISI_PLAT" | while read -r d; do echo "      $d"; done
    fi
fi
[ -z "$HISI_DEVS" ] && echo "$F No HiSi devices found via /dev/hi_*"
echo ""

# ── 20. /dev/ion ─────────────────────────────────────────
echo "=== 20. ION ALLOCATOR ==="
if [ -e /dev/ion ]; then
    PERM="$(ls -la /dev/ion 2>/dev/null | awk '{print $1, $3, $4}')"
    echo "$P /dev/ion exists ($PERM)"
    add_path "/dev/ion accessible"
else
    echo "$F /dev/ion not found"
fi
echo ""

# ── 21. ptrace scope ─────────────────────────────────────
echo "=== 21. PTRACE ==="
PTRACE_SCOPE="$(cat /proc/sys/kernel/yama/ptrace_scope 2>/dev/null)"
if [ -n "$PTRACE_SCOPE" ]; then
    echo "    ptrace_scope = $PTRACE_SCOPE"
    if [ "$PTRACE_SCOPE" = "0" ]; then
        echo "$P ptrace unrestricted"
        add_path "ptrace_scope=0 (CVE-2019-13272)"
    fi
else
    echo "$W ptrace_scope not found (Yama may be disabled — ptrace unrestricted)"
    add_path "Yama LSM absent (ptrace may be unrestricted)"
fi
echo ""

# ── 22. perf_event / eBPF / userfaultfd ───────────────────
echo "=== 22. ADVANCED KERNEL FEATURES ==="
# perf_event_paranoid
PERF_PARA="$(cat /proc/sys/kernel/perf_event_paranoid 2>/dev/null)"
echo "    perf_event_paranoid = $PERF_PARA"
if [ -n "$PERF_PARA" ] && [ "$PERF_PARA" -lt 2 ] 2>/dev/null; then
    echo "$P perf_event accessible to unprivileged users"
    add_path "perf_event_paranoid < 2"
fi
# unprivileged_bpf_disabled
BPF_DIS="$(cat /proc/sys/kernel/unprivileged_bpf_disabled 2>/dev/null)"
echo "    unprivileged_bpf_disabled = $BPF_DIS"
if [ "$BPF_DIS" = "0" ]; then
    echo "$P Unprivileged BPF enabled"
    add_path "unprivileged BPF enabled"
fi
# unprivileged_userfaultfd
UFFD="$(cat /proc/sys/vm/unprivileged_userfaultfd 2>/dev/null)"
echo "    unprivileged_userfaultfd = $UFFD"
if [ "$UFFD" = "1" ]; then
    echo "$P Unprivileged userfaultfd enabled"
    add_path "userfaultfd enabled"
fi
echo ""

# ── 23. /proc/sysrq-trigger ──────────────────────────────
echo "=== 23. SYSRQ ==="
if [ -w /proc/sysrq-trigger ] 2>/dev/null; then
    echo "$P sysrq-trigger WRITABLE"
    add_path "sysrq-trigger writable"
else
    echo "$F sysrq-trigger not writable"
fi
echo ""

# ── 24. nsenter / unshare ─────────────────────────────────
echo "=== 24. NAMESPACE TOOLS ==="
for tool in nsenter unshare; do
    if command -v "$tool" >/dev/null 2>&1; then
        echo "$P $tool available"
        add_path "$tool available"
    else
        echo "$F $tool not found"
    fi
done
# Try unshare user namespace
if command -v unshare >/dev/null 2>&1; then
    UNSHARE_OUT="$(unshare -U id 2>&1)"
    if echo "$UNSHARE_OUT" | grep -q "uid=0"; then
        echo "$P unshare -U gives uid 0 in user namespace!"
        add_path "unshare -U → uid 0 in user namespace"
    else
        echo "    unshare -U: $UNSHARE_OUT"
    fi
fi
echo ""

# ── 25. Init property service ─────────────────────────────
echo "=== 25. PROPERTY SERVICE ==="
PROP_SOCK="/dev/socket/property_service"
if [ -e "$PROP_SOCK" ]; then
    PERM="$(ls -la "$PROP_SOCK" 2>/dev/null | awk '{print $1, $3, $4}')"
    echo "$P property_service socket: $PERM"
    # Can we set system props?
    if setprop "ro.test.probe" "1" 2>/dev/null; then
        echo "$P Can set ro.* properties!"
        add_path "Can set ro.* properties"
    fi
else
    echo "$F property_service socket not found"
fi
echo ""

# ── 26. CVE version matching ─────────────────────────────
echo "=== 26. CVE APPLICABILITY ==="
KVER="$(uname -r 2>/dev/null)"
KVER_NUM="$(echo "$KVER" | sed 's/-.*//')"
SEC_PATCH="$(getprop ro.build.version.security_patch 2>/dev/null)"

echo "    Kernel: $KVER_NUM   Patch level: $SEC_PATCH"
echo ""

# CVE-2016-5195 Dirty COW: fixed in 4.9.0 (4.9 released after fix)
echo "    CVE-2016-5195 (Dirty COW)"
echo "      Fixed in: 4.8.3, 4.7.9 — 4.9 released with fix"
echo "      Status: LIKELY PATCHED (4.9 includes fix)"
echo ""

# CVE-2019-2215 Binder UAF: fixed Oct 2019
echo "    CVE-2019-2215 (Binder UAF)"
echo "      Affects: 3.18, 4.4, 4.9, 4.14 before Oct 2019 patch"
if [ -n "$SEC_PATCH" ]; then
    # Compare patch date
    PATCH_Y="$(echo "$SEC_PATCH" | cut -d- -f1)"
    PATCH_M="$(echo "$SEC_PATCH" | cut -d- -f2)"
    if [ "$PATCH_Y" -gt 2019 ] 2>/dev/null || \
       { [ "$PATCH_Y" = "2019" ] && [ "$PATCH_M" -ge 10 ] 2>/dev/null; }; then
        echo "      Status: GSI patch level >= Oct 2019 (GSI patched)"
        echo "      BUT: kernel source may predate the fix!"
        echo "      -> WORTH TESTING (Huawei kernel may be unpatched)"
        add_path "CVE-2019-2215 — kernel may predate fix"
    else
        echo "      Status: GSI patch < Oct 2019 — LIKELY VULNERABLE"
        add_path "CVE-2019-2215 — likely vulnerable"
    fi
else
    echo "      Status: Unknown patch level — WORTH TESTING"
    add_path "CVE-2019-2215 — unknown patch status"
fi
echo ""

# CVE-2019-13272 ptrace: affects 4.9.1–4.9.184
echo "    CVE-2019-13272 (ptrace TRACEME)"
echo "      Affects: 4.9.1 to 4.9.184"
case "$KVER_NUM" in
    4.9.*)
        MINOR="$(echo "$KVER_NUM" | cut -d. -f3)"
        if [ "$MINOR" -le 184 ] 2>/dev/null; then
            echo "      Status: Kernel $KVER_NUM IN vulnerable range!"
            add_path "CVE-2019-13272 — kernel in vulnerable range"
        else
            echo "      Status: Kernel $KVER_NUM PATCHED"
        fi
        ;;
    *)
        echo "      Status: Different kernel branch"
        ;;
esac
echo ""

# CVE-2020-0041 Binder OOB: fixed Mar 2020
echo "    CVE-2020-0041 (Binder OOB write)"
echo "      Affects: 4.9 before Mar 2020 patch"
echo "      Status: WORTH TESTING (vendor kernel may predate fix)"
add_path "CVE-2020-0041 — worth testing"
echo ""

# CVE-2021-22555 Netfilter compat
echo "    CVE-2021-22555 (Netfilter compat)"
echo "      Affects: 2.6.19 through 5.12"
echo "      Requires: CAP_NET_ADMIN or user namespaces"
echo "      Status: NEEDS unprivileged user namespaces to exploit"
echo ""

# CVE-2022-0847 Dirty Pipe
echo "    CVE-2022-0847 (Dirty Pipe)"
echo "      Affects: 5.8+ ONLY"
echo "      Status: NOT APPLICABLE (kernel 4.9)"
echo ""

# CVE-2022-20409 io_uring
echo "    CVE-2022-20409 (io_uring)"
echo "      Affects: 5.1+ ONLY"
echo "      Status: NOT APPLICABLE (kernel 4.9)"
echo ""

# CVE-2021-1048 epoll UAF
echo "    CVE-2021-1048 (epoll UAF)"
echo "      Affects: various including 4.9"
echo "      Status: WORTH TESTING (no easy public PoC)"
echo ""

# CVE-2021-0920 unix socket GC
echo "    CVE-2021-0920 (Unix socket GC)"
echo "      Affects: various including 4.9"
echo "      Status: WORTH TESTING (complex, no easy PoC)"
echo ""

# ── 27. Misc checks ──────────────────────────────────────
echo "=== 27. MISCELLANEOUS ==="

# /data/dalvik-cache writable?
if [ -w /data/dalvik-cache ] 2>/dev/null; then
    echo "$P /data/dalvik-cache writable"
    add_path "/data/dalvik-cache writable"
else
    echo "$F /data/dalvik-cache not writable"
fi

# tombstones
if [ -w /data/tombstones ] 2>/dev/null; then
    echo "$P /data/tombstones writable"
fi

# zygote socket
if [ -e /dev/socket/zygote ]; then
    echo "$P Zygote socket exists"
    if [ -w /dev/socket/zygote ] 2>/dev/null; then
        echo "$P Zygote socket WRITABLE"
        add_path "Zygote socket writable"
    fi
fi

# /proc/self/oom_score_adj writable
if [ -w /proc/self/oom_score_adj ] 2>/dev/null; then
    echo "$P /proc/self/oom_score_adj writable"
fi

# ADBD socket
if [ -e /dev/socket/adbd ]; then
    echo "$P adbd socket exists"
fi

# Writable /cache
if [ -w /cache ] 2>/dev/null; then
    echo "$P /cache writable"
    add_path "/cache writable"
fi

# Any writable cgroup
if mount 2>/dev/null | grep -q cgroup; then
    echo "$P cgroup mounted"
    CG_DIR="$(mount 2>/dev/null | grep cgroup | head -1 | awk '{print $3}')"
    if [ -w "$CG_DIR" ] 2>/dev/null; then
        echo "$P cgroup dir writable: $CG_DIR"
        add_path "cgroup writable"
    fi
fi

# /proc/self/setgroups
if [ -w /proc/self/setgroups ] 2>/dev/null; then
    echo "$P /proc/self/setgroups writable (user namespace support)"
    add_path "/proc/self/setgroups writable"
fi

echo ""

# ── 28. /proc/self/exe and linker tricks ──────────────────
echo "=== 28. LINKER / PROCESS TRICKS ==="
# LD_PRELOAD available?
echo "    /system/bin/linker64 exists: $([ -f /system/bin/linker64 ] && echo yes || echo no)"
# /proc/self/mem writable?
if [ -w /proc/self/mem ] 2>/dev/null; then
    echo "$P /proc/self/mem writable"
    add_path "/proc/self/mem writable (Dirty COW possible)"
fi
echo ""

# ══════════════════════════════════════════════════════════
echo "============================================"
echo "  SUMMARY OF FINDINGS"
echo "============================================"
echo ""
if [ -n "$FOUND_PATHS" ]; then
    echo "Potential root paths found:"
    echo "$FOUND_PATHS"
    echo ""
    echo "Recommended exploit order:"
    echo "  1. If su/Magisk works → use it directly"
    echo "  2. If block device writable → dd directly (no root needed)"
    echo "  3. If ro.debuggable=1 → try adb root"
    echo "  4. If binder accessible → try CVE-2019-2215"
    echo "  5. If ptrace unrestricted → try CVE-2019-13272"
    echo "  6. If uevent_helper writable → exploit via uevent"
    echo "  7. If /proc/self/mem writable → try Dirty COW"
    echo "  8. If kallsyms readable → kernel symbol based exploit"
    echo "  9. If user namespaces → try CVE-2021-22555"
else
    echo "No obvious root paths found."
    echo "Exploit-based approaches (compiled C) are the only option."
fi
echo ""
echo "============================================"
echo "  Probe complete."
echo "============================================"

exit 0

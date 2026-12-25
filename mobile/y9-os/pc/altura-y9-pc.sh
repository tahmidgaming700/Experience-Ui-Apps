#!/usr/bin/env bash
#
# Altura OS Mobile 1.0 for the Huawei Y9 2019 (JKM), experimental: the PC route (Linux PC with
# adb and fastboot from Android platform-tools). Design section 5.5.
#
#   altura-y9-pc.sh facts                         read-only report from Android or TWRP
#   altura-y9-pc.sh install <dir> [--ssh-key <file.pub>] [--fastboot]
#                                                 install from TWRP (dir = the downloaded zips)
#   altura-y9-pc.sh to-android <dir>              TWRP: write the saved Android kernel back
#   altura-y9-pc.sh to-altura <dir>               TWRP: write the saved Altura OS kernel
#   altura-y9-pc.sh remove <dir>                  TWRP: Android kernel back, then remove Altura
#   altura-y9-pc.sh logs                          TWRP: /data/altura/logs + pstore as a tar.gz
#
# install/to-android/to-altura/remove run the same update-binary as the TWRP zips, through adb
# in TWRP, so the checks are the same: the device, the partition named exactly "kernel"
# (25,165,824 bytes), Internet Recovery in eRecovery, battery >= 50 %, /data, free space. Before
# that, install copies the whole kernel partition to this PC and checks the copy against the
# phone. With --fastboot the kernel is written with "fastboot flash kernel" instead of dd in TWRP.
#
# This script writes only: the kernel partition (through the update-binary, or
# "fastboot flash kernel"), files below /data/altura on the phone (and its temporary copy of the
# zips, removed afterwards; on a microSD card it uses Download/ExperienceUpdates/altura-pc),
# and files in the current directory on this PC. It never erases,
# formats or flashes any other partition. Nobody has run it with a phone yet.
set -euo pipefail

VERSION=1.0
KERN_PART_BYTES=25165824
UTC="$(date -u +%Y%m%dT%H%M%SZ)"
PRE="AlturaOS-Mobile-Y9-$VERSION"
REMOTE_TMP=/tmp/altura-pc
# Keys whose values are masked in /proc/cmdline (the initramfs uses the same list).
REDACT_KEYS="serial serialno imei meid sn uid mac bt_addr wifi_mac boardid psid nvme"

say() { printf '%s\n' "$*"; }
die() { printf 'altura-y9-pc: %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "$1 not found (install Android platform-tools)"; }

adb_state() { adb get-state 2>/dev/null || true; }
# A shell command on the phone (root in TWRP; through su in Android when available).
ROOT_PREFIX=""
phone() {
    if [[ -n "$ROOT_PREFIX" ]]; then
        printf '%s\n' "$1" | adb shell "su -c sh"
    else
        adb shell "$1"
    fi
}
# The bytes of a phone file on stdout (root as for phone()).
phone_cat() {
    if [[ -n "$ROOT_PREFIX" ]]; then
        adb exec-out "su -c 'cat $1'"
    else
        adb exec-out "cat $1"
    fi
}
setup_root() {
    local uid
    uid="$(adb shell id -u 2>/dev/null | tr -d '\r')"
    if [[ "$uid" == 0 ]]; then
        ROOT_PREFIX=""
    elif adb shell 'command -v su' >/dev/null 2>&1; then
        ROOT_PREFIX="su -c "
        say "(Android without root adb: using su; approve it on the phone)"
    else
        ROOT_PREFIX=""
        say "(no root on the phone: partition facts will be missing; run facts from TWRP)"
    fi
}
need_twrp() {
    [[ "$(adb_state)" == recovery ]] || die "the phone must be in TWRP (Power + Volume Up) with USB connected; adb get-state says '$(adb_state)'"
    ROOT_PREFIX=""
}

redact_cmdline() {
    awk -v keys="$REDACT_KEYS" '
        BEGIN { n = split(keys, k, " "); for (i = 1; i <= n; i++) bad[k[i]] = 1 }
        { out = ""
          for (i = 1; i <= NF; i++) {
            t = $i; p = index(t, "=")
            if (p > 0) {
              key = substr(t, 1, p - 1); last = tolower(key); sub(/.*\./, "", last)
              if (last in bad) t = key "=<redacted>"
            }
            out = out (i > 1 ? " " : "") t
          }
          print out }'
}

# The partition node for a GPT name, from the phone (empty if none).
part_node() {
    phone "for d in /dev/block/by-name /dev/block/bootdevice/by-name; do [ -e \$d/$1 ] && { readlink -f \$d/$1; break; }; done" 2>/dev/null | tr -d '\r'
}

# Boot-image length of a local file (design 4.1); empty if no v0/v1 header at 0 or 4096.
hdr_len_at() {
    local f="$1" off="$2" magic v k r s p d
    magic="$(head -c $((off + 8)) "$f" 2>/dev/null | tail -c 8)"
    [[ "$magic" == "ANDROID!" ]] || return 0
    read -r k _ r _ s _ _ p v < <(od -v -A n -t u4 -j $((off + 8)) -N 36 "$f" | tr '\n' ' ')
    d=0
    if [[ "$v" == 1 ]]; then
        d="$(od -v -A n -t u4 -j $((off + 1632)) -N 4 "$f" | tr -d ' \n')"
    elif [[ "$v" != 0 ]]; then
        return 0
    fi
    case "$p" in 2048|4096|8192|16384) ;; *) return 0 ;; esac
    echo $(( off + p * (1 + (k + p - 1) / p + (r + p - 1) / p + (s + p - 1) / p + (d + p - 1) / p) ))
}
hdr_len() {
    local n
    n="$(hdr_len_at "$1" 0)"
    [[ -n "$n" ]] || n="$(hdr_len_at "$1" 4096)"
    echo "$n"
}

# Known kernels and recovery images: the same tables as the update-binary (name bytes sha256).
KERNEL_TABLE="stock 25165824 67af454fe8402a9bed93adde38a8e60cdfda3020170cb2121655e8449f55bac7
iceows-pm 13094912 9179d72694d314530bfe73adeac4cfecfe0f578d90fa73fb931d1369ef1feccb
iceows 13094912 06b102be7b3a0fa9458e566d0239e1368f53acdaaa94747ea3338503374b9238
altura-1.0 13094912 3dca29b2d7c08d68c70c5943b52afd80613dec4fd09c598128f55188e1924a56"
RECOVERY_TABLE="internet-recovery 24436736 c57b8214ece1094e881b149a37edbc201c962429ca50be34999348188e5567b2
internet-recovery 24408064 89342ac79736bc846eeb524b6a99f52b203b440e40a91787afacd691446342f9
internet-recovery 24399872 4c83d6348983b3da95a9da76f3fc840f9c4e66bfe2c92d28b63630f0f6cb43e6
internet-recovery 24393728 07b7c660f3d72003383c77b148e226ab6c542c299afd4418d86fedab415040ad
internet-recovery 24172544 f719868ab63a08103b3c8f74a2500758eb27519003660df7f74b6ef5c4df2551
internet-recovery 24168448 d3dba9e9cd88e27e360dd8b2f8560976c36722a79b305fa9fdab54e72e500647
experience-twrp 16238592 d5784d562e001e79dd484a0a3d5f783d1ecbdd940d2eb0839fd2e38538d7967b
experience-twrp 16209920 c6822cc9747b733812faddd199a045251ea324c3c4fbd5fbcde5ca38b18c95ce
experience-recovery-pe12.1 16392192 5d80ae6bceb7fd70f58436d5d641387772a5b404446c9f260e568c9af0de883c
stock 33554432 0d50aafaab5272b9970fcd6458a5459e03528e479905d8a179cdbec97fd92cc9
stock 16777216 90026949fc7bef8ef661888ce0513071b891c8fbcf1d91836e457ad55d501733"

# What a recovery partition holds (read only, hashed on the phone).
recovery_name() {
    local node name n want got
    node="$(part_node "$1")"
    [[ -n "$node" ]] || node="$(part_node "$1_a")"
    [[ -n "$node" ]] || { echo missing; return 0; }
    while read -r name n want; do
        got="$(phone "head -c $n $node | sha256sum" 2>/dev/null | cut -d' ' -f1 | tr -d '\r')"
        if [[ "$got" == "$want" ]]; then echo "$name"; return 0; fi
    done <<< "$RECOVERY_TABLE"
    echo unknown
}

# Copies the whole kernel partition to this PC (read only on the phone); prints the file name.
pull_kernel() {
    local node="$1" out="$2" phone_sha local_sha
    phone_cat "$node" > "$out"
    [[ "$(stat -c %s "$out")" == "$KERN_PART_BYTES" ]] || die "the copy of the kernel partition is $(stat -c %s "$out") bytes, not $KERN_PART_BYTES"
    phone_sha="$(phone "sha256sum $node" | cut -d' ' -f1 | tr -d '\r')"
    local_sha="$(sha256sum "$out" | cut -d' ' -f1)"
    [[ "$phone_sha" == "$local_sha" ]] || die "the copy of the kernel partition on this PC does not match the phone"
    printf '%s  %s\n' "$local_sha" "$(basename "$out")" > "$out.sha256"
}

kernel_kind() {
    local f="$1" n full name bytes want
    full="$(sha256sum "$f" | cut -d' ' -f1)"
    n="$(hdr_len "$f")"
    while read -r name bytes want; do
        if [[ "$name" == stock ]]; then
            [[ "$full" == "$want" ]] && { echo stock; return 0; }
        elif [[ -n "$n" && "$n" == "$bytes" && "$(head -c "$n" "$f" | sha256sum | cut -d' ' -f1)" == "$want" ]]; then
            echo "$name"; return 0
        fi
    done <<< "$KERNEL_TABLE"
    if [[ -n "$n" ]] && [[ "$(head -c "$n" "$f" | tail -c +2049 | { gzip -dc 2>/dev/null || true; } | grep -a -c -- '-altura-os' || true)" != 0 ]]; then
        echo altura-os; return 0
    fi
    echo unknown
}

cmd_facts() {
    need adb
    local st out tmp node
    st="$(adb_state)"
    [[ "$st" == device || "$st" == recovery ]] || die "no phone over adb (adb get-state: '$st')"
    out="altura-y9-facts-$UTC.txt"
    tmp="$(mktemp -d)"
    setup_root
    # A read-only report: a command that fails on this phone (missing file, no root) only leaves
    # its section empty.
    set +e +o pipefail
    {
        say "Altura OS Mobile (Y9) facts, $UTC, altura-y9-pc.sh $VERSION (read only)"
        say "adb state: $st"
        say; say "== /proc/cmdline (redacted)"
        phone "cat /proc/cmdline" 2>/dev/null | tr -d '\r' | redact_cmdline
        say; say "== uname -r"; phone "uname -r" 2>/dev/null | tr -d '\r'
        say; say "== getprop (basics)"
        for p in ro.product.device ro.product.model ro.build.product ro.build.version.release \
                 ro.build.version.sdk ro.build.display.id ro.vndk.version ro.vendor.build.version.sdk \
                 ro.boot.mode ro.bootmode ro.boot.slot_suffix ro.twrp.version; do
            say "$p=$(adb shell getprop "$p" 2>/dev/null | tr -d '\r')"
        done
        say; say "== mounts"; phone "cat /proc/mounts" 2>/dev/null | tr -d '\r'
        say; say "== df /data"; phone "df /data" 2>/dev/null | tr -d '\r'
        say; say "== /proc/partitions"; phone "cat /proc/partitions" 2>/dev/null | tr -d '\r'
        say; say "== by-name"; phone "ls -l /dev/block/by-name/ /dev/block/bootdevice/by-name/" 2>/dev/null | tr -d '\r'
        say; say "== kernel partition"
        node="$(part_node kernel)"
        [[ -n "$node" ]] || node="$(part_node kernel_a)"
        if [[ -n "$node" ]]; then
            say "node: $node, size: $(phone "blockdev --getsize64 $node" 2>/dev/null | tr -d '\r')"
            if phone_cat "$node" > "$tmp/k.img" 2>/dev/null && [[ -s "$tmp/k.img" ]]; then
                local n
                n="$(hdr_len "$tmp/k.img")"
                say "sha256 (whole): $(sha256sum "$tmp/k.img" | cut -d' ' -f1) ($(stat -c %s "$tmp/k.img") bytes)"
                if [[ -n "$n" ]]; then
                    say "boot-image length N: $n; sha256 (first N): $(head -c "$n" "$tmp/k.img" | sha256sum | cut -d' ' -f1)"
                else
                    say "no Android boot image header at offset 0 or 4096"
                fi
                say "kind: $(kernel_kind "$tmp/k.img")"
            else
                say "(not readable without root)"
            fi
        else
            say "(no partition named kernel or kernel_a)"
        fi
        say; say "== recovery images (first bytes hashed, read only)"
        say "erecovery_ramdisk: $(recovery_name erecovery_ramdisk)"
        say "recovery_ramdisk: $(recovery_name recovery_ramdisk)"
        say "recovery_vendor: $(recovery_name recovery_vendor)"
        say; say "== misc: first 32 bytes (printable only), and whether a wipe is pending"
        node="$(part_node misc)"
        if [[ -n "$node" ]]; then
            say "command: '$(phone "head -c 32 $node" 2>/dev/null | tr -cd '[:print:]')'"
            if [[ "$(phone "head -c 832 $node | tail -c 768" 2>/dev/null | tr -cd '[:print:]')" == *wipe* ]]; then
                say "!! the recovery field mentions a wipe: a pending wipe. Do not enter recovery; read INSTALL.md"
            else
                say "no wipe in the recovery field"
            fi
        else
            say "(no misc partition found)"
        fi
        say; say "== vendor init services mentioning hwcomposer"
        phone "grep -rh '^service.*hwcomposer' /vendor/etc/init/ 2>/dev/null; grep -rh -A3 '^service.*composer' /vendor/etc/init/ 2>/dev/null" | tr -d '\r' || true
        say; say "== vendor fstab files"
        phone "ls -l /vendor/etc/fstab* 2>/dev/null" | tr -d '\r' || true
        phone "for f in /vendor/etc/fstab*; do if [ -f \$f ]; then echo \"--- \$f\"; cat \$f; fi; done" 2>/dev/null | tr -d '\r'
    } > "$out"
    rm -rf "$tmp"
    set -e -o pipefail
    say "wrote $out (read only; serial-like values in the command line are redacted - check the file before sending it)"
}

# Copies the zips to the phone where TWRP can read them; prints the folder.
push_zips() {
    local dir="$1"; shift
    local dest f
    if phone "grep -q ' /external_sd ' /proc/mounts" 2>/dev/null; then
        dest=/external_sd/Download/ExperienceUpdates/altura-pc
    else
        dest=/data/altura/.pc-zips
    fi
    phone "mkdir -p $dest" >/dev/null
    for f in "$@"; do
        [[ -f "$dir/$f" ]] || die "$dir/$f is missing"
        say "copying $f to the phone..."
        adb push "$dir/$f" "$dest/$f" >/dev/null
        [[ "$(phone "sha256sum $dest/$f" | cut -d' ' -f1 | tr -d '\r')" == "$(sha256sum "$dir/$f" | cut -d' ' -f1)" ]] \
            || die "$f on the phone does not match the file on this PC"
    done
    PUSHED="$dest"
}
cleanup_pushed() {
    case "${PUSHED:-}" in
        /external_sd/Download/ExperienceUpdates/altura-pc) phone "rm -rf /external_sd/Download/ExperienceUpdates/altura-pc" >/dev/null 2>&1 || true ;;
        /data/altura/.pc-zips) phone "rm -rf /data/altura/.pc-zips" >/dev/null 2>&1 || true ;;
    esac
}

# Runs the update-binary of the pushed zip $1 in TWRP; its ui_print lines are shown here.
run_zip() {
    local z="$1" envs="${2:-}"
    phone "mkdir -p $REMOTE_TMP && unzip -p $PUSHED/$z META-INF/com/google/android/update-binary > $REMOTE_TMP/update-binary" \
        || die "cannot unpack the installer on the phone"
    local rc=0
    # OUTFD 1 goes through "| cat" on the phone: without a PTY, adbd gives the command a socket
    # as stdout, and ui_print's open of /proc/self/fd/1 fails on a socket (ENXIO); on a pipe it works.
    adb shell "{ $envs sh $REMOTE_TMP/update-binary 3 1 $PUSHED/$z; echo \"ALTURA_RC=\$?\"; } | cat" | tr -d '\r' > "$REMOTE_LOG"
    sed -n 's/^ui_print //p' "$REMOTE_LOG"
    rc="$(sed -n 's/^ALTURA_RC=//p' "$REMOTE_LOG" | tail -n 1)"
    rm -f "$REMOTE_LOG"
    [[ "$rc" == 0 ]]
}

zip_mode() {
    local dir="$1" z="$2"
    need adb
    [[ -d "$dir" ]] || die "usage: altura-y9-pc.sh <command> <dir with the zips>"
    need_twrp
    PUSHED=""
    REMOTE_LOG="$(mktemp)"
    trap cleanup_pushed EXIT
    push_zips "$dir" "$z"
    run_zip "$z" "" || die "the phone refused or failed; read the lines above"
}

cmd_install() {
    local dir="" key="" by_fastboot=0
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --ssh-key) key="${2:-}"; shift 2 ;;
            --fastboot) by_fastboot=1; shift ;;
            *) [[ -z "$dir" ]] || die "unexpected argument $1"; dir="$1"; shift ;;
        esac
    done
    [[ -d "$dir" ]] || die "usage: altura-y9-pc.sh install <dir with the zips> [--ssh-key <file.pub>] [--fastboot]"
    need adb
    [[ "$by_fastboot" == 0 ]] || need fastboot
    if [[ -n "$key" ]]; then
        [[ -f "$key" ]] || die "$key not found"
        grep -qE '^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp[0-9]+) ' "$key" || die "$key is not an OpenSSH public key"
        grep -q 'PRIVATE KEY' "$key" && die "$key is a private key; give the .pub file"
    fi
    need_twrp
    local zips=("$PRE-install.zip") f
    for f in "$dir/$PRE"-rootfs-part*.zip; do
        [[ -f "$f" ]] && zips+=("$(basename "$f")")
    done
    [[ "${#zips[@]}" -ge 2 ]] || die "no $PRE-rootfs-part*.zip in $dir"
    if [[ -f "$dir/SHA256SUMS" ]]; then
        say "checking the downloads against SHA256SUMS..."
        if ! (cd "$dir" && sha256sum -c --ignore-missing --quiet SHA256SUMS); then die "a download does not match SHA256SUMS"; fi
    fi

    # 1. the whole kernel partition to this PC first (read only on the phone)
    local node kind bk
    node="$(part_node kernel)"
    [[ -n "$node" ]] || node="$(part_node kernel_a)"
    [[ -n "$node" ]] || die "no partition named kernel on the phone; nothing written"
    [[ "$(phone "blockdev --getsize64 $node" | tr -d '\r')" == "$KERN_PART_BYTES" ]] || die "the kernel partition is not exactly $KERN_PART_BYTES bytes; nothing written"
    bk="altura-y9-pc-backup-kernel-$UTC.img"
    say "copying the whole kernel partition to this PC: $bk"
    pull_kernel "$node" "$bk"
    kind="$(kernel_kind "$bk")"
    mv "$bk" "altura-y9-pc-backup-kernel-$kind-$UTC.img"
    mv "$bk.sha256" "altura-y9-pc-backup-kernel-$kind-$UTC.img.sha256"
    bk="altura-y9-pc-backup-kernel-$kind-$UTC.img"
    sed -i "s/altura-y9-pc-backup-kernel-$UTC.img/$bk/" "$bk.sha256"
    say "PC backup verified ($kind): $bk - keep it."

    # 2. the same checks and writes as the install zip, through adb in TWRP
    PUSHED=""
    REMOTE_LOG="$(mktemp)"
    trap cleanup_pushed EXIT
    push_zips "$dir" "${zips[@]}"
    local envs="ALTURA_PC_INSTALL=1"
    [[ "$by_fastboot" == 0 ]] || envs="ALTURA_PC_INSTALL=1 ALTURA_PC_DEFER_KERNEL=1"
    run_zip "$PRE-install.zip" "$envs" || die "the install was refused or failed (read the lines above); the PC backup is $bk"

    # 3. the SSH key
    if [[ -n "$key" ]]; then
        adb push "$key" /data/altura/config/authorized_keys >/dev/null
        phone "chmod 600 /data/altura/config/authorized_keys"
        say "config/authorized_keys written."
    fi
    cleanup_pushed
    PUSHED=""

    # 4. --fastboot: the kernel with fastboot (only the kernel partition)
    if [[ "$by_fastboot" == 1 ]]; then
        local tmpk
        tmpk="$(mktemp)"
        unzip -p "$dir/$PRE-install.zip" altura/kernel.img > "$tmpk"
        [[ "$(head -c 8 "$tmpk")" == "ANDROID!" ]] || die "kernel.img in the install zip is not a boot image"
        say "restarting into fastboot mode..."
        adb reboot bootloader
        fastboot wait-for-device 2>/dev/null || sleep 10
        fastboot flash kernel "$tmpk"
        rm -f "$tmpk"
        say "kernel written with fastboot. Restart: fastboot reboot"
    fi
    say "Done. Keep $bk on this PC: fastboot flash kernel $bk restores Android."
}

cmd_logs() {
    need adb
    need_twrp
    local tmp out
    tmp="$(mktemp -d)"
    out="altura-y9-logs-$UTC.tar.gz"
    mkdir -p "$tmp/altura-y9-logs-$UTC"
    adb pull /data/altura/logs "$tmp/altura-y9-logs-$UTC/logs" >/dev/null 2>&1 || say "(no /data/altura/logs)"
    adb pull /data/altura/state "$tmp/altura-y9-logs-$UTC/state" >/dev/null 2>&1 || true
    adb pull /data/altura/manifest.json "$tmp/altura-y9-logs-$UTC/manifest.json" >/dev/null 2>&1 || true
    adb pull /sys/fs/pstore "$tmp/altura-y9-logs-$UTC/pstore" >/dev/null 2>&1 || say "(no pstore files)"
    tar -C "$tmp" -czf "$out" "altura-y9-logs-$UTC"
    rm -rf "$tmp"
    say "wrote $out"
}

main() {
    local cmd="${1:-}"
    [[ $# -gt 0 ]] && shift
    case "$cmd" in
        facts) cmd_facts ;;
        install) cmd_install "$@" ;;
        to-android) zip_mode "${1:-}" "$PRE-to-android.zip" ;;
        to-altura) zip_mode "${1:-}" "$PRE-to-altura.zip" ;;
        remove) zip_mode "${1:-}" "$PRE-remove.zip" ;;
        logs) cmd_logs ;;
        *) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
    esac
}

main "$@"

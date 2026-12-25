#!/bin/sh
# Static checks of the optional "data not encrypted" (DFE) material for the Huawei Y9 2019 (JKM).
# See docs/y9-dfe/README.md. Reads files only; writes nothing anywhere.
#
#   sh scripts/y9-dfe/check-dfe.sh            (from the repository root, or any directory)
#
# Checks:
#   1. dfe.py verify: the overlay rc has exactly the two allowed lines (one bind mount, guarded by
#      ro.hardware and the 9.1.0.373 vendor fingerprint); the overlay fstab is the stock fstab
#      minus ",fileencryption=aes-256-xts:aes-256-cts" (checked against the stock SHA-256); the
#      manifest pins match; scripts/gsi/make-erofs-system.py accepts the manifest;
#   2. there is no TWRP zip payload (no update-binary, no META-INF) under mobile/y9-dfe: the
#      conclusion of docs/y9-dfe/README.md is that no recovery zip can do this on our GSIs;
#   3. no shipped file runs mkfs, a format, a wipe, a reboot, dd, blockdev, fastboot or a mount
#      that writes, or names a block device other than in the copied stock fstab;
#   4. dfe-precheck.sh: sh -n, shellcheck (when installed), and it opens files for reading only.
set -eu

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
dfe="$root/mobile/y9-dfe"
fail=0
bad() { echo "FAIL: $1"; fail=1; }

# 1.
if ! python3 -I "$here/dfe.py" verify; then
    bad "dfe.py verify"
fi

# 2.
if find "$dfe" -name 'update-binary*' -o -name 'META-INF' -o -name '*.zip' | grep -q .; then
    bad "mobile/y9-dfe must not hold a recovery zip payload"
fi

# 3.
shipped="$dfe/dfe-precheck.sh $dfe/system-overlay/payload/system/etc/init/altura-dfe.rc"
for f in $shipped; do
    [ -f "$f" ] || { bad "missing $f"; continue; }
    if grep -v '^[[:space:]]*#' "$f" | grep -n -E '(^|[^a-z_])(mkfs|make_f2fs|mke2fs|format|wipe|reboot|dd|blockdev|fastboot|flash_image|erase|setprop|resize2fs|e2fsck|fsck)([^a-z_]|$)'; then
        bad "$f runs a forbidden command"
    fi
    if grep -v '^[[:space:]]*#' "$f" | grep -n -E '/dev/block|by-name|mmcblk|remount|-o[[:space:]]*rw|[^a-z]rw,'; then
        bad "$f names a block device or a writable mount"
    fi
    if grep -v '^[[:space:]]*#' "$f" | grep -n -E '(>|>>)[[:space:]]*[^&[:space:]]' | grep -v -E '>[[:space:]]*/dev/null|>&2'; then
        bad "$f writes to a file"
    fi
done

# 4.
sh -n "$dfe/dfe-precheck.sh" || bad "dfe-precheck.sh: sh -n"
if command -v shellcheck > /dev/null 2>&1; then
    shellcheck -s sh -S style "$dfe/dfe-precheck.sh" "$here/check-dfe.sh" || bad "shellcheck"
else
    echo "note: shellcheck not installed; skipped"
fi

if [ "$fail" -ne 0 ]; then
    echo "check-dfe: FAILED"
    exit 1
fi
echo "check-dfe: OK"

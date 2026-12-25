#!/sbin/sh
# Read-only check for an installer of a future "data not encrypted" (DFE) PixelOS 14 build for
# the Huawei Y9 2019 (JKM). See docs/y9-dfe/README.md. Not used by any zip yet.
#
# It answers one question before such an installer writes anything: is this phone's vendor the
# EMUI 9.1.0.373 vendor that mobile/y9-dfe/system-overlay was made for? The overlay replaces
# /vendor/etc/fstab.kirin710 at boot with a copy of exactly that file minus its fileencryption
# flag, so on any other vendor it must not be installed (the rc file also does nothing there).
#
# The caller mounts the vendor partition READ-ONLY first (TWRP: mount -o ro /vendor). This script
# opens files for reading only: it never mounts, writes, formats or wipes anything.
#
# Exit status: 0 = vendor matches, 1 = refuse (reason printed), 2 = usage.
# EXP_TEST_VENDOR_DIR exists only for the off-device test (tests/y9dfe/test_dfe.py).

VENDOR_DIR="${EXP_TEST_VENDOR_DIR:-/vendor}"
FSTAB_SHA256="5b22740a4b87eeb38e06b282c1c019a210f1cab51faaf0a3eabee7ca3ce7dce3"
FINGERPRINT="kirin710/kirin710/kirin710:9/PPR1.180610.011/root202112101011:user/release-keys"

say() { echo "dfe-precheck: $1"; }
refuse() { say "REFUSE: $1"; exit 1; }

if [ "$#" -ne 0 ]; then
    echo "usage: dfe-precheck.sh   (with the vendor partition mounted read-only at $VENDOR_DIR)" >&2
    exit 2
fi

fstab="$VENDOR_DIR/etc/fstab.kirin710"
prop="$VENDOR_DIR/build.prop"

[ -f "$fstab" ] || refuse "$fstab not found (vendor not mounted, or not a Kirin 710 EMUI 9.1 vendor)"
[ -f "$prop" ] || refuse "$prop not found"

if ! command -v sha256sum > /dev/null 2>&1; then
    refuse "sha256sum is missing"
fi
got="$(sha256sum "$fstab" | cut -d' ' -f1)"
[ "$got" = "$FSTAB_SHA256" ] || refuse "$fstab has SHA-256 $got, not the 9.1.0.373 one ($FSTAB_SHA256)"

fp="$(grep '^ro.vendor.build.fingerprint=' "$prop" | head -n 1 | cut -d= -f2-)"
[ "$fp" = "$FINGERPRINT" ] || refuse "vendor fingerprint is '$fp', not '$FINGERPRINT'"

say "OK: EMUI 9.1.0.373 vendor ($FINGERPRINT), fstab.kirin710 $FSTAB_SHA256"
exit 0

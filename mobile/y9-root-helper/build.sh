#!/bin/bash
# Build all root-helper binaries for aarch64 Android
# Run this on the build machine (not the phone)
set -euo pipefail

CC="${CROSS_COMPILE:-aarch64-linux-gnu-}gcc"
CFLAGS="-static -O2 -Wall -Wno-unused-result -march=armv8-a"
LDFLAGS="-static -lpthread"
SRCDIR="$(cd "$(dirname "$0")/src" && pwd)"
OUTDIR="$(cd "$(dirname "$0")" && pwd)/bin"

mkdir -p "$OUTDIR"

echo "=== Building root-helper binaries ==="
echo "Compiler: $CC"
echo "Output:   $OUTDIR"
echo ""

build() {
    local name="$1"
    local src="$SRCDIR/${name}.c"
    local out="$OUTDIR/$name"
    local extra="${2:-}"
    if [ ! -f "$src" ]; then
        echo "SKIP  $name (source not found)"
        return
    fi
    printf "BUILD %-20s" "$name"
    if $CC $CFLAGS -o "$out" "$src" $extra $LDFLAGS 2>/dev/null; then
        SIZE=$(stat -c %s "$out")
        echo "OK  ($SIZE bytes)"
    else
        echo "FAIL"
        $CC $CFLAGS -o "$out" "$src" $extra $LDFLAGS
    fi
}

build binder_uaf ""
build dirtycow "-lpthread"
build ptrace_race ""

echo ""
echo "=== Done ==="
ls -la "$OUTDIR"/
echo ""
echo "Push to phone:"
echo "  adb push $OUTDIR/ /data/local/tmp/root-helper/"
echo "  adb push $(dirname "$0")/run-all.sh /data/local/tmp/root-helper/"
echo "  adb push $(dirname "$0")/probe.sh /data/local/tmp/root-helper/"
echo "  adb push $(dirname "$0")/payload.sh /data/local/tmp/root-helper/"

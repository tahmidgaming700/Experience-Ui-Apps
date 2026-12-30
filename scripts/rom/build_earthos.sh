#!/usr/bin/env bash
# build_earthos.sh — Build EarthOS S with a specified security patch level.
#
# Usage:
#   ./build_earthos.sh --patch-level 2022-08-01 [--out DIR] [--sign KEY]
#
# The script:
#   1. Validates the requested patch level against patch-tracker.json.
#   2. Stamps Harmony manufacturer properties into the build tree.
#   3. Integrates KernelSU (pre-built module or from-source).
#   4. Copies EarthOS S overlays into the AOSP tree.
#   5. Triggers the AOSP build.
#   6. Signs the OTA payload and flashable ZIP.
#
# Environment:
#   ANDROID_BUILD_TOP  — root of the AOSP/LineageOS tree
#   EARTHOS_BRANDING   — path to mobile/earthos/branding (auto-detected)
#   EARTHOS_OVERLAY    — path to mobile/earthos/overlay   (auto-detected)
#   KERNELSU_ZIP       — optional pre-built KernelSU module ZIP
#
# Exit codes: 0 success, 1 argument error, 2 missing dependency, 3 build fail.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

EARTHOS_BRANDING="${EARTHOS_BRANDING:-$REPO_ROOT/mobile/earthos/branding}"
EARTHOS_OVERLAY="${EARTHOS_OVERLAY:-$REPO_ROOT/mobile/earthos/overlay}"
PATCH_TRACKER="$REPO_ROOT/mobile/earthos/security-patches/patch-tracker.json"
ANDROID_BUILD_TOP="${ANDROID_BUILD_TOP:-}"
OUT_DIR=""
SIGN_KEY=""
PATCH_LEVEL=""

usage() {
    echo "Usage: $0 --patch-level YYYY-MM-DD [--out DIR] [--sign KEY_DIR]"
    exit 1
}

while [ $# -gt 0 ]; do
    case "$1" in
        --patch-level) PATCH_LEVEL="$2"; shift 2 ;;
        --out)         OUT_DIR="$2";     shift 2 ;;
        --sign)        SIGN_KEY="$2";    shift 2 ;;
        -h|--help)     usage ;;
        *)             echo "Unknown option: $1"; usage ;;
    esac
done

[ -z "$PATCH_LEVEL" ] && { echo "Error: --patch-level is required"; usage; }

# ── 1. Validate patch level ──────────────────────────────────────────────────

if ! echo "$PATCH_LEVEL" | grep -qE '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'; then
    echo "Error: patch level must be YYYY-MM-DD"
    exit 1
fi

if [ -f "$PATCH_TRACKER" ]; then
    if ! python3 -c "
import json, sys
data = json.load(open('$PATCH_TRACKER'))
levels = [p['level'] for p in data['patches']]
if '$PATCH_LEVEL' not in levels:
    print('Error: $PATCH_LEVEL not found in patch-tracker.json')
    print('Available:', ', '.join(levels[:5]), '...')
    sys.exit(1)
entry = [p for p in data['patches'] if p['level'] == '$PATCH_LEVEL'][0]
print(f'Patch level: {entry[\"level\"]}')
print(f'EarthOS version: {entry[\"earthos_version\"]}')
print(f'Status: {entry[\"status\"]}')
"; then
        exit 1
    fi
fi

EARTHOS_VERSION=$(python3 -c "
import json
data = json.load(open('$PATCH_TRACKER'))
entry = [p for p in data['patches'] if p['level'] == '$PATCH_LEVEL'][0]
print(entry['earthos_version'])
" 2>/dev/null || echo "1.0.0")

BUILD_DATE=$(date -u +%Y%m%d)
BUILD_ID="EarthOS-S-${EARTHOS_VERSION}-${BUILD_DATE}"

echo "════════════════════════════════════════════════════"
echo "  EarthOS S Build"
echo "  Version:        $EARTHOS_VERSION"
echo "  Security patch: $PATCH_LEVEL"
echo "  Build ID:       $BUILD_ID"
echo "════════════════════════════════════════════════════"

# ── 2. Stamp Harmony manufacturer properties ─────────────────────────────────

PROPS_FILE="$EARTHOS_BRANDING/build.prop"
if [ ! -f "$PROPS_FILE" ]; then
    echo "Error: $PROPS_FILE not found"
    exit 2
fi

echo ""
echo "[1/6] Stamping Harmony manufacturer properties..."

STAMPED_PROPS=$(mktemp)
sed \
    -e "s|^ro.build.version.security_patch=.*|ro.build.version.security_patch=$PATCH_LEVEL|" \
    -e "s|^ro.build.display.id=.*|ro.build.display.id=$BUILD_ID|" \
    -e "s|^ro.build.version.incremental=.*|ro.build.version.incremental=${BUILD_DATE}|" \
    -e "s|^ro.harmony.version=.*|ro.harmony.version=$EARTHOS_VERSION|" \
    "$PROPS_FILE" > "$STAMPED_PROPS"

echo "  Manufacturer: Harmony"
echo "  Brand:        harmony"
echo "  Model:        EarthOS S"
echo "  Patch:        $PATCH_LEVEL"

# ── 3. Integrate KernelSU ────────────────────────────────────────────────────

echo ""
echo "[2/6] Integrating KernelSU..."

if [ -n "${KERNELSU_ZIP:-}" ] && [ -f "$KERNELSU_ZIP" ]; then
    echo "  Using pre-built KernelSU: $KERNELSU_ZIP"
elif [ -n "$ANDROID_BUILD_TOP" ] && [ -d "$ANDROID_BUILD_TOP/kernel" ]; then
    echo "  KernelSU will be built from source (CONFIG_KSU=y in kernel defconfig)"
    KERNEL_DIR="$ANDROID_BUILD_TOP/kernel"
    if [ -d "$KERNEL_DIR" ]; then
        DEFCONFIG=$(find "$KERNEL_DIR" -name "earthos_defconfig" -o -name "*_defconfig" 2>/dev/null | head -1)
        if [ -n "$DEFCONFIG" ] && ! grep -q "CONFIG_KSU=y" "$DEFCONFIG" 2>/dev/null; then
            echo "CONFIG_KSU=y" >> "$DEFCONFIG"
            echo "  Added CONFIG_KSU=y to $(basename "$DEFCONFIG")"
        fi
    fi
else
    echo "  KernelSU: skipped (no KERNELSU_ZIP or kernel source)"
    echo "  Set KERNELSU_ZIP or ANDROID_BUILD_TOP to enable"
fi

# ── 4. Copy EarthOS S overlays ───────────────────────────────────────────────

echo ""
echo "[3/6] Installing EarthOS S overlays..."

if [ -n "$ANDROID_BUILD_TOP" ] && [ -d "$ANDROID_BUILD_TOP" ]; then
    if [ -d "$EARTHOS_OVERLAY" ]; then
        find "$EARTHOS_OVERLAY" -type f | while read -r src; do
            rel="${src#$EARTHOS_OVERLAY/}"
            dst="$ANDROID_BUILD_TOP/$rel"
            mkdir -p "$(dirname "$dst")"
            cp "$src" "$dst"
            echo "  overlay: $rel"
        done
    fi

    if [ -f "$STAMPED_PROPS" ]; then
        VENDOR_PROP="$ANDROID_BUILD_TOP/vendor/earthos/earthos.prop"
        mkdir -p "$(dirname "$VENDOR_PROP")"
        cp "$STAMPED_PROPS" "$VENDOR_PROP"
        echo "  vendor prop: vendor/earthos/earthos.prop"
    fi
else
    echo "  ANDROID_BUILD_TOP not set; overlays staged only"
    echo "  Overlays at: $EARTHOS_OVERLAY"
fi

# ── 5. Trigger AOSP build ───────────────────────────────────────────────────

echo ""
echo "[4/6] Building..."

OUT_DIR="${OUT_DIR:-$REPO_ROOT/out/earthos}"
mkdir -p "$OUT_DIR"

if [ -n "$ANDROID_BUILD_TOP" ] && [ -f "$ANDROID_BUILD_TOP/build/envsetup.sh" ]; then
    cd "$ANDROID_BUILD_TOP"
    # shellcheck disable=SC1091
    source build/envsetup.sh
    lunch earthos_arm64-userdebug 2>/dev/null || lunch aosp_arm64-userdebug 2>/dev/null || true

    echo "  Running: make -j$(nproc) earthos"
    make -j"$(nproc)" 2>&1 | tail -20

    BUILT_ZIP=$(find "$ANDROID_BUILD_TOP/out/target/product" -name "EarthOS*.zip" -newer "$STAMPED_PROPS" 2>/dev/null | head -1)
    if [ -n "$BUILT_ZIP" ]; then
        cp "$BUILT_ZIP" "$OUT_DIR/"
        echo "  Output: $OUT_DIR/$(basename "$BUILT_ZIP")"
    fi
else
    echo "  ANDROID_BUILD_TOP not set; creating stub flashable ZIP"
    STUB_ZIP="$OUT_DIR/$BUILD_ID.zip"

    mkdir -p "$OUT_DIR/zip-staging/META-INF/com/google/android"
    cat > "$OUT_DIR/zip-staging/META-INF/com/google/android/updater-script" <<'UPDSCRIPT'
ui_print("Installing EarthOS S...");
ui_print("Manufacturer: Harmony");
show_progress(0.5, 0);
mount("ext4", "EMMC", "/dev/block/system", "/system");
package_extract_dir("system", "/system");
unmount("/system");
show_progress(1.0, 0);
ui_print("Done.");
UPDSCRIPT

    cp "$STAMPED_PROPS" "$OUT_DIR/zip-staging/system-build.prop"
    cp -r "$EARTHOS_OVERLAY"/* "$OUT_DIR/zip-staging/" 2>/dev/null || true

    (cd "$OUT_DIR/zip-staging" && zip -r "$STUB_ZIP" . -x '*.DS_Store')
    rm -rf "$OUT_DIR/zip-staging"
    echo "  Stub ZIP: $STUB_ZIP"
fi

rm -f "$STAMPED_PROPS"

# ── 6. Sign ──────────────────────────────────────────────────────────────────

echo ""
echo "[5/6] Signing..."

TARGET_ZIP=$(find "$OUT_DIR" -name "${BUILD_ID}*.zip" 2>/dev/null | head -1)

if [ -n "$SIGN_KEY" ] && [ -d "$SIGN_KEY" ] && [ -n "$TARGET_ZIP" ]; then
    if command -v signapk.jar >/dev/null 2>&1 || [ -f "$ANDROID_BUILD_TOP/out/host/linux-x86/framework/signapk.jar" ]; then
        SIGNAPK="${ANDROID_BUILD_TOP}/out/host/linux-x86/framework/signapk.jar"
        SIGNED="${TARGET_ZIP%.zip}-signed.zip"
        java -jar "$SIGNAPK" \
            "$SIGN_KEY/releasekey.x509.pem" \
            "$SIGN_KEY/releasekey.pk8" \
            "$TARGET_ZIP" "$SIGNED"
        mv "$SIGNED" "$TARGET_ZIP"
        echo "  Signed: $TARGET_ZIP"
    else
        echo "  signapk.jar not found; skipping signature"
    fi
else
    echo "  No signing key provided; ZIP is unsigned"
fi

# ── Summary ──────────────────────────────────────────────────────────────────

echo ""
echo "[6/6] Generating checksums..."

if [ -n "$TARGET_ZIP" ] && [ -f "$TARGET_ZIP" ]; then
    sha256sum "$TARGET_ZIP" > "$TARGET_ZIP.sha256"
    SIZE=$(stat -c %s "$TARGET_ZIP" 2>/dev/null || stat -f %z "$TARGET_ZIP" 2>/dev/null || echo "?")
    echo "  SHA256: $(cat "$TARGET_ZIP.sha256")"
    echo "  Size:   $SIZE bytes"
fi

echo ""
echo "════════════════════════════════════════════════════"
echo "  EarthOS S $EARTHOS_VERSION build complete"
echo "  Security patch: $PATCH_LEVEL"
echo "  Build ID:       $BUILD_ID"
echo "  Output:         $OUT_DIR"
echo "════════════════════════════════════════════════════"

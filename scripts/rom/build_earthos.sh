#!/usr/bin/env bash
# build_earthos.sh — Assemble an EarthOS S flashable package for a given
# security patch level.
#
# Usage:
#   build_earthos.sh --patch-level YYYY-MM-DD [--out DIR]
#
# Steps:
#   1. Validate the patch level against security-patches/patch-tracker.json.
#   2. Stamp the Harmony build.prop fragment with the chosen patch level.
#   3. Lay down overlays + branding into a staging tree.
#   4. Produce a stub flashable ZIP (+ .sha256) under --out.
#
# This is compile/validate only. It does not build AOSP, does not sign for any
# device, and nothing here is booted or device-tested (boot_tested=false).
#
# Exit: 0 ok, 1 argument error, 2 missing input, 3 assembly failure.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
EARTHOS="$REPO_ROOT/mobile/earthos"
BRANDING="$EARTHOS/branding"
OVERLAY="$EARTHOS/overlay"
TRACKER="$EARTHOS/security-patches/patch-tracker.json"

PATCH_LEVEL=""
OUT_DIR=""

usage() {
    echo "Usage: $0 --patch-level YYYY-MM-DD [--out DIR]" >&2
    exit 1
}

while [ $# -gt 0 ]; do
    case "$1" in
        --patch-level) PATCH_LEVEL="${2:-}"; shift 2 ;;
        --out)         OUT_DIR="${2:-}";     shift 2 ;;
        -h|--help)     usage ;;
        *) echo "Unknown argument: $1" >&2; usage ;;
    esac
done

[ -n "$PATCH_LEVEL" ] || { echo "error: --patch-level is required" >&2; usage; }
OUT_DIR="${OUT_DIR:-$REPO_ROOT/out}"

# Normalise YYYY-MM-DD to the month key YYYY-MM-01 used by the tracker.
if ! echo "$PATCH_LEVEL" | grep -qE '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'; then
    echo "error: patch level must be YYYY-MM-DD, got: $PATCH_LEVEL" >&2
    exit 1
fi
MONTH_KEY="${PATCH_LEVEL%-*}-01"

[ -f "$TRACKER" ] || { echo "error: tracker missing: $TRACKER" >&2; exit 2; }
[ -d "$BRANDING" ] || { echo "error: branding missing: $BRANDING" >&2; exit 2; }

# Validate + look up the EarthOS version for this level.
VERSION="$(python3 - "$TRACKER" "$MONTH_KEY" <<'PY'
import json, sys
tracker, key = sys.argv[1], sys.argv[2]
data = json.load(open(tracker))
match = [p for p in data["patches"] if p["level"] == key]
if not match:
    sys.stderr.write(f"error: patch level {key} not in tracker\n")
    sys.exit(2)
print(match[0]["earthos_version"])
PY
)"

BUILD_ID="EarthOS-S-${VERSION}-${MONTH_KEY}"
echo "EarthOS S ${VERSION}  patch=${MONTH_KEY}  build_id=${BUILD_ID}"

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/system" "$STAGE/META-INF/com/google/android"

# 1. Branding: copy build.prop and stamp the chosen patch level into it.
sed "s/^ro\.build\.version\.security_patch=.*/ro.build.version.security_patch=${MONTH_KEY}/" \
    "$BRANDING/build.prop" > "$STAGE/system/build.prop.earthos"
cp "$BRANDING/harmony_config.json" "$STAGE/system/"

# 2. Overlays.
if [ -d "$OVERLAY" ]; then
    cp -r "$OVERLAY" "$STAGE/system/overlay"
fi

# 3. Minimal updater-script marker so the package is recognisable.
cat > "$STAGE/META-INF/com/google/android/updater-script" <<EOF
ui_print("EarthOS S ${VERSION}");
ui_print("Harmony — Android 13 — security patch ${MONTH_KEY}");
ui_print("Compile-only build. Not device-tested.");
EOF

mkdir -p "$OUT_DIR"
ZIP="$OUT_DIR/${BUILD_ID}.zip"
rm -f "$ZIP"
( cd "$STAGE" && zip -qr "$ZIP" . ) || { echo "error: zip failed" >&2; exit 3; }
sha256sum "$ZIP" | awk '{print $1}' > "${ZIP}.sha256"

echo "Wrote: $ZIP"
echo "       ${ZIP}.sha256 ($(cat "${ZIP}.sha256"))"

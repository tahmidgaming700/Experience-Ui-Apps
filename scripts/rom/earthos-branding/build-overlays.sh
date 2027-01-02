#!/usr/bin/env bash
# Build the three EarthOS static RRO branding overlays as signed APKs.
#
#   build-overlays.sh --build-tools DIR --android-jar JAR --key testkey.pk8 \
#                     --cert testkey.x509.pem --out DIR [--version-name 1.2] [--version-code 12]
#
#  * treble-overlay-earthos-framework.apk      (com.experience.overlay.framework -> android)
#      the EarthOS palette over the Android 13 monet-fallback/device-default accent colours, plus
#      the EarthOS spark default_wallpaper drawable. The default wallpaper ships INSIDE this APK
#      (res/drawable-nodpi/default_wallpaper.png, rendered here by make-earthos-wallpaper.py):
#      a static RRO can only deliver resources packed in its own APK, and overlaying framework-res's
#      default_wallpaper resource is what the framework's built-in default actually resolves.
#  * treble-overlay-earthos-settingsprovider.apk (com.experience.overlay.settingsprovider ->
#      com.android.providers.settings): def_device_name = "EarthOS One".
#  * treble-overlay-earthos-systemui.apk        (com.experience.overlay.systemui ->
#      com.android.systemui): the EarthOS quick-settings restyle (big rounded 2-column toggles)
#      — config-level only, every overlaid name verified against A13 SystemUI (EarthOS 1.2).
#
# Resources-only APKs (android:hasCode="false"), aapt2 compile + link against the SDK android.jar,
# zipaligned and signed with the same AOSP test key the EarthOS app APKs use (read-only /system
# content; the whole image shares that cert). minSdk/targetSdk 33 = the Android 13 base.
# boot_tested=false: a malformed static RRO on the framework can bootloop; this script only
# validates structure (aapt2 badging + the <overlay> line), it cannot boot-test.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OVERLAYS=(treble-overlay-earthos-framework treble-overlay-earthos-settingsprovider
          treble-overlay-earthos-systemui)
SDK=33
VERSION_NAME=1.2
VERSION_CODE=12

usage() { sed -n '2,20p' "${BASH_SOURCE[0]}"; exit 1; }

BT='' JAR='' KEY='' CERT='' OUT=''
while [[ $# -gt 0 ]]; do
  case "$1" in
    --build-tools) BT="$2"; shift 2 ;;
    --android-jar) JAR="$2"; shift 2 ;;
    --key) KEY="$2"; shift 2 ;;
    --cert) CERT="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --version-name) VERSION_NAME="$2"; shift 2 ;;
    --version-code) VERSION_CODE="$2"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; usage ;;
  esac
done
[[ -n "$BT" && -n "$JAR" && -n "$KEY" && -n "$CERT" && -n "$OUT" ]] || usage
for t in aapt2 zipalign apksigner; do
  [[ -x "$BT/$t" ]] || { echo "::error::$BT/$t not found"; exit 1; }
done
[[ -f "$JAR" && -f "$KEY" && -f "$CERT" ]] || { echo "::error::android.jar/key/cert missing"; exit 1; }
mkdir -p "$OUT"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

for name in "${OVERLAYS[@]}"; do
  src="$HERE/overlays/$name"
  [[ -f "$src/AndroidManifest.xml" ]] || { echo "::error::no overlay source $src"; exit 1; }
  work="$WORK/$name"
  mkdir -p "$work"
  cp -R "$src/res" "$work/res"
  if [[ "$name" == treble-overlay-earthos-framework ]]; then
    # Render the EarthOS spark default wallpaper INTO the overlay (framework default_wallpaper).
    mkdir -p "$work/res/drawable-nodpi"
    python3 -I "$HERE/make-earthos-wallpaper.py" --default-out "$work/res/drawable-nodpi/default_wallpaper.png" \
      --width 1080 --height 2340
  fi
  "$BT/aapt2" compile --dir "$work/res" -o "$work/res.zip"
  "$BT/aapt2" link -o "$work/unsigned.apk" --manifest "$src/AndroidManifest.xml" -I "$JAR" \
    --min-sdk-version "$SDK" --target-sdk-version "$SDK" \
    --version-code "$VERSION_CODE" --version-name "$VERSION_NAME" "$work/res.zip"
  # The APK really is a static overlay on the intended target (resources-only, no code).
  "$BT/aapt2" dump xmltree --file AndroidManifest.xml "$work/unsigned.apk" > "$work/manifest.txt"
  grep -q "E: overlay" "$work/manifest.txt" || { echo "::error::$name: no <overlay> element"; exit 1; }
  grep -q "isStatic.*=true" "$work/manifest.txt" || { echo "::error::$name: overlay is not static"; exit 1; }
  grep -q "targetPackage" "$work/manifest.txt" || { echo "::error::$name: no targetPackage"; exit 1; }
  "$BT/zipalign" -p -f 4 "$work/unsigned.apk" "$work/aligned.apk"
  "$BT/apksigner" sign --v4-signing-enabled false --key "$KEY" --cert "$CERT" \
    --out "$OUT/$name.apk" "$work/aligned.apk"
  "$BT/apksigner" verify --print-certs "$OUT/$name.apk" | sed -n 's/.*SHA-256 digest: /cert /p' | head -1
  echo "built $OUT/$name.apk"
done

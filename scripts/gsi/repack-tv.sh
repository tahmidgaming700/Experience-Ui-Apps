#!/usr/bin/env bash
#
# Experience UI for Android TV on the prebuilt LineageOS 18.1 TV GSI (arm32 binder64,
# a64_bgN): sign the 9 TV apps with the Experience TV key, build overlays, repack,
# verify, package.
#
#   scripts/gsi/repack-tv.sh <base-image.img[.xz]> [out-dir]
#
# Environment:
#   ANDROID_HOME                    Android SDK (build-tools 35, platforms;android-30)
#   EXPERIENCE_BUILD_ID             UTC YYYYMMDDHHMM (default: now)
#   EXPERIENCE_CHANNEL              ro.experience.release.channel (default: stable)
#   EXPERIENCE_BASE_LABEL           description of the base for ro.experience.base
#   EXPERIENCE_BASE_SHA256          expected SHA-256 of the base file (checked before use)
#   EXPERIENCE_TV_APP_KEY_PK8_B64   base64 PKCS#8 DER private key  } stable signing key
#   EXPERIENCE_TV_APP_CERT_B64      base64 X.509 PEM certificate   } (repository secrets)
#                                   Without them a key is generated for this build only.
#   EXPERIENCE_TV_UNSIGNED_DIR      take <Module>.apk from here instead of the Gradle outputs
#   EXPERIENCE_SKIP_GRADLE=1        use already built release APKs
#
# The TV base is signed with a private platform key, so unlike repack.sh this never uses
# (or downloads) the AOSP platform key: the apps are installed as non-platform system
# apps, see repack-tv-gsi.py.
#
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
BASE="${1:?usage: repack-tv.sh <base-image> [out-dir]}"
OUT="${2:-$REPO/out/gsi-tv}"
: "${ANDROID_HOME:?set ANDROID_HOME}"
: "${EXPERIENCE_BUILD_ID:=$(date -u +%Y%m%d%H%M)}"
: "${EXPERIENCE_CHANNEL:=stable}"
OTA_URL="https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/experience-ui-11-tv.json"
NAME="ExperienceUI-1.0.1-tv-a64_bgN"
BT="$ANDROID_HOME/build-tools/35.0.0"
[[ -x "$BT/apksigner" ]] || BT="$(find "$ANDROID_HOME/build-tools" -mindepth 1 -maxdepth 1 -type d | sort -V | tail -1)"
JAR="$ANDROID_HOME/platforms/android-30/android.jar"
[[ -f "$JAR" ]] || { echo "need platforms;android-30" >&2; exit 1; }
log() { printf '\033[1;34m[gsi-tv]\033[0m %s\n' "$*" >&2; }

# Gradle module -> APK name (must match scripts/gsi/tvlib.py TV_MODULES)
declare -A MODULES=(
    [tvlauncher]=ExperienceTvLauncher [settings]=ExperienceSettings [files]=ExperienceFiles
    [gallery]=ExperienceGallery [notes]=ExperienceNotes [clock]=ExperienceClock
    [calculator]=ExperienceCalculator [converter]=ExperienceConverter [calendar]=ExperienceCalendar
)

mkdir -p "$OUT"
KEYS="$OUT/keys"
mkdir -p "$KEYS"
chmod 700 "$KEYS"

# --- signing key ------------------------------------------------------------------------
if [[ -n "${EXPERIENCE_TV_APP_KEY_PK8_B64:-}" && -n "${EXPERIENCE_TV_APP_CERT_B64:-}" ]]; then
    ( umask 077; printf '%s' "$EXPERIENCE_TV_APP_KEY_PK8_B64" | base64 -d > "$KEYS/tvapp.pk8" )
    printf '%s' "$EXPERIENCE_TV_APP_CERT_B64" | base64 -d > "$KEYS/tvapp.x509.pem"
    echo stable > "$KEYS/source"
    log "TV app key: stable key from EXPERIENCE_TV_APP_KEY_PK8_B64 / EXPERIENCE_TV_APP_CERT_B64"
elif [[ ! -f "$KEYS/tvapp.pk8" ]]; then
    ( umask 077
      openssl req -x509 -newkey rsa:4096 -nodes -days 10000 -sha256 -subj "/CN=Experience UI TV apps" \
          -keyout "$KEYS/tvapp.key.pem" -out "$KEYS/tvapp.x509.pem" 2>/dev/null
      openssl pkcs8 -topk8 -inform PEM -outform DER -nocrypt -in "$KEYS/tvapp.key.pem" -out "$KEYS/tvapp.pk8"
      rm -f "$KEYS/tvapp.key.pem" )
    echo per-run > "$KEYS/source"
    log "TV app key: generated for this build (no repository secret set)"
else
    log "TV app key: reusing $KEYS/tvapp.pk8 ($(cat "$KEYS/source" 2>/dev/null || echo per-run))"
fi
KEY_SOURCE="$(cat "$KEYS/source" 2>/dev/null || echo per-run)"
openssl x509 -in "$KEYS/tvapp.x509.pem" -noout >/dev/null || { echo "invalid TV app certificate" >&2; exit 1; }
fp="$(openssl x509 -in "$KEYS/tvapp.x509.pem" -noout -fingerprint -sha256 | cut -d= -f2 | tr -d : | tr A-F a-f)"
[[ "$fp" != c8a2e9bccf597c2fb6dc66bee293fc13f2fc47ec77bc6b2b0d52c11f51192ab8 ]] \
    || { echo "refusing the AOSP test platform key for the TV build" >&2; exit 1; }
log "TV app certificate SHA-256 $fp"

# --- apps -----------------------------------------------------------------------------
SUITE="$REPO/apps/experience-suite"
if [[ -z "${EXPERIENCE_TV_UNSIGNED_DIR:-}" && "${EXPERIENCE_SKIP_GRADLE:-0}" != 1 ]]; then
    log "gradle assembleRelease (TV modules)"
    tasks=(); for m in "${!MODULES[@]}"; do tasks+=(":$m:assembleRelease"); done
    ( cd "$SUITE" && ./gradlew --no-daemon --console=plain "${tasks[@]}" )
fi
rm -rf "$OUT/apks"; mkdir -p "$OUT/apks"
for m in "${!MODULES[@]}"; do
    mod="${MODULES[$m]}"
    if [[ -n "${EXPERIENCE_TV_UNSIGNED_DIR:-}" ]]; then
        src="$EXPERIENCE_TV_UNSIGNED_DIR/$mod.apk"
    else
        src="$SUITE/$m/build/outputs/apk/release/$m-release-unsigned.apk"
        [[ -f "$src" ]] || src="$SUITE/$m/build/outputs/apk/release/$m-release.apk"
    fi
    [[ -f "$src" ]] || { echo "missing release APK for :$m ($src)" >&2; exit 1; }
    "$BT/zipalign" -p -f 4 "$src" "$OUT/apks/$mod.aligned.apk"
    "$BT/apksigner" sign --v4-signing-enabled false --key "$KEYS/tvapp.pk8" --cert "$KEYS/tvapp.x509.pem" \
        --out "$OUT/apks/$mod.apk" "$OUT/apks/$mod.aligned.apk"
    rm "$OUT/apks/$mod.aligned.apk"
    "$BT/zipalign" -c -p 4 "$OUT/apks/$mod.apk" >/dev/null || { echo "$mod.apk lost its alignment" >&2; exit 1; }
done
log "signed $(find "$OUT/apks" -name '*.apk' | wc -l) apps with the TV app key"

# --- overlays (framework + accents are installed; the dialer/SMS defaults are dropped) ---
log "overlays"
rm -rf "$OUT/overlays"
python3 -I "$REPO/scripts/gsi/build-overlays.py" --out "$OUT/overlays" --android-jar "$JAR" \
    --aapt2 "$BT/aapt2" --apksigner "$BT/apksigner" --zipalign "$BT/zipalign" \
    --key "$KEYS/tvapp.pk8" --cert "$KEYS/tvapp.x509.pem" \
    --drop config_defaultDialer --drop config_defaultSms >/dev/null

# --- repack ---------------------------------------------------------------------------
log "repack"
rm -rf "$OUT/image"
sha_args=(); [[ -n "${EXPERIENCE_BASE_SHA256:-}" ]] && sha_args=(--base-sha256 "$EXPERIENCE_BASE_SHA256")
python3 -I "$REPO/scripts/gsi/repack-tv-gsi.py" --base "$BASE" "${sha_args[@]}" --apks "$OUT/apks" \
    --overlays "$OUT/overlays" --app-cert "$KEYS/tvapp.x509.pem" --key-source "$KEY_SOURCE" \
    --apksigner "$BT/apksigner" --aapt2 "$BT/aapt2" --out "$OUT/image" \
    --build-id "$EXPERIENCE_BUILD_ID" --channel "$EXPERIENCE_CHANNEL" --base-label "${EXPERIENCE_BASE_LABEL:-}" --ota-manifest-url "$OTA_URL"

# --- verify ---------------------------------------------------------------------------
log "verify"
python3 -I "$REPO/scripts/rom/verify-tv-system-image.py" "$OUT/image/system.img" \
    --expect-build-number "EXP1.0.1.$EXPERIENCE_BUILD_ID.userdebug" --expect-channel "$EXPERIENCE_CHANNEL" \
    --expect-ota-manifest "$OTA_URL" --expect-app-cert "$fp" --aapt2 "$BT/aapt2" \
    --report "$OUT/image/verification.json"

# --- package --------------------------------------------------------------------------
log "package"
# Stable file names (no build id): the release download URLs stay permanent.
rel="$OUT/release"; rm -rf "$rel"; mkdir -p "$rel"
img_sha="$(sha256sum "$OUT/image/system.img" | cut -d' ' -f1)"
echo "$img_sha  $NAME.img" > "$rel/$NAME.img.sha256"
xz -T0 -6 -c "$OUT/image/system.img" > "$rel/$NAME.img.xz"
xz -t "$rel/$NAME.img.xz"
cp "$OUT/image/repack-manifest.json" "$OUT/image/verification.json" \
   "$OUT/image/privapp-permissions-experience-tv.xml" "$rel/"
( cd "$rel" && sha256sum ./*.img.xz ./*.json ./*.xml | sed 's# \./# #' > SHA256SUMS )
log "done: $rel"
ls -la "$rel" >&2

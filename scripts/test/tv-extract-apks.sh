#!/usr/bin/env bash
#
# Copy the 9 Experience TV APKs out of an Experience UI TV system image, so the runtime
# test installs exactly the APK files the image ships (signed with the TV app key).
#
#   tv-extract-apks.sh <ExperienceUI-*-tv-*.img.xz | system.img> <out dir>
#
# Needs xz and debugfs (e2fsprogs); simg2img (android-sdk-libsparse-utils) only if the
# image is an Android sparse image. Reads the image, never executes anything from it.
set -euo pipefail
IMG=${1:?usage: tv-extract-apks.sh <image.img[.xz]> <out dir>}
OUT=${2:?usage: tv-extract-apks.sh <image.img[.xz]> <out dir>}
mkdir -p "$OUT"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/tv-extract.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

# Install locations (scripts/gsi/tvlib.py PRIV_APPS / APPS).
PRIV=(ExperienceTvLauncher ExperienceSettings)
APPS=(ExperienceFiles ExperienceGallery ExperienceNotes ExperienceClock ExperienceCalculator
      ExperienceConverter ExperienceCalendar)

raw="$IMG"
if [[ "$IMG" == *.xz ]]; then
    echo "decompressing $(basename "$IMG")" >&2
    xz -dc "$IMG" > "$WORK/system.img"
    raw="$WORK/system.img"
fi
# Android sparse image magic: 3a ff 26 ed
if [[ "$(head -c4 "$raw" | od -An -tx1 | tr -d ' \n')" == "3aff26ed" ]]; then
    command -v simg2img >/dev/null || { echo "sparse image: install simg2img (android-sdk-libsparse-utils)" >&2; exit 1; }
    simg2img "$raw" "$WORK/system.raw.img"
    [[ "$raw" == "$WORK/system.img" ]] && rm -f "$WORK/system.img"
    raw="$WORK/system.raw.img"
fi

missing=0
take() { # <dir in image> <name>
    local src="$1/$2/$2.apk"
    debugfs -R "dump -p $src $OUT/$2.apk" "$raw" >/dev/null 2>&1 || true
    if [[ -s "$OUT/$2.apk" ]] && unzip -tq "$OUT/$2.apk" >/dev/null 2>&1; then
        echo "  $src -> $OUT/$2.apk ($(stat -c %s "$OUT/$2.apk") bytes)" >&2
    else
        rm -f "$OUT/$2.apk"; echo "  missing or unreadable in image: $src" >&2; missing=1
    fi
}
for a in "${PRIV[@]}"; do take /system/priv-app "$a"; done
for a in "${APPS[@]}"; do take /system/app "$a"; done
exit $missing

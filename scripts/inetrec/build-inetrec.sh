#!/usr/bin/env bash
#
# Build Internet Recovery for the Huawei Y9 2019 (JKM-LX2): ExperienceTWRP + patches 0003/0004 +
# network tools + engine + theme, packed for the erecovery_ramdisk partition (32 MiB).
# Used by .github/workflows/jkm-lx2-internet-recovery.yml; every stage can be run by hand.
#
#   build-inetrec.sh tools   <tools-out>          static arm64 tools (Alpine 3.20 arm64 container)
#   build-inetrec.sh prepare <work>               after "build-jkm.sh prepare": patches 0003, 0004 + version tag
#   build-inetrec.sh package <work> <tools> <out> theme, pack, check, write release assets into <out>
#
# The TWRP source stages are scripts/twrp/build-jkm.sh stock|sync|prepare and
# scripts/twrp/container-build.sh, exactly as for the twrp-jkm-lx2 release.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
stage=${1:?stage}
log(){ printf '\033[1;35m[inetrec]\033[0m %s\n' "$*" >&2; }
NAME=InternetRecovery-jkm-lx2
PATCH="$REPO/twrp/inetrec/patches/0003-gui-exportvar-importvar.patch"
MARK='#define INETREC_VAR_DIR "/tmp/inetrec/vars"'
PATCH4="$REPO/twrp/inetrec/patches/0004-gui-runapp.patch"
MARK4='#define INETREC_APP_LOG "/tmp/inetrec/app.log"'
DEVICE_VERSION=Experience-InternetRecovery

case "$stage" in
tools)
  OUTT=${2:?tools out dir}; mkdir -p "$OUTT"; OUTT="$(cd "$OUTT" && pwd)"
  if [[ "$(uname -m)" == aarch64 && -f /etc/alpine-release ]]; then
    sh "$REPO/scripts/inetrec/build-tools.sh" "$OUTT"
  else
    # native on an arm64 host (CI: ubuntu-24.04-arm), qemu-user elsewhere
    docker run --rm --platform linux/arm64 -v "$REPO:/repo:ro" -v "$OUTT:/out" alpine:3.20 \
      sh /repo/scripts/inetrec/build-tools.sh /out
  fi
  ls -la "$OUTT" >&2
  ;;

prepare)
  W=${2:?work dir}; SRC="$W/src"
  [[ -d "$SRC/device/huawei/jkm" ]] || { log "run scripts/twrp/build-jkm.sh prepare first"; exit 1; }
  if git -C "$SRC/bootable/recovery" apply --check "$PATCH" 2>/dev/null; then
    git -C "$SRC/bootable/recovery" apply "$PATCH"
    log "applied patch 0003 (exportvar/importvar)"
  elif grep -qF "$MARK" "$SRC/bootable/recovery/gui/action.cpp"; then
    log "patch 0003 already applied"
  else
    log "patch 0003 does not apply to bootable/recovery"; exit 1
  fi
  grep -qF "$MARK" "$SRC/bootable/recovery/gui/action.cpp"
  grep -q 'ADD_ACTION(exportvar)' "$SRC/bootable/recovery/gui/action.cpp"
  if git -C "$SRC/bootable/recovery" apply --check "$PATCH4" 2>/dev/null; then
    git -C "$SRC/bootable/recovery" apply "$PATCH4"
    log "applied patch 0004 (runapp)"
  elif grep -qF "$MARK4" "$SRC/bootable/recovery/gui/action.cpp"; then
    log "patch 0004 already applied"
  else
    log "patch 0004 does not apply to bootable/recovery"; exit 1
  fi
  grep -qF "$MARK4" "$SRC/bootable/recovery/gui/action.cpp"
  grep -q 'ADD_ACTION(runapp)' "$SRC/bootable/recovery/gui/action.cpp"
  grep -q 'gui_inetrec_input_reset' "$SRC/bootable/recovery/gui/gui.cpp"
  # the TWRP version line shows which image is running (Experience-unofficial in the plain build)
  sed -i "s/^TW_DEVICE_VERSION := .*/TW_DEVICE_VERSION := $DEVICE_VERSION/" "$SRC/device/huawei/jkm/BoardConfig.mk"
  grep -qx "TW_DEVICE_VERSION := $DEVICE_VERSION" "$SRC/device/huawei/jkm/BoardConfig.mk"
  ;;

package)
  W=${2:?work dir}; TOOLS=${3:?tools dir}; OUT=${4:?out dir}
  mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"; TOOLS="$(cd "$TOOLS" && pwd)"
  SRC="$W/src"; STOCK="$W/stock"
  RAW="$SRC/out/target/product/jkm/recovery.img"
  SKIN="$W/ExperienceTWRP-inetrec-base.img"
  IMG="$OUT/$NAME.img"
  sha="${GITHUB_SHA:-$(git -C "$REPO" rev-parse HEAD)}"
  FONT="${EXPERIENCE_FONT:-$(fc-match -f '%{file}' 'Inter:weight=600' 2>/dev/null || true)}"
  [[ -f "$FONT" ]] || FONT=/usr/share/fonts/opentype/inter/Inter-SemiBold.otf
  log "check the plain TWRP build"
  python3 -I "$REPO/scripts/twrp/jkm_stock.py" check "$RAW" "$STOCK/stock.json" --report "$W/check-raw.json"
  log "Experience theme"
  python3 -I "$REPO/scripts/twrp/reskin_ramdisk.py" "$RAW" "$SKIN" "$FONT"
  log "add Internet Recovery"
  epoch=$(git -C "$REPO" log -1 --format=%ct "$sha" 2>/dev/null || date +%s)
  python3 -I "$REPO/scripts/inetrec/pack_inetrec.py" pack "$SKIN" "$IMG" --tools "$TOOLS" \
    --version "Internet Recovery for JKM-LX2 (unofficial, untested), Experience-Ui-Apps ${sha:0:12}" \
    --build-epoch "$epoch" --report "$OUT/$NAME-pack.json"
  log "checks"
  python3 -I "$REPO/scripts/inetrec/pack_inetrec.py" check "$IMG" --tools "$TOOLS" --default-logo
  python3 -I "$REPO/scripts/twrp/jkm_stock.py" check "$IMG" "$STOCK/stock.json" --require-skin \
    --partition erecovery_ramdisk --report "$OUT/$NAME-checks.json"
  python3 -I "$REPO/scripts/twrp/twres_validate.py" "$IMG" --base "$SKIN" --report "$OUT/$NAME-theme.json"
  cp "$REPO/docs/releases/jkm-lx2-internet-recovery.md" "$OUT/$NAME-README.md"
  cp "$TOOLS/tools.json" "$OUT/$NAME-tools.json"
  LIC="$REPO/twrp/device/huawei/jkm/recovery/root/licenses"
  { cat "$LIC/NOTICE.txt"
    printf '\n'; cat "$TOOLS/licenses/README.txt"
    for f in "$LIC/GPL-3.0.txt" "$LIC/GPL-2.0.txt" "$LIC/LGPL-2.1.txt" "$LIC/Apache-2.0.txt" \
             "$REPO/twrp/inetrec/ramdisk/inetrec/licenses/MPL-2.0.txt" \
             "$REPO/twrp/inetrec/ramdisk/inetrec/licenses/Inter-OFL-1.1.txt" "$TOOLS/licenses/curl-COPYING.txt" \
             "$TOOLS/licenses/jq-COPYING.txt" "$TOOLS/licenses/wpa_supplicant-COPYING.txt"; do
      printf '\n\n==============================================================================\n'
      printf '%s\n==============================================================================\n\n' "$(basename "$f" .txt)"
      cat "$f"
    done; } > "$OUT/$NAME-LICENSES.txt"
  cp "$W/pinned-manifest.xml" "$OUT/$NAME-manifest.xml"
  ( cd "$REPO" && git archive --format=tar.gz --prefix=experience-ui-apps/ "$sha" \
      twrp/device/huawei/jkm twrp/inetrec scripts/inetrec scripts/twrp ) > "$OUT/$NAME-sources.tar.gz"
  ( cd "$OUT" && sha256sum "$NAME.img" "$NAME-README.md" "$NAME-LICENSES.txt" "$NAME-manifest.xml" \
      "$NAME-sources.tar.gz" "$NAME-tools.json" "$NAME-pack.json" "$NAME-checks.json" "$NAME-theme.json" > SHA256SUMS )
  ls -la "$OUT" >&2
  ;;
*) echo "unknown stage $stage" >&2; exit 2 ;;
esac

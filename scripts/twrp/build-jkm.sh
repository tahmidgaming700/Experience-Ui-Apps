#!/usr/bin/env bash
#
# Build ExperienceTWRP for the Huawei Y9 2019 (JKM-LX1/LX2/LX3) from source.
# Used by .github/workflows/twrp-jkm-lx2.yml; every stage can also be run by hand.
#
#   build-jkm.sh stock   <work>   fetch + verify stock firmware pieces (ranged, sha256-pinned)
#   build-jkm.sh sync    <work>   repo init/sync the minimal TWRP manifest (twrp-11, shallow)
#   build-jkm.sh prepare <work>   add device/huawei/jkm, libc_secshared.so, f2fs-tools + recovery patches
#   build-jkm.sh build   <work>   lunch twrp_jkm-eng && mka recoveryimage (needs AOSP 11 host deps)
#   build-jkm.sh package <work> <out>   reskin, check, write release assets into <out>
#
# <work> layout: stock/ (firmware pieces), src/ (TWRP source tree).
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
stage=${1:?stage}; W=${2:?work dir}; mkdir -p "$W"; W="$(cd "$W" && pwd)"
SRC="$W/src"; STOCK="$W/stock"
MANIFEST_URL=https://github.com/minimal-manifest-twrp/platform_manifest_twrp_aosp.git
MANIFEST_BRANCH=twrp-11
log(){ printf '\033[1;34m[jkm]\033[0m %s\n' "$*" >&2; }

retry() { local n=1; until "$@"; do (( n >= 4 )) && return 1; log "retry $n: $*"; sleep $(( n * 30 )); n=$(( n + 1 )); done; }

case "$stage" in
stock)
  python3 -I "$REPO/scripts/twrp/jkm_stock.py" fetch "$STOCK"
  ;;

sync)
  mkdir -p "$SRC"; cd "$SRC"
  command -v repo >/dev/null || { log "repo tool missing"; exit 1; }
  git config --global user.name >/dev/null || git config --global user.name "Experience CI"
  git config --global user.email >/dev/null || git config --global user.email "ci@users.noreply.github.com"
  git config --global color.ui false
  retry repo init --depth=1 -u "$MANIFEST_URL" -b "$MANIFEST_BRANCH" --no-clone-bundle
  retry repo sync -c -j8 --no-tags --no-clone-bundle --force-sync --optimized-fetch --prune --fail-fast
  git -C .repo/manifests rev-parse HEAD > "$W/manifest-commit.txt"
  repo manifest -r -o "$W/pinned-manifest.xml"
  log "manifest $MANIFEST_BRANCH at $(cat "$W/manifest-commit.txt"); $(grep -c '<project ' "$W/pinned-manifest.xml") projects pinned"
  du -sh "$SRC" 2>/dev/null | tail -1 >&2 || true
  ;;

prepare)
  cd "$SRC"
  rm -rf device/huawei/jkm && mkdir -p device/huawei
  cp -a "$REPO/twrp/device/huawei/jkm" device/huawei/jkm
  install -D -m 0644 "$STOCK/libc_secshared.so" device/huawei/jkm/recovery/root/vendor/lib64/libc_secshared.so
  if git -C external/f2fs-tools apply --check "$SRC/device/huawei/jkm/patches/0001-f2fs-tools-remove-CP_NAT_BITS_FLAG.patch" 2>/dev/null; then
    git -C external/f2fs-tools apply "$SRC/device/huawei/jkm/patches/0001-f2fs-tools-remove-CP_NAT_BITS_FLAG.patch"
    log "applied f2fs-tools CP_NAT_BITS patch"
  elif grep -q "Iceows patch" external/f2fs-tools/mkfs/f2fs_format.c; then
    log "f2fs-tools patch already applied"
  else
    log "f2fs-tools patch does not apply"; exit 1
  fi
  grep -q "Iceows patch" external/f2fs-tools/mkfs/f2fs_format.c
  # TWRP: refuse "wipe data but keep internal storage" on FBE (no decryption in this build)
  P2="$SRC/device/huawei/jkm/patches/0002-recovery-refuse-data-wipe-on-undecryptable-FBE.patch"
  MARK="ExperienceTWRP (unofficial, device/huawei/jkm)"
  if git -C bootable/recovery apply --check "$P2" 2>/dev/null; then
    git -C bootable/recovery apply "$P2"
    log "applied recovery FBE wipe-guard patch"
  elif grep -qF "$MARK" bootable/recovery/partition.cpp; then
    log "recovery FBE wipe-guard patch already applied"
  else
    log "recovery FBE wipe-guard patch does not apply"; exit 1
  fi
  grep -qF "$MARK" bootable/recovery/partition.cpp
  # Harmony signed-package lockdown (STRUCTURE-ONLY, boot_tested=false). Vendor the host-tested
  # verifier into bootable/recovery and try to apply the install-gate patch. This is best-effort:
  # if the context does not match the pinned twrp-11 tree, warn and continue WITHOUT the lockdown
  # compiled in rather than fail the build or fake success. See device/huawei/jkm/harmony/README.md.
  install -D -m 0644 "$SRC/device/huawei/jkm/harmony/verify.c" bootable/recovery/harmony/verify.c
  install -D -m 0644 "$SRC/device/huawei/jkm/harmony/verify.h" bootable/recovery/harmony/verify.h
  install -D -m 0644 "$SRC/device/huawei/jkm/harmony/sha256.c" bootable/recovery/harmony/sha256.c
  install -D -m 0644 "$SRC/device/huawei/jkm/harmony/sha256.h" bootable/recovery/harmony/sha256.h
  P3="$SRC/device/huawei/jkm/patches/0003-harmony-signed-lockdown.patch"
  if git -C bootable/recovery apply --check "$P3" 2>/dev/null; then
    git -C bootable/recovery apply "$P3"
    log "applied Harmony signed-lockdown install gate (NOTE: module wiring/compile unverified; boot_tested=false)"
  elif grep -qF "Harmony lockdown" bootable/recovery/twinstall.cpp 2>/dev/null; then
    log "Harmony signed-lockdown gate already present"
  else
    echo "::warning::Harmony signed-lockdown patch 0003 did not apply against this bootable/recovery; lockdown is NOT compiled in (structure-only, boot_tested=false)" >&2
    log "Harmony signed-lockdown gate NOT applied (context mismatch) — continuing without it"
  fi
  ;;

build)
  cd "$SRC"
  export ALLOW_MISSING_DEPENDENCIES=true LC_ALL=C
  # shellcheck disable=SC1091
  set +eu; source build/envsetup.sh; lunch twrp_jkm-eng || exit 1
  mka recoveryimage -j"$(nproc)" || exit 1
  set -eu
  ls -la out/target/product/jkm/recovery.img
  ;;

package)
  OUT=${3:?out dir}; mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"
  RAW="$SRC/out/target/product/jkm/recovery.img"
  IMG="$OUT/ExperienceTWRP-jkm-lx2.img"
  FONT="${EXPERIENCE_FONT:-$(fc-match -f '%{file}' 'Inter:weight=600' 2>/dev/null || true)}"
  [[ -f "$FONT" ]] || FONT=/usr/share/fonts/opentype/inter/Inter-SemiBold.otf
  log "check the plain build"
  python3 -I "$REPO/scripts/twrp/jkm_stock.py" check "$RAW" "$STOCK/stock.json" --report "$W/check-raw.json"
  log "apply Experience theme (twres only)"
  python3 -I "$REPO/scripts/twrp/reskin_ramdisk.py" "$RAW" "$IMG" "$FONT"
  log "check the release image"
  python3 -I "$REPO/scripts/twrp/jkm_stock.py" check "$IMG" "$STOCK/stock.json" --require-skin \
    --report "$OUT/ExperienceTWRP-jkm-lx2-checks.json"
  cp "$REPO/docs/recovery/jkm-lx2.md" "$OUT/ExperienceTWRP-jkm-lx2-README.md"
  LIC="$REPO/twrp/device/huawei/jkm/recovery/root/licenses"
  { cat "$LIC/NOTICE.txt"
    for f in GPL-3.0 GPL-2.0 LGPL-2.1 Apache-2.0; do
      printf '\n\n==============================================================================\n'
      printf '%s\n==============================================================================\n\n' "$f"
      cat "$LIC/$f.txt"
    done; } > "$OUT/ExperienceTWRP-jkm-lx2-LICENSES.txt"
  cp "$W/pinned-manifest.xml" "$OUT/ExperienceTWRP-jkm-lx2-manifest.xml"
  sha="${GITHUB_SHA:-$(git -C "$REPO" rev-parse HEAD)}"
  ( cd "$REPO" && git archive --format=tar.gz --prefix=device/huawei/jkm/ "$sha:twrp/device/huawei/jkm" ) \
    > "$OUT/ExperienceTWRP-jkm-lx2-device-tree.tar.gz"
  python3 -I "$REPO/scripts/twrp/jkm_sources.py" --repo-sha "$sha" --manifest-commit "$(cat "$W/manifest-commit.txt")" \
    --pinned "$W/pinned-manifest.xml" --stock "$STOCK/stock.json" --image "$IMG" --raw "$RAW" \
    --out "$OUT/ExperienceTWRP-jkm-lx2-SOURCES.md"
  ( cd "$OUT" && sha256sum ExperienceTWRP-jkm-lx2.img ExperienceTWRP-jkm-lx2-device-tree.tar.gz \
      ExperienceTWRP-jkm-lx2-manifest.xml ExperienceTWRP-jkm-lx2-SOURCES.md ExperienceTWRP-jkm-lx2-README.md \
      ExperienceTWRP-jkm-lx2-checks.json ExperienceTWRP-jkm-lx2-LICENSES.txt > SHA256SUMS )
  ls -la "$OUT" >&2
  ;;
*) echo "unknown stage $stage" >&2; exit 2 ;;
esac

#!/usr/bin/env bash
#
# Runs inside an ubuntu:22.04 container (AOSP 11 host requirements: ncurses5/tinfo5, python):
# installs the build dependencies and runs `build-jkm.sh build`, keeping the full log in
# <work>/build.log and printing only progress samples and errors.
#
#   container-build.sh <work>
set -uo pipefail
W=${1:?work dir}
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq bc bison build-essential ccache curl flex g++-multilib gcc-multilib git \
  gnupg gperf libncurses5 libtinfo5 libssl-dev libxml2-utils lzop python3 python-is-python3 rsync \
  unzip zip zlib1g-dev xsltproc fontconfig lib32z1-dev libc6-dev-i386 cpio kmod > /dev/null || exit 1
git config --global --add safe.directory '*'
bash "$REPO/scripts/twrp/build-jkm.sh" build "$W" 2>&1 | tee "$W/build.log" | awk '
  /FAILED:|error:|ninja: build stopped|^#### |Error [0-9]|^\*\*\*/ { print; fflush(); next }
  /^\[ *[0-9]+% / { if (++n % 300 == 0) { print; fflush() } }
  /^(PLATFORM_|TARGET_|HOST_|OUT_DIR|BUILD_ID)/ { print; fflush() }'
rc=${PIPESTATUS[0]}
if (( rc != 0 )); then
  echo "---- last 150 lines of build.log ----"; tail -n 150 "$W/build.log"
  echo "---- FAILED/error lines ----"; grep -n -E 'FAILED:|error:' "$W/build.log" | head -n 60
fi
exit "$rc"

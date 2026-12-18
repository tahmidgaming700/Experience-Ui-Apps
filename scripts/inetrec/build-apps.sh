#!/bin/sh
#
# Build the "Recovery Apps" bundle v2 (the web browser and the video player) of Internet Recovery for the Huawei Y9
# 2019 (JKM-LX2). Runs INSIDE an Alpine Linux container (CI: the ubuntu-24.04-arm runner with
# the image pinned by digest in .github/workflows/jkm-lx2-recovery-apps.yml):
#
#   docker run --rm --platform linux/arm64 -v "$PWD:/repo:ro" -v "$OUT:/out" "$ALPINE" \
#       sh /repo/scripts/inetrec/build-apps.sh /out
#
# What it builds, all statically linked for arm64 (musl):
#   bin/netsurf-fb  NetSurf 3.11 framebuffer front end (GPL-2.0) with the repo's patches
#                   (twrp/inetrec/apps/netsurf): fbdev+evdev surface "linux" on fbkit, touch
#                   drag-scroll, on-screen keyboard, Power quits, no file: fetcher, no
#                   certificate override, libcurl limited to http/https, DNS servers option.
#                   No JavaScript, no downloads (the framebuffer front end has none).
#   bin/rvplay      the video player (twrp/inetrec/apps/rvplay, MIT) on FFmpeg 7.1.1 libraries
#                   (LGPL-2.1-or-later build: decoders H.264, VP9, VP8, AAC, Opus, MP3, Vorbis,
#                   PCM; demuxers MP4/MOV, Matroska/WebM, MP3, Ogg, WAV; no network, no
#                   protocols, no external libraries) and tinyalsa 2.0.0 (BSD-3-Clause, sound
#                   only with a mixer file of the image); draws through fbkit. Also the probe
#                   (--probe-fd) the engine runs on every downloaded video, as uid 10000.
#   bin/rapp-run    the launcher that drops root before the app runs (twrp/inetrec/apps/fbkit)
#   bin/fbprobe     a small screen/touch test app (same launcher)
#   share/netsurf/  NetSurf resources + the local start page (twrp/inetrec/apps/netsurf/start.html)
#   share/fonts/    DejaVu fonts 2.37
#   licenses/       every licence text, README.txt says which component uses which
#   .recovery-apps/ version, apps.json
# Libraries, built here from pinned upstream tarballs (sha256 below): libcurl (+ GPG signature
# by Daniel Stenberg, key in scripts/inetrec/keys), mbedTLS (TLS), c-ares (DNS), zlib, libpng,
# libjpeg-turbo, FreeType, expat, FFmpeg, tinyalsa; musl (static libc) and libgcc from the Alpine image's packages:
# the musl package's exact Alpine build recipe and patches (aports commit recorded in the
# package, checked against the APKBUILD's sha512sums) go into the corresponding source too.
#
# Output (<out>/), ID = recovery-apps-v2-<first 12 hex of the bundle's sha256>:
#   ID.tar.xz          the bundle (everything under root/, owner 0:0, sorted, fixed mtime; not
#                      byte-for-byte reproducible: NetSurf's build testament records the build
#                      directory, host and date. The add-only naming does not need that.)
#   ID.json            versions, sizes, sha256 of the bundle and of every file in it
#   ID-LICENSES.txt    all licence texts
#   ID-sources.tar     corresponding source: every upstream tarball used, the repo's patches,
#                      fbkit, the start page and this script; rvplay's object files and the
#                      FFmpeg configure line (relink/, to link rvplay against a modified FFmpeg)
#   apps.lock          the lines for scripts/inetrec/apps.lock (status=published)
#
# Gates (the build fails otherwise): static ELF for the target, libcurl with AsynchDNS (c-ares)
# and mbedTLS, FFmpeg reports "LGPL version 2.1 or later" with exactly the promised demuxers and
# decoders, rvplay --probe and --selftest give the expected verdicts on every test clip
# (tests/twrp/fixtures/rvplay: H.264/AAC, VP9/Opus, VP8/Vorbis, upright 1080x1920, MP3, Opus,
# WAV, and sound it cannot decode) with the right colours on a fake framebuffer, the player and
# launcher tests of tests/twrp/test_recovery_videos.py pass on the built rvplay (as root), no
# setuid/setgid bits, devices, FIFOs or symlinks in the bundle, a licence for every component,
# bundle <= 12 MiB.
#
# RAPPS_ALLOW_HOST_ARCH=1 builds for the machine it runs on (PC tests only; the result is not
# for the phone and apps.json says so).
set -eu
OUT=${1:?usage: build-apps.sh <out-dir>}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
W=$(mktemp -d)
# RAPPS_KEEP_WORK=1 keeps the work directory (debugging a failed build on a PC)
[ "${RAPPS_KEEP_WORK:-0}" = 1 ] && echo "[recovery-apps] work directory kept: $W" >&2 || trap 'rm -rf "$W"' EXIT
log() { echo "[recovery-apps] $*" >&2; }

BUNDLE_VERSION=2
MAX_XZ=12582912            # 12 MiB
EPOCH=${SOURCE_DATE_EPOCH:-1767225600}
DISTFILES=https://distfiles.alpinelinux.org/distfiles/v3.23

NS_V=3.11
NS_URL=https://download.netsurf-browser.org/netsurf/releases/source-full/netsurf-all-$NS_V.tar.gz
NS_SHA=4dea880ff3c2f698bfd62c982b259340f9abcd7f67e6c8eb2b32c61f71644b7b
CURL_V=8.24.0
CURL_URL=https://curl.se/download/curl-$CURL_V.tar.xz
CURL_SHA=fc2186817a3966cc99567da5d7284bcd5ed0538d654a634f666ebeeeebe4b174
CURL_KEY=27EDEAF22F3ABCEB50DB9A125CC908FDB71E12C2
MBEDTLS_V=3.6.8
MBEDTLS_URL=https://github.com/Mbed-TLS/mbedtls/releases/download/mbedtls-$MBEDTLS_V/mbedtls-$MBEDTLS_V.tar.bz2
MBEDTLS_SHA=bc54b818e87f49c0b3281dd85d24adaede0e63b4e822e3fbd49c005a38b9595b
CARES_V=1.34.9
CARES_URL=https://github.com/c-ares/c-ares/releases/download/v$CARES_V/c-ares-$CARES_V.tar.gz
CARES_SHA=9364b70a12eb59a06830fb488d9357f90100dff0d98b23ea3593a183d43e6f2f
ZLIB_V=1.4
ZLIB_URL=https://zlib.net/zlib-$ZLIB_V.tar.gz
ZLIB_SHA=02dd159783677a749c04adbdd02b55b8a2bcc7e054f51b76b549199a916ad584
PNG_V=1.6.59
PNG_URL=https://downloads.sourceforge.net/libpng/libpng-$PNG_V.tar.gz
# the SourceForge tarball (no upstream signature is published; its unpacked tree is identical to
# the GitHub-tag tarball that Alpine's libpng APKBUILD pins)
PNG_SHA=86a3e4b501f7f50e392c4e456ea158893e9a595b1c63eb88c7bb9f6cf8772dad
JPEG_V=3.1.2
JPEG_URL=https://github.com/libjpeg-turbo/libjpeg-turbo/releases/download/$JPEG_V/libjpeg-turbo-$JPEG_V.tar.gz
JPEG_SHA=8f0012234b464ce50890c490f18194f913a7b1f4e6a03d6644179fa0f867d0cf
FT_V=2.14.3
FT_URL=https://download.savannah.gnu.org/releases/freetype/freetype-$FT_V.tar.xz
FT_SHA=36bc4f1cc413335368ee656c42afca65c5a3987e8768cc28cf11ba775e785a5f
EXPAT_V=2.11.0
EXPAT_URL=https://github.com/libexpat/libexpat/releases/download/R_$(echo $EXPAT_V | tr . _)/expat-$EXPAT_V.tar.xz
EXPAT_SHA=61e7614b602201c28a189dafee78f5bceaee192bbde46a930752ff09cf5542fa
DEJAVU_V=2.37
DEJAVU_URL=https://github.com/dejavu-fonts/dejavu-fonts/releases/download/version_$(echo $DEJAVU_V | tr . _)/dejavu-fonts-ttf-$DEJAVU_V.tar.bz2
DEJAVU_SHA=fa9ca4d13871dd122f61258a80d01751d603b4d3ee14095d65453b4e846e17d7
FFMPEG_V=7.1.1
FFMPEG_URL=https://ffmpeg.org/releases/ffmpeg-$FFMPEG_V.tar.xz
FFMPEG_SHA=733984395e0dbbe5c046abda2dc49a5544e7e0e1e2366bba849222ae9e3a03b1
TINYALSA_V=2.0.0
TINYALSA_URL=https://github.com/tinyalsa/tinyalsa/archive/v$TINYALSA_V.tar.gz
TINYALSA_SHA=573ae0b2d3480851c1d2a12503ead2beea27f92d44ed47b74b553ba947994ef1
MUSL_V=1.2.5
MUSL_URL=https://musl.libc.org/releases/musl-$MUSL_V.tar.gz
MUSL_SHA=a9a118bbe84d8764da0ea0d28b3ab3fae8477fc7e4085d90102b8596fc7c75e4

ARCH=$(uname -m)
if [ "${RAPPS_ALLOW_HOST_ARCH:-0}" != 1 ]; then
  [ "$ARCH" = aarch64 ] || { log "must run on aarch64 (got $ARCH)"; exit 1; }
fi
[ -f /etc/alpine-release ] || { log "must run in an Alpine container"; exit 1; }
case "$ARCH" in aarch64) ELF_ARCH="ARM aarch64" ;; x86_64) ELF_ARCH="x86-64" ;; *) ELF_ARCH="$ARCH" ;; esac

log "build tools (Alpine $(cat /etc/alpine-release))"
# (python3: only to run the player's tests on the freshly built rvplay; nothing of it is shipped)
apk add --no-cache -q build-base linux-headers perl pkgconf flex bison gperf cmake xz file gnupg \
  curl tar bzip2 coreutils python3
# FFmpeg's x86 assembly needs nasm (PC test builds only; the phone build is aarch64)
[ "$ARCH" != x86_64 ] || apk add --no-cache -q nasm

# name url sha256 -> $W/src/<name>; the upstream URL, else Alpine's distfiles copy when that copy
# has the very same sha256. Which one was used is recorded in apps.json ("sources").
fetch() {
  f="$W/src/$1"
  for u in "$2" "$DISTFILES/$1"; do
    n=1
    while [ $n -le 3 ]; do
      if curl -fsSL --retry 2 -o "$f" "$u"; then break; fi
      n=$((n + 1)); sleep 5
    done
    if [ -f "$f" ] && [ "$(sha256sum "$f" | cut -d' ' -f1)" = "$3" ]; then
      [ "$u" = "$2" ] || log "$1: upstream unreachable, used the identical copy at $u"
      printf '%s %s %s\n' "$1" "$3" "$u" >> "$W/sources.list"
      return 0
    fi
    log "no matching copy at $u"
    rm -f "$f"
  done
  log "download failed or sha256 mismatch: $1 (want $3)"; exit 1
}

mkdir -p "$W/src" "$W/b" "$W/dep"
P="$W/dep"
fetch "netsurf-all-$NS_V.tar.gz" "$NS_URL" "$NS_SHA"
fetch "curl-$CURL_V.tar.xz" "$CURL_URL" "$CURL_SHA"
# the signature has no pin of its own: it is checked with the committed key instead
curl -fsSL --retry 3 -o "$W/src/curl-$CURL_V.tar.xz.asc" "$CURL_URL.asc"
gpg --dearmor < "$REPO/scripts/inetrec/keys/curl-$CURL_KEY.asc" > "$W/curl-key.gpg"
gpgv --status-fd 1 --keyring "$W/curl-key.gpg" "$W/src/curl-$CURL_V.tar.xz.asc" "$W/src/curl-$CURL_V.tar.xz" 2>/dev/null \
  | grep -q "^\[GNUPG:\] VALIDSIG $CURL_KEY " || { log "curl signature check failed"; exit 1; }
log "curl $CURL_V: signature by $CURL_KEY verified"
fetch "mbedtls-$MBEDTLS_V.tar.bz2" "$MBEDTLS_URL" "$MBEDTLS_SHA"
fetch "c-ares-$CARES_V.tar.gz" "$CARES_URL" "$CARES_SHA"
fetch "zlib-$ZLIB_V.tar.gz" "$ZLIB_URL" "$ZLIB_SHA"
fetch "libpng-$PNG_V.tar.gz" "$PNG_URL" "$PNG_SHA"
fetch "libjpeg-turbo-$JPEG_V.tar.gz" "$JPEG_URL" "$JPEG_SHA"
fetch "freetype-$FT_V.tar.xz" "$FT_URL" "$FT_SHA"
fetch "expat-$EXPAT_V.tar.xz" "$EXPAT_URL" "$EXPAT_SHA"
fetch "dejavu-fonts-ttf-$DEJAVU_V.tar.bz2" "$DEJAVU_URL" "$DEJAVU_SHA"
fetch "musl-$MUSL_V.tar.gz" "$MUSL_URL" "$MUSL_SHA"
fetch "ffmpeg-$FFMPEG_V.tar.xz" "$FFMPEG_URL" "$FFMPEG_SHA"
# GitHub's archive name is v2.0.0.tar.gz; Alpine's distfiles copy is tinyalsa-2.0.0.tar.gz
fetch "tinyalsa-$TINYALSA_V.tar.gz" "$TINYALSA_URL" "$TINYALSA_SHA"

# The static libc is Alpine's musl-dev (upstream musl plus Alpine's patches). Its corresponding
# source: the APKBUILD and local files of main/musl at the aports commit recorded in the
# installed package, each checked against that APKBUILD's sha512sums, whose entry for the musl
# tarball must also match the pinned musl-$MUSL_V.tar.gz.
pkgfield() { awk -v p="$1" -v k="$2" '$0 == "P:" p { s = 1; next } s && /^$/ { exit } s && substr($0, 1, 2) == k ":" { print substr($0, 3); exit }' /lib/apk/db/installed; }
MUSL_PKG=$(pkgfield musl-dev V)
MUSL_COMMIT=$(pkgfield musl-dev c)
printf '%s\n' "$MUSL_PKG" | grep -Eq "^$(echo "$MUSL_V" | sed 's/\./\\./g')-r[0-9]+\$" \
  || { log "musl-dev is $MUSL_PKG, not musl $MUSL_V"; exit 1; }
printf '%s\n' "$MUSL_COMMIT" | grep -Eq '^[0-9a-f]{40}$' || { log "musl-dev has no aports commit"; exit 1; }
MA="$W/src/alpine-musl-$MUSL_PKG"
MUSL_APORTS=https://raw.githubusercontent.com/alpinelinux/aports/$MUSL_COMMIT/main/musl
mkdir -p "$MA"
curl -fsSL --retry 3 -o "$MA/APKBUILD" "$MUSL_APORTS/APKBUILD" || { log "cannot fetch the musl APKBUILD"; exit 1; }
{ grep -qx "pkgver=$MUSL_V" "$MA/APKBUILD" && grep -qx "pkgrel=${MUSL_PKG##*-r}" "$MA/APKBUILD"; } \
  || { log "the musl APKBUILD at $MUSL_COMMIT is not $MUSL_PKG"; exit 1; }
awk '/^sha512sums="/ { s = 1; next } s && /^"/ { exit } s && NF == 2 { print }' "$MA/APKBUILD" > "$W/musl.sha512"
[ "$(awk -v f="musl-$MUSL_V.tar.gz" '$2 == f { print $1 }' "$W/musl.sha512")" = "$(sha512sum "$W/src/musl-$MUSL_V.tar.gz" | cut -d' ' -f1)" ] \
  || { log "Alpine's musl is not built from the pinned musl-$MUSL_V.tar.gz"; exit 1; }
for mf in $(awk '$2 !~ /^musl-/ { print $2 }' "$W/musl.sha512"); do
  printf '%s\n' "$mf" | grep -Eq '^[A-Za-z0-9._+-]+$' || { log "odd musl source name: $mf"; exit 1; }
  curl -fsSL --retry 3 -o "$MA/$mf" "$MUSL_APORTS/$mf" || { log "cannot fetch musl/$mf"; exit 1; }
done
( cd "$MA" && grep -v " musl-$MUSL_V.tar.gz\$" "$W/musl.sha512" | sha512sum -c - >/dev/null ) \
  || { log "musl source files do not match the APKBUILD"; exit 1; }
log "musl: Alpine $MUSL_PKG (aports $MUSL_COMMIT), recipe and $(($(wc -l < "$W/musl.sha512") - 1)) files checked"
GCC_PKG=$(apk list -I gcc 2>/dev/null | cut -d" " -f1)

cd "$W/b"
for t in "$W"/src/*.tar.*; do
  case "$t" in *.asc) continue ;; esac
  tar -xf "$t"
done
J=$(nproc)
export PKG_CONFIG_PATH="$P/lib/pkgconfig"
# no build paths in the binaries (they would differ on every run)
export CFLAGS="-Os -fno-plt -ffunction-sections -fdata-sections -ffile-prefix-map=$W=/build -ffile-prefix-map=$REPO=/repo"
export CPPFLAGS="-I$P/include"
export LDFLAGS="-L$P/lib"

log "zlib $ZLIB_V"
( cd "zlib-$ZLIB_V" && ./configure --static --prefix="$P" >/dev/null && make -s -j"$J" && make -s install )
log "libpng $PNG_V"
( cd "libpng-$PNG_V" && ./configure -q --prefix="$P" --disable-shared --enable-static --disable-tools \
    && make -s -j"$J" && make -s install )
log "libjpeg-turbo $JPEG_V"
( mkdir "libjpeg-turbo-$JPEG_V/b" && cd "libjpeg-turbo-$JPEG_V/b" \
    && cmake -S .. -B . -DCMAKE_BUILD_TYPE=MinSizeRel -DCMAKE_INSTALL_PREFIX="$P" -DCMAKE_INSTALL_LIBDIR=lib \
         -DENABLE_SHARED=OFF -DENABLE_STATIC=ON -DWITH_TURBOJPEG=OFF -DWITH_TOOLS=OFF -DWITH_TESTS=OFF \
         -DREQUIRE_SIMD=OFF >/dev/null \
    && make -s -j"$J" && make -s install >/dev/null )
log "FreeType $FT_V"
( cd "freetype-$FT_V" && ./configure -q --prefix="$P" --disable-shared --enable-static --with-zlib=yes \
    --with-png=yes --with-bzip2=no --with-brotli=no --with-harfbuzz=no && make -s -j"$J" && make -s install )
log "expat $EXPAT_V"
( cd "expat-$EXPAT_V" && ./configure -q --prefix="$P" --disable-shared --enable-static --without-docbook \
    --without-examples --without-tests --without-xmlwf && make -s -j"$J" && make -s install )
log "c-ares $CARES_V"
( cd "c-ares-$CARES_V" && ./configure -q --prefix="$P" --disable-shared --enable-static --disable-tests \
    && make -s -j"$J" && make -s install )
log "mbedTLS $MBEDTLS_V"
( mkdir "mbedtls-$MBEDTLS_V/b" && cd "mbedtls-$MBEDTLS_V/b" \
    && cmake -S .. -B . -DCMAKE_BUILD_TYPE=MinSizeRel -DCMAKE_INSTALL_PREFIX="$P" -DCMAKE_INSTALL_LIBDIR=lib \
         -DENABLE_PROGRAMS=OFF -DENABLE_TESTING=OFF -DGEN_FILES=OFF -DUSE_SHARED_MBEDTLS_LIBRARY=OFF \
         -DUSE_STATIC_MBEDTLS_LIBRARY=ON >/dev/null \
    && make -s -j"$J" && make -s install >/dev/null )
log "curl $CURL_V (mbedTLS, c-ares, http/https only)"
( cd "curl-$CURL_V" && ./configure -q --prefix="$P" --disable-shared --enable-static \
    --with-mbedtls="$P" --enable-ares="$P" --with-zlib="$P" --without-brotli --without-zstd \
    --without-libpsl --without-libidn2 --without-nghttp2 --without-nghttp3 --without-ngtcp2 \
    --without-libssh2 --without-libssh --without-librtmp --without-ca-bundle --without-ca-path \
    --disable-ldap --disable-ldaps --disable-rtsp --disable-dict --disable-telnet --disable-tftp \
    --disable-pop3 --disable-imap --disable-smb --disable-smtp --disable-gopher --disable-mqtt \
    --disable-ftp --disable-file --disable-ipfs --disable-websockets --disable-manual --disable-docs \
    --disable-ntlm --disable-unix-sockets --disable-alt-svc --disable-hsts --disable-netrc \
    --disable-progress-meter --disable-dependency-tracking \
    && make -s -j"$J" && make -s install )
feat=$("$P/bin/curl-config" --features)
log "libcurl features: $(echo "$feat" | tr '\n' ' ')"
echo "$feat" | grep -qx AsynchDNS || { log "libcurl without c-ares (AsynchDNS)"; exit 1; }
echo "$feat" | grep -qx SSL || { log "libcurl without TLS"; exit 1; }
"$P/bin/curl-config" --ssl-backends | grep -qi mbedtls || { log "libcurl TLS is not mbedTLS"; exit 1; }
"$P/bin/curl-config" --protocols | tr '[:upper:]' '[:lower:]' | sort | tr '\n' ' ' | grep -qx 'http https ' \
  || { log "libcurl has more protocols than http/https: $("$P/bin/curl-config" --protocols | tr '\n' ' ')"; exit 1; }

log "NetSurf $NS_V framebuffer (with the repo's patches)"
NS="$W/b/netsurf-all-$NS_V"
cp "$REPO/twrp/inetrec/apps/fbkit/fbkit.c" "$REPO/twrp/inetrec/apps/fbkit/fbkit.h" "$NS/libnsfb/src/surface/"
( cd "$NS" && patch -s -p1 < "$REPO/twrp/inetrec/apps/netsurf/libnsfb-linux-surface.patch" \
    && patch -s -p1 < "$REPO/twrp/inetrec/apps/netsurf/netsurf-recovery.patch" )
# static link: pkg-config --static for the libraries' private dependencies; the build-time
# tools (split-messages, convert_image) use the same pinned zlib/libpng. Only PKG_CONFIG is an
# "override": an overridden LDFLAGS would swallow the Makefile's later "LDFLAGS += <libs>".
cat > "$NS/netsurf/Makefile.config" <<EOF
override PKG_CONFIG := pkg-config --static
LDFLAGS += -static -Wl,--gc-sections
BUILD_CFLAGS += -I$P/include
BUILD_LDFLAGS += -L$P/lib
BUILD_LIBPNG_LDFLAGS += -lpng16 -lz -lm
EOF
# the NetSurf build system reads CFLAGS but not CPPFLAGS (libdom includes <expat.h>)
( cd "$NS" && CFLAGS="$CFLAGS $CPPFLAGS" make -s -j"$J" TARGET=framebuffer \
    NETSURF_FB_FRONTEND=linux NETSURF_FB_FONTLIB=freetype \
    NETSURF_USE_DUKTAPE=NO NETSURF_USE_WEBP=NO NETSURF_USE_JPEGXL=NO NETSURF_USE_ROSPRITE=NO \
    NETSURF_USE_OPENSSL=NO NETSURF_USE_NSSVG=YES NETSURF_USE_HARU_PDF=NO NETSURF_USE_VIDEO=NO \
    NETSURF_USE_JPEG=YES NETSURF_USE_PNG=YES NETSURF_USE_BMP=YES NETSURF_USE_GIF=YES \
    'NETSURF_FB_RESPATH=$${HOME}/.netsurf/:$${NETSURFRES}:' \
    NETSURF_FB_FONTPATH=/tmp/rapps/root/share/fonts )

log "video player (FFmpeg $FFMPEG_V LGPL-2.1, tinyalsa $TINYALSA_V)"
RV="$REPO/twrp/inetrec/apps/rvplay"
FREETYPE_CFLAGS="$(pkg-config --cflags freetype2)" \
  FREETYPE_LIBS="$(pkg-config --static --libs freetype2)" JOBS="$J" \
  sh "$RV/build-rvplay.sh" "$W/b/ffmpeg-$FFMPEG_V" "$W/b/tinyalsa-$TINYALSA_V" \
     "$W/b/dejavu-fonts-ttf-$DEJAVU_V/ttf" "$W/rv" "$W/rvplay" static

log "launcher and probe"
FB="$REPO/twrp/inetrec/apps/fbkit"
cc -static -Os -Wall -Wextra -Werror -ffile-prefix-map="$REPO=/repo" -o "$W/rapp-run" "$FB/rapp-run.c"
cc -static -Os -Wall -Wextra -Werror -ffile-prefix-map="$REPO=/repo" -I"$FB" -o "$W/fbprobe" "$FB/fbprobe.c" "$FB/fbkit.c"

log "stage the bundle"
S="$W/stage/root"
mkdir -p "$S/bin" "$S/share/netsurf" "$S/share/fonts" "$S/licenses" "$S/.recovery-apps"
install -m 0755 "$NS/netsurf/nsfb" "$S/bin/netsurf-fb"
install -m 0755 "$W/rapp-run" "$S/bin/rapp-run"
install -m 0755 "$W/fbprobe" "$S/bin/fbprobe"
install -m 0755 "$W/rvplay" "$S/bin/rvplay"
strip "$S/bin/netsurf-fb" "$S/bin/rapp-run" "$S/bin/fbprobe" "$S/bin/rvplay"
cp -RL "$NS/netsurf/frontends/framebuffer/res/." "$S/share/netsurf/"
install -m 0644 "$REPO/twrp/inetrec/apps/netsurf/start.html" "$S/share/netsurf/start.html"
D="$W/b/dejavu-fonts-ttf-$DEJAVU_V/ttf"
for f in DejaVuSans DejaVuSans-Bold DejaVuSans-Oblique DejaVuSans-BoldOblique DejaVuSerif DejaVuSerif-Bold \
         DejaVuSansMono DejaVuSansMono-Bold; do
  install -m 0644 "$D/$f.ttf" "$S/share/fonts/$f.ttf"
done

log "licences"
L="$S/licenses"
cp "$NS/netsurf/COPYING" "$L/netsurf-COPYING.txt"
for c in libcss libdom libhubbub libnsbmp libnsfb libnsgif libnslog libnspsl libnsutils libparserutils \
         libsvgtiny libwapcaplet; do
  cp "$NS/$c/COPYING" "$L/$c-COPYING.txt"
done
cp "$NS/libutf8proc/LICENSE.md" "$L/libutf8proc-LICENSE.txt"
cp "$REPO/twrp/inetrec/ramdisk/inetrec/licenses/MPL-2.0.txt" "$L/MPL-2.0.txt"   # public suffix list (libnspsl)
cp "$W/b/curl-$CURL_V/COPYING" "$L/curl-COPYING.txt"
cp "$W/b/mbedtls-$MBEDTLS_V/LICENSE" "$L/mbedtls-LICENSE.txt"
cp "$W/b/c-ares-$CARES_V/LICENSE.md" "$L/c-ares-LICENSE.txt"
cp "$W/b/zlib-$ZLIB_V/LICENSE" "$L/zlib-LICENSE.txt"
cp "$W/b/libpng-$PNG_V/LICENSE" "$L/libpng-LICENSE.txt"
cp "$W/b/libjpeg-turbo-$JPEG_V/LICENSE.md" "$L/libjpeg-turbo-LICENSE.txt"
cp "$W/b/libjpeg-turbo-$JPEG_V/README.ijg" "$L/libjpeg-turbo-README.ijg.txt"
cp "$W/b/freetype-$FT_V/LICENSE.TXT" "$L/freetype-LICENSE.txt"
cp "$W/b/freetype-$FT_V/docs/GPLv2.TXT" "$L/GPL-2.0.txt"
cp "$W/b/expat-$EXPAT_V/COPYING" "$L/expat-COPYING.txt"
cp "$W/b/dejavu-fonts-ttf-$DEJAVU_V/LICENSE" "$L/dejavu-fonts-LICENSE.txt"
cp "$W/b/musl-$MUSL_V/COPYRIGHT" "$L/musl-COPYRIGHT.txt"
cp "$W/b/ffmpeg-$FFMPEG_V/COPYING.LGPLv2.1" "$L/LGPL-2.1.txt"
cp "$W/b/ffmpeg-$FFMPEG_V/LICENSE.md" "$L/ffmpeg-LICENSE.txt"
cp "$W/rv/ffmpeg-configure.txt" "$L/ffmpeg-configure.txt"
cp "$W/b/tinyalsa-$TINYALSA_V/NOTICE" "$L/tinyalsa-NOTICE.txt"
cat > "$L/fbkit-rapp-run-MIT.txt" <<'EOF'
fbkit, rapp-run and fbprobe (twrp/inetrec/apps/fbkit), the video player rvplay and its
build files and test clips (twrp/inetrec/apps/rvplay, tests/twrp/fixtures/rvplay), the libnsfb patch
(twrp/inetrec/apps/netsurf/libnsfb-linux-surface.patch) and the start page
(twrp/inetrec/apps/netsurf/start.html) of the Experience-Ui-Apps repository: MIT licence.
The NetSurf patch (twrp/inetrec/apps/netsurf/netsurf-recovery.patch) changes GPL-2.0 files of
NetSurf and is GPL-2.0 like them (GPL-2.0.txt). The FFmpeg build patch
(twrp/inetrec/apps/rvplay/ffmpeg-h264-without-hevc.patch) changes an LGPL-2.1-or-later file of
FFmpeg and is LGPL-2.1-or-later like it (LGPL-2.1.txt).

Copyright (c) 2026 The Experience-Ui-Apps contributors

Permission is hereby granted, free of charge, to any person obtaining a copy of this software
and associated documentation files (the "Software"), to deal in the Software without
restriction, including without limitation the rights to use, copy, modify, merge, publish,
distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the
Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING
BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
EOF
cat > "$L/README.txt" <<EOF
Recovery Apps bundle v$BUNDLE_VERSION for Internet Recovery (JKM-LX2, unofficial), built by
scripts/inetrec/build-apps.sh in Alpine Linux $(cat /etc/alpine-release) ($ARCH).

bin/netsurf-fb: NetSurf $NS_V framebuffer front end, GPL-2.0 (netsurf-COPYING.txt), with the
  NetSurf libraries libcss, libdom, libhubbub, libnsbmp, libnsfb, libnsgif, libnslog, libnspsl,
  libnsutils, libparserutils, libsvgtiny, libwapcaplet (MIT, <name>-COPYING.txt) and
  libutf8proc (MIT + Unicode data licence, libutf8proc-LICENSE.txt); the public suffix list in
  libnspsl is MPL-2.0 (MPL-2.0.txt). Statically linked with:
    libcurl $CURL_V (curl licence, curl-COPYING.txt)
    mbedTLS $MBEDTLS_V (Apache-2.0 OR GPL-2.0-or-later; used here under GPL-2.0-or-later,
      GPL-2.0.txt; mbedtls-LICENSE.txt)
    c-ares $CARES_V (MIT, c-ares-LICENSE.txt)
    zlib $ZLIB_V (zlib licence, zlib-LICENSE.txt)
    libpng $PNG_V (libpng licence, libpng-LICENSE.txt)
    libjpeg-turbo $JPEG_V (IJG + BSD-3-Clause + zlib, libjpeg-turbo-LICENSE.txt). This software
      is based in part on the work of the Independent JPEG Group (libjpeg-turbo-README.ijg.txt).
    FreeType $FT_V (FTL OR GPL-2.0-or-later; used here under GPL-2.0-or-later, GPL-2.0.txt;
      freetype-LICENSE.txt). Portions of this software are copyright (C) The FreeType Project
      (https://freetype.org). All rights reserved.
    expat $EXPAT_V (MIT, expat-COPYING.txt)
    musl libc (MIT, musl-COPYRIGHT.txt): Alpine package musl-dev $MUSL_PKG, i.e. musl $MUSL_V with
      Alpine's patches (aports commit $MUSL_COMMIT, main/musl; all in the sources)
    libgcc (GCC runtime library, GPL-3.0-or-later WITH GCC-exception-3.1, which allows this
      combination under any terms; libgcc.a of Alpine package $GCC_PKG)
bin/rvplay: MIT (fbkit-rapp-run-MIT.txt), statically linked with:
    FFmpeg $FFMPEG_V libavformat, libavcodec, libswscale, libswresample, libavutil
      (LGPL-2.1-or-later, LGPL-2.1.txt; ffmpeg-LICENSE.txt). Built as an LGPL build: no
      --enable-gpl, --enable-version3 or --enable-nonfree; the exact configure line is in
      ffmpeg-configure.txt; one build patch (ffmpeg-h264-without-hevc.patch, in the sources).
      This software uses code of FFmpeg (https://ffmpeg.org) licensed under the LGPLv2.1.
      rvplay is linked statically: its object files and the instructions to link it again with
      a modified FFmpeg are in the sources (experience-ui-apps/relink/RELINK.txt).
    tinyalsa $TINYALSA_V (BSD-3-Clause, tinyalsa-NOTICE.txt)
    musl libc and libgcc (as above)
  rvplay also draws text with glyph bitmaps rendered at build time from the DejaVu fonts
  (dejavu-fonts-LICENSE.txt).
bin/rapp-run, bin/fbprobe: MIT (fbkit-rapp-run-MIT.txt), statically linked with musl and libgcc.
share/fonts: DejaVu fonts $DEJAVU_V (Bitstream Vera / DejaVu licence, dejavu-fonts-LICENSE.txt).
share/netsurf: NetSurf resources (GPL-2.0) and start.html (MIT, this project).

Corresponding source: the release asset <bundle>-sources.tar next to this bundle holds every
upstream tarball listed above (sha256-pinned in build-apps.sh), Alpine's musl recipe and patches
(upstream/alpine-musl-$MUSL_PKG), the patches, fbkit, rvplay, the start page, the build script,
and rvplay's object files with the FFmpeg configure line (experience-ui-apps/relink). Written offer: the same sources are available from the repository
https://github.com/tahmidgaming700/Experience-Ui-Apps (release jkm-lx2-recovery-apps) for at
least three years after this bundle was published.
EOF
# data files are 0644 whatever mode the source tree had; only bin/ is executable
find "$S" -type f ! -path "$S/bin/*" -exec chmod 0644 {} +
find "$S" -type d -exec chmod 0755 {} +

log "gates"
for b in netsurf-fb rapp-run fbprobe rvplay; do
  f=$(file -b "$S/bin/$b")
  echo "$b: $f" >&2
  case "$f" in *"$ELF_ARCH"*) ;; *) log "$b is not $ELF_ARCH"; exit 1 ;; esac
  case "$f" in *statically\ linked*|*static-pie\ linked*) ;; *) log "$b is not static"; exit 1 ;; esac
done
grep -aq 'libcurl needs c-ares' "$S/bin/netsurf-fb" || { log "netsurf-fb lacks the recovery patch"; exit 1; }
grep -aq 'RAPP_FB_FD' "$S/bin/netsurf-fb" || { log "netsurf-fb lacks the linux (fbkit) surface"; exit 1; }
# the player: an LGPL FFmpeg, no protocols, and it decodes every test clip to the right colours
"$S/bin/rvplay" --version > "$W/rvplay-version" 2>&1 || { cat "$W/rvplay-version" >&2; log "rvplay --version failed"; exit 1; }
cat "$W/rvplay-version" >&2
grep -q 'licence LGPL version 2.1 or later' "$W/rvplay-version" || { log "FFmpeg in rvplay is not LGPL-2.1"; exit 1; }
if grep -Eq -- '--enable-(gpl|nonfree|version3|network|protocol)' "$W/rvplay-version"; then
  log "FFmpeg in rvplay has gpl/nonfree/version3/network/protocol enabled"; exit 1
fi
# exactly the demuxers and decoders the docs promise, no HEVC (FFmpeg quotes the lists)
sed "s/'//g" "$W/rvplay-version" > "$W/rvplay-config"
for want in '--enable-demuxer=mov,matroska,mp3,ogg,wav ' \
            '--enable-decoder=h264,vp9,vp8,aac,opus,mp3float,vorbis,pcm_s16le,pcm_s24le,pcm_s32le,pcm_f32le,pcm_u8 ' \
            '--enable-parser=h264,vp9,vp8,aac,opus,mpegaudio,vorbis'; do
  grep -qF -- "$want" "$W/rvplay-config" || { log "rvplay's FFmpeg configuration lacks: $want"; exit 1; }
done
if grep -Eqi -- 'hevc|h265' "$W/rvplay-config"; then log "rvplay's FFmpeg mentions HEVC"; exit 1; fi
# Every committed test clip (scripts/inetrec/make-test-clip.sh), on the bundle's own binary: the
# probe's verdict, and the self test decodes every stream and draws one picture, scaled to fit
# with black bars, onto a fake 1080x2340 framebuffer.
FIX="$REPO/tests/twrp/fixtures/rvplay"
# the fake framebuffer is R,G,B,X per pixel: the four bars across the middle row, black above and below
px() { od -An -tu1 -j $((($2 * 1080 + $1) * 4)) -N3 "$W/fake-fb" | awk '{ printf "%s", ($1 > 200 ? "H" : $1 < 50 ? "L" : "?") ($2 > 200 ? "H" : $2 < 50 ? "L" : "?") ($3 > 200 ? "H" : $3 < 50 ? "L" : "?") }'; }
# clip | probe output (a shell pattern) | self test exit | self test result (a fixed prefix) | picture placement or -
while IFS='|' read -r clip probe strc stres place; do
  [ -n "$clip" ] || continue
  out=$("$S/bin/rvplay" --probe "$FIX/$clip" 2>&1) || { log "rvplay --probe $clip failed: $out"; exit 1; }
  # shellcheck disable=SC2254
  case "$out" in $probe) ;; *) log "rvplay --probe $clip: got '$out', want '$probe'"; exit 1 ;; esac
  : > "$W/fake-fb"
  rc=0
  FBKIT_FB="$W/fake-fb" FBKIT_FAKE_GEOMETRY=1080x2340 "$S/bin/rvplay" --selftest "$FIX/$clip" --at 1.0 > "$W/selftest" 2>&1 || rc=$?
  cat "$W/selftest" >&2
  [ "$rc" = "$strc" ] || { log "rvplay --selftest $clip: exit $rc, want $strc"; exit 1; }
  grep -qF "$stres" "$W/selftest" || { log "rvplay --selftest $clip: wrong result"; exit 1; }
  if [ "$place" != - ]; then
    grep -qF " picture=$place " "$W/selftest" || { log "rvplay --selftest $clip: picture not at $place"; exit 1; }
    got="$(px 60 1170) $(px 400 1170) $(px 700 1170) $(px 1000 1170) $(px 540 100) $(px 540 2300)"
    [ "$got" = "HLL LHL LLH HHH LLL LLL" ] || { log "rvplay selftest $clip: wrong colours ($got)"; exit 1; }
  fi
done <<'CLIPS'
bars-vp9-opus.webm|ok format=matroska,webm ext=webm duration=2.0 video=vp9,320x180 audio=opus,48000Hz,2ch|0|selftest ok: format=matroska,webm video_frames=20 |1080x608+0+866
bars-h264-aac.mp4|ok format=mov,mp4,m4a,3gp,3g2,mj2 ext=mp4 duration=2.0 video=h264,320x180 audio=aac,48000Hz,2ch|0|selftest ok: format=mov,mp4,m4a,3gp,3g2,mj2 video_frames=20 |1080x608+0+866
bars-portrait-vp8-vorbis.webm|ok format=matroska,webm ext=webm duration=2.0 video=vp8,192x320 audio=vorbis,44100Hz,2ch|0|selftest ok: format=matroska,webm video_frames=20 |1080x1800+0+270
upright-1080x1920-h264.mp4|ok format=mov,mp4,m4a,3gp,3g2,mj2 ext=mp4 duration=0.3 video=h264,1080x1920|0|selftest ok: format=mov,mp4,m4a,3gp,3g2,mj2 video_frames=3 |1080x1920+0+210
bars-vp8-flac.mkv|ok format=matroska,webm ext=mkv duration=1.0 video=vp8,320x180 audio=flac,8000Hz,1ch,unsupported|2|selftest FAILED: format=matroska,webm video_frames=10 audio_frames=0 |-
tone.mp3|ok format=mp3 ext=mp3 duration=1.0 audio=mp3,44100Hz,2ch|0|selftest ok: format=mp3 video_frames=0 audio_frames=|-
tone.opus|ok format=ogg ext=opus duration=1.0 audio=opus,48000Hz,2ch|0|selftest ok: format=ogg video_frames=0 audio_frames=48000 |-
tone.wav|ok format=wav ext=wav duration=0.5 audio=pcm_s16le,8000Hz,1ch|0|selftest ok: format=wav video_frames=0 audio_frames=|-
tone-change.mp3|ok format=mp3 ext=mp3 duration=* audio=mp3,*|0|selftest ok: format=mp3 video_frames=0 audio_frames=|-
CLIPS
log "rvplay: every test clip probed and decoded (H.264/AAC, VP9/Opus, VP8/Vorbis, upright 1080x1920, MP3, Opus, WAV, a sound format change); bars and black bars right"
# The launcher and player tests of tests/twrp/test_recovery_videos.py on this very rvplay: the
# real probe as uid 10000 through rapp-run (needs root, as here), and the player with launcher
# descriptors and FIFO touch input on a fake framebuffer. A skipped test fails the build.
if [ "$(id -u)" = 0 ]; then
  ( cd "$REPO/tests/twrp" && PYTHONDONTWRITEBYTECODE=1 RVPLAY="$S/bin/rvplay" \
      python3 -m unittest -v test_recovery_videos.PlayerBinary test_recovery_videos.Launcher ) > "$W/player-tests" 2>&1 \
    || { cat "$W/player-tests" >&2; log "the player tests failed"; exit 1; }
  cat "$W/player-tests" >&2
  if grep -q 'skipped' "$W/player-tests"; then log "player tests were skipped"; exit 1; fi
else
  log "not root: the launcher tests need root"; exit 1
fi
for lic in netsurf-COPYING curl-COPYING mbedtls-LICENSE c-ares-LICENSE zlib-LICENSE libpng-LICENSE \
           libjpeg-turbo-LICENSE freetype-LICENSE expat-COPYING dejavu-fonts-LICENSE musl-COPYRIGHT \
           libutf8proc-LICENSE MPL-2.0 GPL-2.0 fbkit-rapp-run-MIT README LGPL-2.1 ffmpeg-LICENSE ffmpeg-configure \
           tinyalsa-NOTICE; do
  [ -s "$L/$lic.txt" ] || { log "licence missing: $lic"; exit 1; }
done
chmod -R u+rwX,go+rX,go-w "$S"
if [ -n "$(find "$S" ! -type f ! -type d)" ] || [ -n "$(find "$S" -perm -4000 -o -perm -2000 -o -perm -1000)" ]; then
  log "the bundle holds something other than plain files and directories, or special mode bits"; exit 1
fi

log "version, file list"
mkdir -p "$S/.recovery-apps"
commit=$(git -C "$REPO" rev-parse HEAD 2>/dev/null || echo "${GITHUB_SHA:-unknown}")
printf 'Recovery Apps %s (NetSurf %s, FFmpeg %s, %s), Experience-Ui-Apps %s\n' "$BUNDLE_VERSION" "$NS_V" "$FFMPEG_V" "$ARCH" "$(echo "$commit" | cut -c1-12)" \
  > "$S/.recovery-apps/version"
files_json() {
  ( cd "$W/stage" && find root -type f ! -path root/.recovery-apps/files.json | LC_ALL=C sort | while IFS= read -r f; do
      printf '    "%s": {"bytes": %s, "sha256": "%s"},\n' "$f" "$(stat -c %s "$f")" "$(sha256sum "$f" | cut -d' ' -f1)"
    done ) | sed '$ s/,$//'
}
{ echo "{"; echo '  "files": {'; files_json; echo "  }"; echo "}"; } > "$S/.recovery-apps/files.json"

log "pack"
TMPX="$W/bundle.tar.xz"
( cd "$W/stage" && find root -print | LC_ALL=C sort > "$W/list" \
    && tar --format=ustar --no-recursion --owner=0 --group=0 --numeric-owner --mtime="@$EPOCH" \
         -cf - -T "$W/list" ) | xz -9e -T1 --check=crc32 > "$TMPX"
bytes=$(stat -c %s "$TMPX")
[ "$bytes" -le "$MAX_XZ" ] || { log "bundle is $bytes bytes, more than $MAX_XZ"; exit 1; }
sha=$(sha256sum "$TMPX" | cut -d' ' -f1)
ID="recovery-apps-v$BUNDLE_VERSION-$(echo "$sha" | cut -c1-12)"
unpacked=$(find "$W/stage/root" -type f -exec stat -c %s {} + | awk '{ s += $1 } END { print s }')
mv "$TMPX" "$OUT/$ID.tar.xz"

{
  printf '{\n  "format": 1,\n  "bundle": "%s.tar.xz",\n  "version": %s,\n  "arch": "%s",\n' "$ID" "$BUNDLE_VERSION" "$ARCH"
  printf '  "for_phone": %s,\n' "$([ "$ARCH" = aarch64 ] && echo true || echo false)"
  printf '  "bytes": %s,\n  "sha256": "%s",\n  "unpacked_bytes": %s,\n' "$bytes" "$sha" "$unpacked"
  printf '  "commit": "%s",\n  "alpine": "%s",\n' "$commit" "$(cat /etc/alpine-release)"
  printf '  "alpine_packages": {"musl-dev": "%s", "musl_aports_commit": "%s", "gcc": "%s"},\n' "$MUSL_PKG" "$MUSL_COMMIT" "$GCC_PKG"
  echo '  "sources": {'
  awk '{ printf "%s    \"%s\": {\"sha256\": \"%s\", \"from\": \"%s\"}", (NR > 1 ? ",\n" : ""), $1, $2, $3 } END { print "" }' "$W/sources.list"
  echo '  },'
  printf '  "components": {"netsurf": "%s", "curl": "%s", "mbedtls": "%s", "c-ares": "%s", "zlib": "%s", "libpng": "%s", "libjpeg-turbo": "%s", "freetype": "%s", "expat": "%s", "dejavu-fonts": "%s", "musl": "%s", "ffmpeg": "%s", "tinyalsa": "%s"},\n' \
    "$NS_V" "$CURL_V" "$MBEDTLS_V" "$CARES_V" "$ZLIB_V" "$PNG_V" "$JPEG_V" "$FT_V" "$EXPAT_V" "$DEJAVU_V" "$MUSL_V" \
    "$FFMPEG_V" "$TINYALSA_V"
  echo '  "files": {'
  files_json
  echo '  }'
  echo '}'
} > "$OUT/$ID.json"

{ cat "$L/README.txt"
  for f in "$L"/*.txt; do
    [ "$(basename "$f")" = README.txt ] && continue
    printf '\n\n==============================================================================\n'
    printf '%s\n==============================================================================\n\n' "$(basename "$f" .txt)"
    cat "$f"
  done; } > "$OUT/$ID-LICENSES.txt"

log "corresponding source"
mkdir -p "$W/srcpkg/$ID-sources/upstream" "$W/srcpkg/$ID-sources/experience-ui-apps"
cp -R "$W"/src/. "$W/srcpkg/$ID-sources/upstream/"
( cd "$REPO" && tar -cf - twrp/inetrec/apps scripts/inetrec/build-apps.sh scripts/inetrec/keys \
    scripts/inetrec/make-test-clip.sh tests/twrp/fixtures/rvplay ) \
  | ( cd "$W/srcpkg/$ID-sources/experience-ui-apps" && tar -xf - )
# rvplay's object files, font header, FFmpeg configure line and RELINK.txt (LGPL-2.1 section 6)
cp -R "$W/rv/relink" "$W/srcpkg/$ID-sources/experience-ui-apps/relink"
( cd "$W/srcpkg" && find "$ID-sources" -print | LC_ALL=C sort > "$W/slist" \
    && tar --format=ustar --no-recursion --owner=0 --group=0 --numeric-owner --mtime="@$EPOCH" \
         -cf "$OUT/$ID-sources.tar" -T "$W/slist" )

cat > "$OUT/apps.lock" <<EOF
format=1
status=published
version=$BUNDLE_VERSION
name=$ID.tar.xz
url=https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/jkm-lx2-recovery-apps/$ID.tar.xz
bytes=$bytes
sha256=$sha
unpacked_bytes=$unpacked
EOF
log "bundle $ID.tar.xz: $bytes bytes (unpacked $unpacked), sha256 $sha"
log "lines for scripts/inetrec/apps.lock:"
cat "$OUT/apps.lock" >&2
ls -la "$OUT" >&2

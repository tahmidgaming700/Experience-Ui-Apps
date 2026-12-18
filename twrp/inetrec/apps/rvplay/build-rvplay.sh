#!/bin/sh
#
# Builds rvplay, the video player of the Internet Recovery "Recovery Apps" (JKM-LX2, unofficial),
# from already unpacked, pinned sources. Called by scripts/inetrec/build-apps.sh (static arm64,
# in the Alpine container); also usable on a PC for the tests (native, not for the phone).
#
#   build-rvplay.sh FFMPEG_SRC TINYALSA_SRC FONT_DIR WORK OUT [static]
#
#   FFMPEG_SRC    unpacked ffmpeg-7.1.1 (sha256-pinned by the caller)
#   TINYALSA_SRC  unpacked tinyalsa-2.0.0 (sha256-pinned by the caller)
#   FONT_DIR      DejaVu fonts 2.37 TTF directory (DejaVuSans.ttf, DejaVuSans-Bold.ttf)
#   WORK          build directory (FFmpeg is built once into WORK/ffmpeg; delete it to rebuild)
#   OUT           the rvplay binary to write
#   static        link statically (the bundle); default: FFmpeg static, libc dynamic
#
# Environment: CC (cc), CFLAGS (-Os), OBJCOPY (objcopy), NM (nm), FREETYPE_CFLAGS / FREETYPE_LIBS
# (default: pkg-config freetype2) for the build-time font tool rvfont-gen, JOBS (nproc).
# FFmpeg's configure would also pick CFLAGS, CPPFLAGS and LDFLAGS up from the environment; it
# runs with them empty and gets CFLAGS only through --extra-cflags, so ffmpeg-configure.txt is
# the whole configuration.
#
# FFmpeg is configured as an LGPL-2.1-or-later build (no --enable-gpl, --enable-version3 or
# --enable-nonfree), with only what rvplay needs: no programs, no network, no protocols, no
# external libraries, no devices or filters. WORK/ffmpeg-configure.txt records the exact line.
# tinyalsa's pcm_hw.o gets its open() renamed to rva_dev_open (rvaudio.c): the player never opens
# a sound device itself, it only uses the one rapp-run opened and handed over.
# One repo patch is applied to FFmpeg first: ffmpeg-h264-without-hevc.patch (FFmpeg 7.1.1 does not
# link an H.264 decoder without the HEVC parts otherwise; the patch only adds an object file to
# the H.264 build, so HEVC stays out).
# WORK/relink/ keeps rvplay's object files, the generated font header and RELINK.txt, so the
# FFmpeg libraries can be replaced and rvplay linked again (LGPL-2.1 section 6); build-apps.sh
# puts them into the corresponding-source tar.
set -eu
FF=${1:?usage: build-rvplay.sh FFMPEG_SRC TINYALSA_SRC FONT_DIR WORK OUT [static]}
TA=${2:?}
FONTS=${3:?}
WORK=${4:?}
OUT=${5:?}
MODE=${6:-}
HERE=$(cd "$(dirname "$0")" && pwd)
FBKIT=$(cd "$HERE/../fbkit" && pwd)
CC=${CC:-cc}
CFLAGS=${CFLAGS:--Os}
OBJCOPY=${OBJCOPY:-objcopy}
NM=${NM:-nm}
JOBS=${JOBS:-$(nproc 2>/dev/null || echo 2)}
mkdir -p "$WORK"
WORK=$(cd "$WORK" && pwd)
FF=$(cd "$FF" && pwd)
TA=$(cd "$TA" && pwd)
FONTS=$(cd "$FONTS" && pwd)
log() { echo "[rvplay] $*" >&2; }

FFMPEG_CONFIGURE="--enable-static --disable-shared --disable-programs --disable-doc --disable-debug \
--disable-everything --disable-network --disable-autodetect --enable-small --enable-pthreads \
--disable-avdevice --disable-avfilter --enable-avcodec --enable-avformat --enable-swscale --enable-swresample \
--enable-demuxer=mov,matroska,mp3,ogg,wav \
--enable-decoder=h264,vp9,vp8,aac,opus,mp3float,vorbis,pcm_s16le,pcm_s24le,pcm_s32le,pcm_f32le,pcm_u8 \
--enable-parser=h264,vp9,vp8,aac,opus,mpegaudio,vorbis"
case " $FFMPEG_CONFIGURE " in
  *--enable-gpl*|*--enable-nonfree*|*--enable-version3*|*--enable-protocol*|*--enable-network*)
    log "the FFmpeg configuration must stay LGPL-2.1 and offline"; exit 1 ;;
esac

# the one repo patch to FFmpeg (link H.264 without HEVC; no code change), applied once
FFPATCH="$HERE/ffmpeg-h264-without-hevc.patch"
if ! grep -q 'h264_sei.o h2645_sei.o aom_film_grain.o' "$FF/libavcodec/Makefile"; then
  patch -s -p1 -d "$FF" < "$FFPATCH" || { log "cannot apply $FFPATCH"; exit 1; }
fi

P="$WORK/ffmpeg"
if [ ! -f "$P/.built" ]; then
  log "FFmpeg (LGPL-2.1-or-later, decoders only)"
  rm -rf "$WORK/ffmpeg-build" "$P"
  mkdir -p "$WORK/ffmpeg-build"
  # shellcheck disable=SC2086
  FF_CFLAGS=$CFLAGS
  ( cd "$WORK/ffmpeg-build" && CFLAGS="" CPPFLAGS="" LDFLAGS="" \
      "$FF/configure" --prefix="$P" --cc="$CC" --extra-cflags="$FF_CFLAGS" \
      $FFMPEG_CONFIGURE > "$WORK/ffmpeg-configure.log" 2>&1 ) \
    || { tail -n 30 "$WORK/ffmpeg-configure.log" >&2; log "FFmpeg configure failed"; exit 1; }
  grep -q '^License: LGPL version 2.1 or later' "$WORK/ffmpeg-configure.log" \
    || { log "FFmpeg is not configured as LGPL 2.1 or later"; exit 1; }
  ( cd "$WORK/ffmpeg-build" && make -s -j"$JOBS" >/dev/null && make -s install >/dev/null )
  touch "$P/.built"
fi
{ echo "# FFmpeg 7.1.1 with twrp/inetrec/apps/rvplay/ffmpeg-h264-without-hevc.patch applied (patch -p1),"
  echo "# configured with CFLAGS, CPPFLAGS and LDFLAGS empty in the environment:"
  printf 'CFLAGS= CPPFLAGS= LDFLAGS= configure --prefix=<prefix> --cc=%s --extra-cflags='"'"'%s'"'"' %s\n' \
    "$CC" "$CFLAGS" "$(echo "$FFMPEG_CONFIGURE" | tr -s ' ')"; } > "$WORK/ffmpeg-configure.txt"

log "font bitmaps (rvfont-gen, DejaVu Sans)"
R="$WORK/relink"
rm -rf "$R"
mkdir -p "$R"
FT_CFLAGS=${FREETYPE_CFLAGS:-$(pkg-config --cflags freetype2)}
FT_LIBS=${FREETYPE_LIBS:-$(pkg-config --libs freetype2)}
# shellcheck disable=SC2086
"$CC" -O2 $FT_CFLAGS -o "$WORK/rvfont-gen" "$HERE/rvfont-gen.c" $FT_LIBS
"$WORK/rvfont-gen" "$R/rvfont.h" "small=$FONTS/DejaVuSans.ttf:32" "body=$FONTS/DejaVuSans.ttf:42" \
  "title=$FONTS/DejaVuSans-Bold.ttf:62"

log "rvplay"
TAS="$TA/src"
for f in limits mixer pcm pcm_hw mixer_hw; do
  # shellcheck disable=SC2086
  "$CC" $CFLAGS -Wall -I"$TA/include" -c -o "$R/tinyalsa-$f.o" "$TAS/$f.c"
done
# the playback device only through rapp-run's descriptor (rvaudio.c rva_dev_open)
opens=$("$NM" -u "$R/tinyalsa-pcm_hw.o" | awk '{ print $NF }' | grep -E '^(open|open64|__open_2|__open64_2)$' || true)
[ "$(echo "$opens" | grep -c .)" = 1 ] || { log "tinyalsa pcm_hw.o: expected one open call, got: $opens"; exit 1; }
"$OBJCOPY" --redefine-sym "$opens=rva_dev_open" "$R/tinyalsa-pcm_hw.o"
undef=$("$NM" -u "$R/tinyalsa-pcm_hw.o" | awk '{ print $NF }')
case " $(echo "$undef" | tr '\n' ' ') " in
  *" rva_dev_open "*) ;;
  *) log "tinyalsa pcm_hw.o does not call rva_dev_open"; exit 1 ;;
esac
if echo "$undef" | grep -Eq '^(open|open64|__open_2|__open64_2|openat|openat64)$'; then
  log "tinyalsa pcm_hw.o still opens files itself"; exit 1
fi
W="-Wall -Wextra -Werror -Wno-unused-parameter -Wno-missing-field-initializers"
# shellcheck disable=SC2086
"$CC" $CFLAGS $W -I"$P/include" -I"$TA/include" -I"$FBKIT" -I"$HERE" -c -o "$R/rvplay.o" "$HERE/rvplay.c"
# shellcheck disable=SC2086
"$CC" $CFLAGS $W -I"$HERE" -c -o "$R/rvdraw.o" "$HERE/rvdraw.c"
# shellcheck disable=SC2086
"$CC" $CFLAGS $W -I"$HERE" -I"$R" -x c -c -o "$R/rvfont.o" "$R/rvfont.h"
# shellcheck disable=SC2086
"$CC" $CFLAGS $W -I"$TA/include" -I"$HERE" -c -o "$R/rvaudio.o" "$HERE/rvaudio.c"
# shellcheck disable=SC2086
"$CC" $CFLAGS -Wall -I"$FBKIT" -c -o "$R/fbkit.o" "$FBKIT/fbkit.c"
LINK_STATIC=""
[ "$MODE" = static ] && LINK_STATIC="-static"
LIBS="-lavformat -lavcodec -lswscale -lswresample -lavutil -lpthread -lm"
# shellcheck disable=SC2086
"$CC" $LINK_STATIC -Wl,--gc-sections -o "$OUT" "$R"/*.o -L"$P/lib" $LIBS
cat > "$R/RELINK.txt" <<EOF
Relinking rvplay with other FFmpeg libraries (LGPL-2.1 section 6)

rvplay is MIT-licensed (twrp/inetrec/apps/rvplay in this source tar) and statically linked with
the FFmpeg 7.1.1 libraries libavformat, libavcodec, libswscale, libswresample and libavutil
(LGPL-2.1-or-later), with tinyalsa 2.0.0 (BSD-3-Clause) and musl libc (MIT).

This directory holds rvplay's own object files as built for the bundle (*.o; tinyalsa-pcm_hw.o
already has its open() renamed to rva_dev_open, see build-rvplay.sh) and the generated font
header (rvfont.h). To use a modified FFmpeg:

1. unpack FFmpeg 7.1.1 (upstream/ffmpeg-7.1.1.tar.xz, or your modified copy) and apply
   twrp/inetrec/apps/rvplay/ffmpeg-h264-without-hevc.patch first (patch -p1; without it the
   H.264 decoder does not link in this configuration);
2. configure and build it for the same target with exactly the line in ffmpeg-configure.txt
   (with CFLAGS, CPPFLAGS and LDFLAGS empty in the environment), then "make install" into a
   prefix <P>;
3. link:
   $CC $LINK_STATIC -Wl,--gc-sections -o rvplay *.o -L<P>/lib $LIBS
   (or rebuild everything from source with twrp/inetrec/apps/rvplay/build-rvplay.sh).
EOF
cp "$WORK/ffmpeg-configure.txt" "$R/ffmpeg-configure.txt"
log "built $OUT ($(wc -c < "$OUT") bytes)"

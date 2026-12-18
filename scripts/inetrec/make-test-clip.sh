#!/bin/sh
#
# Makes the tiny test clips of the Internet Recovery video player (rvplay), committed to the
# repository in tests/twrp/fixtures/rvplay/:
#
#   bars-vp9-opus.webm            320x180, 2 s, 10 fps, VP9 + Opus (WebM)       the main clip
#   bars-h264-aac.mp4             320x180, 2 s, 10 fps, H.264 + AAC (MP4)
#   bars-portrait-vp8-vorbis.webm 192x320, 2 s, 10 fps, VP8 + Vorbis (WebM), upright
#   upright-1080x1920-h264.mp4    1080x1920, 0.3 s, H.264, no sound (an upright phone video)
#   bars-vp8-flac.mkv             320x180, 1 s, VP8 + FLAC (8 kHz mono, Matroska): sound this player
#                                 cannot decode (it plays the picture without it)
#   tone.mp3, tone.opus, tone.wav sound only: MP3, Opus (Ogg) and 8 kHz mono WAV
#   tone-change.mp3               sound only, 44.1 kHz stereo then 22.05 kHz mono (the format
#                                 changes midway)
#
# Every clip is made here from nothing but generated colour bars and a generated tone (no
# third-party footage or sound). They are the project's own work, MIT like the rest of rvplay.
# The encoders (libvpx, libopus, libvorbis, libmp3lame, x264, FFmpeg's own AAC and FLAC) are only
# used to make these test files; none of them is in the bundle (rvplay only decodes).
#
#   scripts/inetrec/make-test-clip.sh [ffmpeg]
#       (an ffmpeg with libvpx, libopus, libvorbis, libmp3lame and libx264)
#
# The picture: four bars of equal width, from left to right red, green, blue and white. The
# sound: a quiet 440 Hz tone. build-apps.sh (rvplay --selftest and --probe on each clip, on a
# fake framebuffer) and tests/twrp/test_recovery_videos.py check the bars' colours after
# decoding and scaling.
set -eu
FFMPEG=${1:-ffmpeg}
DIR=$(cd "$(dirname "$0")/../.." && pwd)/tests/twrp/fixtures/rvplay
mkdir -p "$DIR"

ff() { "$FFMPEG" -nostdin -hide_banner -loglevel error -y "$@"; }
# bars WIDTH HEIGHT RATE SECONDS: the lavfi inputs and filter of four vertical bars (label [v])
bars() {
  w=$(($1 / 4))
  for c in red lime blue white; do
    printf -- '-f\nlavfi\n-i\ncolor=c=%s:s=%sx%s:r=%s:d=%s\n' "$c" "$w" "$2" "$3" "$4"
  done
}
tone() { printf -- '-f\nlavfi\n-i\nsine=frequency=440:sample_rate=%s:duration=%s\n' "$1" "$2"; }
EXACT="-map_metadata -1 -fflags +bitexact -flags:v +bitexact -flags:a +bitexact"
# x264 writes its version and settings into the stream (SEI): removed, so the clip does not
# depend on the x264 build
X264="-c:v libx264 -preset veryslow -crf 12 -pix_fmt yuv420p -x264-params threads=1 -bsf:v filter_units=remove_types=6"
STEREO="volume=0.2,aformat=channel_layouts=stereo"

make() { # OUT, then ffmpeg arguments (newline separated inputs from bars/tone first)
  out=$1; shift
  ff "$@" "$DIR/$out"
  ls -l "$DIR/$out"
}

old_ifs=$IFS
IFS='
'
# shellcheck disable=SC2046,SC2086
make bars-vp9-opus.webm $(bars 320 180 10 2) $(tone 48000 2) \
  -filter_complex "[0][1][2][3]hstack=inputs=4,format=yuv420p[v];[4]${STEREO}[a]" \
  -map "[v]" -map "[a]" -c:v libvpx-vp9 -lossless 1 -row-mt 0 -g 10 -c:a libopus -b:a 32k \
  $(echo "$EXACT" | tr ' ' '\n')
# shellcheck disable=SC2046,SC2086
make bars-h264-aac.mp4 $(bars 320 180 10 2) $(tone 48000 2) \
  -filter_complex "[0][1][2][3]hstack=inputs=4,format=yuv420p[v];[4]${STEREO}[a]" \
  -map "[v]" -map "[a]" $(echo "$X264" | tr ' ' '\n') -g 10 -c:a aac -b:a 48k \
  $(echo "$EXACT" | tr ' ' '\n')
# shellcheck disable=SC2046,SC2086
make bars-portrait-vp8-vorbis.webm $(bars 192 320 10 2) $(tone 44100 2) \
  -filter_complex "[0][1][2][3]hstack=inputs=4,format=yuv420p[v];[4]${STEREO}[a]" \
  -map "[v]" -map "[a]" -c:v libvpx -b:v 400k -crf 4 -qmin 0 -qmax 10 -g 10 -c:a libvorbis -q:a 0 \
  $(echo "$EXACT" | tr ' ' '\n')
# shellcheck disable=SC2046,SC2086
make upright-1080x1920-h264.mp4 $(bars 1080 1920 10 0.3) \
  -filter_complex "[0][1][2][3]hstack=inputs=4,format=yuv420p[v]" \
  -map "[v]" $(echo "$X264" | tr ' ' '\n') $(echo "$EXACT" | tr ' ' '\n')
# shellcheck disable=SC2046,SC2086
make bars-vp8-flac.mkv $(bars 320 180 10 1) $(tone 8000 1) \
  -filter_complex "[0][1][2][3]hstack=inputs=4,format=yuv420p[v];[4]volume=0.2[a]" \
  -map "[v]" -map "[a]" -c:v libvpx -b:v 300k -crf 4 -qmin 0 -qmax 10 -g 10 -c:a flac \
  $(echo "$EXACT" | tr ' ' '\n')
# shellcheck disable=SC2046,SC2086
make tone.mp3 $(tone 44100 1) -af "$STEREO" -c:a libmp3lame -b:a 32k -write_xing 0 -id3v2_version 0 \
  $(echo "$EXACT" | tr ' ' '\n')
# the sound changes midway (44.1 kHz stereo, then 22.05 kHz mono: two MP3 streams one after the
# other, as a joined file can be): the player must set its resampler up again
# shellcheck disable=SC2046,SC2086
ff $(tone 44100 0.5) -af "$STEREO" -c:a libmp3lame -b:a 32k -write_xing 0 -id3v2_version 0 \
  $(echo "$EXACT" | tr ' ' '\n') "$DIR/.a.mp3"
# shellcheck disable=SC2046,SC2086
ff $(tone 22050 0.5) -af "volume=0.2" -ac 1 -c:a libmp3lame -b:a 16k -write_xing 0 -id3v2_version 0 \
  $(echo "$EXACT" | tr ' ' '\n') "$DIR/.b.mp3"
cat "$DIR/.a.mp3" "$DIR/.b.mp3" > "$DIR/tone-change.mp3"
rm -f "$DIR/.a.mp3" "$DIR/.b.mp3"
ls -l "$DIR/tone-change.mp3"
# shellcheck disable=SC2046,SC2086
make tone.opus $(tone 48000 1) -af "$STEREO" -c:a libopus -b:a 24k $(echo "$EXACT" | tr ' ' '\n')
# shellcheck disable=SC2046,SC2086
make tone.wav $(tone 8000 0.5) -af "volume=0.2" -c:a pcm_s16le $(echo "$EXACT" | tr ' ' '\n')
IFS=$old_ifs

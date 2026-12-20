# twrp/inetrec: Internet Recovery for JKM-LX2 (erecovery_ramdisk)

User documentation: [docs/releases/jkm-lx2-internet-recovery.md](../../docs/releases/jkm-lx2-internet-recovery.md).
Unofficial, not tested on a phone.

## Layout

| Path | What |
|---|---|
| `patches/0004-gui-runapp.patch` | TWRP GUI action `runapp <id>` (applied after 0003): lends the screen to a Recovery App and takes it back. Main thread only, refused while any action or operation runs; forks `/inetrec/bin/busybox sh /inetrec/bin/inetrec app <id>` (fixed argv and environment, own session, every other fd closed, output to `/tmp/inetrec/app.log` 0600) and waits; Power held 3 s kills the app's process group; then restores the framebuffer mode (`FBIOPUT_VSCREENINFO`, FORCE), reopens input (`ev_exit`/`ev_init`, touch state reset), unblanks and redraws. Result in `tw_inetrec_app_rc` |
| `apps/fbkit/` | MIT. `fbkit.c/.h`: fbdev + evdev access for apps (inherited fds, input chosen by capability bits, no grab; protocol A/B touch; Power = quit). `rapp-run.c`: the static launcher (fixed app table, refuses unless run as root on root-owned, non-writable files; opens fb and input, then `setgroups({3003})`, `setresgid/setresuid(10000)`, checks it cannot regain root, `no_new_privs`, rlimits, clean environment, `execve`). `fbprobe.c`: a screen/touch test app |
| `apps/netsurf/` | GPL-2.0 patches for NetSurf 3.11: `libnsfb-linux-surface.patch` (surface "linux" on fbkit) and `netsurf-recovery.patch` (touch mode, keyboard fixes, no `file:` fetcher, no certificate override, http/https only, `dns_servers` option for c-ares); `start.html`, the local start page |
| `patches/0003-gui-exportvar-importvar.patch` | TWRP GUI actions `exportvar`/`importvar`: copy a `tw_inetrec_*` variable to `/tmp/inetrec/vars/<name>` (0600) and read `<name>.out` back, so user input never reaches a shell command line or recovery.log |
| `theme/inetrec.xml` | The pages: the "Recovery Utilities" home `main2` (top bar with title, Startup menu, network, battery and clock; one card of rows), Disk tools, Restore from backup, Network, Repair and diagnostics, Wi-Fi, build list, confirmations, updater screen. Templates `inetrec_frame` (wallpaper + top bar + navbar) and `inetrec_window` (the card). TWRP's own home page is renamed `twrp_main` ("Classic TWRP") |
| `theme/images/`, `theme/fonts/`, `theme/assets.json` | Generated wallpaper, card, icons and the Inter subset (committed). `assets.json` lists every file with size and sha256 and the generator's Pillow/fontTools versions; `pack_inetrec.py` refuses files that do not match it, and the total is capped at 400 KiB |
| `ramdisk/inetrec/bin/inetrec` | The engine (POSIX sh, run by busybox): Wi-Fi/USB, DHCP, clock, manifests, download + verify, kernel repair, diagnostics (network + hardware report), read-only partition info (`disk_info`), disconnect (`net_down`) |
| `ramdisk/inetrec/lib/builds.jq` | Manifest (schema 1 and 2) to build-list TSV; refuses anything it cannot check |
| `ramdisk/inetrec/lib/guide.jq` | The Help guide (format 1): check, topic list, one topic as display lines; the same rules as `scripts/inetrec/guide_contract.py` |
| `ramdisk/inetrec/etc/guide.json`, `etc/help.conf` | The guide built into the image (a copy of the website's `public/recovery/guide.json`) and the address of the live one |
| `ramdisk/inetrec/etc/udhcpc.script` | DHCP hook (address, route, DNS into `/tmp/inetrec`) |
| `ramdisk/init.inetrec.rc` | Boot service: clears a `boot-erecovery` misc command only |
| `ramdisk/inetrec/licenses/` | Licence texts not already in `/licenses` (including `Inter-OFL-1.1.txt`) |
| `branding/logo.png` | The updater-screen logo (Experience mark, `scripts/twrp/skin.py draw_mark`) |

Look: `scripts/inetrec/ui_assets.py build --inter DIR` redraws `theme/images` and
`theme/fonts` (Pillow; palette from `scripts/twrp/skin.py`; icons are simple shapes drawn in
code). The font is Inter 4.0 from Debian `fonts-inter` (OTF files pinned by sha256), cut to
Latin-1 and punctuation and converted to TrueType outlines with fontTools (TWRP's FreeType build
reads TrueType). `ui_assets.py check` compares the committed files with `assets.json` and,
when the recorded Pillow/fontTools versions are installed, regenerates them and compares the
bytes. The build workflow installs exactly those versions (hash-pinned,
`scripts/inetrec/ui-assets-requirements.txt`) and `fonts-inter` in a venv and runs
`ui_assets.py check --strict --inter /usr/share/fonts/opentype/inter`, where any skipped
comparison is a failure, so every committed picture and font is proven to come from the generator.
`scripts/inetrec/preview_inetrec.py TWRES OUTDIR` draws PC sketches of the pages (layout only;
not screenshots of a phone). "Web browser" opens the `inetrec_web` page and "Videos" the
`inetrec_videos` page (both below).

Tools (`curl`, `wpa_supplicant`, `wpa_cli`, `wpa_passphrase`, `jq`, `busybox`, CA bundle) are
built by `scripts/inetrec/build-tools.sh` (static arm64, Alpine 3.20, pinned sources) and added
by `scripts/inetrec/pack_inetrec.py`, which also generates the step zips
`/inetrec/engine/<step>.zip` (their update-binary runs `inetrec zip <step>`, so long steps get
TWRP's console and progress bar through the normal `flash` action).

## Rules the code keeps

- An OS zip is installed only after its size and SHA-256 equal the manifest's, checked after the
  download and again as the first zip of the install batch (`verify` step). A mismatch deletes
  the file.
- Downloads (manifests and zips) come only from this repository's release URLs; GitHub's
  redirect is followed by hand (`--max-redirs 0`) and only to GitHub's download hosts.
- The details page always shows the manifest's `boot_tested`, the data rule and, when the
  kernel partition is not the stock kernel, a Repair kernel warning for Android 12/13 builds.
- Erasing needs the typed word `ERASE`. The theme passes what was typed to the engine through
  `exportvar`, and the download step checks the word again before it starts.
- Threaded TWRP actions (`flash`, `wipe`, `cmd`) start only from a tap or Enter; actions that
  run at the end of an operation only change page (TWRP runs one threaded batch at a time).
  `pack_inetrec.py` checks this (`thread_check`).
- The list selections (`tw_inetrec_buildsel`, `tw_inetrec_netsel`) are emptied before their
  list page opens, so tapping the same entry again always opens it.
- A WPA3 password is the only secret written as plain text (`/tmp/inetrec/wpa.conf`, RAM,
  0600), and only until the connection attempt ends.
- The home page leads to every TWRP page it promises (Restore, Backup, Wipe, Advanced Wipe,
  Format Data, Mount, Terminal, Copy log, Reboot, Classic TWRP) and restarts only through
  TWRP's `rebootcheck` page (as TWRP's Reboot list: it restarts at once when an installed
  system is found and asks for a swipe only when none is found); no page of its own calls `reboot`, `wipe` or `flash`
  outside the step/install pages, and every one has a Back key. `scripts/twrp/twres_validate.py`
  checks this (`inetrec_contract`). The Startup menu rows close the overlay before opening a page.
  Back on TWRP's own pages follows TWRP's page tree (Advanced Wipe/Format Data -> Wipe,
  Terminal/Copy log -> Advanced); Home and the title bar return to Recovery Utilities.
- `disk_info` only reads (`/proc/partitions`, `/proc/mounts`, by-name links, `df`); `net_down`
  stops only the `wpa_supplicant` and the address/route this engine set up.
- `pack_inetrec.py check` refuses an image with less than 2 MiB spare in `erecovery_ramdisk`, a
  theme asset that differs from the repository, a missing Inter licence, or third-party product
  names in the theme or engine text (`branding_problems`: a short denylist of other vendors' OS,
  app and font names, whole words; the disclaimer sentence of the user documentation and the
  standard `META-INF/com/google/android` zip paths are allowed).
- Public images use `branding/logo.png` (`pack_inetrec.py check --default-logo`). For a personal
  copy with another logo: `pack_inetrec.py relogo IN.img OUT.img --logo FILE`.

## Recovery Apps (web browser, video player)

Not tested on a phone. The browser is not in the image: it is a separate bundle,
`recovery-apps-v<N>-<sha12>.tar.xz` on the pre-release `jkm-lx2-recovery-apps`, built by
`.github/workflows/jkm-lx2-recovery-apps.yml` with `scripts/inetrec/build-apps.sh` (Alpine
container pinned by digest; every source tarball pinned by sha256 (taken from upstream, or from
Alpine's distfiles mirror only when that copy has the same sha256; `.json` records which), curl
also by its GPG signature with the key in `scripts/inetrec/keys/`; musl is Alpine's package and
its exact Alpine recipe and patches, from the aports commit recorded in the package and checked
against the recipe's sha512sums, go into the sources; static arm64, no build paths; gates: libcurl with c-ares and
mbedTLS and only http/https, no links/devices/setuid bits, a licence for every component, at
most 12 MiB). Next to each bundle: `.json` (versions, sizes, sha256 of every file),
`-LICENSES.txt` and `-sources.tar` (corresponding source). Publishing only adds files
(`scripts/ci/publish-assets-addonly.sh`): a published asset is never replaced or deleted,
because images that are already out pin it.

The image pins one bundle in `scripts/inetrec/apps.lock` (committed; copied to
`/inetrec/etc/apps.lock`; `pack_inetrec.py` checks it is the repository file and well formed;
`pack_inetrec.py apps-lock --fetch` downloads the pinned bundle and checks size and SHA-256).
`status=unpublished` (now) names nothing: the image builds without the bundle and the Web
browser page says *Download the browser first: not published yet*. Release order:

1. run the Recovery Apps workflow with `publish` on; its job summary prints the `apps.lock` lines;
2. commit them to `scripts/inetrec/apps.lock` and run the Internet Recovery workflow with
   `publish` on.

Engine (`inetrec`): `apps_get` (step zip) checks the free memory, takes a matching copy from
`InternetRecovery/` on the microSD card only after its copy in RAM matched the pin (else
downloads with `--max-filesize`, `--max-redirs 0`, the redirect checked by hand as for OS zips),
checks size and SHA-256, checks the listing (only files and directories under `root/`, no hard
links, no setuid/setgid/sticky bits, safe names, total size within the pin), unpacks into a
sized tmpfs `/tmp/rapps` (0755, nosuid, nodev; no fallback: without that tmpfs nothing is
downloaded), refuses anything that is not a directory or a file with one link before it owns
it by root and removes group/other write, requires `.recovery-apps/version`, remounts it
read-only (and checks that it is) and records the SHA-256 in `/tmp/inetrec/apps-ok`. Neither
`apps_get` nor `app` goes on while a process of the app user (uid 10000) is alive. `app <id>`
(run by `runapp`, fixed table `browser`, `fbprobe`) refuses unless that record matches the pin,
first writes a message for this run into `tw_inetrec_err` (so the page afterwards never shows an
older one), recreates the app's home
`/tmp/rapps-home` (10000:10000, 0700) with NetSurf's `Choices` (start page or the typed
address/search, DNS servers from DHCP, the image's CA bundle, no JavaScript, no disc cache,
fonts from the bundle), sets `oom_score_adj` 1000 and runs the bundle's `rapp-run`, which
drops root before the browser starts (uid/gid 10000, only the `inet` group, no capabilities,
`NO_NEW_PRIVS`, at most 8 processes, address space = free memory minus 512 MiB within
256 MiB..1 GiB, every other fd closed); its exit code becomes the text on the page. The typed
text reaches the engine through `exportvar`, never a command line. After the app ends, `runapp`
kills every process of uid 10000 (a helper that drops to that uid, checks it has no
capabilities left and sends SIGKILL to -1) until `/proc` shows none, so an app that left its
process group cannot keep the screen or the touch panel; if one stays, the page says to restart
the recovery and no app starts again (`tw_inetrec_app_left`). `rapp-run --reap` does the same
for the engine.

## Videos (phase 3)

Not tested on a phone. The video player `rvplay` (`twrp/inetrec/apps/rvplay`, MIT) is in the
Recovery Apps bundle from **v2** on (`bin/rvplay`); a bundle without it (v1) makes the Videos page
say *Update the recovery: the video player is not in this download yet.* It is a static
program on the FFmpeg 7.1.1 libraries (sha256-pinned tarball; an LGPL-2.1-or-later build:
`--disable-everything --enable-small --disable-network --disable-programs --disable-autodetect`,
no `--enable-gpl`/`--enable-version3`/`--enable-nonfree`; demuxers MP4/MOV, Matroska/WebM, MP3,
Ogg, WAV; decoders H.264, VP9, VP8, AAC, Opus, MP3, Vorbis, PCM; no HEVC; swscale, swresample;
one build patch, `ffmpeg-h264-without-hevc.patch`, adds an object file so H.264 links without
HEVC) and tinyalsa 2.0.0 (BSD-3-Clause). It draws through fbkit (letterboxed, fonts rendered at
build time from DejaVu by `rvfont-gen`), decodes in its own thread (4 decoder threads), drops
late frames (non-reference ones first when far behind) and keeps time by the sound clock or the
wall clock. Its own file list: the microSD card's `InternetRecovery/media` and the downloads in
memory (`/tmp/inetrec/media`), files `.mp4 .m4v .mov .mkv .webm .mp3 .ogg .opus .m4a .wav` with
simple names (letters, digits, space and `._()+,-`; others are counted as "not listed"), pictures
up to 1920x1088 either way round (an upright 1080x1920 phone video plays; 4K does not). A video
whose sound this build cannot decode (AC-3, DTS, FLAC, ...) plays without sound. Touch: tap a
file to play; tap the picture for the paused overlay (back to the list, play/pause, a seek bar to
drag; with sound, volume); **Power** closes the player.

Sound: **muted by default** ("No sound in recovery"); a sound-only file is refused with that
message (and `video_get` deletes a downloaded sound-only file while there is no sound). Sound is
used only when the image carries `/inetrec/etc/mixer-jkm.txt` (committed at
`twrp/inetrec/ramdisk/inetrec/etc/mixer-jkm.txt`; **none is shipped**: no mixer route is
guessed), the phone has a playback PCM in `/dev/snd`, and `rapp-run mixer --check` (uid 10000
with the `audio` group, never with media) finds every control the file names, exactly, with
values within the file's volume cap (at most 70 %). The file format: `card=N`, `device=N`,
`volume_cap=1..70`, `set <exact control name>=<value>`. The diagnostics files list
`/proc/asound`, `/dev/snd` and, once the bundle is downloaded, every mixer control name, so a
mixer file can be written from a real hardware report later.

Requirements the sound path already meets (kept for when a mixer file ships): the process that
parses untrusted media never holds the `audio` group. The engine sets the mixer through `rapp-run
mixer --apply` (`rvplay --mixer-apply`, uid 10000 + `audio`, no media), which prints the old
values; the engine keeps them root-only in `/tmp/inetrec/mixer.saved` and puts them back with
`rapp-run mixer --restore` after the player ends, however it ends (crash, Power, the reaper), and
before the next start if an earlier run could not. A restore only sets controls the mixer file
names, to values each control allows. The player gets the one playback device that `rapp-run`
opened as root (`/dev/snd/pcmC<card>D<device>p` from the file, a character device, `O_NOFOLLOW`,
non-blocking) as a descriptor (`RAPP_PCM_FD`), and no group: tinyalsa's `pcm_hw.o` is linked with
its `open()` renamed to `rva_dev_open` (objcopy in `build-rvplay.sh`), which only hands out a copy
of that descriptor. The software volume is capped by the file's `volume_cap`.

Launcher (`rapp-run`, fixed table): `videos [--sd] [--audio]` opens the framebuffer and input
like the browser, and the media files itself as root, read-only, without reading them: only the
two fixed folders, every path component with `O_NOFOLLOW`, plain files only (checked before and
after the open, same inode), the name rules above, at most 40 files, memory first; they reach
the player as fds (`RAPP_MEDIA_FDS`, `RAPP_MEDIA_NAMES`, `RAPP_MEDIA_SKIPPED`). The player gets
**no** supplementary group at all (no network; with `--audio` only the playback device's fd, see
above), at most 24 processes/threads; everything else as for the browser (uid/gid 10000, no
capabilities, `NO_NEW_PRIVS`, memory limit, clean environment). `probe` runs `rvplay --probe-fd
0` on a plain file given as standard input (no screen, no group); `mixer [--check | --apply |
--restore]` lists the mixer controls / checks, sets or sets back the mixer file's controls (group
`audio`; `--restore` reads a plain file on stdin). `probe` and `mixer` are never started from the
theme.

Engine: `app videos` (from `runapp`) passes `--sd` when the card is mounted and `--audio` only as
described above. `video_get` (step zip; the link comes from the input page through `exportvar
tw_inetrec_vurl`) accepts one `https://` link (no user name, spaces, quotes or backslashes, at
most 2000 characters, as the input field); the link goes to curl in a root-only config file
(`-K`, with `globoff`: `[]` and `{}` are characters, never a pattern for many downloads), never on
a command line, with `--proto =https --proto-redir =https` (a redirect to `http` fails); curl's
messages are not logged (they would name the host, and the log goes into the diagnostics); it
saves to
`InternetRecovery/media` on the card (at most 4 GiB - 1 and the free space less 128 MiB) or,
without a card, into memory (at most 1 GiB and MemAvailable less 768 MiB, and what `/tmp` holds),
under a hidden `.download.part` name, stopped when it grows past the cap (sizes come from the
inode, never by reading the file); `InternetRecovery` and `InternetRecovery/media` must be real
folders (an ext4 card could hold symlinks: refused, never followed). Then the player's probe runs
**as uid 10000** through `rapp-run probe` (root never parses a media file; at most 4 KiB of its
output reach root) and the file is deleted unless the probe accepts it, by the player's own rules
(the picture decoder for a video; a sound-only file only while there is sound); the name is made
from the link (letters, digits, space and `._()+,-`, at most 80 characters) and the extension from
the probe. Video-site pages are HTML,
fail the probe and are deleted: no video-site extraction. `videos_remove` deletes the downloads
in memory (the card's files stay). Nothing from the microSD card is executed.

## Help and guide

Not tested on a phone. **Help and guide** (the last home row) shows the recovery guide: the copy
built into the image (`ramdisk/inetrec/etc/guide.json`, so Help works without a network) or, when
connected, the live copy on the website, `https://tahmidgaming700.github.io/lineageos-web-hub/recovery/guide.json`
(`etc/help.conf`; the website repository generates its human pages from the same file).

**Keep the built-in copy in sync.** `ramdisk/inetrec/etc/guide.json` must be a byte-identical copy
of the website's `public/recovery/guide.json` (repository `lineageos-web-hub`). Whenever the
website guide changes, copy it here before the next image is built and check it:
`cp ../lineageos-web-hub/public/recovery/guide.json twrp/inetrec/ramdisk/inetrec/etc/guide.json`,
then `python3 scripts/inetrec/guide_contract.py twrp/inetrec/ramdisk/inetrec/etc/guide.json` and
the tests. Keep the topic ids the error page opens (`wifi-problems`, `wifi`, `usb-network`,
`reinstall`, `download-checks`, `repair`, `disk-tools`, `browser`, `videos`, `troubleshooting`).

Format 1 (`scripts/inetrec/guide_contract.py`, used by `pack_inetrec.py` and the tests; the engine
checks the same rules with `lib/guide.jq`, and a test runs both on the same set of good and bad
files, so a file the Python check accepts is accepted on the phone): at most 96 KiB of ASCII JSON,
exactly one JSON document (nothing after it), `format` 1, `title`, `updated` (YYYY-MM-DD), `web` (the base address), 1..24
`topics` with a unique `id` (`[a-z0-9-]{1,32}`), `title` (at most 48), `summary` (at most 80),
`text` (at most 6000, paragraphs separated by a blank line, list items as `- item`) and `web`;
printable ASCII only (the font is a Latin subset); unknown keys are ignored, but nothing may be
nested deeper than 64 levels (the phone's jq refuses very deep files) and every number must be
finite and at most 1e300 in size (no NaN or Infinity). `format` other than 1 is refused.

Engine: `help_get` (step zip) reads the live copy once per connection (`help_refresh`, the
Refresh button, asks again): `https` only, also for redirects; the address goes to curl in a
root-only config file (`-K`, `globoff`), never on a command line; redirects are followed by hand
(`--max-redirs 0`, at most 3) and only to the same host and plain paths; 10 s to connect, 20 s in
all; `--max-filesize` 96 KiB and the download is cut after 96 KiB + 1 bytes whatever the server
sends. The file must be ASCII, hold one JSON document and pass `guide.jq`. On any failure the built-in copy is used and
the list page says so: *Showing the built-in guide (saved <date>). The online guide could not be
read: <reason>* (not connected, DNS, timeout, certificate or clock, HTTP code, another site,
larger than 96 KiB, not valid JSON, another format, the first broken rule). A failure on a
connection is not retried by Help until the connection changes or Refresh is tapped; a Refresh
that fails (also when not connected) keeps a copy read earlier. If the topics of an accepted
online copy cannot be listed, that copy is dropped and the built-in one is shown. Nothing from a guide is run, sourced or used as a path:
the list is `/tmp/inetrec/ui/help/NN  <title reduced to plain characters>` for TWRP's file list,
and a topic (`help-topic`, from the list; or the id the theme asks for) becomes `tw_inetrec_htitle`
and up to 60 display lines `tw_inetrec_hl01..hl60` (lines as written; when there are more,
sentences of a paragraph are joined, then blank lines dropped, then the rest joined into the last
line; at most 3900 characters each; no `%`, which TWRP would read as a variable, no control
characters). TWRP's text box keeps a line for every `<text>`, even an empty one, so the topic page
has one text box per 12 lines and shows the smallest that fits (`tw_inetrec_hsize`).

**Help for this** on the error page opens the topic the engine names for the failed step
(`tw_inetrec_errtopic`: `wifi-problems` while Wi-Fi starts, in a scan and in Connect; `wifi` for
the rest of Connect and Disconnect; `usb-network` after USB network; `reinstall` for the build list
and the download; `download-checks` for the last check; `repair` for the stock kernel and
diagnostics; `disk-tools` for partition info and a failed Format Data; `browser` and `videos` for
their downloads; else `troubleshooting`); a topic the guide lacks falls back to the part of its id
before `-`, then to `troubleshooting`. **Open on the website** starts the web browser (runapp, the
Recovery Apps download) with the topic id in its own variable, `tw_inetrec_helpopen` (every other
browser start sets it empty, so typed words such as `help:x` stay a search); the engine opens the
topic's `web` only when it is the guide's base address followed by `[a-z0-9._#-]` (no `..`), else
the base address.

## Wi-Fi start-up

Read from the stock JKM 9.1.0.373 firmware (`scripts/twrp/jkm_stock.py fetch`/`erecovery`; files
only parsed, never run): `erecovery_vendor` (= `recovery_vendor`) carries the Hi1102 firmware
(`/vendor/firmware/wifi_cfg`, `bfgx_and_wifi_cfg`, `bfgx_cfg` and the `cr4_asic.bin`,
`CPU_RAM_SCHED.bin`, `CPU_RAM_WBS.bin` they name) and `init.recovery.hi1102.rc`, but no
`cfg_jkm_*` board config; the stock kernel has the Hi110x driver built in (it creates `wlan0` at
boot; `wal_netdev_open` -> `wlan_pm_open` -> `firmware_download` runs when `wlan0` goes up). Huawei's
eRecovery (`/sbin/recovery`, from its strings) has a close-SELinux step, sets `wlan0` up with
`netcfg`, then starts `wpa_supplicant_hisi` with `nl80211` and `-ddd`, its control socket under
`/tmp/eRecovery/wifi`.

The engine (`wifi_start`): copies missing firmware/board-config files from the vendor partition
into the RAM `/vendor`, clears an rfkill soft block, stops an earlier wpa_supplicant of its own
that does not answer and removes its stale control socket, sets `wlan0` up itself (3 tries, error
kept; errors that waiting does not change, such as "No such device", are not retried), starts
`wpa_supplicant -B -d` (its exit code and stderr are kept; TWRP's update-binary pipe is closed for
the daemon so the step can end), and retries once (when SELinux was Enforcing, it first tries to
set it to Permissive; if the retry fails too, SELinux is set back to Enforcing). A failure names
the cause on the error page and prints a short report (chip, SELinux, `wlan0` result,
wpa_supplicant's own error, kernel lines) on the console; the Diagnostics file
(`InternetRecovery/diag-*-wpa.txt` on the microSD card) adds `ip link`, rfkill, `/proc/modules`,
SELinux denials, `/sys/hisys`, firmware listings and the wpa_supplicant output.

Safety: nothing is copied while Vendor is mounted in TWRP (then `/vendor` is a partition); the
vendor partition is mounted read-only (ext4 with `noload`, so no journal replay); an ini path
with `..` is ignored. wpa_supplicant prints a rejected config value in its parse errors at every
log level, so everything taken from its output for the screen, `inetrec.log` or the Diagnostics
file goes through `redact()` (quoted values of `Line N:` errors and any `psk=`/`password=`/
`passphrase=` line removed), and passwords with control characters are refused before
wpa_supplicant sees them.

## Tests

`python3 -m unittest discover -s tests/twrp -p 'test_inetrec.py' -v` (needs `jq` and `busybox`
on the PC for the engine tests; they run the engine against fake files, never a network).
They also check the home page rows and the Startup menu, the theme assets against
`assets.json` (both ways: nothing the theme loads is missing, nothing generated is unused), the
validator contract, the size gate, the branding denylist and a repository-wide check that the
desktop OS whose recovery inspired the layout is not named; a regeneration test of the images
runs only with the Pillow version recorded in `assets.json` (CI's `check --strict` always runs it).

`python3 -m unittest discover -s tests/twrp -p 'test_recovery_apps.py' -v`: fbkit against a
file framebuffer and FIFO input, the launcher (as root: uid/gid 10000, groups {3003}, no
capabilities, `no_new_privs`, rlimits, fds 0-5 only, clean environment; refusals for a writable
or foreign-owned app or home; with CAP_SETUID dropped from the bounding set it stops before
`exec`), the `runapp` block of patch 0004 compiled into a harness with fake TWRP objects
(refusals, environment, session, log, framebuffer restore, input reset, Power hold kills the
process group), the NetSurf patches' content, the engine's `apps_get`/`app` against fake bundles
(hostile listings, wrong size/SHA-256, low memory, microSD copy, redirect host) and the theme
and workflows. Optional: `TWRP_SRC=<android-11 tree>` applies 0003+0004,
`NETSURF_SRC=<netsurf-all-3.11>` applies the NetSurf patches, `RECOVERY_APPS_BUNDLE=<.tar.xz
from build-apps.sh>` runs the engine's checks on a real bundle.

`python3 -m unittest discover -s tests/twrp -p 'test_recovery_help.py' -v`: the guide contract
(the built-in copy, every rule, and that the Python validator and the engine accept the same files,
including joined documents, deep nesting and NaN/Infinity),
`help_get` against a fake curl (https-only flags, no address on the command line, same-host
redirects only, the 96 KiB cut, refusals with their reasons, one document only, network errors,
the built-in copy when offline, no retry on the same connection, Refresh, also offline, and an
online copy whose topics cannot be listed), topic loading (sanitised text, layout of long
topics, wanted and missing topics), the error page topic per step, the theme (entry points, the
topic text boxes, every text box with a font colour) and packing. `test_recovery_apps.py` checks
that `tw_inetrec_helpopen` opens only the guide's own website and that typed `help:` text is a search.

`python3 -m unittest discover -s tests/twrp -p 'test_recovery_videos.py' -v`: the FFmpeg
configuration (LGPL, offline, decoders, the recorded configure line, the relink steps), the v2
pins and gates in `build-apps.sh` and the workflow, no mixer file shipped; the launcher's
`videos`/`probe`/`mixer` (as root: read-only media fds, names and counts, no group for the player
even with sound, only the playback device as a non-blocking fd, `audio` only for `mixer`,
symlinked folders and devices not followed, at most 40 files, probe and restore only on a
plain-file stdin); the engine's `video_get` (https only, redirect to http refused, link never in
argv, `globoff`, no host names in the log, size caps on card and RAM, oversize downloads deleted,
sizes from the inode, symlinked card folders refused, names sanitised, probe failure deletes,
probe output limited, sound-only files refused while muted), `videos_remove`, `app videos` (muted
without a mixer file; `--audio` only after the exact-name check; the mixer set back after a
crash), the missing-player message, the diagnostics' sound lists, and the theme pages. Optional:
`RVPLAY=<native rvplay>` (`twrp/inetrec/apps/rvplay/build-rvplay.sh FFMPEG_SRC TINYALSA_SRC
FONT_DIR WORK OUT`) runs the player itself (every test clip probed and decoded with pixels checked
on a fake framebuffer, the file list from launcher fds, a video with undecodable sound played
muted, the playback-device hand-over, Power) and the real probe through `rapp-run` as uid 10000;
`RECOVERY_APPS_BUNDLE_V2=<v2 .tar.xz>` checks a real v2 bundle (player, licences, sources with the
relink files).

Test clips (`tests/twrp/fixtures/rvplay/`, 9 files, about 100 KB, all colour bars and a tone made
by `scripts/inetrec/make-test-clip.sh`, the project's own work): VP9/Opus WebM, H.264/AAC MP4,
upright VP8/Vorbis WebM, an upright 1080x1920 H.264 MP4, VP8 with FLAC sound (plays muted), MP3,
Opus, 8 kHz WAV, and an MP3 whose sound format changes midway. The bundle build
(`build-apps.sh`, in the container, on the freshly built `rvplay`) probes and self-tests every one
(expected verdicts, bars and black bars at the right pixels), checks the FFmpeg configuration in
`rvplay --version` (exact demuxers/decoders, no HEVC), and, as root, runs the `PlayerBinary` and
`Launcher` tests of this file on that binary (a skipped test fails the build).

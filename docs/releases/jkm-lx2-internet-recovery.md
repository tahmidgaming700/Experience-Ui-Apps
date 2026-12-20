# Internet Recovery for the Huawei Y9 2019 (JKM-LX2)

**Unofficial and experimental.** A recovery for the phone's `erecovery_ramdisk` partition that
can reinstall an operating system from the internet, in the style of desktop-OS internet
recovery and the Windows "cloud download" reinstall: connect to Wi-Fi, pick a build, it
downloads, checks and installs it. It is ExperienceTWRP (TWRP 3.7.0_11, built from source in
this repository) with its own "Recovery Utilities" home screen, network tools and a small
engine. The look (wallpaper, card, icons) is drawn for this project; the font is Inter (SIL
Open Font License 1.1). It is not a Huawei,
Google or TWRP product.

> **Not tested on a phone.** Nobody who made this image has run it on a JKM device. What was
> checked: the image layout and size, the ramdisk contents, the theme (static checks), and the
> download/verify/install scripts on a PC against fake files and the real manifests. Whether
> the phone boots it from `erecovery_ramdisk`, whether Wi-Fi comes up, and whether the touch
> screen works there are **all unknown**. Keep the backup described below and a PC with
> fastboot within reach.

Release: pre-release **`jkm-lx2-internet-recovery`** of this repository, file
`InternetRecovery-jkm-lx2.img` (with `SHA256SUMS`, licences, sources and check reports).

## What it does

The home screen, **Recovery Utilities**, is one card on a blurred wallpaper. A bar along the
top shows the title (tap it to come back home), a **Startup** menu, whether the network is
connected, the battery and the clock. The card lists:

- **Reinstall system**: reads the OTA manifests published in this repository
  (`pixel-experience-jkm-lx2.json`, `experience-ui-11-jkm-lx2.json`,
  `experience-ui-12-jkm-lx2.json`, release `ota`), shows every build for `jkm-lx2` (at most
  99) with its size, date, changelog, extra steps and whether it was **boot-tested** (the
  manifest's `boot_tested`; today every published build says *not boot-tested*), and says
  before anything happens whether installing it **keeps your data** or **erases the phone**:
  - *keeps data* only when the manifest says so and the installed system matches its
    conditions (Android version, Experience UI or not);
  - *erases the phone* (TWRP **Format Data**, the only safe wipe of this phone's encrypted
    `/data`) when the build needs it, when the installed system cannot be read, or when the
    manifest is in the older format that cannot say. You must type `ERASE` to go on.
  Builds the manifest marks in a way this recovery cannot handle are listed as "not supported"
  and cannot be installed.
  Unlike the updater app, it also offers builds whose `requires.from_sdk` does not include the
  installed Android version (a recovery is for phones that no longer start): those always
  erase the phone, and the details say that the app would not offer them. When the kernel
  partition does not hold the stock EMUI 9.1 kernel (PixelOS 14 replaces it), the details of
  every Android 12/13 or Experience UI build warn to run **Repair kernel** first.
- **Restore from backup**: TWRP's own Restore and Backup pages.
- **Disk tools**: TWRP's Wipe, Format Data, advanced wipe / repair / change file system of
  single partitions, Mount, and **Partition info**, a read-only list of the partitions (size
  and by-name link), mounted file systems and free space. Partition info changes nothing; the
  others are TWRP's normal pages with their normal confirmations.
- **Network**: **Wi-Fi** (scans, lists networks: WPA2/WPA3 personal or open, no
  enterprise/802.1X; asks for the password, connects, gets an address by DHCP and sets the
  clock from the network), **USB network** (USB tethering from another phone, or a USB
  Ethernet adapter, if Wi-Fi does not work) and **Disconnect** (stops the Wi-Fi this recovery
  started and removes the address and route it set; nothing else).
- **Repair and diagnostics**:
  - **Repair kernel**: writes the stock EMUI 9.1 kernel back (from `erecovery_kernel` when it is
    that exact kernel, else from a `backup-kernel-stock-*.img` on the microSD card). Type
    `KERNEL`.
  - **Save diagnostics**: saves network/Wi-Fi state and logs (no passwords) and a hardware
    report (memory, SELinux mode, display and input devices, sound cards, a few kernel config
    options, kernel version) to the microSD card. If Wi-Fi fails to start and a card is
    mounted, a report is saved automatically.
  - **Show the log** / **Copy the log**: the recovery log on screen, or TWRP's copy-log page.
- **Terminal**: TWRP's terminal.
- **Classic TWRP**: the normal ExperienceTWRP menus (backup, wipe, install, file manager...).
  Finishing an action there returns to this home screen.
- **Web browser**: a small web browser for reading help pages and searching the web from the
  recovery (see [Web browser](#web-browser) below). It is a separate download that is kept in
  memory only. Until its first bundle is published, the row says *Download the browser first:
  not published yet* and the page explains that it comes with a later update.
- **Videos**: plays video files from the microSD card and direct video links, without sound
  (see [Videos](#videos) below). The player comes with the same download as the browser, from
  its version 2 on; with an older download the page says to update the recovery.
- **Help and guide**: the recovery guide, also without a network (see
  [Help and guide](#help-and-guide) below).

**Startup** (top bar) opens a small menu: **Restart**, **Restart to recovery**, **Restart to
fastboot**, **Power off** and **More restart options**. Each one is handled by TWRP's own
`rebootcheck` step, the same as TWRP's Reboot menu: when an installed system is found it
restarts (or powers off) at once, and TWRP asks you to swipe to confirm only when it finds no
installed system. The menu is hidden while an operation is running.

Disk tools, Restore and Terminal open TWRP's own pages. **Home** (bottom bar) or a tap on the
title always returns to Recovery Utilities; TWRP's Back key on some of those pages goes to
TWRP's own parent page instead (for example Advanced Wipe and Format Data go back to Wipe,
Terminal and Copy log go back to Advanced).

Downloads go to `InternetRecovery/` on the **microSD card** (internal storage may be erased).
An interrupted download resumes where it stopped.

## How the download is checked

- Only HTTPS, TLS 1.2 or newer, certificates checked against the Mozilla CA list built into
  the image. TLS needs a sane clock, so when the clock is more than 5 minutes off it is set
  from the `Date` header of two servers (github.com and cloudflare.com) that must agree within
  2 minutes. That request is **plain HTTP** (no certificate can be checked before the clock is
  right), so someone controlling your network could move the clock, but only to a time
  between one day before this image was built and 10 years after. Certificates are still
  checked; the clock only decides whether an expired or not-yet-valid certificate is accepted.
- The manifests come from this repository's `ota` release; a build is accepted only if its URL
  is a release download of this repository and the manifest gives its exact size and SHA-256.
  For the manifests and the zips, GitHub's redirect is followed only to GitHub's own download
  hosts (`release-assets.githubusercontent.com`, `objects.githubusercontent.com`).
- After the download the file's size and SHA-256 must equal the manifest's. If not, the file is
  **deleted and nothing is installed**. Right before installing, the zip is checked a second
  time, then TWRP installs it.
- What this does not protect against: someone who controls this GitHub repository (or GitHub
  itself) publishing a bad manifest. The manifests are not separately signed.

## Web browser

**Not tested on a phone either.** The browser is NetSurf 3.11 (GPL-2.0), its framebuffer
version, with patches from this repository for this phone: it draws straight on the screen
(`/dev/graphics/fb0`), reads the touch screen and keys itself, and has a touch mode (tap
follows a link, drag scrolls, a text field opens the on-screen keyboard; volume keys page up
and down). Built and checked on a PC only; whether the phone's touch screen and display work
with it is unknown.

- **Download first.** The browser is not in the recovery image (it would not fit). **Web
  browser > Download the browser** fetches the *Recovery Apps* bundle (a few MB; the build refuses more than 12 MiB) from
  this repository's pre-release `jkm-lx2-recovery-apps`. The recovery image carries the exact
  name, size and SHA-256 of that bundle (`apps.lock`), so only that file is accepted; anything
  else is deleted before it is unpacked. GitHub's redirect is followed only to GitHub's own
  download hosts, as for the OS zips. A copy of the same file in `InternetRecovery/` on the
  microSD card is used instead of downloading, but only after its copy in memory matched the
  pin. The bundle is unpacked into memory (`/tmp/rapps`, read-only once checked) and is gone
  after a restart. It needs about 300 MB of free memory.
- **Open the browser** shows a start page with two search boxes (a web search and an
  encyclopedia). **Type an address or search** opens an address (`example.org`,
  `https://...`) or searches for the typed words. **Power** closes the browser and returns to
  Recovery Utilities; if it stops responding, **hold Power for 3 seconds** and the recovery
  ends it.
- **Limits, on purpose:** no JavaScript, no downloads, no `file:` pages (it cannot open the
  phone's files), no way to accept a certificate error (pages with a bad certificate do not
  load), web pages only (`http`/`https`), nothing written to the phone: settings, cookies and
  cache live in RAM (`/tmp/rapps-home`), are wiped each time the browser starts and are gone
  after a restart. Many modern sites need
  JavaScript and will look plain or not work; the start page uses sites that work without it.
- **It never runs as root.** The recovery starts a small launcher (`rapp-run`) that opens the
  screen and the input devices, then gives up root for good before the browser starts: user
  10000, only the `inet` group (network sockets), no capabilities, `no_new_privs`, limits on
  memory, processes and core files. The browser can reach the network and draw on the screen;
  it cannot write to any partition. When it ends, the recovery ends every process of that user
  before it uses the screen and the touch screen again; if one cannot be ended, the page says
  so: restart the recovery before you type a password or erase anything.
- DNS uses the servers that DHCP gave (the browser asks them directly through c-ares; the
  recovery has no `resolv.conf`). Connect first, then open the browser: it takes the servers
  of the network that is up when it opens.

## Help and guide

**Not tested on a phone either.** **Help and guide** lists the topics of the recovery guide; tap one
to read it (drag the text to scroll). The same guide is on the website,
<https://tahmidgaming700.github.io/lineageos-web-hub/recovery/>, as plain pages that also work in
the recovery's web browser.

- A copy of the guide is **built into the recovery**, so Help works without a network. When you
  are connected, Help reads the newest copy from the website once (**Refresh** asks again). If that
  does not work, the page says *Showing the built-in guide (saved <date>). The online guide could
  not be read:* and why (for example *not connected*).
- The online copy is read only over `https`, from that one address (redirects only to the same
  site), at most 96 KB, and only when every rule of the guide format holds; otherwise the built-in
  copy is shown. Nothing in the guide is run.
- **Help for this** on an error page opens the topic for that kind of failure (for example *Wi-Fi
  does not start* when Wi-Fi fails to start, *Reinstall system* after a download error, otherwise
  *Troubleshooting and logs*).
- **Open on the website** opens the topic's page in the web browser. That needs the browser
  download first (Web browser on the home page); without it, the button leads there. Only pages of
  the guide's own website are opened from here.

## You need

- An **already unlocked bootloader** (Huawei stopped issuing unlock codes in 2018).
- EMUI 9.1 partition layout (JKM-LGRP2-OVS 9.1.0.373 was used for all checks).
- A **microSD card** with free space for the build (about 1 to 2 GB), FAT32 or exFAT. Files of
  4 GB or more need exFAT.
- A PC with `fastboot`, and the backup below.

## 1. Back up your erecovery_ramdisk first

This image **replaces Huawei's eRecovery** (its own rescue mode). Keep a copy so you can put it
back.

- **With ExperienceTWRP** (pre-release `twrp-jkm-lx2`, in `recovery_ramdisk`): Backup >
  select storage **Micro SD card** > tick **eRecovery Ramdisk** (also worth ticking eRecovery
  Kernel, Vendor and Vbmeta once) > swipe. The file is
  `TWRP/BACKUPS/<serial>/<date>/erecovery_ramdisk.emmc.win` on the card: a raw copy of the
  partition. Copy it to your PC and rename it `erecovery_ramdisk-backup.img`.
- **From a root shell**:

      dd if=/dev/block/bootdevice/by-name/erecovery_ramdisk of=/sdcard/erecovery_ramdisk-backup.img
      sha256sum /sdcard/erecovery_ramdisk-backup.img

  (the by-name link may be called `erecovery_ramdisk_a` on this phone), then `adb pull` it.
- **Without either**: `python3 scripts/twrp/jkm_stock.py erecovery <dir>` downloads the stock
  eRecovery images of 9.1.0.373 from Huawei's CDN (HTTP range requests, about 200 MB read) and
  checks each against a sha256 pin. `<dir>/ERECOVERY_RAMDIS.img` is the stock
  `erecovery_ramdisk`, sha256 `0d50aafaab5272b9970fcd6458a5459e03528e479905d8a179cdbec97fd92cc9`
  (on this firmware it is byte-identical to the stock `RECOVERY_RAMDISK`; both pins are in
  `jkm_stock.py`). This only matches a phone on 9.1.0.373; a backup of your own phone is better.

## 2. Flash

1. Check the download: `sha256sum -c SHA256SUMS` (with the listed files next to it).
2. Reboot to fastboot: power off, hold **Volume Down** and plug in USB (or `adb reboot bootloader`).
3. Flash **only** `erecovery_ramdisk`:

       fastboot flash erecovery_ramdisk InternetRecovery-jkm-lx2.img

   The image is about 24 MB; the partition holds 32 MiB (33554432 bytes). Do not flash it to
   any other partition, and leave `erecovery_kernel`, `erecovery_vendor` and `erecovery_vbmeta`
   alone (it uses the stock ones).
4. `fastboot reboot`.

## 3. Enter Internet Recovery

- From Android with USB debugging: `adb reboot erecovery`.
- With the keys: power off, connect a USB cable to a computer or charger, then hold
  **Power + Volume Up**. On Huawei phones of this generation Power + Volume Up *with* USB goes
  to eRecovery and *without* USB to recovery (ExperienceTWRP). **Unverified on this phone.**
- Huawei phones usually enter eRecovery by themselves after repeated failed boots.
  **Unverified on this phone with this image.**

On start it clears a pending `boot-erecovery` command in the `misc` partition (the first 32
bytes, only when they say exactly that; nothing else), so "Startup > Restart" does not land
here again. **Unverified:** whether the bootloader of this
phone uses that command, so "Startup > Restart" may still come back here; then use
**Startup > Restart to recovery** or power off and start normally.

## 4. Use it

1. **Network** > **Wi-Fi** (or **USB network**). The top bar shows the connection.
2. **Reinstall system**, tap a build, read the details. **Download** (keeps data) or
   **Erases phone...** then type `ERASE`.
3. When it says *Downloaded and verified*: **Continue** (or **Erase phone**, which runs Format
   Data first), then **Install**. Follow the "After installing" steps shown (for example a
   kernel or vbmeta step for some builds; they are not done automatically).
4. **Startup > Restart**.

If anything fails, it stops with the reason and nothing is installed. **Repair and diagnostics >
Save diagnostics** writes a
report to `InternetRecovery/` on the card that helps find out why.

## Restore Huawei eRecovery

    fastboot flash erecovery_ramdisk erecovery_ramdisk-backup.img

(or `ERECOVERY_RAMDIS.img` from `jkm_stock.py erecovery`, see above). Flashing this image
changes only `erecovery_ramdisk`, so that one command puts Huawei eRecovery back.

It does **not** undo what you did while using Internet Recovery. These write to other
partitions:

| Action | Writes |
|---|---|
| Install (Reinstall system) | whatever the build's zip installs (system, vendor, boot pieces...; see its extra steps) |
| Erase phone (Format Data) | `userdata` (everything on internal storage) |
| Repair kernel | `kernel` (the stock kernel, only after typing `KERNEL`; read back and checked) |
| Start of Internet Recovery | at most 32 bytes of `misc` (see section 3) |
| Wi-Fi | nothing on the phone's partitions: when Wi-Fi fails to start and a microSD card is mounted, a short report (password lines removed) is saved to `InternetRecovery/` on the card; missing Wi-Fi firmware/board-config files are copied into the RAM-only `/vendor` (the vendor partition is mounted read-only, ext4 with `noload` so no journal is replayed; nothing is copied while Vendor is mounted in TWRP). If `wpa_supplicant` fails while SELinux is Enforcing, the engine tries to set SELinux to Permissive (Huawei's eRecovery does the same before Wi-Fi; the kernel may refuse it) and tries the start once more; if that also fails, SELinux is set back to Enforcing |
| Disk tools, Restore from backup, Terminal, Classic TWRP | anything TWRP can do (install, wipe, flash images, restore backups) |

## Risks and unknowns

- **Untested on a phone** (see the top). It may not boot from `erecovery_ramdisk`; then the
  phone should still boot Android and ExperienceTWRP normally, because only `erecovery_ramdisk`
  is changed (not verified), and you restore the backup with fastboot.
- **Wi-Fi bring-up is unverified on a phone**: the Hi110x driver is built into the stock kernel
  and loads the chip firmware from `/vendor/firmware` (the `erecovery_vendor` ramdisk) when
  `wlan0` is switched on. Internet Recovery does what the stock firmware shows Huawei's eRecovery
  doing: it switches `wlan0` on itself, starts `wpa_supplicant` (nl80211), and, if that fails with
  SELinux Enforcing, tries to set SELinux to Permissive and tries once more. If Wi-Fi still does not
  start, the error page names the cause and shows a short report even without a microSD card
  (wpa_supplicant lines that could hold a password are removed from it and from the Diagnostics
  file; passwords with control characters are refused); use **USB network**, and send a photo of
  that page or the diagnostics file (`InternetRecovery/diag-*-wpa.txt` on the microSD card) with
  a bug report.
- **AVB**: the image has no AVB signature. Unlocked bootloaders accept unsigned recovery
  images on this platform; whether that also holds for eRecovery is unverified.
- **Erasing**: Format Data deletes internal storage, apps and accounts. The microSD card is not
  touched. Back up first (Classic TWRP > Backup cannot back up encrypted `/data`; copy your
  files off the phone).
- **Builds** are only as good as the manifests: compatibility rules come from them, and some
  builds need extra manual steps that are shown but not performed. No published build is
  boot-tested yet (the details page says so).
- **Wi-Fi password**: for WPA2 the key is derived on the phone and the password itself is not
  written to the Wi-Fi config. A WPA3 password (and a WPA2 password for a network name with a
  NUL or line-break byte) has to be handed to `wpa_supplicant` as plain text: it is written to
  `/tmp/inetrec/wpa.conf` (RAM, readable only by root) and removed from it as soon as the
  connection attempt ends. It never goes to the microSD card, the logs or Diagnostics.
- You lose Huawei eRecovery's own "download latest version and recovery" until you restore it.
- This recovery adds no fingerprint or Play Integrity spoofing and changes nothing in the
  builds: it installs each zip exactly as published, and the changelog shown before downloading
  (from the build's release notes) says what that build contains.

## Logo

The updater screen shows the Experience logo (`twrp/inetrec/branding/logo.png`). The public
image always carries that file. For a **personal** copy with another logo (for example one you
are allowed to use privately), replace that single picture in the downloaded image on your PC;
do not redistribute the result:

    python3 scripts/inetrec/pack_inetrec.py relogo InternetRecovery-jkm-lx2.img my-internet-recovery.img --logo my-logo.png

## Videos

**Not tested on a phone either.** **Videos** plays video files and direct video links in the
recovery, without sound. The player (`rvplay`, this repository's own program on the FFmpeg
libraries) comes with the same *Recovery Apps* download as the browser, from bundle version 2
on. If the recovery you run pins an older download, the Videos page says **Update the recovery:
the video player is not in this download yet.**

- **Play videos** lists the files in `InternetRecovery/media` on your microSD card and the
  videos downloaded into memory. MP4, MKV and WebM with H.264, VP9 or VP8 video (AAC, Opus, MP3
  or Vorbis sound), up to 1920x1088 either way round (upright phone videos up to 1080x1920 play
  too); a video with another kind of sound (AC-3, DTS, FLAC) plays without it. MP3, Ogg, Opus,
  M4A and WAV sound files are listed, but play only where there is sound. File names
  may use letters, digits, spaces and `. _ ( ) + , -`. Tap a file to play it, tap the picture to
  pause (a seek bar to drag, back to the list), **Power** closes the player.
- **Download a video link** takes one **direct `https://` link to a video file**. It is saved to
  `InternetRecovery/media` on the microSD card (at most 4 GB, and only while 128 MB stay free),
  or, without a card, into memory (at most 1 GB, and only while 768 MB of memory stay free; gone
  after a restart). Only `https`, also for redirects; the link is taken as it is (brackets in it
  never start many downloads), and it is not written into the logs. Before it is kept, the player
  checks it can play it; if not, the file is deleted (a sound-only file too, while there is no
  sound). **Video-site pages do not play**: they are web pages, not video files, and nothing here
  extracts videos from such sites. `InternetRecovery` and `InternetRecovery/media` must be real
  folders on the card, not links.
- **Remove downloaded videos** frees the memory of the videos downloaded into memory. Files on
  the card stay; delete those on a computer.
- **Sound is usually not available in recovery.** The player is muted ("No sound in recovery")
  unless this recovery carries a mixer file with the exact sound-control names of this phone,
  and none does yet. The diagnostics report lists the phone's sound devices and control names
  for a later update. With a mixer file, the volume is capped, the player still gets no sound
  rights of its own (only the one playback device, opened for it), and the sound settings it
  needed are set back when it ends, even after a crash.
- **It never runs as root**, like the browser: user 10000, **no network group**, no
  capabilities. The recovery opens the media files read-only and hands them over; the player
  never gets a path to the card. A downloaded file is checked by the player (as user 10000),
  never parsed by root, and nothing on the microSD card is ever run.

## Build it yourself

GitHub Actions workflow **Internet Recovery JKM-LX2 (erecovery_ramdisk)**
(`.github/workflows/jkm-lx2-internet-recovery.yml`), run by hand (`workflow_dispatch`);
`publish` (default off) publishes only the pre-release `jkm-lx2-internet-recovery`. Locally:
`scripts/inetrec/build-inetrec.sh` (stages `tools`, `prepare`, `package`) after
`scripts/twrp/build-jkm.sh stock|sync|prepare` and the TWRP build. Sources and design notes:
`twrp/inetrec/README.md`.

The browser and video player bundle has its own workflow, **Recovery Apps JKM-LX2**
(`.github/workflows/jkm-lx2-recovery-apps.yml`, run by hand; `publish` default off). It builds
everything from pinned, checksummed sources (curl also GPG-checked) in a digest-pinned Alpine
container and only ever **adds** files to the pre-release `jkm-lx2-recovery-apps` (an existing
file is never replaced or deleted, because recovery images that are already out pin it). A
release takes two steps, in this order:

1. Run **Recovery Apps JKM-LX2** with `publish` on. Its job summary prints the `apps.lock`
   lines of the new bundle.
2. Put those lines into `scripts/inetrec/apps.lock` (`status=published`), commit, and check
   them with `python3 scripts/inetrec/pack_inetrec.py apps-lock --fetch`. Then run **Internet
   Recovery JKM-LX2** with `publish` on: the new image carries that pin.

Bundle v2 (browser + video player) uses the same two steps: the workflow builds
`recovery-apps-v2-<sha12>.tar.xz` (its CI gates probe and decode every test clip, H.264/AAC,
VP9/Opus, VP8/Vorbis, an upright 1080x1920 video, MP3, Opus and WAV, onto a fake framebuffer and
check the colours, and run the player and launcher tests on the built player as root; at most
12 MiB) and **adds** it next to the v1 bundle, which stays for the images that pin it. Until the
`apps.lock` lines of the v2 bundle are committed and a new image is published, images pin v1 and
their Videos page asks for an update.

The v2 release, in order:

1. Commit the Videos work.
2. Run **Recovery Apps JKM-LX2** with `publish` on: it adds
   `recovery-apps-v2-<sha12>.tar.xz`, `.json`, `-LICENSES.txt`, `-sources.tar` and `-SHA256SUMS`
   next to v1 (nothing is replaced).
3. Copy the job summary's `apps.lock` lines (`version=2`) into `scripts/inetrec/apps.lock`, check
   them with `python3 scripts/inetrec/pack_inetrec.py apps-lock --fetch`, and commit.
4. Run **Internet Recovery JKM-LX2** with `publish` on: the new image pins v2 and Videos works.

The image build never needs the browser build: with the committed `apps.lock` saying
`status=unpublished` (as now), the image is built and the Web browser page says it is not
published yet.

## Licences

TWRP (GPL-3.0) with the patches `twrp/inetrec/patches/0003` and `0004` (GPL-3.0-or-later), AOSP (Apache-2.0),
busybox (GPL-2.0), curl (curl licence), wpa_supplicant (BSD-3-Clause), jq (MIT), libnl
(LGPL-2.1), OpenSSL (Apache-2.0), c-ares (MIT), musl (MIT), Mozilla CA list (MPL-2.0), Inter
font (SIL Open Font License 1.1; a subset converted to TrueType outlines, which the licence
allows as a Modified Version, still under the OFL). Texts in
`InternetRecovery-jkm-lx2-LICENSES.txt` and in the image under `/licenses` and
`/inetrec/licenses`.

The browser bundle has its own licence file and sources next to it on the
`jkm-lx2-recovery-apps` pre-release (`recovery-apps-v<N>-*-LICENSES.txt`,
`recovery-apps-v<N>-*-sources.tar` with every upstream tarball, Alpine's musl recipe and patches,
the patches and the build script), and the same texts inside the bundle under `licenses/`:
NetSurf and its libraries (GPL-2.0 and MIT), libcurl (curl licence), mbedTLS (Apache-2.0 or
GPL-2.0-or-later, used here under GPL-2.0-or-later), c-ares (MIT), zlib, libpng, libjpeg-turbo
(IJG/BSD), FreeType (FTL or GPL-2.0-or-later, used here under GPL-2.0-or-later), expat (MIT),
musl (MIT; Alpine's package, its exact patches are in the sources), libgcc (GCC runtime library
exception), DejaVu fonts (free licence, Bitstream Vera derived), and this repository's fbkit,
rapp-run, libnsfb patch and start page (MIT) and NetSurf patch (GPL-2.0). From v2 on also the
video player rvplay (MIT) with the FFmpeg 7.1.1 libraries (**LGPL-2.1-or-later**; an LGPL build,
its exact configure line in `licenses/ffmpeg-configure.txt`; "This software uses code of FFmpeg
licensed under the LGPLv2.1") and tinyalsa 2.0.0 (BSD-3-Clause). rvplay is linked statically, so
the `-sources.tar` also holds rvplay's object files, the FFmpeg configure line and
`relink/RELINK.txt`, which say how to link rvplay again with a modified FFmpeg (LGPL-2.1
section 6: apply the one build patch `ffmpeg-h264-without-hevc.patch`, configure with exactly the
recorded line and an empty CFLAGS/CPPFLAGS/LDFLAGS environment, link the object files), next to
the FFmpeg and tinyalsa source tarballs. Written offer: the
corresponding source of every GPL or LGPL program in the bundle is the `-sources.tar` file published
next to it, available from this repository's `jkm-lx2-recovery-apps` pre-release for at least
three years after the bundle was published (assets there are only ever added, never removed).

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
- **Web browser** and **Videos** are shown greyed out under *Coming in the next update*. They
  do nothing in this version.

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
| Wi-Fi | nothing on disk: missing Wi-Fi firmware/board-config files are copied into the RAM-only `/vendor` (the vendor partition is mounted read-only, ext4 with `noload` so no journal is replayed; nothing is copied while Vendor is mounted in TWRP). If `wpa_supplicant` fails while SELinux is Enforcing, the engine tries to set SELinux to Permissive (Huawei's eRecovery does the same before Wi-Fi; the kernel may refuse it) and tries the start once more; if that also fails, SELinux is set back to Enforcing |
| Disk tools, Restore from backup, Terminal, Classic TWRP | anything TWRP can do (install, wipe, flash images, restore backups) |

## Risks and unknowns

- **Untested on a phone** (see the top). It may not boot from `erecovery_ramdisk`; then the
  phone still boots Android and ExperienceTWRP normally, and you restore the backup with fastboot.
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

## Build it yourself

GitHub Actions workflow **Internet Recovery JKM-LX2 (erecovery_ramdisk)**
(`.github/workflows/jkm-lx2-internet-recovery.yml`), run by hand (`workflow_dispatch`);
`publish` (default off) publishes only the pre-release `jkm-lx2-internet-recovery`. Locally:
`scripts/inetrec/build-inetrec.sh` (stages `tools`, `prepare`, `package`) after
`scripts/twrp/build-jkm.sh stock|sync|prepare` and the TWRP build. Sources and design notes:
`twrp/inetrec/README.md`.

## Licences

TWRP (GPL-3.0) with the patch `twrp/inetrec/patches/0003` (GPL-3.0-or-later), AOSP (Apache-2.0),
busybox (GPL-2.0), curl (curl licence), wpa_supplicant (BSD-3-Clause), jq (MIT), libnl
(LGPL-2.1), OpenSSL (Apache-2.0), c-ares (MIT), musl (MIT), Mozilla CA list (MPL-2.0), Inter
font (SIL Open Font License 1.1; a subset converted to TrueType outlines, which the licence
allows as a Modified Version, still under the OFL). Texts in
`InternetRecovery-jkm-lx2-LICENSES.txt` and in the image under `/licenses` and
`/inetrec/licenses`.

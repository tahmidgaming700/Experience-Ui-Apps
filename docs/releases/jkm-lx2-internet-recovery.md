# Internet Recovery for the Huawei Y9 2019 (JKM-LX2)

**Unofficial and experimental.** A recovery for the phone's `erecovery_ramdisk` partition that
can reinstall an operating system from the internet, in the spirit of macOS Internet Recovery
and the Windows "cloud download" reinstall: connect to Wi-Fi, pick a build, it downloads,
checks and installs it. It is ExperienceTWRP (TWRP 3.7.0_11, built from source in this
repository) with an extra home screen, network tools and a small engine. It is not a Huawei,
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

The home screen (the logo, then seven buttons):

- **Wi-Fi**: scans, lists networks (WPA2/WPA3 personal or open; no enterprise/802.1X), asks
  for the password, connects, gets an address by DHCP and sets the clock from the network.
- **USB network**: uses USB tethering from another phone (or a USB Ethernet adapter) if Wi-Fi
  does not work.
- **Reinstall OS**: reads the OTA manifests published in this repository
  (`pixel-experience-jkm-lx2.json`, `experience-ui-11-jkm-lx2.json`,
  `experience-ui-12-jkm-lx2.json`, release `ota`), shows every build for `jkm-lx2` with its
  size, date, changelog and extra steps, and says before anything happens whether installing it
  **keeps your data** or **erases the phone**:
  - *keeps data* only when the manifest says so and the installed system matches its
    conditions (Android version, Experience UI or not);
  - *erases the phone* (TWRP **Format Data**, the only safe wipe of this phone's encrypted
    `/data`) when the build needs it, when the installed system cannot be read, or when the
    manifest is in the older format that cannot say. You must type `ERASE` to go on.
  Builds the manifest marks in a way this recovery cannot handle are listed as "not supported"
  and cannot be installed.
- **Repair kernel**: writes the stock EMUI 9.1 kernel back (from `erecovery_kernel` when it is
  that exact kernel, else from a `backup-kernel-stock-*.img` on the microSD card). Type `KERNEL`.
- **Diagnostics**: saves network/Wi-Fi state and logs to the microSD card (no passwords).
- **Classic TWRP**: the normal ExperienceTWRP menus (backup, wipe, install, file manager...).
  Finishing an action there returns to this home screen.
- **Reboot**: system, recovery, bootloader or power off (TWRP's reboot menu).

Downloads go to `InternetRecovery/` on the **microSD card** (internal storage may be erased).
An interrupted download resumes where it stopped.

## How the download is checked

- Only HTTPS, TLS 1.2 or newer, certificates checked against the Mozilla CA list built into
  the image. The clock is set from two servers first when it is off (TLS needs a sane clock).
- The manifests come from this repository's `ota` release; a build is accepted only if its URL
  is a release download of this repository and the manifest gives its exact size and SHA-256.
  GitHub's redirect is followed only to GitHub's own download hosts.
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
- **Without either**: on 9.1.0.373 the stock eRecovery ramdisk (`ERECOVERY_RAMDIS` in the
  official update package) is byte-identical to the stock `RECOVERY_RAMDISK`, sha256
  `0d50aafaab5272b9970fcd6458a5459e03528e479905d8a179cdbec97fd92cc9`;
  `python3 scripts/twrp/jkm_stock.py fetch <dir>` downloads and verifies it from Huawei's CDN.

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
- The phone also enters eRecovery by itself after repeated failed boots.

On start it clears a pending "boot-erecovery" request (and nothing else), so "Reboot > System"
does not land here again.

## 4. Use it

1. **Wi-Fi** (or **USB network**). The header shows the connection.
2. **Reinstall OS**, tap a build, read the details. **Download** (keeps data) or
   **Erases phone...** then type `ERASE`.
3. When it says *Downloaded and verified*: **Continue** (or **Erase phone**, which runs Format
   Data first), then **Install**. Follow the "After installing" steps shown (for example a
   kernel or vbmeta step for some builds; they are not done automatically).
4. **Reboot > System**.

If anything fails, it stops with the reason and nothing is installed. **Diagnostics** writes a
report to `InternetRecovery/` on the card that helps find out why.

## Restore Huawei eRecovery

    fastboot flash erecovery_ramdisk erecovery_ramdisk-backup.img

(or the stock `RECOVERY_RAMDISK` / `ERECOVERY_RAMDIS` image named above). Nothing else is
changed by this image, so that one command undoes it.

## Risks and unknowns

- **Untested on a phone** (see the top). It may not boot from `erecovery_ramdisk`; then the
  phone still boots Android and ExperienceTWRP normally, and you restore the backup with fastboot.
- **Wi-Fi bring-up is guesswork**: the Hi1102 chip's driver is built into the stock kernel, but
  how Huawei's eRecovery powers it on is not documented; this image tries the known sysfs
  switches and copies the board config from the vendor partition. If Wi-Fi does not appear,
  use **USB network**, and send the Diagnostics file with a bug report.
- **AVB**: the image has no AVB signature. Unlocked bootloaders accept unsigned recovery
  images on this platform; whether that also holds for eRecovery is unverified.
- **Erasing**: Format Data deletes internal storage, apps and accounts. The microSD card is not
  touched. Back up first (Classic TWRP > Backup cannot back up encrypted `/data`; copy your
  files off the phone).
- **Builds** are only as good as the manifests: compatibility rules come from them, and some
  builds need extra manual steps that are shown but not performed.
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
(LGPL-2.1), OpenSSL (Apache-2.0), c-ares (MIT), musl (MIT), Mozilla CA list (MPL-2.0). Texts in
`InternetRecovery-jkm-lx2-LICENSES.txt` and in the image under `/licenses` and
`/inetrec/licenses`.

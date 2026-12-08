# Experience UI 2.0 for the Huawei Y9 2019 (JKM-LX2) — Android 12L

The Experience UI 2.0 GSI (Android 12L on ponces' Pixel Experience 12.1), **fitted to the
JKM-LX2 system partition** (2,508,193,792 bytes) and packaged as a TWRP zip.

> **Read this first**
> - **FORMAT DATA is required** when coming from Experience UI 1.x (Android 11): Android 12
>   cannot use Android 11 user data. Back up in TWRP first. The installer wipes nothing; you
>   do it (TWRP › Wipe › Format Data).
> - **Needs the stock EMUI 9.1 vendor** (VNDK 28). The installer checks this and refuses
>   otherwise.
> - **Security patch level 2022-11-05** — the last Pixel Experience 12.1 build, end of life
>   upstream; no newer Android security patches are included. 1.0.3 is built on a January 2024
>   LineageOS 18.1 GSI: compare the two patch levels (Settings › About) and stay on 1.0.3 if the
>   patch level matters more to you than Android 12.
> - **The Pixel Experience base reports a Pixel identity to some Google apps**, and USB
>   debugging is on without authorization (`userdebug`): see the generic
>   [2.0 release notes](experience-ui-2.0.md#device-identity). Experience UI does not change either.
> - **Not boot-tested** on a JKM-LX2. Keep your TWRP backup.

| File | What it is |
|---|---|
| `ExperienceUI-2.0-jkm-lx2.zip` | TWRP zip with the fitted `system.img`. Signed with the public AOSP test key (Huawei's stock recovery rejects it; use TWRP). |
| `ExperienceUI-2.0-jkm-lx2.zip.sha256` | Checksum (also read by Settings › System updates). |
| `repack-manifest.json`, `verification.json` | Build record (including every path removed for this phone) and static image checks. |

**Do not flash the generic `ExperienceUI-2.0-arm64_bgN` image or zip on this phone**: it is
larger than the partition and still carries VNDK libraries this phone does not use.

## What was removed to fit

The generic 2.0 image is about 3.5 GB (3.2 GiB). To fit 2,508,193,792 bytes with at least
64 MiB free (the build fails otherwise):

- **VNDK v29, v30 and v31** (each as `.apex` and flattened directory, about 490 MiB): the
  libraries Android 10, 11 and 12 vendors need. The JKM-LX2 vendor is EMUI 9.1 = Android 9 =
  **VNDK 28**, which is **kept** (both forms), as is `vndk.current`.
- Only as many optional Google apps as needed, all reinstallable from the Play Store:
  - **Google Photos** — Experience Gallery is the gallery on this build;
  - **Android System Intelligence** and **Private Compute Services** — Pixel Launcher app
    suggestions, Now Playing, Live Caption; the Experience launcher is the home app;
  - **Pixel Diagnostics**, **Personal Safety**, **Google Pixel support chat**, **Google Apps
    Device Policy** — Pixel-hardware or enterprise extras;
  - **Verizon Retail Demo Mode**, the **Pixel Buds** companion stub and Verizon's
    **app-directed SMS** service — store-demo, Pixel-accessory and Verizon-only extras, removed
    to keep a margin above the 64 MiB minimum.
- **Kept:** Google TTS, TalkBack, Sound Amplifier and Live Transcribe (accessibility), Google
  Contacts/Phone/Messages, Play Store, Play services, Chrome/WebView, Gboard.

The list lives in `scripts/gsi/devices/jkm-lx2/remove-2.0.txt`; every path is logged with its
size in `repack-manifest.json` (`removed_for_device`). The build checks that at least 64 MiB
stay free; the free space of this build is listed under "This build" below. Measured locally on
2026-12-08 with the 2.0.0 apps: after the removals and re-deduplication the filesystem needs
593,612 of 612,352 blocks, **73 MiB free**.

## What the installer does

1. Prints that 2.0 is Android 12 and that coming from Android 11 needs **FORMAT DATA**.
2. Mounts the vendor partition **read-only** and reads `ro.vndk.version` from
   `/vendor/build.prop` or `/vendor/default.prop` (then TWRP's own `/vendor` mount, then TWRP's
   `getprop`). Anything but **28**, or no value at all, stops the install before anything is
   written. Where the stock EMUI 9.1 vendor keeps this property has not yet been checked on a
   real JKM-LX2: if your phone is refused with "reports 'nothing'", nothing was written; please
   report it.
3. Checks the system partition is at least as large as the image.
4. Reads the whole image out of the zip and checks its SHA-256. If TWRP cannot read it, it stops
   here, **before anything is written**.
5. Writes `system.img` to the system partition, streamed from the zip.
6. Verifies the written partition against the image's SHA-256.

It writes **only the system partition**. vbmeta (keep your official vbmeta), kernel, ramdisk,
recovery, vendor and data are not touched, and nothing is wiped.

## Install

1. In TWRP: **Backup › System** and **Data** to the SD card.
2. **Install ›** `ExperienceUI-2.0-jkm-lx2.zip`.
3. Coming from Android 11 (Experience UI 1.x): **Wipe › Format Data** (type `yes`).
4. **Reboot System**.

## Updates and root

The phone's updater reads `experience-ui-12-jkm-lx2.json`, so later 2.0 builds offered to it
are fitted to it too. 1.x phones keep reading `experience-ui-11-jkm-lx2.json` and are never
offered 2.0 automatically (it needs the data wipe): install this zip by hand once.

Pixel Experience has **no phh-su**, so 2.0 has **no su for apps** (it is a `userdebug` build:
`adb root` works and USB debugging needs no authorization; turn USB debugging off in Developer
options if others can reach the phone). Magisk should work as described in the
[root beta](https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/tag/experience-ui-1.0.2-beta-root),
but it has **not been tested on 2.0 or on this phone** (Android 12 needs Magisk v24 or newer;
on this Huawei Magisk goes in `recovery_ramdisk`). **Settings › System updates › Install with
TWRP needs root**; without it, download the update there and install it from TWRP by hand.

## How it is built

`.github/workflows/experience-ui-jkm-lx2-v2.yml` takes the published, verified
`experience-ui-2.0` GSI image (no apps rebuilt), removes the paths above, points
`ro.experience.updater.uri` at the JKM-LX2 2.0 manifest, adds `ro.experience.device=jkm-lx2`,
shares identical data blocks again with `scripts/gsi/ext4-dedup.c` (the Pixel Experience base
ships deduplicated; editing it unshares the blocks) and resizes the ext4 filesystem to exactly
the partition size (`scripts/gsi/fit-device-image.py --remove … --dedup`). Every file's content,
type and mode is compared before and after the deduplication. The build fails if a listed path
is missing, if anything changed, if the contents do not fit, or if less than 64 MiB would be
free. The static checks then confirm Android 12 / API 32, the base's patch level and
fingerprint, VNDK 28 present and v29–v31 absent, all Experience apps and the
privileged-permission allowlist.

Like the base GSI, the deduplicated system partition mounts **read-only**.

## Credits & licensing

Built on **Pixel Experience**, **ponces' treble_build_pe**, **phhusson's TrebleDroid** (which
supports Huawei Kirin devices) and **AOSP**; their sources, including the GPL components in the
image, are published by those projects (see the
[2.0 release notes](experience-ui-2.0.md#credits--licensing)). The base also contains **Google's
proprietary apps**, which are not open source and are redistributed as included in the upstream
Pixel Experience image, without a licence from Google. Experience UI is Apache-2.0. Not
affiliated with Google, Huawei, the Pixel Experience project, ponces or phhusson. Experience UI
itself performs no fingerprint or certification spoofing; the base's own identity changes
(PixelPropsUtils) are described in the generic 2.0 release notes.

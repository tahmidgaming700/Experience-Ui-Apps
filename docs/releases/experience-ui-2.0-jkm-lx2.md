# Experience UI 2.0 for the Huawei Y9 2019 (JKM-LX2) — Android 12L

The Experience UI 2.0 GSI (Android 12L on ponces' Pixel Experience 12.1, with **phh-su**
built in), **fitted to the repartitioned JKM-LX2 system partition** (22,573,744,128 bytes) and
packaged as a TWRP zip.

> **Only for a repartitioned JKM-LX2.** This build is for a JKM-LX2 whose system partition was
> repartitioned to **22,573,744,128 bytes** (5,511,168 blocks of 4096). The system image is
> exactly that size, so a **stock JKM-LX2 (2,508,193,792 bytes) cannot install it**: the
> installer sees the smaller partition and stops before writing anything. The zip holds the image
> as 128 MiB pieces (`system.img.000`, `system.img.001`, ...), because this phone's TWRP `unzip`
> holds a whole entry in memory; on a computer, `cat system.img.* > system.img` joins them
> (about 22.6 GB of free disk space; on Linux `cat system.img.* | cp --sparse=always /dev/stdin system.img`
> makes a sparse file instead).
> Checking, writing and verifying 22 GB in the recovery take several minutes each.

> **Read this first**
> - **Your data is kept.** The installer writes only the system partition and never wipes or
>   formats anything. Upgrading from Experience UI 1.x keeps your apps and data: it is a
>   *dirty upgrade* from Android 11 (LineageOS 18.1 based 1.x) to Android 12 (Pixel Experience
>   12.1 based 2.0) that **has not been tested** and is done at your own risk. **Do not wipe**:
>   1.x to 2.0 is not "a different ROM", even though the base changes.
> - **Back up from Android first.** This phone's TWRP cannot decrypt EMUI's encrypted `/data`,
>   so it **cannot back up Data** (see [the JKM-LX2 recovery notes](../recovery/jkm-lx2.md)).
>   Copy your files to the microSD card or a computer and back up app data (Google backup, or
>   each app's own export) before upgrading. A TWRP backup of System cannot bring 1.x back on
>   its own once Android 12 has started on your data: if the upgrade does not boot, the last
>   resort is Format Data, which **erases everything** on the phone.
> - **If you added Magisk to 1.x, remove it first** (`Magisk-uninstall.zip` in TWRP, or your
>   stock boot/ramdisk image): Android 11 Magisk modules can stop Android 12 from booting.
> - **Root: phh-su is built in**, as in 1.x. Magisk is not included and not needed, and nothing
>   touches `recovery_ramdisk` or `erecovery_ramdisk` (TWRP stays where it is).
> - **Needs the stock EMUI 9.1 vendor** (VNDK 28). The installer checks this and refuses
>   otherwise.
> - **Security patch level 2022-11-05** — the last Pixel Experience 12.1 build, end of life
>   upstream; no newer Android security patches are included. 1.0.3 is built on a January 2024
>   LineageOS 18.1 GSI: compare the two patch levels (Settings › About) and stay on 1.0.3 if the
>   patch level matters more to you than Android 12.
> - **The Pixel Experience base reports a Pixel identity to some Google apps**, and USB
>   debugging is on without authorization (`userdebug`): see the generic
>   [2.0 release notes](experience-ui-2.0.md#device-identity). Experience UI does not change either.
> - **Not boot-tested** on a JKM-LX2, and the upgrade from 1.x has not been tried on any phone.

| File | What it is |
|---|---|
| `ExperienceUI-2.0-jkm-lx2.zip` | TWRP zip with the fitted system image (as `system.img.NNN` pieces). Signed with the public AOSP test key (Huawei's stock recovery rejects it; use TWRP). |
| `ExperienceUI-2.0-jkm-lx2.zip.sha256` | Checksum (also read by Settings › System updates). |
| `repack-manifest.json`, `verification.json` | Build record (including every path removed for this phone) and static image checks. |

**Do not flash the generic `ExperienceUI-2.0-arm64_bgS` image or zip on this phone**: it is
larger than the partition and still carries VNDK libraries this phone does not use.

## What was removed to fit

The generic 2.0 image is about 3.5 GB (3.2 GiB). To fit the stock 2,508,193,792-byte partition
with at least 64 MiB free, the paths below were removed; the list is kept unchanged now that the
partition is 22,573,744,128 bytes:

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
2026-12-08 with the 2.0.0 apps and phh-su: after the removals and re-deduplication the
filesystem needs 593,973 of the stock partition's 612,352 blocks (71.8 MiB free); fitted to the
repartitioned 5,511,168 blocks, about 19 GiB stay free.

## What the installer does

1. Prints that your data is kept, that upgrading from 1.x keeps apps and data, and that this
   TWRP cannot back up Data, so files and app data must be backed up from Android first.
2. Mounts the vendor partition **read-only** and reads `ro.vndk.version` from
   `/vendor/build.prop` or `/vendor/default.prop` (then TWRP's own `/vendor` mount, then TWRP's
   `getprop`). If the property is not set anywhere, it uses the vendor's own Android version
   instead: `ro.vendor.build.version.sdk` (or `ro.build.version.sdk` in `/vendor/build.prop`)
   **28** means Android 9 = VNDK 28. Any other VNDK or SDK value, or nothing that identifies the
   vendor as Android 9, stops the install before anything is written. Where the stock EMUI 9.1
   vendor keeps these properties has not yet been checked on a real JKM-LX2: if your phone is
   refused, nothing was written; please report the message.
3. Checks the system partition is at least as large as the image.
4. Reads the whole image out of the zip and checks its SHA-256. If TWRP cannot read it, it stops
   here, **before anything is written**.
5. Writes the image to the system partition, piece by piece, streamed from the zip (several
   minutes).
6. Verifies the written partition against the image's SHA-256 (several minutes).

It writes **only the system partition**. vbmeta (keep your official vbmeta), kernel, ramdisk,
`recovery_ramdisk`, `erecovery_ramdisk`, vendor and data are not touched, and nothing is
wiped. At the end it says the data was kept, and that if the phone does not boot, a System
restore alone is unlikely to bring 1.x back and Format Data (erases everything) is the last
resort.

## Install

**From Experience UI 1.x, in Settings** (this is how the 2.0 upgrade is meant to arrive, once
it is offered; see [Updates and root](#updates-and-root)). This needs:

- **Experience UI 1.0.3.** 1.0.2's Settings, including the separate TWRP OTA Settings update
  for 1.0.2, cannot do this install on this phone (it has no TWRP install method, or saves the
  zip to internal storage, which this TWRP cannot read). Update to 1.0.3 first, or install by
  hand.
- **A microSD card** with about 1.3 GB free for the zip (plus room for a System backup):
  Settings 1.0.3 saves the update there because this TWRP cannot read the encrypted internal
  storage.
- **phh's Superuser app.** 1.x has phh's su but not its Superuser app: install *Phh's
  SuperUser* (`me.phh.superuser`) from F-Droid or IzzyOnDroid and open it once. Without it
  Settings' root request is denied and nothing is written.

1. Back up your files and app data from Android (see *Read this first*). Optionally make a TWRP
   backup of **System** to the microSD card.
2. **Settings › System updates**: when *Experience UI 2.0 (Android 12)* is offered, download
   it and choose **Install method: TWRP**. Settings asks phh-su for root (allow it in
   Superuser), writes the install command for TWRP (OpenRecoveryScript; install only, no wipe)
   and reboots to TWRP, which installs the zip without touching data.
3. When TWRP has finished, tap **Reboot System**. Do not wipe anything, even if the 1.x Settings
   app's steps say "Coming from a different ROM? Wipe data": that does not apply to 1.x → 2.0.
   The first Android 12 boot takes longer.

**By hand in TWRP:**

1. Back up your files and app data from Android. Copy `ExperienceUI-2.0-jkm-lx2.zip` to the
   **microSD card** (this TWRP cannot read the encrypted internal storage).
2. Optionally **Backup › System** to the microSD card.
3. **Install ›** the zip from the microSD card. Do not wipe anything.
4. **Reboot System**.

**If the phone does not boot after the upgrade:** restoring a TWRP backup of System alone is
unlikely to bring 1.x back, because Android 12 may already have upgraded the data and this TWRP
cannot back up or restore Data. The **last resort** is Wipe › Format Data (type `yes`), which
**erases everything on the phone**, including internal storage; afterwards restore your files
from your own backup.

This is a dirty upgrade from Android 11 (LineageOS 18.1 based 1.x) to Android 12 (Pixel
Experience 12.1 based 2.0). Android is designed to migrate app data from an older version on
first boot and the installer does not touch data, but **the upgrade has not been tried on any
device**: you do it at your own risk.

## Updates and root

After the upgrade the phone's updater reads `experience-ui-12-jkm-lx2.json`, so later 2.0
builds offered to it are fitted to it too. Experience UI 1.x phones read
`experience-ui-11-jkm-lx2.json`. The Android 11 offer is **off by default**: when this build is
published with `offer_on_android11` set to `beta`, that file's **beta** channel offers
**Experience UI 2.0 (Android 12)** and its stable channel stays on 1.x; `beta and stable` moves
both. The manifest stays an Android 11 / API 30 manifest so 1.x accepts it, and each offered
channel records the build as Android 12 / API 32, with the TWRP zip as `recovery_zip` (URL,
SHA-256, size). It is marked *not boot-tested*. 1.x phones see it in their 1.x Settings app,
which shows no major-upgrade notice and still lists its general "Coming from a different ROM?
Wipe data" step, so the offer's changelog starts with **"Do not wipe data"** and repeats the
backup, Magisk, microSD and Superuser points and the base's identity and USB-debugging
disclosures. Publishing a later 1.x JKM-LX2 build rewrites that file and withdraws the offer;
the 2.0 workflow refuses to write the offer while a 1.x JKM-LX2 run is queued or running, and
has to be run again with the offer after any 1.x JKM-LX2 publish.

**Root is phh-su**, built into the generic 2.0 image and kept by the fit: `/system/bin/phh-su`,
`/system/xbin/su`, `/system/etc/init/su.rc` and the **Superuser** app, exactly as phh's own
Android 12L build ships them (pinned by SHA-256, with phh's modes and SELinux labels, checked
again on this fitted image). It is the same root as in 1.x, and on 2.0 the Superuser app is
built in, so **Settings › System updates › Install method: TWRP** is meant to keep working after
the upgrade (not yet tried on a phone). **Magisk is not included and not needed.** phh-su has
not been exercised on a phone with this image yet. It is also a
`userdebug` build: `adb root` works and USB debugging needs no authorization; turn USB
debugging off in Developer options if others can reach the phone.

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
fingerprint, VNDK 28 present and v29–v31 absent, all Experience apps, phh-su (content, modes,
owners, SELinux labels) and the privileged-permission allowlist.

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

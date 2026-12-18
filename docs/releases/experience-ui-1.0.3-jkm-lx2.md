# Experience UI 1.0.3 for the Huawei Y9 2019 (JKM-LX2)

The Experience UI 1.0.3 GSI, **fitted to the repartitioned JKM-LX2 system partition**
(22,573,744,128 bytes) and packaged as a TWRP zip.

> **Only for a repartitioned JKM-LX2.** This build is for a JKM-LX2 whose system partition was
> repartitioned to **22,573,744,128 bytes** (5,511,168 blocks of 4096). The system image is
> exactly that size, so a **stock JKM-LX2 (2,508,193,792 bytes) cannot install it**: the
> installer sees the smaller partition and stops before writing anything. The zip holds the image
> as 128 MiB pieces (`system.img.000`, `system.img.001`, ...), because this phone's TWRP `unzip`
> holds a whole entry in memory; on a computer, `cat system.img.* > system.img` joins them
> (about 22.6 GB of free disk space; on Linux `cat system.img.* | cp --sparse=always /dev/stdin system.img`
> makes a sparse file instead).
> Checking, writing and verifying 22 GB in the recovery take several minutes each.

## What's new in 1.0.3

### Play Protect certification fix

Google apps on custom ROMs often warn that "this device isn't Play Protect certified".
1.0.3 adds **Settings › Play Protect certification**, which walks you through Google's own
registration for custom ROM devices:

1. **Copy GSF Android ID** shows this device's Google Services Framework ID (the decimal
   number Google's form asks for) and copies it.
2. **Register this device with Google** opens google.com/android/uncertified, where you sign
   in, paste the ID and submit.
3. **Clear Google Play Store data**: only Play Store's. Google Services Framework is never
   touched, because clearing it gives the device a new ID and undoes the registration.
4. Restart the device.

Google decides whether to accept the registration, usually within minutes to a few hours.
The Setup Wizard's Google account step now points to this page.

Experience UI does **not** disguise the device as another model, change the build
fingerprint or the security patch level, or alter Play Integrity results. Apps that check
Play Integrity may still refuse to run.

### Other fixes

- In dark theme, list titles in Settings and the other Experience apps were drawn almost black
  on the dark glass; they now use the theme's text colour.

### Glass design 2

A design update for the whole system, in the spirit of One UI with a glass-design material.

- **Glass that refracts.** Panels are clearer and lit like real glass: a specular band and
  corner glint where light enters, light pooling along the bottom edge, and a rim that is
  bright top-left and catches the light again bottom-right. Cards and hero panels give
  slightly under the finger and spring back.
- **A vivid ambient backdrop** in every Experience app: three colour blooms from your
  accent palette drift into place when a screen opens (deep and saturated in dark theme).
- **One UI-style lists.** Groups are one continuous rounded glass card with fine inset
  separators; icons are colourful glass beads, one colour per category; switches have a
  white thumb on an accent track; headers are taller with a large, light title.
- **Settings**: colour-coded categories, a glass search pill, glass slider and info rows.
- **Quick settings and system UI**: a translucent glass panel with a lit rim, glass-bead
  tiles, a taller pill brightness slider, larger radii on dialogs, notifications and the
  volume panel.
- **New boot animation**: a glass-design droplet over a drifting aurora.

Android 11 has no window blur, so the glass is drawn (translucency, light and rim), not blurred.

**Do not flash the generic `ExperienceUI-1.0.3-arm64_bgS.zip` on this phone.** Its
system image is about 760 MB larger than the partition, and its
installer would write a cut-off filesystem that does not boot.

| File | What it is |
|---|---|
| `ExperienceUI-1.0.3-jkm-lx2.zip` | TWRP zip with the fitted system image (as `system.img.NNN` pieces). Signed with the public AOSP test key (Huawei's stock recovery rejects it; use TWRP). |
| `ExperienceUI-1.0.3-jkm-lx2.zip.sha256` | Checksum (also read by Settings › System updates). |
| `repack-manifest.json`, `verification.json` | Build record and static image checks. |

## What the installer does

1. Checks the system partition is at least as large as the image (22,573,744,128 bytes; a
   stock JKM-LX2 is refused here) and that the zip holds every piece of the image.
2. Reads the whole image out of the zip and checks its SHA-256 (several minutes). If TWRP
   cannot read it, it stops here, **before anything is written**.
3. Writes the image to the system partition, piece by piece, streamed from the zip (TWRP's
   `/tmp` is RAM and too small for it; several minutes).
4. Verifies the written partition against the image's SHA-256 (several minutes).

It writes **only the system partition**. vbmeta (keep your official vbmeta), kernel,
ramdisk, recovery and data are not touched, and nothing is wiped.

## Install

1. In TWRP: **Backup › System** (and Data if you like) to the SD card.
2. **Install ›** `ExperienceUI-1.0.3-jkm-lx2.zip`.
3. **Reboot System**.

Coming from Experience UI 1.0.1 (which checks the generic GSI manifest), install this zip
by hand once. From 1.0.2-jkm-lx2 on, the phone's updater reads
`experience-ui-11-jkm-lx2.json`, so **Settings › System updates › Install method: TWRP**
only offers builds fitted to this phone.

## How it is built

`.github/workflows/experience-ui-jkm-lx2.yml` takes the published, verified 1.0.3 GSI
image (no apps rebuilt), points `ro.experience.updater.uri` at the JKM-LX2 manifest, adds
`ro.experience.device=jkm-lx2`, shares identical data blocks again with
`scripts/gsi/ext4-dedup.c` (AndyYan's base GSI ships deduplicated this way; editing it
unshares them and costs ~700 MiB) and resizes the ext4 filesystem to exactly the partition
size (`scripts/gsi/fit-device-image.py`). Every file's content, type and mode is compared
before and after the deduplication. The build fails if anything changed, if the contents
do not fit, or if less than 16 MiB would be free.

Like the base GSI, the deduplicated system partition mounts **read-only**: remounting
`/system` read-write (for example to edit files in it) does not work. Root via phh-su is
unaffected.

Not boot-tested by CI.

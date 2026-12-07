# Experience UI 1.0.2 for the Huawei Y9 2019 (JKM-LX2)

The Experience UI 1.0.2 GSI, **fitted to the JKM-LX2 system partition** (2,508,193,792
bytes) and packaged as a TWRP zip.

**Do not flash the generic `ExperienceUI-1.0.2-arm64_bgS.zip` on this phone.** Its
system image is 3,270,725,632 bytes, about 760 MB larger than the partition, and its
installer would write a cut-off filesystem that does not boot.

| File | What it is |
|---|---|
| `ExperienceUI-1.0.2-jkm-lx2.zip` | TWRP zip with the fitted `system.img`. Signed with the public AOSP test key (Huawei's stock recovery rejects it; use TWRP). |
| `ExperienceUI-1.0.2-jkm-lx2.zip.sha256` | Checksum (also read by Settings › System updates). |
| `repack-manifest.json`, `verification.json` | Build record and static image checks. |

## What the installer does

1. Checks the system partition is at least as large as the image.
2. Reads the whole image out of the zip and checks its SHA-256. If TWRP cannot read it,
   it stops here, **before anything is written**.
3. Writes `system.img` to the system partition, streamed from the zip (TWRP's `/tmp` is
   RAM and too small for it).
4. Verifies the written partition against the image's SHA-256.

It writes **only the system partition**. vbmeta (keep your official vbmeta), kernel,
ramdisk, recovery and data are not touched, and nothing is wiped.

## Install

1. In TWRP: **Backup › System** (and Data if you like) to the SD card.
2. **Install ›** `ExperienceUI-1.0.2-jkm-lx2.zip`.
3. **Reboot System**.

Coming from Experience UI 1.0.1 (which checks the generic GSI manifest), install this zip
by hand once. From 1.0.2-jkm-lx2 on, the phone's updater reads
`experience-ui-11-jkm-lx2.json`, so **Settings › System updates › Install method: TWRP**
only offers builds fitted to this phone.

## How it is built

`.github/workflows/experience-ui-jkm-lx2.yml` takes the published, verified 1.0.2 GSI
image (no apps rebuilt), points `ro.experience.updater.uri` at the JKM-LX2 manifest, adds
`ro.experience.device=jkm-lx2`, and resizes the ext4 filesystem to exactly the partition
size with `resize2fs` (`scripts/gsi/fit-device-image.py`). The build fails if the
contents do not fit or would leave less than 16 MiB free.

Not boot-tested by CI.

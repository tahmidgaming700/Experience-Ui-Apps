Experience UI 1.0.3 for the Huawei Y9 2019 (JKM-LX2) - TWRP zip ({name})
======================================================================

This is the Experience UI 1.0.3 GSI fitted to the JKM-LX2 system partition. The generic GSI
zip is not made for this phone and must not be flashed on it.

ONLY FOR A REPARTITIONED JKM-LX2. This build is for a JKM-LX2 whose system partition was
repartitioned to 22,573,744,128 bytes (5,511,168 blocks of 4096). The system image is exactly that
size, so a stock JKM-LX2 (system partition 2,508,193,792 bytes) cannot install it: the installer
sees the smaller partition and stops before writing anything. In the zip the image is split into
128 MiB pieces (system.img.000, system.img.001, ...), because this phone's TWRP unzip holds a
whole entry in memory; to get the plain image on a computer, join them in order
(cat system.img.* > system.img; that needs about 22.6 GB free, or
cat system.img.* | cp --sparse=always /dev/stdin system.img for a sparse file on Linux).
Checking, writing and verifying 22 GB in the recovery takes
several minutes for each step: leave the phone connected to a charger and do not interrupt it.

What the installer does:
  * checks the system partition is at least as large as the image, and reads the whole
    image out of the zip and checks its SHA-256, BEFORE writing anything;
  * writes the image (its pieces, in order) to the system partition, streamed from the zip;
  * verifies the written partition against the image's SHA-256.
What it does NOT touch: vbmeta (your official vbmeta stays), kernel, ramdisk,
recovery, data. No wipe.

Install:
  1. In TWRP, Backup > System (and Data if you want), to the SD card.
  2. Install > this zip.  (Or Settings > System updates > Install method: TWRP.)
  3. Reboot System.

The device's updater checks experience-ui-11-jkm-lx2.json, so later builds offered
to this phone are fitted to it too.

Signed with the public AOSP test key, so Huawei's stock recovery rejects it; use TWRP.

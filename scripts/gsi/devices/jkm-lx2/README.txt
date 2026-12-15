Experience UI 1.0.3 for the Huawei Y9 2019 (JKM-LX2) - TWRP zip ({name})
======================================================================

This is the Experience UI 1.0.3 GSI fitted to the JKM-LX2 system partition
(2,508,193,792 bytes). The generic GSI zip is about 760 MB too large for this phone
and must not be flashed on it.

What the installer does:
  * checks the system partition is at least as large as the image, and reads the whole
    image out of the zip and checks its SHA-256, BEFORE writing anything;
  * writes system.img to the system partition, streamed from the zip;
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

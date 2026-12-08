Experience UI 2.0 for the Huawei Y9 2019 (JKM-LX2) - TWRP zip ({name})
======================================================================

This is the Experience UI 2.0 GSI (Android 12L, built on ponces' Pixel Experience 12.1)
fitted to the JKM-LX2 system partition (2,508,193,792 bytes). The generic 2.0 GSI image is
too large for this phone and must not be flashed on it. To fit, the Android 10-12 VNDK
APEXes (v29, v30, v31; this phone's EMUI 9.1 vendor uses VNDK 28, which is kept) and a few
optional Google apps were removed; the list is in experience-build-info.json
("removed_for_device") and in the release notes.

FORMAT DATA IS REQUIRED when coming from Android 11 (Experience UI 1.x, or any Android 11
GSI): Android 12 cannot use Android 11 user data. Back up what you need first. The installer
itself wipes nothing.

What the installer does:
  * refuses to install unless the vendor partition reports ro.vndk.version=28 (the stock
    EMUI 9.1 vendor), read from /vendor/build.prop or /vendor/default.prop (then TWRP's
    getprop); no value also refuses, and nothing is written;
  * checks the system partition is at least as large as the image, and reads the whole
    image out of the zip and checks its SHA-256, BEFORE writing anything;
  * writes system.img to the system partition, streamed from the zip;
  * verifies the written partition against the image's SHA-256.
What it does NOT touch: vbmeta (your official vbmeta stays), kernel, ramdisk,
recovery, vendor, data.

Install:
  1. In TWRP, Backup > System and Data, to the SD card.
  2. Install > this zip.
  3. Coming from Android 11 / Experience UI 1.x: Wipe > Format Data (type yes).
  4. Reboot System.

The device's updater checks experience-ui-12-jkm-lx2.json, so later 2.0 builds offered to
this phone are fitted to it too. 1.x phones keep reading experience-ui-11-jkm-lx2.json and
are never offered 2.0 automatically (it needs the data wipe).

Root: Pixel Experience has no phh-su, so there is no su for apps. It is a userdebug build:
USB debugging is on without authorization and adb root works; turn USB debugging off in
Developer options if others can reach the phone. Magisk should work as described in the
Experience UI root beta but is NOT tested on 2.0 or on this phone (Android 12 needs Magisk
v24+; on this Huawei it goes in recovery_ramdisk). Settings > System updates > Install
method: TWRP needs root.

Device identity: the Pixel Experience base (PixelPropsUtils, unchanged by Experience UI)
reports a Pixel device identity to some Google apps; see the 2.0 release notes.

Signed with the public AOSP test key, so Huawei's stock recovery rejects it; use TWRP.
This build has not been booted on a JKM-LX2.

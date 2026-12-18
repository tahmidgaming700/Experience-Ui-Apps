Experience UI 2.0 for the Huawei Y9 2019 (JKM-LX2) - TWRP zip ({name})
======================================================================

This is the Experience UI 2.0 GSI (Android 12L, built on ponces' Pixel Experience 12.1, with
phh-su built in) fitted to the JKM-LX2 system partition. The generic 2.0 GSI zip is not made
for this phone and must not be flashed on it. The Android 10-12 VNDK APEXes (v29, v30, v31; this
phone's EMUI 9.1 vendor uses VNDK 28, which is kept) and a few optional Google apps were removed
(the list made for the stock partition, kept as it was); it is in experience-build-info.json
("removed_for_device") and in the release notes.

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

YOUR DATA IS KEPT. The installer writes only the system partition and never wipes or formats
anything. Upgrading from Experience UI 1.x keeps your apps and data: this is a dirty upgrade
from Android 11 (LineageOS 18.1 based 1.x) to Android 12 (Pixel Experience 12.1 based 2.0). It
has NOT been tested and you do it at your own risk. Do not wipe anything: going from 1.x to 2.0
is not "a different ROM", even though the base changes.

BACK UP FROM ANDROID FIRST. This phone's TWRP cannot decrypt EMUI's encrypted /data, so it
cannot back up Data at all (it is not offered under Backup). Before upgrading, copy your photos
and files to the microSD card or a computer, and back up app data with Google backup or each
app's own export. A TWRP backup of System is still worth making (it helps if the install itself
fails), but it cannot bring 1.x back on its own: once Android 12 has started on your data, a
System restore is unlikely to boot. If the phone does not boot after the upgrade, the last
resort is Wipe > Format Data (type yes), which erases everything on the phone, including
internal storage; only your own backups survive it.

If you added Magisk to 1.x, remove it before upgrading (flash Magisk-uninstall.zip in TWRP, or
your stock boot/ramdisk image): 2.0 has phh-su built in, and Android 11 Magisk modules can stop
Android 12 from booting.

What the installer does:
  * refuses to install unless the vendor partition is the stock EMUI 9.1 vendor (VNDK 28):
    ro.vndk.version=28 read from /vendor/build.prop or /vendor/default.prop (then TWRP's
    getprop). If ro.vndk.version is not set anywhere, the vendor's own Android version is
    used instead: ro.vendor.build.version.sdk=28 (or ro.build.version.sdk=28 in
    /vendor/build.prop) means Android 9 = VNDK 28. Any other value, or nothing that
    identifies the vendor as Android 9, refuses, and nothing is written;
  * checks the system partition is at least as large as the image, and reads the whole
    image out of the zip and checks its SHA-256, BEFORE writing anything;
  * writes system.img to the system partition, streamed from the zip;
  * verifies the written partition against the image's SHA-256.
What it does NOT touch: vbmeta (your official vbmeta stays), kernel, ramdisk,
recovery_ramdisk, erecovery_ramdisk, vendor, data.

Install from Experience UI 1.x Settings (TWRP install). This needs:
  * Experience UI 1.0.3 (its Settings, or newer). 1.0.2's Settings, including the separate
    TWRP OTA Settings update for 1.0.2, cannot do this install on this phone: update to 1.0.3
    first, or install by hand (below);
  * a microSD card with about 1.3 GB free for the zip (plus room for a System backup): this
    phone's TWRP cannot read the encrypted internal storage, so Settings saves the zip there;
  * phh's Superuser app on 1.x: 1.x has phh's su but not its Superuser app. Install "Phh's
    SuperUser" (me.phh.superuser) from F-Droid or IzzyOnDroid and open it once, or Settings'
    root request is denied (nothing is written then).
Steps:
  1. Back up your files and app data from Android (see above); optionally a TWRP backup of
     System to the microSD card.
  2. Settings > System updates: when Experience UI 2.0 is offered, download it and choose
     Install method: TWRP. Settings asks phh-su for root (allow it in Superuser), writes the
     install command for TWRP (OpenRecoveryScript; install only, no wipe) and reboots to TWRP,
     which installs this zip.
  3. When TWRP has finished, tap Reboot System. Do not wipe anything. Experience UI 2.0 should
     start with your apps and data (untested; the first Android 12 boot takes longer).

Install by hand in TWRP:
  1. Back up your files and app data from Android (see above). Copy this zip to the microSD
     card (TWRP cannot read the encrypted internal storage).
  2. Optionally Backup > System, to the microSD card.
  3. Install > this zip, from the microSD card.
  4. Reboot System. Do not wipe anything.

The device's updater checks experience-ui-12-jkm-lx2.json after the upgrade, so later 2.0
builds offered to it are fitted to it too. Experience UI 1.x phones read
experience-ui-11-jkm-lx2.json, which offers this 2.0 build when it is published with the
Android 11 offer turned on.

Root: phh-su (phh's Superuser, exactly as phh's own Android 12L build ships it) is built in, as
in Experience UI 1.x, and on 2.0 the Superuser app is built in too: apps ask for root through
it, and Settings > System updates > Install method: TWRP is meant to use it (not yet tried on a
phone). Magisk is not included and not needed; this zip does
not touch recovery_ramdisk or erecovery_ramdisk. It is a userdebug build: USB debugging is on
without authorization and adb root works; turn USB debugging off in Developer options if
others can reach the phone.

Device identity: the Pixel Experience base (PixelPropsUtils, unchanged by Experience UI)
reports a Pixel device identity to some Google apps; see the 2.0 release notes.

Signed with the public AOSP test key, so Huawei's stock recovery rejects it; use TWRP.
This build has not been booted on a JKM-LX2, and the upgrade from 1.x keeping data has not
been tried on any device.

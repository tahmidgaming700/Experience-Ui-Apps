Pixel Experience 12.1 + new recovery - personal build for one Huawei Y9 2019 (JKM-LX2) - TWRP zip ({name})
======================================================================

THIS ERASES THE WHOLE PHONE: internal storage, apps and accounts. Back up first.
The microSD card is not erased.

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

NOT BOOT-TESTED. Nobody has installed this zip on a phone, booted the system it writes or
started the recovery it writes. Keep a way back (see "Going back").

What it is
  * system.img: ponces' Pixel Experience 12.1 slim GSI (treble_build_pe v416, Android 12L,
    security patch 2022-11-05, userdebug), unmodified except for what had to go so that it fit
    the stock 2,508,193,792-byte system partition (kept as it was for the repartitioned
    22,573,744,128-byte one): the VNDK v29/v30/v31 APEXes (this phone's
    EMUI 9.1 vendor uses VNDK 28, which is kept, with vndk.current) and a few Pixel-only or
    US-carrier-only apps (the list and the reason for each are in experience-build-info.json,
    "removed_for_device", and in the release notes). No Experience UI app, overlay, boot
    animation, sound or property is in it, not even Experience Settings, and no root (su).
    Pixel Experience's own setup wizard and Google apps are kept.
  * recovery.img: a new recovery for recovery_ramdisk, a TWRP 3.7.0_11 build for this phone
    restyled to look like a stock Android recovery, with a Pixel-style "Installing system
    update..." animation. It is what finishes the installation (below).

What the installer does
  1. Checks, before writing anything: the recovery reports the device jkm (JKM-LX*, Jackman),
     or only the chip, kirin710: then it warns, stops if the recovery or the vendor names
     another Huawei/Honor model (JSN-L21, MAR-LX1A, ...), and the system partition must be
     exactly the repartitioned JKM-LX2's 22,573,744,128 bytes (the owner's size: not known to
     be unique to the JKM-LX2, so install this zip only on a Huawei Y9 2019); the vendor
     is the stock EMUI 9.1 vendor (VNDK 28; without ro.vndk.version, a vendor that says
     Android 9 / SDK 28); the system and recovery_ramdisk partitions exist and are large
     enough; /cache can be mounted and written; both images in the zip have the right size and
     the whole of each, read out of the zip, matches its SHA-256. Any failure: nothing written.
  2. Writes system.img to system and verifies it (SHA-256 of the written partition).
  3. Writes recovery.img to recovery_ramdisk and verifies it (SHA-256 of the written bytes).
  4. Writes /cache/recovery/openrecoveryscript with four TWRP commands:
       format data
       cmd <erase check: if /data/system, /data/data or /data/app survived the format,
            restart into the recovery with an "ERASE FAILED" script instead of going on>
       wipe cache
       reboot system
  5. Restarts into the new recovery (as TWRP's own Reboot > Recovery does). The new recovery
     runs that script: Format Data (erases /data, internal storage included), the check, wipe
     cache, then starts Pixel Experience. The first start takes several minutes.
It worked if the phone ends in Pixel Experience's setup wizard. If it shows your old lock
screen or apps, or keeps restarting, it was NOT erased: start the recovery (Power + Volume Up),
Factory data reset, then Reboot system now. TWRP ignores a failed Format Data in a script; the
erase check catches that: the recovery then stops on its main list ("Installation failed.",
details in Advanced options > View recovery logs). Choose Factory data reset there, then Reboot
system now.
If the phone does not restart by itself within 30 seconds, the installer ends with an error on
purpose (system and the new recovery are written and the erase is scheduled; a "successful"
end would let TWRP start Android on the unerased data). Restart into RECOVERY, never system:
in TWRP Reboot > Recovery; in the new recovery Advanced options > Reboot recovery (or Reboot
recovery on its result screen).
If Android starts instead of the recovery, the phone is NOT erased and Android may have deleted
the scheduled erase: start the recovery and use Factory data reset, then Reboot system now.
It never touches vendor, kernel/boot, vbmeta, the eRecovery partitions or the microSD card,
and it never writes userdata itself: the erase is TWRP's Format Data, which this phone's TWRP
needs because it cannot decrypt Huawei's file-based encryption.

If the recovery write fails, the installer stops before scheduling the erase: nothing is erased.
Install the zip again from the same TWRP session (it is still running from memory). If that
fails too, flash a recovery from a computer in fastboot (power off, hold Volume Down and plug in
USB): fastboot flash recovery_ramdisk <the recovery image from the release, or your
ExperienceTWRP / stock recovery image>, boot recovery (Power + Volume Up) and Format Data.

Install from Settings (the phone's current Experience Settings)
  Settings > System updates > channel: beta > download > Install method: TWRP. Settings saves
  the zip on the microSD card, asks for root, and restarts into TWRP, which installs it.
  Settings' texts "keeps your data: don't wipe" and "tap Reboot System" are wrong for this
  build: it erases the phone itself, and if TWRP shows a result, reboot to Recovery, not System.

Install by hand in TWRP
  1. Back up everything you want to keep, from Android, to the microSD card or a computer
     (this TWRP cannot back up Data).
  2. Copy this zip to the microSD card.
  3. TWRP > Install > this zip. Do not wipe anything yourself: the zip schedules Format Data.

Recovery only
  The release also has the recovery image alone:
    fastboot flash recovery_ramdisk <recovery image>
  Never flash it to erecovery_ramdisk.

Going back
  There is no data to go back to (the phone is erased). To return to Experience UI 2.0 or 1.x,
  install that build's TWRP zip from the new recovery and Format Data. To put the previous
  recovery back: fastboot flash recovery_ramdisk ExperienceTWRP-jkm-lx2.img (or your stock
  recovery_ramdisk backup).

Pixel Experience reports a Pixel device identity to some Google apps (PixelPropsUtils, in the
upstream base; not added or changed by this build). It is a userdebug build: USB debugging is
on without authorization; turn it off in Developer options if others can reach the phone.

Signed with the public AOSP test key, so Huawei's stock recovery rejects it; use TWRP.

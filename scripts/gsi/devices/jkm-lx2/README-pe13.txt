Pixel Experience 13 (Android 13) - personal build for one Huawei Y9 2019 (JKM-LX2) - TWRP zip ({name})
======================================================================

KEEPS YOUR DATA - BACK UP FIRST. The installer writes only the system partition and wipes
nothing. This phone's TWRP cannot decrypt Huawei's encrypted /data, so it cannot back up Data:
back up photos, files and app data from Android first (microSD card or a computer).

NOT BOOT-TESTED. Nobody has installed this zip on a phone or booted the system it writes.
Android 13 on this phone's stock EMUI 9.1 kernel (4.9) is expected to work from what is known
about Android 13 GSIs on 4.9 kernels, but that is not proof for this phone.

What it is
  * system.img: ponces' Pixel Experience 13 slim GSI (treble_build_pe v2023.09.14, the last
    Pixel Experience 13 build; Android 13, security patch 2023-08-05, userdebug), unmodified
    except for what had to go so that it fits this phone's 2,508,193,792-byte system partition:
    the VNDK v29/v30/v31/v32 APEXes (this phone's EMUI 9.1 vendor uses VNDK 28, which is kept,
    with vndk.current) and the screen-off touch gestures app (needs a LineageOS touch HAL the
    EMUI vendor does not have). The list and the bytes each held are in
    experience-build-info.json, "removed_for_device". No Experience UI app, overlay, boot
    animation, sound or property is in it, and no root (su). Pixel Experience's own setup
    wizard and Google apps are kept.
  * The slim base does not include Google TTS, Sound Amplifier, Google Photos or the Google app
    (ponces' slim variant leaves them out); all four can be installed from the Play Store.
  * Pixel Experience's framework contains PixelPropsUtils (upstream, unchanged): it reports a
    Pixel device identity to some Google apps. This build adds no spoofing of its own.

What the installer does
  1. Checks, before writing anything: the recovery reports the device jkm (JKM-LX*, Jackman),
     or only the chip, kirin710 (some JKM-LX2 recoveries and systems report nothing else): then
     it warns that the recovery names only the Kirin 710 and lets the next checks decide, stops
     if the recovery or the vendor names another Huawei/Honor model (JSN-L21, MAR-LX1A, ...),
     shows any JKM name in the vendor or the device tree, and the system partition must be
     exactly the JKM-LX2's 2,508,193,792 bytes (measured on one phone only: not known to be
     unique to the JKM-LX2, so install this zip only on a Huawei Y9 2019); the vendor
     is the stock EMUI 9.1 vendor (VNDK 28; without ro.vndk.version, a vendor that says
     Android 9 / SDK 28); the system partition exists and is large enough; system.img in the zip
     has the right size and, read in full out of the zip, matches its SHA-256. Any failure:
     nothing written. It also reads which Android version is installed now (read-only).
  2. Writes system.img to system.
  3. Verifies the written partition (SHA-256, read back from the device).
  4. Stops. It does not reboot: tap "Reboot system now".
It never touches the recovery, kernel/boot, vbmeta, vendor, userdata, cache, the eRecovery
partitions or the microSD card.

Install (from the microSD card)
  1. Back up from Android (see above).
  2. Copy {name}.zip to the microSD card (internal storage is not readable in the recovery).
     Check it on a computer first: sha256sum -c {name}.zip.sha256
  3. Start the recovery (power off; unplug USB; hold Power + Volume Up).
  4. "Apply update from SD card" > {name}.zip. Do not wipe anything.
  5. When it says "Done", tap "Reboot system now". The first start of Android 13 takes several
     minutes.

If it does not start (keeps restarting, or the boot animation runs for more than 15 minutes)
  Start the recovery (Power + Volume Up, USB unplugged) > "Factory data reset" (this ERASES the
  phone: internal storage, apps, accounts; the microSD card is not erased) > "Reboot system now".
  To go back to Android 12L instead, install the Pixel Experience 12.1 personal zip the same way
  (it erases the phone; Android cannot go back to an older version on the same data).

If the system write does not verify
  Nothing else was touched. Do not reboot: install the zip again.

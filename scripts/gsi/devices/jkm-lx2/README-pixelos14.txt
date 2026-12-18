PixelOS 14 (Android 14) - personal build for one Huawei Y9 2019 (JKM-LX2) - TWRP zip ({name})
======================================================================

THIS ZIP CHANGES THE KERNEL, AND THE RECOVERY USES THE SAME KERNEL. If the new kernel does not
start on this phone, neither Android nor the recovery starts, and the only way back is fastboot
from a computer with the kernel backup this zip saves on the microSD card first (see "If
nothing starts" below). Have a computer with fastboot ready before you install it.

KEEPS YOUR DATA - BACK UP FIRST. Nothing is wiped. This phone's TWRP cannot decrypt Huawei's
encrypted /data, so it cannot back up Data: back up photos, files and app data from Android
first (microSD card or a computer). Android 14 with a different kernel may still need a factory
reset (it erases the phone) - see "If Android 14 does not start".

NOT BOOT-TESTED. Nobody has installed this zip on a phone or booted the system it writes.

BUILT FOR A REPARTITIONED JKM-LX2: the owner's JKM-LX2, whose system partition was repartitioned
to 22,573,744,128 bytes. The EROFS image is much smaller than that partition (the rest of the
partition is left as it is). With a recovery that reports only kirin710, the installer requires
exactly 22,573,744,128 bytes, so a stock JKM-LX2 (2,508,193,792 bytes) is refused there and
nothing is written.

What it is
  * system.img: MisterZtr's PixelOS 14 slim GSI (PixelOS_gsi v2024.08.24, the last release;
    the project was archived in September 2024; Android 14 QPR3 AP2A.240805.005.F1, security
    patch 2024-08-05, userdebug, adb without authorisation), as an EROFS image (the read-only
    compressed filesystem EMUI 9.1 itself uses for system) because as ext4 it did not fit the
    stock 2,508,193,792-byte system partition without removing Google features (kept as it was
    for the repartitioned 22,573,744,128-byte one). Left out:
    the VNDK v29-v33 APEXes (this phone's EMUI 9.1 vendor uses VNDK 28, which is kept, with the
    platform's v34) and the screen-off touch gestures app (needs a LineageOS touch HAL the EMUI
    vendor does not have). The list and the bytes each held are in experience-build-info.json,
    "removed_for_device". Every other file is the base's, byte for byte, with the same owner,
    mode and SELinux label. No Experience UI app, overlay, boot animation, sound or property,
    and no root (su). The EROFS format is the old one the phone's EMUI 9.1 kernels read (LZ4 in
    4 KiB clusters, legacy index, no zero padding); the build decoded every cluster the way their
    driver does. Linux 7.0 and later on a computer cannot read this format ("Structure needs
    cleaning"); that is expected and does not affect the phone.
  * The slim base does not include Google Search, Maps, Photos, Gmail, Emoji / AI wallpapers,
    TalkBack or Android Auto; all can be installed from the Play Store.
  * kernel.img: Iceows' (Raphael Mounier) patched Kirin 710 EMUI 9.1 kernel
    Kirin710_EMUI9.1_PM-2025.11.16-04_35.img (Linux 4.9.148+, from
    github.com/Iceows/android_kernel_huawei_kirin710-9 at commit 259fed3e), unmodified. It adds
    the loop-device (LOOP_CONFIGURE and related) and mount backports that Android 14 needs; the
    stock 4.9.148 kernel does not start Android 14 according to the community reports this
    build relies on. Its command line sets SELinux to PERMISSIVE ("PM"), so SELinux does not
    enforce its rules on this phone. It is a third-party kernel, built on someone else's
    computer, and its patches to Huawei's TEE driver tell the TEE that the vendor's keymaster,
    gatekeeper, fingerprint, touch and media services are the stock Huawei binaries.
  * PixelOS's framework contains PropImitationHooks (upstream, unchanged): it reports Pixel
    device identities to some Google apps, blocks key attestation for Google Play services'
    integrity check, and can report a different security patch and first API level to it. This
    build adds no spoofing of its own.

What the installer does
  1. Checks, before writing anything: the recovery reports a JKM device (any Y9 2019 / Enjoy 9
     Plus variant; it cannot tell the JKM-LX2 apart), or only the chip, kirin710 (some JKM-LX2
     recoveries and systems report nothing else; Jackman counts as a JKM). With only kirin710
     it warns and lets the next checks decide: no other Huawei/Honor model (JSN-L21,
     MAR-LX1A, ...) in the recovery's or the vendor's properties, the system partition must be
     exactly the repartitioned JKM-LX2's 22,573,744,128 bytes (the owner's size: not known to
     be unique to it), and the kernel
     partition must hold the stock JKM-LX2 9.1.0.373 kernel or this
     Iceows kernel; with any other kernel it stops (nothing identifies the phone, and a JKM
     kernel on another Kirin 710 phone would leave neither Android nor the recovery
     starting). The vendor is the stock EMUI 9.1 vendor
     (VNDK 28); the system and kernel partitions exist and are large enough, and the kernel
     partition holds an Android boot image; the microSD card is mounted and has room;
     system.img (stored as 128 MiB pieces system.img.000, system.img.001, ..., because this
     phone's TWRP unzip holds a whole entry in memory; on a computer, cat system.img.* >
     system.img joins them) and kernel.img in the zip have the right sizes and, read in full out
     of the zip, match their SHA-256. Any failure: nothing written. It says whether the current kernel is
     the stock 9.1.0.373 kernel, this Iceows kernel or an unknown one. Only Android 13 -> 14 is
     a supported keep-data upgrade; from older versions it warns that a Factory data reset
     will most likely be needed.
  2. Copies the whole current kernel partition to the microSD card,
     Download/ExperienceUpdates/backup-kernel-<stock|iceows|unknown>-<date>.img, with
     .img.sha256 and a restore note (.txt), never over an existing file, and checks the copy
     read back from the card. Nothing is written before this copy verifies. Its last screen
     names the STOCK kernel backup to use with fastboot (on a reinstall: the earlier
     backup-kernel-stock-*.img).
  3. Writes and verifies system (SHA-256, read back from the device). If that fails it stops
     with the old kernel still in place, so the recovery works and the zip can be installed
     again.
  4. Writes and verifies the kernel (once more if needed; if it still does not verify it writes
     the backup back).
  5. Stops. It does not reboot: tap "Reboot system now".
It never touches the recovery, vbmeta, vendor, userdata, cache or the eRecovery partitions, and
on the microSD card it only adds the backup files.

Install (from the microSD card)
  1. Back up from Android (see above). Keep the Pixel Experience 13 zip on the card too: it is
     the way back that keeps data.
  2. Copy {name}.zip to the microSD card (internal storage is not readable in the recovery).
     Check it on a computer first: sha256sum -c {name}.zip.sha256
  3. Start the recovery (power off; unplug USB; hold Power + Volume Up).
  4. "Apply update from SD card" > {name}.zip. Do not wipe anything.
  5. When it says "Done", tap "Reboot system now". The first start of Android 14 takes several
     minutes. Afterwards copy the backup-kernel-stock-*.img (and the other backup files)
     from the card to a computer.

If Android 14 does not start but the recovery does
  Start the recovery (Power + Volume Up, USB unplugged) > "Factory data reset" (this ERASES the
  phone: internal storage, apps, accounts; the microSD card is not erased) > "Reboot system now".
  To go back to Android 13 instead: restore the old kernel (below), then install the Pixel
  Experience 13 zip; if Android 14 already started once, Android 13 will also need a factory
  reset (Android cannot go back to an older version on the same data).

If nothing starts (no Android, no recovery)
  1. Copy the stock kernel backup, backup-kernel-stock-<date>.img, from the microSD card
     (Download/ExperienceUpdates) to a computer (card reader, or another phone).
  2. Phone off, hold Volume Down and plug in USB: the phone starts in fastboot.
  3. fastboot flash kernel backup-kernel-stock-<date>.img
  4. Unplug, hold Power + Volume Up: the recovery starts again. Android 14 does not start on the
     old kernel: install the Pixel Experience 13 zip from the card.

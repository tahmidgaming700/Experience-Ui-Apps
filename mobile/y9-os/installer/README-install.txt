Altura OS Mobile 1.1 for the Huawei Y9 2019 (JKM) - INSTALL zip (experimental)
===============================================================================

Not tested on a phone. Nobody has run this on a phone yet. Read all of this first.

What it does (in TWRP: Install > this zip):
  - Checks first, and writes nothing if one fails: the phone is a JKM with the stock EMUI 9.1
    vendor (VNDK 28); the partition named "kernel" is exactly 25,165,824 bytes and holds a boot
    image; the battery is at 50 % or more; /data is mounted (f2fs or ext4) and has room for
    rootfs.img, home.img (if new) and 4 GiB to spare; every rootfs-part zip is next to this zip
    with the right pieces. (Internet Recovery is NOT required: it only prints a note if eRecovery
    is not Internet Recovery, then installs anyway.)
  - Saves the WHOLE kernel partition to /data/altura/backup/ and /data/altura/kernels/android.img
    (and to Download/ExperienceUpdates/ on a microSD card if one is mounted), and reads each copy
    back. Backups are never written over.
  - Writes rootfs.img (and home.img only if there is none yet) into /data/altura/, checking every
    piece and the whole file against their SHA-256.
  - Copies the restore kit to /data/altura/: to-android.zip and RESTORE.txt, so going back needs
    neither a computer nor a microSD card.
  - Creates a first-login password, shows it on the screen once and stores it only in
    /data/altura/config/initial-password.
  - Writes the Altura OS kernel to the kernel partition LAST, reads it back, writes it once more on
    a mismatch, and puts the saved kernel back if it still does not match.
  - Does NOT reboot, wipe, format or touch any other partition. Android's own files in /data are
    not opened. Altura OS does mount the data partition read-write at each Altura boot.

Before the first boot: copy the kernel backup (/data/altura/backup/*.img or the microSD copy) to a
computer.

Put these files in one folder on the microSD card:
  AlturaOS-Mobile-Y9-1.1-install.zip
  AlturaOS-Mobile-Y9-1.1-rootfs-part1.zip, -part2.zip, ... (all of them)

Internet Recovery is NOT required. You install from the normal Harmony Recovery (ExperienceTWRP)
or any TWRP. If eRecovery is not Internet Recovery the installer prints a short note and continues;
it does not refuse. If the new kernel ever fails to boot, restore the kernel backup the installer
made in /data/altura/backup (or the microSD copy) from any recovery (TWRP: Install to-android.zip)
or a computer (fastboot flash kernel <backup>.img) - see RESTORE.txt.

If a stock eRecovery screen appears, choose nothing. Hold Power to turn the phone off, then hold
Volume Down and plug in USB for fastboot mode.

Going back: see RESTORE.txt (also in /data/altura/ after the install).

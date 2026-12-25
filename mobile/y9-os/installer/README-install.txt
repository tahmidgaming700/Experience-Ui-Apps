Altura OS Mobile 1.0 for the Huawei Y9 2019 (JKM) - INSTALL zip (experimental)
===============================================================================

Not tested on a phone. Nobody has run this on a phone yet. Read all of this first.

What it does (in TWRP: Install > this zip):
  - Checks first, and writes nothing if one fails: the phone is a JKM with the stock EMUI 9.1
    vendor (VNDK 28); the partition named "kernel" is exactly 25,165,824 bytes and holds a boot
    image; eRecovery holds Internet Recovery; the battery is at 50 % or more; /data is mounted
    (f2fs or ext4) and has room for rootfs.img, home.img (if new) and 4 GiB to spare; every
    rootfs-part zip is next to this zip with the right pieces.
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
  AlturaOS-Mobile-Y9-1.0-install.zip
  AlturaOS-Mobile-Y9-1.0-rootfs-part1.zip, -part2.zip, ... (all of them)

If the install refuses because eRecovery is not Internet Recovery: install Internet Recovery
first, using its own release notes (release jkm-lx2-internet-recovery), then run this zip again.

If a stock eRecovery screen appears, choose nothing. Hold Power to turn the phone off, then hold
Volume Down and plug in USB for fastboot mode.

Going back: see RESTORE.txt (also in /data/altura/ after the install).

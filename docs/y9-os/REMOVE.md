# Remove Altura OS Mobile

> **Not tested on any phone.** Removal is tested only with fake partitions in sandbox tests.

Removal never wipes or formats anything and keeps your kernel backups.

## With the zip (TWRP)

TWRP > Install > `AlturaOS-Mobile-Y9-1.0-remove.zip` > swipe.

1. If the `kernel` partition does not already hold the recorded Android kernel, it writes
   `/data/altura/kernels/android.img` (or the newest matching backup on the microSD card in
   `Download/ExperienceUpdates/`) and reads it back. **If no verified Android kernel is
   available, it refuses and removes nothing.**
2. Only then it deletes `rootfs.img`, `state/`, `logs/`, `kernels/altura.img` and `.incoming/` in
   `/data/altura/`.
3. `home.img` (your files in Altura) is copied to the microSD card if there is room, and checked;
   otherwise it is kept in `/data/altura/` and a warning is printed.
4. It keeps `backup/`, `kernels/android.img`, `to-android.zip` and `RESTORE.txt`, unless a
   verified copy of the backup exists on the microSD card (then those go too).

After that you can delete what is left of `/data/altura` by hand in TWRP (File Manager), once
you have the kernel backup on your PC.

## With the PC script

    bash altura-y9-pc.sh remove <folder-with-the-zips>

with TWRP running and the phone on USB. It does the same steps.

## By hand (PC)

1. `fastboot flash kernel kernel-backup.img` (your PC copy), then `fastboot reboot`.
2. Start TWRP and delete `/data/altura` with the File Manager.

Nothing else on the phone was changed by Altura OS Mobile: no other partition was written.
Note that Linux mounted the data partition read-write at each Altura boot, so filesystem
metadata was written there.

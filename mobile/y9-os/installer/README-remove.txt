Altura OS Mobile 1.0 (experimental) - REMOVE zip
================================================

TWRP > Install > AlturaOS-Mobile-Y9-1.0-remove.zip > swipe.

1. It writes your saved Android kernel back to the kernel partition and reads it back (from
   /data/altura/kernels/android.img, or the matching backup on the microSD card). If no verified
   Android kernel is available it refuses and removes NOTHING.
2. Only then it deletes the Altura OS files in /data/altura: rootfs.img, state/, logs/, config/,
   kernels/altura.img, .incoming/.
3. home.img (your Altura files) is copied to Download/ExperienceUpdates/ on the microSD card if
   there is room and the copy verifies; otherwise it is kept in /data/altura and you can delete
   it by hand.
4. The restore kit (backup/, kernels/android.img, to-android.zip, RESTORE.txt) is kept, unless a
   verified copy of the Android kernel is on the microSD card; then it is deleted too, together
   with the backups of the Altura OS kernel. Backups of any other kernel are always kept.

Nothing is wiped and no other partition is touched. It never reboots by itself: tap Reboot
system now. You can delete what is left of /data/altura by hand (TWRP > Advanced > File Manager).
Not tested on a phone.

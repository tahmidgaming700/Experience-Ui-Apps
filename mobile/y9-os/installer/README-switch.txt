Altura OS Mobile 1.0 (experimental) - SWITCH zips
=================================================

AlturaOS-Mobile-Y9-1.0-to-android.zip
  Writes the saved Android kernel (/data/altura/kernels/android.img, the whole kernel partition,
  checked against its SHA-256 and manifest.json) to the kernel partition and reads it back.
  If that file is missing, it uses the matching kernel backup on the microSD card.
  A copy of this zip is in /data/altura/to-android.zip, so no microSD card is needed.

AlturaOS-Mobile-Y9-1.0-to-altura.zip
  Writes the saved Altura OS kernel (/data/altura/kernels/altura.img) to the kernel partition and
  reads it back. It refuses if the kernel partition holds anything other than the saved Android
  kernel (run the install zip again in that case).

Both: TWRP > Install > the zip > swipe, then Reboot system now. They write only the kernel
partition: on a mismatch they write once more, then put the previous kernel back. Nothing is
wiped. They never reboot by themselves.

With a computer instead: phone off, hold Volume Down, plug in USB (fastboot mode), then
  fastboot flash kernel <kernel backup .img>
Never repartition or resize the kernel partition. Never run "fastboot erase".
Not tested on a phone.

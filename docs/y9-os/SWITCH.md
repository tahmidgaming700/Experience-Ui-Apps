# Switch between Android and Altura OS Mobile

> **Not tested on any phone.** These steps are documented and tested only with fake partitions in
> sandbox tests; they are untested on a phone.

In 1.0 the `kernel` partition decides what starts:

- the **Altura OS kernel** (`4.9.148-altura-os`) starts Altura OS Mobile;
- **your previous kernel** (the full 25,165,824-byte backup, `/data/altura/kernels/android.img`)
  starts Android, unchanged.

Switching writes only the `kernel` partition, after checking the image against its `.sha256` and
`manifest.json`, and reads it back. Nothing else changes. TWRP (Power + Volume Up without USB)
is expected to start on both kernels: that follows from the boot design but is untested on a
phone with the Altura OS kernel. The fastboot route does not depend on it.

## From Altura to Android

- **The power menu → "Restart into Android".** After you confirm, this runs
  `/usr/libexec/altura-y9/bootctl android` as root (no password on the phone screen: a polkit
  rule allows exactly this command for the logged-in user). It checks that the
  partition is named exactly `kernel` or `kernel_a`, is exactly 25,165,824 bytes and holds a
  kernel it knows (the Altura image or the Android backup; otherwise it refuses: "unknown kernel
  in the partition"), verifies `kernels/android.img`, writes it, reads it back and restarts.
  If the read-back fails twice, it writes the previous image back; if that fails too, it does
  **not** restart and prints the exact recovery steps (below).
- **TWRP:** Install > `/data/altura/to-android.zip` (also in the release as
  `AlturaOS-Mobile-Y9-1.0-to-android.zip`) > swipe > Reboot > System.
- **PC:** `fastboot flash kernel kernel-backup.img` (your PC copy of the backup), then
  `fastboot reboot`. Or `bash altura-y9-pc.sh to-android <folder-with-the-zips>` with TWRP
  running.

## From Android to Altura

- **TWRP:** Install > `AlturaOS-Mobile-Y9-1.0-to-altura.zip` > swipe > Reboot > System. It
  writes `/data/altura/kernels/altura.img` after checking it.
- **PC:** `fastboot flash kernel AlturaOS-Mobile-Y9-1.0-kernel.img`, then `fastboot reboot`. Or
  `bash altura-y9-pc.sh to-altura <folder-with-the-zips>` with TWRP running.

There is no switch app in Android in 1.0.

## If the phone does not start after a switch

1. Hold Power until the phone is off. Hold Volume Down and plug in USB: fastboot mode.
2. `fastboot flash kernel kernel-backup.img` (your PC copy), then `fastboot reboot`.
3. Or start TWRP (Power + Volume Up without USB) and install `/data/altura/to-android.zip`.
4. Or start Internet Recovery (Power + Volume Up with USB; unverified on this phone) and use its
   TWRP the same way.

If a stock eRecovery screen appears, choose nothing. Hold Power to turn the phone off, then hold
Volume Down and plug in USB for fastboot.

Never repartition or resize `kernel`, and never flash any other partition.

# Personal build for the owner's Huawei Y9 2019 (JKM-LX2): Pixel Experience 13 with phh su (root)

A **personal build for one phone**, the repository owner's Huawei Y9 2019 (JKM-LX2). It is not an
EarthOS release. It is **pure Pixel Experience 13 (Android 13)** with **phh-su (root) added** and
no EarthOS apps, in one TWRP zip that **keeps your data**. It is the rooted variant of the
[plain Pixel Experience 13 personal build](jkm-lx2-personal-pe13.md), published as a separate
release family (tag `jkm-lx2-personal-pe13-su*`).

<!-- changelog -->
Pixel Experience 13 (Android 13) with phh su (root). Keeps your data - back up first.
Writes only the system partition: apps, accounts, internal storage, the recovery and the kernel are kept.
Pure Pixel Experience 13 (ponces' last PE 13 GSI, v2023.09.14, security patch 2023-08-05) with phh-su (root) added and no EarthOS apps.
Root is phh's superuser (phh-su), added exactly as pinned in scripts/gsi/phh-su/manifest.json - the files phh's own su builds carry: /system/bin/phh-su, /system/xbin/su, /system/etc/init/su.rc and the me.phh.superuser app. Its SELinux policy is checked against the image at build time and only missing statements are appended.
This is plain root. It adds no Play Integrity, SafetyNet, fingerprint or attestation spoofing of any kind.
The Harmony/EarthOS Updater (com.experience.updater) is preinstalled as a /system/app, so you can check for and install later builds from the phone; it gets root from phh-su at runtime.
Pixel Experience reports a Pixel device identity to some Google apps (PixelPropsUtils, upstream; this build adds no spoofing of its own). userdebug build: USB debugging is on without authorization, and `adb root` gives a root ADB shell from a computer.
It ships an EarthOS boot animation (our own earth-and-orbit mark, glassy on near-black) at /system/product/media, so it shows ahead of the base animation. The in-system "liquid glass" look is Pixel Experience's own Material You with background blur where the GPU supports it (not forced, and not boot-tested, so it may not render on this phone); no custom overlay is force-installed because an untrusted overlay would not apply on a GSI we did not build.
Not boot-tested: nobody has tried it on a phone. Install with the recovery's Apply update from SD card (the zip on the microSD card), then tap Reboot system now.
Needs the stock EMUI 9.1 vendor.
Installs on the stock JKM-LX2 system partition (2,508,193,792 bytes): no repartition is needed because the system is built as EROFS. Checking, writing and verifying the system image each take a few minutes.
<!-- /changelog -->

> **Only for a repartitioned JKM-LX2** (system partition 22,573,744,128 bytes), same as the plain
> build. The su variant is the identical PE 13 image with phh-su integrated on top after the pure
> image is verified; the image stays exactly the partition size.

## Honesty

Compile/structure-validation only. `boot_tested` is false — nobody has booted this on a device.
phh-su is ordinary root; there is no attestation or integrity spoofing. The phh-su payload is
pinned from phh's PE 12.1-era build; its SELinux policy is adapted to PE 13 at build time and any
gap surfaces in the `add-phh-su.py verify` step of the build.

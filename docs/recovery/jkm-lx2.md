# ExperienceTWRP for the Huawei Y9 2019 (JKM-LX2)

**Unofficial Experience build of TWRP 3.7.0_11.** This is not an official TWRP (TeamWin) release
and has nothing to do with Huawei. It is built from public source in GitHub Actions and is
published as a **pre-release**.

> **Not tested on a phone.** Nobody who made this image has run it on a JKM device. The checks
> below are static (header layout, partition size, files in the ramdisk, partition names).
> They show the image is shaped like the stock recovery and contains a complete TWRP. They do
> not show that it boots, that the screen or touch work, or that it can mount anything. Treat it
> as experimental and keep a way back to stock (see "Back up first").

## Which phones

Huawei Y9 2019 / Enjoy 9 Plus, codename JKM (Jackman), Kirin 710, on **EMUI 9.1 (Android 9)**.
Built and checked against the overseas firmware JKM-LGRP2-OVS 9.1.0.373, the single firmware
that covers JKM-LX1, JKM-LX2 and JKM-LX3. On EMUI 8.2 (the original Android 8.1 firmware) the
partition layout is different; do not use it there.

## You need an unlocked bootloader

Huawei stopped issuing bootloader unlock codes in 2018 and has not restarted. Fastboot will
refuse to flash `recovery_ramdisk` on a locked phone, and this image cannot unlock anything.
It is only useful if your bootloader is **already unlocked**. Third-party test-point/bootrom
methods for Kirin 710 phones exist; we have not evaluated them, do not endorse them, and they
can brick a phone.

On an unlocked phone the bootloader shows a warning screen at every boot; that is normal.
The image carries no AVB signature (the stock recovery does), which an unlocked bootloader is
expected to accept, as it does for other community recoveries on this platform (Iceows'
potter recovery image, reported to boot on JKM, has no AVB footer either). Unverified.

## Back up first

Keep a copy of your **stock recovery_ramdisk** before flashing anything.

- From a rooted shell (adb shell + su, or Magisk terminal):

      dd if=/dev/block/bootdevice/by-name/recovery_ramdisk of=/sdcard/recovery_ramdisk-stock.img
      sha256sum /sdcard/recovery_ramdisk-stock.img

  then copy it to your PC (`adb pull /sdcard/recovery_ramdisk-stock.img`). If
  `bootdevice/by-name/recovery_ramdisk` does not exist, try `recovery_ramdisk_a` (the GPT names
  carry an `_a` suffix on this phone).
- Without root: take `RECOVERY_RAMDISK` out of the official update package for **exactly your
  build number** (Settings > About phone). For 9.1.0.373 the stock image has sha256
  `0d50aafaab5272b9970fcd6458a5459e03528e479905d8a179cdbec97fd92cc9`; our helper
  `scripts/twrp/jkm_stock.py fetch <dir>` downloads and verifies it from Huawei's CDN.

## Flash

1. Verify the download: `sha256sum -c SHA256SUMS` (needs the files listed there next to it).
2. Reboot to fastboot: power off, hold **Volume Down** and plug in USB (or `adb reboot bootloader`).
3. Flash **only** the recovery_ramdisk partition:

       fastboot flash recovery_ramdisk ExperienceTWRP-jkm-lx2.img

4. Unplug, then hold **Power + Volume Up** to boot into recovery.

Do **not** flash it to `erecovery_ramdisk` (that removes Huawei's eRecovery rescue path) and
do **not** touch `recovery_vendor`: the phone's stock recovery_vendor provides the touch-screen
daemon and its libraries that this recovery relies on.

## Partitions TWRP will not flash, and backups you must not cross-restore

Inside TWRP, **Install > Install Image** is turned off for `oeminfo`, `nvme`,
`modemnvm_cust`, `modemnvm_update`, `vbmeta`, `kernel`, `recovery_vbmeta`, `recovery_vendor`
and the four `erecovery_*` partitions. They can still be backed up (worth doing once, to a
microSD card or PC).

- **oeminfo, nvme, modemnvm_\*** hold this phone's board ID, IMEI and radio calibration.
  Restore them **only from a backup of the same phone**. Restoring another phone's copy (or one
  downloaded from the internet) can lose your IMEI and mobile network, and is often not
  repairable at home.
- **kernel** is shared: this recovery boots with the same kernel as Android. A wrong kernel
  image breaks both, leaving fastboot as the only way back.
- **recovery_vendor / erecovery_\*** are left alone for the reasons above.

## Restore stock recovery

    fastboot flash recovery_ramdisk recovery_ramdisk-stock.img

(or `fastboot flash recovery_ramdisk RECOVERY_RAMDISK.img` with the image from the official
package of your build number).

## Restore stock eRecovery ("internet recovery")

eRecovery is Huawei's rescue mode that downloads a stock build over Wi-Fi; it lives on its own
`erecovery_ramdisk` partition, separate from `recovery_ramdisk`. To put the genuine stock
eRecovery back (for example after something else was flashed there), use the image **from the
official package of your exact build number** — never another phone's. For 9.1.0.373:

    python3 scripts/twrp/jkm_stock.py erecovery out/        # writes & verifies ERECOVERY_*.img

Needs an **unlocked bootloader**. An ordinary APK (the repo's DD Flasher included) cannot write
this partition without root; use fastboot from a PC, or dd from a rooted shell.

1. Back up the current partition first (rooted shell, or TWRP > Backup > eRecovery Ramdisk):

       dd if=/dev/block/bootdevice/by-name/erecovery_ramdisk of=/sdcard/erecovery_ramdisk-stock.img

   (try `erecovery_ramdisk_a` if the plain name is absent; copy it off the phone).
2. `adb reboot bootloader` (or power off, hold **Volume Down**, plug in USB).
3. Flash **only** the eRecovery ramdisk:

       fastboot flash erecovery_ramdisk ERECOVERY_RAMDIS.img

   The stock `erecovery_vendor` is byte-identical to `recovery_vendor` on this firmware; restore
   it the same way only if it too was changed. Do **not** flash `erecovery_vbmeta` unless you know
   you need it — a mismatched vbmeta can stop eRecovery from booting.
4. `fastboot reboot`. Boot eRecovery with **Power + Volume Up** while charging.

Note: Huawei has largely retired the eRecovery download servers for this model, so "Download
latest version and recovery" may still fail with *Getting package info failed* even with stock
eRecovery in place. To actually reinstall stock EMUI, the dload (three-button, `UPDATE.APP` on a
microSD card) route is more reliable than eRecovery.

### Flash your own recovery there without a PC

To *write* `erecovery_ramdisk` you don't need fastboot (a PC) or Android root, as long as you
already have a working recovery on `recovery_ramdisk`: that recovery runs as root. Use its
**Advanced > Terminal** — the GUI's *Install Image* is disabled for the `erecovery_*` partitions on
purpose, but the terminal is not. With the recovery image you want on the microSD:

    ls -l /dev/block/*/by-name/ 2>/dev/null | grep -i erecovery   # confirm the symlink name
    dd if=/dev/block/by-name/erecovery_ramdisk of=/external_sd/erecovery-backup.img   # back up
    dd if=/external_sd/<your-recovery>.img of=/dev/block/by-name/erecovery_ramdisk    # flash

`erecovery_ramdisk` is 32 MiB (GPT label `erecovery_ramdisk_a`), so the image must fit — a JKM
recovery image does. This replaces Huawei's stock eRecovery; revert by `dd`-ing the stock
`ERECOVERY_RAMDIS.img` back. Recovery slots are independent, so a bad image here cannot stop Android
or `recovery_ramdisk` from booting — worst case eRecovery just doesn't start.

## Reinstall stock with dload (phone only, no PC)

dload (the "three-button forced update") reinstalls the **full stock EMUI 9.1** from a microSD
card, with no computer. It is **not** eRecovery/internet recovery and does not use Huawei's
servers — it reads the firmware off the card. It **erases everything and removes a GSI** (Pixel
Experience included), returning the phone to stock Android 9.

> **Risks, stated plainly.** A wrong, truncated or interrupted package can hard-brick the phone,
> and with no PC there is then no fastboot way back. dload on EMUI 9.1 Kirin 710 is also not
> guaranteed to be enabled: it may just report *Software install failed* and refuse an older or
> unsigned package. Charge above ~60% first and do not disturb it.

1. Get the full stock firmware's `UPDATE.APP`. The package this repo pins is the overseas
   JKM-LGRP2-OVS 9.1.0.373 `update_full_base.zip` (2.6 GB, sha256 `a32c67f5…`, URL in
   `scripts/twrp/jkm_stock.py`). On the phone, download it, then extract `UPDATE.APP` from it —
   with a file manager / unzip app, or, in Termux with Python:

       python3 scripts/twrp/jkm_stock.py updateapp out/ --zip /sdcard/Download/update_full_base.zip

   (`updateapp` streams and size-checks `UPDATE.APP` and prints its sha256. Needs ~2.5 GB free.)
2. On a **FAT32** microSD card, make a folder named exactly `dload` at the card's root and copy
   the file in as `dload/UPDATE.APP`. Insert the card.
3. Power the phone **off** and keep the charger plugged in.
4. Hold **Volume Up + Volume Down + Power** together until the update screen appears, then release.
   It flashes stock and reboots itself; the first boot takes several minutes.

If the three-button screen never appears or it refuses the package, dload is disabled on this
build and there is no phone-only alternative — you would need a PC (fastboot or a test-point tool).

## What to expect (and what is not known)

- **Screen/touch: unknown.** The display uses the stock kernel; touch is Huawei THP and needs
  `aptouch_daemon` from the phone's own `recovery_vendor`, which this build starts the same way
  as the Iceows potter recovery it is based on. Third parties report that recovery (as SHRP)
  working on JKM phones; we could not confirm it. If touch does not work, adb is enabled in
  this build and may let you drive TWRP from a PC (`adb shell twrp ...`); that is also untested.
- **/data decryption: not supported.** EMUI 9.1 uses file-based encryption backed by Huawei's
  TEE. This build deliberately ships no Huawei TEE/keymaster binaries, so it cannot decrypt
  internal storage; file names on /data will show encrypted. Use a microSD card or USB-OTG
  for zips/images, or `adb sideload`.
- **Wiping /data: use Format Data only.** Wipe > **Format Data** (type `yes`) erases all of
  /data including internal storage, and is the only safe way to wipe /data with this build.
  The swipe **Factory Reset** and **Advanced Wipe > Data** normally keep internal storage; on
  this build they would delete the encryption keys while keeping the internal storage that is
  still encrypted with them, which would most likely leave EMUI unable to start (boot loop
  until Format Data). This build therefore refuses them on an encrypted /data ("Data was not
  wiped" in red); our patch for that is `patches/0002` in the device tree. The refusal is
  untested on a phone, so do not rely on it: just use Format Data.
- **No /data backups.** Without decryption TWRP cannot read the encrypted files, so Data is
  not offered under Backup. Back up your files from Android before you use this recovery.
- **System partitions are EROFS (read-only).** In the official 9.1.0.373 package, SYSTEM,
  VENDOR, PRODUCT, ODM and CUST are EROFS images (we checked the filesystem headers; the stock
  recovery's fstab still calls them ext4). version, preload, preas and preavs are not in that
  package and we have not checked them. TWRP detects the real filesystem before mounting, but
  mounting on the phone is untested. You can back up these partitions and flash whole images
  (e.g. a GSI to "System Image"); EROFS cannot be edited in place.
- **Formatting /data:** this build includes the f2fs-tools change from Iceows that leaves out
  the `CP_NAT_BITS` checkpoint flag; without it, an f2fs /data made by upstream mkfs.f2fs is
  reported to be unmountable by the EMUI 9.1 kernel. Not verified by us.
- MTP, USB-OTG, backup/restore, battery and brightness paths come from the potter tree
  (`/sys/class/leds/lcd_backlight0/brightness`) and are unverified on JKM.

## What is in the image

- TWRP 3.7.0_11 (TeamWin `android_bootable_recovery` branch android-11) on AOSP
  android-11.0.0_r29 from the minimal TWRP manifest, built for the device `jkm`.
- Ramdisk only (Android boot header v0, `kernel_size 0`, page 2048, base 0x10000000 - the same
  layout as the stock RECOVERY_RAMDISK). The phone's stock kernel stays in its `kernel`
  partition; no kernel is included.
- One Huawei binary: `vendor/lib64/libc_secshared.so`, copied unmodified from the official
  9.1.0.373 firmware during the build (sha256-checked), because the stock touch daemon needs it.
- Experience theme: EMUI-style dark colours, the Experience logo on the splash screen and the
  line "Unofficial Experience build of TWRP"; the version reads `3.7.0_11-Experience-unofficial`.
  Only theme files under `/twres` differ from the plain build (the splash version line is
  recoloured to stay readable); layout is stock TWRP. The one functional change is the /data
  wipe guard described above (`patches/0002` to bootable/recovery).
- Licence texts under `/licenses` in the image (GPL-3.0, GPL-2.0, LGPL-2.1, Apache-2.0 and a
  NOTICE); the same texts are attached to every release as `ExperienceTWRP-jkm-lx2-LICENSES.txt`.

## Credits and licences

- **TWRP** by Team Win Recovery Project - GPL-3.0 (bootable/recovery), https://twrp.me.
  Our change to it is `patches/0002-recovery-refuse-data-wipe-on-undecryptable-FBE.patch`
  (GPL-3.0).
- **AOSP** - Apache-2.0 (plus GPL/LGPL tools such as f2fs-tools, e2fsprogs, util-linux
  libraries, bash and nano as packaged by TWRP).
- **Device tree** ported from Iceows (Raphael Mounier):
  `Iceows/shrp_android_device_huawei_potter` (android-11 @ 9731b8e) and
  `Iceows/android_device_huawei_twrp-common` (android-11 @ 1d28877), Apache-2.0 headers kept.
  Our changes are in `twrp/device/huawei/jkm` (see its README for the list).
- Huawei's kernel source for this phone (EMUI 9.1): Huawei Open Source Release Center,
  `JKM_PIE_EMUI9.1.0_opensource.tar.gz` (sha256 7e67facb...a1be). Not used in the build
  (no kernel is shipped); linked for completeness.

## Sources

Every release carries `ExperienceTWRP-jkm-lx2-SOURCES.md` (exact commits and links),
`ExperienceTWRP-jkm-lx2-manifest.xml` (`repo manifest -r`: the exact revision of every source
project), the device tree as a tarball (with both patches), the licence texts and the static
check report. To rebuild:

    repo init --depth=1 -u https://github.com/minimal-manifest-twrp/platform_manifest_twrp_aosp.git -b twrp-11
    repo sync -c --no-tags
    # or pin everything: cp ExperienceTWRP-jkm-lx2-manifest.xml .repo/manifests/ && repo init -m ExperienceTWRP-jkm-lx2-manifest.xml && repo sync
    # then follow scripts/twrp/build-jkm.sh prepare / build / package
    # (prepare applies patches/0001 to external/f2fs-tools and patches/0002 to bootable/recovery)

The build runs in `.github/workflows/twrp-jkm-lx2.yml` (Ubuntu 22.04 container on a GitHub
runner).

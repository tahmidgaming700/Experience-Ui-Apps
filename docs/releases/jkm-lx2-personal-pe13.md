# Personal build for the owner's Huawei Y9 2019 (JKM-LX2): Pixel Experience 13

A **personal build for one phone**, the repository owner's Huawei Y9 2019 (JKM-LX2). It is not an
Experience UI release: it is **pure Pixel Experience 13 (Android 13)** with **no Experience apps
and no root**, in one TWRP zip that **keeps your data**. It is the upgrade for a phone that runs
the [Pixel Experience 12.1 personal build](jkm-lx2-personal-pe12.1.md) (Android 12L).

<!-- changelog -->
Pixel Experience 13 (Android 13). Keeps your data - back up first.
Writes only the system partition: apps, accounts, internal storage, the recovery and the kernel are kept.
Pure Pixel Experience 13 (ponces' last PE 13 GSI, v2023.09.14, security patch 2023-08-05; Pixel Experience 13 is end of life upstream) with no Experience apps and no root; Google TTS, Sound Amplifier, Google Photos and the Google app are not included (install them from the Play Store).
Pixel Experience reports a Pixel device identity to some Google apps (PixelPropsUtils, upstream; this build adds no spoofing of its own). userdebug build: USB debugging is on without authorization.
Not boot-tested: nobody has tried it on a phone. Install with the recovery's Apply update from SD card (the zip goes on the microSD card, about 1.1 GB), then tap Reboot system now.
If the phone keeps restarting afterwards: recovery (Power + Volume Up, USB unplugged) > Factory data reset (erases the phone) > Reboot system now.
Needs the stock EMUI 9.1 vendor.
Only for a JKM-LX2 whose system partition was repartitioned to 22,573,744,128 bytes: a stock JKM-LX2 (2,508,193,792 bytes) cannot install it. Checking, writing and verifying the 22 GB system image each take several minutes.
<!-- /changelog -->

> **Only for a repartitioned JKM-LX2.** This build is for a JKM-LX2 whose system partition was
> repartitioned to **22,573,744,128 bytes** (5,511,168 blocks of 4096). The system image is
> exactly that size, so a **stock JKM-LX2 (2,508,193,792 bytes) cannot install it**: the
> installer sees the smaller partition and stops before writing anything. The zip holds the image
> as 128 MiB pieces (`system.img.000`, `system.img.001`, ...), because this phone's TWRP `unzip`
> holds a whole entry in memory; on a computer, `cat system.img.* > system.img` joins them
> (about 22.6 GB of free disk space; on Linux `cat system.img.* | cp --sparse=always /dev/stdin system.img`
> makes a sparse file instead).
> Checking, writing and verifying 22 GB in the recovery take several minutes each.

> **Read this first**
> - **Keeps your data, but back up first.** The installer writes only `system` and wipes
>   nothing; Android upgrades your apps' data from 12L to 13 on the first start. If that start
>   fails, the way out is **Factory data reset, which erases the phone**. This phone's recovery
>   cannot decrypt Huawei's encrypted `/data`, so it **cannot back up Data**: back up photos,
>   files and app data from Android first, to the microSD card or a computer.
> - **Not boot-tested. Not tried on a phone.** Nobody has installed this zip or booted the system
>   it writes. Android 13 on this phone's kernel is **expected** to work (see
>   [Android 13 on the stock kernel](#android-13-on-the-stock-emui-91-kernel)), not known to.
> - **Made for the JKM-LX2 with the stock EMUI 9.1 vendor** (VNDK 28). Before writing anything
>   the installer checks that the recovery reports a JKM device (any Huawei Y9 2019 / Enjoy 9
>   Plus variant: it cannot tell the JKM-LX2 from the other JKM models) and that the vendor is
>   VNDK 28, and refuses anything else; the system partition size check is the other guard. A
>   recovery that reports **only the chip, `kirin710`** (as the owner's phone does; the
>   recovery's own `TARGET_OTA_ASSERT_DEVICE` lists `kirin710` too) is accepted with a warning,
>   and then only if neither the recovery's nor the vendor's properties name another Huawei/Honor
>   model (such as `JSN-L21` or `MAR-LX1A`) and the system partition is **exactly** the
>   repartitioned JKM-LX2's 22,573,744,128 bytes. That is the size the owner repartitioned to: **it is not verified
>   that other Kirin 710 phones (Honor 8X, P30 lite, Mate 20 lite, nova 3i, ...) have another
>   layout**, so on such a phone with a generic Kirin 710 recovery that names no model, the size
>   and VNDK 28 checks may not stop it. The installer also shows any JKM name it finds in the
>   vendor or the device tree (`/proc/device-tree/hisi,product_name`, `hisi,boardname`, `model`)
>   and says plainly when it finds none. A recovery that reports `Jackman` counts as a JKM.
>   Install this zip only on the Huawei Y9 2019 (JKM-LX2).
> - **The supported keep-data path is 12L to 13** (Pixel Experience 12.1 to this build). From an
>   older Android version the installer warns that a Factory data reset will most likely be
>   needed. Experience Updater does not offer this build to a phone running Experience UI 2.0
>   (also Android 12L, but with the Experience apps and root): moving that phone's data to pure
>   Pixel Experience 13 is not a supported path.
> - **Security patch level 2023-08-05**: Pixel Experience 13 is end of life upstream (ponces'
>   `thirteen` branch is archived); no newer Android security patches are included.
> - **The repository is public.** This build is published as a **pre-release** and is not on the
>   website or "latest", but anyone who looks at the repository's releases can see and download
>   it, and any phone that reads the Pixel Experience update manifest for the JKM-LX2
>   (`pixel-experience-jkm-lx2.json`) is offered it in the channels it was published to.

| File | What it is |
|---|---|
| `ExperienceUpdate-jkm-lx2-pe13-personal.zip` | The TWRP zip: the system image (pure Pixel Experience 13, fitted; as `system.img.NNN` pieces) + the installer. Signed with the public AOSP test key (Huawei's stock recovery rejects it; use the phone's TWRP-based recovery). |
| `ExperienceUpdate-jkm-lx2-pe13-personal.zip.sha256` | Checksum. |
| `repack-manifest.json`, `verification.json`, `installer-check.txt`, `system-build.prop`, `SHA256SUMS` | Build record (every path removed and the bytes it held), static image checks, installer checks and tests, the image's build.prop (its `ro.system.build.date.utc` lets Experience Updater recognise the installed build), checksums. |
| `jkm-lx2-personal-pe13.md` | This document. |

## What it is

### Pixel Experience 13, pure

`system.img` is ponces' **Pixel Experience 13 slim GSI** (treble_build_pe **v2023.09.14**, the
last Pixel Experience 13 build; Android 13 `TQ3A.230805.001`, `userdebug`, arm64 A/B), downloaded
from its GitHub release and checked against a pinned size and SHA-256
(`61ad25bcbb451214983284ff88c1fb7289314b36c5d7881fdf2d1ec2d4a03067`). Nothing from Experience UI is
added: **no Experience apps, overlays, boot animation, sounds, wallpapers or `ro.experience.*`
properties, and no root** (no phh-su; the base has no su). Pixel Experience's own setup wizard
and Google apps are kept, its fingerprint and security patch level are unchanged, and the static
checks (`verify-system-image.py --base-profile pe13-pure --base-image`) check that every path of
the base that was not removed is in the image with identical content, type, mode, owner, group
and extended attributes (SELinux label, file capabilities), and that nothing was added.

The **slim** variant was chosen because the full one is about 260 MiB larger (compressed) while
the fitted slim image keeps only 56 MiB free: the full one could not fit without removing apps
that work. ponces' slim variant leaves out **Google TTS, Sound
Amplifier, Google Photos and the Google app** (and the Pixel live wallpapers and Recorder); all
of them can be installed from the Play Store. TalkBack is included.

### What was removed to fit, and why

The stock JKM-LX2 system partition is 2,508,193,792 bytes; the Pixel Experience 13 image is
2,819,948,544 bytes (3,180 MiB once its shared blocks are unshared). The removals were made for
that size and are kept unchanged now that the owner's phone is repartitioned to 22,573,744,128
bytes (the image is fitted to that). The removals are listed, with
the reason for each, in
[`scripts/gsi/devices/jkm-lx2/remove-pe13.txt`](../../scripts/gsi/devices/jkm-lx2/remove-pe13.txt)
and, with the bytes each held, in the release's `repack-manifest.json` (`removed_for_device`):

- **VNDK v29, v30, v31 and v32** (each as `.apex` and as a directory, 571 MiB before
  deduplication): the libraries Android 10, 11, 12 and 12L vendors need. This phone's vendor is
  EMUI 9.1 = Android 9 = **VNDK 28**, which is **kept** (both forms), as is `vndk.current`.
- **The screen-off touch gestures app** (`TouchGestures`, 25.7 MiB): it needs the LineageOS
  touch HAL, which EMUI's vendor does not have, so it does nothing on this phone. Without it the
  image would not keep the 48 MiB free-space floor.

**No app that works on this phone is removed.** Unlike the 12.1 build, Android System
Intelligence (Live Caption, Smart Text Selection), Personal Safety, Digital Wellbeing, Security
hub and face unlock are all kept. Kept as well: Pixel setup wizard, Play Store, Play services,
Phone, Messages, Contacts, Camera (Aperture), Calendar, Clock, Calculator, Files, Chrome/WebView,
Gboard and TalkBack.

The image is then deduplicated (identical blocks shared, checked file by file) and resized to
exactly the partition, with **at least 48 MiB free** (measured: 56.0 MiB). The image is read-only
(deduplicated filesystems mount read-only only), so nothing fills that space on the phone, and the
base is pinned, so it does not grow between builds.

### Device identity (PixelPropsUtils)

Pixel Experience's framework contains **PixelPropsUtils**, shipped unchanged. At runtime it
reports a different device to some Google apps (Google Play services, the Play Store, Google
Photos, the Google app and others): in this base a Pixel 7 Pro, Pixel 5 or Pixel XL, with those
phones' release-keys fingerprints, and it blocks hardware key attestation for Play services'
DroidGuard. The image checks record the fingerprints it uses (`verification.json`,
`base_identity_hooks`). This build does not add, remove or change it, and spoofs nothing of its
own (no fingerprint, security patch or Play Integrity changes); it is upstream behaviour.

### userdebug and ADB

It is a `userdebug` build: **USB debugging is on without authorization** and `adb root` works.
Turn USB debugging off in Developer options if others can reach the phone.

## Android 13 on the stock EMUI 9.1 kernel

The JKM-LX2 keeps Huawei's stock kernel (4.9.148, in the separate `kernel` partition, which this
zip does not touch). What is known, and what is not:

- **Android 13 has no hard kernel-version gate that a 4.9 kernel fails.** In AOSP's Android 14
  `netd` (`packages/modules/Connectivity/netd/BpfHandler.cpp`, `android-14.0.0_r50`) the eBPF
  setup refuses kernels older than 4.9 on any release ("S requires eBPF support which was only
  added in 4.9") and **older than 4.14 on Android 14** ("U+ platform with kernel version <
  4.14.0 is unsupported"). The Android 13 version of that file (`android-13.0.0_r75`) has no
  kernel-version check at all. So Android 14
  GSIs need a newer or patched kernel on this phone; Android 13 does not hit that wall.
- **LOOP_CONFIGURE**: community notes for Huawei Kirin phones say Android 14 needs a patched
  kernel (Iceows' builds) and mention the missing `LOOP_CONFIGURE` ioctl (Linux 5.8, backported
  only into newer Android kernels). In AOSP `apexd` (`apexd_loop.cpp`) both Android 13 and
  Android 14 probe for `LOOP_CONFIGURE` and **fall back to `LOOP_SET_FD` +
  `LOOP_SET_STATUS64`** when the kernel lacks it, so it is not a blocker for Android 13 on its
  own. We could not check the Iceows notes themselves from the build environment.
- ponces' PE 13 base includes TrebleDroid's Huawei/Kirin workarounds (Huawei fingerprint key
  layout, `/dev/dsm` access for Kirin's `teecd`, Huawei NFC config in `rw-system.sh`, and
  telephony patches for Huawei RILs and Kirin hi6250/hi3670 signal strength).
- **Not verified on this phone.** Nothing here proves that the first boot completes; known risks
  are listed in [Risks](#risks).

## Install

You need the microSD card with about 1.1 GB free (the recovery cannot read the encrypted internal
storage) and the phone's current recovery (the stock-style ExperienceTWRP from the Pixel
Experience 12.1 personal build, or ExperienceTWRP).

1. **Back up** from Android: photos and files to the microSD card or a computer, app data where
   the apps allow it.
2. Copy `ExperienceUpdate-jkm-lx2-pe13-personal.zip` to the microSD card; check it on a computer
   with `sha256sum -c ExperienceUpdate-jkm-lx2-pe13-personal.zip.sha256`.
3. Start the recovery: power off, unplug USB, hold **Power + Volume Up**.
4. **Apply update from SD card** > the zip. Do not wipe anything.
5. The installer checks the phone and the zip (several minutes: it reads the whole 22 GB image),
   writes Pixel Experience 13 to `system` (several minutes), reads it back and verifies it
   (several minutes), and says **Done**. It
   does not restart by itself: tap **Reboot system now**. The first start of Android 13 takes
   several minutes (apps are optimized again).

What the installer does, in order:

1. **checks**, before writing anything: the recovery reports the device `jkm` (JKM-LX*,
   `Jackman`), or only the chip `kirin710` in `ro.product.device` / `ro.build.product` /
   `ro.product.model` (then it prints a warning that the recovery reports only the Kirin 710 and
   that the vendor and partition checks decide; it stops if the recovery's or the vendor's
   identity properties name another Huawei/Honor model code; it shows the vendor's identity and
   any JKM name in the device tree, or says that nothing names the JKM; and the `system`
   partition must be exactly the repartitioned JKM-LX2's 22,573,744,128 bytes, a size not
   verified to be unique to the JKM-LX2); the vendor is VNDK 28 (or, without `ro.vndk.version`, says Android 9 / SDK 28); `system` exists
   and is at least 22,573,744,128 bytes (a stock JKM-LX2 stops here); the pieces of the image in
   the zip have the expected sizes and the image, read in full out of the zip, the expected SHA-256. Any failure stops here with **nothing written**. It also mounts the
   current system read-only to say which Android version is being upgraded (information only);
2. writes the image (its pieces, in order) to `system`;
3. flushes the kernel's buffers (`blockdev --flushbufs`) and verifies the written partition
   against the image's SHA-256, read back from the device;
4. stops (no reboot). It reports its progress to the recovery's progress bar as it goes.

It never touches `recovery_ramdisk`, `kernel`/boot, `vbmeta`, `vendor` (mounted read-only to read
its version), `userdata`, `cache`, the eRecovery partitions or the microSD card.

## If something goes wrong

- **The installer stops with "Nothing was written"**: the phone is as it was; reboot normally.
- **"The written system does not match the image"**: nothing else was touched. Do not reboot;
  install the zip again.
- **It keeps restarting, or the boot animation runs for more than 15 minutes**: the upgraded
  data did not start. Start the recovery (Power + Volume Up, USB unplugged) > **Factory data
  reset** (this **erases the phone**: internal storage, apps and accounts; the microSD card is
  not erased) > **Reboot system now**. Pixel Experience 13 then starts fresh with its setup
  wizard.
- **To go back to Android 12L**: install the
  [Pixel Experience 12.1 personal zip](jkm-lx2-personal-pe12.1.md) the same way. It erases the
  phone (Android cannot go back to an older version on the same data).

## Risks

- First boot on this kernel and vendor is untested (see above); a bootloop means Factory data
  reset, which erases the phone.
- The 12L to 13 data upgrade is untested on this phone; some apps may need to be signed in again.
- Hardware support (camera, fingerprint, VoLTE, NFC, Bluetooth audio) depends on TrebleDroid's
  Huawei workarounds in the base and may differ from 12.1.
- PixelPropsUtils makes some Google apps see a Pixel; Google can change how it treats such
  devices at any time.

## How it was built

`.github/workflows/jkm-lx2-personal-pe13.yml` (dispatch only): downloads and verifies the base,
`scripts/gsi/pe-pure-base-manifest.py --profile pe13-pure`,
`scripts/gsi/fit-device-image.py --pure-base` (unshares the base's blocks, removes the list above,
deduplicates and fits), `scripts/rom/verify-system-image.py --base-profile pe13-pure
--base-image`, `e2fsck -fn`, `scripts/gsi/make-flashable-zip.py` with
`scripts/gsi/devices/jkm-lx2/update-binary-pe13`, the installer checks (`check-installer-pe13.sh`)
and `tests/rom/test_pe13.py`, which runs the installer against files standing in for the
partitions (it aborts with nothing written on a wrong device, vendor, size or checksum; writes
`system` exactly and nothing else; never reboots). None of that is a boot test. With
`publish`, it publishes the pre-release and adds the build to the chosen channels of
`pixel-experience-jkm-lx2.json` (`scripts/rom/make-pe-manifest.py`, `boot_tested: false`,
`data: keep`, `requires: {from_sdk: [32, 33], experience_ui: false}`: offered by Experience
Updater to phones running pure Pixel Experience on Android 12L or 13, API 32 or 33, never to
Experience UI; Experience Updater 1.1 also accepts a phone that reports only the Kirin 710 and no
JKM model, as the owner's JKM-LX2 does on this GSI, with a notice that the builds are only for
the Huawei Y9 2019, where 1.0 refused it) and checks the published manifest end to end (`scripts/ci/publish-ota.sh`,
`check-pe-manifest.py`). The manifest is rewritten from the live one; while none is published yet
it starts from the repository's seed `ota/pixel-experience-jkm-lx2.json` (Pixel Experience 12.1 in
both channels), never from an empty file (`scripts/ci/pe-manifest-base.sh`). The release keeps one
zip name, so a republish over the same tag (`jkm-lx2-personal-pe13`) replaces the zip and this
build's Android 13 entry in place, keeping the Pixel Experience 12.1 entries and any other
Android version's. The new manifest is written and checked before the zip is replaced and
uploaded after it: if the release job fails after the zip was replaced, re-run it so the manifest matches the zip again (until then the updater
and the installer refuse the mismatching download; nothing wrong is installed).

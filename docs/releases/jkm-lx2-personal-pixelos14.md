# Personal build for the owner's Huawei Y9 2019 (JKM-LX2): PixelOS 14

A **personal build for one phone**, the repository owner's Huawei Y9 2019 (JKM-LX2). It is not an
Experience UI release: it is **pure PixelOS 14 (Android 14)** with **no Experience apps and no
root**, plus a **third-party kernel**, in one TWRP zip that **keeps your data**. It is the
upgrade for a phone that runs the [Pixel Experience 13 personal build](jkm-lx2-personal-pe13.md)
(Android 13). Pixel Experience itself never published an Android 14 GSI (ponces' GSI branches end
at `thirteen-plus`), so the Android 14 step is a different project: PixelOS.

<!-- changelog -->
PixelOS 14 (Android 14). Keeps your data - back up first. Also replaces the kernel.
Writes the system partition AND the kernel partition (Iceows' patched Kirin 710 kernel, a third-party build; SELinux is permissive). The recovery uses the same kernel: the current kernel is saved to the microSD card first (Download/ExperienceUpdates/backup-kernel-stock-<date>.img when it is the stock kernel); if neither Android nor the recovery starts, restore the stock kernel with a computer: fastboot flash kernel <that file>.
Pure PixelOS 14 (MisterZtr's last PixelOS GSI, v2024.08.24, security patch 2024-08-05; the project is archived, no newer patches will come) with no Experience apps and no root.
PixelOS reports Pixel device identities to some Google apps and hooks Play Integrity checks (PropImitationHooks, upstream; this build adds no spoofing of its own). userdebug build: USB debugging is on without authorization.
Not boot-tested: nobody has tried it on a phone. Android 14 with a new kernel may need a factory reset (erases the phone). Install with the recovery's Apply update from SD card (about 1.5 GB), then tap Reboot system now.
Needs the stock EMUI 9.1 vendor. Offered only to pure Pixel Experience 13 (Android 13) and to PixelOS 14 itself (later builds), never to Experience UI.
Built for a JKM-LX2 whose system partition was repartitioned to 22,573,744,128 bytes; a recovery that reports only kirin710 needs exactly that size, so a stock JKM-LX2 (2,508,193,792 bytes) is refused there.
<!-- /changelog -->

> **Built for a repartitioned JKM-LX2.** The owner's JKM-LX2 system partition was repartitioned
> to **22,573,744,128 bytes**. The EROFS image is much smaller than that (the rest of the
> partition is left as it is). A recovery that reports only `kirin710` must find exactly that
> size, so a **stock JKM-LX2 (2,508,193,792 bytes) is refused there**, nothing written.

> **Read this first**
> - **This zip replaces the kernel, and the recovery boots with the same kernel.** If Iceows'
>   kernel does not start on this phone, **neither Android nor the recovery starts**, and the only
>   way back is **fastboot from a computer** with the kernel backup the installer saves to the
>   microSD card before it writes anything:
>   `fastboot flash kernel backup-kernel-stock-<date>.img` (see [If nothing starts](#if-nothing-starts)).
>   Do not install it without a computer with fastboot and a card reader (or another way to copy
>   the backup off the card).
> - **SELinux permissive.** The kernel's command line sets `androidboot.selinux=permissive`, so
>   Android's SELinux policy is loaded but **not enforced**: a compromised app or service is far
>   less contained than on a normal phone. This is how the community runs Android 14 on Kirin 710
>   phones; it is a real loss of security.
> - **A third-party kernel.** The kernel is Iceows' (Raphael Mounier) build, not Huawei's and not
>   built here; we pin and check its SHA-256 and header, nothing more. Besides the Android 14
>   backports, its TEE driver tells Huawei's TEE that the vendor's keymaster, gatekeeper,
>   fingerprint, touch and media services are the stock Huawei binaries (upstream commit
>   `264cd33`, "add spoof hash for identity logging with tee"); with the unmodified EMUI vendor on
>   this phone that should change nothing, but it removes a check.
> - **Old security patch: 2024-08-05.** MisterZtr's PixelOS GSI project was archived in September
>   2024 after its last release; no newer Android security patches will come. The kernel is
>   Linux 4.9 from Huawei's EMUI 9.1 source plus backports.
> - **PropImitationHooks (upstream).** PixelOS reports Pixel identities (Pixel 5a, Pixel 9 Pro,
>   Pixel XL and Pixel Tablet fingerprints are in `framework.jar`) to some Google apps, blocks key
>   attestation for Google Play services' integrity check and can report a different security
>   patch / first API level to it (`persist.sys.pihooks.*`). TrebleDroid's patches also allow
>   signature spoofing for microG's companion app. This build adds no spoofing of its own and
>   changes none of this.
> - **Keeps your data, but a factory reset may be needed.** Nothing is wiped. Android upgrades
>   apps' data from 13 to 14 on the first start. Two things can still stop it: (1) the new kernel
>   says OS patch level 2019-05 in its header while the stock kernel says 2020-10; if Huawei's
>   keymaster refuses keys after a patch-level **downgrade**, the encrypted data cannot be
>   unlocked; (2) any first-start failure of Android 14 on this vendor. The way out of both is
>   **Factory data reset, which erases the phone**. This phone's recovery cannot decrypt Huawei's
>   encrypted `/data`, so it **cannot back up Data**: back up from Android first.
> - **Android 14's netd and the 4.9 kernel: expected, not verified in this image.** AOSP Android
>   14's `netd` (`BpfHandler.cpp`) refuses kernels older than 4.14 ("U+ platform with kernel
>   version < 4.14.0 is unsupported"), and Iceows' kernel is still 4.9.148. TrebleDroid's patches
>   reportedly remove that check, and the community reports Android 14 GSIs running on this SoC,
>   but **nothing in this build checks the image's `netd` or the connectivity APEX for it**. If it
>   is not patched in this image, Android 14 cannot start on either kernel, and a factory reset
>   does not help: go back to Pixel Experience 13 (see below).
> - **Not boot-tested. Not tried on a phone.** Nobody has installed this zip or booted what it
>   writes. Everything below about Android 14 on this hardware comes from public community
>   reports for the same SoC, not from this phone.
> - **The repository is public.** Published as a **pre-release** (never "latest", not on the
>   website); any phone reading `pixel-experience-jkm-lx2.json` in the channels it is published
>   to is offered it.

| File | What it is |
|---|---|
| `ExperienceUpdate-jkm-lx2-pixelos14-personal.zip` | The TWRP zip: `system.img` (pure PixelOS 14, EROFS, as 128 MiB pieces `system.img.000` ...), `kernel.img` (Iceows' kernel) and the installer. Signed with the public AOSP test key (Huawei's stock recovery rejects it; use the phone's TWRP-based recovery). |
| `ExperienceUpdate-jkm-lx2-pixelos14-personal.zip.sha256` | Checksum. |
| `repack-manifest.json`, `verification.json`, `kernel-check.json`, `identity-hooks.txt`, `installer-check.txt`, `system-build.prop`, `SHA256SUMS` | Build record (what was left out and the bytes it held, the EROFS options and the check against the phone's EROFS driver), static image checks, kernel header checks, the PixelOS identity code found in the image, installer checks and tests, the image's build.prop, checksums. |

## What it is

### PixelOS 14, pure

`system.img` is MisterZtr's **PixelOS 14 slim GSI** (`PixelOS_treble_arm64_bN_slim-14.0-20240824.img.xz`,
release `v2024.08.24` of [MisterZtr/PixelOS_gsi](https://github.com/MisterZtr/PixelOS_gsi), hosted on
SourceForge, 1,305,730,100 bytes, SHA-256
`09088b4ec9a3bef71cfc843c3ac9e069ad1fd25dafcb526788d83186ee26c9f7`, both pinned): Android 14 QPR3
`AP2A.240805.005.F1`, `userdebug`, arm64 A/B, security patch 2024-08-05, built on TrebleDroid's
patches (which carry the Huawei/Kirin workarounds and the VNDK 28 compatibility, and reportedly
the "old kernel" BPF/netd patches Android 14 needs on Linux 4.9; expected, **not verified in this
image**: see "Read this first"). Nothing from Experience UI is added:
**no Experience apps, overlays, boot animation, sounds or `ro.experience.*` properties, and no
root** (the `bN` build has no su). PixelOS's setup wizard and Google apps are kept, and its
fingerprint and security patch level are unchanged.

The slim variant is used (the full one is 4.1 GB unpacked). It has no Google app (Search), Maps,
Photos, Gmail or YouTube; they can be installed from the Play Store. It does have Play Store and
Play services, Chrome, Phone, Messages, Contacts, Calendar, Clock, Calculator, Files, Google TTS,
Sound Amplifier, Android System Intelligence, Private Compute Services, Digital Wellbeing, the
Pixel launcher and PixelOS's face unlock (ParanoidSense).

### Why EROFS, and what was left out

The stock JKM-LX2 system partition is 2,508,193,792 bytes (the owner's phone is now repartitioned
to 22,573,744,128; the EROFS build and its removals are kept as they were); the PixelOS image is
3,404,390,400 bytes of ext4. As **ext4** it does not fit without removing Google features: with the VNDK snapshots and
the touch gestures app removed and the blocks deduplicated it is still **436.7 MiB too large**;
ten more apps out, it is still 155 MiB too large; fitting would also take Android System
Intelligence, Private Compute Services and the offline speech models. So the image is written as
**EROFS**, the read-only compressed filesystem that **EMUI 9.1 itself uses for this phone's system
partition** (the official 9.1.0.373 package's SYSTEM is an EROFS image; see
[the recovery notes](../recovery/jkm-lx2.md)): 1,966,399,488 bytes, **516.7 MiB below** the partition size.

Left out (the list, with the reasons, is
[`scripts/gsi/devices/jkm-lx2/remove-pixelos14.txt`](../../scripts/gsi/devices/jkm-lx2/remove-pixelos14.txt);
the bytes each held are in `repack-manifest.json`, `removed_for_device`):

- **VNDK v29, v30, v31, v32 and v33** (333.6 MiB): the libraries Android 10-13 vendors need. This
  phone's vendor is EMUI 9.1 = Android 9 = **VNDK 28**, which is **kept** (the
  `com.android.vndk.v28` APEX and TrebleDroid's `/system/lib64/vndk-28` and `vndk-sp-28` links to it), as is the
  platform's own v34.
- **The screen-off touch gestures app** (`TouchGestures`, 35.9 MiB): it needs the LineageOS
  touch HAL, which EMUI's vendor does not have.

**No app that works on this phone is left out.**

The EROFS image is made by
[`scripts/gsi/make-erofs-system.py`](../../scripts/gsi/make-erofs-system.py) from the base mounted
read-only, with `mkfs.erofs -zlz4hc,12 -E legacy-compress,^xattr-name-filter` (erofs-utils 1.7.1):
4 KiB blocks, LZ4 in 4 KiB clusters with the legacy compressed index and no incompatible
features, the format the early EROFS driver in Huawei's EMUI 9.1 kernels reads
(`CONFIG_EROFS_FS_ZIP=y`, `CONFIG_EROFS_FS_CLUSTER_PAGE_LIMIT=1`, in both the stock JKM-LX2 kernel
and Iceows' kernel). The superblock is checked: compatible features 0x3 (superblock checksum,
mtime), incompatible 0x0 - the same as Iceows' LeaOS 21 image (checked from its first bytes),
which the community guide installs on a JKM-AL00b with Iceows' kernel. `fsck.erofs --extract` decompresses every file. The
build then reads the image the way that 4.9 driver does (Iceows' tree, `fs/erofs/unzip_vle.c`):
inode layouts 0-2 only, the 8-byte lcluster index, no uncompressed lcluster running into the next
page (the driver has a `BUG_ON` there), and **every one of the 329,088 LZ4 clusters decoded with
partial decoding over the whole 4 KiB block** (no zero padding) to exactly its length. The image is
then mounted with `erofsfuse` (erofs-utils' own reader) and
compared with the base: **every path except the ones left out is identical** (type, mode, owner,
group, content or link target, SELinux label and other extended attributes; 5,176 paths, all
labelled); only the file times become one fixed value (the base's build time). The image is
reproducible: two builds from the same base gave the same SHA-256.

The build machine's own kernel is **not** used to read the image. Linux 5.3-6.18 read this layout
(checked with 6.18: every file identical to the base), but **Linux 7.0 and later no longer decode
LZ4 without the "0padding" layout**: they strip leading zeros and require the compressed stream to
end exactly at the end of the block, so reading this image through such a kernel fails with
"Structure needs cleaning" (EUCLEAN) for 2,830 of its 2,831 compressed files. The first build on
GitHub's runner (Linux 7.0.0-1020-azure) stopped there, before anything was published. The
0padding layout those kernels want puts zeros in front of the data, which the phone's 4.9 driver
(it ignores the feature bits and decodes from the first byte) would read as corrupt, so no image
suits both: this one is made for the phone's driver, and the 7.0 failure is expected.

### The kernel: Iceows' Kirin 710 EMUI 9.1 kernel

Android 14 (TrebleDroid-based GSIs) is reported **not to start on the stock Kirin 710 EMUI 9.1
kernel** (4.9.148): it lacks the loop-device and mount backports Android 14 uses
(`LOOP_CONFIGURE`, `LOOP_SET_BLOCK_SIZE`, `LOOP_SET_DIRECT_IO`, block-size and mount-propagation
fixes). Iceows (Raphael Mounier) maintains a patched build of Huawei's EMUI 9.1 Kirin 710 kernel
source with those backports:

- `Kirin710_EMUI9.1_PM-2025.11.16-04_35.img`, 13,094,912 bytes, SHA-256
  `9179d72694d314530bfe73adeac4cfecfe0f578d90fa73fb931d1369ef1feccb`, committed to
  [Iceows/android_kernel_huawei_kirin710-9](https://github.com/Iceows/android_kernel_huawei_kirin710-9)
  at `259fed3e43b6edada452e43cf008da7c86160277` ("build: 2025.11.16"; the repository has no
  GitHub releases) and mirrored, byte-identical, in the `v1.0-mirror` release of
  [erha-erha/huawei-enjoy9plus-a14-flash-guide](https://github.com/erha-erha/huawei-enjoy9plus-a14-flash-guide).
  The workflow downloads it from the commit and falls back to the mirror; size and SHA-256 are
  pinned.
- `PM` = permissive. The same commit has `Kirin710_EMUI9.1-2025.11.16-04_35.img`
  (SHA-256 `06b102be7b3a0fa9458e566d0239e1368f53acdaaa94747ea3338503374b9238`): the identical kernel with `androidboot.selinux=enforcing`
  (the two files differ only in that word). The community guide used the permissive one, and
  nobody has reported this GSI with SELinux enforcing on this vendor, so this build uses `PM`.
  The enforcing image is the obvious first experiment once the permissive one is known to boot.

`scripts/gsi/check-kernel-image.py` checks it against the **stock JKM-LX2 kernel** (the `KERNEL`
item of the official JKM-LGRP2-OVS 9.1.0.373 package, streamed from Huawei's CDN, SHA-256
`67af454f...9f55bac7`): same boot image header v1, page size 2048, no ramdisk, the same load
addresses (kernel 0x00080000, ramdisk 0x07c00000, second 0x00f00000, tags 0x07a00000) and the
same command line except `androidboot.selinux`; gzip arm64 kernel, `Linux version 4.9.148+`; its
embedded config has EROFS with compression, F2FS with encryption, ext4 and loop devices. Its
config differs from the stock one in: `CONFIG_SECURITY_SELINUX_DEVELOP=y` and `BOOTPARAM` (which
is what makes permissive possible: the stock kernel cannot run permissive), Huawei's module
signing, IMA/EVM integrity and root-scan/anti-root TEE client removed, GPU governor
`mali_ondemand`, and at least 16 loop devices.
Differences in the file itself: the stock kernel partition image starts with Huawei's
4096-byte signature header and ends with an AVB footer; Iceows' image is a plain boot image, as
fastboot flashes it, and its header says OS patch level 2019-05 (stock: 2020-10).

**JKM-LX2 (global) vs JKM-AL00b (China).** The community guide is for the JKM-AL00b (Huawei
Enjoy 9 Plus). The stock kernels of the two (JKM-LX2 9.1.0.373 vs JKM-AL00b 9.1.0.240, both
25,165,824-byte images) have identical boot headers, load addresses and command lines, and their
configs differ in one line (`CONFIG_UNIX_SCM=y` in the newer LX2 build). The phone's device tree
comes from its own partition, which this zip does not touch. So the same kernel is expected to
work on the JKM-LX2; it has not been tried on one.

**System partition size.** Every build for this phone now uses 22,573,744,128 bytes (21,528 MiB,
the size the owner repartitioned the phone's system partition to; the stock size measured on the
phone was 2,508,193,792 bytes, 2,392 MiB, which is also the JKM-AL00b's). The partition table in the
official JKM-LX2 9.1.0.373 package says 1,912,602,624 bytes for `system_a`. The package table is
not proof of the phone's, but if the phone's partition were that small the image (1,966,399,488
bytes) would not fit. The installer reads the real partition size on the phone and **stops
before writing anything** if the image is larger.

### What the community did that this build does not do

The guide (LeaOS 21 on a JKM-AL00b) also **formatted `/data`** with Iceows' patched `make_f2fs`
(no NAT-bitmap checkpoint flag) because a `/data` formatted by Huawei's stock recovery is
rejected by the kernel. If this phone came
to Android 13 through the Pixel Experience 12.1 personal build, its `/data` was formatted by the
Experience recovery's Format Data, whose `mkfs.f2fs` carries the same Iceows change
([recovery notes](../recovery/jkm-lx2.md)); and Iceows' kernel has the same F2FS options as the
stock kernel, which mounts this `/data` today. So this build keeps `/data`. That reasoning is not
verified on a phone. If Android 14 cannot mount it, Factory data reset in the recovery formats it
with the patched tool.

LeaOS is LineageOS 21 with Iceows' Huawei-specific additions (huawei-creator); PixelOS is a
generic TrebleDroid GSI without them. That is a real difference: LeaOS is the variant actually
reported working on this SoC, and it is the fallback if PixelOS does not work - but it is
LineageOS, not a Pixel-style system.

## What the installer does

`update-binary-pixelos14`, in this order; nothing is written until every check has passed:

1. Checks the device (a JKM model: the recovery's properties cannot tell the JKM-LX2 from the
   other Y9 2019 / Enjoy 9 Plus variants; or only the chip, `kirin710`, as the owner's phone
   reports and as the recovery's own `TARGET_OTA_ASSERT_DEVICE` allows: then it warns that the
   recovery reports only the Kirin 710 and that the following checks decide, stops if the
   recovery's or the vendor's identity properties name another Huawei/Honor model code (such as
   `JSN-L21` or `MAR-LX1A`), shows any JKM name in the vendor or the device tree, and requires the
   `system` partition to be **exactly** the repartitioned JKM-LX2's 22,573,744,128 bytes (the
   owner's size, not verified to be unique to it) **and** the kernel
   partition to hold the stock JKM-LX2 9.1.0.373 kernel or this Iceows kernel. A recovery that
   reports `Jackman` counts as a JKM. With only
   `kirin710` and an unknown kernel it **stops**, nothing written: nothing then identifies the
   phone as a JKM-LX2, and a JKM kernel on another Kirin 710 phone would leave neither Android
   nor the recovery starting), the vendor (stock EMUI 9.1, VNDK 28), the system and
   kernel partitions (sizes; the kernel partition must be 16-64 MiB: 24 MiB on this phone, and
   must hold an Android boot image now, at offset 0 or after Huawei's 4096-byte header), that the
   microSD card is mounted with room for the backup, and both images in the zip: sizes, boot
   image magic of `kernel.img`, and SHA-256 of each read in full out of the zip (dry run). It says
   whether the current kernel is the stock JKM-LX2 9.1.0.373 kernel (whole-partition SHA-256
   `67af454f...9f55bac7`), this Iceows kernel, or unknown (a loud warning). It reads the installed
   Android version: 13 to 14 (and 14 to 14) is the supported keep-data path; from an older version
   it warns that a Factory data reset will most likely be needed.
2. **Backs up the whole kernel partition to the microSD card**:
   `Download/ExperienceUpdates/backup-kernel-<stock|iceows|unknown>-<UTC date>.img`, `.img.sha256`
   and a `.txt` restore note, never over an existing file (it adds the SHA-256 prefix to the name,
   or stops). It syncs (and stops if that fails), drops the page cache so the copy is read back
   from the card, and checks it against the partition. It stops if the copy does not verify. The
   fastboot steps it prints name the **stock** backup: this one, or on a reinstall over the Iceows
   kernel the earliest `backup-kernel-stock-*.img` on the card that still matches the stock
   SHA-256 (if there is none it says so instead of passing the Iceows copy off as the stock one).
3. Writes `system`, flushes the buffers and reads it back (SHA-256). On a mismatch it stops with
   the old kernel still in place: the recovery still works and the zip can be installed again.
4. Writes `kernel` (unless it already holds exactly this image), flushes and reads it back; a
   second attempt on a mismatch; if that fails too it writes the backup back and verifies it.
5. Stops without rebooting: tap **Reboot system now**.

It never touches `recovery_ramdisk`, `vbmeta`, `vendor`, `userdata`, `cache` or the eRecovery
partitions, and on the microSD card it only adds the backup files. Only the image's bytes are
written to `kernel` (`dd`); the rest of the 24 MiB partition (the old kernel's tail and its stale
AVB footer) is left as it is. That is **expected** to match what `fastboot flash kernel` leaves,
but how Huawei's fastboot handles this partition (erasing it first, the 4096-byte signature
header, the AVB footer) is **not verified** on this bootloader: the installer's `dd` path differs
from the community guide's fastboot procedure, which is one more untested step.

## Install

1. Back up from Android (photos, files, app data) to the microSD card or a computer.
2. Put **both** zips on the microSD card: this one and the Pixel Experience 13 one (the way back).
   Check them on a computer: `sha256sum -c ExperienceUpdate-jkm-lx2-pixelos14-personal.zip.sha256`.
3. Start the recovery (power off, unplug USB, hold **Power + Volume Up**), choose **Apply update
   from SD card** and the PixelOS 14 zip. Do not wipe anything.
4. When it says **Done**, tap **Reboot system now**. The first start takes several minutes.
5. Copy `Download/ExperienceUpdates/backup-kernel-stock-*.img` (and the other backup files) from
   the card to a computer and keep them.

Experience Updater offers it to phones running pure Pixel Experience 13 (Android 13) and to
PixelOS 14 itself, for later builds (`requires: {from_sdk: [33, 34], experience_ui: false}`):
from Pixel Experience 12.1, install Pixel Experience 13 first. It is never offered to Experience UI.
Use Experience Updater 1.1 or newer: on the owner's JKM-LX2 the GSI reports only the Kirin 710
and no JKM model, which 1.0 refused; 1.1 accepts it with a notice that the builds are only for
the Huawei Y9 2019 (JKM-LX2), never for other Kirin 710 phones.
The manifest is rewritten from the live one (or, while none is published, from the repository's
seed `ota/pixel-experience-jkm-lx2.json`; never from an empty file), and the new manifest is
written and checked before the pre-release is published. Nothing is published unless every build
check passed. If the release job fails on the first publish of the tag, it removes the new
pre-release again and restores the previous manifest (no release, no manifest change); if a
republish over an existing release fails after the zip was replaced, re-run it so the manifest
matches the zip again.

## If Android 14 does not start but the recovery does

Recovery (Power + Volume Up, USB unplugged) > **Factory data reset** (erases the phone; not the
microSD card) > Reboot system now. To go back to Android 13 instead: restore the old kernel (next
section), then install the Pixel Experience 13 zip; if Android 14 already started once, Android 13
will also need a factory reset (Android cannot go back a version on the same data).

## If nothing starts

The recovery shares the kernel partition, so a kernel that does not start breaks both:

1. Copy the stock kernel backup the installer named on its last screen
   (`backup-kernel-stock-<date>.img`, from the first PixelOS install) from the microSD card
   (`Download/ExperienceUpdates`) to a computer.
2. Phone off, hold **Volume Down** and plug in USB: the phone starts in fastboot (the bootloader,
   not the kernel).
3. `fastboot flash kernel backup-kernel-stock-<date>.img`
4. Unplug, hold Power + Volume Up: the recovery starts again. Android 14 does not start on the
   old kernel: install the Pixel Experience 13 zip from the card.

## Sources and credits

- PixelOS GSI: MisterZtr, [MisterZtr/PixelOS_gsi](https://github.com/MisterZtr/PixelOS_gsi)
  (archived), built from [PixelOS-AOSP](https://github.com/PixelOS-AOSP) with TrebleDroid's
  patches (phhusson, AndyYan, ponces and others); Apache-2.0 / GPL-2.0 per component; Google apps
  are proprietary, as in the upstream image.
- Kernel: Iceows (Raphael Mounier),
  [Iceows/android_kernel_huawei_kirin710-9](https://github.com/Iceows/android_kernel_huawei_kirin710-9),
  GPL-2.0, from Huawei's EMUI 9.1 Kirin 710 open-source release.
- Community guide this relies on: erha-erha,
  [huawei-enjoy9plus-a14-flash-guide](https://github.com/erha-erha/huawei-enjoy9plus-a14-flash-guide).
- Not boot-tested; `boot_tested` is false in the update manifest.

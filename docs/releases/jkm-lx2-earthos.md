# EarthOS for the owner's Huawei Y9 2019 (JKM-LX2)

A **personal build for one phone**, the repository owner's Huawei Y9 2019 (JKM-LX2). **EarthOS**
is the owner's own operating system built on top of **Pixel Experience 13 (Android 13)**: the same
SHA-pinned ponces' PE 13 slim GSI base (v2023.09.14) at its **lowest security patch (unchanged,
`2023-08-05`)**, rebuilt as EROFS with the EarthOS app suite, phh-su (root) and the EarthOS
Intelligence spark boot animation added, in one TWRP zip that **keeps your data**. Published as its
own pre-release family (tag `jkm-lx2-earthos*`) and offered as the Android-13 build in the Pixel
Experience updater manifest (`pixel-experience-jkm-lx2.json`).

<!-- changelog -->
EarthOS (Android 13) - the owner's own OS on a Pixel Experience 13 base. Keeps your data - back up first.
Writes only the system partition: apps, accounts, internal storage, the recovery and the kernel are kept.
Base is ponces' last Pixel Experience 13 GSI (v2023.09.14) at its LOWEST security patch (2023-08-05, unchanged - no patch bump).
EarthOS apps added as system apps: EarthOS Settings (com.experience.settings, now carrying EarthOS Update folded in via the shared :updater-core, so the updater lives inside Settings), EarthOS Setup Wizard (com.experience.setupwizard, a privileged /system/priv-app, which on first setup offers face-unlock enrolment), EarthOS Intelligence (com.experience.intelligence, the Claude-powered AI assistant, run with the owner's own API key), and EarthOS Face Unlock (com.experience.faceunlock, camera-based look-to-unlock for this phone whose fingerprint sensor is dead hardware).
Root is phh's superuser (phh-su), added exactly as pinned in scripts/gsi/phh-su/manifest.json. This is plain root: no Play Integrity, SafetyNet, fingerprint or attestation spoofing of any kind.
The standalone Experience Updater APK is NOT shipped: the update flow is folded into EarthOS Settings (System > EarthOS Update), which reads the same pixel-experience-jkm-lx2.json through the shared :updater-core.
It ships the EarthOS Intelligence spark boot animation (an original orbit-spark mark, glassy on near-black; no third-party trademark) at /system/product/media, so it shows ahead of the base animation.
Face unlock is camera-based and convenience-grade: it is less secure than a real sensor, the PIN/pattern stays the real credential and fallback, and like everything here it is not boot-tested.
Not boot-tested: nobody has tried it on a phone. Install with the recovery's Apply update from SD card (the zip on the microSD card), then tap Reboot system now.
Needs the stock EMUI 9.1 vendor. Installs on the stock JKM-LX2 system partition (2,508,193,792 bytes): no repartition is needed because the system is built as EROFS.
<!-- /changelog -->

## What is added on top of the pure PE 13 base

- **EarthOS Settings** (`com.experience.settings`) at `/system/app` - the full EarthOS settings app
  with the EarthOS Update section folded in (the standalone updater is not shipped).
- **EarthOS Setup Wizard** (`com.experience.setupwizard`) at `/system/priv-app` - a privileged app
  so the first-run setup can drive provisioning and offer face-unlock enrolment.
- **EarthOS Intelligence** (`com.experience.intelligence`) at `/system/app` - the Claude-powered
  assistant, called with the owner's own Anthropic API key.
- **EarthOS Face Unlock** (`com.experience.faceunlock`) at `/system/app` - camera-based
  look-to-unlock.
- **phh-su** (root) from `scripts/gsi/phh-su/manifest.json`.
- The **EarthOS Intelligence spark boot animation** at `/system/product/media/bootanimation.zip`.

## Honesty

Compile / structure-validation only. `boot_tested` is **false** - nobody has booted this on a
device. The four app APKs are built with `gradle assembleRelease` and signed with the AOSP test
key; because they are read-only `/system` apps (not in-place user updates) a stable cert is not
required. They are **not** platform-signed and no `privapp-permissions` allowlist is shipped, so
the privileged/signature capabilities some of them request (overlay control, usage stats, the setup
wizard's provisioning APIs) may be denied on an enforcing build; the apps already degrade
gracefully, and the rooted build runs the permissive Altura kernel. phh-su is ordinary root; there
is no attestation or integrity spoofing. Face unlock is convenience-grade and camera-based; the
PIN/pattern stays the real credential. The security patch level is left at the base's lowest value
(`2023-08-05`); only `ro.system.build.date.utc` is stamped to build time so the updater recognises
the build as newer.

> Updater 1.8.4 reworks the Altura OS Mobile install so it no longer uses Harmony Internet
> Recovery. The updater now downloads the whole signed Altura set itself (installer, every rootfs
> part, the kernel image and the Switch-to-Altura zip), verifies each against its SHA-256 on the
> microSD card, then flashes the zips through the NORMAL Harmony Recovery with one install
> OpenRecoveryScript - exactly the recovery path the EarthOS / Pixel Experience install uses.
> Internet Recovery is not used while installing Altura. It flashes nothing itself (recovery does).
> boot_tested=false.

# EarthOS Updater 1.8.4 (pre-release) - for the Huawei Y9 2019 (JKM-LX2)

A small, standalone **updater app** for one phone: the repository owner's Huawei Y9 2019
(JKM-LX2). It is an ordinary app you install yourself (`ExperienceUpdater-1.8.4.apk`). It does not
need root or any system permission, and it is not part of any phone ROM image (the rooted
builds preinstall it as a convenience, but it is the same `com.experience.updater` app). It works
on EarthOS 12.1 (Android 12L), Pixel Experience 13 (Android 13) and Android 14.

> **Read this first**
> - **Uninstall EarthOS Updater 1.4 (or earlier) before installing 1.8.4.** The 1.4-and-earlier
>   builds were each signed with a one-off key, so Android refuses to install over them whatever key
>   signs 1.8.4 (see [Signing](#signing-and-later-versions)). If you already run 1.8–1.8.3 signed
>   with the repository's stable key, 1.8.4 installs in place. Uninstalling only loses the app's
>   settings (source, beta switch, OS lane, Altura edition, admin unlock and its install record);
>   downloads on the microSD card stay.
> - **This app has not been tested on a phone.** It was built and unit-tested on a computer only.
> - **Made only for the Huawei Y9 2019 (JKM-LX2)**: the phone checks, manifests, microSD card
>   downloads and recovery steps are unchanged.
> - **The repository is public**: anyone can see and download this pre-release and the builds it
>   offers.

| File | What it is |
|---|---|
| `ExperienceUpdater-1.8.4.apk` | The app (package `com.experience.updater`, versionCode 13, minSdk 30, targetSdk 30 like the other EarthOS apps). |
| `SHA256SUMS` | Checksum of the APK. |

## What changed since 1.8.3

- **Altura OS Mobile installs from the NORMAL Harmony Recovery, not Internet Recovery.** Installing
  Altura ERASES Android and replaces it with Linux, and it is now a two-step guided install that
  does not depend on Harmony Internet Recovery at all:
  1. The updater **downloads the whole signed set itself** to the microSD card — the edition's
     installer zip, every rootfs part (Phosh has 1, Plasma has 2), the kernel image and the
     Switch-to-Altura zip — using the same fast multi-connection (segmented) download as the ROM
     zips, and **verifies each file against its manifest SHA-256**. The files are saved to the card
     like the EarthOS / Pixel Experience zips, so several sit on the card at once.
  2. It then writes **one `install` OpenRecoveryScript** listing the zips in order (installer →
     rootfs parts → Switch-to-Altura) and reboots into **Harmony Recovery — the normal recovery**,
     which checks each Harmony signature and installs them. No wipe, no reboot loop.

- **The kernel image stays in the signed/recovery path.** The kernel `.img` is downloaded and
  verified with the rest of the set, but the recovery's zip install can't flash a raw `.img`, so it
  is **written by the installer / Switch-to-Altura zip** to the kernel partition. The updater adds
  no raw partition-writing code of its own.

- **Switch to Altura / Switch to Android (revert) also use the normal recovery.** Each downloads
  its one signed zip to the card, verifies it and flashes it through Harmony Recovery.

- **UI and guide copy updated.** The Altura lane, the install action and the "How to install"
  steps now describe the download-then-Harmony-Recovery flow and state plainly that Internet
  Recovery is not used while installing Altura. The "installing Altura ERASES Android and your
  data" warning stays.

- **Everything else from 1.8.3 is kept.** Multi-connection segmented downloads, per-segment resume,
  incremental (delta) updates for the Pixel Experience line, the EarthOS install path, local
  update and reboot-to-recovery are unchanged. The Altura OTA manifest
  (`altura-mobile-jkm-lx2.json`) and its schema are unchanged — only how the updater consumes it.

- **Honest framing is unchanged.** The updater still flashes nothing itself — it downloads and
  verifies the files, writes the recovery's install command and restarts into recovery, which
  installs them. Nothing here is boot-tested.

## Signing and later versions

This build is signed with the updater's stable key when the `EXPERIENCE_UPDATER_KEYSTORE_B64`
repository secret is set; otherwise it is signed with a **one-off key** generated for the build.
The release notes the workflow appends ("**Signing of this build**") say which, with the signing
certificate. If an earlier version on the phone was signed with a different key, Android refuses to
install over it - so **uninstall the older EarthOS Updater first**.

Nothing here is boot-tested: no build the updater offers has been confirmed to start on a real
phone, and the updater itself has only been built and unit-tested on a computer.

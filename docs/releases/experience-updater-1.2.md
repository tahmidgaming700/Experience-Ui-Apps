# Experience Updater 1.2 (pre-release) - for the Huawei Y9 2019 (JKM-LX2)

A small, standalone **updater app** for one phone: the repository owner's Huawei Y9 2019
(JKM-LX2). It is an ordinary app you install yourself (`ExperienceUpdater-1.2.apk`). It does not
need root or any system permission, and it is not part of any phone ROM image. It works on Pixel
Experience 12.1 (Android 12L), Pixel Experience 13 (Android 13) and Android 14.

> **Read this first**
> - **Uninstall Experience Updater 1.1 (or 1.0) before installing 1.2.** 1.0 and 1.1 were each
>   signed with a one-off key, so Android refuses to install 1.2 over them, whatever key signs 1.2
>   (see [Signing](#signing-and-later-versions)). Uninstalling only loses the app's settings
>   (source, beta switch and its install record); downloads on the microSD card stay.
> - **This app has not been tested on a phone.** It was built and unit-tested on a computer only.
> - **Made only for the Huawei Y9 2019 (JKM-LX2)**, as 1.1: the phone checks, manifests, microSD
>   card downloads and recovery steps are unchanged.
> - **The repository is public**: anyone can see and download this pre-release and the builds it
>   offers.

| File | What it is |
|---|---|
| `ExperienceUpdater-1.2.apk` | The app (package `com.experience.updater`, versionCode 3, minSdk 30, targetSdk 30 like the other Experience apps). |
| `SHA256SUMS` | Checksum of the APK. |

## What changed since 1.1

- **Experience Desktop OS mode.** Experience Desktop OS 1.0.1 and later preinstall Experience
  Updater. When the system property `ro.experience.desktop.version` is set (only Experience
  Desktop OS sets it), the app shows its Desktop OS screens instead of the phone ones: it checks
  the repository's `experience-desktop-os-<version>` releases, downloads the installation ISO to
  the Downloads folder (checked against the release's `SHA256SUMS`) and explains how to upgrade
  with a USB stick. In that mode it never offers phone builds, never shows recovery steps and
  never asks for root. It also adds a daily check there (it can be turned off), which a boot
  receiver schedules when the PC starts, so it runs even if the app was never opened.
- **On a phone nothing changes.** The property is not set on a phone, so 1.2 behaves exactly like
  1.1. The only additions a phone sees are two permissions that are granted at install and that
  the phone screens never use (`RECEIVE_BOOT_COMPLETED`, for the Desktop OS daily check, and the
  list of Experience app packages it may look up). The boot receiver turns itself off the first
  time it runs on a phone.

## Signing and later versions

Android installs a new version of an app only over one signed with the same key.

- **1.0 and 1.1 were each signed with a one-off key**, so uninstall the installed version before
  installing 1.2. "Signing of this build", below these notes, says which key signed 1.2 and prints
  the certificate's SHA-256.
- Once the secrets `EXPERIENCE_UPDATER_KEYSTORE_B64`, `EXPERIENCE_UPDATER_KEYSTORE_PASSWORD`,
  `EXPERIENCE_UPDATER_KEY_ALIAS` (and optionally `EXPERIENCE_UPDATER_KEY_PASSWORD`) are added to
  the repository, the APK is signed with that stable key and later versions install over it
  without uninstalling.
- The copy inside Experience Desktop OS is built and signed by the Desktop OS build itself and
  is updated with the system: this APK is not meant for Experience Desktop OS and does not install
  over that copy.
- No keystore is ever stored in this public repository or attached to a release.

Experience Updater 1.1's and 1.0's notes stay in `docs/releases/experience-updater-1.1.md` and
`docs/releases/experience-updater-1.0.md`.

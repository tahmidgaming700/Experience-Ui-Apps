# EarthOS Updater 1.4 (pre-release) - for the Huawei Y9 2019 (JKM-LX2)

A small, standalone **updater app** for one phone: the repository owner's Huawei Y9 2019
(JKM-LX2). It is an ordinary app you install yourself (`ExperienceUpdater-1.4.apk`). It does not
need root or any system permission, and it is not part of any phone ROM image. It works on Pixel
EarthOS 12.1 (Android 12L), Pixel Experience 13 (Android 13) and Android 14.

> **Read this first**
> - **Uninstall EarthOS Updater 1.3 (or earlier) before installing 1.4.** The earlier builds were
>   each signed with a one-off key, so Android refuses to install 1.4 over them, whatever key signs
>   1.4 (see [Signing](#signing-and-later-versions)). Uninstalling only loses the app's settings
>   (source, beta switch, OS lane, admin unlock and its install record); downloads on the microSD
>   card stay.
> - **This app has not been tested on a phone.** It was built and unit-tested on a computer only.
> - **Made only for the Huawei Y9 2019 (JKM-LX2)**: the phone checks, manifests, microSD card
>   downloads and recovery steps are unchanged.
> - **The repository is public**: anyone can see and download this pre-release and the builds it
>   offers.

| File | What it is |
|---|---|
| `ExperienceUpdater-1.4.apk` | The app (package `com.experience.updater`, versionCode 5, minSdk 30, targetSdk 30 like the other EarthOS apps). |
| `SHA256SUMS` | Checksum of the APK. |

## What changed since 1.3

- **Admin access.** A new **Admin access** item in the 3-dot menu opens a dialog for the owner's
  email and its admin key. When the key matches, admin mode turns on for this phone and:
  - the beta channel is forced on,
  - both OS lanes (EarthOS and Altura OS Mobile) switch freely,
  - the device gate is **bypassed** so the owner's own phone can check for and see offers even when
    the automatic device check says "unsupported" (the erase and not-boot-tested warnings still
    show), and
  - an **Admin / developer** panel appears, listing the device-gate result and evidence, the update
    source and channel, the OS lane, the `su` path, and the pending/installed build.

  The admin key is derived from the owner's email with a separate `earthos-admin:` hash (distinct
  from, and longer than, the beta enrollment ID - twelve Crockford base32 characters, `AD-XXXX-XXXX-XXXX`).
  **This is a client-side convenience unlock for the owner's own phone, not a security boundary**:
  the check runs on the phone, so anyone with the key and email can turn it on. It unlocks nothing
  that would bypass a signature check on the phone or in the recovery.

- **Everything from 1.3 is kept**: the HarmonyOS-style Software update screen (EarthOS/Harmony's own
  artwork and wordmark - **no third-party operating-system logo or wordmark**), the overflow menu
  (Switch to EarthOS / Switch to Altura OS Mobile / Enroll in or Leave the beta program), the
  developer-issued offline beta enrollment (answer the multiple-choice questions, email
  `tahmidgaming700@gmail.com`, enter the ID the developer replies with - checked on the phone,
  offline, never shown in the app), and staged upgrades (Pixel Experience 12.1 is offered the
  first Pixel Experience 13 security patch, later 13 patches then arrive as ordinary updates).

- **On a phone the download, verification, recovery steps, device check and Desktop OS mode are
  unchanged.** `boot_tested` stays `false` everywhere.

## Signing and later versions

Android installs a new version of an app only over one signed with the same key.

- **1.0, 1.1, 1.2 and 1.3 were each signed with a one-off key**, so uninstall the installed version
  before installing 1.4. "Signing of this build", below these notes, says which key signed 1.4 and
  prints the certificate's SHA-256.
- Once the secrets `EXPERIENCE_UPDATER_KEYSTORE_B64`, `EXPERIENCE_UPDATER_KEYSTORE_PASSWORD`,
  `EXPERIENCE_UPDATER_KEY_ALIAS` (and optionally `EXPERIENCE_UPDATER_KEY_PASSWORD`) are added to
  the repository, the APK is signed with that stable key and later versions install over it
  without uninstalling.
- The copy inside EarthOS S Desktop is built and signed by the Desktop OS build itself and is
  updated with the system: this APK is not meant for EarthOS S Desktop and does not install over
  that copy.
- No keystore is ever stored in this public repository or attached to a release.

EarthOS Updater 1.3's, 1.2's, 1.1's and 1.0's notes stay in `docs/releases/experience-updater-1.3.md`,
`docs/releases/experience-updater-1.2.md`, `docs/releases/experience-updater-1.1.md` and
`docs/releases/experience-updater-1.0.md`.

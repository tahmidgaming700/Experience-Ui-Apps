# EarthOS Updater 1.3 (pre-release) - for the Huawei Y9 2019 (JKM-LX2)

A small, standalone **updater app** for one phone: the repository owner's Huawei Y9 2019
(JKM-LX2). It is an ordinary app you install yourself (`ExperienceUpdater-1.3.apk`). It does not
need root or any system permission, and it is not part of any phone ROM image. It works on Pixel
EarthOS 12.1 (Android 12L), Pixel Experience 13 (Android 13) and Android 14.

> **Read this first**
> - **Uninstall EarthOS Updater 1.2 (or earlier) before installing 1.3.** The earlier builds were
>   each signed with a one-off key, so Android refuses to install 1.3 over them, whatever key signs
>   1.3 (see [Signing](#signing-and-later-versions)). Uninstalling only loses the app's settings
>   (source, beta switch, OS lane and its install record); downloads on the microSD card stay.
> - **This app has not been tested on a phone.** It was built and unit-tested on a computer only.
> - **Made only for the Huawei Y9 2019 (JKM-LX2)**: the phone checks, manifests, microSD card
>   downloads and recovery steps are unchanged.
> - **The repository is public**: anyone can see and download this pre-release and the builds it
>   offers.

| File | What it is |
|---|---|
| `ExperienceUpdater-1.3.apk` | The app (package `com.experience.updater`, versionCode 4, minSdk 30, targetSdk 30 like the other EarthOS apps). |
| `SHA256SUMS` | Checksum of the APK. |

## What changed since 1.2

- **New Software update screen.** The phone screen is redrawn as a single update view: a soft
  sphere backdrop, the selected OS name as a wordmark with a blue underline accent, the version
  line, a blue "Your software is up to date", and a "Check for updates" button. While a build
  downloads it shows a circular progress ring with the percentage, the version and the size, the
  changelog and a Cancel button. The artwork and wordmark are EarthOS/Harmony's own - **no
  third-party operating-system logo or wordmark is used.**
- **Overflow menu.** A 3-dot menu offers **Switch to EarthOS** (the Android ROM update lane, the
  normal behaviour) and **Switch to Altura OS Mobile** (an honest info panel: Altura Mobile is a
  full Linux phone OS installed from Harmony Internet Recovery, not an over-the-air update), plus
  **Enroll in the beta program**.
- **Developer-issued beta enrollment.** The beta channel is unlocked by enrolling: you answer a
  few multiple-choice questions (including a required acknowledgement that beta builds are not
  boot-tested and may not start), enter your email, and tap a button that opens a pre-filled email
  to `tahmidgaming700@gmail.com`. The developer replies with an enrollment ID, which you enter to
  join. The ID is checked **on the phone, offline** - there is no server, and nothing is sent
  automatically; your email is sent only when you choose to send that one email from your own mail
  app. The ID is never displayed in the app: it comes from the developer.
- **Staged upgrades.** From an older Android version the updater now offers the **first** build of
  the next Android version (its earliest security patch), not the newest - so Pixel Experience
  12.1 is offered the **first Pixel Experience 13 security patch**, and later 13 patches then
  arrive as ordinary updates. Same-version updates still offer the newest build.
- **On a phone the download, verification, recovery steps, device check and Desktop OS mode are
  unchanged.** `boot_tested` stays `false` everywhere.

## Signing and later versions

Android installs a new version of an app only over one signed with the same key.

- **1.0, 1.1 and 1.2 were each signed with a one-off key**, so uninstall the installed version
  before installing 1.3. "Signing of this build", below these notes, says which key signed 1.3 and
  prints the certificate's SHA-256.
- Once the secrets `EXPERIENCE_UPDATER_KEYSTORE_B64`, `EXPERIENCE_UPDATER_KEYSTORE_PASSWORD`,
  `EXPERIENCE_UPDATER_KEY_ALIAS` (and optionally `EXPERIENCE_UPDATER_KEY_PASSWORD`) are added to
  the repository, the APK is signed with that stable key and later versions install over it
  without uninstalling.
- The copy inside EarthOS S Desktop is built and signed by the Desktop OS build itself and is
  updated with the system: this APK is not meant for EarthOS S Desktop and does not install over
  that copy.
- No keystore is ever stored in this public repository or attached to a release.

EarthOS Updater 1.2's, 1.1's and 1.0's notes stay in `docs/releases/experience-updater-1.2.md`,
`docs/releases/experience-updater-1.1.md` and `docs/releases/experience-updater-1.0.md`.

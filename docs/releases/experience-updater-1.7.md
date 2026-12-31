# EarthOS Updater 1.7 (pre-release) - for the Huawei Y9 2019 (JKM-LX2)

This release (1.7):
- Shizuku support: the updater's install / reboot-to-recovery can run through Shizuku when a real su binary can't be used (e.g. phh-su in /data/local/tmp, blocked by SELinux). Shizuku starts a privileged process over ADB or root and shows its own per-app permission prompt.
  - Reboot to recovery works with Shizuku started via ADB (shell) or root.
  - The full install (writing the OpenRecoveryScript + relabel) needs ROOT, so start Shizuku as root for that (you can, via temp-root).
  - Admin/developer panel shows Shizuku status and a Grant button, and a privileged-method preference (auto / su / shizuku).
- A su in /data/local/tmp still can't be exec'd by an app (SELinux); Shizuku or the rooted ROM is the way.


This release (1.7):
- New EarthOS orbit logo on the update screen and as the app icon; the blue underline is removed.
- Single-screen update view (no scroll) with a ring-through-earth animation while checking for updates.
- Set su path (advanced): force a specific su/phh-su binary, e.g. /data/local/tmp/phh-su; su detection relaxed and broadened. A normal app often cannot exec a su in /data/local/tmp (SELinux); the reliable root is the rooted ROM (/system/bin).
- Altura OS Mobile OTA lane shows the published Phosh and Plasma builds.


A small, standalone **updater app** for one phone: the repository owner's Huawei Y9 2019
(JKM-LX2). It is an ordinary app you install yourself (`ExperienceUpdater-1.7.apk`). It does not
need root or any system permission, and it is not part of any phone ROM image (the rooted
builds preinstall it as a convenience, but it is the same `com.experience.updater` app). It works
on EarthOS 12.1 (Android 12L), Pixel Experience 13 (Android 13) and Android 14.

> **Read this first**
> - **Uninstall EarthOS Updater 1.4 (or earlier) before installing 1.7.** The earlier builds were
>   each signed with a one-off key, so Android refuses to install 1.7 over them, whatever key signs
>   1.7 (see [Signing](#signing-and-later-versions)). Uninstalling only loses the app's settings
>   (source, beta switch, OS lane, Altura edition, admin unlock and its install record); downloads
>   on the microSD card stay.
> - **This app has not been tested on a phone.** It was built and unit-tested on a computer only.
> - **Made only for the Huawei Y9 2019 (JKM-LX2)**: the phone checks, manifests, microSD card
>   downloads and recovery steps are unchanged.
> - **The repository is public**: anyone can see and download this pre-release and the builds it
>   offers.

| File | What it is |
|---|---|
| `ExperienceUpdater-1.7.apk` | The app (package `com.experience.updater`, versionCode 8, minSdk 30, targetSdk 30 like the other EarthOS apps). |
| `SHA256SUMS` | Checksum of the APK. |

## What changed since 1.4

- **A redesigned Software update screen** in the HarmonyOS style: a sparse, centred hero with a
  soft sphere backdrop, the EarthOS wordmark and a thin blue accent, a single pill action, and a
  thin blue download ring. It uses **no third-party operating-system logo or wordmark** - the
  sphere and wordmark are the project's own. The system details, update source and the honest
  notes (not-boot-tested, erase and provenance) moved off the front screen into the 3-dot menu's
  "Software info", "Update source" and "About updates" screens; they are all still reachable.

- **Altura OS Mobile is a real lane with both editions.** The "Switch to Altura OS Mobile" lane
  now reads an Altura OTA manifest (`altura-mobile-jkm-lx2.json`) and shows the latest **Phosh**
  and **Plasma Mobile** build, with an edition toggle. Altura OS Mobile is a full Linux
  (Droidian/Debian) phone OS that **replaces Android and erases the phone**, flashed from Harmony
  Internet Recovery - a **guided install, not a silent over-the-air update**, and the lane says so.
  When no Altura build is published yet, the lane shows that plainly rather than inventing one.

- **Local update** (3-dot menu). Pick an update `.zip` you already have from the microSD card;
  the app copies it to the card where the recovery can read it, then installs it (root), or shows
  the recovery steps when there is no root. A locally picked zip is **not** checked against a
  channel manifest, so only use zips you trust - the recovery's own signature check is the only
  gate.

- **Reboot to recovery** (3-dot menu). One tap (with a confirm) reboots straight into the recovery
  using your root (`su`); with no root it explains the Power + Volume Up key combo. This uses root,
  **not** the Android `REBOOT`/`RECOVERY` system permissions (the app holds none).

- **Root detection covers every common path.** The app now looks for `su` and `phh-su` across all
  the usual root locations - `/system/bin`, `/system/xbin`, `/sbin`, Magisk directories, vendor,
  and `/data/local/tmp` (where the Y9's temporary-root exploit leaves them) - and scans the `PATH`
  for both names. So "Install automatically (root)" and admin mode find your root whether it is a
  rooted build or temporary root.

## Signing and later versions

This build is signed with the updater's stable key when the `EXPERIENCE_UPDATER_KEYSTORE_B64`
repository secret is set; otherwise it is signed with a **one-off key** generated for the build.
The release notes the workflow appends ("**Signing of this build**") say which, with the signing
certificate. Because the earlier versions were signed with other one-off keys, Android refuses to
install one over another - so **uninstall the older EarthOS Updater first**.

Nothing here is boot-tested: no build the updater offers has been confirmed to start on a real
phone, and the updater itself has only been built and unit-tested on a computer.

> Updater 1.8.1 is functionally identical to 1.8; it is re-signed with the repository's STABLE
> key (EXPERIENCE_UPDATER_KEYSTORE_* secrets) so later versions install in place without an
> uninstall. boot_tested=false.

# EarthOS Updater 1.8.1 (pre-release) - for the Huawei Y9 2019 (JKM-LX2)

This release (1.8):
- The "Switch to Altura OS Mobile" lane now surfaces the FULL flashable set for the chosen edition, not just a single installer line. Under the red "Replaces Android (erases the phone)" warning it breaks down what gets flashed - the Installer, each Rootfs part (part 1, plus part 2 for Plasma Mobile) and the Kernel (with its release string, e.g. "Kernel 4.9.148-altura-os") - each with its human size.
- A primary "Install all" action, plus explicit "Switch to Altura" and "Switch to Android" (revert) actions. All three reboot into Harmony Internet Recovery, which fetches, verifies (Harmony signature) and flashes the signed set itself - a guided install, not a silent over-the-air update. The app writes the OpenRecoveryScript and reboots; it flashes nothing itself.
- The Altura OTA manifest is read as schema 2 (kernel + per-edition installer / rootfs[] / to_altura / to_android), falling back to schema 1 (installer only) so an older manifest still reads without error.
- "How to install" is kept, and every Altura action is gated on privileged access (su or Shizuku) exactly like the EarthOS installs.


A small, standalone **updater app** for one phone: the repository owner's Huawei Y9 2019
(JKM-LX2). It is an ordinary app you install yourself (`ExperienceUpdater-1.8.apk`). It does not
need root or any system permission, and it is not part of any phone ROM image (the rooted
builds preinstall it as a convenience, but it is the same `com.experience.updater` app). It works
on EarthOS 12.1 (Android 12L), Pixel Experience 13 (Android 13) and Android 14.

> **Read this first**
> - **Uninstall EarthOS Updater 1.4 (or earlier) before installing 1.8.** The earlier builds were
>   each signed with a one-off key, so Android refuses to install 1.8 over them, whatever key signs
>   1.8 (see [Signing](#signing-and-later-versions)). Uninstalling only loses the app's settings
>   (source, beta switch, OS lane, Altura edition, admin unlock and its install record); downloads
>   on the microSD card stay.
> - **This app has not been tested on a phone.** It was built and unit-tested on a computer only.
> - **Made only for the Huawei Y9 2019 (JKM-LX2)**: the phone checks, manifests, microSD card
>   downloads and recovery steps are unchanged.
> - **The repository is public**: anyone can see and download this pre-release and the builds it
>   offers.

| File | What it is |
|---|---|
| `ExperienceUpdater-1.8.apk` | The app (package `com.experience.updater`, versionCode 9, minSdk 30, targetSdk 30 like the other EarthOS apps). |
| `SHA256SUMS` | Checksum of the APK. |

## What changed since 1.7

- **The Altura lane shows the whole flashable set and installs all of it.** The "Switch to Altura
  OS Mobile" screen used to show one "installer" line and a single "How to install" button. For the
  selected edition it now lists, under the red "Replaces Android (erases the phone)" warning, a
  breakdown of **what gets flashed** - **Installer**, **Rootfs part 1** (and **part 2** for Plasma
  Mobile), and the **Kernel** (with its release string) - each with its human size. A primary
  **Install all** button queues the whole set, and two explicit actions **Switch to Altura** (the
  `to_altura` zip) and **Switch to Android** (the `to_android` revert zip) flash those single zips.

- **It is still a guided Internet Recovery install, not a silent OTA.** "Install all" and the two
  Switch actions write a Harmony Internet Recovery **OpenRecoveryScript** and reboot to recovery;
  **Harmony Internet Recovery** (the network-enabled, signature-locked, TWRP-based recovery) fetches,
  verifies against the Harmony signature and flashes each part - the installer, every rootfs part
  and the kernel - **by itself**. The updater app does not fetch or flash anything, and it does not
  claim to. Every action is gated on privileged access (su or Shizuku) like the EarthOS installs;
  with no privileged access the lane tells you to flash Internet Recovery and use "How to install".

- **Schema 2 Altura manifest, with a schema-1 fallback.** The updater now reads the richer
  `altura-mobile-jkm-lx2.json` (schema 2): a shared `kernel` block and, per edition, an `installer`
  object, a `rootfs` array (one or more parts), and the `to_altura` / `to_android` switch zips. When
  the manifest is schema 1 (or the new fields are missing) it falls back to the installer-only
  reading, so an old manifest never crashes the lane.

## Signing and later versions

This build is signed with the updater's stable key when the `EXPERIENCE_UPDATER_KEYSTORE_B64`
repository secret is set; otherwise it is signed with a **one-off key** generated for the build.
The release notes the workflow appends ("**Signing of this build**") say which, with the signing
certificate. Because the earlier versions were signed with other one-off keys, Android refuses to
install one over another - so **uninstall the older EarthOS Updater first**.

Nothing here is boot-tested: no build the updater offers has been confirmed to start on a real
phone, and the updater itself has only been built and unit-tested on a computer.

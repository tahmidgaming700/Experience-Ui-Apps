> Updater 1.8.2 adds incremental (delta) updates for the Pixel Experience line: when the phone is
> on the build a delta was made from, the updater downloads a small delta zip instead of the full
> ~1 GB package, and falls back to the full zip if the delta can't be downloaded or verified. It
> flashes nothing itself (recovery does). boot_tested=false.

# EarthOS Updater 1.8.2 (pre-release) - for the Huawei Y9 2019 (JKM-LX2)

A small, standalone **updater app** for one phone: the repository owner's Huawei Y9 2019
(JKM-LX2). It is an ordinary app you install yourself (`ExperienceUpdater-1.8.2.apk`). It does not
need root or any system permission, and it is not part of any phone ROM image (the rooted
builds preinstall it as a convenience, but it is the same `com.experience.updater` app). It works
on EarthOS 12.1 (Android 12L), Pixel Experience 13 (Android 13) and Android 14.

> **Read this first**
> - **Uninstall EarthOS Updater 1.4 (or earlier) before installing 1.8.2.** The 1.4-and-earlier
>   builds were each signed with a one-off key, so Android refuses to install over them whatever key
>   signs 1.8.2 (see [Signing](#signing-and-later-versions)). If you already run 1.8 or 1.8.1 signed
>   with the repository's stable key, 1.8.2 installs in place. Uninstalling only loses the app's
>   settings (source, beta switch, OS lane, Altura edition, admin unlock and its install record);
>   downloads on the microSD card stay.
> - **This app has not been tested on a phone.** It was built and unit-tested on a computer only.
> - **Made only for the Huawei Y9 2019 (JKM-LX2)**: the phone checks, manifests, microSD card
>   downloads and recovery steps are unchanged.
> - **The repository is public**: anyone can see and download this pre-release and the builds it
>   offers.

| File | What it is |
|---|---|
| `ExperienceUpdater-1.8.2.apk` | The app (package `com.experience.updater`, versionCode 11, minSdk 30, targetSdk 30 like the other EarthOS apps). |
| `SHA256SUMS` | Checksum of the APK. |

## What changed since 1.8.1

- **Incremental (delta) updates for the Pixel Experience line.** Each Pixel Experience release now
  publishes, alongside the full `ExperienceUpdate-…-personal.zip`, a Harmony-signed
  `…-personal-delta.zip` - the binary difference (bsdiff) from the **previous** published build's
  system image to the new one - and records it in the OTA manifest
  (`pixel-experience-jkm-lx2.json`) as an `incremental` object keyed on the source build's
  `ro.system.build.date.utc`.

- **The updater decides delta vs full at offer time.** When the phone's installed
  `ro.system.build.date.utc` is exactly the delta's `from_system_build_date_utc`, the updater
  offers the **delta** and shows it as a small "Delta update · <size>", with the **full** update
  named as the fallback. On any other installed build (or when a build publishes no delta) it
  offers the **full** zip exactly as before. The install routes the delta zip to the recovery
  through the same path as a full zip; flashing it produces the same final build, so the install is
  still recorded under the final build number.

- **Automatic fallback to the full zip.** If the delta download or its SHA-256 verification fails,
  the updater offers to download the **full** update instead (it installs the same build). Picking a
  different build deletes the other one's partial file from the card, as before - still one update
  zip on the card at a time.

- **Honest framing is unchanged.** The updater still flashes nothing itself - it writes the
  recovery's install command (OpenRecoveryScript) and restarts into recovery, which installs the
  zip. Nothing here is boot-tested.

## Signing and later versions

This build is signed with the updater's stable key when the `EXPERIENCE_UPDATER_KEYSTORE_B64`
repository secret is set; otherwise it is signed with a **one-off key** generated for the build.
The release notes the workflow appends ("**Signing of this build**") say which, with the signing
certificate. If an earlier version on the phone was signed with a different key, Android refuses to
install over it - so **uninstall the older EarthOS Updater first**.

Nothing here is boot-tested: no build the updater offers has been confirmed to start on a real
phone, and the updater itself has only been built and unit-tested on a computer.

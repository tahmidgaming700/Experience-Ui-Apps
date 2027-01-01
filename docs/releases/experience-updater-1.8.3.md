> Updater 1.8.3 adds fast multi-connection (segmented) downloads: when the server supports byte
> ranges, the ~1.37 GB ROM and the small delta zips download over several parallel connections and
> resume each segment where it left off, instead of one stream from zero. It falls back to the
> single-stream download when ranges aren't supported or anything goes wrong, and the SHA-256
> verification of the finished file is unchanged. It flashes nothing itself (recovery does).
> boot_tested=false.

# EarthOS Updater 1.8.3 (pre-release) - for the Huawei Y9 2019 (JKM-LX2)

A small, standalone **updater app** for one phone: the repository owner's Huawei Y9 2019
(JKM-LX2). It is an ordinary app you install yourself (`ExperienceUpdater-1.8.3.apk`). It does not
need root or any system permission, and it is not part of any phone ROM image (the rooted
builds preinstall it as a convenience, but it is the same `com.experience.updater` app). It works
on EarthOS 12.1 (Android 12L), Pixel Experience 13 (Android 13) and Android 14.

> **Read this first**
> - **Uninstall EarthOS Updater 1.4 (or earlier) before installing 1.8.3.** The 1.4-and-earlier
>   builds were each signed with a one-off key, so Android refuses to install over them whatever key
>   signs 1.8.3 (see [Signing](#signing-and-later-versions)). If you already run 1.8, 1.8.1 or 1.8.2
>   signed with the repository's stable key, 1.8.3 installs in place. Uninstalling only loses the
>   app's settings (source, beta switch, OS lane, Altura edition, admin unlock and its install
>   record); downloads on the microSD card stay.
> - **This app has not been tested on a phone.** It was built and unit-tested on a computer only.
> - **Made only for the Huawei Y9 2019 (JKM-LX2)**: the phone checks, manifests, microSD card
>   downloads and recovery steps are unchanged.
> - **The repository is public**: anyone can see and download this pre-release and the builds it
>   offers.

| File | What it is |
|---|---|
| `ExperienceUpdater-1.8.3.apk` | The app (package `com.experience.updater`, versionCode 12, minSdk 30, targetSdk 30 like the other EarthOS apps). |
| `SHA256SUMS` | Checksum of the APK. |

## What changed since 1.8.2

- **Fast multi-connection (segmented) downloads.** When the download server reports that it serves
  byte ranges, the updater splits the file into up to 8 contiguous segments and downloads them over
  parallel connections, writing each segment straight into the final file at its own offset (no
  second full-size temp file - the microSD card has room for one image, not two). This speeds up
  both the full ~1.37 GB package and the small delta zips on connections where a single stream
  doesn't saturate the link. The hero ring shows "Downloading · N connections" while it runs.

- **Per-segment resume.** Each segment's progress is recorded, so a paused or dropped download
  re-requests only the remaining part of each segment, never the whole file from zero. A single
  connection that drops mid-segment is retried from where it stopped.

- **Automatic fallback, unchanged verification.** If the server doesn't support byte ranges, or the
  storage can't be written at offsets, or anything goes wrong, the updater uses the same
  single-stream download as before. Either way the finished file is read back and checked against
  the manifest's size and SHA-256 exactly as in earlier versions, and a mismatch deletes it. The
  segmented download produces a byte-identical file.

- **Everything from 1.8.2 is kept.** Incremental (delta) updates for the Pixel Experience line, the
  delta-vs-full decision at offer time, and the automatic fallback to the full zip all work as
  before; the multi-connection download applies to whichever zip (delta or full) is being fetched.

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

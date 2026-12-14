# Experience Updater 1.0 (pre-release) - for the Huawei Y9 2019 (JKM-LX2)

A small, standalone **updater app** for one phone: the repository owner's Huawei Y9 2019
(JKM-LX2). It is an ordinary app you install yourself (`ExperienceUpdater-1.0.apk`). It does not
need root or any system permission, and it is not part of any ROM image. It works on Pixel
Experience 12.1 (Android 12L), Pixel Experience 13 (Android 13) and Android 14.

> **Read this first**
> - **This app has not been tested on a phone.** It was built and unit-tested on a computer only.
>   Nothing it downloads has been boot-tested either; every build it offers says so.
> - **Made for the JKM-LX2.** It recognises the phone from the vendor's properties (model
>   `JKM-*`, device `HWJKM-H`, board `JKM`) together with the Kirin 710 SoC, because a GSI reports
>   a generic model. Another JKM model on the Kirin 710 (Huawei's shared vendor can report one)
>   gets a notice with the reported values instead of a refusal; any other phone is refused with
>   *"This updater only supports the Huawei Y9 2019 (JKM-LX2)"* and offered nothing.
> - **A microSD card is required.** The phone's recovery cannot read its internal storage (Huawei's
>   encryption), so updates are saved to the card.
> - **The repository is public**: anyone can see and download this pre-release and the builds it
>   offers.

| File | What it is |
|---|---|
| `ExperienceUpdater-1.0.apk` | The app (package `com.experience.updater`, minSdk 30, targetSdk 30 like the other Experience apps). |
| `SHA256SUMS` | Checksum of the APK. |

## What it does

The main screen shows **this phone** (Android version, system, build, and the installed build
when the updater can tell), the **update source** and its **channel**, and **Check for updates**.

- **Source: Pixel Experience** (the default, except on Experience UI, where the default is
  Experience UI). Reads
  `https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/pixel-experience-jkm-lx2.json`,
  a new manifest (schema 2) that lists a sequence of builds per channel (Pixel Experience 12.1,
  13, ...), each with the Android versions it installs from (`requires.from_sdk`) and whether it
  keeps or erases data. A build marked `"requires": {"experience_ui": false}` (Pixel
  Experience 13 and the Android 14 build) is never offered to a phone running Experience UI.
- **Beta channel** switch: on = the beta channel of the current source, off = stable.
- **Switch to Experience UI** / **Switch to Pixel Experience**: changes the source. Experience UI
  reads the existing `experience-ui-12-jkm-lx2.json` (or `experience-ui-11-jkm-lx2.json` on
  Android 11), stable or beta.

Choices are remembered. The updater offers the newest build of the channel that installs from
the running Android version and is newer than what is installed. Pure Pixel Experience has no
build-number property, so the updater recognises the installed build by the system's build date
(`ro.system.build.date.utc`, recorded in the manifest) and by its own record of what it
downloaded, so a build is not offered again once it is installed.

**Going back to Experience UI 2.0 (Android 12L) from Android 13 or 14 is a downgrade**: the
updater says so in red and adds the **Factory data reset** step, which erases the phone's
internal storage, apps and accounts (not the microSD card). Builds marked `"data": "erase"` get
the same warning.

### Download

The zip is downloaded by a foreground service with a progress notification (Android 13 and newer
ask for the notification permission; if you refuse, the download still runs and shows its
progress in the app). It can be paused and resumed, and it must match the manifest's **size and
SHA-256** or it is deleted. The hash is checked by reading the file back from the card after it
is written and synced, and again when the app is next opened. The file name starts with the
build number, so two builds never share a name, and the file of an earlier build is deleted when
another build is downloaded. Only one download runs at a time; the app offers to pause the other
one. It is saved to the microSD card in **Download/ExperienceUpdates**
(through Android's MediaStore, no storage permission needed); if that fails, to the app's own
folder on the card (`Android/data/com.experience.updater/files/ExperienceUpdates`, which is
deleted if you uninstall the app).

### Install

Without root (pure Pixel Experience has none), the app shows the steps:

1. Back up (the recovery cannot back up the phone's data).
2. Turn the phone off.
3. Unplug the USB cable, then hold **Power + Volume Up** until the recovery opens.
4. Choose **Apply update from SD card**, open **Download/ExperienceUpdates**, pick the file and
   confirm.
5. Only for an erasing build or a downgrade: **Factory data reset** (not for a build whose
   installer erases data itself, such as the Pixel Experience 12.1 builds; their own extra steps
   are shown instead).
6. **Reboot system now**.

If an `su` binary is present (Experience UI 2.0 includes phh-su), **Install automatically (root)**
asks for root, checks the file's SHA-256 again, writes the OpenRecoveryScript
`install /external_sd/Download/ExperienceUpdates/<file>` to `/cache/recovery/openrecoveryscript`
and restarts into recovery. It never wipes anything itself. If the restart does not happen, the
queued install can be cancelled from the app (it removes the script as root). The updater records
a build as being installed only when you tap *I'm installing it now from the recovery* or the
automatic install starts. The app only says root may be
available when it finds an `su` binary, and asks for access when you tap the button.

## Honesty notes

- The Pixel Experience bases this updater offers contain upstream **PixelPropsUtils**, which
  reports a Pixel device identity to some Google apps. This app adds no fingerprint, security
  patch or Play Integrity spoofing of its own.
- Pixel Experience 12.1 is end of life upstream (security patch 2022-11-05).
- Every build in the manifests is published with `"boot_tested": false` until a boot on a real
  JKM-LX2 is recorded.

## Signing and later versions

Android installs a new version of an app only over one signed with the same key.

- If the repository has the secrets `EXPERIENCE_UPDATER_KEYSTORE_B64`,
  `EXPERIENCE_UPDATER_KEYSTORE_PASSWORD`, `EXPERIENCE_UPDATER_KEY_ALIAS` (and optionally
  `EXPERIENCE_UPDATER_KEY_PASSWORD`), the APK is signed with that stable key and later versions
  install over it.
- Without them, the release workflow signs with a **one-off key** generated for that run and
  says so below, but only when the workflow is run with `allow_one_off_key` set; otherwise a
  publish without the secrets fails. Setting only some of the three secrets always fails. If the
  release already holds the APK, a new one must be signed with the same certificate or the
  workflow refuses to replace it. A later version cannot be installed over it: uninstall Experience Updater first.
  No keystore is ever stored in this public repository or attached to a release, because anyone
  holding it could sign an "update" that installs over this app and takes over its data and any
  root permission granted to it.

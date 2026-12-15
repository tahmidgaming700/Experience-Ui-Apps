# Experience Updater 1.1 (pre-release) - for the Huawei Y9 2019 (JKM-LX2)

A small, standalone **updater app** for one phone: the repository owner's Huawei Y9 2019
(JKM-LX2). It is an ordinary app you install yourself (`ExperienceUpdater-1.1.apk`). It does not
need root or any system permission, and it is not part of any ROM image. It works on Pixel
Experience 12.1 (Android 12L), Pixel Experience 13 (Android 13) and Android 14.

> **Read this first**
> - **Uninstall Experience Updater 1.0 before installing 1.1.** 1.0 was signed with a one-off
>   key, so Android refuses to install 1.1 over it, whatever key signs 1.1 (see
>   [Signing](#signing-and-later-versions)). Uninstalling only loses the app's settings (source, beta switch and its install
>   record); downloads on the microSD card stay.
> - **This app has not been tested on a phone.** It was built and unit-tested on a computer only.
>   Nothing it downloads has been boot-tested either; every build it offers says so.
> - **Made only for the Huawei Y9 2019 (JKM-LX2).** See [Which phones it accepts](#which-phones-it-accepts).
> - **A microSD card is required.** The phone's recovery cannot read its internal storage (Huawei's
>   encryption), so updates are saved to the card.
> - **The repository is public**: anyone can see and download this pre-release and the builds it
>   offers.

| File | What it is |
|---|---|
| `ExperienceUpdater-1.1.apk` | The app (package `com.experience.updater`, versionCode 2, minSdk 30, targetSdk 30 like the other Experience apps). |
| `SHA256SUMS` | Checksum of the APK. |

## What changed since 1.0

- **A phone that reports only the Kirin 710 is accepted.** On the owner's JKM-LX2 running the
  Pixel Experience GSI, 1.0 found no JKM name in any identity property (vendor, odm and system
  model, device, name, board): Huawei's vendor reported only `kirin710`, so 1.0 refused the
  phone with *"This updater only supports the Huawei Y9 2019 (JKM-LX2)"*. 1.1 accepts a phone
  whose only identity is the Kirin 710 (`ro.hardware` / `ro.board.platform` / Build.HARDWARE, or
  an identity property whose value is `kirin710` or `hi6260`). Kirin 710 is the code name the
  Huawei Y9 2019 (JKM-LX2) sold in Bangladesh and other global markets reports; JKM is the
  Chinese variant's. Such a phone is shown as **Huawei Y9 2019 (JKM-LX2, Kirin 710)** with a short
  notice, *"Reported as Kirin 710"*: other Kirin 710 phones (such as the Honor 8X, P30 lite,
  Mate 20 lite or nova 3i) report the same chip and must not get these builds, and the installers
  check the phone's partitions and vendor
  before they write anything. The notice lists the values the phone reported.
- **Extra evidence from the device tree, when Android allows it.** The updater also tries to read
  `/proc/device-tree/hisi,product_name`, `hisi,boardname` and `model` (no root; Android usually
  denies this to apps, and then they are simply skipped). A JKM name there counts like a JKM
  property. Another product's model code there (for example `MAR-LX1A`) only adds a notice,
  *"The device tree names another model"*, and is never a refusal: what this phone's kernel
  writes there is not known, and a refusal could not be overridden.
- **More Huawei/Honor model codes are recognised** as another phone: codes with a lower-case or
  longer suffix after the number, such as `INE-LX1r` (nova 3i), `HRY-LX1MEB` (Honor 10 Lite) or
  `JSN-AL00a` (Honor 8X, China), are refused like `MAR-LX1A`.
- Nothing else changed: the manifests, downloads, checksums and install steps are the same as
  in 1.0.

## Which phones it accepts

A GSI reports a generic model, so the updater looks at the vendor's properties and the SoC:

- **A JKM model** (vendor model `JKM-*`, device `HWJKM-H`, board `JKM`) with the Kirin 710:
  accepted. Another JKM model than JKM-LX2 (Huawei's shared vendor can report one) gets a notice
  with the reported values.
- **Only the Kirin 710, no JKM name** (new in 1.1): accepted as *Kirin 710 phone (model not
  reported)* with the notice above. Install its builds only if this phone really is the Huawei Y9 2019
  (JKM-LX2).
- **Refused** with *"This updater only supports the Huawei Y9 2019 (JKM-LX2)"* and offered
  nothing: no JKM name and no Kirin 710; a JKM (or `kirin710`) name on another SoC; a Kirin 710
  phone that names another model in a property (a Huawei/Honor model code such as `MAR-LX1A`,
  `JSN-L21` or `INE-LX1r`, or a vendor device code such as `HWMAR`). Another model in the device
  tree only adds a notice.

## What it does

The main screen shows **this phone** (Android version, system, build, and the installed build
when the updater can tell), the **update source** and its **channel**, and **Check for updates**.

- **Source: Pixel Experience** (the default, except on Experience UI, where the default is
  Experience UI). Reads
  `https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/pixel-experience-jkm-lx2.json`,
  a manifest (schema 2) that lists a sequence of builds per channel (Pixel Experience 12.1, 13,
  ...), each with the Android versions it installs from (`requires.from_sdk`) and whether it
  keeps or erases data. A build marked `"requires": {"experience_ui": false}` is never offered
  to a phone running Experience UI.
- **Beta channel** switch: on = the beta channel of the current source, off = stable.
- **Switch to Experience UI** / **Switch to Pixel Experience**: changes the source. Experience UI
  reads `experience-ui-12-jkm-lx2.json` (or `experience-ui-11-jkm-lx2.json` on Android 11),
  stable or beta.

Choices are remembered. The updater offers the newest build of the channel that installs from
the running Android version and is newer than what is installed. Pure Pixel Experience has no
build-number property, so the updater recognises the installed build by the system's build date
(`ro.system.build.date.utc`, recorded in the manifest) and by its own record of what it
downloaded.

**Going back to Experience UI 2.0 (Android 12L) from Android 13 or 14 is a downgrade**: the
updater says so in red and adds the **Factory data reset** step, which erases the phone's
internal storage, apps and accounts (not the microSD card). Builds marked `"data": "erase"` get
the same warning.

### Download to the microSD card

The zip is downloaded by a foreground service with a progress notification. It can be paused
and resumed, and it must match the manifest's **size and SHA-256** or it is deleted (checked by
reading the file back from the card, and again when the app is next opened). It is saved to the
microSD card in **Download/ExperienceUpdates** (through Android's MediaStore, no storage
permission needed); if that fails, to the app's own folder on the card
(`Android/data/com.experience.updater/files/ExperienceUpdates`, deleted if you uninstall the
app, so move a download from there before uninstalling 1.0 or 1.1). Without a microSD card
nothing can be installed: the recovery cannot read the phone's internal storage.

### Install from the recovery

Without root (pure Pixel Experience has none), the app shows the steps:

1. Back up (the recovery cannot back up the phone's data).
2. Turn the phone off.
3. Unplug the USB cable, then hold **Power + Volume Up** until the recovery opens.
4. Choose **Apply update from SD card**, open **Download/ExperienceUpdates**, pick the file and
   confirm. The installer checks the phone (partitions, vendor) and the zip before it writes
   anything, and stops with nothing written if they do not match.
5. Only for an erasing build or a downgrade: **Factory data reset** (not for a build whose
   installer erases data itself; its own extra steps are shown instead).
6. **Reboot system now**.

If an `su` binary is present (Experience UI 2.0 includes phh-su), **Install automatically (root)**
asks for root, checks the file's SHA-256 again, writes the OpenRecoveryScript
`install /external_sd/Download/ExperienceUpdates/<file>` to `/cache/recovery/openrecoveryscript`
and restarts into recovery. It never wipes anything itself, and a queued install can be
cancelled from the app.

## Honesty notes

- The Pixel Experience bases this updater offers contain upstream **PixelPropsUtils**, which
  reports a Pixel device identity to some Google apps. This app adds no fingerprint, security
  patch or Play Integrity spoofing of its own.
- Pixel Experience 12.1 is end of life upstream (security patch 2022-11-05).
- Every build in the manifests is published with `"boot_tested": false` until a boot on a real
  JKM-LX2 is recorded.
- Accepting a phone that reports only the Kirin 710 means the updater can no longer tell the
  owner's phone from other Kirin 710 phones on its own; the notice and the installers' own
  checks are what stand between a build and the wrong phone.

## Signing and later versions

Android installs a new version of an app only over one signed with the same key.

- **1.0 was signed with a one-off key** generated for its release run, so **uninstall Experience
  Updater 1.0 before installing 1.1**, whichever key signs 1.1.
- 1.1 is signed with a one-off key too only if it is published without the signing secrets
  below; "Signing of this build", below these notes, says which key signed it and prints the
  certificate's SHA-256. With a one-off key, expect to uninstall 1.1 before a later version for
  the same reason.
- Once the secrets `EXPERIENCE_UPDATER_KEYSTORE_B64`, `EXPERIENCE_UPDATER_KEYSTORE_PASSWORD`,
  `EXPERIENCE_UPDATER_KEY_ALIAS` (and optionally `EXPERIENCE_UPDATER_KEY_PASSWORD`) are added to
  the repository, the APK is signed with that stable key and later versions install over it
  without uninstalling (one last uninstall is still needed when moving from a one-off-key
  version to the first stable-key one).
- The release workflow uses a one-off key only when it is run with `allow_one_off_key`;
  otherwise a publish without the secrets fails. Setting only some of the three secrets always
  fails. If the release already holds the APK, a new one must be signed with the same
  certificate or the workflow refuses to replace it. No keystore is ever stored in this public
  repository or attached to a release, because anyone holding it could sign an "update" that
  installs over this app and takes over its data and any root permission granted to it.

Experience Updater 1.0's notes stay in `docs/releases/experience-updater-1.0.md`.

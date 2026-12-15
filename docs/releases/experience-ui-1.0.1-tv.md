# Experience UI 1.0.1 for Android TV — Android 11 GSI (arm32 binder64, A/B)

Experience UI 1.0.1 for Android TV brings the One UI × **Liquid Glass** design to the
big screen: a new **Experience TV Home** launcher and eight Experience apps adapted for
the remote, on top of the LineageOS 18.1 Android TV GSI.

> **Not boot-tested.** This image has not been booted on any TV device, TV box or
> emulator. It is checked only statically (see "How this release is tested"). Keep your
> stock images and a way back (fastboot) before flashing.

## Which file do I want?

| File | What it is | How you use it |
|---|---|---|
| `ExperienceUI-1.0.1-tv-a64_bgN.img.xz` | The system image (xz-compressed) | **The normal way in.** `xz -d`, then `fastboot flash system …` on an unlocked device. |
| `ExperienceUI-1.0.1-tv-a64_bgN.zip` | The same image in a recovery installer, JAR-signed with the public AOSP test key | Custom recoveries on devices with a plain (non-dynamic) `system` partition. |
| `SHA256SUMS`, `*.sha256` | Checksums | Verify your download before flashing. |
| `repack-manifest.json`, `verification.json`, `privapp-permissions-experience-tv.xml` | Build provenance, the image checks this build passed, the generated privileged-permission allowlist | Audit what went into the image. |

The file names never change between builds, so download links stay valid; the exact build
number is in the image, `repack-manifest.json` and **Experience Settings › System updates**.

## Which devices

- **Android TV devices / TV boxes with Project Treble and A/B partitions** whose
  userspace is **32-bit (armeabi-v7a) with a 64-bit binder** — the phh "a64" /
  `arm32_binder64` GSI type. It does **not** run on arm64 (64-bit userspace) devices or
  on phones; for phones use the regular Experience UI GSI.
- **Vendor Android 11 or older.** A GSI must be at least the Android version of the
  device's vendor partition.
- **System partition of about 1.25 GB or more**: the image is about 1,200 MiB unpacked
  (the exact size of each build is under "This build" below), slightly smaller than the
  base's 1,254 MiB, so a partition that holds the base holds this image. Like the base it
  is block-deduplicated (ext4 `shared_blocks`) and mounts read-only only. On devices with
  dynamic partitions there must be that much room in `super`.

## Installing (unlocked bootloader required)

```bash
sha256sum -c SHA256SUMS                       # verify the download
xz -d ExperienceUI-1.0.1-tv-a64_bgN.img.xz
adb reboot fastboot                           # fastbootd (dynamic partitions); or the bootloader's fastboot
fastboot flash system ExperienceUI-1.0.1-tv-a64_bgN.img
fastboot -w                                   # wipe data when coming from another ROM
fastboot reboot

# If it doesn't boot, disable verified boot with your device's stock vbmeta:
fastboot --disable-verity --disable-verification flash vbmeta vbmeta.img
```

The `.zip` writes `system.img` to the current slot's `system` partition when the device
has one (custom recovery, no dynamic partitions); on dynamic-partition devices it stops
and shows the fastbootd steps above. A **stock** recovery or OTA updater rejects it at
the signature check — that is expected.

## What's inside

- **Base:** `lineage-arm32_binder64-ab-gapps-14.0-20250716.img.xz` (SHA-256
  `fdfd9b59aed3941206ce6767b841e5fae3e5af580350c9d31fead300543f37c2`) — despite the "14.0"
  in its name it is **LineageOS 18.1 (Android 11) for Android TV**, a phh/TrebleDroid
  `a64_bgN` GSI with Google apps for TV, built 2025-07-16. Its fingerprint, security patch
  level and LineageOS version are unchanged.
- **Experience TV Home** (new): Liquid Glass home screen for the remote — rows for
  favourites, Experience apps, TV apps (banners) and other apps; search, notifications,
  inputs and settings in a glass top bar; hold OK or press MENU on an app to move, hide or
  favourite it (not yet run on a TV or TV emulator). By Android 11's priority rules applied
  to the app manifests in the image, it is the only default home after the TV setup and the
  setup wizards still run first; that has not been observed on a device.
- **Experience apps:** Settings, Files, Gallery, Notes, Clock, Calculator, Converter and
  Calendar, with D-pad focus, a TV launcher banner and a LEANBACK_LAUNCHER entry.
  **System updates** in the TV's own Settings (About) opens Experience Settings' updater.
- Framework resource overlay (shapes, icon mask) and the nine accent colours; the Experience
  boot animation rendered at 1920×1080; Experience notification and alarm sounds.
- **Removed:** the two stock launchers of the base (Google TV Launcher "NoGMS" build and
  the sample Leanback launcher), which would otherwise tie for the default home.
- **Kept:** Google TV setup, Google Play services and Play Store for TV, the Google
  Assistant (Katniss), Live TV, the Backdrop screensaver, the remote service, the
  Leanback keyboard, the TV Settings app and the LineageOS/phh settings.
- **Not on TV:** the phone launcher, Dialer, Messages, Contacts, Camera, Desktop and the
  Experience Setup Wizard.

## Signing — what is different from the phone GSI

The phone GSI's base is signed with the public AOSP test keys, so the Experience apps
there are platform-signed. **This TV base is signed with its builder's private platform
key**, which we do not have, so the Experience apps here are **not** platform-signed.
They are signed with an Experience TV app key (stated per build below) and installed as
system apps in the regular way:

- TV Home and Settings are **privileged** apps (`/system/priv-app`); their privileged
  permissions (overlay switching, dark mode, power saver, usage stats, secure settings)
  are allow-listed in `privapp-permissions-experience-tv.xml`, generated at build time
  from the APKs and this image's framework.
- Location, calendar and storage permissions are granted by default through
  `/system/etc/default-permissions`; non-SDK interfaces Settings needs are allowed through
  a hidden-API sysconfig entry.
- What only the platform key could give is **not available**: `DEVICE_POWER` (Settings
  falls back to `POWER_SAVER` for battery saver; the Battery page is hidden on TV). The
  build stops if any Experience app asks for another such permission or for the system
  user ID.
- If a build uses a key generated for that build (stated below), a later build signed with
  a different key replaces the apps on update; per the AOSP 11 sources Android keeps the
  data of a system app whose signature changes. That has not been tried on a device.

## Over-the-air updates

**Experience Settings › System updates** checks
`https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/experience-ui-11-tv.json`
(the TV manifest, separate from the phone one) and verifies a download's SHA-256 before
showing the flashing steps. The manifest is regenerated every time a TV build is published
and checked against the release asset right after the release is published. It always
reports "Not boot-tested".

## How this release is tested

Before a build is published, CI requires:

- **Static image verification** of the built `system.img` (`verification.json`): ext4
  (`e2fsck` clean, block deduplication re-applied and checked to leave every file's
  contents unchanged) and system-as-root layout; Android 11 / API 30,
  `ro.build.characteristics=tv`, armeabi-v7a ABI; the Experience build identity and TV OTA
  URL; all 9 apps in place and the stock launchers gone; overlays, permission and sysconfig
  files, boot animation and sounds; every Experience APK signed with the TV app key (not
  the platform key), without a system shared UID or a platform-only permission, with
  32-bit native libraries stored for direct loading; the privileged-permission allowlist
  against the image's own framework; and, from every app manifest in the image with
  Android 11's priority rules applied, that **Experience TV Home is the only top-priority
  home after setup** and that **System update resolves to the Experience updater**.
- **OTA, right after publishing:** the TV manifest is written, fetched from its public URL
  and checked against the release asset's size and SHA-256. The release itself is already
  public by then, so a failure here shows on the workflow run, not before publishing.
- Separately, the runtime-test workflow (`experience-ui-tv-runtime-test.yml`) installs the
  TV apps on the **stock Google Android TV emulator** (x86, API 30) as user apps — that is
  a test of the apps, not of this image, and publishing this release does not wait for it.
  Whether it has run, and its result, is stated with that workflow run, not here.

**Not covered:** booting this image on any hardware, and booting it in any emulator (an
arm32 GSI cannot run on the x86 TV emulator). How Android picks the default home and the
System update screen is derived from the manifests and the AOSP 11 rules, not observed on
a running device. Screen output has not been checked. Treble GSIs behave differently per
vendor implementation; keep a backup and your stock images.

## Known limitations

- 32-bit (arm32 binder64) A/B TV devices only; vendor Android 11 or older.
- Experience apps are not platform-signed (see Signing); `DEVICE_POWER` is unavailable.
- No system notification panel on this base; TV Home shows notifications in its own
  side sheet once notification access is on.
- Glass panels use translucency and highlights rather than live background blur (Android 11
  has no system blur API for apps).
- App UI strings are English-only for now.

## Credits & licensing

Built on **LineageOS 18.1**, **phhusson/TrebleDroid** and the unofficial Android TV GSI
build named above — all under their own licenses; Google apps in the base are the base
builder's inclusion. Experience UI's code and assets are **Apache-2.0**; Poppins is under
the SIL Open Font License. Not affiliated with or endorsed by Google, Samsung or the
LineageOS project. No device certification, fingerprint or security-patch spoofing is
performed.

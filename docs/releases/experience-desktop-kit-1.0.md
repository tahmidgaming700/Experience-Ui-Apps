# Experience UI Desktop Kit 1.0 (pre-release) - for your own gbOS86 build

An unofficial **Experience UI branding add-on** for a gbOS86 system you have built yourself.
[gbOS86](https://github.com/linuxkid473/gbos-x86) is a third-party project that boots Google's
Googlebook OS (Android 17, SDK 37 desktop build) on ordinary x86 laptops; you build its image
yourself with its own build script. The Desktop Kit is three things:

- an ordinary **app**, Experience UI Desktop Kit (`ExperienceDesktopKit-1.0.apk`), that sets an
  Experience wallpaper, a Material You accent colour and the device name, and can put them back;
- **`experience-desktop-kit-apply.sh`**, a script that copies the app onto a gbOS86 image you
  built, so gbOS86 installs it at first boot;
- **`experience-desktop-kit-private-build.yml`**, a GitHub Actions template for building gbOS86
  with the Desktop Kit in **your own private** repository.

> **Read this first**
> - **Not tested on a device.** The app was built and unit-tested on a computer only; the script
>   was tested against small mock disk images; the template has never been run. None of it has
>   been tried on a laptop running gbOS86.
> - **Googlebook OS and gbOS86 are not ours.** Googlebook OS is Google's proprietary software and
>   Google's terms apply to it and to every image you build. gbOS86 has no licence file, so this
>   repository does not redistribute, copy or fork any of it: it is referenced only by URL and the
>   pinned commit. Nothing here is made by, or affiliated with, Google or the gbOS86 authors.
> - **Keep your self-built images private.** They contain Google's OS. Do not share them, and keep
>   any repository or release that holds them private. This repository never builds, holds or
>   publishes an image.
> - **The repository is public**: anyone can see and download this pre-release.

| File | What it is |
|---|---|
| `ExperienceDesktopKit-1.0.apk` | The app (package `com.experience.desktopkit`, versionName 1.0, versionCode 1, minSdk 30, targetSdk 35). |
| `experience-desktop-kit-apply.sh` | `tools/desktop-kit/apply.sh`: adds the APK to a gbOS86 image you built. |
| `experience-desktop-kit-private-build.yml` | `tools/desktop-kit/private-build.yml`: workflow template for your own private repository. |
| `SHA256SUMS` | Checksums of the three files above. |

## What it changes

Only user settings, the same ones the system's own Settings and Wallpaper & style pages change:

- **Wallpaper**: a calm Experience gradient with the Experience mark, drawn on the device at its
  screen size (home and lock screen). No Google or Chrome artwork is used.
- **Accent colour**: one of six Experience preset colours (Indigo, Azure, Teal, Violet, Rose,
  Coral) written to `Settings.Secure theme_customization_overlay_packages`, as the Wallpaper &
  style picker does. The JSON is merged: other keys are kept, and the previous value is saved for
  Reset.
- **Device name**: `Settings.Global device_name`, the name Settings shows under About. It is a
  display name only.

## What it never changes

- **No system properties**: nothing under `ro.*`, no `setprop`, no `resetprop`.
- **No identity changes**: the model, `ro.product.*`, build fingerprint, serial number, verified
  boot state, Play Integrity and attestation are left alone. Never use gbOS86's `./build.sh --auto`,
  `DEVICE_MODEL` or `DEVICE_SERIAL` for branding: they rewrite `ro.product.*` and `ro.serialno`.
  The Desktop Kit needs none of them.
- **No gbOS86 files**: neither the app nor the script edits a gbOS86 file, in your checkout or on
  the image (that would break gbOS86's delta updates and its modified-system check). The script
  only adds one file, `gbos/apps/ExperienceDesktopKit.apk`, to the image's FAT volume.
- **No boot menu or boot animation**: gbOS86's boot menu is compiled into its kernel, and the boot
  animation of this Google build is unverified, so both stay as they are.
- **No network**: the app has no INTERNET permission. It asks only for `SET_WALLPAPER` and
  `WRITE_SECURE_SETTINGS` (the second only after you grant it), plus the app's own private
  receiver permission that the AndroidX library adds.

## Requirements

- A gbOS86 build you made yourself from the pinned commit
  [`68f7b82`](https://github.com/linuxkid473/gbos-x86/tree/68f7b82084bf70b62e0d9629dcb76f712c6434ec)
  (`68f7b82084bf70b62e0d9629dcb76f712c6434ec`), built with a mode named on the command line:
  `./build.sh --standard` (gives `dist/gbOS86-YYYYMMDD.img`) or `./build.sh --looper` (gives
  `dist/gbOS86-looper-YYYYMMDD.img`). Do not run `./build.sh` without a mode and accept its default:
  menu options 1 and 2 ("Auto-tailored") are the same as `--auto` and write `DEVICE_MODEL` into
  the image. A dualboot install (menu options 2 and 5, or `--dualboot`) makes no image file, so the
  script cannot be used with it; sideload the app instead (path (a) below).
- A laptop gbOS86 supports: an Intel CPU of the Haswell generation or newer **with AVX2**, or AMD
  Zen (**experimental** in gbOS86); **Secure Boot off**.
- For the script: Linux with bash, `sfdisk` (util-linux), mtools and coreutils. No root.
- For the accent and device name: `adb` on a computer, or root through gbOS86's KernelSU (see
  [The permission grant](#the-permission-grant)).

## Install

Check the download first: `sha256sum -c --ignore-missing SHA256SUMS` (coreutils 8.25 or newer). It
checks only the files you downloaded and should print `OK` for each of them; `SHA256SUMS` also
lists the release's other files.

### (a) Sideload on a running gbOS86 system

`adb install ExperienceDesktopKit-1.0.apk` (USB or wireless debugging on), or copy the APK over
and open it in the Files app (allow "install unknown apps" for Files when asked).

### (b) Add it to your image with `experience-desktop-kit-apply.sh`

This needs an image from `./build.sh --standard` (`dist/gbOS86-YYYYMMDD.img`, as below) or
`./build.sh --looper` (`dist/gbOS86-looper-YYYYMMDD.img`). Do not run `./build.sh` without a mode
and accept its default: menu options 1 and 2 ("Auto-tailored") are `--auto` and write
`DEVICE_MODEL`. A dualboot install (menu options 2 and 5) makes no image: use (a) instead.

After gbOS86's build has finished, look first with `--dry-run`, then run it for real:

```sh
bash experience-desktop-kit-apply.sh --image ~/gbos-x86/dist/gbOS86-YYYYMMDD.img \
    --apk ExperienceDesktopKit-1.0.apk --checkout ~/gbos-x86 --dry-run
bash experience-desktop-kit-apply.sh --image ~/gbos-x86/dist/gbOS86-YYYYMMDD.img \
    --apk ExperienceDesktopKit-1.0.apk --checkout ~/gbos-x86
```

The script reads the image's GPT and finds the FAT partition gbOS86 made: on the standard image
(gbOS86's `tools/make_gbos86_image.sh`) a 6144 MiB FAT partition labelled `GBOS` next to a
256 MiB EFI partition, on the looper image a FAT volume labelled `GBOSSYS` next to a 512 MiB EFI
partition. It refuses an image without exactly one such volume holding `::/gbos/super.img`. It
copies the APK to `::/gbos/apps/ExperienceDesktopKit.apk` with mtools, reads it back, compares the
SHA-256 and updates the image's `.sha256` file if there is one. It never mounts anything and never
needs root. With `--checkout` it also checks that your gbOS86 checkout is at the pinned commit.

At first boot (`sys.boot_completed`) gbOS86's hook installs every `gbos/apps/*.apk` with
`pm install -r` as an ordinary user app (again whenever the file's SHA-256 changes), so
Experience UI Desktop Kit appears in the app list. Once installed it lives in `/data` and stays
installed across gbOS86 updates; a gbOS86 update may delete the APK file from `gbos/apps/` (its
updater removes unlisted files there), which does not uninstall the app. Run the script again on
a new image if you want the file there.

### (c) Build in your own private repository

Copy `experience-desktop-kit-private-build.yml` into **your own private** repository as
`.github/workflows/gbos86-experience.yml` and run it from the Actions tab. It refuses to run in a
public repository, builds gbOS86 at the pinned commit with gbOS86's own unchanged build, adds the
Desktop Kit with the script and attaches the compressed image to a release of that private
repository. It uses your private-repository Actions minutes (several hours a run) and has never
been run. It never runs in this public repository: this repository's own workflow only builds the
app.

## The permission grant

The wallpaper needs nothing. The accent colour and device name need `WRITE_SECURE_SETTINGS`,
which Android never gives an app on its own. Grant it once, from a computer:

```sh
adb shell pm grant com.experience.desktopkit android.permission.WRITE_SECURE_SETTINGS
```

or, with gbOS86's KernelSU, allow root for Experience UI Desktop Kit in the KernelSU manager and
press **Grant with root (KernelSU)** in the app. The app runs exactly one root command, that same
`pm grant`; you can revoke root afterwards.

## Reset and uninstall

- **Reset** in the app puts back the accent setting and device name saved before the Desktop Kit
  changed them, and replaces its wallpaper with the system default (the previous wallpaper cannot
  be saved first). By hand:
  `adb shell settings delete global device_name` and
  `adb shell settings delete secure theme_customization_overlay_packages` (back to the defaults),
  then choose another wallpaper.
- **Uninstall**: reset first (uninstalling does not undo the settings), then uninstall it in
  Settings, Apps, or with `adb uninstall com.experience.desktopkit`. If you added it with the
  script, also delete `gbos/apps/ExperienceDesktopKit.apk` from the gbOS86 volume; otherwise gbOS86
  installs it again after a data reset, a fresh install, or when a different APK is put there (it
  skips an unchanged file it has installed before, even after you uninstall the app).

## Honesty notes

- Not tested on a device: not the app on gbOS86, not the script on a real image, not the template.
- gbOS86 builds KernelSU into its kernel and, per its README, runs SELinux permissive: the system
  is less isolated than a stock device. Grant root only to apps you trust.
- This release contains no Google or gbOS86 file and no disk image. The workflow that builds it
  (`.github/workflows/experience-desktop-kit.yml`) never runs gbOS86's build, never downloads
  anything from Google and never uploads an image.

## Signing and later versions

Android installs a new version of an app only over one signed with the same key.

- With the repository secrets `EXPERIENCE_DESKTOPKIT_KEYSTORE_B64`,
  `EXPERIENCE_DESKTOPKIT_KEYSTORE_PASSWORD`, `EXPERIENCE_DESKTOPKIT_KEY_ALIAS` (and optionally
  `EXPERIENCE_DESKTOPKIT_KEY_PASSWORD`), the APK is signed with a stable key and later versions
  install over it.
- Without them, the release workflow signs with a **one-off key**, and only when it is run with
  `allow_one_off_key`; otherwise a publish without the secrets fails. A later version will then be
  signed with another key: **reset, then uninstall this version before installing a later one**.
- "Signing of this build", below these notes, says which key signed it and prints the
  certificate's SHA-256. Setting only some of the three secrets always fails, and a re-publish of
  this tag must be signed with the same certificate as the APK already released. No keystore is
  ever stored in this public repository or attached to a release.

# Experience UI Desktop Kit 1.0 for gbOS86

Experience UI branding for **your own** gbOS86 build. Not tested on a device.

[gbOS86](https://github.com/linuxkid473/gbos-x86) is a third-party project that boots Google's
Googlebook OS (Android 17, SDK 37 desktop build) on ordinary x86 laptops; you build the image
yourself with its `build.sh`. The Desktop Kit is an ordinary app, `com.experience.desktopkit`
(`ExperienceDesktopKit-1.0.apk` from release
[`experience-desktop-kit-1.0`](https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/tag/experience-desktop-kit-1.0)),
that sets three user-visible things and can put them back:

- the **device name** Settings shows under About (`Settings.Global device_name`); it does not rename
  the Bluetooth adapter or the hotspot;
- an Experience **wallpaper** with the Experience mark;
- the Material You **accent colour** (`Settings.Secure theme_customization_overlay_packages`).

What it is **not**:

- not a gbOS86 build, fork or patch: this repository holds no gbOS86 or Google file. gbOS86 has no
  licence file, so it is referenced only by URL and the pinned commit
  [`68f7b82084bf70b62e0d9629dcb76f712c6434ec`](https://github.com/linuxkid473/gbos-x86/tree/68f7b82084bf70b62e0d9629dcb76f712c6434ec);
- no identity change: it never touches `ro.*` properties, the build fingerprint, serial number,
  verified boot, Play Integrity or attestation;
- no boot menu or boot animation: gbOS86's boot menu is compiled into its kernel, and the boot
  animation of this Google build is unverified, so both stay as they are;
- not a way to get Google's OS: no image is published here, and our CI never builds one.

## Requirements

- A gbOS86 build you made yourself from the pinned commit, on a laptop gbOS86 supports: Intel
  Haswell or newer **with AVX2** (AMD Zen is experimental in gbOS86), **Secure Boot off**.
- For `apply.sh`: Linux with bash, `sfdisk` (util-linux), mtools and coreutils. No root.
- For the permission grant: `adb` on a computer, or root through gbOS86's KernelSU.

## Install: three ways

### (a) Sideload on a running gbOS86 system

Download `ExperienceDesktopKit-1.0.apk` and `SHA256SUMS`, check it with
`sha256sum -c --ignore-missing SHA256SUMS` (`SHA256SUMS` also lists the release's other files), then
either `adb install ExperienceDesktopKit-1.0.apk` (USB or wireless debugging on), or copy the APK
over and open it in the Files app (allow "install unknown apps" for Files when asked).

### (b) Add it to a self-built image with `apply.sh`

After gbOS86's `./build.sh --standard` (or `--looper`) has finished, run `apply.sh`: in a clone of
this repository it is `tools/desktop-kit/apply.sh`; from the release it is the asset
`experience-desktop-kit-apply.sh` (check it with `sha256sum -c --ignore-missing SHA256SUMS` like the
APK, then run it with `bash experience-desktop-kit-apply.sh ...`).

```sh
tools/desktop-kit/apply.sh --image ~/gbos-x86/dist/gbOS86-YYYYMMDD.img \
    --apk ~/Downloads/ExperienceDesktopKit-1.0.apk --checkout ~/gbos-x86 --dry-run   # look first
tools/desktop-kit/apply.sh --image ~/gbos-x86/dist/gbOS86-YYYYMMDD.img \
    --apk ~/Downloads/ExperienceDesktopKit-1.0.apk --checkout ~/gbos-x86
```

It checks the APK (zip with an `AndroidManifest.xml`; `--apk-sha256 HEX` and/or a `SHA256SUMS` next
to it), checks with `--checkout` that gbOS86 is at the pinned commit and still does what the script
relies on, finds the FAT partition labelled `GBOS` (standard image) or `GBOSSYS` (looper image) by
reading the GPT (refusing if there is none or more than one, or if it lacks `::/gbos/super.img`,
`::/gbos/hook.sh` or `::/gbos/apps_install.sh`), refuses an image that no longer matches its
`IMG.sha256` (rebuild it, or delete the stale `.sha256` if you know why it differs), copies the APK to
`::/gbos/apps/ExperienceDesktopKit.apk` with mtools, reads it back and compares the SHA-256, and then
rewrites `IMG.sha256` if the image has one. It never changes a gbOS86 file in your
checkout (that would break gbOS86's delta updates and its modified-system check), never mounts
anything and never needs root. On Linux gbOS86 assembles the image in docker, so the `.img` may
belong to root: `sudo chown "$(id -u):$(id -g)" dist/gbOS86-*.img` first (do not run `apply.sh` as root).

Then flash and boot the image as gbOS86 says. At first boot gbOS86's hook installs every
`gbos/apps/*.apk` with `pm install -r` as an ordinary user app, so the Desktop Kit appears in the app
list. Once installed it lives in `/data` and survives gbOS86 updates; the update itself may delete
the APK file from `gbos/apps/`, which does not matter.

Facts used (gbOS86 at the pinned commit): `tools/make_gbos86_image.sh` makes a GPT image with a
256 MiB EFI partition and a 6144 MiB FAT partition labelled `GBOS` (looper: 512 MiB EFI, FAT label
`GBOSSYS`) and writes `NAME.img.sha256`; the gbOS86 files sit under `/gbos/` on that volume;
`usb/hook.sh` and `usb/apps_install.sh` (on the volume as `gbos/hook.sh` and `gbos/apps_install.sh`)
install `gbos/apps/*.apk` at `sys.boot_completed`, and do nothing without `apps_install.sh`.

### (c) Build in your own private repository (workflow template)

[`private-build.yml`](private-build.yml) is a GitHub Actions template. Copy it into **your own
private** repository as `.github/workflows/gbos86-experience.yml` and run it from the Actions tab.
It clones gbOS86 at the pinned commit, runs `./build.sh --standard -y` unchanged, downloads and
checks the Desktop Kit and the release's `experience-desktop-kit-apply.sh` against the release's
`SHA256SUMS` (with another `kit_ref` it takes `tools/desktop-kit/apply.sh` at that ref, checked only
against `apply_sh_sha256`), runs `apply.sh --checkout`, compresses the image with zstd (split into
1900 MiB parts above 2 GiB) and attaches it to a release of that private repository. It refuses to
run in a public repository, uses your private-repository Actions minutes (several hours a run),
and is not tested. It lives outside `.github/workflows` here, so it never runs in this public
repository.

## The permission grant

Setting the wallpaper needs nothing. The device name and the accent colour need
`WRITE_SECURE_SETTINGS`, which Android never gives an app on its own. Grant it once:

```sh
adb shell pm grant com.experience.desktopkit android.permission.WRITE_SECURE_SETTINGS
```

or, if you use gbOS86's KernelSU, allow root for the app in the KernelSU manager and let the app
run the same `pm grant`. Root is not needed for anything else; you can revoke it afterwards.

## Reset and uninstall

- **Reset** in the app puts back the device name and accent it saved before applying, and the
  wallpaper. By hand: `adb shell settings delete global device_name` and
  `adb shell settings delete secure theme_customization_overlay_packages` (back to Google's defaults),
  then choose another wallpaper.
- **Uninstall**: reset first (uninstalling does not undo the settings), then remove it in Settings →
  Apps or with `adb uninstall com.experience.desktopkit`. If you added it with `apply.sh`, also
  delete `gbos/apps/ExperienceDesktopKit.apk` from the gbOS86 volume (`GBOS` or `GBOSSYS` on the
  stick, and `GBOSSYS` on the internal disk if you installed gbOS86 there, since its installer copies
  `gbos/apps/` too). Otherwise gbOS86 installs it again after a data reset or a fresh install, or
  when a different APK is put there; an unchanged file is skipped, even after you uninstall the app.

## Warnings

- **Google's terms** apply to Googlebook OS and to every image you build. Keep images, and any
  repository or release that holds them, **private**; do not share them.
- **Never** use gbOS86's `./build.sh --auto`, `DEVICE_MODEL` or `DEVICE_SERIAL` for branding: they
  rewrite `ro.product.*` and `ro.serialno`. The Desktop Kit needs none of them.
- gbOS86 builds **KernelSU** into its kernel; root is granted per app in its manager. Grant it only to
  apps you trust.
- **Secure Boot must be off** to boot gbOS86. gbOS86's README says SELinux stays **permissive** on its
  builds: the system is less isolated than a stock device.
- Not tested on a device: not the app on gbOS86, not `apply.sh` on a real image, not the template.

## Checking the pin after upstream changes

`apply.sh --checkout` refuses a gbOS86 checkout at any commit other than the pin. When gbOS86 moves
on, see what changed in the files the kit relies on, then dry-run the contract checks:

```sh
git -C ~/gbos-x86 fetch origin
git -C ~/gbos-x86 log --oneline 68f7b82084bf70b62e0d9629dcb76f712c6434ec..origin/HEAD -- \
    tools/make_gbos86_image.sh usb/hook.sh usb/apps_install.sh usb/sysupdate.sh usb/stage0_init.sh
tools/desktop-kit/apply.sh --image IMG --apk APK --checkout ~/gbos-x86 --allow-other-commit --dry-run
```

`--allow-other-commit` only turns the commit check into a warning; the contract checks still have
to pass. If they fail, or the log shows changes to how `gbos/apps` is installed, stay on the pin.
The tests (`python3 -m unittest discover -s tests/desktop -v`) build small mock images and need no
gbOS86 file; `GBOS86_CHECKOUT=~/gbos-x86` adds a dry run against a real checkout at the pin.

# Experience UI 2.0 — Android 12L GSI on Pixel Experience 12.1 (ARM64, A/B)

Experience UI 2.0 moves the One UI × Liquid Glass system from LineageOS 18.1 (Android 11) to
**Android 12L**, on **ponces' Pixel Experience 12.1 GSI**: stock Pixel system UI with the
Experience launcher, Settings, Setup Wizard and the other Experience apps on top, delivered as
a **generic system image (GSI)** for Project Treble devices.

> **Read this first**
> - **Your data is kept.** The installers write only the system partition and never wipe or
>   format anything. Upgrading from Experience UI 1.x keeps your apps and data, but it is a
>   *dirty upgrade* from Android 11 (LineageOS 18.1 base) to Android 12 (Pixel Experience 12.1
>   base) that **has not been tested** and is done at your own risk: **back up first** and
>   **do not wipe** (see [Upgrading from 1.x](#upgrading-from-experience-ui-1x-keeps-data)).
> - **Root: phh-su is built in** (as in the 1.x `bgS` builds). Magisk is not included and not
>   needed.
> - **Security patch level: 2022-11-05.** That is the last Pixel Experience 12.1 GSI build
>   (v416, 2022-11-17). Android 12L and this base are **end of life upstream**: 2.0 does not
>   contain any Android security patch newer than November 2022 — older than the patch level
>   of many phones' stock firmware. Experience UI does not change the patch level or the build
>   fingerprint.
> - **The Pixel Experience base reports a Pixel identity to some Google apps** (see
>   [Device identity](#device-identity)). Experience UI does not add, remove or change this.
> - **USB debugging is on and needs no authorization** (a `userdebug` build, see
>   [Security](#security-userdebug-and-usb-debugging)). Turn it off if others can reach the phone.
> - **Not boot-tested.** No device or emulator has booted this image yet. Keep your stock images.

## What's new in 2.0

- **Android 12L base** (Pixel Experience 12.1, phh TrebleDroid), with the Android 12 privacy
  dashboard, microphone/camera indicators and toggles, approximate location, and Material You.
- **Material You colours.** On Android 12 the system accent comes from your wallpaper
  (Settings › Wallpaper & style). Experience UI's own shapes and radii still apply.
- **Pixel system UI** under the Experience apps: the Experience launcher is the home app, the
  Pixel Launcher provides recents (Overview) as LineageOS's did in 1.x.
- Same 15 Experience apps as 1.0.3, built as version 2.0.0.
- **phh-su built in** (phh's Superuser, exactly as phh's own Android 12L build ships it), so
  Settings › System updates can install updates through TWRP as on 1.x. No Magisk.
- **Upgrades from 1.x keep your data**: the installers never wipe (untested; back up first).

## Which file do I want?

| File | What it is | How you use it |
|---|---|---|
| `ExperienceUI-2.0-arm64_bgS.img.xz` | The system image (xz-compressed) | **The normal way in on dynamic-partition devices.** `xz -d`, then `fastboot flash system …` from fastbootd on an unlocked device. |
| `ExperienceUI-2.0-arm64_bgS.zip` | The same image in a TWRP / recovery installer, signed with the public AOSP test key | For TWRP and other recoveries that install system zips (A-only / non-dynamic devices whose system partition can hold the image, about 3.5 GB), by hand or from Settings › System updates. Before writing it checks the partition size and the image's SHA-256, and it verifies the partition afterwards; a smaller partition is refused with nothing written. It never wipes data. |
| `SHA256SUMS`, `*.sha256` | Checksums | Verify your download before flashing. |
| `repack-manifest.json`, `verification.json` | Build provenance and the image checks this build passed | Audit what went into the image. |

`arm64_bgS` follows phh's naming: **b** = A/B (system-as-root), **g** = Google apps
(Pixel Experience always includes them), **S** = superuser (phh-su) in the image, as in the 1.x
`bgS` builds. The file names never change between builds, so download links stay valid.
**Huawei Y9 2019 (JKM-LX2)**: use the separate `experience-ui-2.0-jkm-lx2` release, fitted to
that phone.

## Installing (unlocked bootloader required)

**Back up first** (your files and app data from Android; in TWRP, System, plus Data if your
TWRP can decrypt it). None of the installers wipes anything.

**With TWRP** (devices whose `system` partition is a real block device that can hold the image):
Install › `ExperienceUI-2.0-arm64_bgS.zip` (from a microSD card or USB-OTG if your TWRP cannot
read the encrypted internal storage), then Reboot System. Do not wipe anything.

**With fastboot** (dynamic-partition devices):

```bash
sha256sum -c SHA256SUMS                      # verify the download
xz -d ExperienceUI-2.0-arm64_bgS.img.xz
adb reboot fastboot                          # fastbootd
fastboot flash system ExperienceUI-2.0-arm64_bgS.img
fastboot reboot                              # data is kept

# Only when switching from a different ROM (not from Experience UI 1.x): fastboot -w before the
# reboot. It ERASES all user data.

# If it doesn't boot, disable verified boot with your device's stock vbmeta:
fastboot --disable-verity --disable-verification flash vbmeta vbmeta.img
```

### Upgrading from Experience UI 1.x (keeps data)

Experience UI 1.x is Android 11 on LineageOS 18.1; 2.0 is Android 12 on Pixel Experience 12.1.
Flashing 2.0 over 1.x without wiping is a **dirty upgrade** to a newer Android version on a
different base. Android is designed to migrate app data from an older version on first boot,
and the installers do not touch data, but **this upgrade has not been tested on any device**:
it may not boot, or some apps may misbehave, and you do it at your own risk.

1. **Back up**: your files and app data from Android (to a microSD card or a computer; Google
   backup or each app's own export for app data). In TWRP, back up System, and Data too if your
   TWRP offers it: many TWRP builds cannot decrypt Android's encrypted data and do not offer it
   (the JKM-LX2 TWRP is one of them).
2. **If you added Magisk to 1.x** (the 1.0.2 root beta), **remove it first**: flash
   `Magisk-uninstall.zip` in TWRP, or your stock boot image. 2.0 has phh-su built in, and
   Android 11 Magisk modules can stop Android 12 from booting.
3. Install 2.0: from **Settings › System updates** (when 2.0 is offered on the beta channel,
   choose *Install method: TWRP*; Settings uses phh-su to hand the zip to TWRP), or by hand in
   TWRP (Install › the zip), or with fastboot as above **without** `-w`. The Settings path
   needs Experience UI **1.0.3** (the Settings app that shipped with 1.0.2 has no TWRP install
   method), a microSD card with room for the zip (about 1.6 GB) when your TWRP cannot read the
   encrypted internal storage, and phh's **Superuser** app: 1.x has phh's su but not its
   Superuser app, so install *Phh's SuperUser* (`me.phh.superuser`) from F-Droid or
   IzzyOnDroid and open it once.
4. Reboot. **Do not wipe** and do not run `fastboot -w`, even though the 1.x Settings app's
   steps say to wipe when "coming from another ROM or a different base build": that does not
   apply to 1.x → 2.0. The first boot of Android 12 takes longer than usual.
5. **If the phone does not boot** after the upgrade: restore your TWRP backup of System **and
   Data** if your TWRP could make one. Restoring System alone is unlikely to bring 1.x back,
   because Android 12 may already have upgraded the data. Otherwise, **as a last resort**,
   Format Data (this erases everything; restore your files from your backup afterwards).

**Android-version rule:** a GSI must be **at least** the Android version of the device's vendor.
2.0 is Android 12L: it is meant for devices whose vendor is Android 12 or older and that
phh's TrebleDroid supports (including Huawei Kirin devices). It does not boot on Android 13+
vendors.

## Root

ponces' Pixel Experience GSI has no su, so Experience UI 2.0 adds **phh-su**, exactly as phh's
own Android 12L build of the same base (TrebleDroid v416, `treble_arm64_bvS`) ships it:
`/system/bin/phh-su` (the su daemon and client), `/system/xbin/su`, `/system/etc/init/su.rc`
(starts the daemon) and the **Superuser** app (`me.phh.superuser`), which asks you to allow
each app that requests root. Every file is pinned by SHA-256 and copied with phh's own modes,
owners and SELinux labels (`scripts/gsi/add-phh-su.py`, `scripts/gsi/phh-su/README.md`); the
SELinux policy for it is already part of the base. The image reports
`ro.experience.su=phh`. This is the same root as the 1.x `bgS` builds, with the Superuser app
built in, so **Settings › System updates › Install method: TWRP** is meant to work on 2.0 too
(not yet tried on a device).

**Magisk is not included and not needed.** Nothing in 2.0 touches the boot, recovery or ramdisk
partitions, so a Magisk you added to 1.x would stay: remove it before upgrading (see
[Upgrading from 1.x](#upgrading-from-experience-ui-1x-keeps-data)). phh-su has not been
exercised on a device with this image yet (the build only checks the files statically).

It is also a `userdebug` build, so `adb root` works: see
[Security](#security-userdebug-and-usb-debugging).

## Device identity

Pixel Experience's framework contains **PixelPropsUtils**, and Experience UI 2.0 ships it
unchanged. At runtime it reports a different device to some Google apps (Google Play services,
the Play Store, Google Photos, the Google app, Chrome and others): a Pixel 6 Pro, Pixel 5 or Pixel XL
with those phones' Android 13 / 10 release-keys fingerprints instead of this build's own. It
also blocks hardware key attestation for Play services' DroidGuard (the usual SafetyNet / Play
Integrity workaround on custom ROMs). So the identity Google sees is not the build fingerprint
in `build.prop` that the image checks confirm unchanged. Experience UI does not add, remove or
change this; the image verification records what the base contains
(`verification.json`, `info.base_identity_hooks`), and the release notes below list the
identities found.

## Security: userdebug and USB debugging

The base is a `userdebug` build with `ro.debuggable=1`, `ro.adb.secure=0` and USB debugging on
by default (`persist.sys.usb.config=adb`), as phh's GSIs are. **Anyone with a USB cable can open
an adb shell without unlocking the phone or confirming a prompt, and `adb root` works.**
Experience UI 2.0 does not change these. If other people can reach your phone, turn off
**USB debugging** in Developer options.

## Over-the-air updates

**Settings › System updates** on 2.0 checks
`https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/experience-ui-12-gsi.json`.
1.x devices read `experience-ui-11-gsi.json`, whose stable channel stays on 1.x. A 2.0 publish
can additionally offer 2.0 on that file's **beta** channel (off by default): the manifest stays
an Android 11 / API 30 manifest so 1.x devices accept it, and the beta entry describes the
Android 12 build (`"android_version": "12"`, `"sdk": 32`) with its image and TWRP zip
(`recovery_zip`). The generic image is about 3.5 GB and many phones' system partitions are
smaller: the installer refuses those and writes nothing. 1.x devices see the offer in their 1.x
Settings app, which shows no major-upgrade notice and still lists its general "different base
build, wipe data: fastboot -w" step, so the offer's changelog starts with **"Do not wipe data
or run fastboot -w"** and repeats the backup and Magisk points and the base's identity and
USB-debugging disclosures. A later 1.x GSI publish rewrites the file and withdraws the offer;
the 2.0 workflow refuses to write it while a 1.x GSI run is queued or running.

Experience Settings can tell the builds apart by `ro.experience.base` (`pe12` on 2.0; the
human-readable base description is in `ro.experience.base.label`).

## What's inside

- **Base:** ponces' unofficial **Pixel Experience 12.1** GSI v416 "slim",
  `PixelExperience_arm64-ab-slim-12.1-20221117-UNOFFICIAL.img.xz` (SHA-256
  `4029b9bec3d8b93fb3271ea124f586811b341c79d46f6406f725a8d39426d126`): Android 12L (API 32),
  built on phh's TrebleDroid, `userdebug`, signed with the public AOSP test keys (the same
  platform key the Experience apps are signed with; the build checks this). Its build
  fingerprint, security patch level and Pixel Experience version are unchanged (the identity
  it reports to Google apps at runtime is described under [Device identity](#device-identity)).
- **15 Experience apps** (Kotlin + Jetpack Compose, platform-signed): Launcher, Settings,
  Setup Wizard, Dialer, Messages, Contacts, Notes, Clock, Calendar, Calculator, Files, Gallery,
  Camera, Converter, Desktop.
- **Privileged permissions:** as shipped, Pixel Experience does not enforce the
  privileged-permission allowlist (`/system/system_ext/etc/build.prop` sets
  `ro.control_privapp_permissions=disable` and phh's boot script resets it to `log`), but a
  vendor or phh setting can turn enforcement on, and then a gap stops Android from booting.
  Android 12 also changed the platform's permissions, so the allowlist is generated during the
  build from this base's own `framework-res.apk` and the APKs being installed, and checked again
  by the image verification.
- **Overlays:** static overlays for framework, SystemUI and Settings (corner radii, icon shape,
  default dialer, headline font, boot wallpaper). Resources Android 12's SystemUI no longer has
  (the old brightness-slider and QS-tile sizes) are skipped by the platform. The nine 1.x accent
  colour overlays are **not** shipped: Android 12's SystemUI (ThemeOverlayController) turns off
  any accent overlay it did not choose at every boot and wallpaper change, so they would fight
  Material You and lose; the fixed Experience accent is likewise left out of the framework
  overlay so wallpaper colours work. The Launcher3 overlay is not shipped because Pixel
  Experience has no Launcher3 (its recents provider is the Pixel Launcher).
- Boot animation (`/product/media`), wallpapers and the Experience ringtone, notification and
  alarm sounds.

### Replaced and kept apps

The policy is the 1.x GApps one: Experience replaces the setup wizard and the local tools; Google
apps tied to your account or the phone stack stay.

- **Replaced:** Pixel Setup Wizard and Google's setup wizard (→ Experience Setup Wizard, which
  offers Google sign-in), Google Calendar (→ Experience Calendar), Google Clock (→ Experience
  Clock), Google Calculator (→ Experience Calculator), Camera2 (→ Experience Camera), Files by
  Google (→ Experience Files; the system file picker stays).
- **Kept:** Google Contacts, Phone and Messages (Messages remains the SMS app for MMS/RCS),
  **Google Photos** (cloud backup that Experience Gallery, a local gallery, does not provide),
  Play Store and Play services, Chrome/WebView, Gboard, and the Pixel Launcher for recents.
- **Google Calendar sync:** with Google Calendar removed, your Google account's calendars only
  sync to the phone (and appear in Experience Calendar) after you install **Google Calendar**
  from the Play Store. Any removed Google app can be reinstalled from the Play Store.

## How this release is tested

What runs in CI and was also run locally on the base image (2026-12-08):

- **Image verification** (`verification.json`, 90 checks locally): ext4 and system-as-root
  layout, Android 12 / API 32, the base's security patch level and fingerprint unchanged, the
  Experience 2.0 identity (`ro.experience.base=pe12`, `ro.experience.su=phh`), all 15 apps,
  replaced apps removed and the kept Google apps present, the Pixel Launcher for recents,
  overlays (and no accent overlays), permissions files, media, **phh-su** (every file's
  content, mode, owner and SELinux label as pinned, and `su.rc` starting the daemon) and the
  **privileged-permission allowlist** of every privileged app against the image's own
  framework. `e2fsck -fn` is clean.
- **Recovery zip:** the installer inside is checked to carry this image's size and SHA-256, to
  check the partition size and the image before its single write, to stream that write to
  the system partition, and to contain no wipe or format command and no "format data
  required" text; the `system.img` inside the zip is compared with the image.
- **OTA:** the published manifest is fetched from the public URL and checked against the
  release asset's size and SHA-256.

**Not covered:** booting the image (device or emulator), the dirty upgrade from 1.x that keeps
data, phh-su granting root on a device, the Experience apps' behaviour on
Android 12 (they still target API 30), Google sign-in in the Setup Wizard on this base, and
Material You with the Experience apps. Settings › System updates shows "Not boot-tested" until
a hardware boot has been recorded.

## Known limitations

- **Security patch level 2022-11-05**, end of life upstream (see above).
- **Upgrading from 1.x keeps data, untested**: back up your files and app data first; if it
  does not boot, restore a TWRP backup of System and Data if you have one, or, as a last resort,
  format data (erases everything).
- **phh-su's Superuser app is old** (targets an old Android version), so Android 12 may show a
  "built for an older version of Android" notice the first time it asks for permission.
- **USB debugging on without authorization, `adb root` works** (`userdebug`; see above).
- **The base reports a Pixel identity to some Google apps** (PixelPropsUtils; see above).
- **Window blur** (dialogs, sheets, the drawer over the wallpaper) needs the device to declare
  `ro.surface_flinger.supports_background_blur=1`; 2.0 does not set it, so most devices show the
  drawn glass instead. The in-app backdrop blur works everywhere on Android 12.
- **Experience Settings' accent picker** has no Experience accents on 2.0; use
  Settings › Wallpaper & style (Material You).
- **Experience Messages: SMS only, no MMS** (Google Messages stays for MMS).
- **Launcher:** no home-screen widgets yet. App UI strings are English-only.

## Credits & licensing

Built on **Pixel Experience** (the Pixel Experience project), **ponces' treble_build_pe** GSI
builds, **phhusson's TrebleDroid** and **AOSP**. Their sources, including those of the GPL
components in the image (for example e2fsprogs), are published by those
projects: [ponces/treble_build_pe](https://github.com/ponces/treble_build_pe),
[PixelExperience](https://github.com/PixelExperience), [TrebleDroid](https://github.com/TrebleDroid)
and [AOSP](https://source.android.com/). The base image also contains **Google's proprietary
apps** (Play services, Play Store and the other Google apps listed above). They are not covered
by Apache-2.0 or any open-source licence; Experience UI redistributes them as they are included
in the upstream Pixel Experience image, **without a licence from Google**. Experience UI's code
and assets are **Apache-2.0**; Poppins is under the SIL Open Font License. Not affiliated with or
endorsed by Google, Samsung, the Pixel Experience project, ponces or phhusson. Experience UI
itself performs no device certification, fingerprint or security-patch spoofing; the Pixel
Experience base's own identity changes are described under [Device identity](#device-identity).

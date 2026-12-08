# Experience UI 2.0 — Android 12L GSI on Pixel Experience 12.1 (ARM64, A/B)

Experience UI 2.0 moves the One UI × Liquid Glass system from LineageOS 18.1 (Android 11) to
**Android 12L**, on **ponces' Pixel Experience 12.1 GSI**: stock Pixel system UI with the
Experience launcher, Settings, Setup Wizard and the other Experience apps on top, delivered as
a **generic system image (GSI)** for Project Treble devices.

> **Read this first**
> - **Clean install only.** 2.0 is Android 12. Coming from Experience UI 1.x (or any Android 11
>   ROM) you must **format data / factory reset**. Back up first. Over-the-air updates from 1.x
>   are not offered for this reason.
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

## Which file do I want?

| File | What it is | How you use it |
|---|---|---|
| `ExperienceUI-2.0-arm64_bgN.img.xz` | The system image (xz-compressed) | **The normal way in.** `xz -d`, then `fastboot flash system …` from fastbootd on an unlocked device. |
| `ExperienceUI-2.0-arm64_bgN.zip` | The same image in a recovery installer, signed with the public AOSP test key | For recoveries that install system zips (A-only / non-dynamic devices whose system partition can hold the image, about 3.5 GB). Before writing it checks the partition size and the image's SHA-256, and it verifies the partition afterwards; a smaller partition is refused with nothing written. It wipes nothing; format data yourself. |
| `SHA256SUMS`, `*.sha256` | Checksums | Verify your download before flashing. |
| `repack-manifest.json`, `verification.json` | Build provenance and the image checks this build passed | Audit what went into the image. |

`arm64_bgN` follows phh's naming: **b** = A/B (system-as-root), **g** = Google apps
(Pixel Experience always includes them), **N** = no superuser in the image. The file names never
change between builds, so download links stay valid. **Huawei Y9 2019 (JKM-LX2)**: use the
separate `experience-ui-2.0-jkm-lx2` release, fitted to that phone.

## Installing (unlocked bootloader required)

```bash
sha256sum -c SHA256SUMS                      # verify the download
xz -d ExperienceUI-2.0-arm64_bgN.img.xz
adb reboot fastboot                          # fastbootd
fastboot flash system ExperienceUI-2.0-arm64_bgN.img
fastboot -w && fastboot reboot               # -w formats data: REQUIRED when coming from Android 11

# If it doesn't boot, disable verified boot with your device's stock vbmeta:
fastboot --disable-verity --disable-verification flash vbmeta vbmeta.img
```

**Android-version rule:** a GSI must be **at least** the Android version of the device's vendor.
2.0 is Android 12L: it is meant for devices whose vendor is Android 12 or older and that
phh's TrebleDroid supports (including Huawei Kirin devices). It does not boot on Android 13+
vendors.

## Root

Pixel Experience has **no phh-su**, so unlike the 1.x `bgS` builds, 2.0 has **no su for apps**.
(It is still a `userdebug` build, so `adb root` works: see
[Security](#security-userdebug-and-usb-debugging).) Magisk should work as described in the
[Experience UI root beta](https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/tag/experience-ui-1.0.2-beta-root)
(patch your phone's boot image, or flash the Magisk zip in TWRP), but it has **not been tested
on 2.0**; Android 12 needs Magisk v24 or newer. **Settings › System updates › Install with
TWRP needs root**: without Magisk, download the update there and install it from TWRP by hand.
The root help in Settings › System updates still describes the 1.x phh-su (`bgS`) builds; on
2.0 only Magisk applies.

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
1.x devices keep reading `experience-ui-11-gsi.json`; the updater only accepts a manifest for
the device's own API level, so they are never offered 2.0 (which needs the data wipe).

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

- **Image verification** (`verification.json`, 80 checks locally): ext4 and system-as-root
  layout, Android 12 / API 32, the base's security patch level and fingerprint unchanged, the
  Experience 2.0 identity, all 15 apps, replaced apps removed and the kept Google apps present,
  the Pixel Launcher for recents, overlays (and no accent overlays), permissions files, media,
  and the **privileged-permission allowlist** of every privileged app against the image's own
  framework. `e2fsck -fn` is clean.
- **Recovery zip:** the installer inside is checked to carry this image's size and SHA-256, to
  check the partition size and the image before its single write, and to stream that write to
  the system partition; the `system.img` inside the zip is compared with the image.
- **OTA:** the published manifest is fetched from the public URL and checked against the
  release asset's size and SHA-256.

**Not covered:** booting the image (device or emulator), the Experience apps' behaviour on
Android 12 (they still target API 30), Google sign-in in the Setup Wizard on this base, and
Material You with the Experience apps. Settings › System updates shows "Not boot-tested" until
a hardware boot has been recorded.

## Known limitations

- **Security patch level 2022-11-05**, end of life upstream (see above).
- **No su for apps** (no phh-su); TWRP auto-install from Settings needs Magisk (untested on 2.0).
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

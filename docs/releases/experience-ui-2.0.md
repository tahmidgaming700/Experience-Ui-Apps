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
>   of many phones' stock firmware. Experience UI does not change or spoof the patch level or
>   the fingerprint.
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
| `ExperienceUI-2.0-arm64_bgN.zip` | The same image in a recovery installer, signed with the public AOSP test key | For recoveries that install system zips (A-only / non-dynamic devices). It wipes nothing; format data yourself. |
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

Pixel Experience has **no phh-su**, so unlike the 1.x `bgS` builds, 2.0 has no built-in root.
Magisk from the [Experience UI root beta](https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/tag/experience-ui-1.0.2-beta-root)
works the same way on 2.0 (patch your phone's boot image, or flash the Magisk zip in TWRP).
**Settings › System updates › Install with TWRP now needs root**: without Magisk, download the
update there and install it from TWRP by hand.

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
  platform key the Experience apps are signed with; the build checks this). Its fingerprint,
  security patch level and Pixel Experience version are unchanged.
- **15 Experience apps** (Kotlin + Jetpack Compose, platform-signed): Launcher, Settings,
  Setup Wizard, Dialer, Messages, Contacts, Notes, Clock, Calendar, Calculator, Files, Gallery,
  Camera, Converter, Desktop.
- **Privileged permissions:** Pixel Experience enforces the privileged-permission allowlist (a
  gap stops Android from booting) and Android 12 changed the platform's permissions, so the
  allowlist is generated during the build from this base's own `framework-res.apk` and the
  APKs being installed, and checked again by the image verification.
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
- **OTA:** the published manifest is fetched from the public URL and checked against the
  release asset's size and SHA-256.

**Not covered:** booting the image (device or emulator), the Experience apps' behaviour on
Android 12 (they still target API 30), Google sign-in in the Setup Wizard on this base, and
Material You with the Experience apps. Settings › System updates shows "Not boot-tested" until
a hardware boot has been recorded.

## Known limitations

- **Security patch level 2022-11-05**, end of life upstream (see above).
- **No built-in root** (no phh-su); TWRP auto-install from Settings needs Magisk.
- **Experience Settings' accent picker** has no Experience accents on 2.0; use
  Settings › Wallpaper & style (Material You).
- **Experience Messages: SMS only, no MMS** (Google Messages stays for MMS).
- **Launcher:** no home-screen widgets yet. App UI strings are English-only.

## Credits & licensing

Built on **Pixel Experience** (the Pixel Experience project, Apache-2.0 sources), **ponces'
treble_build_pe** GSI builds, **phhusson's TrebleDroid** (Apache-2.0 / GPL-2.0 for kernel-side
parts) and **AOSP** (Apache-2.0). The base image includes Google's proprietary apps as
distributed by Pixel Experience; they remain under Google's terms. Experience UI's code and
assets are **Apache-2.0**; Poppins is under the SIL Open Font License. Not affiliated with or
endorsed by Google, Samsung, the Pixel Experience project, ponces or phhusson. No device
certification, fingerprint or security-patch spoofing is performed.

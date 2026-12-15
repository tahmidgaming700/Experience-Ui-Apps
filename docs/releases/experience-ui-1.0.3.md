# Experience UI 1.0.3 — Android 11 GSI (ARM64, A/B, system-as-root)

Experience UI 1.0.3 turns LineageOS 18.1 into a One UI-inspired system with a **Liquid Glass**
design, a **One UI Home-style launcher**, **Desktop Mode** and **15 native Experience apps**,
delivered as a **generic system image (GSI)** for Project Treble devices.

## What's new in 1.0.3

### Play Protect certification fix

Google apps on custom ROMs often warn that "this device isn't Play Protect certified".
1.0.3 adds **Settings › Play Protect certification**, which walks you through Google's own
registration for custom ROM devices:

1. **Copy GSF Android ID** shows this device's Google Services Framework ID (the decimal
   number Google's form asks for) and copies it.
2. **Register this device with Google** opens google.com/android/uncertified, where you sign
   in, paste the ID and submit.
3. **Clear Google Play Store data**: only Play Store's. Google Services Framework is never
   touched, because clearing it gives the device a new ID and undoes the registration.
4. Restart the device.

Google decides whether to accept the registration, usually within minutes to a few hours.
The Setup Wizard's Google account step now points to this page.

Experience UI does **not** disguise the device as another model, change the build
fingerprint or the security patch level, or alter Play Integrity results. Apps that check
Play Integrity may still refuse to run.

### Other fixes

- In dark theme, list titles in Settings and the other Experience apps were drawn almost black
  on the dark glass; they now use the theme's text colour.

### Liquid Glass 2

A design update for the whole system, in the spirit of One UI with a liquid glass material.

- **Glass that refracts.** Panels are clearer and lit like real glass: a specular band and
  corner glint where light enters, light pooling along the bottom edge, and a rim that is
  bright top-left and catches the light again bottom-right. Cards and hero panels give
  slightly under the finger and spring back.
- **A vivid ambient backdrop** in every Experience app: three colour blooms from your
  accent palette drift into place when a screen opens (deep and saturated in dark theme).
- **One UI-style lists.** Groups are one continuous rounded glass card with fine inset
  separators; icons are colourful glass beads, one colour per category; switches have a
  white thumb on an accent track; headers are taller with a large, light title.
- **Settings**: colour-coded categories, a glass search pill, glass slider and info rows.
- **Quick settings and system UI**: a translucent glass panel with a lit rim, glass-bead
  tiles, a taller pill brightness slider, larger radii on dialogs, notifications and the
  volume panel.
- **New boot animation**: a liquid glass droplet over a drifting aurora.

Android 11 has no window blur, so the glass is drawn (translucency, light and rim), not blurred.

## Which file do I want?

| File | What it is | How you use it |
|---|---|---|
| `ExperienceUI-1.0.3-arm64_bgS.img.xz` | The system image (xz-compressed) | **The normal way in.** `xz -d`, then `fastboot flash system …` from fastbootd on an unlocked device. |
| `ExperienceUI-1.0.3-arm64_bgS.zip` | The same image in a recovery installer, signed with the public AOSP test key | For recoveries that install system zips (A-only / non-dynamic devices). |
| `SHA256SUMS`, `*.sha256` | Checksums | Verify your download before flashing. |
| `repack-manifest.json`, `verification.json` | Build provenance and the image checks this build passed | Audit what went into the image. |

The file names never change between builds, so download links stay valid; the exact build
number is in the image, `repack-manifest.json` and **Settings › System updates**.

## Installing (unlocked bootloader required)

```bash
sha256sum -c SHA256SUMS                      # verify the download
xz -d ExperienceUI-1.0.3-arm64_bgS.img.xz
adb reboot fastboot                          # fastbootd
fastboot flash system ExperienceUI-1.0.3-arm64_bgS.img
fastboot -w && fastboot reboot               # -w erases data (needed when switching ROMs)

# If it doesn't boot, disable verified boot with your device's stock vbmeta:
fastboot --disable-verity --disable-verification flash vbmeta vbmeta.img
```

**Android-version rule:** a GSI must be **at least** the Android version of the device's
vendor partition. Experience UI 1.0.3 is Android 11, so it does not boot on devices whose
vendor is Android 12 or newer. Check your device in the
[compatibility notes](https://github.com/tahmidgaming700/Experience-Ui-Apps/blob/main/docs/compatibility.md).

The `.zip` is signed with the public AOSP test key. A phone's **stock** updater (realme,
Samsung, …) rejects it at the signature check — that is expected; use fastboot or a custom
recovery.

## Over-the-air updates

**Settings › System updates** checks
`https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/download/ota/experience-ui-11-gsi.json`,
downloads newer builds and verifies their SHA-256 before showing the flashing steps. The
manifest is regenerated and checked end to end every time a build is published.

## What's new in 1.0.3

- **Google account sign-in in the Setup Wizard.** After Wi-Fi, Setup now offers a
  *Sign in with Google* step that opens Google's own sign-in screens (Experience UI never
  sees your password). You can skip it and add an account later in Settings › Accounts.
  It appears only when Google Play services is installed, which it is on this GApps GSI.
- Nothing else changed: same apps, same LineageOS 18.1 base.
- **Security patch level is unchanged.** 1.0.3 keeps the LineageOS 18.1 base's security
  patch date; this release does not contain newer Android security patches.
- The Setup Wizard only runs on first boot, so on a device updated from 1.0.1 you won't
  see the new step unless you wipe data. You can add a Google account any time in
  Settings › Accounts.

## What's new in 1.0

- **One UI × Liquid Glass design** across all 15 apps: tall One UI-style headers that keep
  titles in thumb reach, rounded glass cards with a specular sheen, an ambient colour
  backdrop and Poppins headings.
- **One UI Home-style launcher**: paged home screen, floating glass dock with five
  favourites, swipe-up paged app drawer with a glass search pill, squircle icons.
- **Desktop Mode** (Experience Desktop): cast to a TV or a Windows PC and use the phone as
  a trackpad — menu bar, dock, freeform windows and a launchpad. Settings › Desktop Mode.
- **Android TV-style boot animation** and matching Setup Wizard welcome video.
- New **Liquid Glass** default wallpaper; dynamic colour on Android 11 from one seed.
- Working **OTA updater** with per-device manifests.

## What's inside

- **Base:** AndyYan's unofficial **LineageOS 18.1** `arm64_bgS` GSI (Android 11,
  phh/TrebleDroid), **GApps edition**. The base's fingerprint, security patch level and
  LineageOS version are unchanged.
- **15 Experience apps** (Kotlin + Jetpack Compose, platform-signed): Launcher, Settings,
  Setup Wizard, Dialer, Messages, Contacts, Notes, Clock, Calendar, Calculator, Files,
  Gallery, Camera, Converter, Desktop.
- Resource overlays (shapes, nine accent colours), boot animation, wallpapers and sounds.
- **Replaced:** the Lineage/Google setup wizards, Etar, Google Clock, Google Calculator,
  Camera2. **Kept:** Google Dialer/Messages/Contacts (Messages stays the SMS default for MMS)
  and the Google launcher's recents.

## How this release is tested

1.0.3 was released **without the usual Android 11 emulator test** to ship the Setup fix
quickly. What did run, in CI:

- **Image verification** of the built `system.img` (`verification.json`): ext4 and
  system-as-root layout, Android 11 / API 30 properties, the Experience build identity,
  all 15 apps in place, replaced apps removed, overlays, permissions files, media — and the
  **privileged-permission allowlist** of every privileged app against the image's own
  framework (a gap there stops Android 11 from booting).
- **OTA**: the published manifest is fetched from the public URL and checked against the
  release asset's size and SHA-256.

**Not covered:** the emulator app test for this version, the new Google step on a device
with Google Play services, and booting this image on physical hardware. Keep a backup and
your stock images. Settings › System updates shows "Not boot-tested" until a hardware boot
has been recorded.

## Known limitations

- **GApps edition** (built on the `bgS` base).
- **Experience Messages: SMS only, no MMS** (Google Messages remains for MMS).
- **Launcher:** no home-screen widgets yet.
- Glass panels use translucency and highlights rather than live background blur (Android 11
  has no system blur API for apps).
- App UI strings are English-only for now.

## Credits & licensing

Built on **LineageOS 18.1**, **phhusson/TrebleDroid** and **AndyYan**'s unofficial GSIs —
all under their own licenses. Experience UI's code and assets are **Apache-2.0**; Poppins is
under the SIL Open Font License. Not affiliated with or endorsed by Google, Samsung, the
LineageOS project, or realme. No device certification, fingerprint or security-patch
spoofing is performed.

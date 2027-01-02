# EarthOS 1.1 for the owner's Huawei Y9 2019 (JKM-LX2)

A **personal build for one phone**, the repository owner's Huawei Y9 2019 (JKM-LX2). **EarthOS**
is the owner's own operating system built on top of **Pixel Experience 13 (Android 13)**: the same
SHA-pinned ponces' PE 13 slim GSI base (v2023.09.14) at its **lowest security patch (unchanged,
`2023-08-05`)**, rebuilt as EROFS with the EarthOS app suite, the Harmony manufacturer branding
(identity properties, static RRO overlays, EarthOS wallpapers), the Google-app debloat, phh-su
(root) and the EarthOS Intelligence spark boot animation added, in one TWRP zip that **keeps your
data**. Published as its own pre-release family (tag `jkm-lx2-earthos*`) and offered as the
Android-13 build in the Pixel Experience updater manifest (`pixel-experience-jkm-lx2.json`).

<!-- changelog -->
EarthOS (Android 13) - the owner's own OS on a Pixel Experience 13 base. Keeps your data - back up first.
Writes only the system partition: apps, accounts, internal storage, the recovery and the kernel are kept.
Base is ponces' last Pixel Experience 13 GSI (v2023.09.14) at its LOWEST security patch (2023-08-05, unchanged - no patch bump).
EarthOS apps added as system apps: EarthOS Settings (com.experience.settings, now carrying EarthOS Update folded in via the shared :updater-core, so the updater lives inside Settings), EarthOS Setup Wizard (com.experience.setupwizard, a privileged /system/priv-app, which on first setup offers face-unlock enrolment), EarthOS Intelligence (com.experience.intelligence, the Claude-powered AI assistant, run with the owner's own API key), and EarthOS Face Unlock (com.experience.faceunlock, camera-based look-to-unlock for this phone whose fingerprint sensor is dead hardware).
EarthOS 1.1 brands the SYSTEM itself, not just the apps: the Harmony manufacturer identity in /system/build.prop (manufacturer/brand Harmony, model EarthOS One, device genesis, build display id "EarthOS 1.1 (EOS13.<stamp>)", flavor earthos-user, plus ro.experience.os/version), two static resource overlays in /system/product/overlay (the EarthOS spark-orange/indigo/teal accent palette over the framework's monet-fallback colours plus the EarthOS spark default wallpaper, and the default device name "EarthOS One"), and EarthOS wallpaper variants in /system/product/media/earthos-wallpapers. The security patch, SDK/release and fingerprint properties are untouched.
EarthOS 1.1 also removes the Google apps the owner does not want (debloat): the Play Store, Play services, Google Services Framework, the WebView/Chrome and every sole-provider app (keyboard, dialer, SMS, contacts, camera, clock, calculator, TalkBack) are KEPT; the Google setup wizard/restore, Calendar, Files, Wellbeing, Personal Safety, System Intelligence and similar are removed where present - google-apps.txt in the release lists exactly what was removed and what remains. YouTube is not in the slim base and is NOT embedded: install it from the Play Store.
Root is phh's superuser (phh-su), added exactly as pinned in scripts/gsi/phh-su/manifest.json. This is plain root: no Play Integrity, SafetyNet, fingerprint or attestation spoofing of any kind.
The standalone Experience Updater APK is NOT shipped: the update flow is folded into EarthOS Settings (System > EarthOS Update), which reads the same pixel-experience-jkm-lx2.json through the shared :updater-core.
It ships the EarthOS Intelligence spark boot animation v2 (the spark's four blades fly in, combine in a pinkish magenta-pink-violet bloom and settle as the four-point spark - an original mark of our own drawing, no third-party logo artwork) at /system/product/media, so it shows ahead of the base animation.
Face unlock is camera-based and convenience-grade: it is less secure than a real sensor, the PIN/pattern stays the real credential and fallback, and like everything here it is not boot-tested.
Not boot-tested: nobody has tried it on a phone. Install with the recovery's Apply update from SD card (the zip on the microSD card), then tap Reboot system now.
Needs the stock EMUI 9.1 vendor. Installs on the stock JKM-LX2 system partition (2,508,193,792 bytes): no repartition is needed because the system is built as EROFS.
<!-- /changelog -->

## What is added on top of the pure PE 13 base

- **EarthOS Settings** (`com.experience.settings`) at `/system/app` - the full EarthOS settings app
  with the EarthOS Update section folded in (the standalone updater is not shipped).
- **EarthOS Setup Wizard** (`com.experience.setupwizard`) at `/system/priv-app` - a privileged app
  so the first-run setup can drive provisioning and offer face-unlock enrolment.
- **EarthOS Intelligence** (`com.experience.intelligence`) at `/system/app` - the Claude-powered
  assistant, called with the owner's own Anthropic API key.
- **EarthOS Face Unlock** (`com.experience.faceunlock`) at `/system/app` - camera-based
  look-to-unlock.
- **phh-su** (root) from `scripts/gsi/phh-su/manifest.json`.
- The **EarthOS Intelligence spark boot animation v2** at `/system/product/media/bootanimation.zip`
  (three acts: the four blades fly in; they merge while a pinkish magenta→pink→violet bloom sweeps
  through; the four-point spark holds, then fades).

## EarthOS 1.1 branding (manufacturer level)

- **Identity properties** in `/system/build.prop` (via `make-erofs-system.py --system-prop-add`,
  verified byte-level by the same compare): `ro.product.system.manufacturer=Harmony`,
  `ro.product.system.brand=Harmony`, `ro.product.system.model=EarthOS One`,
  `ro.product.system.name=earthos`, `ro.product.system.device=genesis`,
  `ro.build.display.id=EarthOS 1.1 (EOS13.<stamp>)`, `ro.build.flavor=earthos-user`,
  `ro.experience.os=EarthOS`, `ro.experience.version=1.1`. The security patch, SDK/release,
  fingerprints and `ro.system.build.date.utc` mechanics are untouched.
- **`treble-overlay-earthos-framework.apk`** (`com.experience.overlay.framework`, static RRO on
  `android`, `/system/product/overlay/`): the EarthOS palette over the Android 13 monet-fallback
  tonal palettes (`system_accent1_*` = spark orange #FF6A00, `system_accent2_*` = indigo,
  `system_accent3_*` = teal) and the device-default accents, plus the **default wallpaper**: the
  EarthOS spark `default_wallpaper` drawable ships INSIDE this APK (a static RRO can only serve
  resources packed in its own APK).
- **`treble-overlay-earthos-settingsprovider.apk`** (`com.experience.overlay.settingsprovider`,
  static RRO on `com.android.providers.settings`): `def_device_name` = **EarthOS One**.
- **Wallpaper variants** (indigo / bloom / teal sparks) at
  `/system/product/media/earthos-wallpapers/`.

## Debloat (EarthOS 1.1)

Google apps are removed per `scripts/gsi/devices/jkm-lx2/remove-google-earthos.txt`, filtered
against the real base (missing paths are skipped). **Kept**: Play Store, Play services, GSF,
WebView/Chrome, and every sole-provider app. **YouTube** is not in the slim base and is not
embedded (no proprietary APKs in this public repo): install it from the Play Store. The release
asset `google-apps.txt` records exactly what was removed, what was listed but absent, and every
app directory remaining. **Note:** with the Google setup wizard removed, first-boot provisioning
falls to the EarthOS Setup Wizard (test-signed priv-app, no privapp allowlist) - if first-run
setup misbehaves, skip it and finish in Settings.

## If it does not boot (flash-back path)

A malformed static framework overlay **can bootloop** - nothing here is boot-tested. The zip
writes **only the system partition**, so the recovery, kernel and data survive any bootloop:
boot to the recovery and flash the previous known-good full zip (the pe13-su build or the prior
EarthOS build) the same way this one was installed. No factory reset is required for a system-only
flash-back.

## Honesty

Compile / structure-validation only. `boot_tested` is **false** - nobody has booted this on a
device. The four app APKs are built with `gradle assembleRelease` and signed with the AOSP test
key; because they are read-only `/system` apps (not in-place user updates) a stable cert is not
required. They are **not** platform-signed and no `privapp-permissions` allowlist is shipped, so
the privileged/signature capabilities some of them request (overlay control, usage stats, the setup
wizard's provisioning APIs) may be denied on an enforcing build; the apps already degrade
gracefully, and the rooted build runs the permissive Altura kernel. phh-su is ordinary root; there
is no attestation or integrity spoofing. Face unlock is convenience-grade and camera-based; the
PIN/pattern stays the real credential. The security patch level is left at the base's lowest value
(`2023-08-05`); only `ro.system.build.date.utc` is stamped to build time so the updater recognises
the build as newer.

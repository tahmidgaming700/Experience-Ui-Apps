# EarthOS 1.2 for the owner's Huawei Y9 2019 (JKM-LX2)

A **personal build for one phone**, the repository owner's Huawei Y9 2019 (JKM-LX2). **EarthOS**
is the owner's own operating system built on top of **Pixel Experience 13 (Android 13)**: the same
SHA-pinned ponces' PE 13 slim GSI base (v2023.09.14) at its **lowest security patch (unchanged,
`2023-08-05`)**, rebuilt as EROFS with the ENTIRE seventeen-app EarthOS suite, the Harmony
manufacturer branding in the **Altura design** language (identity properties, three static RRO
overlays, altitude-horizon wallpapers), the deep system layer (system typeface, original default
sounds, quick-settings restyle, icon mask, power menu), the Google-app debloat, phh-su (root) and
the EarthOS Intelligence spark boot animation, in one TWRP zip that **keeps your data**. Published
as its own pre-release family (tag `jkm-lx2-earthos*`) and offered as the Android-13 build in the
Pixel Experience updater manifest (`pixel-experience-jkm-lx2.json`).

<!-- changelog -->
EarthOS (Android 13) - the owner's own OS on a Pixel Experience 13 base. Keeps your data - back up first.
Writes only the system partition: apps, accounts, internal storage, the recovery and the kernel are kept.
Base is ponces' last Pixel Experience 13 GSI (v2023.09.14) at its LOWEST security patch (2023-08-05, unchanged - no patch bump).
EarthOS 1.2 embeds the ENTIRE first-party EarthOS app suite as system apps, the way the old Experience UI ROMs did: EarthOS Launcher (com.experience.launcher, priv-app), EarthOS Settings (com.experience.settings, carrying EarthOS Update folded in via the shared :updater-core), EarthOS Setup Wizard (com.experience.setupwizard, priv-app, offering face-unlock enrolment on first setup), Phone/Dialer (com.experience.dialer, priv-app), Messages (com.experience.messages), Contacts (com.experience.contacts), Notes (com.experience.notes), Clock (com.experience.clock), Calendar (com.experience.calendar), Calculator (com.experience.calculator), Files (com.experience.files), Gallery (com.experience.gallery), Camera (com.experience.camera), Converter (com.experience.converter), EarthOS Desktop (com.experience.desktop), EarthOS Intelligence (com.experience.intelligence, the Claude-powered assistant run with the owner's own API key) and EarthOS Face Unlock (com.experience.faceunlock, camera-based look-to-unlock for this phone's dead fingerprint sensor). Privileged placement ONLY where an app's own manifest needs it.
1.2 removes NOTHING new from the base: the base GSI's dialer, SMS and camera stay installed SIDE-BY-SIDE with the EarthOS ones as fallbacks, because no EarthOS app has ever been device-tested and a sole untested dialer would be a no-calls risk; stripping the duplicates is the 1.3 decision, after the owner confirms the EarthOS apps on the phone.
EarthOS 1.2 ships the Altura design deep system layer on top of 1.1's Harmony manufacturer branding: the Harmony identity in /system/build.prop (manufacturer/brand Harmony, model EarthOS One, device genesis, build display id "EarthOS 1.2 (EOS13.<stamp>)", flavor earthos-user, ro.experience.os/version, plus the default-sound keys), THREE static resource overlays in /system/product/overlay (framework: the Altura altitude accent palette, the altitude-horizon default wallpaper, the Altura horizon-cut icon mask, the power menu actions, rounded screen corners and the EarthOS typography configs; SettingsProvider: default device name "EarthOS One"; SystemUI: big rounded 2-column quick-settings toggles), the OFL Inter variable font registered as the system typeface via /system/product/etc/fonts_customization.xml, ORIGINAL synthesized default sounds in /system/product/media/audio, and the EarthOS altitude wallpaper variants. The security patch, SDK/release and fingerprint properties are untouched.
The Google-app debloat is kept EXACTLY as 1.1 shipped it: the Play Store, Play services, Google Services Framework, the WebView/Chrome and every sole-provider app are KEPT; google-apps.txt in the release lists exactly what was removed and what remains. YouTube is not in the slim base and is NOT embedded: install it from the Play Store.
Root is phh's superuser (phh-su), added exactly as pinned in scripts/gsi/phh-su/manifest.json. This is plain root: no Play Integrity, SafetyNet, fingerprint or attestation spoofing of any kind.
The standalone Experience Updater APK is NOT shipped: the update flow is folded into EarthOS Settings (System > EarthOS Update), which reads the same pixel-experience-jkm-lx2.json through the shared :updater-core.
It ships the EarthOS Intelligence spark boot animation v2 (the spark's four blades fly in, combine in a pinkish magenta-pink-violet bloom and settle as the four-point spark - an original mark of our own drawing, no third-party logo artwork) at /system/product/media, so it shows ahead of the base animation.
Face unlock is camera-based and convenience-grade: it is less secure than a real sensor, the PIN/pattern stays the real credential and fallback, and like everything here it is not boot-tested.
Not boot-tested: nobody has tried it on a phone. Install with the recovery's Apply update from SD card (the zip on the microSD card), then tap Reboot system now.
Needs the stock EMUI 9.1 vendor. Installs on the stock JKM-LX2 system partition (2,508,193,792 bytes): no repartition is needed because the system is built as EROFS.
<!-- /changelog -->

## EarthOS 1.2: the full app suite

Every first-party EarthOS app (the `MODULES` map of `scripts/rom/collect-app-prebuilts.sh` plus
the two 1.1 standalone embeds), built by `gradle assembleRelease` in CI, zipaligned and signed
with the AOSP test key, and landed by one add-manifest each. **Placement rule: `/system/priv-app`
ONLY where the app's own AndroidManifest requests privileged/signature permissions that need it;
everything else `/system/app`.**

| App | id | Placement | Why |
| --- | --- | --- | --- |
| EarthOS Launcher | `com.experience.launcher` | priv-app | `MODIFY_QUIET_MODE` (signature\|privileged) |
| EarthOS Settings | `com.experience.settings` | app | requests privileged perms but shipped in 1.1 as /system/app; degrades per-feature |
| EarthOS Setup Wizard | `com.experience.setupwizard` | priv-app | provisioning (`WRITE_SECURE_SETTINGS`, `MANAGE_ROLE_HOLDERS`, `NETWORK_SETUP_WIZARD`) — unchanged |
| Phone (Dialer) | `com.experience.dialer` | priv-app | `CALL_PRIVILEGED`, `READ_PRIVILEGED_PHONE_STATE`, `MODIFY_PHONE_STATE` |
| Messages | `com.experience.messages` | app | dangerous perms only (SMS/MMS) |
| Contacts | `com.experience.contacts` | app | dangerous perms only |
| Notes | `com.experience.notes` | app | no special perms |
| Clock | `com.experience.clock` | app | normal/dangerous perms only |
| Calendar | `com.experience.calendar` | app | dangerous perms only |
| Calculator | `com.experience.calculator` | app | no special perms |
| Files | `com.experience.files` | app | `MANAGE_EXTERNAL_STORAGE` is signature\|appop (AppOps grant), priv-app does not help |
| Gallery | `com.experience.gallery` | app | dangerous perms only |
| Camera | `com.experience.camera` | app | dangerous perms only |
| Converter | `com.experience.converter` | app | no special perms |
| EarthOS Desktop | `com.experience.desktop` | app | normal perms only |
| EarthOS Intelligence | `com.experience.intelligence` | app | normal perms only |
| EarthOS Face Unlock | `com.experience.faceunlock` | app | normal/dangerous perms only |

**Side-by-side fallback rationale (why 1.2 removes nothing new):** none of these apps has ever run
on the device. The base GSI's own dialer, SMS app and camera therefore STAY in the image next to
the EarthOS ones — if the untested EarthOS Dialer cannot place a call, the phone still can.
Stripping the duplicated base apps is the 1.3 decision, taken only after the owner confirms the
EarthOS apps work on the phone. The 1.1 Google debloat list is byte-identical in 1.2.

## EarthOS 1.2 deep system layer (Altura design)

The OS's design language is **Altura design** — our own, explicitly not Material 3; see
[`docs/design/altura-design.md`](../design/altura-design.md). Everything below is CONFIG-level:
SystemUI's code and layouts are untouched (an AOSP source build does not fit a CI runner — that
is the honest limit of a GSI repack).

- **Quick settings ("control center")** — `treble-overlay-earthos-systemui.apk` (static RRO on
  `com.android.systemui`): `quick_settings_num_columns` 2 (pinned), `quick_settings_max_rows` 3,
  `qs_tile_height` 96dp, `qs_corner_radius` 48dp (full-pill, the horizon-cut spirit),
  `qs_tile_margin_horizontal` 10dp, `qs_tile_padding` 16dp, `qs_panel_padding` 20dp — every name
  verified against Android 13 SystemUI sources. NOT overlaid (code, not config): QQS tile count
  and brightness position, tile text sizes, shade/header layout, media player, footer.
- **Icon shape** — the framework overlay sets `config_icon_mask` to the Altura **horizon cut**
  (asymmetric corners: big top-left/bottom-right r=34, small top-right/bottom-left r=14).
- **Power menu** — `config_globalActionsList`: power, restart, screenshot, lockdown, emergency.
- **Rounded screen corners** — framework `rounded_corner_radius` 24dp (SystemUI drawing only).
- **Typography** — the OFL **Inter** variable font (`InterVariable.ttf`, SHA-256-pinned upstream
  release, its OFL license laid next to it in `/system/product/fonts/`) registered as NEW families
  `earthos-sans` / `earthos-sans-medium` via `/system/product/etc/fonts_customization.xml`; the
  framework overlay points `config_bodyFontFamily` / `config_headlineFontFamily` (+Medium) at
  them. This is the SAFE GSI font method: `/system/etc/fonts.xml` is never edited and Roboto is
  never byte-replaced (the classic bootloop gambles) — a missing family only falls back to the
  default font. The one real risk, a malformed customization XML, is mitigated by generating it
  deterministically, re-validating the exact shipped bytes against the Android parser's fatal
  rules, and MERGING (never discarding) a base customization file.
- **Sounds** — ORIGINAL, CI-synthesized (stdlib additive synthesis, no copied audio) Ogg Vorbis
  defaults in `/system/product/media/audio/`: `ringtones/Spark.ogg`, `notifications/Glint.ogg`,
  `alarms/Dawnrise.ogg`, with `ro.config.ringtone` / `ro.config.notification_sound` /
  `ro.config.alarm_alert` set by `make-branding-props.py`.
- **Wallpapers** — restyled as Altura **altitude horizons** (teal high-altitude band, indigo sky,
  glowing horizon) with the spark; the default (orange horizon, so monet extracts the spark-orange
  accent) ships inside the framework overlay APK, the variants in
  `/system/product/media/earthos-wallpapers/`.
- **Accents** — the Altura "altitude" palette is exactly the 1.1 trio (spark orange `#FF6A00` /
  indigo / teal), values unchanged.

## What is added on top of the pure PE 13 base

- The **seventeen-app EarthOS suite** (table above).
- **phh-su** (root) from `scripts/gsi/phh-su/manifest.json`.
- The **EarthOS Intelligence spark boot animation v2** at `/system/product/media/bootanimation.zip`
  (three acts: the four blades fly in; they merge while a pinkish magenta→pink→violet bloom sweeps
  through; the four-point spark holds, then fades).
- The **deep system layer** above (overlays, fonts, sounds, wallpapers).

## Harmony identity (manufacturer level, from 1.1)

- **Identity properties** in `/system/build.prop` (via `make-erofs-system.py --system-prop-add`,
  verified byte-level by the same compare): `ro.product.system.manufacturer=Harmony`,
  `ro.product.system.brand=Harmony`, `ro.product.system.model=EarthOS One`,
  `ro.product.system.name=earthos`, `ro.product.system.device=genesis`,
  `ro.build.display.id=EarthOS 1.2 (EOS13.<stamp>)`, `ro.build.flavor=earthos-user`,
  `ro.experience.os=EarthOS`, `ro.experience.version=1.2`, and the three `ro.config.*` default
  sound filenames. The security patch, SDK/release, fingerprints and
  `ro.system.build.date.utc` mechanics are untouched.
- **`treble-overlay-earthos-settingsprovider.apk`** (`com.experience.overlay.settingsprovider`,
  static RRO on `com.android.providers.settings`): `def_device_name` = **EarthOS One**.

## Debloat (unchanged from 1.1)

Google apps are removed per `scripts/gsi/devices/jkm-lx2/remove-google-earthos.txt` — the list is
byte-identical to 1.1's; **1.2 removes nothing new** (see the side-by-side rationale above) —
filtered against the real base (missing paths are skipped). **Kept**: Play Store, Play services,
GSF, WebView/Chrome, and every sole-provider app. **YouTube** is not in the slim base and is not
embedded (no proprietary APKs in this public repo): install it from the Play Store. The release
asset `google-apps.txt` records exactly what was removed, what was listed but absent, and every
app directory remaining. **Note:** with the Google setup wizard removed, first-boot provisioning
falls to the EarthOS Setup Wizard (test-signed priv-app, no privapp allowlist) - if first-run
setup misbehaves, skip it and finish in Settings.

## If it does not boot (flash-back path)

**The static framework/SystemUI overlays and the font registration are the likeliest bootloop
candidates** — nothing here is boot-tested. The zip writes **only the system partition**, so the
recovery, kernel and data survive any bootloop: boot to the recovery and flash the previous
known-good full zip (the EarthOS 1.1/1.0 zip or the pe13-su build) the same way this one was
installed. No factory reset is required for a system-only flash-back.

## Honesty

Compile / structure-validation only. `boot_tested` is **false** - nobody has booted this on a
device. The seventeen app APKs are built with `gradle assembleRelease` and signed with the AOSP
test key; because they are read-only `/system` apps (not in-place user updates) a stable cert is
not required. They are **not** platform-signed and no `privapp-permissions` allowlist is shipped,
so the privileged/signature capabilities some of them request (the dialer's privileged calling,
the launcher's quiet mode, overlay control, usage stats, the setup wizard's provisioning APIs) may
be denied on an enforcing build; the apps already degrade gracefully, the base dialer/SMS/camera
remain as fallbacks, and the rooted build runs the permissive Altura kernel. phh-su is ordinary
root; there is no attestation or integrity spoofing. Face unlock is convenience-grade and
camera-based; the PIN/pattern stays the real credential. The security patch level is left at the
base's lowest value (`2023-08-05`); only `ro.system.build.date.utc` is stamped to build time so
the updater recognises the build as newer.

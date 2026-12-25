# Experience UI

Experience UI is an Android 11 (API 30) operating system for ARM64 devices, built from
source as a **generic system image (GSI)**: ARM64, A/B, system-as-root, Treble, Vanilla
edition (no Google apps). It layers a Material 3 Expressive-inspired interface, its own
native applications and its own branding on **LineageOS 18.1** with the
**phh/TrebleDroid** GSI patch set.

| | |
|---|---|
| OS | Experience UI 1.0.2 (`ro.experience.version=1.0.2`) |
| Platform | Android 11, SDK 30 — base LineageOS 18.1 + TrebleDroid |
| Target | `lineage_experience_arm64_bvN-userdebug` → `system.img` (ARM64 A/B SAR GSI) |
| Manufacturer / model (system partition) | Experience / Experience Device |
| Build display | `Experience UI 1.0.2 (EXP1.0.2.<UTC build id>.userdebug)` |
| Distribution | GitHub Releases (draft pre-releases until boot-verified) |

> **Status, honestly stated.** The 14 Experience apps build, pass their 220 unit tests
> and lint. An Experience UI system image built from AndyYan's prebuilt LineageOS 18.1
> GSI passes all static image checks (see the fast path below); it has **not** been
> booted on a device. The ROM tree, patches and overlays are checked against the real LineageOS
> 18.1 sources on every change. **The full ROM has not been compiled yet** — that needs
> a self-hosted build machine (below) — and **no device has booted Experience UI**. See
> [docs/build-status.md](docs/build-status.md) and [docs/compatibility.md](docs/compatibility.md).

## Repository layout

```
apps/experience-suite/        Native Experience apps (Gradle, Kotlin + Jetpack Compose, min/target SDK 30)
  core-design/                Design system: HCT tonal palettes from the system accent, Expressive
                              shapes/type/motion, shared components
  launcher/ settings/ setupwizard/ dialer/ messages/ contacts/ notes/ clock/
  calendar/ calculator/ files/ gallery/ camera/ converter/
rom/
  manifests/                  Local manifest + pins (LineageOS 18.1, phh repos, patch sets)
  device/experience/gsi/      Product: lineage_experience_arm64_bvN (inherits phh treble + Lineage)
  vendor/experience/
    config/                   experience.mk, version.mk, experience.prop (identity, packages, assets)
    overlay/static/           Framework, SystemUI, Settings, Launcher3 recents overlays
    overlay/accents/          Runtime accent overlays (generated)
    prebuilt/apps/            android_app_import modules for the Experience APKs
    permissions/              privapp allowlist (generated), default permissions, sysconfig
    bootanimation/ wallpapers/ sounds/   Generated assets
  patches/
    experience/               Experience source patches (SystemUI, Settings)
    upstream-overrides/       Upstream patches refreshed for current LineageOS heads
    upstream-exclude.txt      Upstream patches deliberately not applied
scripts/rom/                  sync, apply-patches, check-patches, collect-app-prebuilts, build,
                              verify-system-image, package-release, check-tree, asset generators
tests/rom/                    Tests for the ROM scripts
ota/experience-ui-11.json     Update manifest read by Experience Settings › System updates
docs/                         Compatibility, build status, design
.github/workflows/            experience-ui-apps.yml (hosted), experience-ui-rom.yml (self-hosted)
apps/experience-virtual-os/   Experience Virtual OS (separate product, unchanged)
app/                          Legacy standalone GSI updater app (unchanged, see app/README.md)
```

## Experience applications

All 14 apps are native Kotlin + Jetpack Compose apps (no WebViews), min/target SDK 30,
built on the shared `core-design` system and installed in the ROM as platform-signed
system apps. **220 unit tests**; the whole suite passes `testDebugUnitTest`, `lintDebug`
(no errors) and `assembleRelease`.

| App | Package | Partition | Highlights | Not implemented |
|---|---|---|---|---|
| Launcher | `com.experience.launcher` | priv-app, HOME | Paged home grid + dock, searchable drawer over `LauncherApps` (work profile badge/pause), app shortcuts, adaptive icon rendering | Widgets, drag-and-drop; recents stay in Launcher3/Trebuchet |
| Settings | `com.experience.settings` | priv-app | Searchable hub, 15 pages of real controls, Experience Style (seed / wallpaper → palette + nearest accent overlay, icon shapes), About Experience UI, System updates (manifest, download, SHA-256, flashing steps; never flashes), tile in AOSP Settings | Mobile data/airplane are links; update download is not a foreground service |
| Setup Wizard | `com.experience.setupwizard` | priv-app, replaces Provision/LineageSetupWizard | Welcome, language, region, accessibility, Wi-Fi connect, date & time, privacy, contacts import, accounts, navigation mode, done; marks device provisioned, sets Experience Launcher as HOME, reports failed steps | Cloud restore (no Google services) |
| Dialer | `com.experience.dialer` | priv-app, DIALER role | Keypad with DTMF and T9, recents, favourites, InCallService call UI (routes, hold, DTMF, call waiting, conferences, reply with SMS), call notifications | Visual voicemail, video calls, RTT, recording |
| Messages | `com.experience.messages` | app, SMS role | Conversations, threads, multipart SMS with delivery status, receive, direct reply, multi-SIM | **MMS download/send** (AOSP Messaging stays installed) |
| Contacts | `com.experience.contacts` | app, replaces Contacts | List/detail/editor, photos, vCard 2.1/3.0 import/export, INSERT/EDIT/PICK intents | Linking/joining, groups |
| Notes | `com.experience.notes` | app | Notes and checklists, colours, pin/archive/trash, search, autosave, share, pinned shortcuts | — |
| Clock | `com.experience.clock` | app, replaces DeskClock | Alarms (DST-safe, direct boot), world clocks, multiple timers, stopwatch, AlarmClock intents | Silencing alarms during calls |
| Calendar | `com.experience.calendar` | app, replaces Etar | Month/agenda/day views, recurring events (RRULE), reminders and notifications, local calendar | Editing a single occurrence, attendees |
| Calculator | `com.experience.calculator` | app, replaces ExactCalculator | Own BigDecimal engine (exact trig at standard angles), history, scientific panel | — |
| Files | `com.experience.files` | app | Volumes, categories, search, copy/move with progress, zip extraction, GET_CONTENT picker | — (DocumentsUI stays as the platform picker) |
| Gallery | `com.experience.gallery` | app | Timeline, albums, zoom viewer, video, MediaStore delete/favourite requests, pickers | Animated GIF/WebP, in-app editing |
| Camera | `com.experience.camera` | app | CameraX photo/video, flash, timer, grid, focus, zoom, capture intents for other apps | Lock-screen camera, HDR/night extensions |
| Converter | `com.experience.converter` | app | 13 unit categories with exact factors, number bases | Currency (needs a rate source) |

Known gap across apps: UI strings are mostly in Kotlin rather than `strings.xml`, so
translation needs them extracted first.

ROM integration data (privileged permissions, default runtime grants, roles,
overrides) lives in `rom/vendor/experience/prebuilt/apps/Android.bp` and
`rom/vendor/experience/permissions/`; the privileged allowlist is generated from the APKs.


## How Experience UI changes Android

Experience UI modifies the platform in three ways, chosen per component:

1. **Source patches** to Android modules (`rom/patches/experience/`), applied after the
   GSI patch stack:
   - **SystemUI** — the quick-settings footer always shows the Experience UI release
     (plus the Android build ID when developer options are on).
   - **Settings** — About phone › Android version gains an *Experience UI version* row
     that opens Experience Settings › About.
2. **Static resource overlays** (`rom/vendor/experience/overlay/static/`, compiled into
   the target modules and placed ahead of the phh and LineageOS overlays):
   - **Framework**: 28 dp dialog/sheet radius (Android 11 SystemUI uses it for the
     notification cards, the QS panel, media player, dialogs and the power menu), 20 dp
     buttons, pill progress bars, squircle adaptive-icon mask, Experience Indigo accent,
     Experience Dialer/Messages as default dialer/SMS roles, default wallpaper.
   - **SystemUI**: squircle quick-settings tile backgrounds, larger tiles, thicker rounded
     brightness slider, inset notification cards, rounder controls and chips.
   - **Settings**: pill search bar. **Launcher3/Trebuchet recents**: roomier overview.
3. **Runtime overlays and apps**: nine Experience accent overlays (category
   `android.theme.customization.accent_color`), AOSP icon-shape overlays and navigation
   mode overlays, switched by Experience Settings and the Setup Wizard.

Every overlaid resource name is checked to exist in the upstream module
(`scripts/rom/check-tree.py --upstream`), and every patch is checked to apply to the
real LineageOS 18.1 sources (`scripts/rom/check-patches.sh`) in CI.

### Material 3 Expressive on Android 11

Android 11 has no system dynamic-colour palette and Material 3 Expressive APIs postdate
it, so Experience UI implements the direction with what Android 11 provides:

- **Dynamic colour**: one seed colour (the accent chosen in Experience Settings, or
  extracted from the wallpaper with `WallpaperManager.getWallpaperColors`) drives an HCT
  tonal scheme in every Experience app (material-color-utilities, the algorithm Android
  12+ uses), and the nearest accent overlay is enabled for the framework and SystemUI.
  Apps observe the setting and re-theme live with animated colour transitions.
- **Shape**: large-radius shape scale, grouped "segmented" lists, squircle icons and tiles.
- **Type**: emphasised headline weights on the system sans-serif.
- **Motion**: spring-based (damping/stiffness) spatial and effect animations.
- **Accessibility**: text colour roles are unit-tested for WCAG AA (4.5:1) across seeds,
  styles and light/dark; accent overlays are checked for 4.5:1 against their surfaces.
- **Adaptive layouts**: compact / medium / expanded width classes (rails, two panes,
  more grid columns on tablets).

## Fast path: Experience UI on a prebuilt GSI (no Android compile)

`scripts/gsi/repack.sh` adds Experience UI to an existing LineageOS 18.1 GSI system
image, e.g. AndyYan's `lineage-18.1-20240121-UNOFFICIAL-arm64_bgS.img.xz` (GApps + su):

```bash
export ANDROID_HOME=~/android-sdk     # build-tools 35, platforms;android-30 and 35
EXPERIENCE_EDITION=GApps scripts/gsi/repack.sh lineage-18.1-20240121-UNOFFICIAL-arm64_bgS.img.xz out/gsi
# -> out/gsi/release/ExperienceUI-1.0.2-<build id>-arm64_bgS-repack.img.xz (+ SHA256SUMS, reports)
```

Or run the **Experience UI GSI** workflow (`experience-ui-gsi-repack.yml`, GitHub-hosted),
which downloads the base, checks its SHA-256, does the same and uploads the image.

What it does to the base image:

- grows the ext4 filesystem and removes its read-only `shared_blocks` deduplication,
  so the image is larger than the base (≈ 3.1 GiB vs 2.4 GiB raw);
- installs the 14 apps signed with the **AOSP test platform key** (the base is signed with
  it; the tool refuses bases with a different platform certificate), the privileged
  allowlist, default permissions and sysconfig;
- ships the Experience resource overlays as *static* RROs (Android 11's framework,
  SystemUI, Settings and Launcher3 declare no `<overlayable>`, so preinstalled overlays
  may change them) plus the nine accent overlays; a user-chosen accent still wins;
- adds the boot animation, wallpapers, sounds and `ro.experience.*` / build display /
  system model properties; the base fingerprint, security patch level and
  `ro.lineage.*` stay unchanged;
- removes the apps Experience replaces: Lineage and Google setup wizards, Etar,
  Google Clock, Google Calculator, Camera2. Google Dialer, Messages, Contacts and the
  Search Launcher (recents) stay; Google Messages stays the default SMS app because
  Experience Messages has no MMS;
- copies SELinux label, owner and mode for every new file from its neighbours, runs
  `e2fsck`, then the static image checks.

Not possible on this path: the two Experience *source* patches (QS footer and
Settings › About version rows) need recompiled SystemUI/Settings; Experience Settings ›
About shows the same information.

### Android TV edition (arm32 binder64)

`scripts/gsi/repack-tv.sh` (workflow `experience-ui-tv-gsi.yml`) does the same for the
LineageOS 18.1 **Android TV** GSI (phh `a64_bgN`, GApps for TV): it adds Experience TV
Home and eight Experience apps, removes the stock launchers, and re-applies the base's
block deduplication, so the image (about 1,200 MiB) fits any system partition that holds
the base (1,254 MiB). The TV base is signed with a private platform key, so the apps are
signed with a separate Experience TV key and are not platform-signed. Details, devices
and what is not tested (it has not been booted): `docs/releases/experience-ui-1.0.1-tv.md`.

### Experience UI 2.0 (Android 12L, Pixel Experience 12.1 base)

`EXPERIENCE_PROFILE=pe12 scripts/gsi/repack.sh` (workflow `experience-ui-gsi12-repack.yml`)
does the same on ponces' Pixel Experience 12.1 v416 slim GSI (Android 12L, API 32, security
patch 2022-11-05, end of life upstream) and then adds **phh-su** with
`scripts/gsi/add-phh-su.py` (phh's own v416 su files, pinned by SHA-256, with phh's modes and
SELinux labels; no Magisk), giving `ExperienceUI-2.0-arm64_bgS`. The image sets
`ro.experience.base=pe12` and `ro.experience.su=phh`. `experience-ui-jkm-lx2-v2.yml` fits it to
the Huawei Y9 2019 (JKM-LX2). The installers never wipe data: upgrading from 1.x keeps apps and
data (an untested dirty upgrade from Android 11 to 12; back up first). The Pixel Experience base
reports a Pixel identity to some Google apps (PixelPropsUtils, upstream, unchanged). Details:
`docs/releases/experience-ui-2.0.md` and `docs/releases/experience-ui-2.0-jkm-lx2.md`. Not
boot-tested.

## Building

### 1. Experience apps (any machine, ~10 minutes)

Requirements: JDK 17+, Android SDK (platform 35, build-tools 35).

```bash
cd apps/experience-suite
echo "sdk.dir=$ANDROID_HOME" > local.properties
./gradlew testDebugUnitTest lintDebug assembleRelease
# APKs: <module>/build/outputs/apk/release/<module>-release-unsigned.apk
```

Release APKs are unsigned on purpose: the ROM build re-signs them with the platform key.
For standalone installs, set `EXPERIENCE_KEYSTORE`, `EXPERIENCE_KEYSTORE_PASSWORD`,
`EXPERIENCE_KEY_ALIAS`, `EXPERIENCE_KEY_PASSWORD` to sign release builds, or use
`assembleDebug`. Outside Experience UI the apps run, but system-level features
(overlays, secure settings, roles) fall back to public intents.

### 2. The ROM (self-hosted build machine)

Requirements: **x86_64 Linux** (Ubuntu 20.04/22.04), **≥ 8 cores, ≥ 32 GB RAM+swap,
≥ 350 GB free disk**. A full build takes several hours on 16 cores.
`scripts/rom/preflight.sh` refuses to start on smaller machines.

```bash
scripts/rom/setup-build-host.sh                 # once: packages, repo, git identity, ccache
export EXPERIENCE_TOP=/srv/experience-src        # Android source tree location

scripts/rom/preflight.sh                         # disk / RAM / CPU / tools
scripts/rom/sync.sh                              # LineageOS 18.1 + pinned phh repos + patch sets,
                                                 # installs device/ and vendor/experience
scripts/rom/collect-app-prebuilts.sh             # builds the apps, installs them as prebuilts
scripts/rom/apply-patches.sh                     # GSI patch stack + Experience patches (strict)
python3 scripts/rom/check-tree.py --upstream "$EXPERIENCE_TOP"
EXPERIENCE_BUILD_ID=$(date -u +%Y%m%d%H%M) scripts/rom/build.sh   # -> out/dist/system.img
python3 scripts/rom/verify-system-image.py out/dist/system.img --report out/dist/verification.json
scripts/rom/package-release.sh                   # -> out/release/*.img.xz, SHA256SUMS, build-info.json
```

Equivalent manual steps after `sync.sh` and `apply-patches.sh`:

```bash
cd "$EXPERIENCE_TOP" && source build/envsetup.sh
lunch lineage_experience_arm64_bvN-userdebug
m -j"$(nproc)" systemimage
```

What each input is pinned to: `rom/manifests/pins.env` (LineageOS branch, AndyCGYan
patch-set commits, lunch target) and `rom/manifests/experience.xml` (phh repositories by
commit). Each sync writes the exact revision of every project to
`$EXPERIENCE_TOP/experience-pinned-manifest.xml`, which is shipped in the build logs.

#### Patches

`apply-patches.sh` applies, in order: `patches_treble_prerequisite`, `patches_treble_phh`,
`patches_platform`, `patches_treble` (AndyCGYan's LineageOS 18.1 GSI sets, which carry
phh's Treble patches), then `rom/patches/experience`. It resets each project to its
synced revision first, never applies patches fuzzily, and stops at the first patch that
does not apply. Two documented deviations from upstream:

- `upstream-overrides/…/0001-Squashed-revert-of-LOS-FOD-implementation.patch` — refreshed:
  LineageOS added a security backport to `KeyguardUpdateMonitor.java` after the upstream
  patch set was last updated, so the original no longer applied.
- `upstream-exclude.txt` — phh's *app signature spoofing* patch is not applied: the
  Vanilla edition has no microG, and the patch weakens package-signature guarantees.

#### Privileged permissions

LineageOS enforces `ro.control_privapp_permissions`, so an incomplete allowlist stops
`system_server` at boot. `privapp-permissions-experience.xml` is **generated** from the
APKs by `scripts/rom/gen-privapp-permissions.py`; CI fails if it is out of date.

### 3. CI and releases

- `.github/workflows/experience-ui-apps.yml` (GitHub-hosted, every change): app tests,
  lint and release APKs; privapp allowlist check; ROM script tests; patch stack applied
  to real LineageOS 18.1 projects; tree/overlay consistency.
- `.github/workflows/experience-ui-rom.yml` (self-hosted runner labelled
  `experience-rom`, manual or `experience-v*` tag): apps → preflight → sync → prebuilts
  → patches → build → static image verification → packaging → artifacts. With
  *publish* (or a tag) it creates a **draft pre-release** whose notes state that the build
  is not boot-tested. Nothing is published as stable automatically.

## Installing (only on a device you can recover)

There is no verified device yet; read [docs/compatibility.md](docs/compatibility.md) first.
On an unlocked A/B device with dynamic partitions:

```bash
xz -d ExperienceUI-1.0.2-<build>-arm64_bvN-userdebug.img.xz
sha256sum -c ExperienceUI-1.0.2-<build>-arm64_bvN-userdebug.img.sha256
adb reboot bootloader
fastboot --disable-verity --disable-verification flash vbmeta vbmeta.img   # vbmeta from your stock firmware
fastboot reboot fastboot                       # fastbootd, for dynamic partitions
fastboot flash system ExperienceUI-1.0.2-<build>-arm64_bvN-userdebug.img
fastboot -w                                    # wipes userdata
fastboot reboot
```

## Identity and honesty rules

- `ro.build.fingerprint`, `ro.build.version.*` and the Android security patch level are
  exactly what the platform build produces; Experience UI adds `ro.experience.*` and the
  build display ID only. The LineageOS identity (`ro.lineage.*`) stays, because the
  build *is* LineageOS-based; it is never presented as an official LineageOS build.
- Device identity on hardware comes from the vendor partition; no certification or
  fingerprint spoofing is included.
- Releases are draft pre-releases until a boot test on hardware is recorded.

## Experience Desktop OS (x86_64 PCs)

**Experience Desktop OS 1.0** is a desktop operating system for ordinary 64-bit PCs: Android 13
with Experience's own desktop shell (Experience Desktop: Start menu, taskbar, tray, apps in
windows), the Experience apps and Experience boot menus, boot animation and a wallpaper. It is a
remaster of the open-source **BlissOS 16.9.7 FOSS** ISO (Android 13, no Google apps): the base's
updater, microG, Aurora Store, FFUpdater, desktop add-ons and vendor-named fonts and theme overlays
are removed, and adb over the network asks for approval (the base let anyone in); everything
else is the base, unchanged (SELinux permissive, userdebug/test-keys, KernelSU root: see the release
notes). It is not made or endorsed by BlissLabs or the Android-x86 project.

- Release (pre-release): [`experience-desktop-os-1.0`](https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/tag/experience-desktop-os-1.0),
  built and published only by GitHub Actions.
- Release notes, requirements, how to try it live and how to install:
  [docs/releases/experience-desktop-os-1.0.md](docs/releases/experience-desktop-os-1.0.md).
- Source: `desktop-os/` (base pin, app list, removals, boot menus, system overlay),
  `scripts/desktopos/` (remaster tooling and `make_branding.py`, which draws all the artwork),
  `apps/experience-suite/desktopos/` (the shell), `tests/desktopos/`.

**Not tested on any real PC.** The only test is the CI boot test in a QEMU/KVM virtual machine
(the ISO's kernel and initrd are started directly; the boot menus are only screenshotted); the
release notes give its result. Hardware support is the base's.

## Altura OS (x86_64 PCs)

**Altura OS 1.0 Desktop** is a separate, new desktop operating system for 64-bit PCs in the
Experience UI design language. Unlike Experience Desktop OS it is **not based on Android**: it is a
Linux system with

- a Linux 6.18.70 longterm kernel that our CI compiles from the unmodified kernel.org source (checked
  against kernel.org's SHA-256 and signatures, starting from Debian 13's kernel configuration);
- Debian 13 "trixie" packages for the system and apps, unchanged;
- our own desktop, `altura-shell` on labwc (taskbar, Start menu, quick settings, notifications,
  Altura OS Settings, tablet layout);
- a glass boot animation that shows **the PC maker's own logo**, read at boot from the PC's firmware
  (ACPI BGRT), with the Altura OS mark when the firmware gives none. No company's logo is in this
  repository or the ISO;
- Windows programs through Wine (many work, not all; no anti-cheat games), Android apps through the
  Waydroid container (it downloads about 1 GB of Android images on first use), Linux apps natively and
  from Flathub. Apple Mac apps are not supported.

- Release (pre-release, once published): [`altura-os-1.0`](https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/tag/altura-os-1.0),
  built and published only by GitHub Actions (`.github/workflows/altura-os.yml`).
- Docs: [release notes](docs/releases/altura-os-1.0.md), [overview](docs/altura/README.md),
  [install](docs/altura/install.md), [apps](docs/altura/apps.md),
  [boot splash](docs/altura/boot-splash.md), [phones: research and plan](docs/altura/mobile-plan.md).
- Source: `altura/` (branding, shell, brandboot, kernel), `scripts/altura/`, `tests/altura/`.

**Not tested on any real PC; only in QEMU virtual machines.** Secure Boot must be off (the kernel is
self-built and not signed for it). Phones are not part of 1.0.

## Altura OS Mobile for Huawei Y9 2019 (experimental pre-release)

**Altura OS Mobile 1.0** is Altura OS (Linux, not Android) for the Huawei Y9 2019 (JKM) on EMUI
9.1 firmware. It replaces only the `kernel` partition (after a verified full backup) with our
`4.9.148-altura-os` kernel and keeps the system in image files in `/data/altura/` or on a microSD
card; it never wipes or formats anything, and your Android GSI comes back when the Android kernel
is put back. The system uses packages from Droidian's dated package snapshot 101.20261023 with
Altura's shell in a phone layout (phosh as the fallback).

**Not tested on any phone.** It is built and tested only in QEMU virtual machines on GitHub
Actions; nobody has booted it on a Y9 2019, and no hardware is known to work.

- Release (pre-release, once published): [`altura-os-y9-1.0`](https://github.com/tahmidgaming700/Experience-Ui-Apps/releases/tag/altura-os-y9-1.0),
  built and published only by GitHub Actions (`.github/workflows/altura-os-y9.yml`).
- Docs: [release notes](docs/releases/altura-os-y9-1.0.md), [overview](docs/y9-os/README.md),
  [install (read first)](docs/y9-os/INSTALL.md), [switch](docs/y9-os/SWITCH.md),
  [remove](docs/y9-os/REMOVE.md), [reporting](docs/y9-os/REPORTING.md).
- Source: `mobile/y9-os/`, `mobile/y9-kernel/`, `scripts/y9-os/`, `tests/y9os/`.

## Other projects in this repository

- **Experience Virtual OS** (`apps/experience-virtual-os/`, workflow
  `build-experience-virtual-os.yml`) — a rootless QEMU virtual-machine manager app. Unchanged.
- **Legacy GSI updater** (`app/`) — earlier standalone updater app. Unchanged; see `app/README.md`.
- **Experience UI Desktop Kit** (`apps/experience-suite/desktopkit/`, `tools/desktop-kit/`, workflow
  `experience-desktop-kit.yml`) — an unofficial Experience UI branding add-on for a
  [gbOS86](https://github.com/linuxkid473/gbos-x86) build you make yourself (Google's Googlebook OS
  on x86 laptops): an ordinary app that sets only the wallpaper, Material You accent and device name,
  plus a script that adds it to your own image. No identity or `ro.*` changes, and no gbOS86 or
  Google file or image is in this repository or its releases. Not tested on a device; see
  `docs/releases/experience-desktop-kit-1.0.md`.

## Licence

Experience UI's own code and assets are Apache 2.0. LineageOS, AOSP, phh/TrebleDroid, Pixel
Experience and ponces' treble_build_pe components keep their own licences. Google's apps in
the GApps and 2.0 (Pixel Experience) images are proprietary and are redistributed as included
in those upstream images, not under Apache 2.0.

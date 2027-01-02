# EarthOS Update in Settings (folded-in OTA) + the shared `:updater-core`

Status: compile / structure only. **`boot_tested = false`** — nothing here is tested on real
hardware (no on-device install, no partition write verified). The PIN/pattern and the recovery's
own signature check remain the real gates.

## What this is

The EarthOS / Pixel Experience OTA update flow is now available **inside EarthOS Settings** as a
**System › EarthOS Update** section, in addition to the standalone EarthOS Updater app. Both run the
**same** flow from **one** shared code path — there is no second copy of the update logic.

This was done **safely**: the standalone **EarthOS Updater** app (`:updater`,
`com.experience.updater`) is unchanged in behaviour and still builds and ships exactly as before, so
the owner's current phone and the `pe13` / `pe-pure` ROM builds (which embed the updater APK via
`UPDATER_TAG`) are unaffected. The removal of the standalone app from an EarthOS image is a separate
ROM-build decision for later; this change only makes the Settings path fully functional so that
drop becomes possible.

## The shared core: `:updater-core`

A new Android **library** module, `apps/experience-suite/updater-core`
(namespace `com.experience.updater.core`), holds the reusable, UI-free OTA core that used to live
inside the updater app. It is folded into whichever APK depends on it and is **never an app on its
own** — it is deliberately **not** in `experienceApps` / `experienceStandaloneApps` in
`settings.gradle.kts` (a separate `experienceLibraries` list includes it), so
`collect-app-prebuilts.sh` / `Android.bp` / `verify-system-image.py` never collect it.

Moved into `:updater-core` (packages kept as `com.experience.updater.logic` /
`com.experience.updater.download`, so the standalone app's imports and tests are unchanged):

- **OTA manifest parsing** — `logic/Manifests.kt` (schema 1 + schema 2,
  `pixel-experience-jkm-lx2.json`), `logic/Model.kt` (`OsBuild` / `Manifest` / `Offer` / `Source` /
  `IncrementalDelta`, delta-aware).
- **Build selection** — `logic/Selection.kt` (`Installed`, `CheckResult`, update / upgrade / switch
  / downgrade classification, delta applicability).
- **Reboot-to-recovery** — `logic/RecoveryPaths.kt` (OpenRecoveryScript for TWRP, the
  `/cache/recovery/command` for Harmony Recovery, multi-zip Altura install, `rebootRecoveryScript`).
- **The segmented, multi-connection download engine** — `download/Segmenter.kt` (aria2c-style,
  ≤ 8 parallel range connections, per-segment resume).
- Plus `logic/BetaEnroll.kt`, `logic/AlturaReleases.kt`, `logic/OsLane.kt`, `logic/InstallSteps.kt`,
  `logic/DeviceGate.kt`, `logic/InstallRecords.kt`.

`:updater` and `:settings` both declare `implementation(project(":updater-core"))`. The updater's
app-specific plumbing (`Prefs`, `download/Downloader` + `Storage` + `DownloadService`, `system/`
Shizuku/`DeviceInfo`, the Compose UI and desktop mode) stays in `:updater`.

## What Settings exposes

`com.experience.settings.earthos.EarthOsUpdate` (the engine) + `ui/pages/EarthOsUpdatePage.kt` (the
screen), reachable from **Settings › System › EarthOS Update** (and search). The engine drives the
same flow through the shared core:

1. **Check** — reads the owner's Pixel Experience manifest (`Manifests.url(Source.PixelExperience,
   sdk)` → `pixel-experience-jkm-lx2.json`), parses it with `Manifests.parse`, and classifies the
   offer against the running system with `Selection.evaluate`.
2. **Offer** — shows the build, Android version, size, changelog, and an erase/boot-tested notice.
3. **Download** — fetches the recovery zip with the shared `Segmenter` (several connections when the
   server serves byte ranges, single stream otherwise), to Settings' download dir (the microSD card
   when present — the JKM-LX2's recovery can't read encrypted internal storage).
4. **Verify** — SHA-256 of the stored file against the manifest; a mismatch deletes it.
5. **Install** — with root (Settings' own phh-su `Root`), writes the recovery's install command via
   `RecoveryPaths.rootScriptFor(kind, …)` and restarts into recovery. Settings never flashes a
   partition itself; the recovery (and its signature check) does the install. Manual recovery steps
   (`InstallSteps.manual`) are always shown as a fallback.

Delta-awareness is preserved in the shared core (`Selection` computes `deltaApplicable`), but the
Settings path offers the **full** zip, matching the live manifest where the incremental entry is
currently unlinked (see `docs/PROJECT-STATE.md`).

## Why the standalone updater and the ROM builds still work

- `:updater` is still a `com.android.application` with `applicationId = "com.experience.updater"`,
  still in `experienceStandaloneApps`, still built/tested by `experience-updater-release.yml`
  (`:updater:testDebugUnitTest`, `:updater:assembleRelease`, `ExperienceUpdater-1.8.4.apk`). It only
  gained a dependency on `:updater-core`; its source and behaviour are unchanged.
- `pe13` / `pe-pure` embed the updater APK by `UPDATER_TAG` — untouched.
- The existing Settings **System updates** page (`Page.UPDATES`, schema-1 GSI manifest) is kept as
  is; **EarthOS Update** is an additional section.

## Tests

- `tests/androui/test_settings_earthos_update.py` — structure: `:updater-core` is a library (not in
  the app lists), the logic + Segmenter moved there and are not duplicated in `:updater`, both apps
  depend on the core, the Settings screen drives the flow through the shared core and is wired/
  reachable, no `boot_tested = true`, brace/paren balance.
- `tests/rom/test_pe_manifest.py`, `tests/rom/test_altura_ota.py` — kept green (the latter's two
  moved-file path references were updated to `:updater-core`).
- Kotlin unit tests (`./gradlew :updater:test`, `:settings:test`) run in CI; not runnable here.

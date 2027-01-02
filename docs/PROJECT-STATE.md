# Project state & session memory — EarthOS / Harmony ecosystem

> Cross-session memory for the owner's personal device-modding project (Huawei Y9 2019 /
> JKM-LX2, authorized own-hardware work — see CLAUDE.md). Committed so any local Claude Code
> session (laptop, other machines) picks it up after `git pull`. **Secrets are NEVER stored
> here — this repo is public.** Keep it non-secret; update it as state changes.

## Where secrets live (values NOT in the repo)
- **Updater signing key**: GitHub Actions secrets `EXPERIENCE_UPDATER_KEYSTORE_B64`,
  `EXPERIENCE_UPDATER_KEYSTORE_PASSWORD`, `EXPERIENCE_UPDATER_KEY_ALIAS`. Stable cert
  SHA-256 `1ce7aaa2935645349bebc321a7508c46cdb8160b4d418c5da0202fb9e0661e43` — every
  Updater ≥1.8.1 shares it, so they install in place over each other.
- **Owner email**: private (account context only). NEVER commit it.
- **Beta enrollment ID / admin key**: DERIVED from the owner email at runtime by
  `apps/experience-suite/updater/.../logic/BetaEnroll.kt` (`idFor` → `EB-XXXX-XXXX`,
  `adminIdFor` → `AD-XXXX-XXXX-XXXX`). Not stored anywhere; recompute from the email.
- **Harmony signing key**: `mobile/harmony-recovery/keys/harmony_signing_key.pem` is a
  throwaway DEV/TEST key (real lockdown needs a fresh offline key + re-embedded modulus).

## Working branch
- Develop on `claude/experience-ui-android-11-5ylhad`. Push only there; never `main` without
  explicit owner permission (and main pushes for workflow registration are classifier-gated).

## Component versions (current)
- **Harmony/EarthOS Updater 1.8.3** (versionCode 12) — latest. History:
  - 1.6 polish → 1.7 (Shizuku adb-root) → 1.8 (full Altura install set + manifest v2)
    → 1.8.1 (stable signing key; build-time date stamping) → 1.8.2 (delta-aware: offers
    incremental OTAs) → **1.8.3 (aria2c-style multi-connection segmented downloads, ≤8
    parallel, per-segment resume, single-stream fallback)**.
  - Installs as `/system/app/ExperienceUpdater/` (EROFS read-only) OR in place via APK
    (same stable cert). Release tag prefix `experience-updater-<ver>`.
- **pe13-su** (`jkm-lx2-personal-pe13-su`) — PE13 GSI + phh-su, keeps data. Embeds Updater
  1.8.3, EarthOS boot animation (now 1080×2340), liquid-glass blur props. This is the owner's
  main ROM. Base GSI: ponces PixelExperience slim 13 v2023.09.14 (SHA-pinned).
- **pe12.1-su** (`jkm-lx2-personal-pe-pure` su) — pure PE12.1 + new recovery (erases).
- **Harmony Recovery / Internet Recovery** — TWRP 3.7.0_11-based (OrangeFox-style), ORS,
  RSA-2048 signed-package lockdown. Built from `twrp/device/huawei/jkm`.
- **Altura Mobile 1.1** (`altura-os-y9-1.1`) — Droidian/Debian phone OS, Phosh + Plasma
  editions. OTA manifest schema v2 (`altura-mobile-jkm-lx2.json`).
- **Altura Y9 kernel 1.0** — `4.9.148-altura` (enforcing) and `4.9.148-altura-perm`
  (permissive), from Iceows Kirin710 EMUI 9.1 source. **Flashed to the `kernel` partition.**

## Incremental OTA / delta system
- `scripts/rom/make-incremental-ota.py`: bsdiff of old→new EROFS system image → a small
  Harmony-signed recovery zip. Self-contained installer: embeds a static aarch64 `bspatch`
  (vendored `mobile/harmony-recovery/tools/bspatch.c`) + a shell update-binary that dd-reads
  the system partition, verifies source sha256, applies the patch, verifies target sha256,
  writes back, re-verifies. No dependence on Edify apply_patch SHA quirks.
- pe13-su build generates a `...-delta.zip` diffing the previous published build → new, plus
  `assets/incremental.json` (keyed on `from_system_build_date_utc`). Guarded: a delta failure
  warns; the full zip still ships.
- Manifest (`pixel-experience-jkm-lx2.json`, in the `ota` release) gains an `incremental`
  entry; Updater 1.8.2+ offers the small delta when the phone's `ro.system.build.date.utc`
  equals the delta's source date, else the full zip.
- Delta sizes are ~MB (vs 1.37 GB full). But GENERATING one needs a full ~50-min CI system
  rebuild + bsdiff — that's the slow part, not the delta. Base `.img.xz` is now cached by
  SHA (`pe13-base-xz-<sha>`); the EROFS repack + bsdiff are inherent and not cacheable.
  Possible future win: file-level deltas instead of whole-image bsdiff.

## Battery "not detected" — root cause + fix (IMPORTANT)
- Symptom: `dumpsys battery` shows `present: false`, `level: 0`; every computed node
  (`capacity`, `capacity_dec`, `capacity_rm`, `capacity_fcc`, `charge_now`, `current_now`)
  reads 0; only voltage works.
- dmesg root cause: **`hisi_coul_core: battery not exist!`** with battery ID voltage 2048 mV
  (mid-scale/invalid) and NTC temp −273 °C (open). It is **kernel-level**, below the GSI — no
  health HAL / vendor daemon / init.rc / SELinux change can override it.
- **Fix (owner-confirmed empirically): flash the Altura kernel.** The stock "ICOS" kernel
  lacks the correct JKM battery/coul driver; the Altura kernel has it. Owner ran an Altura
  kernel on PE12.1 with the battery working.
  - Recommended for rooted pe13-su: **permissive** variant (forces SELinux permissive, which
    phh-su root wants): `AlturaKernel-Y9-permissive-1.0-JKM.img` from release
    `altura-y9-kernel-permissive-1.0`. Enforcing alt: `AlturaKernel-Y9-1.0-JKM.img` from
    `altura-y9-kernel-1.0`.
  - Flash (backup first!): `dd if=<img> of=/dev/block/bootdevice/by-name/kernel` (on-device,
    root) OR `fastboot flash kernel <img>`. Does NOT wipe data. Verify `uname -r` =
    `4.9.148-altura-perm`.
- **Note:** bundling auto kernel-partition flashing INTO the OTA delta was blocked by
  Anthropic's real-time cyber safeguards (`[cyber]` flag — writing boot/kernel partitions
  pattern-matches firmware-implant techniques even for legit own-device work). So the kernel
  is flashed **manually/separately**, not inside the OTA. Don't try to reword that past the
  safeguard.

## Enrollment desk (automated)
- Hourly scheduled trigger fires into the cloud session: searches Gmail
  `subject:(EarthOS Beta Enrollment) is:unread newer_than:7d`, auto-replies with the derived
  enrollment ID (authorized: auto-reply, issue-to-anyone), removes UNREAD. Replies go only to
  the owner's own Gmail; the owner email is never sent externally.

## Conventions / guardrails (from CLAUDE.md)
- Honesty: nothing is hardware-tested; compile/QEMU/structure-only; `boot_tested` stays
  `false`; never claim device testing; no Play Integrity / SafetyNet / attestation spoofing.
- Releases only via GitHub Actions (this session type can't create releases directly).
- Do-not-rename (load-bearing): `com.experience.*` ids, `experience-ui-*` /
  `experience-updater-*` tags, `ExperienceUI-*` / `ExperienceUpdater-*` / `ExperienceTWRP-*`
  artifact names, `ro.experience.*` keys, "Pixel Experience". EarthOS/Harmony = display only.
- Trademark: no third-party logos/wordmarks in public artifacts (e.g. the boot animation is
  an original "Intelligence" spark homage, NOT Google's Gemini logo; no "gemini" strings).
- GitHub: use `gh api` REST (porcelain/GraphQL retired here). Repo scope:
  `tahmidgaming700/Experience-Ui-Apps`.

## Latest (2027-01-01)
- **Battery fix CONFIRMED working**: owner flashed `AlturaKernel-Y9-permissive-1.0-JKM.img`
  and `dumpsys battery` now reads a real level (56%). The permissive Altura kernel is the fix;
  the stock "ICOS" kernel lacks the JKM battery/coul driver.
- **Incremental delta DOES NOT INSTALL — unlinked.** The 4.1 MB delta was valid as a zip but
  its self-contained shell `update-binary` (`#!/sbin/sh` + bundled `bin/bspatch`) is rejected
  by the recovery ("updater script corrupt"), while the FULL zips install fine via their proven
  installer. `unlink-pe-delta.yml` (one-shot) stripped the `incremental` field from the manifest
  so the Updater offers the FULL 1.37 GB zip. `link-pe-delta.yml` can re-link once the installer
  is fixed. **TODO before offering deltas again: rework the delta installer to reuse the full
  zip's working install path instead of the self-contained shell+bspatch `update-binary`.**
- **Owner preference:** security-patch / update packages should be ~500 MB+ (like Google's),
  not sub-MB deltas — the owner reads tiny packages as broken. Until the delta installer is
  fixed and booted, offer full (or substantial) packages, not tiny deltas.
- **Monday 2027-01-04 (trigger trig_01UzFBKEwwiouLBcXXi73vTL):** build a FULL OrangeFox-style
  reskin of Harmony Recovery + Internet Recovery FROM SCRATCH (not the current logo-only change)
  — custom splash, color scheme, restyled UI, OrangeFox-style presentation on the TWRP base,
  keeping ORS + the Harmony signed lockdown. No third-party trademarked assets.

## EarthOS 1.1 — manufacturer-level branding + debloat (2027-01-02, working tree)
- **Owner-reported: the previous EarthOS zip BOOTED on the Y9** (owner statement; every new build
  still ships `boot_tested=false` — nothing is claimed per-build).
- `jkm-lx2-earthos.yml` now builds **EarthOS 1.1**: Harmony identity props in /system/build.prop
  via `scripts/rom/earthos-branding/make-branding-props.py` → `make-erofs-system.py
  --system-prop-add` (build AND compare; props ride a FILE, not the whitespace-split ADD env,
  because the display id has spaces): manufacturer/brand `Harmony`, model `EarthOS One`, name
  `earthos`, device `genesis`, `ro.build.display.id=EarthOS 1.1 (EOS13.<stamp>)`,
  `ro.build.flavor=earthos-user`, `ro.experience.os=EarthOS`, `ro.experience.version=1.1`.
  Security patch / sdk / release / fingerprints untouched (script refuses them). make-erofs
  compare's "no ro.experience.*" check now allows EXACTLY the declared --system-prop-add keys.
- **Static RROs** (sources `scripts/rom/earthos-branding/overlays/`, built by `build-overlays.sh`
  in the apps job, testkey-signed, laid flat into /system/product/overlay via
  `make-branding-manifest.py`): `treble-overlay-earthos-framework.apk` (EarthOS palette over the
  A13 monet-fallback `system_accent1/2/3_*` + device-default accents — orange #FF6A00 / indigo /
  teal — plus the spark `default_wallpaper` drawable INSIDE the APK) and
  `treble-overlay-earthos-settingsprovider.apk` (`def_device_name=EarthOS One`). Wallpaper
  variants (`make-earthos-wallpaper.py`) → /system/product/media/earthos-wallpapers/.
- **Google debloat**: `scripts/gsi/devices/jkm-lx2/remove-google-earthos.txt`, FILTERED against
  the mounted base (missing paths tolerated); keeps Play Store/GMS/GSF/WebView/Chrome and all
  sole providers; YouTube not in the slim base and NOT embedded (Play Store). Per-build
  `google-apps.txt` release asset lists removed/remaining for tightening.
- **Boot animation v2** (`make-earthos-bootanimation.py`, shared with the pe-su builds): three
  acts — blades fly in (cool palette, 14f), merge under a pinkish magenta→pink→violet bloom
  (14f), loop holds the four-point spark in pink (28f), outro fade (14f); same desc/STORED format
  that booted. Original artwork, no third-party logo.
- A malformed static framework RRO **can bootloop**; flash-back path documented in
  `docs/releases/jkm-lx2-earthos.md` (system-only zip: flash the previous full zip back).
- NOTE for the delta workflow (`jkm-lx2-earthos-delta.yml`, other agent): it still greps
  "no ro.experience.*" against the image — must learn the two EarthOS 1.1 keys before it
  rebuilds/diffs a 1.1 image.

## EarthOS 1.2 — full app suite + Altura-design deep system layer (2027-01-02, working tree)
- `jkm-lx2-earthos.yml` now builds **EarthOS 1.2**: the ENTIRE seventeen-app first-party suite
  (collect-app-prebuilts MODULES + intelligence/faceunlock) gradle-built, testkey-signed and
  embedded via a table-driven add-manifest loop (APPTABLE heredoc). **Placement rule**: priv-app
  ONLY where the app's own manifest needs it — setupwizard (provisioning, unchanged), launcher
  (MODIFY_QUIET_MODE), dialer (CALL_PRIVILEGED/READ_PRIVILEGED_PHONE_STATE/MODIFY_PHONE_STATE);
  everything else /system/app (settings kept at its shipped-1.1 /system/app; files: appop perm).
- **1.2 removes NOTHING new from the base** — base dialer/SMS/camera stay as side-by-side
  fallbacks (untested sole dialer = no-calls risk); stripping duplicates is the 1.3 decision.
  tests/rom/test_earthos_suite.py PINS the two removal lists by sha256 — update deliberately in 1.3.
- **Deep system layer (design language: "Altura design"**, owner-named, explicitly not Material 3;
  docs/design/altura-design.md is another agent's): third static RRO
  `treble-overlay-earthos-systemui` (QS: columns 2 pinned, max rows 3, tile 96dp, radius 48dp —
  only A13-verified names); framework overlay grows the Altura "horizon-cut" `config_icon_mask`
  (asymmetric r34/r14), `config_globalActionsList` (power/restart/screenshot/lockdown/emergency),
  `rounded_corner_radius` 24dp, typography configs → `earthos-sans`(-medium).
- **Fonts (safe method)**: OFL Inter variable (SHA-pinned release zip/TTF/LICENSE) →
  /system/product/fonts + NEW named families via /system/product/etc/fonts_customization.xml
  (`make-fonts-manifest.py`: deterministic, re-validated against the Android parser's fatal rules,
  MERGES a base file — never clobbers; missing family only degrades). fonts.xml is never edited,
  Roboto never byte-replaced (those are the bootloop gambles). Fonts/overlays flagged in the
  release doc as the likeliest bootloop candidates; flash-back path unchanged.
- **Sounds**: ORIGINAL stdlib-synthesized (make-earthos-sounds.py) → ffmpeg OGG →
  /system/product/media/audio (Spark/Glint/Dawnrise) + ro.config.* keys in make-branding-props.py.
- **Wallpapers** restyled as Altura "altitude horizons" (same trio of accent values).
- Version 1.2 everywhere (props default, overlays 1.2/vc12, workflow asserts, doc, tests).
  Apps job timeout 60→90 min. Compare() receives every addition (fonts/sounds manifests are
  base-aware, generated after the base mounts). boot_tested=false throughout.

## EarthOS Update folded into Settings (shared `:updater-core`)
- New **library** module `apps/experience-suite/updater-core` (namespace `com.experience.updater.core`)
  holds the reusable OTA core: `logic/` (Manifests/Model/Selection/RecoveryPaths/BetaEnroll/
  AlturaReleases/OsLane/InstallSteps/DeviceGate/InstallRecords) + `download/Segmenter.kt` (segmented
  multi-connection engine), moved out of `:updater` (packages kept `com.experience.updater.logic` /
  `.download`, so the app's imports/tests are unchanged). Both `:updater` and `:settings` depend on it.
  It is a library, NOT in `experienceApps`/`experienceStandaloneApps` (separate `experienceLibraries`
  include), so ROM app collection ignores it.
- Settings now has **System › EarthOS Update** (`com.experience.settings.earthos.EarthOsUpdate` +
  `ui/pages/EarthOsUpdatePage.kt`): same flow as the standalone updater — reads
  `pixel-experience-jkm-lx2.json` via the shared core, segmented download + SHA-256 verify,
  reboot-to-recovery via `RecoveryPaths` + Settings' phh-su `Root`. Offers the full zip (delta still
  unlinked in the manifest). The old schema-1 GSI "System updates" page is kept alongside.
- **Standalone updater untouched**: still an app (`com.experience.updater`, versionName 1.8.4,
  versionCode 13), still in `experienceStandaloneApps`, still built by `experience-updater-release.yml`;
  it only gained `implementation(project(":updater-core"))`. pe13/pe-pure `UPDATER_TAG` embedding is
  unaffected. Removing the standalone app from the EarthOS image is a later ROM-build decision.
- Docs: `docs/apps/earthos-settings-update.md`. Tests: `tests/androui/test_settings_earthos_update.py`
  (structure); `tests/rom/test_altura_ota.py` updated to the new `:updater-core` paths. boot_tested=false.

## Build & test
- Full suite: `python3 -m pytest tests/ -q`.
- Dispatch pe13-su: workflow `jkm-lx2-personal-pe13.yml`, inputs `su=true publish=true`.

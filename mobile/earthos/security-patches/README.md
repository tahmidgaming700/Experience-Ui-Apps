# EarthOS S Security Patch Release Process

EarthOS S follows the Android Open Source Project (AOSP) security bulletin
cycle, releasing one update for every monthly Android 13 security patch level
published by AOSP.

## Schedule

| Item | Detail |
|---|---|
| Base Android | 13 (API 33) |
| First patch level | 2022-08-01 (Android 13 launch) |
| Cadence | Monthly, within 5 days of AOSP bulletin |
| Delivery | Harmony Recovery OTA or EarthOS Updater app |

## Versioning

Each release carries a three-part version and a build date stamp:

```
EarthOS-S-<major>.<minor>.<patch>-YYYYMMDD
```

- **Major** increments every 6 months (1.0 -> 1.1 -> 1.2 ...).
- **Minor** tracks feature drops between major bumps.
- **Patch** increments for every AOSP security patch within a minor.

Example: `EarthOS-S-1.0.3-20221105` is the November 2022 security release.

## Git Tags

Every release is tagged:

```
earthos-s-YYYY-MM-DD
```

The tag name matches the `ro.build.version.security_patch` value embedded in
the build.

## Build Process

1. Fetch the AOSP security bulletin for the target month.
2. Cherry-pick or merge the relevant patches onto the EarthOS S tree.
3. Set `EARTHOS_SECURITY_PATCH=YYYY-MM-DD` and run `scripts/rom/build_earthos.sh`.
4. The build script stamps `ro.build.version.security_patch`, integrates
   KernelSU, signs the OTA payload, and produces a flashable ZIP plus an
   incremental OTA.
5. CI (`.github/workflows/earthos-security-patch.yml`) automates the pipeline:
   build, test, tag, and publish a GitHub release.

## Tracking

`patch-tracker.json` in this directory records every patch level, its EarthOS
version, release date, and status.

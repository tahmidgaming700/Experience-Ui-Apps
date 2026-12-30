# EarthOS S — Security Patch Process

EarthOS S (manufacturer **Harmony**, Android 13 base) tracks monthly Android
security patches the way AOSP publishes them, from the lowest Android 13 level
(**2022-08-01**) onward.

## What this is

- A tracker (`patch-tracker.json`) listing every monthly bulletin level from
  **2022-08** through **2024-12** (29 months), each mapped to an EarthOS build
  version.
- A build script (`scripts/rom/build_earthos.sh`) that stamps a chosen patch
  level into the ROM and assembles a flashable package.
- A CI workflow (`.github/workflows/earthos-security-patch.yml`) that builds and
  publishes a release for a requested patch level.

## What this is NOT

- It does **not** spoof Play Integrity, device fingerprints, or any attestation.
  The `ro.build.version.security_patch` value is the genuine AOSP bulletin date
  for the patches actually merged — nothing more.
- Builds here are **compile-only**. Nothing in this tree has been booted or
  tested on a physical device (`boot_tested=false`).

## Releasing a monthly patch

1. Pick the bulletin level, e.g. `2023-01-05` → use the month key `2023-01-01`.
2. Run:

   ```
   scripts/rom/build_earthos.sh --patch-level 2023-01-01 --out out/
   ```

3. Or trigger the **EarthOS S Security Patch** workflow with that level; it
   validates against the tracker, builds, tests branding, and publishes.

## Tracker schema

Each entry in `patches[]`:

| field            | meaning                                            |
|------------------|----------------------------------------------------|
| `level`          | security patch date (`YYYY-MM-01`)                 |
| `date`           | date the level was incorporated into the tracker   |
| `earthos_version`| EarthOS build version for that patch               |
| `status`         | `tracked` (planned/mapped, not a device release)   |
| `android_bulletin`| source AOSP bulletin month                        |

Manufacturer: **Harmony**. OS: **EarthOS S**.

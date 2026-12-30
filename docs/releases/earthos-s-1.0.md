# EarthOS S 1.0

**Manufacturer:** Harmony · **Base:** PixelOS (Android 13, API 33) · **Lowest security patch:** 2022-08-01

EarthOS S is an Android 13 ROM based on **PixelOS**, under the **Harmony**
manufacturer brand (hardware family codename *Genesis*). Release 1.0 establishes the branding,
the monthly security-patch pipeline, and the flashable-package build.

## What's in 1.0

- **Harmony branding** — `build.prop` fragment and framework/Settings overlays
  stamp the manufacturer (`Harmony`), model (`EarthOS S`), and device codename
  (`earthos`).
- **Monthly security patches** — a tracker covering every AOSP bulletin month
  from **2022-08** through **2024-12** (29 months), each mapped to an EarthOS
  build version, plus a CI workflow to build and publish a given level.
- **Flashable build** — `scripts/rom/build_earthos.sh --patch-level <date>`
  assembles a staged package and a SHA-256 sidecar.
- **Companion components** — Harmony Recovery (custom, not TWRP), dual-boot
  support, and KernelSU root integration ship from their own trees.

## Honesty notes

- The `security_patch` property is the genuine AOSP bulletin date for merged
  patches. Nothing here spoofs Play Integrity, fingerprints, or attestation.
- All builds are **compile/validate only**. No image in this repository has
  been booted or tested on a physical device (`boot_tested=false`).
- Releases are produced by GitHub Actions, not by hand.

## Building a patch level

```
scripts/rom/build_earthos.sh --patch-level 2023-01-01 --out out/
```

Valid levels are the month keys in
`mobile/earthos/security-patches/patch-tracker.json`.

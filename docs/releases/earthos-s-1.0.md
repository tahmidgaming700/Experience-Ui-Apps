# EarthOS S 1.0 — Genesis

**Release date:** 2022-08-05
**Android base:** 13 (API 33)
**Security patch:** 2022-08-01
**Manufacturer:** Harmony

---

## Highlights

EarthOS S 1.0 (codename Genesis) is the first public release of EarthOS,
a custom Android distribution by Harmony.  It ships on Android 13 with the
launch-day security patch (2022-08-01) and receives monthly security updates
through at least December 2024.

### Features

| Feature | Detail |
|---|---|
| KernelSU | Built into the kernel (CONFIG_KSU=y) for root access |
| Harmony Recovery | Custom recovery replacing TWRP, with OTA and backup |
| Dual-boot | Side-by-side Android + EarthOS on a single device |
| OTA updates | Incremental and full OTA via Harmony Recovery or the EarthOS Updater app |
| Monthly patches | Every AOSP security bulletin applied within 5 days |

### Branding

- Manufacturer: **Harmony**
- Model: **EarthOS S**
- Device codename: `earthos`
- Build flavour: `earthos_arm64-userdebug`

### Security Patch Roadmap

29 monthly security patches are tracked from 2022-08-01 through 2024-12-01.
See `mobile/earthos/security-patches/patch-tracker.json` for the full list.

## Build

```bash
scripts/rom/build_earthos.sh --patch-level 2022-08-01
```

Set `ANDROID_BUILD_TOP` to an AOSP/LineageOS tree for a real build; without it
the script produces a stub flashable ZIP with the correct properties and
overlays.

## Install

1. Boot into Harmony Recovery (or any custom recovery).
2. Sideload or flash `EarthOS-S-1.0.0-YYYYMMDD.zip`.
3. Reboot.

## Testing

> BOOT_TEST_RESULT: Not tested on any phone.  Compiled and packaged only.

The build is validated by CI (`.github/workflows/earthos-security-patch.yml`)
which checks branding, patch-tracker coverage, and overlay correctness.

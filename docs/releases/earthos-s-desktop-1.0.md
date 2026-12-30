# EarthOS S Desktop 1.0

**Release date:** 2024-12-30
**Base:** BlissOS 16.9.7 FOSS (Android 13, x86_64)
**Manufacturer:** Harmony
**Kernel:** 6.1.112-gloria-xanmod1 with KernelSU

## What's new

EarthOS S Desktop 1.0 is the first release under the EarthOS S brand
(formerly Experience Desktop OS). Built on Android 13 with the BlissOS
FOSS base, it ships as a bootable ISO for x86_64 PCs.

### Harmony Boot (custom bootloader)

Replaces GRUB with our own UEFI bootloader:
- Gradient blue background with branded menu
- Keyboard navigation with auto-boot countdown
- Direct kernel/initrd loading (no GRUB dependency)
- Chainload support for installed EarthOS or other OSes
- Source: `desktop-os/bootloader/`

### Root updater integration

The Experience Updater app now uses KernelSU (built into the BlissOS
kernel) to apply system updates directly:
- No USB stick needed for updates
- Automatic backup before applying
- SHA-256 verification after update
- Script: `scripts/desktopos/root_update.sh`

### Included apps

- EarthOS Desktop Shell (Wayland/labwc compositor, panel, start menu)
- Experience Files, Notes, Calculator, Calendar, Clock, Gallery, Converter
- Experience Updater (with root update support)

### Altura OS integration

Altura OS 1.1 (the Debian 13 Linux desktop) uses the same Harmony Boot
bootloader. Configuration: `altura/bootloader/boot.cfg`

## Security

- Android 13 security patch level set by build
- KernelSU for controlled root access
- SELinux enforcing
- adb requires user authorization (ro.adb.secure=1)

## Known limitations

- BOOT_TEST_RESULT: QEMU only. Not tested on a physical PC.
- Harmony Boot is source-only; the ISO still uses GRUB until the
  bootloader is compiled and integrated into the remaster pipeline.
- Root updater requires KernelSU to be functional (CONFIG_KSU=y).

## Build

```
scripts/desktopos/remaster.sh \
    --base BlissOS-16.9.7-FOSS-x86_64.iso \
    --apks apks/ \
    --branding branding/ \
    --out out/
```
